"""Managed multi-question delivery with a real solver run per question."""
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient

import contest
import cooperation
import delivery
import knowledge
import programmer
import series
import series_report
import team_roles
from model_board import Board
from store import MessageStore


class SeriesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root/"project"
        for name in ("inputs","src","results","figures"):
            (self.project/name).mkdir(parents=True)
        b = self.board = Board(self.project,self.root,MessageStore(self.root/"chat.jsonl"),
                               team_roles.plan((2,0,0))[1])
        b.engine = cooperation.Engine(b)
        b.contest = contest.Contest(b,lambda:["q1","q2"])
        b.knowledge = knowledge.Library(self.root)
        b.review_online = lambda:b.team["members"]
        self.app = FastAPI()
        delivery.install(self.app,b)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        mock = patch.object(programmer,"ENV",Path(sys.executable))
        mock.start()
        self.addCleanup(mock.stop)
        (self.project/"inputs/value.csv").write_text("id,y\n1,2\n")
        for q in ("q1","q2"):
            cfg = dict(goal="求平方",seed=42,timeout=300,formula=q=="q2",
                       inputs=["inputs/value.csv"] if q=="q1" else [])
            (self.root/f"programmer-{q}.json").write_text(json.dumps(dict(config=cfg,revision=1)))
        self.plan = dict(name="复算",deadline=int(time.time())+300,auto=False,python=True,questions=[
            dict(channel="q2",title="再次平方",depends=["q1"],plot=True),
            dict(channel="q1",title="初次平方",depends=[],plot=True)])

    def action(self,action,code=200):
        data=self.client.get("/api/series").json()
        r=self.client.post("/api/series",json=dict(action=action,plan=self.plan,revision=data.get("revision")))
        self.assertEqual(r.status_code,code,r.text)
        return r.json()

    def finish(self,q,expected):
        b,p=self.board,self.project
        uid=b.series.data["tasks"][q]
        def send(who,text):
            key=b.engine.tasks[uid]["steps"][0]["key"]
            self.assertIn("整题",b.engine.claim(who,key)["prompt"])
            b.engine.post(who,q,key,text)
        send("codex-1","@codex-2 独立执行")
        extra=delivery.spec(b.engine.tasks[uid])["extra"]
        source=extra[0] if extra else "inputs/value.csv"
        out=f"results/{q}_results.csv"
        (p/f"src/{q}_solve.py").write_text(
            f"from pathlib import Path\nn=int(Path('{source}').read_text().splitlines()[1].split(',')[1])\n"
            f"Path('{out}').write_text('id,y\\n1,'+str(n*n)+'\\n')")
        (p/f"src/{q}_check.py").write_text(
            f"from pathlib import Path\nassert Path('{out}').read_text().splitlines()[1]=='1,{expected}'\n"
            f"Path('results/{q}_metrics.json').write_text('"+json.dumps(dict(square=dict(value=expected,unit="units")))+"')")
        subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/"solver.py"),
                        q,"--input",source],cwd=p,check=True)
        plot=f"src/{q}_plot.py"
        (p/plot).write_text("# chart fixture")
        prefix=f"figures/result_{q}_main"
        (p/(prefix+".csv")).write_bytes((p/out).read_bytes())
        for suffix in [".png","_preview.png","_grayscale.png","_grayscale_preview.png"]:
            (p/(prefix+suffix)).write_bytes(base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        for suffix in [".pdf",".svg"]:
            (p/(prefix+suffix)).write_bytes(b"fixture")
        def hashes(names):
            return {name:hashlib.sha256((p/name).read_bytes()).hexdigest() for name in names}
        manifest=dict(dpi=400,claim=q,note="unit",sources=hashes([plot,out]),
                      outputs=hashes([f.relative_to(p).as_posix() for f in p.glob(prefix+"*")]),
                      verification=dict(source=out,keys=["id"],columns=["y"],rows=1))
        (p/(prefix+".json")).write_text(json.dumps(manifest))
        send("codex-2","verified")
        with patch.object(delivery,"schedule",side_effect=delivery.finish):
            send("codex-1","".join("【"+k+"】"+q+" text" for k in delivery.HEADINGS))
        return self.client.get("/api/series").json()

    def test_merge_and_invalidation(self):
        result=self.action("start")
        self.assertEqual([r["channel"] for r in result["rows"]],["q1","q2"])
        self.assertEqual(len(self.board.engine.tasks),1)
        self.action("pause")
        self.finish("q1",4)
        self.assertEqual(len(self.board.engine.tasks),1)
        self.action("resume")
        self.assertEqual(len(self.board.engine.tasks),2)
        output=self.finish("q2",16)
        self.assertEqual(output["state"],"待人工验收",output)
        url="/api/series/package?revision="+output["revision"]
        with zipfile.ZipFile(io.BytesIO(self.client.get(url).content)) as z:
            doc=Document(io.BytesIO(z.read("paper/manuscript.docx")))
            self.assertEqual(len(doc.inline_shapes),2)
            text="\n".join(p.text for p in doc.paragraphs)
            for value in ("4 units","16 units","图 1","图 2","第 1 问的 1 行结果作为第 2 问的输入"):
                self.assertIn(value,text)
            link=json.loads(z.read("review/dependencies.json"))["edges"][0]
            self.assertEqual((self.project/link["source"]).read_bytes(),(self.project/link["input"]).read_bytes())
        self.assertEqual(self.client.get(url+"&draft=true").json()["questions"],["q1","q2"])
        self.assertFalse((self.root/"manuscript.json").exists())
        config=self.root/"programmer-q1.json"
        original=config.read_bytes()
        config.write_text(json.dumps(dict(json.loads(original),revision=2)))
        self.assertEqual(self.client.get(url).status_code,409)
        self.assertEqual(self.client.get(url+"&draft=true").status_code,409)
        config.write_bytes(original)
        (self.project/"results/q1_results.csv").write_text("modified")
        self.assertEqual(self.client.get(url).status_code,409)

    def test_changed_upstream_blocks_resume(self):
        self.action("start")
        self.action("pause")
        self.finish("q1",4)
        path=self.root/"programmer-q1.json"
        cfg=json.loads(path.read_bytes())
        cfg["config"]["goal"]="修改后的验收要求"
        cfg["revision"]+=1
        path.write_text(json.dumps(cfg))
        with self.assertLogs(level="ERROR"):
            state=self.action("resume")
        self.assertEqual(state["state"],"需处理")
        self.assertIn("q1",state["reason"])
        self.assertEqual(len(self.board.engine.tasks),1)

    def test_guards(self):
        self.plan["questions"][1]["depends"]=["q2"]
        self.action("start",409)
        self.plan["questions"][1]["depends"]=[]
        self.action("start")
        self.action("start",409)
        with self.assertRaisesRegex(ValueError,"整题"):
            self.board.engine.start("user","@codex-1 【q2 · 求解】其他任务","q2")
        self.assertEqual(series.Series(self.board).data["state"],"已暂停")

    def test_snapshot_conflict(self):
        (self.project/"results/q1_results.csv").write_bytes(b"data")
        digest=hashlib.sha256(b"data").hexdigest()
        name=series.snapshot(self.board,"q1",digest)
        (self.project/name).write_bytes(b"other")
        with self.assertRaises(ValueError):
            series.snapshot(self.board,"q1",digest)
        self.assertEqual((self.project/name).read_bytes(),b"other")
