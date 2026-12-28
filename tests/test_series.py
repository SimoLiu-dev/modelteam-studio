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
import delivery_paths
import knowledge
import paper_workspace
import programmer
import series
import series_report
import series_replay
import summary_chart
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

    def action(self,action,code=200,**options):
        data=self.client.get("/api/series").json()
        r=self.client.post("/api/series",json=dict(action=action,plan=self.plan,revision=data.get("revision"),**options))
        self.assertEqual(r.status_code,code,r.text)
        return r.json()

    def test_paired_summary_rejects_wrong_counts_and_unmatched_scenarios(self):
        source=self.project/"results/q1_results.csv"
        source.write_text("d,n,b,hit,base\n15,1,0,0,yes\n15,2,0,1,yes\n",encoding="utf8")
        plan=dict(group="d",series="n",scenario="b",outcome="hit",where={"base":"yes"},
                  labels={"1":"单龙","2":"双龙"},xlabel="距离（m）",ylabel="命中数")
        table=self.project/"figures/result_q1_summary.csv"
        header="group,series,hits,scenarios\n"
        table.write_text(header+"15,1,0,1\n15,2,1,1\n",encoding="utf8")
        self.assertEqual(summary_chart.check(source,table,plan),2)
        table.write_text(header+"15,1,1,1\n15,2,1,1\n",encoding="utf8")
        with self.assertRaisesRegex(ValueError,"重新汇总不一致"):
            summary_chart.check(source,table,plan)
        source.write_text("d,n,b,hit,base\n15,1,0,0,yes\n15,2,45,1,yes\n",encoding="utf8")
        with self.assertRaisesRegex(ValueError,"同一组配对"):
            summary_chart.rows(source,plan)

    def test_invalid_word_formula_and_missing_citation_block_delivery(self):
        draft=dict(paper_workspace.EMPTY,methods=r"公式 $\invented{x}$",analysis="见 [@missing]")
        compiled=paper_workspace.compile_text(draft,{})
        self.assertTrue(any("未识别命令" in e for e in compiled["errors"]))
        self.assertTrue(any("引用缺失" in e for e in compiled["errors"]))
        raw=paper_workspace.compile_text(dict(draft,methods=r"公式 \frac{a}{b}"),{})
        self.assertTrue(any("公式定界符" in e for e in raw["errors"]))
        valid=paper_workspace.compile_text(dict(draft,methods=r"公式 $\frac{a_1}{b^2}$",
                                                analysis="见 [@source]",references="source | COMAP. 1997 MCM A."),{})
        self.assertEqual(valid["errors"],[])
        self.assertEqual((valid["review"]["equations"],valid["review"]["cited"]),(1,1))

    def test_series_merge_keeps_conflicting_question_citations_bound_to_their_sources(self):
        order=["q1","q2"]
        data=dict(name="合稿",order=order,questions={q:dict(depends=[]) for q in order})
        q1=dict(paper_workspace.EMPTY,analysis="第一问 [@source] [@shared]",
                references="source | 第一问出处\nshared | 共用出处")
        q2=dict(paper_workspace.EMPTY,analysis="第二问 [@source] [@shared] [@q2-1-source]",
                references="source|第二问出处\nshared|共用出处\nq2-1-source|第三条出处")
        draft=series_report.combine(data,{"q1":{"draft":q1},"q2":{"draft":q2}})
        compiled=paper_workspace.compile_text(draft,{})
        self.assertEqual(compiled["errors"],[])
        self.assertIn("第一问 [1] [2]",compiled["text"]["analysis"])
        self.assertIn("第二问 [3] [2] [4]",compiled["text"]["analysis"])
        self.assertEqual(compiled["text"]["references"].splitlines(),
                         ["[1] 第一问出处","[2] 共用出处","[3] 第二问出处","[4] 第三条出处"])
        self.assertIn("第二问 [@source]",q2["analysis"])

    def test_public_problem_replaces_legacy_instructions_and_keeps_current_summary(self):
        data=dict(name="调度",order=["q1","q2"],questions={
            q:dict(title="需求预测",depends=[]) for q in ("q1","q2")})
        legacy=dict(paper_workspace.EMPTY,problem="低额度复跑。仅一次派工。",analysis="原题要求估计需求 [@a]。采用线性模型。",
                    references="a | 附件", validation="误差为 $0$。\n"+delivery_paths.QUESTION_NOTE+"\nmae = [[q1:mae:1234567890abcdef]]")
        current=dict(paper_workspace.EMPTY,problem="计算调度上界。",analysis="原题要求计算容量。采用整数规划。")
        parts={"q1":dict(draft=legacy),"q2":dict(draft=current,report=dict(problemSource="summary"))}
        result=series_report.combine(data,parts)
        self.assertIn("原题要求估计需求 [@a]。",result["problem"])
        self.assertIn("计算调度上界。",result["problem"])
        self.assertNotIn("派工",result["problem"])
        self.assertNotIn("复跑",result["validation"])
        self.assertIn("误差为 $0$",result["validation"])
        self.assertIn("[[q1:mae:1234567890abcdef]]",result["appendix"])
        self.assertIn("派工",legacy["problem"])

    def test_word_flow_rejects_detached_captions_and_keeps_formula_intro(self):
        self.action("start")
        self.finish("q1",4)
        info=self.board.series.check("q1")
        draft=dict(info["draft"],methods="按下式计算\n$$x=2$$\n"+info["draft"]["methods"])
        items,_=paper_workspace.collect(self.board,["q1"])
        raw=paper_workspace.word(self.board,paper_workspace.compile_text(draft,items),items)
        self.assertEqual(delivery_paths.check_flow(raw)["displays"],1)
        doc=Document(io.BytesIO(raw))
        self.assertTrue(next(p for p in doc.paragraphs if p.text=="按下式计算").paragraph_format.keep_with_next)
        next(p for p in doc.paragraphs if p.style.name=="Caption").paragraph_format.page_break_before=True
        buf=io.BytesIO()
        doc.save(buf)
        with self.assertRaisesRegex(ValueError,"图注"):
            delivery_paths.check_flow(buf.getvalue())

    def test_delivery_prose_uses_relative_paths_and_replaces_local_commands(self):
        project=Path("C:/work/contest")
        text=("参见 C:\\work\\contest\\results\\q1_results.csv 和 https://contest.comap.com/a.pdf。\n"
              "项目根目录复现命令为\n"
              "~~~powershell\n"
              "& 'C:\\Users\\Modeler\\agent\\python.exe' 'C:\\Users\\Modeler\\agent\\solver.py' q1\n"
              "& 'C:\\Users\\Modeler\\agent\\python.exe' 'src/q1_plot.py'\n"
              "~~~\n"
              "单独引用 '/home/analyst/scratch.txt'")
        cleaned=delivery_paths.clean_text(text,project)
        self.assertIn("results/q1_results.csv",cleaned)
        self.assertIn("https://contest.comap.com/a.pdf",cleaned)
        self.assertIn("review/复现说明.txt",cleaned)
        self.assertNotIn("powershell",cleaned)
        self.assertNotIn("C:",cleaned)
        self.assertNotIn("/home/",cleaned)
        with self.assertRaisesRegex(ValueError,"本机绝对路径"):
            delivery_paths.verify_text(b'path="C:/Users/Modeler/private.csv"', "src/q1_solve.py")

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
        source=extra[0] if extra else b.series.task(q)["source"]["files"][0]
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
        prefix=f"figures/result_{q}_main"
        pixel=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        (p/plot).write_text(
            f"from pathlib import Path\nPath('{prefix}.csv').write_bytes(Path('{out}').read_bytes())\n"
            f"for suffix in ('.png', '_grayscale.png'):\n    Path('{prefix}'+suffix).write_bytes({pixel!r})\n"
            f"Path('{prefix}.pdf').write_bytes(b'fixture')\n")
        (p/(prefix+".csv")).write_bytes((p/out).read_bytes())
        for suffix in [".png","_preview.png","_grayscale.png","_grayscale_preview.png"]:
            (p/(prefix+suffix)).write_bytes(pixel)
        for suffix in [".pdf",".svg"]:
            (p/(prefix+suffix)).write_bytes(b"fixture")
        def hashes(names):
            return {name:hashlib.sha256((p/name).read_bytes()).hexdigest() for name in names}
        manifest=dict(dpi=400,claim=q,note="unit",sources=hashes([plot,out]),
                      outputs=hashes([f.relative_to(p).as_posix() for f in p.glob(prefix+"*") if f.suffix!=".json"]),
                      verification=dict(source=out,keys=["id"],columns=["y"],rows=1))
        (p/(prefix+".json")).write_text(json.dumps(manifest))
        send(coder,"verified")
        with patch.object(delivery,"schedule",side_effect=delivery.finish):
            send("codex-1","".join("【"+k+"】"+q+" text" for k in delivery.HEADINGS))
        return self.client.get("/api/series").json()

    def test_planner_choices_never_include_handoff_tables(self):
        (self.project/"inputs/handoff_q1_old.csv").write_text("id,y")
        r=self.client.get("/api/series/inputs")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json(),["inputs/value.csv"])

    def automatic(self):
        self.setup_parallel()
        b=self.board
        b.team=b.engine.team=team_roles.plan((4,0,0))[1]
        for q in ("q1","q2","q3"):
            (self.root/f"programmer-{q}.json").unlink()
        self.plan.update(text="用附件计算平方，再对所得结果求平方。",inputs=["inputs/value.csv"],
                         deep=False,judge=True,maxQuestions=2,planPause=False)
        self.outline=dict(questions=[
            dict(title="初次平方",depends=[],inputs=["inputs/value.csv"],goal="对 y 求平方",output="id,y",acceptance="复算原始数据平方"),
            dict(title="再次平方",depends=["q1"],inputs=[],goal="将交接值再次平方",output="id,y",acceptance="复核原值四次方")])

    def solo(self,kind,who,reply):
        b=self.board
        task=b.engine.tasks[b.series.data[kind]]
        self.assertEqual([s["agent"] for s in task["steps"]],[who])
        key=task["steps"][0]["key"]
        self.assertIsNone(b.engine.claim("codex-2",key))
        turn=b.engine.claim(who,key)
        self.assertTrue(turn["readonly"])
        self.assertTrue(turn["prompt"].startswith(f"@{who} "))
        b.engine.post(who,"general",key,json.dumps(reply,ensure_ascii=False))
        return turn["prompt"]

    def test_autoplan_judge_rework_and_package(self):
        self.automatic()
        b=self.board
        view=self.action("autoplan")
        self.assertEqual(view["judge"]["seat"],"codex-4")
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        self.assertIn("原始", self.solo("planner","codex-1",self.outline))
        self.assertIn("复算原始数据平方",json.loads((self.root/"programmer-q1.json").read_bytes())["config"]["goal"])
        self.assertNotIn("codex-4",b.series.task("q1")["team"]["members"])
        self.finish("q1",4)
        first=b.series.task("q1")["uid"]
        state=self.finish("q2",16)
        self.assertEqual(state["state"],"推进中")
        self.assertEqual(self.client.get("/api/series/package?revision="+state["revision"]).status_code,409)
        vote=dict(scores=[4,3,4,4],evidence={"q1":"平方值核对为四","q2":"四次方为十六，缺单位解释"},
                  decision="返工",fixes={"q2":"说明平方后单位并核对原值四次方"})
        self.assertIn("square",self.solo("judgeTask","codex-4",vote))
        self.assertEqual(first,b.series.task("q1")["uid"])
        self.assertIn("说明平方后单位",b.series.task("q2")["events"][0]["text"])
        self.finish("q2",16)
        self.solo("judgeTask","codex-4",dict(vote,decision="通过",fixes={}))
        result=self.client.get("/api/series").json()
        self.assertEqual(result["state"],"待人工验收",result)
        self.assertEqual(len(result["judge"]["rounds"]),2)
        with zipfile.ZipFile(io.BytesIO(self.client.get("/api/series/package?revision="+result["revision"]).content)) as z:
            self.assertEqual(json.loads(z.read("review/judge.json"))[-1]["total"],15)
            self.assertEqual(json.loads(z.read("review/plan.json"))["questions"][1]["depends"],["q1"])

    def test_autoplan_rejects_unapproved_inputs_and_recovers(self):
        self.automatic()
        self.plan.update(inputs=[],planPause=True)
        self.action("autoplan")
        with self.assertLogs(level="ERROR"):
            self.solo("planner","codex-1",self.outline)
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        self.assertEqual(self.board.series.data["state"],"需处理")
        self.action("resume")
        self.outline["questions"][0]["inputs"]=[]
        self.solo("planner","codex-1",self.outline)
        self.assertEqual(self.board.series.data["state"],"已暂停")
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        self.action("resume")
        self.assertTrue(self.board.series.task("q1"))

    def test_judge_round_limit_and_descendants(self):
        self.automatic()
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        self.finish("q2",16)
        vote=dict(scores=[2,4,4,4],evidence={"q1":"平方值缺少来源","q2":"来源依赖第一问"},
                  decision="返工",fixes={"q1":"确认输入文件的第一列含义"})
        self.solo("judgeTask","codex-4",vote)
        d=self.board.series.data
        self.assertEqual(d["judgments"][0]["rerun"],["q1","q2"])
        self.assertIsNone(self.board.series.task("q2"))
        self.finish("q1",4)
        self.finish("q2",16)
        with self.assertLogs(level="ERROR"):
            self.solo("judgeTask","codex-4",vote)
        count=len(self.board.engine.tasks)
        self.assertEqual(d["state"],"需处理")
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.action("resume")["state"],"需处理")
        self.assertEqual(len(self.board.engine.tasks),count)
        self.assertTrue(self.client.get("/api/series").json()["judge"]["halted"])

    def test_judge_score_gate_and_invalid_replies(self):
        import series_agents
        vote=dict(scores=[1,5,5,5],evidence={"q1":"检验条件不足","q2":"已复算第二问"},decision="通过",fixes={})
        self.assertEqual(series_agents.grade(vote,["q1","q2"])["decision"],"阻塞")
        for bad in [dict(scores=[True,3,4,5]),dict(evidence={"q1":"缺第二问依据"}),dict(decision="返工"),
                    dict(decision="返工",fixes={"q3":"错误的题号"})]:
            with self.assertRaises(ValueError):
                series_agents.grade(dict(vote,**bad),["q1","q2"])

    def test_paused_plan_edit_is_bound_to_inputs_and_revision(self):
        self.automatic()
        self.plan["planPause"]=True
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        b=self.board
        old=b.series.data["revision"]
        self.plan=self.outline
        self.plan["questions"][0]["inputs"]=["inputs/secret.csv"]
        self.action("revise",409)
        self.plan["questions"][0].update(inputs=["inputs/value.csv"],depends=["q2"])
        self.action("revise",409)
        self.plan["questions"][0].update(depends=[],acceptance="另算平方并用平方根反查")
        result=self.action("revise")
        self.assertEqual(result["state"],"已暂停")
        self.assertTrue(result["planning"]["edited"])
        self.assertEqual(self.client.post("/api/series",json=dict(action="revise",revision=old,plan=self.plan)).status_code,409)
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        self.action("resume")
        self.assertIn("平方根反查",b.series.task("q1")["events"][0]["text"])
        self.action("revise",409)

    def test_silent_intake_crosscheck_reassigns_once_without_using_judge(self):
        self.automatic()
        self.plan["deep"]=True
        b=self.board
        b.engine.configure(dict(retries=1,turns=12,reworks=1,minutes=18))
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        uid=b.series.data["review"]
        def send(who,text):
            key=next(s["key"] for s in b.engine.tasks[uid]["steps"] if s["agent"]==who)
            self.assertTrue(b.engine.claim(who,key)["readonly"])
            b.engine.post(who,"general",key,text)
        send("codex-1","@codex-2 题意 @codex-3 约束")
        send("codex-2","明确")
        send("codex-3","可验证")
        step=b.engine.tasks[uid]["steps"][0]
        who,key=step["agent"],step["key"]
        b.engine.claim(who,key)
        b.engine.fail(who,key,"未提交有效回报",True)
        step=b.engine.tasks[uid]["steps"][0]
        self.assertNotIn(step["agent"],("codex-4","codex-1",who))
        self.assertIsNone(b.engine.claim(who,key))
        retry=b.engine.claim(step["agent"],step["key"])
        self.assertTrue(retry["readonly"])
        b.engine.fail(step["agent"],step["key"],"未提交有效回报",True)
        self.assertEqual(b.engine.tasks[uid]["state"],"待处理")

    def test_change_deadline_only_when_paused_without_dispatching(self):
        self.action("start")
        b=self.board
        old=b.series.data["deadline"]
        self.plan=dict(deadline=old+600)
        self.action("deadline",409)
        self.action("pause")
        self.plan["deadline"]=0
        self.action("deadline",409)
        self.plan["deadline"]=old+600
        result=self.action("deadline")
        self.assertEqual(result["state"],"已暂停")
        self.assertEqual(result["deadline"],old+600)
        self.assertEqual(len(b.engine.tasks),1)
        self.assertEqual(self.action("resume")["state"],"推进中")

    def test_restart_keeps_user_gate_and_does_not_repeat_planning(self):
        self.automatic()
        self.plan["planPause"]=True
        self.action("autoplan")
        pending=self.board.series.recovery()
        self.assertEqual(pending["positions"],["自主拆题 · 汇总"])
        self.assertTrue(pending["partial"])
        self.assertEqual(pending["turns"],2)  # Known planner and judge claims; question count is still unknown.
        self.solo("planner","codex-1",self.outline)
        b=self.board
        b.series=series.Series(b)
        self.assertEqual(b.series.view()["state"],"已暂停")
        preview=b.series.recovery()
        self.assertEqual(preview["positions"],["确认分题计划"])
        self.assertFalse(preview["canResume"])
        self.assertFalse(preview["partial"])
        self.assertEqual(preview["turns"],7)
        self.assertFalse(list(self.root.glob("programmer-*.json")))
        b.series.save("推进中")
        b.series.advance(retry=True)
        self.assertTrue(b.series.task("q1"))
        self.assertEqual(len(b.engine.tasks),2)

    def test_series_resume_requeues_only_the_interrupted_question_turn(self):
        self.action("start")
        b=self.board
        job=b.series.task("q1")
        uid=job["uid"]
        leader=job["steps"][0]["key"]
        self.assertIsNotNone(b.engine.claim("codex-1",leader))
        b.engine.post("codex-1","q1",leader,"@codex-2 逐项求解")
        job=b.series.task("q1")
        old=job["steps"][0]["key"]
        events=job["events"]
        self.assertIsNotNone(b.engine.claim("codex-2",old))
        self.restart_contest()
        self.assertEqual(b.series.task("q1")["state"],"已暂停")
        checkpoint=b.series.path.read_bytes()
        preview=self.client.get("/api/cooperation").json()["recovery"]
        self.assertEqual(preview["positions"],["第 1 问求解与配图 · 执行"])
        self.assertEqual([s["turns"] for s in preview["steps"]],[2,3,0])
        self.assertEqual(preview["turns"],5)
        self.assertEqual(preview["steps"][0]["agents"],["codex-2"])
        self.assertTrue(preview["canResume"])
        self.assertEqual(b.series.path.read_bytes(),checkpoint)
        with patch.object(b,"review_online",return_value=["codex-1"]):
            offline=b.series.recovery()
        self.assertFalse(offline["canResume"])
        self.assertIn("等待席位上线 · codex-2",offline["warnings"])
        self.action("resume")
        restored=b.series.task("q1")
        self.assertEqual((restored["uid"],restored["phase"],restored["state"]),(uid,"执行","运行中"))
        self.assertEqual(restored["events"],events)
        self.assertIsNone(b.engine.claim("codex-2",old))
        self.assertIsNotNone(b.engine.claim("codex-2",restored["steps"][0]["key"]))
        self.assertEqual(b.series.recovery()["turns"],4)
        self.assertEqual(len(b.engine.tasks),1)

    def test_delivery_prompt_keeps_body_summary_chart_optional(self):
        self.action("start")
        prompt=self.board.series.task("q1")["events"][0]["text"]
        self.assertIn("摘要图是可选产物",prompt)
        self.assertIn("未生成摘要图不构成阻塞",prompt)

    def test_recovery_counts_unanswered_seats_and_downstream_crosscheck(self):
        b=self.board
        b.team=b.engine.team=team_roles.plan((3,0,0))[1]
        self.action("start")
        task=b.series.task("q1")
        key=task["steps"][0]["key"]
        self.assertIsNotNone(b.engine.claim("codex-1",key))
        b.engine.post("codex-1","q1",key,"@codex-2 求解，@codex-3 检查假设。")
        task=b.series.task("q1")
        key=next(step["key"] for step in task["steps"] if step["agent"]=="codex-3")
        self.assertIsNotNone(b.engine.claim("codex-3",key))
        b.engine.post("codex-3","q1",key,"已核对假设。")
        self.restart_contest()

        preview=b.series.recovery()
        self.assertEqual(preview["retained"],[dict(title="第 1 问席位回报",detail="已保存 1 席，产物待核验")])
        self.assertEqual(preview["steps"][0]["agents"],["codex-2"])
        self.assertEqual([step["turns"] for step in preview["steps"]],[3,5,0])

    def restart_contest(self):
        b=self.board
        app=FastAPI()
        cooperation.install(app,b)
        delivery.install(app,b)
        self.client=TestClient(app)
        self.addCleanup(self.client.close)

    def test_series_resume_waits_for_deadline_extension_after_restart(self):
        self.automatic()
        self.action("autoplan")
        b=self.board
        uid=b.series.data["planner"]
        b.series.data["deadline"]=int(time.time())-1
        b.series.save("推进中")
        self.restart_contest()
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.action("resume")["state"],"需处理")
        self.assertEqual(b.engine.tasks[uid]["state"],"已暂停")
        self.plan=dict(deadline=int(time.time())+600)
        self.action("deadline")
        self.action("resume")
        restored=b.engine.tasks[uid]
        self.assertEqual(restored["state"],"运行中")
        self.assertLessEqual(restored["deadline"],self.plan["deadline"])
        self.assertEqual(b.series.data["planner"],uid)

    def test_series_resume_leaves_manually_paused_turn_in_cockpit(self):
        self.action("start")
        b=self.board
        uid=b.series.task("q1")["uid"]
        b.engine.control(uid,"pause")
        self.restart_contest()
        self.assertEqual(self.action("resume")["recoverable"],0)
        self.assertEqual(b.series.task("q1")["state"],"已暂停")

    def test_series_resume_rejects_changed_question_input_after_restart(self):
        self.action("start")
        self.restart_contest()
        (self.project/"inputs/value.csv").write_text("id,y\n1,3\n",encoding="utf8")
        with self.assertLogs(level="ERROR"):
            result=self.action("resume")
        self.assertEqual(result["state"],"需处理")
        self.assertIn("输入或交接表已变更",result["reason"])
        self.assertEqual(self.board.series.task("q1")["state"],"已暂停")

    def test_series_resume_restores_judge_without_relaunching_verified_questions(self):
        self.automatic()
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        self.finish("q2",16)
        b=self.board
        judge_uid=b.series.data["judgeTask"]
        question_runs=dict(b.series.data["tasks"])
        self.restart_contest()
        self.assertEqual(self.client.get("/api/series").json()["recoverable"],1)
        preview=b.series.recovery()
        self.assertEqual(preview["positions"],["独立评审 · 汇总"])
        self.assertEqual(preview["turns"],1)
        self.assertEqual([r["title"] for r in preview["retained"]],["分题计划","第 1 问","第 2 问"])
        self.assertIn("Word 草稿",preview["retained"][-1]["detail"])
        changed=b.series.recovery({question_runs["q2"]})
        self.assertFalse(changed["canResume"])
        self.assertIn("第 2 问的验收依据已变更，请核对文件。",changed["warnings"])
        self.assertNotIn("第 2 问",[r["title"] for r in changed["retained"]])
        result=self.action("resume")
        self.assertEqual(result["recoverable"],0)
        self.assertEqual(b.series.data["judgeTask"],judge_uid)
        self.assertEqual(b.series.data["tasks"],question_runs)
        with patch.object(series_report,"merge",side_effect=OSError("打包中断")), self.assertLogs(level="ERROR"):
            self.solo("judgeTask","codex-4",dict(scores=[4,3,4,4],evidence={"q1":"平方值核对为四","q2":"独立检查四次方结果"},
                                               decision="通过",fixes={}))
        self.restart_contest()
        preview=b.series.recovery()
        self.assertEqual(preview["positions"],["自动合稿与打包"])
        self.assertEqual(preview["turns"],0)
        self.assertTrue(preview["canResume"])
        self.assertEqual(preview["retained"][-1]["title"],"独立评审")
        self.action("resume")
        self.assertEqual(b.series.data["state"],"待人工验收")
        self.assertEqual(b.series.recovery()["steps"],[])

    def test_restart_recovers_judge_created_before_series_checkpoint(self):
        class ServiceStopped(BaseException):
            pass

        self.automatic()
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        b=self.board
        save=b.series.save

        def interrupted_save(state,reason=""):
            if b.series.data.get("judgeTask"):
                raise ServiceStopped
            save(state,reason)

        with patch.object(b.series,"save",side_effect=interrupted_save):
            with self.assertRaises(ServiceStopped):
                self.finish("q2",16)
        judge_uid=b.series.data["judgeTask"]
        question_runs=dict(b.series.data["tasks"])
        self.assertNotIn("judgeTask",json.loads(b.series.path.read_text("utf8")))

        self.restart_contest()
        self.assertEqual(self.action("resume")["state"],"推进中")
        self.assertEqual(b.series.data["judgeTask"],judge_uid)
        self.assertEqual(b.series.data["tasks"],question_runs)
        self.solo("judgeTask","codex-4",dict(scores=[4,3,4,4],evidence={"q1":"平方值核对为四","q2":"独立检查四次方结果"},
                                           decision="通过",fixes={}))
        self.assertEqual(b.series.data["state"],"待人工验收")

    def test_restart_blocks_review_if_verified_package_is_missing(self):
        self.automatic()
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        self.finish("q2",16)
        b=self.board
        questions=dict(b.series.data["tasks"])
        judge_uid=b.series.data["judgeTask"]
        (self.root/f"delivery-{questions['q2']}.zip").unlink()

        self.restart_contest()
        preview=b.series.recovery()
        self.assertFalse(preview["canResume"])
        self.assertIn("第 2 问的分题清单或交付包不可用。",preview["warnings"])
        self.assertNotIn("第 2 问",[item["title"] for item in preview["retained"]])
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.action("resume")["state"],"需处理")
        self.assertEqual(b.series.data["tasks"],questions)
        self.assertEqual(b.engine.tasks[judge_uid]["state"],"已暂停")

    def test_planning_rejects_changed_attachment_before_writing(self):
        self.automatic()
        self.plan.update(planPause=True)
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        (self.project/"inputs/value.csv").write_text("id,y",encoding="utf8")
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.action("resume")["state"],"需处理")
        self.assertFalse(list(self.root.glob("programmer-*.json")))

    def test_invalid_judge_result_can_be_retried_without_relaunching_solves(self):
        self.automatic()
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        self.finish("q2",16)
        ids=dict(self.board.series.data["tasks"])
        with self.assertLogs(level="ERROR"):
            self.solo("judgeTask","codex-4",{"decision":"通过"})
        self.assertEqual(self.action("resume")["state"],"推进中")
        self.assertEqual(self.board.series.data["tasks"],ids)
        self.solo("judgeTask","codex-4",dict(scores=[4,3,4,4],evidence={"q1":"第一问复核完成","q2":"第二问复核完成"},
                  decision="通过",fixes={}))
        self.assertEqual(self.board.series.data["state"],"待人工验收")

    def test_judge_needs_separate_seat(self):
        self.plan["judge"]=True
        self.action("start",409)
        self.setup_parallel()
        self.plan["judge"]=True
        self.action("start",409)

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
            manifest=json.loads(z.read("review/dependencies.json"))
            link=manifest["edges"][0]
            self.assertEqual((self.project/link["source"]).read_bytes(),(self.project/link["input"]).read_bytes())
            self.assertIn("series_replay.py",z.read("review/复现说明.txt").decode("utf8"))
            self.assertEqual(set(manifest["external_inputs"]),{"q1"})
            self.assertEqual(set(manifest["external_inputs"]["q1"]),{"inputs/value.csv"})
            self.assertEqual(set(manifest["replay_tools"]),{"replay/"+name for name in delivery_paths.TOOLS})
        bundle=self.root/"replay.zip"
        bundle.write_bytes(self.client.get(url).content)
        questions, links=series_replay.load_delivery(bundle)
        self.assertEqual(links,{("q2",link["input"]):"q1"})
        with self.assertRaisesRegex(ValueError,"指定原始附件"):
            series_replay.replay(questions,links,None,sys.executable)
        replayed=self.root/"replayed"
        self.assertEqual(series_replay.replay(questions,links,self.project/"inputs",sys.executable,replayed),0)
        self.assertEqual((replayed/"results/q2_results.csv").read_bytes(),
                         (self.project/"results/q2_results.csv").read_bytes())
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

    def test_selective_rerun_restarts_rejudges_and_replays_with_independent_package(self):
        self.automatic()
        self.plan.update(maxQuestions=3,inputs=["inputs/value.csv","inputs/other.csv"])
        (self.project/"inputs/other.csv").write_text("id,y\n1,5\n")
        self.outline["questions"].append(dict(self.outline["questions"][0],title="独立平方",inputs=["inputs/other.csv"]))
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        self.finish("q3",25)
        self.finish("q2",16)
        b=self.board
        vote=dict(scores=[4,4,4,4],decision="通过",fixes={},
                  evidence={q:"平方值已核对" for q in ("q1","q2","q3")})
        self.solo("judgeTask","codex-4",vote)
        old=b.series.data
        self.assertEqual(old["state"],"待人工验收",old.get("reason"))
        archive=series_report.archive(b.series)
        self.assertEqual(self.action("impact")["rerun"],[])
        self.action("rerun",409,token=self.action("impact")["token"])
        (self.project/"inputs/value.csv").write_text("id,y\n1,3\n")
        preview=self.action("impact")
        self.assertEqual(preview["rerun"],["q1","q2"])
        self.assertEqual(preview["retained"],["q3"])
        self.assertEqual(preview["turns"],7)
        self.assertIn("q1",preview["reasons"]["q2"])
        self.assertEqual(len(b.engine.tasks),5)
        self.action("rerun",token=preview["token"])
        self.assertNotEqual(b.series.data["id"],old["id"])
        self.assertEqual(b.series.data["done"],["q3"])
        self.assertEqual(b.series.task("q3")["uid"],old["tasks"]["q3"])
        self.assertIsNone(b.series.task("q2"))
        self.assertNotIn("judgeTask",b.series.data)
        self.assertEqual(self.client.get("/api/series/package?revision="+old["revision"]).status_code,409)
        self.finish("q1",9)
        new_q2=b.series.task("q2")["uid"]
        self.restart_contest()
        self.assertEqual(b.series.task("q2")["uid"],new_q2)
        self.assertNotIn("judgeTask",b.series.data)
        self.assertEqual(b.series.recovery()["turns"],4)
        self.action("resume")
        self.finish("q2",81)
        self.assertNotEqual(old["judgeTask"],b.series.data["judgeTask"])
        self.solo("judgeTask","codex-4",vote)
        self.assertEqual(len(b.engine.tasks),8)
        self.assertEqual(b.series.data["state"],"待人工验收")
        bundle=series_report.archive(b.series)
        with zipfile.ZipFile(archive) as before,zipfile.ZipFile(bundle) as after:
            self.assertEqual(before.read("questions/q3.zip"),after.read("questions/q3.zip"))
            audit=json.loads(after.read("review/rerun.json"))
            self.assertEqual(audit["retained"],["q3"])
            self.assertEqual(audit["retainedPackages"],{"q3":hashlib.sha256(before.read("questions/q3.zip")).hexdigest()})
            self.assertEqual(len(json.loads(after.read("review/judge.json"))),1)
        questions,links=series_replay.load_delivery(bundle)
        replayed=self.root/"clean"
        self.assertEqual(series_replay.replay(questions,links,self.project/"inputs",sys.executable,replayed),0)
        self.assertEqual((replayed/"results/q2_results.csv").read_text(),"id,y\n1,81\n")

    def test_impact_is_read_only_and_rechecked_before_replacing_interrupted_task(self):
        self.action("start")
        self.action("impact",409)
        self.restart_contest()
        b=self.board
        task=b.series.task("q1")
        snapshot=b.series.path.read_bytes()
        path=self.project/"inputs/value.csv"
        path.write_text("id,y\n1,3\n")
        preview=self.action("impact")
        self.assertEqual(preview["interrupted"],["q1"])
        self.assertEqual(snapshot,b.series.path.read_bytes())
        path.write_text("id,y\n1,4\n")
        self.action("rerun",409,token=preview["token"])
        self.assertEqual(snapshot,b.series.path.read_bytes())
        self.assertEqual(b.series.task("q1")["state"],"已暂停")
        self.action("rerun",token=self.action("impact")["token"])
        self.assertEqual(b.engine.tasks[task["uid"]]["state"],"已终止")
        self.assertNotEqual(b.series.task("q1")["uid"],task["uid"])

    def test_selective_rerun_keeps_unrecorded_verified_parent_and_detects_config_changes(self):
        self.action("start")
        self.action("pause")
        self.finish("q1",4)
        path=self.root/"programmer-q2.json"
        cfg=json.loads(path.read_bytes())
        cfg["config"]["goal"]="按新标准验收"
        cfg["revision"]+=1
        path.write_text(json.dumps(cfg))
        preview=self.action("impact")
        self.assertEqual(preview["retained"],["q1"])
        self.assertEqual(preview["rerun"],["q2"])
        self.assertEqual(preview["turns"],3)
        cfg["config"]["goal"]="再次修改"
        path.write_text(json.dumps(cfg))
        self.action("rerun",409,token=preview["token"])
        self.action("rerun",token=self.action("impact")["token"])
        self.assertIn("再次修改",self.board.series.task("q2")["events"][0]["text"])
        self.assertEqual(self.finish("q2",16)["state"],"待人工验收")

    def test_impact_rechecks_retained_evidence_and_blocks_bad_inputs(self):
        self.action("start")
        self.finish("q1",4)
        self.finish("q2",16)
        (self.project/"src/q2_plot.py").write_text("# revised\n")
        preview=self.action("impact")
        self.assertEqual(preview["retained"],["q1"])
        self.assertEqual(preview["rerun"],["q2"])
        (self.project/"results/q1_results.csv").write_text("changed")
        self.action("rerun",409,token=preview["token"])
        self.assertEqual(self.action("impact")["rerun"],["q1","q2"])
        (self.project/"inputs/value.csv").unlink()
        self.action("impact",409)
        self.assertEqual(len(self.board.engine.tasks),2)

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

    def test_impact_blocks_live_manual_and_offline_turns_and_expires_with_revision(self):
        self.action("start")
        self.action("pause")
        b=self.board
        uid=b.series.task("q1")["uid"]
        (self.project/"inputs/value.csv").write_text("id,y\n1,3\n")
        self.action("impact",409)
        b.engine.control(uid,"pause")
        self.action("impact",409)
        b.engine.control(uid,"stop")
        preview=self.action("impact")
        self.plan["deadline"]+=60
        self.action("deadline")
        self.action("rerun",409,token=preview["token"])
        preview=self.action("impact")
        self.action("rerun",409,token=preview["token"],deadline=0)
        b.review_online=lambda:[]
        self.action("rerun",409,token=preview["token"])
        self.assertEqual(b.series.data["revision"],preview["revision"])
        self.assertEqual(len(b.engine.tasks),1)

    def test_impact_repeats_deep_review_and_preserves_confirmation_gate(self):
        self.setup_parallel()
        self.plan["reviewPause"]=True
        self.action("start")
        self.deep_review("继续")
        self.action("resume")
        self.finish("q1",4)
        self.finish("q2",4)
        self.finish("q3",16)
        path=self.root/"programmer-q2.json"
        cfg=json.loads(path.read_bytes())
        cfg["config"]["goal"]="新约束"
        path.write_text(json.dumps(cfg))
        preview=self.action("impact")
        self.assertEqual(preview["rerun"],["q2","q3"])
        self.assertEqual(preview["retained"],["q1"])
        self.assertTrue(preview["review"])
        self.assertEqual(preview["turns"],11)
        self.action("rerun",token=preview["token"])
        self.deep_review("继续")
        self.restart_contest()
        s=self.board.series
        self.assertEqual(s.recovery()["positions"],["确认审题意见"])
        self.assertFalse(s.recovery()["canResume"])
        self.assertEqual(list(s.data["tasks"]),["q1"])
        self.action("resume")
        self.assertIn("新约束",s.task("q2")["events"][0]["text"])
        self.assertFalse(s.task("q3"))

    def test_impact_keeps_transitive_dependencies_and_replaces_paused_judge(self):
        import series_rerun
        data=dict(order=["q1","q4","q2","q3"],questions={
            "q1":dict(depends=[]),"q2":dict(depends=["q1"]),"q3":dict(depends=["q2"]),"q4":dict(depends=[])})
        self.assertEqual(series_rerun.affected(data,["q1"]),{"q1","q2","q3"})
        self.automatic()
        self.action("autoplan")
        self.solo("planner","codex-1",self.outline)
        self.finish("q1",4)
        self.finish("q2",16)
        self.restart_contest()
        b=self.board
        uid=b.series.data["judgeTask"]
        (self.project/"src/q2_plot.py").write_text("# revised\n")
        preview=self.action("impact")
        self.assertEqual(preview["interrupted"],["judgeTask"])
        self.action("rerun",token=preview["token"])
        self.assertEqual(b.engine.tasks[uid]["state"],"已终止")
        self.restart_contest()
        self.assertNotIn("judgeTask",b.series.data)
        self.assertEqual(b.series.data["done"],["q1"])
        self.action("resume")
        self.finish("q2",16)
        vote=dict(scores=[4,4,4,4],evidence={"q1":"需要核对单位","q2":"核对四次方的单位"},
                  decision="返工",fixes={"q1":"重新核对单位"})
        self.solo("judgeTask","codex-4",vote)
        self.assertEqual(b.series.data["rerun"]["retainedPackages"],{})
        self.assertEqual(b.series.data["rerun"]["judgeRerun"],["q1"])
        self.finish("q1",4)
        self.finish("q2",16)
        self.solo("judgeTask","codex-4",dict(vote,decision="通过",fixes={}))
        self.assertEqual(b.series.data["state"],"待人工验收")

    def test_impact_never_overwrites_a_conflicting_handoff(self):
        self.action("start")
        self.finish("q1",4)
        self.restart_contest()
        s=self.board.series
        table=self.project/delivery.spec(s.task("q2"))["extra"][0]
        original=table.read_bytes()
        table.write_bytes(b"conflict")
        self.assertIn("交接表内容冲突",self.action("impact",409)["detail"])
        self.assertEqual(table.read_bytes(),b"conflict")
        table.unlink()
        preview=self.action("impact")
        self.assertEqual(preview["rerun"],["q2"])
        self.action("rerun",token=preview["token"])
        self.assertEqual(table.read_bytes(),original)
        self.assertEqual(self.finish("q2",16)["state"],"待人工验收")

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

    def test_duplicate_reference_warnings_keep_keys_and_detect_url_or_doi(self):
        same_url={
            "ref-a":"COMAP. Problem A, sec. 1. https://example.org/contest/a/",
            "ref-b":"COMAP. Problem A, sec. 2. https://example.org/contest/a.",
        }
        warnings=series_report.duplicate_reference_warnings(same_url)
        self.assertEqual(len(warnings),1)
        self.assertIn("参考文献疑似同源",warnings[0])
        self.assertIn("ref-a",warnings[0])
        self.assertIn("ref-b",warnings[0])

        distinct_urls={
            "ref-a":"Source A. https://example.org/a",
            "ref-b":"Source B. https://example.org/b",
        }
        self.assertEqual(series_report.duplicate_reference_warnings(distinct_urls),[])

        same_doi={
            "doi-a":"Author. Paper, p. 1. doi:10.1234/example.2026,",
            "doi-b":"Author. Paper, p. 9. https://doi.org/10.1234/example.2026.",
        }
        doi_warnings=series_report.duplicate_reference_warnings(same_doi)
        self.assertEqual(len(doi_warnings),1)
        self.assertIn("doi-a",doi_warnings[0])
        self.assertIn("doi-b",doi_warnings[0])

    def test_raptor_reference_normalizes_one_official_question(self):
        url="https://contest.comap.com/undergraduate/contests/matrix/PDF/1997mcmProblems.htm"
        draft=dict(paper_workspace.EMPTY,
                   problem="第一问 [@a]，第二问 [@b]，另一题 [@other]。",
                   references=f"a | COMAP 1997 The Velociraptor Problem Part 1 {url}\n"
                   f"b | COMAP 1997 The Velociraptor Problem Part 2 {url}\n"
                   f"other | COMAP 1997 Problem B {url}")
        series_report.normalize_raptor_reference(draft)
        self.assertEqual(draft["problem"],"第一问 [@a]，第二问 [@a]，另一题 [@other]。")
        self.assertEqual(set(series_report._reference_entries(draft["references"])),{"a","other"})

    def test_research_summaries_placed_under_correct_questions(self):
        text="第 1 问\n第一问摘要。\n\n第 2 问\n第二问摘要。"
        updated=series_report.append_question_summary(text,"q1","第一问补充实验。")
        updated=series_report.append_question_summary(updated,"q2","第二问补充实验。")
        self.assertEqual(updated,"第 1 问\n第一问摘要。\n第一问补充实验。\n\n第 2 问\n第二问摘要。\n第二问补充实验。")

    def test_formula_lead_flow_validation_checks_colon_intro_with_blank_line(self):
        self.action("start")
        self.finish("q1",4)
        info=self.board.series.check("q1")
        draft=dict(info["draft"],methods="按下式计算：\n\n$$x=2$$\n"+info["draft"]["methods"])
        items,_=paper_workspace.collect(self.board,["q1"])
        raw=paper_workspace.word(self.board,paper_workspace.compile_text(draft,items),items)
        flow=delivery_paths.check_flow(raw)
        self.assertEqual(flow["displays"],1)
        self.assertEqual(flow["formula_leads"],1)

        doc=Document(io.BytesIO(raw))
        lead=next(p for p in doc.paragraphs if p.text=="按下式计算：")
        self.assertTrue(lead.paragraph_format.keep_with_next)
        lead.paragraph_format.keep_with_next=False
        buf=io.BytesIO()
        doc.save(buf)
        with self.assertRaisesRegex(ValueError,"公式引导段缺少同页保护"):
            delivery_paths.check_flow(buf.getvalue())

        plain_draft=dict(info["draft"],methods="下面给出计算结果。\n\n$$x=2$$\n"+info["draft"]["methods"])
        plain_raw=paper_workspace.word(self.board,paper_workspace.compile_text(plain_draft,items),items)
        self.assertEqual(delivery_paths.check_flow(plain_raw)["formula_leads"],0)

    def test_synthetic_offline_merge_mixed_formats_refs_and_formula_flow(self):
        self.action("start")
        b,p=self.board,self.project

        def solve_with_summary(q,expected,summary_body):
            uid=b.series.data["tasks"][q]
            def send(who,text):
                key=b.engine.tasks[uid]["steps"][0]["key"]
                turn=b.engine.claim(who,key)
                self.assertIn("整题",turn["prompt"])
                b.engine.post(who,q,key,text)
            coder=b.engine.tasks[uid]["team"]["programmer"]
            send("codex-1","@"+coder+" 独立执行")
            extra=delivery.spec(b.engine.tasks[uid])["extra"]
            source=extra[0] if extra else b.series.task(q)["source"]["files"][0]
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
            prefix=f"figures/result_{q}_main"
            pixel=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
            (p/plot).write_text(
                f"from pathlib import Path\nPath('{prefix}.csv').write_bytes(Path('{out}').read_bytes())\n"
                f"for suffix in ('.png', '_grayscale.png'):\n    Path('{prefix}'+suffix).write_bytes({pixel!r})\n"
                f"Path('{prefix}.pdf').write_bytes(b'fixture')\n")
            (p/(prefix+".csv")).write_bytes((p/out).read_bytes())
            for suffix in [".png","_preview.png","_grayscale.png","_grayscale_preview.png"]:
                (p/(prefix+suffix)).write_bytes(pixel)
            for suffix in [".pdf",".svg"]:
                (p/(prefix+suffix)).write_bytes(b"fixture")
            def hashes(names):
                return {name:hashlib.sha256((p/name).read_bytes()).hexdigest() for name in names}
            manifest=dict(dpi=400,claim=q,note="unit",sources=hashes([plot,out]),
                          outputs=hashes([f.relative_to(p).as_posix() for f in p.glob(prefix+"*") if f.suffix!=".json"]),
                          verification=dict(source=out,keys=["id"],columns=["y"],rows=1))
            (p/(prefix+".json")).write_text(json.dumps(manifest))
            send(coder,"verified")
            with patch.object(delivery,"schedule",side_effect=delivery.finish):
                send("codex-1",summary_body)

        q1_sections=dict((k,f"第一问{k}。") for k in delivery.HEADINGS)
        q1_sections["问题重述"]="求输入数据的平方。"
        q1_sections["分析"]="依据 [@comap-a] 建立平方关系。"
        q1_sections["模型"]="按下式计算：\n\n$$y=x^2$$"
        q1_sections["参考文献"]="comap-a | Synthetic Source, Part A. https://example.org/synthetic/ref/"
        solve_with_summary("q1",4,"".join("【"+k+"】"+v for k,v in q1_sections.items()))

        q2_sections=dict((k,f"第二问{k}。") for k in delivery.HEADINGS)
        q2_sections["分析"]="结合上游结果 [@comap-b] 继续计算。"
        q2_sections["参考文献"]="comap-b | Synthetic Source, Part B. https://example.org/synthetic/ref."
        solve_with_summary("q2",16,"".join("【"+k+"】"+v for k,v in q2_sections.items()))

        real_check=b.series.check
        def mixed_check(q):
            info=real_check(q)
            if q=="q2":
                info=dict(info,report=dict(info["report"],problemSource="title"))
            return info

        with patch.object(b.series,"check",side_effect=mixed_check):
            series_report.merge(b.series)

        bundle=series_report.archive(b.series)
        with zipfile.ZipFile(bundle) as z:
            word=z.read("paper/manuscript.docx")
            flow=delivery_paths.check_flow(word)
            self.assertGreaterEqual(flow["formula_leads"],1)
            delivery_paths.check_document(word,"paper/manuscript.docx")
            deps=json.loads(z.read("review/dependencies.json"))
            self.assertGreaterEqual(deps["paper_review"]["flow"]["formula_leads"],1)
            checks=deps["checks"]
            self.assertTrue(any("参考文献疑似同源" in c and "comap-a" in c and "comap-b" in c for c in checks),checks)
            self.assertTrue(any("第 2 问缺少独立【问题重述】" in c for c in checks),checks)
            draft=json.loads(z.read("paper/draft.json"))
            self.assertIn("comap-a |",draft["references"])
            self.assertIn("comap-b |",draft["references"])
            self.assertIn("求输入数据的平方。",draft["problem"])
            self.assertIn("再次平方",draft["problem"])
