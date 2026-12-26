"""End-to-end delivery with real solver replay and a tiny verified figure."""
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fastapi import HTTPException
import base64

import cooperation
import delivery
import delivery_report as report
import knowledge
import programmer
import team_roles
from model_board import Board
from store import MessageStore


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        p = self.project = self.base/"project"
        for folder in ["inputs","src","results","figures"]:
            (p/folder).mkdir(parents=True)
        team = team_roles.plan((2,0,0))[1]
        b = self.board = Board(p,self.base,MessageStore(self.base/"chat.jsonl"),team)
        b.engine = cooperation.Engine(b)
        b.review_online = lambda: team["members"]
        b.knowledge = knowledge.Library(self.base)
        (p/"inputs/value.txt").write_text("2")
        cfg = dict(goal="计算平方",seed=42,timeout=300,inputs=["inputs/value.txt"],formula=False)
        (self.base/"programmer-q1.json").write_text(json.dumps(dict(config=cfg,revision=1)),"utf8")
        mock = patch.object(programmer,"ENV",Path(sys.executable))
        mock.start()
        self.addCleanup(mock.stop)

    def test_summary_problem_is_separate_from_operator_instructions(self):
        summary="".join("【"+h+"】正文" for h in delivery.HEADINGS)
        self.assertEqual(report.sections(summary+"【问题重述】求最佳调度。")["问题重述"],"求最佳调度。")
        with self.assertRaisesRegex(ValueError,"派工"):
            report.sections(summary+"【问题重述】仅一次派工")

    def test_guards(self):
        with self.assertRaisesRegex(ValueError,"配置已更新"):
            delivery.launch(self.board,"q1",0)
        self.board.review_online = lambda: []
        with self.assertRaisesRegex(ValueError,"上线"):
            delivery.launch(self.board,"q1",1)
        with self.assertRaisesRegex(ValueError,"缺少章节"):
            report.sections("【题名】仅题名")

    def test_api_does_not_launch_twice(self):
        app = FastAPI()
        delivery.install(app,self.board)
        with TestClient(app) as client:
            path = "/api/delivery/q1"
            self.assertEqual(client.get(path).json()["state"],"未开始")
            self.assertEqual(client.post(path,json=dict(revision=True)).status_code,422)
            first = client.post(path,json=dict(revision=1)).json()
            self.assertEqual(client.post(path,json=dict(revision=1)).status_code,409)
            self.assertEqual(client.get(path).json()["uid"],first["uid"])
            self.assertEqual(len(self.board.engine.tasks),1)

    def test_replay_to_word_and_stale_evidence(self):
        p,b = self.project,self.board
        b.knowledge.ingest("method.txt",b"independent check")
        b.knowledge.enable(True)
        b.knowledge.link("q1",1,1,"md",True)
        uid = delivery.launch(b,"q1",1)
        def send(who,text):
            key = b.engine.tasks[uid]["steps"][0]["key"]
            self.assertIn("自动交付",b.engine.claim(who,key)["prompt"])
            b.engine.post(who,"q1",key,text)
        send("codex-1","@codex-2 求解并绘图")
        (p/"src/q1_solve.py").write_text(
            "from pathlib import Path\nn=int(Path('inputs/value.txt').read_text())\n"
            "Path('results/q1_results.csv').write_text('id,y\\n1,'+str(n*n)+'\\n')")
        (p/"src/q1_check.py").write_text(
            "from pathlib import Path\nassert '1,4' in Path('results/q1_results.csv').read_text()\n"
            """Path('results/q1_metrics.json').write_text('{"square":{"value":4,"unit":"units"}}')""")
        subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/"solver.py"),
                        "q1","--input","inputs/value.txt"],cwd=p,check=True)
        (p/"src/q1_plot.py").write_text("# fixture")
        name="figures/result_q1_main"
        table=p/(name+".csv")
        table.write_text("id,y\n1,4\n")
        def hashes(names):
            return {k:hashlib.sha256((p/k).read_bytes()).hexdigest() for k in names}
        for suffix in [".png","_preview.png","_grayscale.png","_grayscale_preview.png"]:
            (p/(name+suffix)).write_bytes(base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        for ext in [".pdf",".svg"]:
            (p/(name+ext)).write_bytes(b"fixture")
        manifest=dict(dpi=400,claim="Square",note="value",sources=hashes(["src/q1_plot.py","results/q1_results.csv"]),
                      outputs=hashes([f.relative_to(p).as_posix() for f in (p/"figures").iterdir()]),
                      verification=dict(source="results/q1_results.csv",keys=["id"],columns=["y"],rows=1))
        (p/(name+".json")).write_text(json.dumps(manifest))
        send("codex-2","计算完成")
        with patch.object(delivery,"schedule") as schedule:
            send("codex-1","".join("【"+h+"】正文" for h in delivery.HEADINGS))
            schedule.assert_called_once()
        task=b.engine.tasks[uid]
        report.assemble(b,task)
        status=report.result(b,task)
        self.assertEqual(status["state"],"待人工验收",status)
        self.assertEqual(status["draft"]["problem"],"正文")
        self.assertEqual(status["report"]["problemSource"],"title")
        self.assertFalse((self.base/"manuscript.json").exists())
        with zipfile.ZipFile(io.BytesIO(report.result(b,task,True).body)) as z:
            self.assertNotIn("inputs/value.txt",z.namelist())
            self.assertIn("results/q1_metrics.json",z.namelist())
            self.assertEqual(json.loads(z.read("paper/q1_draft.json")),status["draft"])
            self.assertIn("codex-2 · 执行",z.read("review/AI.txt").decode())
            doc=Document(io.BytesIO(z.read("paper/q1_draft.docx")))
            self.assertEqual(len(doc.inline_shapes),1)
            text="\n".join(v.text for v in doc.paragraphs)
            self.assertIn("4 units",text)
            self.assertIn("method.txt",text)
        metrics_path=p/"results/q1_metrics.json"
        original=metrics_path.read_bytes()
        metrics_path.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"指标"):
            report.build(b,task)
        metrics_path.write_bytes(original)
        b.knowledge.enable(False)
        with self.assertRaisesRegex(ValueError,"授权"):
            report.references(b,task)
        table.write_text("id,y\n1,9\n")
        with self.assertRaises(HTTPException):
            report.result(b,task,True)
        with self.assertRaisesRegex(ValueError,"主图"):
            report.verify(b,task)
