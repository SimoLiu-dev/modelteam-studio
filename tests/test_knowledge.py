import io
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import knowledge


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = knowledge.Library(self.root)

    def test_scope_ranking_aliases_and_removal(self):
        data = "时间序列预测采用平均绝对误差。\n下面是实验结果。".encode()
        first = self.lib.ingest("位置.md", data)
        self.assertTrue(self.lib.ingest("重复.md", data)["duplicate"])
        second = self.lib.ingest("other.txt", b"MAE for regression")
        self.assertEqual(self.lib.search("MAE")[0]["doc"], second["id"])
        hit = self.lib.search("mae", first["id"])[0]
        self.assertEqual(hit["location"], "第 1 行 至 第 2 行")
        self.assertIn("实验",hit["text"])
        self.assertEqual(len(knowledge.Library(self.root).documents()), 2)
        self.assertTrue(self.lib.remove(first["id"]))
        self.assertFalse(self.lib.search("时间序列"))
        self.assertFalse(self.lib.remove(first["id"]))
        self.assertFalse(self.lib.search('"() * --'))
        other = self.root/"other"
        other.mkdir()
        self.assertFalse(knowledge.Library(other).search("MAE"))

    def test_overlap_and_bad_inputs(self):
        self.lib.ingest("example.md", ("a"*718+"随机森林"+"b"*90).encode())
        self.assertTrue(self.lib.search("随机森林"))
        for name,raw in [("x.txt",b""), ("x.exe",b"123"), ("x.pdf",b"corrupt"),
                         ("x.docx",b"corrupt"), ("big.txt",b"x"*(knowledge.MAX_CHARS+1))]:
            with self.subTest(name=name),self.assertRaises(knowledge.InvalidDocument):
                self.lib.ingest(name, raw)
        self.assertEqual(len(self.lib.documents()),1)

    def test_context_is_bound_to_document(self):
        key=self.lib.ingest("甲.txt",("初始"+"甲"*800+"后段").encode())["id"]
        other=self.lib.ingest("乙.txt",b"unrelated")["id"]
        hit=self.lib.search("初始")[0]
        rows=self.lib.context(key,hit["part"])
        self.assertEqual(len(rows),1)
        self.assertIn("后段",rows[0]["text"])
        self.assertIsNone(self.lib.context(other,hit["part"]))
        self.lib.remove(key)
        self.assertIsNone(self.lib.context(key,hit["part"]))

    def test_long_document_prioritizes_full_phrases(self):
        long_text=("分析实验数据。"*105+"\n")*120 + "采用层次分析法评价。"
        self.lib.ingest("案例.md",long_text.encode())
        hits=self.lib.search("AHP")
        self.assertEqual(len(hits),1)
        self.assertIn("层次分析法",hits[0]["text"])
        self.assertIn("层次分析法",self.lib.search("层次分析法")[0]["text"])
        self.assertIn("层次分析法",self.lib.search("使用AHP选型")[0]["text"])

    def test_docx_table(self):
        stream=io.BytesIO()
        doc=Document()
        doc.add_paragraph("方法")
        doc.add_table(1,1).cell(0,0).text="层次分析法"
        doc.save(stream)
        self.lib.ingest("示例.docx",stream.getvalue())
        self.assertIn("层次分析法", self.lib.search("AHP")[0]["text"])

    def test_pdf_page_and_scan(self):
        writer=PdfWriter()
        writer.add_blank_page(612,792)
        stream=io.BytesIO()
        writer.write(stream)
        with self.assertRaisesRegex(knowledge.InvalidDocument,"OCR"):
            self.lib.ingest("scan.pdf",stream.getvalue())
        page=writer.add_blank_page(612,792)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                               NameObject("/Subtype"):NameObject("/Type1"),
                               NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({
            NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        content=DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 10 100 Td (linear programming) Tj ET")
        page[NameObject("/Contents")]=content
        stream=io.BytesIO()
        writer.write(stream)
        self.lib.ingest("paper.pdf", stream.getvalue())
        self.assertEqual(self.lib.search("线性规划")[0]["location"],"第 2 页")

    def test_http(self):
        app=FastAPI()
        knowledge.install(app,self.root)
        with TestClient(app) as client:
            url="/api/knowledge"
            self.assertEqual(client.post(url,files={"file":("x.txt",b"\xff")}).status_code,422)
            doc=client.post(url,files={"file":("../test.txt",b"experiment")}).json()
            self.assertEqual(client.get(url).json()[0]["name"],"test.txt")
            self.assertEqual(client.post(url+"/search",json={"query":"experiment"}).json()[0]["doc"],doc["id"])
            self.assertEqual(client.delete(url+"/"+str(doc["id"])).status_code,200)
            self.assertEqual(client.get(url).json(),[])
