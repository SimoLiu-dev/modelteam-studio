import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from contest import Contest
from cooperation import Engine
from model_board import Board
from solver import ENV, ROOT
from store import MessageStore
from team_roles import plan


class ContestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = self.root / "problem"
        self.project.mkdir()
        self.reload()

    def reload(self):
        board = Board(self.project, self.root, MessageStore(str(self.root/"chat.jsonl")), plan((2,0,0))[1])
        board.engine = Engine(board)
        self.board = board
        self.race = board.contest = Contest(board, lambda: ["general", "q1", "q2", "q3"])
        self.engine = board.engine

    def create(self, deps=None, auto=False):
        self.race.configure(dict(name="客流预测", deadline=int(time.time())+3600, auto=auto, python=False,
            questions=[dict(channel=key, title=key+"客流", depends=value, plot=False)
                       for key, value in (deps or {"q1": [],"q2":[]}).items()]), None)

    def nodes(self):
        return {item["key"]:item for item in self.race.view()["nodes"]}

    def launch(self, key):
        item = self.nodes()[key]
        return self.race.launch(key, self.race.plan["revision"], item["uid"])

    def finish(self, uid, file=None):
        task = self.engine.tasks[uid]
        channel = task["channel"]
        for text in ("@codex-2 复算", "已复算", "结论为 14"):
            step = self.engine.tasks[uid]["steps"][0]
            self.assertIsNotNone(self.engine.claim(step["agent"],step["key"]))
            msg = self.engine.post(step["agent"],channel,step["key"],text)
        if file:
            (self.project/file).write_text("result",encoding="utf8")
        return self.board.decide(uid,msg["uid"],0,"通过","已复核",[file] if file else [],
                                 contest_revision=self.race.plan["revision"])

    def test_fan_out_join_and_acceptance(self):
        self.create(auto=True)
        self.finish(self.launch("general/审题"))
        for stage in ("建模","求解","复核"):
            for q in ("q1", "q2"):
                node = self.nodes()[q+"/"+stage]
                self.assertEqual(node["status"], "进行中")
                self.finish(node["uid"], q+".csv" if stage=="求解" else None)
                if q=="q1":
                    self.assertEqual(self.nodes()["general/论文"]["status"], "等待前置")
        paper = self.nodes()["general/论文"]
        self.assertEqual(paper["status"],"进行中")
        task = self.engine.tasks[paper["uid"]]
        self.assertEqual(set(task["source"]["files"]), {"q1.csv","q2.csv"})
        self.assertIn("q2.csv", task["events"][0]["text"])
        self.finish(paper["uid"], "paper.md")
        self.finish(self.nodes()["general/交付检查"]["uid"], "audit.md")
        self.assertEqual(self.race.view()["passed"],9)
        self.assertEqual(self.race.view()["status"],"已完成")
        report = self.race.view(verify=True)
        self.assertEqual(report["schedule"]["risk"], "已完成")
        self.assertEqual(report["schedule"]["priority"], [])
        self.assertEqual(len(report["records"]), 9)
        self.assertEqual(len(report["records"]["q1/求解"]["evidence"]["q1.csv"]), 64)
        self.board.store.clear(channel="general")
        self.reload()
        self.assertEqual(self.race.view()["passed"],9)
        (self.project/"q1.csv").write_text("changed",encoding="utf8")
        self.assertEqual(self.race.view()["passed"],5)
        self.assertFalse(self.nodes()["general/论文"]["ready"])

    def test_dependency_gates_manual_and_batch(self):
        self.create({"q2":["q1"], "q1":[]})
        with self.assertRaises(ValueError):
            self.engine.start("user","@codex-1 【q2 · 建模】越级","q2")
        with self.assertRaises(ValueError):
            self.engine.start("user","@codex-2 【q2 · 建模】越级","q2")
        intro = self.launch("general/审题")
        self.finish(intro)
        with self.assertRaises(ValueError):
            self.board.handoff(intro,1)
        self.assertEqual([n["key"] for n in self.nodes().values() if n["ready"]],["q1/建模"])
        for stage in ("建模","求解","复核"):
            self.finish(self.launch("q1/"+stage),"q1.csv" if stage=="求解" else None)
        uid = self.launch("q2/建模")
        with self.assertRaises(ValueError):
            self.launch("q2/建模")
        (self.project/"q1.csv").unlink()
        step = self.engine.tasks[uid]["steps"][0]
        self.assertIsNone(self.engine.claim(step["agent"],step["key"]))
        self.assertIn("缺失", self.engine.tasks[uid]["steps"][0]["reason"])

    def test_settings_cycle_deadline_and_pause(self):
        for deps in ({"q1":["q2"],"q2":["q1"]},{"q1":["q1"]},{"q4":[]},{"q1":["q2"]}):
            with self.assertRaises(ValueError):
                self.create(deps)
        self.create()
        rev = self.race.plan["revision"]
        self.race.update("pause",rev)
        with self.assertRaises(ValueError):
            self.launch("general/审题")
        with self.assertRaises(ValueError):
            self.race.update("resume",rev)
        self.race.update("resume",self.race.plan["revision"])
        with patch("contest.time.time",return_value=self.race.plan["deadline"]+1):
            self.assertEqual(self.race.view()["status"],"已截止")
            with self.assertRaises(ValueError):
                self.launch("general/审题")

    def test_rework_and_duplicate_requests(self):
        self.create({"q1":[]})
        intro=self.launch("general/审题")
        self.finish(intro)
        model=self.launch("q1/建模")
        self.finish(model)
        row=next(r for r in self.board.view()["rows"] if r["uid"]==intro)
        self.board.decide(intro,row["summary"],1,"返工","更改条件",[],contest_revision=self.race.plan["revision"])
        self.assertFalse(self.nodes()["q1/求解"]["ready"])
        retry=self.launch("general/审题")
        with self.assertRaises(ValueError):
            self.race.launch("general/审题",self.race.plan["revision"],intro)
        self.finish(retry)
        self.assertTrue(self.nodes()["q1/建模"]["ready"])
        self.assertNotEqual(self.nodes()["q1/建模"]["status"],"已通过")
        self.assertFalse(self.nodes()["q1/求解"]["ready"])

    def test_stale_review_cannot_authorize_new_auto_setting(self):
        self.create()
        uid = self.launch("general/审题")
        self.finish(uid)
        row = self.board.view()["rows"][0]
        old = row["contest_revision"]
        self.race.configure(dict(self.race.plan, auto=True), old)
        with self.assertRaisesRegex(ValueError, "竞赛设置"):
            self.board.decide(uid,row["summary"],1,"通过","确认",[],contest_revision=old)
        self.assertEqual(len(self.engine.tasks), 1)
        self.race.update("close", self.race.plan["revision"])
        self.reload()
        self.assertIsNone(self.race.plan)
        self.create()
        self.assertEqual(self.race.view()["passed"], 0)

    @unittest.skipUnless(ENV.exists(), "需要本机编程手环境")
    def test_real_solver_plot_and_paper(self):
        for folder in ("src","inputs","results","figures"):
            (self.project/folder).mkdir()
        self.race.configure(dict(name="客流预测", deadline=int(time.time())+3600, auto=True, python=True,
            questions=[dict(channel="q1", title="预测客流", depends=[], plot=True)]), None)
        self.finish(self.launch("general/审题"))
        self.finish(self.nodes()["q1/建模"]["uid"])
        solve = self.nodes()["q1/求解"]["uid"]
        (self.project/"inputs/raw.csv").write_text("hour,flow\n8,11\n9,13\n",encoding="utf8")
        (self.project/"src/q1_solve.py").write_text(
            "import csv\nfrom pathlib import Path\n"
            "rows = list(csv.DictReader(Path('inputs/raw.csv').open()))\n"
            "Path('results/q1_results.csv').write_text('hour,forecast\\n'+"
            "''.join(f\"{r['hour']},{int(r['flow'])+1}\\n\" for r in rows))\n",encoding="utf8")
        (self.project/"src/q1_check.py").write_text(
            "from pathlib import Path\nassert Path('results/q1_results.csv').read_text().splitlines()"
            " == ['hour,forecast','8,12','9,14']\n",encoding="utf8")
        subprocess.run([ENV,"-X","utf8",ROOT/"solver.py","q1","--input","inputs/raw.csv"],
                       cwd=self.project, check=True, timeout=60)
        self.finish(solve)
        plot = self.nodes()["q1/绘图"]["uid"]
        task = self.engine.tasks[plot]
        self.assertIn("【结果指纹·", task["events"][0]["text"])
        self.assertIn("results/q1_run.json", task["source"]["files"])
        script = """
import model_plot as mp
import pandas as pd
mp.style()
source='results/q1_results.csv'
data=pd.read_csv(source)
fig,ax=mp.plt.subplots(figsize=(4,3),layout='constrained')
ax.plot(data.hour,data.forecast,marker='o')
ax.set(xlabel='Hour',ylabel='Forecast (passengers)',xticks=[8,9])
mp.publish(fig,'result_q1_flow',claim='Demand increases',note='Hourly forecast',
           sources=[source],data=data,match=dict(source=source,keys=['hour'],columns=['forecast']))
"""
        subprocess.run([ENV,"-X","utf8","-c",script],cwd=self.project,check=True,timeout=90,
                       env=dict(os.environ,PYTHONPATH=str(ROOT),MPLCONFIGDIR=str(self.root/"mpl"),MPLBACKEND="Agg"))
        self.finish(plot)
        self.finish(self.nodes()["q1/复核"]["uid"])
        paper = self.nodes()["general/论文"]["uid"]
        self.assertIn("figures/result_q1_flow.pdf",self.engine.tasks[paper]["source"]["files"])
        self.finish(paper,"paper.md")
        self.finish(self.nodes()["general/交付检查"]["uid"],"audit.md")
        self.assertEqual(self.race.view(verify=True)["passed"],7)
        (self.project/"figures/result_q1_flow.csv").write_text("modified",encoding="utf8")
        self.assertEqual(self.race.view(verify=True)["passed"],3)

    def test_schedule_priority_and_live_tuning(self):
        self.create({"q1":[], "q2":[]}, auto=True)
        self.race.configure(dict(self.race.plan, difficulty={"q1":1,"q2":3},
                                 paper_min=15, final_min=8), self.race.plan["revision"])
        uid=self.launch("general/审题")
        result=self.finish(uid)
        self.assertEqual(result["started"], ["q2/建模", "q1/建模"])
        first=self.race.view()["schedule"]
        self.assertEqual(first["paper_at"], self.race.plan["deadline"]-23*60)
        self.assertEqual(first["final_at"], self.race.plan["deadline"]-8*60)
        self.assertEqual(first["risk"], "紧急")
        self.assertEqual(first["priority"][0], "q2/建模")
        self.race.configure(dict(self.race.plan,difficulty={"q1":3,"q2":1}),self.race.plan["revision"])
        self.reload()
        self.assertEqual(self.race.view()["schedule"]["priority"][0], "q1/建模")
        self.assertEqual(len(self.engine.tasks),3)

    def test_schedule_chain_and_sampling(self):
        self.create({"q1":[], "q2":[], "q3":["q2"]})
        uid=self.launch("general/审题")
        self.finish(uid)
        initial=self.race.view()["schedule"]
        self.assertEqual(initial["priority"][0],"q2/建模")
        self.assertEqual(initial["path"], ["q2/建模","q2/求解","q2/复核","q3/建模","q3/求解","q3/复核"])
        self.assertLess(initial["parallel_min"],initial["serial_min"])
        self.engine.tasks[uid]["started"]-=3600
        adjusted=self.race.view()["schedule"]
        self.assertGreater(adjusted["parallel_min"],initial["parallel_min"])
        self.assertGreater(adjusted["pace"],initial["pace"])
        self.race.update("pause",self.race.plan["revision"])
        self.assertEqual(self.race.view()["schedule"]["priority"],[])

    def test_schedule_legacy_and_validation(self):
        self.create()
        for key in ("paper_min","final_min","difficulty"):
            self.race.plan.pop(key,None)
        self.race._save(self.race.plan)
        self.reload()
        self.assertGreater(self.race.plan["paper_min"],0)
        for changes in (dict(difficulty={"q1":True}),dict(difficulty={"q3":2}),
                        dict(difficulty={"q2":4}),dict(final_min=-1),dict(paper_min=0.5)):
            with self.assertRaises(ValueError):
                self.race.configure(dict(self.race.plan, **changes),self.race.plan["revision"])

    def test_tight_deadline_prioritizes_review_and_respects_cutoff(self):
        self.create({"q1":[], "q2":[]})
        now=int(time.time())
        self.race.configure(dict(self.race.plan,deadline=now+24*3600,
                                 difficulty={"q1":1,"q2":3}),self.race.plan["revision"])
        self.finish(self.launch("general/审题"))
        uid=self.launch("q1/建模")
        for text in ("@codex-2 复算","已复算","已通过独立复算"):
            step=self.engine.tasks[uid]["steps"][0]
            self.engine.claim(step["agent"],step["key"])
            self.engine.post(step["agent"],"q1",step["key"],text)
        before=self.race.view()["schedule"]
        self.assertEqual(before["risk"],"正常")
        self.assertEqual(before["priority"][0],"q2/建模")
        with patch("contest.time.time",return_value=now+24*3600-60*before["parallel_min"]):
            tight=self.race.view()["schedule"]
            self.assertEqual(tight["risk"],"偏紧")
            self.assertEqual(tight["priority"][0],"q1/建模")
        with patch("contest.time.time",return_value=now+24*3600):
            closed=self.race.view()["schedule"]
            self.assertEqual(closed["risk"],"已截止")
            self.assertFalse(closed["priority"])
