import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI
from fastapi.testclient import TestClient
import room_io
from model_board import install
from store import MessageStore
from jobs import JobStore
from rules import RuleStore
from wrapper import _model_batches


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()  # Windows TEMP can contain an 8.3 alias.
        self.q=self.root/"codex-2_queue.jsonl"

    def test_recovery(self):
        room_io.enqueue(self.q,{"channel":"q1"})
        batch=room_io.take(self.q)
        room_io.enqueue(self.q,{"channel":"q2"})
        self.assertEqual(batch,room_io.take(self.q))
        room_io.finish(self.q,batch,"超时")
        app=FastAPI()
        install(app,self.root,self.root,MessageStore(str(self.root/"log.jsonl")))
        with TestClient(app) as c:
            f=c.get("/api/model-board").json()["failures"][0]
            self.assertEqual(f["channel"],"q1")
            for status in (200,409):
                self.assertEqual(c.post("/api/model-recovery",json={"action":"retry","id":f["id"]}).status_code,status)
        groups=_model_batches(room_io.take(self.q))
        self.assertEqual([json.loads(g[0])["channel"] for g in groups],["q2","q1"])
        for g in groups:
            room_io.finish(self.q,g)
        self.assertEqual(room_io.take(self.q),[])

    def test_concurrent(self):
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda i:room_io.enqueue(self.q,{"id":i}),range(24)))
        self.assertEqual(sorted(json.loads(s)["id"] for s in room_io.take(self.q)),list(range(24)))

    def test_failure_keeps_old(self):
        self.q.write_text("old")
        with patch("room_io.os.replace",side_effect=OSError):
            with self.assertRaises(OSError):
                room_io.atomic(self.q,"new")
        self.assertEqual(self.q.read_text(),"old")

    def test_quarantine(self):
        self.q.write_text("{")
        JobStore(str(self.q))
        self.assertEqual(next(self.root.glob("*.corrupt-*")).read_text(),"{")

    def test_bad_config(self):
        self.q.write_text("{")
        with self.assertRaises(ValueError):
            room_io.write_config(self.q,{})
        self.assertEqual(self.q.read_text(),"{")

    def test_epoch(self):
        r=RuleStore(str(self.q))
        r.set_remind()
        self.assertEqual(RuleStore(str(self.q)).epoch,r.epoch)

    def test_paths(self):
        with patch.dict("os.environ",AGENTCHATTR_MODEL_PROJECT=str(self.root)):
            self.assertIsNone(room_io.local_path("../outside",{}))
            self.assertEqual(room_io.local_path("figures/x.png",{}),self.root/"figures/x.png")


    def test_role_session(self):
        import app
        server=FastAPI()
        @server.get("/api/roles")
        def get_roles(): return {}
        @server.post("/api/roles/{name}")
        def set_role(name:str): return {"ok":True}
        with patch.object(app,"app",server), patch.object(app,"session_token","token"):
            app._install_security_middleware("token",{})
            with TestClient(server) as client:
                self.assertEqual(client.get("/api/roles").status_code,200)
                self.assertEqual(client.post("/api/roles/test").status_code,403)
                self.assertEqual(client.post("/api/roles/test",headers={"X-Session-Token":"token"}).status_code,200)

    def test_committed_dispatch_prevents_retry(self):
        import os
        import sys
        from wrapper import run_leader_turn
        log = self.root / "log.jsonl"
        store = MessageStore(str(log))
        wake = store.add("user", "task", channel="q1")
        store.add("claude", "unrelated", channel="q2")
        delivery = room_io.Delivery(log,"claude","q1",[{"message_id":wake["id"]}])
        self.assertFalse(delivery.sent())
        store.add("claude","sent",channel="q1")
        with tempfile.TemporaryFile() as output, patch("wrapper.subprocess.Popen") as popen:
            self.assertEqual(run_leader_turn([sys.executable], self.root, os.environ, "task",
                                            output, 1, delivery),0)
            popen.assert_not_called()

    def test_dispatched_turn_releases_slot(self):
        import os
        import sys
        from wrapper import run_leader_turn
        log = self.root / "log.jsonl"
        store = MessageStore(str(log))
        wake = store.add("user", "task", channel="q1")
        row = json.dumps({"id":wake["id"]+1,"sender":"claude","channel":"q1","type":"chat"})
        code = ("from pathlib import Path\nimport time\n"
                f"with Path({str(log)!r}).open('a',encoding='utf8') as log: log.write({row!r}+'\\n')\n"
                "time.sleep(60)\n")
        delivery = room_io.Delivery(log,"claude","q1",[{"message_id":wake["id"]}])
        with tempfile.TemporaryFile() as output:
            self.assertEqual(run_leader_turn([sys.executable,"-c",code],self.root,os.environ,
                                            "task",output,8,delivery),0)
        self.assertTrue(delivery.sent())

    def test_two_seat_summary_matches_current_assignment_and_wake(self):
        log = self.root / "summary.jsonl"
        store = MessageStore(str(log))
        store.add("user","@codex-1 核对方差",channel="q1")
        store.add("codex-2","@codex-1 旧回报",channel="q1")
        store.add("codex-1","@codex-2 请按定义核对",channel="q1")
        wrong = store.add("codex-2","@codex-1 仅其他频道的回报",channel="q2")
        report = store.add("codex-2","@codex-1 均值为 6，总体方差为 5",channel="q1")
        ready = lambda wake: room_io.peer_report_ready(log,"q1","codex-1","codex-2",[{ "message_id":wake["id"]}])
        self.assertFalse(ready(wrong))
        self.assertTrue(ready(report))
        store.add("codex-1","【阶段汇总】方差为 5",channel="q1")
        self.assertFalse(ready(report))
        store.add("user","@codex-1 下一轮",channel="q1")
        self.assertFalse(ready(report))

    def test_required_summary_retries_a_clean_exit_without_a_post(self):
        import os
        import sys
        from wrapper import run_leader_turn
        log = self.root / "summary.jsonl"
        store = MessageStore(str(log))
        wake = store.add("codex-2","@codex-1 总体方差为 5",channel="q1")
        row = dict(id=wake["id"]+1,sender="codex-1",channel="q1",type="chat",text="【阶段汇总】复核通过")
        flag = self.root/"first-turn"
        code = (
            "from pathlib import Path\n"
            f"first=Path({str(flag)!r})\n"
            "if first.exists():\n"
            f"    with Path({str(log)!r}).open('a',encoding='utf8') as f: f.write({json.dumps(row)!r}+'\\n')\n"
            "else:\n"
            "    first.touch()\n"
        )
        delivery = room_io.Delivery(log,"codex-1","q1",[{"message_id":wake["id"]}],required_prefix="【阶段汇总】")
        with tempfile.TemporaryFile() as output:
            run_leader_turn([sys.executable,"-c",code],self.root,os.environ,"task",output,8,delivery)
        self.assertTrue(delivery.sent())
        self.assertTrue(flag.exists())

    def test_api_retries_only_transient_errors(self):
        import http.client
        from urllib.error import HTTPError
        from wrapper_api import request_completion
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"ok"}}]}'
        with patch("wrapper_api.urllib.request.urlopen",side_effect=[http.client.IncompleteRead(b''),response]) as call, \
             patch("wrapper_api.time.sleep"):
            self.assertEqual(request_completion("request",3),"ok")
            self.assertEqual(call.call_count,2)
        with patch("wrapper_api.urllib.request.urlopen",side_effect=HTTPError("url",401,"no",{},None)) as call:
            with self.assertRaises(HTTPError):
                request_completion("request",3)
            self.assertEqual(call.call_count,1)
