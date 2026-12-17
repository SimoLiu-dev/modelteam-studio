import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from model_board import Board
import paper_workspace as paper
import mcm_report as mcm


class PaperTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.board=Board(root,root,Mock(get_recent=lambda n:[]))
        self.app=FastAPI()
        paper.install(self.app,self.board)
        self.client=TestClient(self.app,client=("127.0.0.1",123))
        self.body=dict(revision=0,questions=["q1"],draft=dict(paper.EMPTY),profile=mcm.DEFAULT)

    def post(self,action):
        return self.client.post("/api/manuscript",json=dict(self.body,action=action))

    def test_save_conflict_and_reopen(self):
        self.body["draft"]["title"]="本地论文"
        self.assertEqual(self.post("save").json()["revision"],1)
        self.assertEqual(self.post("save").status_code,409)
        self.assertEqual(self.post("load").json()["draft"]["title"],"本地论文")

    def test_invalid_channel_and_remote(self):
        self.body["questions"]=["../"]
        self.assertEqual(self.post("check").status_code,422)
        self.assertEqual(TestClient(self.app).post("/api/manuscript",json={"action":"load"}).status_code,403)

    def test_word_order_and_log_exclusion(self):
        self.body["draft"].update(title="需求预测",methods="先看 [@b]，再看 [@a] 和 [@b]。",
                                  references="a | 文献甲\nb | 文献乙",log="PRIVATE")
        res=self.post("word")
        self.assertEqual(res.status_code,200)
        doc=Document(io.BytesIO(res.content))
        text="\n".join(p.text for p in doc.paragraphs)
        self.assertIn("先看 [1]，再看 [2] 和 [1]",text)
        self.assertIn("[1] 文献乙",text)
        self.assertNotIn("PRIVATE",text)
        self.assertNotIn("目录",text)
        self.assertAlmostEqual(doc.sections[0].page_width.cm,21,places=1)

    def test_broken_reference(self):
        for ref,mark in [("a | test","[@b]"),("a | test\na | duplicate","[@a]"),("", "[[old]]")]:
            self.body["draft"].update(references=ref,methods=mark)
            self.assertEqual(self.post("word").status_code,422)
            self.assertTrue(self.post("check").json()["compiled"]["errors"])

    def test_mcm_export_and_existing_draft_migration(self):
        self.assertEqual(self.post("load").json()["profile"]["style"],"mcm")
        (self.board.path.parent/"manuscript.json").write_text(
            '{"revision":0,"questions":["q1"],"draft":'+__import__("json").dumps(paper.EMPTY)+'}', encoding="utf8")
        self.assertEqual(self.post("load").json()["profile"]["style"],"cumcm")
        self.body["profile"]=dict(style="mcm",team="0123456",problem="D",ai="yes")
        self.body["draft"].update(title="Seasonal Demand",abstract="Summary prose",log="Used a model to review English.")
        self.assertEqual(self.post("save").status_code,200)
        self.assertEqual(self.post("load").json()["profile"]["team"],"0123456")
        res=self.post("word")
        self.assertEqual(res.status_code,200)
        doc=Document(io.BytesIO(res.content))
        self.assertIn("Team # 0123456",doc.sections[0].header.paragraphs[0].text)
        self.assertIn('w:instr="PAGE"',doc.sections[0].header.paragraphs[0]._p.xml)
        self.assertIn("Summary Sheet",doc.tables[0].rows[0].cells[1].text)
        self.assertTrue(doc.tables[0].rows[0].cells[0].text.endswith("D"))
        self.assertGreaterEqual(doc.styles["Normal"].font.size.pt,12)
        self.assertEqual(doc.paragraphs[-2].text,mcm.AI_TITLE)
        self.assertEqual(doc.paragraphs[-1].text,"Used a model to review English.")

    def test_rendered_pdf_page_budget(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        pdf=PdfWriter()
        for index in range(1,28):
            page=pdf.add_blank_page(612,792)
            page[NameObject("/Resources")]=DictionaryObject({
                NameObject("/Font"):DictionaryObject({NameObject("/F1"):DictionaryObject({
                    NameObject("/Type"):NameObject("/Font"),
                    NameObject("/Subtype"):NameObject("/Type1"),
                    NameObject("/BaseFont"):NameObject("/Helvetica")})})})
            label={1:"Summary Sheet",26:mcm.AI_TITLE}.get(index,"Model or appendix")
            lines=[f"Team # 0123456, Page {index} of 27",label]
            stream=DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 40 760 Td ({lines[0]}) Tj 0 -20 Td ({lines[1]}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")]=stream
        buf=io.BytesIO()
        pdf.write(buf)
        result=self.client.post("/api/manuscript/pdf?team=0123456&ai=yes&filename=0123456.pdf",content=buf.getvalue())
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["solution"],25)
        self.assertEqual(result.json()["ai_pages"],2)
        self.assertFalse(result.json()["issues"])
        check=mcm.pdf_check(buf.getvalue(),"paper.pdf",dict(mcm.NEW,team="0123456",ai="no"))
        self.assertEqual(len(check["issues"]),2)

    def test_changed_metric(self):
        run=dict(ok=True,metrics={"mae":dict(value=3,unit="件")},task_id="a",result_sha256="b")
        with patch.object(self.board,"latest_run",return_value=run):
            key=next(iter(self.post("load").json()["items"]))
            self.body["draft"]["validation"]="误差为 [["+key+"]]。"
            self.assertEqual(self.post("check").json()["compiled"]["text"]["validation"],"误差为 3 件。")
            run["result_sha256"]="c"
            self.assertEqual(self.post("word").status_code,422)
            self.assertEqual(self.post("save").status_code,200)
