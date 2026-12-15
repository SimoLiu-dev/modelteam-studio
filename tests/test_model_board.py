from pathlib import Path
import tempfile
import unittest

from store import MessageStore
from model_board import Board


class BoardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "project"
        (self.project / "results").mkdir(parents=True)
        self.path = self.project / "results/q1.csv"
        self.path.write_text("12")
        self.log = self.root / "log.jsonl"
        self.store = MessageStore(str(self.log))
        self.board = Board(self.project, self.root, self.store)
        self.req = self.store.add("user", "@claude 【第 1 问 · 求解】计算", channel="q1")
        self.store.add("claude", "@codex-1 请计算", channel="q1")
        self.store.add("claude", "【阶段汇总】其他", channel="q2")

    def decide(self, **kwargs):
        fields = dict(uid=self.req["uid"], summary=self.summary["uid"], decision="通过",
                      note="基线一致", files=["results/q1.csv"], revision=0)
        return self.board.decide(**dict(fields, **kwargs))

    def row(self):
        return self.board.view()["rows"][0]

    def test_actual_summary_and_restart(self):
        self.assertEqual(self.row()["status"], "进行中")
        self.summary = self.store.add("claude", "【阶段汇总】结果为 12", channel="q1")
        self.assertEqual(self.row()["status"], "待复核")
        self.decide()
        with self.assertRaises(ValueError):
            self.decide()
        self.board = Board(self.project, self.root, MessageStore(str(self.log)))
        self.assertEqual(self.row()["status"], "已通过")
        self.path.write_text("13")
        self.assertEqual(self.row()["status"], "文件变动")
        self.path.unlink()
        self.assertEqual(self.row()["status"], "文件变动")

    def test_feedback_and_stale(self):
        self.summary = self.store.add("claude", "【阶段汇总】不足", channel="q1")
        for files in (["../log.jsonl"], [], ["results/no.csv"]):
            with self.assertRaises(ValueError):
                self.decide(files=files)
        self.decide(files=[], decision="返工")
        self.assertEqual(self.row()["status"], "待返工")
        self.store.add("user", "@claude 【第 1 问 · 求解】重试", channel="q1")
        self.assertEqual(self.row()["status"], "进行中")
        with self.assertRaises(ValueError):
            self.decide(revision=1)

    def test_plain_chat_no_false_positive(self):
        self.store.add("claude", "这是派工，等其他人回报", channel="q1")
        self.assertEqual(self.row()["status"], "进行中")
        self.store.clear(channel="q1")
        self.assertEqual(self.board.view()["rows"], [])

    def test_large_auto_bound_review_can_be_reopened(self):
        from unittest.mock import patch
        self.summary = self.store.add("claude","【阶段汇总】",channel="q1")
        files = [f"results/q1_{i}.csv" for i in range(45)]
        for key in files:
            (self.project/key).write_text("x")
        with self.assertRaises(ValueError):
            self.decide(files=files)
        row = dict(self.board.rounds()[0],requested_at=1)
        with patch.object(self.board,"rounds",return_value=[row]), patch.object(
                self.board,"solver_info",return_value={"ok":True,"files":files}):
            self.decide(files=files)
        self.decide(files=files,revision=1,decision="返工",note="核对文件")
        self.assertEqual(self.row()["status"],"待返工")


    def test_question_folder(self):
        (self.project / "q1").mkdir()
        (self.project / "q1/solve.py").touch()
        self.assertIn("q1/solve.py", self.board.view()["files"])

    def test_summary_includes_facts_read_from_files(self):
        from unittest.mock import patch
        import mcp_bridge
        facts = {"scope":"本轮求解", "charts":[
                 {"name":"result_q1_a","audit":"risk","audit_note":"绘图表第 1 条与结果不符","verification":{"rows":4},"changed":[]},
                 {"name":"result_q1_b","audit":"ok"}, {"name":"raw_q1_x","audit":"wait"}],
                 "solver":{"ok":True,"rows":13,"metrics":{"max_residual":{"value":7.22e-16,"unit":"1"}}}}
        with patch.object(mcp_bridge,"model_board",self.board), patch.object(mcp_bridge,"store",self.store), \
             patch.object(mcp_bridge,"registry",None), patch.object(self.board,"summary_evidence",return_value=facts):
            mcp_bridge.chat_send("claude","【阶段汇总】核验意见",channel="q1")
        text = self.store.get_recent(1,"q1")[0]["text"]
        self.assertIn("max_residual = 7.22e-16 1",text)
        self.assertIn("results/q1_run.json",text)
        self.assertIn("1 张逐行核对一致，1 张异常，1 张待人工核对",text)
        self.assertIn("result_q1_a · 绘图表第 1 条与结果不符",text)
