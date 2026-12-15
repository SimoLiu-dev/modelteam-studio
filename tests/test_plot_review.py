from pathlib import Path
import json
import tempfile
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from model_board import Board,install
from store import MessageStore


class PlotReview(unittest.TestCase):
    def test_bound_chart(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            log=MessageStore(str(p/"chat.jsonl"))
            req=log.add("user","@claude 【第 1 问 · 绘图】",channel="q1",timestamp=1)
            msg=log.add("claude","【阶段汇总】",channel="q1")
            b=Board(p,p,log)
            args=[req["uid"],msg["uid"],0,"通过","",[]]
            with self.assertRaises(ValueError):
                b.decide(*args)
            (p/"figures").mkdir()
            (p/"input.csv").write_text("a")
            name="figures/raw_q1_t"
            output={}
            for ext in (".svg",".png",".pdf",".csv","_grayscale.png","_preview.png","_grayscale_preview.png"):
                path=p/(name+ext)
                path.write_bytes(b"test")
                output[name+ext]=b.digest(path)
            (p/(name+".json")).write_text(json.dumps(dict(dpi=400,claim="x",note="n",outputs=output,
                sources={"input.csv":b.digest(p/"input.csv")})))
            self.assertEqual(b.summary_evidence("q1")["charts"][0]["note"], "n")
            b.decide(*args)
            app=FastAPI()
            install(app,p,p,log)
            client=TestClient(app)
            self.assertEqual(client.get("/api/model-preview/raw_q1_t_preview.png").content,b"test")
            self.assertEqual(client.get("/api/model-preview/input.csv").status_code,404)
            (p/"input.csv").write_text("changed")
            row=b.view()["rows"][0]
            self.assertEqual(row["charts"][0]["changed"],["input.csv"])
            self.assertEqual(row["status"],"文件变动")

