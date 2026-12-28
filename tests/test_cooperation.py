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

    def test_room_quota_survives_restart_and_preserves_used_counts(self):
        e=self.engine()
        settings=dict(total=2,seats={"codex-1":1,"codex-2":None},revision=0)
        e.set_quota(settings)
        self.start(e)
        self.send(e,"codex-1","@codex-2 独立计算")
        self.send(e,"codex-2","结果 7")
        self.assertIsNone(e.claim("codex-1",self.take("codex-1")))
        self.assertEqual(e.usage()["used"],2)
        e=self.engine()
        self.assertEqual(e.usage()["remaining"],0)
        with self.assertRaises(ValueError):
            e.set_quota(settings)
        for cap in (False,-1,10001,2.5):
            with self.assertRaises(ValueError):
                e.set_quota(dict(settings,revision=1,total=cap))
        e.set_quota(dict(settings,revision=1,total=5))
        self.assertEqual(e.usage()["remaining"],3)
        with self.assertRaisesRegex(ValueError,"codex-1"):
            e.check_quota("codex-1")
        e.set_quota(dict(settings,revision=2,reset=True))
        self.assertEqual(e.usage()["used"],0)
        self.assertEqual(next(iter(e.tasks.values()))["used"],2)

    def test_room_last_claim_concurrency(self):
        from concurrent.futures import ThreadPoolExecutor
        e=self.engine()
        e.set_quota(dict(total=1,seats=dict.fromkeys(e.team["members"]),revision=0))
        for q in ("q1","q2"):
            self.start(e,q)
        keys=[self.take("codex-1") for i in range(2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed=list(pool.map(lambda k:e.claim("codex-1",k),keys))
        self.assertEqual(sum(bool(x) for x in claimed),1)
        self.assertEqual(e.usage()["remaining"],0)
        self.assertEqual(sum(t["used"] for t in e.tasks.values()),1)

    def test_direct_and_managed_turns_share_one_meter(self):
        e=self.engine()
        e.set_quota(dict(total=2,seats={"codex-1":1,"codex-2":None},revision=0))
        e.direct_claim("codex-1")
        e=self.engine()
        with self.assertRaisesRegex(ValueError,"codex-1"):
            e.direct_claim("codex-1")
        e.direct_claim("editor-gpt")
        self.assertEqual(e.usage()["counts"],{"codex-1":1,"editor-gpt":1})
        self.start(e)
        self.assertIsNone(e.claim("codex-1",self.take("codex-1")))
        self.assertEqual(e.usage()["remaining"],0)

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

    def test_two_seat_targeted_rework_rechecks_before_summary(self):
        e = self.engine()
        e.configure(dict(e.limits, reworks=1))
        self.start(e)
        self.send(e, "codex-1", "@codex-2 复核")
        self.send(e, "codex-2", "【阻塞】算错")
        self.send(e, "codex-1", "【返工】@codex-2 检查分母")
        self.assertEqual(e.view()[0]["phase"], "返工")
        self.assertFalse(self.board.rounds()[0]["summary"])
        key = self.take("codex-2")
        self.assertIn("检查分母", e.claim("codex-2", key)["prompt"])
        e.post("codex-2", "q1", key, "已修正")
        self.send(e, "codex-1", "已复算")
        self.assertEqual(e.view()[0]["blocked"], [])
        self.assertEqual(self.board.view()["rows"][0]["quality"]["score"], 60)
        self.assertEqual(e.view()[0]["used"], 5)

    def test_reviewer_rework_and_restart(self):
        e = self.engine((1,1,1))
        e.configure(dict(e.limits, reworks=1))
        uid = self.start(e)
        self.send(e,"claude","@codex 计算 @deepseek 反例")
        self.send(e,"codex","7")
        self.send(e,"deepseek","边界检查")
        self.send(e,"deepseek","【返工】@codex 补充样本量")
        e = self.engine((1,1,1))
        e.control(uid, "resume")
        self.take("codex")  # revoked pre-restart wake
        self.send(e,"codex","样本量 3")
        self.assertEqual(e.view()[0]["phase"],"交叉复核")
        self.send(e,"deepseek","【返工】@codex 仍缺失")
        self.assertEqual(e.view()[0]["phase"],"汇总")
        self.send(e,"claude","保留意见")
        self.assertTrue(self.board.view()["rows"][0]["quality"]["issues"])
        self.assertEqual(e.view()[0]["reworks"],1)

    def test_file_conflict_same_dispatch_and_parallel_channels(self):
        e = self.engine((2,1,0))
        uid = self.start(e)
        dispatch = "@codex-1 写 @codex-2 查\n【写入 @codex-1】src/test.py"
        self.send(e,"claude",dispatch+"\n【写入 @codex-2】SRC/Test.py")
        self.assertEqual(e.view()[0]["state"],"待处理")
        self.assertIn("写入冲突",e.view()[0]["steps"][0]["reason"])
        self.assertFalse((self.root/"codex-1_queue.jsonl").exists())
        e.control(uid,"retry","claude")
        self.send(e,"claude",dispatch)
        self.start(e,"q2")
        self.send(e,"claude",dispatch,"q2")
        self.assertEqual(e.view()[0]["state"],"待处理")
        key = self.take("codex-1")
        self.assertNotIn("SRC/Test.py", e.claim("codex-1",key)["prompt"])

    def test_handoff_checks_review_revision_and_files(self):
        e = self.engine()
        uid = self.start(e)
        self.send(e,"codex-1","@codex-2 复核")
        self.send(e,"codex-2","7")
        msg = self.send(e,"codex-1","均值通过")
        path = self.root/"evidence.md"
        path.write_text("7")
        self.board.decide(uid,msg["uid"],0,"通过","人工复核",["evidence.md"])
        self.assertEqual(self.board.view()["rows"][0]["quality"]["score"],100)
        with self.assertRaises(ValueError):
            self.board.handoff(uid,0)
        path.write_text("9")
        with self.assertRaises(ValueError):
            self.board.handoff(uid,1)
        path.write_text("7")
        child = self.board.handoff(uid,1)
        with self.assertRaises(ValueError):
            self.board.handoff(uid,1)
        self.assertEqual(e.view()[0]["uid"],child)
        self.assertEqual(e.view()[0]["stage"],"求解")
        path.write_text("9")
        self.assertIsNone(e.claim("codex-1",self.take("codex-1")))
        self.assertIn("evidence.md",e.view()[0]["steps"][0]["reason"])
        path.write_text("7")
        e.control(child,"retry","codex-1")
        key = self.take("codex-1")
        job = e.claim("codex-1",key)
        self.assertIn("人工复核",job["prompt"])
        self.assertIn("evidence.md",job["prompt"])
        self.assertEqual(self.board.rounds()[0]["stage"],"求解")
        e.post("codex-1","q1",key,"@codex-2 复算")
        self.send(e,"codex-2","核对结果为 7")
        key = self.take("codex-1")
        e.claim("codex-1",key)
        path.write_text("8")
        e.post("codex-1","q1",key,"已核验")
        row = self.board.view()["rows"][0]
        self.assertIn("交接文件已变化", " ".join(row["quality"]["issues"]))

    def test_file_revision_conflict_during_manual_review(self):
        e = self.engine()
        uid = self.start(e)
        self.send(e, "codex-1", "@codex-2 复核")
        self.send(e, "codex-2", "7")
        msg = self.send(e, "codex-1", "结论一致")
        path = self.root / "check.md"
        path.write_text("old")
        versions = self.board.review_versions()
        path.write_text("new content")
        with self.assertRaisesRegex(ValueError, "check.md"):
            self.board.decide(uid,msg["uid"],0,"通过","核验",["check.md"],versions)
        self.assertEqual(self.board.view()["rows"][0]["status"], "待复核")
        self.board.decide(uid,msg["uid"],0,"通过","核验",["check.md"],self.board.review_versions())

    def test_rework_disabled_on_legacy_budget(self):
        e = self.engine()
        e.configure(dict(turns=10,minutes=10,retries=0))
        self.start(e)
        self.send(e,"codex-1","@codex-2 复核")
        self.send(e,"codex-2","可疑结果")
        self.send(e,"codex-1","【返工】@codex-2 重算")
        self.assertEqual(e.view()[0]["reworks"],0)
        self.assertEqual(e.view()[0]["state"],"待复核")
        self.assertEqual(e.view()[0]["blocked"],["codex-1"])
        self.assertFalse(room_io.take(self.root/"codex-2_queue.jsonl"))

    def test_older_snapshot_without_message_plan(self):
        e = self.engine()
        uid = self.start(e)
        self.send(e,"codex-1","@codex-2 推导")
        self.send(e,"codex-2","7")
        self.send(e,"codex-1","核算一致")
        path = self.root / "cooperation" / ("task-" + uid + ".json")
        task = json.loads(path.read_text("utf8"))
        del task["events"][0]["metadata"]["plan"]
        path.write_text(json.dumps(task), "utf8")
        self.store.clear(channel="q1")
        self.engine((2,1,1))
        result = self.board.view()["rows"][0]
        self.assertEqual(result["quality"]["score"], 60)

    def test_rework_reserves_new_file_and_rejects_cross_channel_overlap(self):
        engine = self.engine()
        engine.configure(dict(engine.limits, reworks=1))
        uid = self.start(engine)
        self.send(engine, "codex-1", "@codex-2 只读")
        self.send(engine, "codex-2", "原版结果 21")
        self.start(engine, "q2")
        summary = self.take("codex-1")
        engine.claim("codex-1", summary)
        self.send(engine, "codex-1", "@codex-2 修正\n【写入 @codex-2】src/a.py", "q2")
        engine.post("codex-1", "q1", summary, "【返工】@codex-2 修正\n【写入 @codex-2】SRC/A.py")
        self.assertEqual(engine.tasks[uid]["state"], "待处理")
        self.assertIn("写入冲突", engine.tasks[uid]["steps"][0]["reason"])
        self.assertEqual(engine.tasks[uid].get("reworks", 0), 0)
        engine.control(uid, "retry", "codex-1")
        self.send(engine, "codex-1", "【返工】@codex-2 修正\n【写入 @codex-2】src/b.py")
        self.assertEqual(engine.tasks[uid]["owners"], {"src/b.py":"codex-2"})

    def test_report_hash_survives_restart_and_prevents_silent_replacement(self):
        engine = self.engine()
        uid = self.start(engine)
        self.send(engine, "codex-1", "@codex-2 制表\n【写入 @codex-2】Score.csv")
        out = self.root / "Score.csv"
        out.write_text("14")
        self.send(engine, "codex-2", "已交付")
        out.write_text("21")
        key = self.take("codex-1")
        self.assertIn("回报后变动", engine.claim("codex-1", key)["prompt"])
        msg = engine.post("codex-1", "q1", key, "已复查")
        self.store.clear(channel="q1")
        self.engine()
        row = self.board.view()["rows"][0]
        self.assertIn("回报后变动", " ".join(row["quality"]["issues"]))
        with self.assertRaisesRegex(ValueError, "回报后变动"):
            self.board.decide(uid, msg["uid"], 0, "通过", "已核验", [])
        out.write_text("14")
        self.board.decide(uid, msg["uid"], 0, "通过", "已复算", [])
        self.assertIn("Score.csv", self.board.view()["rows"][0]["evidence"])

    def test_missing_declared_output_can_be_repaired_and_other_changes_are_visible(self):
        engine = self.engine()
        engine.configure(dict(engine.limits, reworks=1))
        self.start(engine)
        self.send(engine, "codex-1", "@codex-2 制表\n【写入 @codex-2】q1.csv")
        self.send(engine, "codex-2", "完成")
        key = self.take("codex-1")
        self.assertIn("未交付", engine.claim("codex-1",key)["prompt"])
        engine.post("codex-1", "q1", key, "【返工】@codex-2 补齐文件")
        (self.root/"q1.csv").write_text("14")
        (self.root/"other.md").write_text("extra")
        self.send(engine, "codex-2", "补齐")
        self.send(engine, "codex-1", "复核一致")
        row = self.board.view()["rows"][0]
        self.assertFalse(row["quality"]["issues"])
        self.assertEqual(row["deliveries"][0]["status"], "一致")
        self.assertEqual(row["unplanned"], ["other.md"])

    def test_rework_rejects_stealing_another_seats_output(self):
        engine = self.engine((1,1,1))
        engine.configure(dict(engine.limits, reworks=1))
        self.start(engine)
        self.send(engine,"claude","@codex 校验 @deepseek 复算\n【写入 @claude】paper.md")
        self.send(engine,"codex","发现问题")
        self.send(engine,"deepseek","问题")
        self.send(engine,"deepseek","【返工】@codex 请修正\n【写入 @codex】paper.md")
        self.assertEqual(engine.view()[0]["state"], "待处理")
        self.assertEqual(engine.view()[0]["owners"], {"paper.md":"claude"})
        self.assertFalse(room_io.take(self.root/"codex_queue.jsonl"))

    def test_modified_receipt_is_replaced_only_by_assigned_rework(self):
        engine = self.engine()
        engine.configure(dict(engine.limits, reworks=1))
        self.start(engine)
        self.send(engine,"codex-1","@codex-2 计算\n【写入 @codex-2】q1.md")
        path = self.root / "q1.md"
        path.write_text("21")
        self.send(engine,"codex-2","21")
        self.send(engine,"codex-1","【返工】@codex-2 改为总体方差\n【写入 @codex-2】q1.md")
        path.write_text("14")
        self.send(engine,"codex-2","14")
        self.send(engine,"codex-1","复核通过")
        row = self.board.view()["rows"][0]
        self.assertEqual(row["deliveries"][0]["sha256"], self.board.digest(path))
        self.assertEqual(row["quality"]["issues"], [])
        path.unlink()
        self.assertEqual(self.board.view()["rows"][0]["deliveries"][0]["status"], "回报后缺失")

    def test_handoff_artifacts_reserved_read_only(self):
        engine = self.engine()
        uid = self.start(engine)
        self.send(engine,"codex-1","@codex-2 编写方案\n【写入 @codex-2】model.md")
        (self.root/"model.md").write_text("approved")
        self.send(engine,"codex-2","方案已存")
        msg = self.send(engine,"codex-1","通过")
        self.board.decide(uid,msg["uid"],0,"通过","",[])
        self.board.handoff(uid,1)
        self.send(engine,"codex-1","@codex-2 修改\n【写入 @codex-2】MODEL.md")
        self.assertEqual(engine.view()[0]["state"],"待处理")
        self.assertIn("只读证据",engine.view()[0]["steps"][0]["reason"])
