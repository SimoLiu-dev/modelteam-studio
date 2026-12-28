import codecs
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from model_board import Board
import code_workspace as ide


class TestCodeWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("src", "inputs", "results"):
            (self.root/name).mkdir()
        self.board = Board(self.root, self.root, None)
        self.name = "src/q1_solve.py"
        self.path = self.root/self.name

    def call(self, action, name=None, **args):
        return ide.files(self.board, dict(action=action, path=name or self.name, **args))

    def test_create_save_conflict_and_delete(self):
        rev = self.call("save",text="x = 1")["revision"]
        self.assertEqual(rev,self.call("read")["revision"])
        for other in (None, "stale", ""):
            with self.assertRaises(HTTPException) as err:
                self.call("save",text="overwrite",revision=other)
            self.assertEqual(err.exception.status_code,409)
        self.assertEqual(self.path.read_bytes(),b"x = 1")
        self.path.unlink()
        with self.assertRaises(HTTPException):
            self.call("save",revision=rev,text="obsolete")
        self.assertFalse(self.path.exists())

    def test_bom_crlf_and_read_only(self):
        self.path.write_bytes(codecs.BOM_UTF8+b"x=2\r\n")
        result = self.call("read")
        self.assertEqual(result["text"],"x=2\r\n")
        self.assertTrue(result["editable"])
        self.call("save",revision=result["revision"],text="x=3\r\n")
        self.assertEqual(self.path.read_bytes(),codecs.BOM_UTF8+b"x=3\r\n")
        (self.root/"inputs/a.csv").write_text("x\n1\n")
        self.assertFalse(self.call("read","inputs/a.csv")["editable"])

    def test_unsafe_paths(self):
        for path in ("src/../x.py","../src/evil.py","src/CON.py","src/.env","src/nul.log.py",
                     "src/a.py:b.py","src/sub/a.py","inputs/a.py","results/data.csv",
                     "src\\a.py","src/app.bat","src/test.py.","src/COM1.py","src/C:/x.py"):
            with self.subTest(path=path), self.assertRaises(HTTPException):
                self.call("save",path,text="abc")

    def test_hardlinks(self):
        self.path.write_text("x")
        try:
            (self.root/"src/shadow.py").hardlink_to(self.path)
        except PermissionError:
            self.skipTest("No hardlink permission in this environment")
        self.assertNotIn(self.name,self.call("list")["files"])
        with self.assertRaises(HTTPException):
            self.call("save",text="x")
        self.assertEqual(self.path.read_text(),"x")

    def test_binary_and_limits(self):
        for data in (b"a\0b", b"a"*(ide.LIMIT+1)):
            self.path.write_bytes(data)
            with self.assertRaises(HTTPException):
                self.call("read")
        with self.assertRaises(HTTPException):
            self.call("save",text="大"*ide.LIMIT)
        for args in (dict(action="run"),dict(action="ask",question=" "),dict(action="recommend",selection="x"*9001)):
            with self.assertRaises(HTTPException):
                ide.prompt(args)

    def test_local_only(self):
        app = FastAPI()
        ide.install(app,self.board)
        client = TestClient(app)
        self.assertEqual(client.post("/api/code/files",json={"action":"list"}).status_code,403)
        local = TestClient(app,client=("127.0.0.1",12345))
        self.assertEqual(local.post("/api/code/files",json={"action":"list"}).status_code,200)
        with patch.object(ide,"suggest",return_value={"answer":"ok","code":""}):
            reply = local.post("/api/code/gpt",json={"action":"ask","question":"Q"})
            self.assertEqual(reply.json()["answer"],"ok")

    def test_room_quota_stops_gpt_before_model_call(self):
        from cooperation import Engine
        from store import MessageStore
        self.board.store=MessageStore(self.root/"messages.jsonl")
        e=self.board.engine=Engine(self.board)
        e.set_quota(dict(total=1,seats=dict.fromkeys(e.team["members"]),revision=0))
        app=FastAPI()
        ide.install(app,self.board)
        local=TestClient(app,client=("127.0.0.1",12345))
        with patch.object(ide,"suggest",return_value={"answer":"ok","code":""}) as suggest:
            for status in (200,429):
                self.assertEqual(local.post("/api/code/gpt",json={"action":"ask","question":"test"}).status_code,status)
            self.assertEqual(suggest.call_count,1)

    @patch.object(ide.shutil, "which", return_value="codex")
    def test_gpt_isolation(self, _):
        def run(cmd, **options):
            self.assertNotIn("PRIVATE",str(cmd))
            self.assertNotIn("DEEPSEEK_API_KEY",options["env"])
            self.assertNotIn("AGENTCHATTR_PROJECT_DIR",options["env"])
            self.assertIn("read-only",cmd)
            self.assertIn("--ignore-user-config",cmd)
            self.assertIn("--ephemeral",cmd)
            self.assertNotEqual(options["cwd"],self.root)
            self.assertNotIn(b"EXCLUDED",options["input"])
            self.assertIn(b"PRIVATE",options["input"])
            Path(cmd[cmd.index("--output-last-message")+1]).write_text(json.dumps(dict(answer="ok",code="x")))
            return subprocess.CompletedProcess(cmd,0)
        with patch.dict(os.environ,DEEPSEEK_API_KEY="dummy",AGENTCHATTR_PROJECT_DIR=str(self.root)), \
             patch.object(ide.subprocess,"run",side_effect=run):
            message = ide.prompt(dict(action="complete",before="PRIVATE",unknown="EXCLUDED"))
            self.assertEqual(ide.suggest(message)["code"],"x")

    def test_missing_cli_and_timeout(self):
        with patch.object(ide.shutil,"which",return_value=None), self.assertRaises(HTTPException) as err:
            ide.suggest("test")
        self.assertEqual(err.exception.status_code,503)
        with patch.object(ide.shutil,"which",return_value="codex"), \
             patch.object(ide.subprocess,"run",side_effect=subprocess.TimeoutExpired("codex",100)), \
             self.assertRaises(HTTPException) as err:
            ide.suggest("test")
        self.assertEqual(err.exception.status_code,504)
