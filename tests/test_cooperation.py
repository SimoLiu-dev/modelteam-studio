import json
import tempfile
import unittest
from pathlib import Path

from model_board import Board
from store import MessageStore
from team_roles import plan
import room_io


class CooperationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = MessageStore(str(self.root / "agentchattr_log.jsonl"))

    def engine(self, counts=(2,0,0), overrides=None):
        from cooperation import Engine
        self.board = Board(self.root, self.root, self.store, plan(counts, overrides=overrides)[1])
        self.board.engine = Engine(self.board)
        return self.board.engine

    def start(self, engine, ch="q1"):
        return engine.start("user", f"@{engine.team['leader']} 【{ch} · 建模】检验均值", ch)

    def take(self, name):
        path = self.root / (name + "_queue.jsonl")
        rows = room_io.take(path)
        self.assertTrue(rows, name)
        item = json.loads(rows[0])
        room_io.finish(path, rows[:1])
        return item["turn_id"]

    def send(self, e, name, text, ch="q1"):
        key = self.take(name)
        self.assertIn("检验均值", e.claim(name, key)["prompt"])
        return e.post(name, ch, key, text)

    def test_two_seat_persistence_and_human_review(self):
        e = self.engine()
        self.assertIsNone(e.start("user","@codex-1 普通聊天","q1"))
        uid = self.start(e)
        self.send(e,"codex-1","@codex-2 独立计算")
        self.send(e,"codex-2","结果 7")
        self.assertEqual(e.view()[0]["phase"],"汇总")
        msg = self.send(e,"codex-1","二次核算，均值 7")
        self.assertTrue(msg["text"].startswith("【阶段汇总】"))
        self.store.clear(channel="q1")
        e = self.engine()
        row = self.board.view()["rows"][0]
        self.assertEqual((row["uid"],row["status"],row["responses"]),(uid,"待复核",["codex-2"]))
        self.board.decide(uid,msg["uid"],0,"通过","已核验",[])
        self.assertEqual(self.board.view()["rows"][0]["status"],"已通过")
        self.assertEqual(e.view()[0]["used"],3)

    def test_four_seat_dedup_and_independent_review(self):
        e = self.engine((2,1,1))
        self.start(e)
        self.send(e,"claude","@codex-1 推导 @codex-2 编程 @deepseek 反例")
        key = self.take("codex-2")
        self.assertIsNone(e.claim("codex-1",key))
        e.claim("codex-2",key)
        with self.assertRaises(ValueError):
            e.post("codex-2","q2",key,"跨频道")
        e.post("codex-2","q1",key,"7")
        with self.assertRaises(ValueError):
            e.post("codex-2","q1",key,"重复")
        self.send(e,"deepseek","反例分析")
        self.assertFalse(room_io.take(self.root/"claude_queue.jsonl"))
        self.send(e,"codex-1","公式")
        self.assertEqual(e.view()[0]["phase"],"交叉复核")
        self.send(e,"deepseek","两个结果一致")
        self.send(e,"claude","【阶段汇总】7")
        self.assertEqual(len([m for m in self.store.get_recent() if m["text"].startswith("【阶段汇总】")]),1)
        self.assertFalse(room_io.take(self.root/"claude_queue.jsonl"))

    def test_manual_leader_parallel_and_resume(self):
        e = self.engine((1,1,1),{"leader":"deepseek"})
        uid = self.start(e)
        self.start(e,"q2")
        key = self.take("deepseek")
        e.claim("deepseek",key)
        e.control(uid,"pause")
        with self.assertRaises(ValueError):
            e.post("deepseek","q1",key,"@codex @claude")
        self.send(e,"deepseek","@codex 计算 @claude 推导","q2")
        e.control(uid,"resume")
        self.send(e,"deepseek","@codex 计算 @claude 推导")
        e.control(uid,"stop")
        self.assertEqual({x["channel"]:x["state"] for x in e.view()},{"q1":"已终止","q2":"运行中"})
        with self.assertRaises(ValueError):
            e.control(uid,"resume")

    def test_retry_only_failed_step_and_budget(self):
        e = self.engine()
        uid = self.start(e)
        self.send(e,"codex-1","@codex-2 求解")
        self.send(e,"codex-2","已完成")
        for i in range(2):
            key=self.take("codex-1")
            e.claim("codex-1",key)
            e.fail("codex-1",key,"未提交回报",True)
        self.assertEqual(e.view()[0]["state"],"待处理")
        self.assertFalse(room_io.take(self.root/"codex-2_queue.jsonl"))
        e.control(uid,"retry","codex-1")
        self.send(e,"codex-1","已核查")
        self.assertEqual(e.view()[0]["state"],"待复核")
        self.assertEqual(e.view()[0]["used"],5)

    def test_restart_stale_turn_and_quota(self):
        e = self.engine()
        uid=self.start(e)
        with self.assertRaises(ValueError):
            self.start(e)
        key=self.take("codex-1")
        e.claim("codex-1",key)
        e=self.engine()
        self.assertEqual(e.view()[0]["state"],"已暂停")
        self.assertIsNone(e.claim("codex-1",key))
        e.control(uid,"resume")
        key=self.take("codex-1")
        e.claim("codex-1",key)
        e.fail("codex-1",key,"额度受限",False)
        self.assertEqual(e.view()[0]["state"],"待处理")
        self.assertFalse(room_io.take(self.root/"codex-1_queue.jsonl"))

    def test_mailboxes_do_not_merge_managed_wakes(self):
        from wrapper_api import queue_batch
        from wrapper import _model_batches
        lines=[json.dumps(dict(channel="q1",turn_id=k)) for k in ("a","b")]
        lines.append(json.dumps(dict(channel="q1")))
        self.assertEqual(queue_batch(lines),lines[:1])
        self.assertEqual(queue_batch(lines[::-1]),lines[-1:])
        self.assertEqual(len(_model_batches(lines)),3)

    def test_durable_delivery_needs_exact_turn_and_channel(self):
        log=self.root/"agentchattr_log.jsonl"
        delivery=room_io.Delivery(log,"claude","q1",[{"turn_id":"a","message_id":0}])
        self.store.add("user","test",channel="q1")
        self.store.add("claude","other",channel="q1",metadata={"turn_id":"b"})
        self.assertFalse(delivery.sent())
        self.store.add("claude","ok",channel="q1",metadata={"turn_id":"a"})
        self.assertTrue(delivery.sent())

    def test_mcp_scoped_writes_and_summary_evidence(self):
        import mcp_bridge
        from unittest.mock import patch
        e=self.engine()
        self.start(e)
        for name,body in [("codex-1","@codex-2 核对"),("codex-2","均值 7"),("codex-1","【阶段汇总】复核一致")]:
            key=self.take(name)
            e.claim(name,key)
            with patch.object(mcp_bridge,"model_board",self.board),patch.object(mcp_bridge,"store",self.store), \
                 patch.object(mcp_bridge,"_authenticated_instance",return_value={"name":name}):
                def send():
                    return mcp_bridge.chat_send(name,"【协作·"+key+"】"+body,channel="q1")
                self.assertIn("Sent",send())
                self.assertIn("Error",send())
        self.assertEqual(len(self.store.get_recent()),4)
        self.assertIn("本机文件核验",self.store.get_recent()[-1]["text"])

    def test_expiry_budget_and_stale_controls(self):
        from unittest.mock import patch
        e=self.engine()
        e.configure({"turns":3,"minutes":1,"retries":0})
        uid=self.start(e)
        key=self.take("codex-1")
        rev=e.view()[0]["updated"]
        e.claim("codex-1",key)
        with self.assertRaises(ValueError):
            e.control(uid,"stop",revision=rev)
        with patch("cooperation.time.time",return_value=e.view()[0]["deadline"]+1):
            self.assertEqual(e.view()[0]["state"],"已暂停")
        e.control(uid,"resume")
        self.send(e,"codex-1","@codex-2 核对")
        self.send(e,"codex-2","7")
        self.assertIsNone(e.claim("codex-1",self.take("codex-1")))
        self.assertEqual(e.view()[0]["state"],"待处理")
        e.control(uid,"extend")
        e.control(uid,"retry","codex-1")
        self.send(e,"codex-1","完成")
        self.assertEqual(e.view()[0]["used"],4)

    def test_summary_takeover_rejects_old_leader(self):
        e=self.engine()
        uid=self.start(e)
        self.send(e,"codex-1","@codex-2 复算")
        self.send(e,"codex-2","7")
        old=self.take("codex-1")
        e.claim("codex-1",old)
        e.fail("codex-1",old,"额度不足")
        e.control(uid,"takeover","codex-2")
        with self.assertRaises(ValueError):
            e.post("codex-1","q1",old,"旧汇总")
        new=self.take("codex-2")
        self.assertEqual(e.claim("codex-2",new)["team"]["leader"],"codex-2")
        msg=e.post("codex-2","q1",new,"核验了均值")
        row=self.board.rounds()[0]
        self.assertEqual((row["leader"],row["summary"]),("codex-2",msg["uid"]))
        self.assertEqual(e.team["leader"],"codex-1")

    def test_peer_only_gets_dispatch_not_previous_reports(self):
        e=self.engine((1,1,1))
        self.start(e)
        self.send(e,"claude","@codex 公式 @deepseek 反例")
        self.send(e,"codex","前一位的独立结论")
        job=e.claim("deepseek",self.take("deepseek"))
        self.assertNotIn("前一位的独立结论",job["prompt"])

    def test_quoted_stage_and_mismatched_question(self):
        e=self.engine()
        self.assertIsNone(e.start("user","解释这个模板 @codex-1 【q1 · 建模】", "q1"))
        with self.assertRaises(ValueError):
            e.start("user","@codex-1 【q2 · 求解】任务","q1")
        self.assertEqual(e.view(),[])

    def test_recover_first_message_before_snapshot(self):
        from unittest.mock import patch
        e = self.engine()
        with patch.object(e, "_schedule", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.start(e)
        e = self.engine((1,1,0))
        task = e.view()[0]
        self.assertEqual((task["state"], task["leader"]), ("已暂停", "codex-1"))
        with self.assertRaises(ValueError):
            e.control(task["uid"], "resume")
        e = self.engine()
        e.control(task["uid"], "resume")
        self.send(e, "codex-1", "@codex-2 计算")

    def test_recover_summary_before_snapshot(self):
        from unittest.mock import patch
        e = self.engine()
        self.start(e)
        self.send(e,"codex-1","@codex-2 核对")
        self.send(e,"codex-2","7")
        key = self.take("codex-1")
        e.claim("codex-1",key)
        with patch.object(e, "_accept", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                e.post("codex-1","q1",key,"核对通过")
        e = self.engine()
        self.assertEqual(e.view()[0]["state"], "待复核")
        self.assertFalse(room_io.take(self.root/"codex-1_queue.jsonl"))
        self.assertEqual(len(self.board.rounds()),1)

    def test_example_in_chat_is_not_a_stage(self):
        self.engine()
        self.store.add("user","解释模板 @codex-1 【q1 · 建模】",channel="q1")
        self.assertFalse(self.board.rounds())

    def test_duplicate_claim_and_old_generation(self):
        e=self.engine()
        uid=self.start(e)
        key=self.take("codex-1")
        e.claim("codex-1",key)
        self.assertIsNone(e.claim("codex-1",key))
        self.assertEqual(e.view()[0]["state"],"待处理")
        e.control(uid,"retry","codex-1")
        with self.assertRaises(ValueError):
            e.post("codex-1","q1",key,"@codex-2 过期")
        self.send(e,"codex-1","@codex-2 计算")
        self.assertEqual(e.view()[0]["phase"],"执行")
