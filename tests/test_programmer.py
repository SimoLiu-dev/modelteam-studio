import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from model_board import install
from programmer import check_chart
from store import MessageStore


class Workbench(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.p = root/"project"
        for name in ("inputs","src","results","figures"):
            (self.p/name).mkdir(parents=True)
        self.raw = self.p/"inputs/样本 a.csv"
        self.raw.write_text("k,x\nA,3\n",encoding="utf8")
        self.config = dict(goal="测试",inputs=["inputs/样本 a.csv"],formula=False,seed=17,timeout=60)
        self.log = MessageStore(str(root/"log.jsonl"))
        app = FastAPI()
        self.board = install(app,self.p,root,self.log)
        self.client = TestClient(app)
        env = patch("programmer.ENV", Path(sys.executable))
        env.start()
        self.addCleanup(env.stop)

    def call(self, action="check", q="q1", rev=0, **kw):
        return self.client.post("/api/programmer/"+q, json=dict(
            action=action, revision=rev, config=dict(self.config,**kw)))

    def test_single_save_remembers_plan_without_enabling_it(self):
        plan=dict(family="forecast",methods=["last","moving"],metric="mae",direction="min",repeats=5,chart=False)
        self.assertEqual(self.call("save",experiment=plan).status_code,200)
        for rev in (1,2):
            self.assertEqual(self.call("save",rev=rev).status_code,200)
        loaded=self.call("load").json()
        self.assertEqual(loaded["config"],self.config)
        self.assertEqual(loaded.get("last_experiment"),plan)
        self.assertIsNone(self.call("load","q2").json().get("last_experiment"))

    def test_private_question_state(self):
        self.assertEqual(self.call("save").json()["revision"],1)
        self.assertEqual(self.call("save").status_code,409)
        self.assertEqual(self.call("load").json()["config"],self.config)
        self.assertEqual(self.call("load","q2").json()["config"]["inputs"],[])
        self.assertEqual(self.call("load","general").status_code,400)
        self.assertEqual(self.call("load","q01").status_code,400)
        self.assertEqual(self.call("load","q999").status_code,200)
        self.assertEqual(self.call("load","q1000").status_code,400)

    def test_validation(self):
        for bad in (dict(inputs=["inputs/../a.csv"]),dict(inputs=["inputs/a\\b"]),
                    dict(inputs=["inputs/x@claude.csv"]),dict(seed=True),dict(seed=2**32),
                    dict(timeout=0),dict(timeout=1.2),dict(formula=True),dict(goal="a"*1601)):
            self.assertEqual(self.call(**bad).status_code,400)
        self.assertIsNone(self.call(inputs=[]).json()["task_id"])
        self.assertTrue(self.call(inputs=[],formula=True).json()["task_id"])
        self.assertIsNone(self.call(inputs=["inputs/missing.csv"]).json()["task_id"])
        self.assertNotIn("--input",self.call(inputs=[],formula=True).json()["command"])

    def test_preflight_is_static(self):
        marker = self.p/"executed"
        (self.p/"src/q1_solve.py").write_text(f"open({str(marker)!r},'w')")
        (self.p/"src/q1_check.py").write_text("pass\nif")
        data = self.call().json()
        self.assertFalse(marker.exists())
        self.assertIn("第 2 行",data["scripts"]["src/q1_check.py"])
        self.assertIn("1 行",data["notes"]["inputs/样本 a.csv"])
        self.assertEqual(self.raw.read_text(),"k,x\nA,3\n")
        self.raw.write_text("k,x\nA,4\n")
        self.assertNotEqual(data["task_id"],self.call().json()["task_id"])

    def run_case(self, seed):
        tag = self.call().json()["task_id"]
        request = self.log.add("user",f"@claude 【q1 · 求解】【Python复现】【编程手·{tag}】测试",channel="q1")
        (self.p/"src/q1_solve.py").write_text("from pathlib import Path\n"
            "Path('results/q1_results.csv').write_text('k,x\\nA,3\\n')",encoding="utf8")
        (self.p/"src/q1_check.py").write_text("assert 1")
        subprocess.run([sys.executable,"-X","utf8",str(Path(__file__).resolve().parents[1]/"solver.py"),
                        "q1","--input",self.config["inputs"][0],"--seed",str(seed),"--timeout","60"],
                       cwd=self.p,capture_output=True,check=True)
        summary = self.log.add("claude","【阶段汇总】",channel="q1")
        return request["uid"],summary["uid"]

    def test_bound_run(self):
        self.run_case(17)
        status = self.call().json()["receipt"]
        self.assertTrue(status["current"])
        self.assertIn("replay_seconds",status)
        self.assertFalse(self.call(seed=18).json()["receipt"]["current"])
        self.raw.write_text("k,x\nA,5\n")
        self.assertFalse(self.call().json()["receipt"]["ok"])

    def test_rejects_other_seed_in_approval_and_evidence(self):
        uid, summary = self.run_case(18)
        self.assertIn("不符", self.board.summary_evidence("q1")["solver"]["reason"])
        with self.assertRaises(ValueError):
            self.board.decide(uid,summary,0,"通过","",[])

    def test_actual_plot_hash_is_required_when_present(self):
        self.run_case(17)
        args = self.plot(3, hash_override="b"*64)
        with self.assertRaises(ValueError):
            self.board.decide(*args,"",[])
        self.assertEqual(self.call().json()["charts"][0]["tone"],"risk")

    def test_replay_failure(self):
        (self.p/"results/q1_run.json").write_text(json.dumps(dict(
            question="q1",status="error",started=1,phase="独立复跑",mismatch=True,steps=[])))
        self.assertIn("不一致",self.call().json()["receipt"]["reason"])

    def test_column_profile_does_not_echo_samples(self):
        self.raw.write_text("case,x,y\nprivate-a,2,\nprivate-b,4,inf\n",encoding="utf8")
        data = self.call().json()
        self.assertNotIn("private-a",json.dumps(data))
        cols = data["profiles"][self.config["inputs"][0]]["columns"]
        self.assertEqual(cols[1]["numeric"],2)
        self.assertEqual(cols[2]["missing"],1)
        self.assertEqual(cols[2]["nonfinite"],1)

    def plot(self, value, tag=None, verified=True, hash_override=None):
        status = self.call().json()["receipt"]
        tag = tag or status["task_id"]
        fingerprint = hash_override or status["result_sha256"]
        req = self.log.add("user",f"@claude 【q1 · 绘图】【编程手·{tag}】【结果指纹·{fingerprint}】",channel="q1")
        base = "figures/result_q1_demo"
        outputs = {}
        for ext in (".svg",".png",".pdf",".csv","_grayscale.png","_preview.png","_grayscale_preview.png"):
            path = self.p/(base+ext)
            path.write_text(f"k,x\nA,{value}\n")
            outputs[base+ext] = self.board.digest(path,True)
        source = "results/q1_results.csv"
        v = dict(keys=["k"],columns=["x"],source=source,rows=1) if verified else None
        (self.p/(base+".json")).write_text(json.dumps(dict(outputs=outputs,verification=v,claim="c",
            note="n",dpi=400,sources={source:self.board.digest(self.p/source)})))
        msg = self.log.add("claude","【阶段汇总】",channel="q1")
        return req["uid"],msg["uid"],0,"通过"

    def test_conflicting_chart_blocked_even_with_matching_file_hashes(self):
        self.run_case(17)
        args = self.plot(42)
        with self.assertRaises(ValueError):
            self.board.decide(*args,"",[])
        self.assertEqual(self.board.summary_evidence("q1")["charts"][0]["audit"],"risk")
        self.assertEqual(self.board.view()["rows"][0]["charts"][0]["audit"],"risk")

    def test_plot_receipt_and_manual_review(self):
        self.run_case(17)
        args = self.plot(3,tag="a"*20)
        with self.assertRaises(ValueError):
            self.board.decide(*args,"",[])
        args = self.plot(3,verified=False)
        with self.assertRaises(ValueError):
            self.board.decide(*args,"",[])
        self.board.decide(*args,"已手工复算变换",[])
        args = self.plot(3)
        self.board.decide(*args,"",[])
        self.raw.write_text("k,x\nA,5\n")
        self.assertEqual(self.board.view()["rows"][0]["status"],"文件变动")

    def test_recalculates_plot_values(self):
        source="results/q1_results.csv"
        (self.p/source).write_text("k,x\nA,3\nB,4\n")
        plotted=self.p/"figures/result_q1_demo.csv"
        plotted.write_text("k,x\nB,4\n")
        chart=dict(name="result_q1_demo",changed=[],files=[source],
                   verification=dict(keys=["k"],columns=["x"],source=source,rows=1))
        check=lambda:check_chart(chart,self.board.files(),"q1",True)[0]
        self.assertEqual(check(),"ok")
        plotted.write_text("k,x\nB,3\n")
        self.assertEqual(check(),"risk")
        chart["verification"]=None
        self.assertEqual(check(),"wait")
        chart["changed"]=[source]
        self.assertEqual(check(),"risk")
