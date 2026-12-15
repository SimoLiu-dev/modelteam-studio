import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import demo_experiment
import experiments as exp
from model_board import install
import repair
import starter
from store import MessageStore

ROOT=Path(__file__).resolve().parents[1]
PLAN=dict(family="forecast",methods=["last","moving"],metric="mae",direction="min",repeats=2,chart=False)
CONFIG=dict(goal="对未来需求做时间序列预测",seed=42,timeout=60,inputs=["inputs/history.csv"],formula=False,experiment=PLAN)


class PairedStats(unittest.TestCase):
    def series(self):
        return [dict(method=m,seed=s,unit="m",value=y,rescored=y,seconds=1,keys="e"*64,sha256="d"*64,replay="d"*64)
                for m,s,y in [("last",42,0),("moving",42,2),("moving",43,1),("last",43,4)]]

    def test_overlapping_windows(self):
        keys=set()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"trial.csv"
            for start in range(5):
                path.write_text("day,prediction\n"+"".join(f"{i},1\n" for i in range(start,start+14)))
                exp.key_digest(path,14,keys)
            with self.assertRaises(ValueError):
                exp.key_digest(path,12)
        self.assertEqual(len(keys),18)

    def test_repeat_evidence(self):
        trials=self.series()
        audit=exp.repeat_evidence(PLAN,trials)
        self.assertEqual(audit["key_sets"],1)
        self.assertEqual(audit["outputs"],{"last":1,"moving":1})
        self.assertIn("重复",audit["note"])
        for t in trials:
            if t["seed"]==43:
                t.update(keys="a"*64,sha256="b"*64,replay="b"*64)
        audit=exp.repeat_evidence(PLAN,trials)
        self.assertEqual(audit["key_sets"],2)
        self.assertEqual(audit["outputs"]["moving"],2)
        self.assertNotIn("重复",audit["note"])

    def test_pairing(self):
        rows=exp.summarize(PLAN,42,self.series())
        self.assertEqual(rows[0]["method"],"moving")
        self.assertEqual(rows[0]["wins"],1)
        self.assertEqual(rows[0]["gain"],.5)
        self.assertAlmostEqual(rows[0]["sd"],.5**.5)
        self.assertEqual(rows[0]["worst"],2)
        self.assertEqual(exp.summarize(dict(PLAN,direction="max"),42,self.series())[0]["method"],"last")

    def test_ties_and_wrap(self):
        rows=self.series()
        for row in rows:
            row["value"]=row["rescored"]=0
            row["seed"]=2**32-1 if row["seed"]==42 else 0
        stats=exp.summarize(PLAN,2**32-1,rows)
        self.assertEqual([r["rank"] for r in stats],[1,1])
        self.assertEqual(stats[1]["ties"],2)

    def test_noncomparable(self):
        for change in (dict(keys="1"*64),dict(unit="cm"),dict(value=float("nan")),dict(seed=43),
                       dict(seconds=-1),dict(replay="e"*64),dict(rescored=100)):
            data=self.series()
            data[0].update(change)
            with self.assertRaises(ValueError):
                exp.summarize(PLAN,42,data)
        with self.assertRaises(ValueError):
            exp.summarize(PLAN,42,self.series()[:-1])

    def test_invalid_plan(self):
        for change in (dict(methods=["x","x"]),dict(methods=["x","../y"]),dict(direction="up"),
                       dict(repeats=True),dict(repeats=11),dict(metric="a;"),dict(chart=1)):
            with self.assertRaises(ValueError):
                exp.validate(dict(PLAN,**change))

    def test_recommendation(self):
        for goal,family in [("优化配送路径","optimization"),("分群聚类","clustering"),
                            ("二分类 F1","classification"),("回归拟合","regression"),
                            ("时序预测","forecast"),("","custom")]:
            self.assertEqual(exp.recommend(goal,{})["family"],family)
        columns=[dict(name="date",missing=2,nonfinite=0)]
        advice=exp.recommend("预测需求",{"x":{"columns":columns}})
        self.assertEqual(advice["family"],"forecast")
        self.assertEqual(len(advice["hints"]),2)

    def test_punctuation_inside_strings_preserved(self):
        text="print（'，原文。'）\n".encode()
        self.assertEqual(repair.corrected(text,"test")[0],"print('，原文。')\n".encode())
        bad="x = （1 +".encode()
        self.assertEqual(repair.corrected(bad,"test"),(bad,[]))


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name).resolve()  # Match the CLI even if TEMP uses a short path.
        self.p=root/"demo"
        demo_experiment.create(self.p)
        self.store=MessageStore(str(root/"chat.jsonl"))
        app=FastAPI()
        self.board=install(app,self.p,root,self.store)
        self.client=TestClient(app)
        env=patch("programmer.ENV",Path(sys.executable))
        env.start()
        self.addCleanup(env.stop)

    def status(self,c=CONFIG):
        response=self.client.post("/api/programmer/q1",json=dict(action="check",revision=0,config=c))
        self.assertEqual(response.status_code,200,response.text)
        return response.json()["comparison"]

    def run_experiment(self,*extra):
        return subprocess.run([sys.executable,"-X","utf8",str(ROOT/"experiments.py"),*exp.arguments("q1",CONFIG),*extra],
                              cwd=self.p,capture_output=True,encoding="utf8",timeout=80)

    def test_run_evidence_and_staleness(self):
        tag=self.status()["id"]
        req=self.store.add("user",f"@claude 【q1 · 对比实验】【编程手·{tag}】",channel="q1")
        regular=self.p/"results/q1_results.csv"
        regular.write_text("untouched")
        result=self.run_experiment()
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(regular.read_text(),"untouched")
        self.assertTrue(self.status()["summary"]["ok"])
        self.assertFalse(self.status(dict(CONFIG,seed=8))["summary"]["ok"])
        with patch("mcp_bridge.model_board",self.board),patch("mcp_bridge.store",self.store),patch("mcp_bridge.registry",None):
            import mcp_bridge
            mcp_bridge.chat_send("claude","【阶段汇总】本地测试",channel="q1")
        row=self.board.view()["rows"][0]
        self.assertIn("共 2 组配对",row["text"])
        self.assertIn("样本键与表头",row["text"])
        self.assertIn("样本键与表头",(self.p/"results/q1_comparison.md").read_text("utf8"))
        self.assertTrue(row["comparison"]["ok"])
        self.assertIn("q1_comparison.csv",row["text"])
        self.board.decide(req["uid"],row["summary"],0,"通过","",[])
        self.assertEqual(self.board.view()["rows"][0]["status"],"已通过")
        f=self.p/"results/q1_experiment.json"
        original=f.read_bytes()
        data=json.loads(original)
        data["trials"][0]["value"]+=.5
        f.write_text(json.dumps(data),encoding="utf8")
        self.assertFalse(self.status()["summary"]["ok"])
        f.write_bytes(original)
        receipt=exp.solver.digest(f)
        self.store.add("user",f"@claude 【q1 · 复核】【编程手·{tag}】【实验指纹·{receipt}】",channel="q1")
        self.assertTrue(self.board.summary_evidence("q1")["comparison"]["ok"])
        f.write_bytes(original+b" ")
        self.assertFalse(self.board.summary_evidence("q1")["comparison"]["ok"])
        f.write_bytes(original)
        self.store.add("user",f"@claude 【q1 · 对比实验】【编程手·{tag}】",channel="q1")
        self.assertFalse(self.status()["summary"]["ok"])
        (self.p/"src/q1_score.py").write_text("pass")
        self.assertFalse(exp.inspect(self.board,"q1",self.board.files(),force=True)["ok"])

    def test_failure_no_ranking(self):
        (self.p/"src/q1_algo_moving.py").write_text("raise KeyError('secret_sample')")
        self.assertNotEqual(self.run_experiment().returncode,0)
        result=self.status()["summary"]
        self.assertFalse(result["ok"])
        self.assertIn("moving",result["reason"])
        self.assertIn("KeyError",result["reason"])
        self.assertNotIn("secret_sample",result["reason"])
        self.assertNotIn("scores",result)
        self.assertFalse((self.p/"results/q1_comparison.csv").exists())

    def test_rejects_random_scoring(self):
        (self.p/"src/q1_score.py").write_text("import random,json\n"
            "with open('results/q1_metrics.json','w') as f:\n"
            "    json.dump({'mae':{'value':random.random(),'unit':'m'}},f)")
        self.assertNotEqual(self.run_experiment().returncode,0)
        self.assertIn("评分复跑不一致",self.status()["summary"]["reason"])

    def test_starter_forecast_and_overwrite_guard(self):
        args=(self.p,"q2","inputs/history.csv","forecast","demand",["day"],7,14,"件",["last","moving"])
        created=starter.create(*args)
        with self.assertRaises(ValueError):
            starter.create(*args)
        self.assertEqual(len(created),3)
        result=subprocess.run([sys.executable,"-X","utf8",str(ROOT/"experiments.py"),*exp.arguments("q2",CONFIG)],
                              cwd=self.p,capture_output=True,encoding="utf8",timeout=80)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(exp.inspect(self.board,"q2",self.board.files())["ok"])

    def test_template_no_target_leakage_and_no_untrusted_paths(self):
        args=(self.p,"q2","inputs/history.csv","regression","demand")
        with self.assertRaises(ValueError):
            starter.create(*args,["demand"],7,14,"件",["mean","ols"])
        with self.assertRaises(ValueError):
            starter.create(*args,["day"],7,14,"件",["mean","../ols"])
        self.assertFalse((self.p/"src/q2_algo_mean.py").exists())

    def test_starter_access_by_config(self):
        self.assertNotIn("starter",self.status())
        self.assertIn("study.py",self.status()["study"])
        self.assertNotIn("study",self.status(dict(CONFIG,experiment=dict(PLAN,direction="max"))))
        req=self.client.post("/api/programmer/q2",json=dict(action="check",revision=0,config=CONFIG))
        self.assertIn("starter.py",req.json()["comparison"]["starter"])
        self.assertNotIn("starter",self.status(dict(CONFIG,experiment=dict(PLAN,direction="max"))))

    def test_menu_example_uses_a_new_project(self):
        project=self.p.parent/"new"
        rooms=self.p.parent/"rooms"
        with patch("demo_experiment.subprocess.run") as command:
            demo_experiment.run_example(project,rooms)
            self.assertIn("--chart",command.call_args.args[0])
            with self.assertRaises(FileExistsError):
                demo_experiment.run_example(project,rooms)
        saved=json.loads(next(rooms.glob("*/programmer-q1.json")).read_text("utf8"))
        self.assertEqual(saved["config"]["experiment"]["methods"],list(demo_experiment.METHODS))

    def test_auto_fix_and_rollback(self):
        script=self.p/"src/q1_solve.py"
        check=self.p/"src/q1_check.py"
        script.write_text("from pathlib import Path\nPath（'results/q1_results.csv'）.write_text('x\\n3\\n')",encoding="utf8")
        before=script.read_bytes()
        check.write_text("raise AssertionError('private data')")
        cmd=[sys.executable,"-X","utf8",str(ROOT/"solver.py"),"q1","--fix"]
        run=subprocess.run(cmd,cwd=self.p,capture_output=True)
        self.assertNotEqual(run.returncode,0)
        self.assertEqual(script.read_bytes(),before)
        record=self.board.latest_run([],"q1",self.board.files())
        self.assertIn("AssertionError",record["diagnostic"])
        self.assertIn("第 1 行",record["diagnostic"])
        self.assertNotIn("private data",str(record))
        check.write_text("assert 1")
        run=subprocess.run(cmd,cwd=self.p,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertNotEqual(script.read_bytes(),before)
        self.assertTrue(all(f.read_bytes()==before for f in (self.p/"review").glob("*.bak")))
        self.assertEqual(len(list((self.p/"review").glob("*.bak"))),2)
