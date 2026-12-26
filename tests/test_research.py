import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from model_board import Board
from research import install
import research
import research_artifacts


class Research(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/"inputs").mkdir()
        self.file = self.root/"inputs/sample.csv"
        self.file.write_text("t,y\n" + "".join(f"{i},{i}\n" for i in range(100)))
        app = FastAPI()
        install(app, Board(self.root, self.root, None))
        self.client = TestClient(app)

    def call(self, action="plan", **kw):
        return self.client.post("/api/research/q1", json=dict(action=action, **kw))

    def execute(self, **kw):
        plan = self.call(**kw).json()
        result = self.call("run", token=plan["token"], **kw)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_budget_and_incremental(self):
        first = self.call(budget=7).json()
        self.assertEqual(first["new"], 8)
        self.assertEqual(self.call("run", token=first["token"], budget=7).status_code, 400)
        self.assertFalse((self.root/"research-q1.json").exists())
        data = self.execute()
        self.assertEqual(data["results"]["末段验证"], dict(window=1, mae=1, naive=1))
        self.assertEqual(self.execute(budget=0)["results"], data["results"])
        more = self.execute(options=dict(data["options"], repeats=5), budget=2)
        self.assertEqual((more["new"], more["reused"]), (2, 8))
        (self.root/"research-q1.json").write_text("broken")
        self.assertEqual(self.execute()["results"], data["results"])

    def test_stale_and_validation(self):
        token = self.call().json()["token"]
        self.file.write_text(self.file.read_text().replace("99,99", "99,10000"))
        self.assertEqual(self.call("run", token=token).status_code, 409)
        self.assertEqual(self.execute()["results"]["窗口 1"]["mae"], 1)
        for bad in ["99,nan", "98,99", "100,99"]:
            self.file.write_text(self.file.read_text().rsplit("\n", 2)[0]+"\n"+bad+"\n")
            self.assertEqual(self.call().status_code, 400)
        self.assertEqual(self.call(source="../sample.csv").status_code, 400)

    def test_paired(self):
        opts = dict(mode="paired", parameter="p", outcome="y", variant="v", scenario="s", filters="")
        self.file.write_text("p,v,s,y\n1,a,x,1\n1,a,y,1\n1,b,x,0\n1,b,y,0\n"
                             "2,a,x,0\n2,a,y,0\n2,b,x,1\n2,b,y,1\n")
        data = self.execute(options=opts)
        self.assertIn("反转", data["notes"][1])
        self.assertEqual(data["results"]["p=1.0"]["low_pp"], -100)
        base = self.file.read_text().split("2,b,y,1")[0]
        for suffix in ["2,b,x,1", "2,b,z,1", "2,b,y,2"]:
            self.file.write_text(base+suffix+"\n")
            self.assertEqual(self.call(options=opts).status_code, 400)

    def test_real_fixed_policy_and_missing_strategy(self):
        import csv
        fields="r_m,n,hit,D_m,beta_deg,best_hunt,best_escape,h_s,alpha_deg,tau1_s,tau2_s,escape".split(",")
        with self.file.open("w",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(fields)
            for level in (.5,1,1.5):
                for n in (1,2):
                    for distance in range(5):
                        for bearing in range(8):
                            writer.writerow([level,n,int(n==2 and (level!=.5 or bearing!=0)),
                                             distance,bearing,1,1,.01,0,0,"","straight"])
        opts=dict(research.defaults(fields),mode="fixed-policy")
        report=self.execute(options=opts)
        self.assertEqual(report["results"]["r_m=0.5"]["B"],35)
        self.assertEqual(research.recompute(self.file.read_bytes(),report),report["results"])
        self.file.write_text("\n".join(self.file.read_text().splitlines()[:-1]))
        self.assertEqual(self.call(options=opts).status_code,400)

    def test_two_model_turns_with_local_executor(self):
        from model_board import install as install_board
        from store import MessageStore
        import team_roles
        for name in ("results","src","figures","paper"):
            (self.root/name).mkdir(exist_ok=True)
        app=FastAPI()
        team=team_roles.plan((2,0,0))[1]
        b=install_board(app,self.root,self.root,MessageStore(self.root/"log.jsonl"),team)
        b.review_online=lambda:set(team["members"])
        self.client=TestClient(app)
        plan=self.call().json()
        with patch("research_artifacts.publish",return_value={"figure":"mock"}):
            start=self.call("team-start",token=plan["token"],modelBudget=2)
            self.assertEqual(start.status_code,200,start.text)
            state=start.json()
            first=b.engine.tasks[state["tasks"]["plan"]]
            self.assertEqual(first["limits"]["turns"],1)
            key=first["steps"][0]["key"]
            self.assertTrue(b.engine.claim(state["planner"],key)["readonly"])
            b.engine.post(state["planner"],"q1",key,
                          '【阶段汇总】{"hypothesis":"上期值基线具有更低验证误差","criterion":"验证段选择最小 MAE 并保留末段","limitation":"样本范围有限，结果不宜外推"}')
            state=self.call("team-status").json()
            self.assertEqual(state["phase"],"复核")
            second=b.engine.tasks[state["tasks"]["review"]]
            self.assertNotEqual(state["planner"],state["reviewer"])
            key=second["steps"][0]["key"]
            self.assertTrue(b.engine.claim(state["reviewer"],key)["readonly"])
            b.engine.post(state["reviewer"],"q1",key,
                          '【阶段汇总】{"decision":"通过","note":"验证与留出数据的划分满足当前假设，保留抗噪局限。"}')
            done=self.call("team-status").json()
            self.assertEqual(done["phase"],"已完成")
            self.assertEqual(sum(t["used"] for t in b.engine.tasks.values()),2)
            self.assertEqual(self.call("team-resume").json()["phase"],"已完成")

    def test_publication_figure_and_stale_source(self):
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("local plotting environment unavailable")
        for name in ("results","figures","paper"):
            (self.root/name).mkdir()
        result=self.execute()
        response=self.call("publish",source=result["source"],options=result["options"],sha256=result["sha256"])
        self.assertEqual(response.status_code,200,response.text)
        manifest=response.json()
        b=Board(self.root,self.root,None)
        self.assertEqual(research_artifacts.current(b,"q1"),manifest)
        evidence=research_artifacts.manuscript_evidence(b,manifest)
        self.assertIn("尚未通过独立复核",evidence["text"])
        self.assertEqual(evidence["caption"],"滚动预测窗口选择与留出段噪声扰动检验")
        self.assertTrue((self.root/manifest["files"]["figure"]).read_bytes().startswith(b"\x89PNG"))
        self.file.write_text("t,y\n0,0\n")
        self.assertIsNone(research_artifacts.current(b,"q1"))
