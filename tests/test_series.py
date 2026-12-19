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
            turn=b.engine.claim(who,key)
            self.assertIn("整题",turn["prompt"])
            if delivery.spec(b.engine.tasks[uid]).get("coder"):
                self.assertEqual(turn["readonly"],who!=coder)
            b.engine.post(who,q,key,text)
        coder=b.engine.tasks[uid]["team"]["programmer"]
        send("codex-1","@"+coder+" 独立执行")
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
                        q,*[a for name in (extra or [source]) for a in ("--input",name)]],cwd=p,check=True)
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
        send(coder,"verified")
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

    def test_local_document_preview_and_saved_configuration(self):
        doc="平方模型\n问题一：读 value.csv，计算平方。\n问题二：对上一问结果再求平方。"
        uploaded=self.client.post("/api/series/document",files={"file":("题目.md",doc.encode())})
        self.assertEqual(uploaded.json(),{"text":doc})
        self.assertFalse(self.board.knowledge.documents())
        key=self.board.knowledge.ingest("题目.md",doc.encode())["id"]
        read=self.client.post("/api/series/preview",json={"document":key})
        self.assertEqual(read.json(),{"text":doc})
        self.assertFalse(self.board.knowledge.enabled())
        existing=self.root/"programmer-q1.json"
        previous=existing.read_bytes()
        new=self.root/"programmer-q2.json"
        new.unlink()
        outline=self.client.post("/api/series/preview",json=read.json()).json()
        q1,q2=outline["questions"]
        self.assertEqual(q1["saved"]["revision"],1)
        self.assertEqual(q1["inputs"],["inputs/value.csv"])
        self.assertEqual(q2["depends"],["q1"])
        self.assertFalse(new.exists())
        self.plan["drafts"]={"q1":{"revision":1},"q2":dict(revision=0,goal=q2["goal"],inputs=[],formula=True)}
        self.assertEqual(self.action("prepare")["revisions"],{"q1":1,"q2":1})
        self.assertFalse(self.board.engine.tasks)
        self.assertEqual(json.loads(new.read_bytes())["config"]["goal"],q2["goal"])
        self.action("prepare",409)
        self.assertEqual(previous,existing.read_bytes())

    def test_preview_to_delivery_and_preflight(self):
        for q in ("q1","q2"):
            (self.root/f"programmer-{q}.json").unlink()
        text="平方模型\n问题一：读取 value.csv 求平方。\n问题二：把第1问结果再平方。"
        draft=self.client.post("/api/series/preview",json=dict(text=text)).json()
        self.plan["questions"]=[dict(item,plot=True) for item in draft["questions"]]
        drafts=self.plan["drafts"]={item["channel"]:dict(revision=0,goal=item["goal"],
            inputs=item["inputs"],formula=False) for item in draft["questions"]}
        self.action("start",409)
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        drafts["q2"]["inputs"]=["inputs/../bad.csv"]
        self.action("prepare",409)
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        drafts["q2"].update(inputs=[],formula=True)
        self.action("start")
        self.assertEqual(self.finish("q1",4)["rows"][0]["state"],"已核验")
        self.assertEqual(self.finish("q2",16)["state"],"待人工验收")

    def test_document_readers_and_channel_limit(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        doc=Document()
        lines=["Task 1: Estimate demand.","Task 2: Apply Task 1 results."]
        for line in lines:
            doc.add_paragraph(line)
        stream=io.BytesIO()
        doc.save(stream)
        writer=PdfWriter()
        for line in lines:
            page=writer.add_blank_page(612,792)
            font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                                   NameObject("/Subtype"):NameObject("/Type1"),
                                   NameObject("/BaseFont"):NameObject("/Helvetica")})
            page[NameObject("/Resources")]=DictionaryObject({
                NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
            content=DecodedStreamObject()
            content.set_data(f"BT /F1 12 Tf 10 100 Td ({line}) Tj ET".encode())
            page[NameObject("/Contents")]=content
        pdf=io.BytesIO()
        writer.write(pdf)
        for name,data in [("example.docx",stream),("example.pdf",pdf)]:
            with self.subTest(name=name):
                response=self.client.post("/api/series/document",files={"file":(name,data.getvalue())})
                self.assertEqual(response.status_code,200,response.text)
                result=self.client.post("/api/series/preview",json=response.json())
                self.assertEqual(result.json()["questions"][1]["depends"],["q1"])
        self.assertEqual(self.client.post("/api/series/document",files={"file":("bad.exe",b"x")}).status_code,422)
        self.assertEqual(self.client.post("/api/series/preview",json=dict(text="\n".join(lines+["Task 3: x"]))).status_code,422)
        self.assertFalse(self.board.knowledge.documents())

    def setup_parallel(self):
        b=self.board
        b.team=b.engine.team=team_roles.plan((3,0,0))[1]
        b.contest.channels=lambda:["general","q1","q2","q3"]
        (self.root/"programmer-q3.json").write_bytes((self.root/"programmer-q2.json").read_bytes())
        (self.root/"programmer-q2.json").write_bytes((self.root/"programmer-q1.json").read_bytes())
        self.plan.update(deep=True,parallel=2,questions=[
            dict(channel="q1",title="上午",depends=[],plot=True),
            dict(channel="q2",title="下午",depends=[],plot=True),
            dict(channel="q3",title="全天",depends=["q1","q2"],plot=True)])

    def deep_review(self,verdict):
        b=self.board
        uid=b.series.data["review"]
        def respond(who,text):
            name="codex-"+str(who)
            key=next(s["key"] for s in b.engine.tasks[uid]["steps"] if s["agent"]==name)
            job=b.engine.claim(name,key)
            self.assertTrue(job["readonly"])
            self.assertIn("numeric",job["prompt"])
            b.engine.post(name,"general",key,text)
        respond(1,"@codex-2 核对附件 @codex-3 核查依赖")
        respond(2,"附件无缺失")
        respond(3,"依赖明确")
        respond(3,"复核通过")
        respond(1,"【硬约束】人次【隐含假设】均衡【附件核查】无缺失【依赖判定】q1、q2 独立，q3 组合【验收方案】计数【判定】"+verdict)

    def test_parallel_review_and_join(self):
        self.setup_parallel()
        self.plan["reviewPause"]=True
        board=self.board
        self.action("start")
        self.assertEqual(len(board.engine.tasks),1)
        self.deep_review("继续")
        self.assertEqual(board.series.data["state"],"已暂停")
        self.assertFalse(board.series.data["tasks"])
        result=self.action("resume")
        self.assertEqual({row["coder"] for row in result["rows"][:2]},{"codex-2","codex-3"})
        self.assertFalse(board.series.task("q3"))
        job=board.series.task("q1")
        coder=job["team"]["programmer"]
        with self.assertRaisesRegex(ValueError,"并行分组"):
            board.engine._reserve(job,f"【写入 @{coder}】src/q2_solve.py",None)
        self.assertEqual(board.engine._reserve(job,f"【写入 @{coder}】src/q1_solve.py",None),{"src/q1_solve.py":coder})
        uid=board.series.task("q2")["uid"]
        board.engine.control(uid,"pause")
        board.engine.control(uid,"resume")
        self.finish("q2",4)
        self.assertFalse(board.series.task("q3"))
        self.finish("q1",4)
        task=board.series.task("q3")
        self.assertEqual(len(delivery.spec(task)["extra"]),2)
        self.assertIn("隐含假设",task["events"][0]["text"])
        result=self.finish("q3",16)
        self.assertEqual(result["state"],"待人工验收",result)
        with zipfile.ZipFile(series_report.archive(board.series)) as z:
            self.assertIn("验收方案",z.read("review/intake.txt").decode())
            self.assertEqual(len(json.loads(z.read("review/timeline.json"))["turns"]),3)
            self.assertEqual(len(json.loads(z.read("review/dependencies.json"))["edges"]),2)

    def test_independent_followup_uses_freed_coder(self):
        self.setup_parallel()
        self.plan.update(deep=False)
        self.plan["questions"][2]["depends"]=["q2"]
        self.action("start")
        series_run=self.board.series
        slow=series_run.task("q1")
        self.finish("q2",4)
        self.assertEqual(series_run.task("q1")["uid"],slow["uid"])
        self.assertNotEqual(series_run.task("q3")["team"]["programmer"],slow["team"]["programmer"])
        self.assertEqual(series_run.task("q3")["team"],series_run.task("q2")["team"])
        self.assertEqual(len(delivery.spec(series_run.task("q3"))["extra"]),1)
        self.assertEqual(len(self.board.engine.tasks),3)

    def test_check_all_inputs_before_first_parallel_launch(self):
        self.setup_parallel()
        self.plan["reviewPause"]=True
        self.action("start")
        self.deep_review("继续")
        config=self.root/"programmer-q2.json"
        config.write_text(json.dumps(dict(json.loads(config.read_bytes()),revision=2)))
        with self.assertLogs(level="ERROR"):
            result=self.action("resume")
        self.assertEqual(result["state"],"需处理")
        self.assertFalse(self.board.series.data["tasks"])

    def test_review_veto_and_parallel_cap(self):
        self.plan["parallel"]=2
        self.action("start",409)
        self.setup_parallel()
        self.action("start")
        with self.assertLogs(level="ERROR"):
            self.deep_review("暂停")
        self.assertFalse(self.board.series.data["tasks"])
        self.assertEqual(self.board.series.data["state"],"需处理")
        self.action("resume")
        self.assertEqual(len(self.board.engine.tasks),2)
        self.assertFalse(self.board.series.data["tasks"])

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
