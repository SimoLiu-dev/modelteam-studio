"""Offline integration, including two scripted seats. No model API calls."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
import model_board
import paper_workspace as paper
import research
import research_lab
import team_roles
from store import MessageStore

FORMULA=dict(kind="formula",program=dict(method="延续最近两期的线性增量作为预测",
    code="result = 2*x - col('lag2')",tests=[dict(x=3,cols=dict(lag2=2),expected=4),
                                           dict(x=5,cols=dict(lag2=3),expected=7)]))


class Lab(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=self.root=Path(tmp.name)
        for name in ("inputs","results","src","figures","paper","review"):
            (root/name).mkdir()
        self.source=root/"inputs/sample.csv"
        self.source.write_text("t,y\n"+"".join(f"{i},{i}\n" for i in range(100)),encoding="utf8")
        app=FastAPI()
        team=team_roles.plan((2,0,0))[1]
        self.board=model_board.install(app,root,root,MessageStore(root/"log.jsonl"),team)
        self.board.review_online=lambda:set(team["members"])
        self.client=TestClient(app,client=("127.0.0.1",1))
        self.options=dict(mode="arena",time="t",target="y",repeats=2,minGain=20)

    def call(self,action,**values):
        return self.client.post("/api/research/q1",json=dict(action=action,**values))

    def ok(self,action,**values):
        res=self.call(action,**values)
        self.assertEqual(res.status_code,200,res.text[:300])
        return res.json()

    def run_local(self,**values):
        plan=self.ok("plan",**values)
        return self.ok("run",**values,token=plan["token"])

    def test_profile_and_replay(self):
        data=self.source.read_bytes()+b"99,99\n,\n"
        self.source.write_bytes(data)
        raw=self.ok("profile")
        self.assertEqual((raw["blank"],raw["duplicates"],raw["fields"][0]["missing"]),(1,1,1))
        clean=dict(dropBlank=True,deduplicate=True)
        opts=dict(self.options,clean=clean)
        self.assertEqual(self.ok("profile",clean=clean)["preparation"]["after"],100)
        self.assertEqual(self.call("plan",options=self.options).status_code,400)
        report=self.run_local(options=opts)
        self.assertEqual(report["preparation"]["before"],102)
        self.assertEqual(self.source.read_bytes(),data)
        self.assertEqual(research.recompute(data,report),report["results"])
        report["preparation"]["after"]=1
        with self.assertRaises(research.HTTPException):
            research.recompute(data,report)

    def test_tsv_json_no_silent_coercion(self):
        for name,data in (("series.tsv",self.source.read_text().replace(",","\t")),
                          ("series.json",json.dumps([dict(t=i,y=i) for i in range(100)]))):
            (self.root/"inputs"/name).write_text(data,encoding="utf8")
            res=self.run_local(source="inputs/"+name,options=self.options)
            research.recompute((self.root/"inputs"/name).read_bytes(),res)
        for raw in ('[{"x":1,"x":2,"y":3}]','[{"x":1,"y":[1]}]','[{"x":1,"y":1},{"x":1}]'):
            with self.assertRaises(research.HTTPException):
                research_lab.records(raw.encode())
        self.source.write_text("t,y\n1,2\n2,2\n3,2\n4,2\n5,99\n6,nan\n")
        field=self.ok("profile")["fields"][1]
        self.assertEqual((field["numeric"],field["invalid"]),(5,1))

    def test_excel_visible_sheets_and_snapshot(self):
        import subprocess
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("solver environment required")
        source="inputs/book.xlsx"
        script="""from openpyxl import Workbook
import sys
book=Workbook()
book.active.title='bad'
book.active.append(['t','x'])
book.active.append([1,'=1+1'])
sheet=book.create_sheet('data')
sheet.append(['t','y'])
for i in range(45):
    sheet.append([i,i])
book.create_sheet("hidden").sheet_state="hidden"
book.save(sys.argv[1])"""
        path=self.root/source
        subprocess.run([ENV,"-I","-c",script,str(path)],check=True)
        original=path.read_bytes()
        self.assertEqual(self.ok("sheets",source=source)["sheets"],["bad","data"])
        for sheet in ("hidden","bad"):
            self.assertEqual(self.call("sheet-preview",source=source,sheet=sheet).status_code,400)
        args=dict(source=source,sheet="data")
        plan=self.ok("sheet-preview",**args)
        self.assertEqual(plan["rows"],45)
        self.assertFalse((self.root/plan["target"]).exists())
        self.assertEqual(self.call("sheet-import",**args,token="old").status_code,400)
        result=self.ok("sheet-import",**args,token=plan["token"])
        self.assertEqual(path.read_bytes(),original)
        self.run_local(source=result["source"],options=self.options)
        dest=self.root/result["source"]
        dest.write_bytes(b"manual edit")
        self.assertEqual(self.call("sheet-import",**args,token=plan["token"]).status_code,400)
        self.assertEqual(dest.read_bytes(),b"manual edit")

    def test_excel_sparse_title_and_reverse_dates(self):
        import subprocess
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("solver environment required")
        path=self.root/"inputs/reversed.xlsx"
        script="""from openpyxl import Workbook
from datetime import date,timedelta
import sys
w=Workbook();s=w.active
s.append([None,None,'分组标题'])
s.append([None,'Date','values'])
for i in reversed(range(40)):
    s.append([None,date(2022,1,1)+timedelta(days=i),i])
s.append([None,None,None])
w.save(sys.argv[1])"""
        subprocess.run([ENV,"-I","-c",script,str(path)],check=True)
        args=dict(source="inputs/reversed.xlsx",sheet="Sheet")
        preview=self.ok("sheet-preview",**args)
        self.assertEqual(preview["layout"]["headerRow"],2)
        self.assertEqual(preview["layout"]["droppedColumns"],1)
        self.assertEqual(preview["layout"]["sortedBy"],"Date")
        self.assertEqual(self.call("sheet-import",**args,sortDates=False,token=preview["token"]).status_code,400)
        converted=self.ok("sheet-import",**args,token=preview["token"])
        self.assertIn("2022-01-01,0",(self.root/converted["source"]).read_text("utf8").splitlines()[1])
        self.assertEqual(len(list((self.root/"review").glob("*_import.json"))),1)

    def test_diagnostics_and_falsified_result(self):
        report=self.run_local(options=self.options)
        d=report["diagnostics"]
        self.assertEqual(sum(s["count"] for s in d["halves"]),20)
        self.assertAlmostEqual(d["meanDelta"],1)
        self.assertAlmostEqual(d["interval"][0],1)
        self.assertEqual(research.recompute(self.source.read_bytes(),report),report["results"])
        report["diagnostics"]["interval"]=[0,1]
        with self.assertRaises(research.HTTPException):
            research.recompute(self.source.read_bytes(),report)

    def test_external_forecast_evidence(self):
        from datetime import date,timedelta
        days=[(date(2022,1,1)+timedelta(days=i)).isoformat() for i in range(40)]
        self.source.write_text("t,y\n"+"".join(f"{d},{10+i}\n" for i,d in enumerate(days)))
        (self.root/"src/forecast.py").write_text("raise RuntimeError('must never execute on import')")
        table=self.root/"results/backtest.csv"
        data="origin,target,actual,prediction,lower,upper\n"+"".join(
            f"{days[i-2]},{days[i]},{10+i},{9+i},{8+i},{10+i if i<29 else 9+i}\n" for i in range(20,40))
        table.write_text(data)
        desc=dict(source="inputs/sample.csv",time="t",target="y",script="src/forecast.py",
                  backtest="results/backtest.csv",horizon=2,nominal=.95,
                  forecast=dict(origin=days[-1],target="2022-02-11",point=50,lower=47,upper=53),
                  method="以历史日序列的局部水平进行固定步长预测。",
                  reference=dict(key="data2023",text="Example dataset, 2023."))
        manifest=self.root/"results/q1_forecast_evidence.json"
        manifest.write_text(json.dumps(desc),encoding="utf8")
        preview=self.ok("external-preview")
        self.assertEqual(preview["metrics"]["coverage"],9/20)
        self.ok("external-register",token=preview["token"])
        self.assertTrue((self.root/"review/q1_forecast_receipt.json").is_file())
        # A fresh board resolves the same portable receipt.
        from model_board import Board
        from unittest.mock import Mock
        import research_external
        self.assertEqual(research_external.current(Board(self.root,self.root,Mock()),"q1")["version"],preview["version"])
        items,_=paper.collect(self.board,["q1"])
        draft=paper.compose_research(dict(paper.EMPTY),items,["q1"],extended=True)
        compiled=paper.compile_text(draft,items)
        self.assertFalse(compiled["errors"])
        self.assertIn("45.00%",compiled["text"]["validation"])
        self.assertEqual(compiled["review"]["cited"],1)
        self.assertEqual(paper.compose_research(draft,items,["q1"],extended=True),draft)
        self.assertIn("区间校准不足",compiled["text"]["conclusion"])
        table.write_text(data.replace(",30,29,",",90,29,"))
        self.assertEqual(self.call("external-preview").status_code,400)
        self.assertIsNone(self.ok("external-status")["receipt"])
        items,_=paper.collect(self.board,["q1"])
        self.assertTrue(paper.compile_text(draft,items)["errors"])

    def test_forecast_replay_confirmation_receipt_and_staleness(self):
        from datetime import date,timedelta
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("solver environment required")
        days=[(date(2022,1,1)+timedelta(days=i)).isoformat() for i in range(40)]
        self.source.write_bytes(("t,y\n"+"".join(f"{d},{i+10}\n" for i,d in enumerate(days))).encode())
        data="origin,target,actual,prediction,lower,upper\n"+"".join(
            f"{days[i-2]},{days[i]},{10+i},{9+i},{8+i},{10+i}\n" for i in range(20,40))
        definition=dict(source="inputs/sample.csv",time="t",target="y",script="src/forecast.py",
                        backtest="results/backtest.csv",horizon=2,nominal=.95,
                        forecast=dict(origin=days[-1],target="2022-02-11",point=50,lower=47,upper=53),
                        method="以历史日序列作为测试初值，核对固定两天步长预测。")
        metadata=json.dumps(definition,ensure_ascii=False)
        script=self.root/definition["script"]
        script.write_text("from pathlib import Path\n"+
                          "Path('results/backtest.csv').write_bytes("+repr(data.encode())+")\n"+
                          "Path('results/q1_forecast_evidence.json').write_bytes("+repr(metadata.encode())+")\n",
                          encoding="utf8")
        table=self.root/definition["backtest"]
        table.write_bytes(data.encode())
        desc=self.root/"results/q1_forecast_evidence.json"
        desc.write_bytes(metadata.encode())
        preview=self.ok("external-preview")
        self.ok("external-register",token=preview["token"])
        version=preview["version"]
        self.assertEqual(self.call("external-replay",version=version).status_code,400)
        self.assertEqual(self.call("external-replay",version="stale",confirmed=True).status_code,400)
        # Windows runner temp paths may contain short-path or other aliases.
        # Check that a noncanonical directory is resolved before output validation.
        from contextlib import nullcontext
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            alias=Path(temp)/"alias"
            alias.mkdir()
            with patch("research_external_replay.tempfile.TemporaryDirectory",
                       return_value=nullcontext(str(alias/".."))):
                receipt=self.ok("external-replay",version=version,confirmed=True)
        self.assertEqual(receipt["decision"],"一致")
        self.assertEqual(self.ok("external-status")["replay"]["version"],version)
        self.assertEqual(table.read_bytes(),data.encode())
        items,_=paper.collect(self.board,["q1"])
        draft=paper.compose_research(dict(paper.EMPTY),items,["q1"],extended=True)
        compiled=paper.compile_text(draft,items)
        self.assertIn("复跑已完成",compiled["text"]["appendix"])
        self.assertIn("训练数据的时间边界仍需独立审查",compiled["text"]["discussion"])
        # A changed script is a different certificate, even when output is unchanged.
        script.write_text("raise RuntimeError('failed replay')",encoding="utf8")
        self.assertIsNone(self.ok("external-status")["replay"])
        new=self.ok("external-preview")
        self.ok("external-register",token=new["token"])
        self.assertEqual(self.call("external-replay",version=new["version"],confirmed=True).status_code,409)
        self.assertIsNone(self.ok("external-status")["replay"])

    def test_holdout_is_not_used_for_selection(self):
        first=self.run_local(options=self.options)
        self.assertAlmostEqual(first["results"]["末段验证"]["mae"],0)
        self.assertEqual(first["results"]["末段验证"]["naive"],1)
        self.source.write_text("t,y\n"+"".join(f"{i},{i if i<80 else 0}\n" for i in range(100)))
        changed=self.run_local(options=self.options)
        for job in first["jobs"][:4]:
            self.assertEqual(first["results"][job],changed["results"][job])
        self.assertEqual(first["results"]["末段验证"]["selected"],changed["results"]["末段验证"]["selected"])
        self.assertFalse(research.assess(changed,{})["supported"])
        self.assertEqual(self.ok("plan",options=dict(self.options,repeats=4))["new"],2)

    def test_invalid_recipe_and_unsafe_features(self):
        for invalid in (dict(kind="ridge",window=True),dict(kind="lag",window=40),dict(kind="shell",window=3),
                         dict(kind="formula",program=dict(FORMULA["program"],code="result=x+col('future')")),
                         dict(kind="formula",program=dict(FORMULA["program"],code="result=open('file')"))):
            response=self.call("plan",options=dict(self.options,candidates=[invalid,FORMULA]))
            self.assertIn(response.status_code,(400,409))
        self.assertEqual(self.call("plan",options=dict(self.options,clean={"dropBlank":1})).status_code,400)
        self.assertEqual(self.call("plan",options=dict(self.options,minGain=100)).status_code,400)

    def start(self,repair=False):
        plan=self.ok("plan",options=self.options)
        return self.ok("team-start",options=self.options,token=plan["token"],modelBudget=2,
                       autoBudget=1,supplementBudget=2,repair=repair)

    def reply(self,role,**body):
        state=self.ok("team-status")
        task=self.board.engine.tasks[state["tasks"][role]]
        key=task["steps"][0]["key"]
        seat=state["planner" if role in ("plan","repair") else "reviewer"]
        self.assertTrue(self.board.engine.claim(seat,key)["readonly"])
        self.board.engine.post(seat,"q1",key,"【阶段汇总】"+research.encode(body))
        return self.ok("team-status")

    def design(self,candidates):
        return self.reply("plan",hypothesis="依照线性趋势进行一步预测能够降低留出误差",
                          criterion="预测留出误差须严格降低两成以上",limitation="结构突变会破坏线性外推的稳定性。",candidates=candidates)

    def test_no_dispatch_after_bad_proposal(self):
        self.start()
        state=self.design([FORMULA])
        self.assertEqual(state["phase"],"阻塞")
        self.assertEqual(len(state["tasks"]),1)

    def test_single_repair_shares_cap_and_freezes_hypothesis(self):
        self.start(repair=True)
        state=self.design([FORMULA])
        self.assertEqual(set(state["tasks"]),{"plan","repair"})
        plan=state["proposal"]
        state=self.reply("repair",hypothesis="另一个不可替换的假设",candidates=research_lab.DEFAULT)
        self.assertEqual(state["proposal"]["hypothesis"],plan["hypothesis"])
        self.assertEqual(state["phase"],"复核",state.get("reason"))
        state=self.reply("review",decision="补充",note="希望增加两次噪声扰动以检查稳定性。",
                         supplement=dict(kind="more-noise",repeats=4))
        self.assertEqual(state["phase"],"待补充")
        self.assertEqual(len(state["tasks"]),state["modelBudget"])
        self.assertNotIn("supplement",state)

    def test_weekly_training_signal(self):
        self.source.write_text("t,y\n"+"".join(f"{i},{i%7}\n" for i in range(100)))
        plan=self.ok("plan",options=self.options)
        self.assertEqual(plan["options"]["candidates"][0],dict(kind="lag",window=7))
        self.assertIn("滞后为 7 期",plan["detail"])

    def test_manual_values_with_parameter_scope(self):
        items={"q1:x":{"q":"q1","facts":{"均值差":{"0.4":.044,"0.55":.065}}}}
        import paper_research
        draft=dict(paper.EMPTY,abstract="频率为 0.40，均值差为 0.044。\n水平 0.55，均值差为 0.044。\n均值差为 0.065。")
        rows=paper_research.audit(draft,items,paper.TOKEN)
        self.assertEqual(rows[0]["status"],"数值相符")
        self.assertIn("不符",rows[1]["status"])
        self.assertIn("确认",rows[2]["status"])

    def test_review_paper_and_evidence(self):
        self.start()
        state=self.design([FORMULA,dict(kind="lag",window=7),dict(kind="ridge",window=3)])
        self.assertEqual(state["phase"],"复核",state.get("reason"))
        state=self.reply("review",decision="补充",note="请再增加两次噪声扰动以检查预测的稳定性。",
                         supplement=dict(kind="more-noise",repeats=4))
        self.assertEqual(state["phase"],"复评",state.get("reason"))
        self.assertEqual(state["supplement"]["new"],2)
        state=self.reply("final",decision="通过",note="已增加两次噪声扰动，证据限于当前序列。")
        self.assertEqual(state["phase"],"已完成",state.get("reason"))
        audit=self.ok("team-audit",id=state["id"],version=state["publication"]["version"])
        self.assertEqual(audit["dispatched"],3)
        self.assertEqual(audit["rounds"][-1]["results"]["末段验证"]["mae"],0)
        bad=copy.deepcopy(state["finalReview"])
        bad["proposal"]["minGain"]=70
        with self.assertRaises(research.HTTPException):
            research.verify_publication(self.source.read_bytes(),"q1",state["supplement"],bad)
        data=dict(revision=0,questions=["q1"],draft=dict(paper.EMPTY,discussion="手工段落。留出 MAE 为 8。"))
        def post(action):
            return self.client.post("/api/manuscript",json=dict(data,action=action))
        result=post("compose-full")
        self.assertEqual(result.status_code,200,result.text[:200])
        data["draft"]=result.json()["draft"]
        compiled=result.json()["compiled"]
        self.assertFalse(compiled["errors"],compiled["errors"])
        self.assertIn("与记录不符",compiled["audit"][0]["status"])
        self.assertIn("手工段落",data["draft"]["discussion"])
        self.assertEqual(sum("[[q1:" in s for s in data["draft"].values()),10)
        self.assertEqual(post("compose-full").json()["draft"],data["draft"])
        word=post("word")
        self.assertEqual(word.status_code,200)
        doc=Document(io.BytesIO(word.content))
        self.assertEqual(len(doc.inline_shapes),1)
        self.assertIn("独立复核通过", "\n".join(p.text for p in doc.paragraphs))
        self.source.write_text("t,y\n1,2\n")
        self.assertNotEqual(post("word").status_code,200)
