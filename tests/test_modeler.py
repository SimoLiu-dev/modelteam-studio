import tempfile
import json
import deep_review
import wrapper_api
import unittest
from unittest.mock import patch
import room_io
import team_roles
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from model_board import install
from store import MessageStore


class Modeling(unittest.TestCase):
    def test_two_sessions_of_one_provider_review(self):
        _, self.board.team = team_roles.plan((0,2,0))
        self.board.review_online=lambda:set(self.board.team["members"])
        self.start_review().raise_for_status()
        self.assertEqual(list(self.deep()["pending"]),["claude-2"])
        self.reply("claude-2")
        self.assertEqual(list(self.deep()["pending"]),["claude-1"])
        self.reply("claude-1")
        self.assertEqual(self.deep()["phase"],"通过")

    def test_api_only_team_produces_manual_execution_handoff(self):
        _, self.board.team = team_roles.plan((0,0,2))
        self.board.review_online=lambda:set(self.board.team["members"])
        self.begin_debate().raise_for_status()
        for i, seat in enumerate(self.board.team["members"]):
            self.submit(seat,self.proposal(i))
        for seat in self.board.team["members"]:
            self.submit(seat,self.scores(seat))
        debate=self.debate()
        self.assertFalse(debate["pending"])
        self.assertEqual(debate["phase"],"实验验证")
        self.assertIn("experiments.py",debate["manual"]["command"])
        self.assertEqual(len(debate["ranking"]),2)
        self.assertLessEqual(debate["ranking"][0]["total"],25)

    def test_board_accepts_task_coordinator_only(self):
        self.board.store.add("user","@codex-1 【q1 · 建模】请分工",channel="q1")
        self.board.store.add("claude","【阶段汇总】非本轮总控",channel="q1")
        self.assertEqual(self.board.rounds()[0]["status"],"进行中")
        self.board.store.add("codex-1","【阶段汇总】按要求核对方案",channel="q1")
        row=self.board.rounds()[0]
        self.assertEqual(row["leader"],"codex-1")
        self.assertEqual(row["status"],"待复核")

    def test_snapshot_sharing_violation(self):
        with patch.object(Path, "read_text", side_effect=[PermissionError(), '{"revision":2}']):
            self.assertEqual(room_io.read_snapshot(Path("snapshot")), {"revision":2})
        with patch.object(Path, "read_text", side_effect=PermissionError()), patch.object(room_io.time,"sleep"):
            with self.assertRaises(PermissionError):
                room_io.read_snapshot(Path("snapshot"))

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        project=root/"demo"
        (project/"inputs").mkdir(parents=True)
        self.csv=project/"inputs/history.csv"
        self.csv.write_text("day,y\n1,4\n2,\n3,5\n",encoding="utf8")
        app=FastAPI()
        self.board=install(app,project,root,MessageStore(str(root/"log.jsonl")))
        self.board.review_online=lambda:set(deep_review.TEAM)
        self.client=TestClient(app)

    def post(self,action="load",q="q1",**kw):
        return self.client.post("/api/modeler/"+q,json=dict(action=action,**kw))

    def pg(self,action="load",**kw):
        return self.client.post("/api/programmer/q1",json=dict(action=action,**kw))

    def plan(self):
        c=self.post().json()["config"]
        c.update(problem="问题一：预测下一周的需求。要求预测非负。\n问题二：根据第一问优化库存。",goal="预测需求",
                 inputs=["inputs/history.csv"],constraints="预测值非负",output="逐日预测与误差",assumptions="周期稳定，按周检查",
                 family="forecast",baseline="last",candidate="seasonal",metric="mae",direction="min",
                 reason="已有周周期，先验证",validation="滚动验证",equation=r"\hat y_t=y_{t-7}",
                 symbols=[dict(name="y_t",meaning="需求",unit="件",kind="观测量")])
        return c

    def test_analysis(self):
        c=self.plan()
        d=self.post("analyze",config=c,revision=0).json()
        self.assertEqual(d["recommendation"]["family"],"forecast")
        self.assertEqual(len(d["questions"]),2)
        self.assertIn("非负",d["questions"][0]["constraints"])
        self.assertEqual(d["profiles"]["inputs/history.csv"]["columns"][1]["missing"],1)
        self.assertEqual(self.post().json()["revision"],0)
        self.assertEqual(self.post(q="../q1").status_code,404)
        self.assertEqual(self.post(q="q0").status_code,400)
        self.assertEqual(self.post("save",revision=0,config=dict(c,inputs=["inputs/../a"])).status_code,400)

    def debate(self):
        return self.post("debate_poll").json()["debate"]

    def begin_debate(self, **options):
        c=dict(self.plan(),equation="",symbols=[],reason="",assumptions="",candidate="")
        self.ticket=self.post("save",config=c,revision=0).json()["fingerprint"]
        return self.post("debate_start",revision=1,fingerprint=self.ticket,**options)

    def submit(self,name,value,marker=None,auth=True):
        key=marker or self.debate()["pending"][name]
        deep_review.receive(self.board,dict(sender=name,channel="q1",metadata=dict(review_agent=auth),
                                          text=key+json.dumps(value,ensure_ascii=False)))

    def proposal(self,i):
        return dict(method=["seasonal","moving","trend","ridge"][i],
                    title=["上周同日","移动均值","局部趋势","岭回归"][i],equation=f"y_t=x_{{t-{i+1}}}",
                    approach=f"使用第 {i+1} 个滞后量预测未来的需求值",assumption="历史规律在验证阶段保持稳定",
                    validation="滚动切分并独立核验七天窗口",risk="节假日可能出现结构突变")

    def proposals(self):
        for i,n in enumerate(deep_review.TEAM):
            self.submit(n,self.proposal(i))
        self.assertEqual(self.debate()["phase"],"交叉评估")

    def scores(self,name,block=False):
        d=self.debate()
        return {"ratings":{k:dict(scores=[5-i]*5,reason="滚动评估具备可比性，需要检查周期失效",veto=block)
                for i,(k,n) in enumerate(d["authors"].items()) if n!=name}}

    def start_race(self):
        self.begin_debate(top=2,parallel=True,repeats=2).raise_for_status()
        self.proposals()
        for seat in deep_review.TEAM:
            self.submit(seat,self.scores(seat))
        d=self.debate()
        self.assertEqual(d["job"].get("stage"),"baseline")
        self.assertEqual(list(d["pending"]),["codex-2"])
        return d

    def workdir(self,seat):
        import model_debate
        key=self.debate()["pending"][seat]
        return model_debate.execution_dir(self.board.path.parent,"q1",seat,key,self.board.project)

    def solve_route(self,seat,offset,wrong=False):
        import subprocess, solver
        root=self.workdir(seat)
        if not (root/"src/q1_check.py").exists():
            (root/"src/q1_check.py").write_text(
                "import json,csv\nr=next(csv.DictReader(open('results/q1_results.csv')))\n"
                "json.dump({'mae':{'value':abs(float(r['pred'])-5),'unit':'u'}},open('results/q1_metrics.json','w'))\n")
        key="bad" if wrong else "3"
        (root/"src/q1_solve.py").write_text(
            f"open('results/q1_results.csv','w').write('day,pred\\n{key},{offset}\\n')\n")
        subprocess.run([solver.ENV,solver.ROOT/"solver.py","q1","--input","inputs/history.csv"],
                       cwd=root,check=True,capture_output=True,timeout=30)
        self.submit(seat,dict(status="done",note="按统一评估规则完成独立复跑。"))
        return root

    def test_parallel_requires_two_coding_seats(self):
        _, self.board.team=team_roles.plan((1,0,1))
        self.board.review_online=lambda:set(self.board.team["members"])
        self.assertEqual(self.begin_debate(top=2,parallel=True).status_code,409)
        self.assertIsNone(self.debate())

    def test_race_cannot_advance_without_baseline_evidence(self):
        self.start_race()
        self.submit("codex-2",dict(status="done",note="没有实际执行就提交完成状态"))
        d=self.debate()
        self.assertEqual(d["phase"],"实验受阻")
        self.assertFalse(d["pending"])
        self.assertEqual(self.post("debate_verify",revision=2,fingerprint=self.ticket,pending={}).status_code,409)

    def test_route_retry_preserves_other_result_and_excludes_stale_reply(self):
        self.start_race()
        base=self.solve_route("codex-2",4)
        d=self.debate()
        self.assertEqual(d["job"]["stage"],"routes")
        a,b=d["pending"]
        self.assertNotIn("codex-2",(a,b))
        self.assertEqual(len({base,self.workdir(a),self.workdir(b)}),3)
        old=d["pending"][a]
        self.solve_route(a,6,wrong=True)
        self.assertEqual(list(self.debate()["pending"]),[b])
        self.solve_route(b,7)
        d=self.debate()
        self.assertEqual(d["phase"],"实验受阻")
        self.assertIn("样本",d["reason"])
        self.assertFalse(d.get("result"))
        self.post("debate_retry",target=a,revision=2,pending={},fingerprint=self.ticket).raise_for_status()
        self.assertEqual(list(self.debate()["pending"]),[a])
        self.submit(a,dict(status="blocked",note="过期回复不应影响新任务"),old)
        self.assertEqual(list(self.debate()["pending"]),[a])
        self.solve_route(a,5)
        d=self.debate()
        self.assertEqual(d["job"]["stage"],"paired")
        self.assertEqual(list(d["pending"]),["codex-2"])
        final=self.workdir("codex-2")
        self.assertEqual(len(list((final/"src").glob("q1_algo_*.py"))),3)
        self.assertEqual((final/"src/q1_score.py").read_bytes(),(base/"src/q1_check.py").read_bytes())
        (final/"src/q1_score.py").write_text("raise SystemExit")
        with self.assertRaises(ValueError):
            self.workdir("codex-2")
        self.submit("codex-2",dict(status="done",note="评分器被修改，不可采用"))
        self.assertEqual(self.debate()["phase"],"实验受阻")

    def test_changed_scorer_blocks_parallel_collection(self):
        self.start_race()
        self.solve_route("codex-2",4)
        a,b=self.debate()["pending"]
        self.solve_route(a,5)
        path=self.workdir(b)/"src/q1_check.py"
        path.write_text(path.read_text()+"\n# changed")
        with self.assertRaises(ValueError):
            self.workdir(b)
        self.submit(b,dict(status="done",note="评分器已改动不应允许通过"))
        self.assertEqual(self.debate()["phase"],"实验受阻")
        self.assertFalse(self.debate().get("result"))

    def test_two_coders_can_reuse_programmer_and_recheck_independent_artifacts(self):
        _, self.board.team=team_roles.plan((2,0,0))
        self.board.review_online=lambda:set(self.board.team["members"])
        self.begin_debate(top=2,parallel=True).raise_for_status()
        for i,name in enumerate(self.board.team["members"]):
            self.submit(name,self.proposal(i))
        for name in self.board.team["members"]:
            self.submit(name,self.scores(name))
        self.solve_route("codex-2",4)
        d=self.debate()
        self.assertEqual(set(d["pending"]),{"codex-1","codex-2"})
        for name,key in d["pending"].items():
            prompt=deep_review.task(self.board.path.parent,"q1",name,key)
            self.assertEqual(sum(m in prompt for m in ["seasonal","moving"]),1)
        path=self.solve_route("codex-2",6)
        self.solve_route("codex-1",5)
        self.assertEqual(list(self.debate()["pending"]),["codex-2"])
        self.workdir("codex-2")
        (path/"results/q1_results.csv").write_text("tampered")
        with self.assertRaises(ValueError):
            self.workdir("codex-2")

    def test_race_skips_vetoed_alternatives(self):
        self.begin_debate(top=2,parallel=True).raise_for_status()
        self.proposals()
        for seat in deep_review.TEAM:
            ratings=self.scores(seat)
            for label,row in ratings["ratings"].items():
                row["veto"]=label!="A"
            self.submit(seat,ratings)
        d=self.debate()
        self.assertFalse(d["pending"])
        self.assertNotIn("job",d)
        self.assertIn("不足",d["reason"])

    def test_debate_independence_and_no_self_vote(self):
        self.begin_debate().raise_for_status()
        d=self.debate()
        key=d["pending"]["codex-1"]
        data=self.board.path.parent
        self.submit("codex-2",self.proposal(0),key)
        self.submit("codex-1",self.proposal(0),auth=False)
        self.assertFalse(self.debate()["plans"])
        self.submit("codex-1",self.proposal(0))
        prompt=deep_review.task(data,"q1","deepseek",d["pending"]["deepseek"])
        for private in ("库存","history.csv","seasonal"):
            self.assertNotIn(private,prompt)
        self.submit("codex-2",self.proposal(0))
        self.assertIn("codex-2",self.debate()["errors"])
        self.submit("codex-2",self.proposal(1),d["pending"]["codex-2"])
        self.assertNotIn("codex-2",self.debate()["plans"])
        for i,n in enumerate(deep_review.TEAM[1:],1):
            self.submit(n,self.proposal(i))
        d=self.debate()
        self.assertIsNone(deep_review.task(data,"q1","codex-1",key))
        prompt=deep_review.task(data,"q1","codex-1",d["pending"]["codex-1"])
        self.assertNotIn("seasonal",prompt)
        self.assertIn("moving",prompt)
        self.assertNotIn("codex-2",prompt)
        ballot=self.scores("codex-1")
        own=next(k for k,v in d["authors"].items() if v=="codex-1")
        ballot["ratings"][own]=next(iter(ballot["ratings"].values()))
        self.submit("codex-1",ballot)
        self.assertFalse(self.debate()["ballots"])
        malformed=self.scores("codex-1")
        next(iter(malformed["ratings"].values()))["scores"][0]=True
        self.submit("codex-1",malformed)
        self.assertFalse(self.debate()["ballots"])

    def test_debate_handoff_without_overwriting_programmer(self):
        import model_debate
        base=self.pg().json()["config"]
        self.pg("save",config=dict(base,seed=77,goal="原始配置"),revision=0).raise_for_status()
        self.begin_debate(top=2,repeats=4).raise_for_status()
        self.proposals()
        for agent in deep_review.TEAM:
            self.submit(agent,self.scores(agent))
        d=self.debate()
        self.assertEqual(d["phase"],"实验验证")
        self.assertEqual(list(d["pending"]),["codex-2"])
        self.assertEqual(d["ranking"][0]["total"],75)
        job=d["job"]
        self.assertEqual(job["config"]["seed"],77)
        self.assertEqual(job["config"]["experiment"]["repeats"],4)
        self.assertEqual(job["config"]["experiment"]["methods"],["last"]+[x["method"] for x in d["ranking"][:2]])
        key=d["pending"]["codex-2"]
        data=self.board.path.parent
        root=model_debate.execution_dir(data,"q1","codex-2",key,self.board.project)
        self.assertEqual((root/"inputs/history.csv").read_bytes(),self.csv.read_bytes())
        self.assertIn("experiments.py",deep_review.task(data,"q1","codex-2",key))
        self.assertEqual(self.pg().json()["config"]["goal"],"原始配置")
        self.assertEqual(self.pg().json()["debate"]["job"]["id"],job["id"])
        self.submit("codex-2",dict(status="done",note="口头宣称完成不能代替实验记录"))
        self.assertEqual(self.debate()["phase"],"实验受阻")
        self.assertFalse(self.debate().get("result"))
        self.post("debate_retry",revision=2,fingerprint=self.ticket,pending={}).raise_for_status()
        self.assertNotEqual(self.debate()["job"]["folder"],job["folder"])
        self.post("debate_stop",revision=3,pending=self.debate()["pending"]).raise_for_status()
        self.assertFalse(self.debate()["pending"])
        self.assertFalse(self.post().json()["approved"])

    def test_debate_veto_and_input_change(self):
        self.begin_debate().raise_for_status()
        self.proposals()
        for n in deep_review.TEAM:
            self.submit(n,self.scores(n,block=True))
        self.assertEqual(self.debate()["phase"],"无可行方案")
        self.assertNotIn("job",self.debate())
        self.post("debate_start",revision=2,fingerprint=self.ticket).raise_for_status()
        self.csv.write_text("day,y\n1,999\n",encoding="utf8")
        self.assertEqual(self.debate()["phase"],"已失效")
        self.submit("claude",self.proposal(3))
        self.assertEqual(self.debate()["phase"],"已失效")
        self.assertFalse(self.debate()["pending"])

    def start_review(self):
        s=self.post("save",config=self.plan(),revision=0).json()
        self.ticket=s["fingerprint"]
        self.args=dict(revision=1,fingerprint=self.ticket)
        return self.post("deep_start",**self.args)

    def deep(self):
        return self.post("deep_poll").json()["deep"]

    def reply(self,name,value="通过",key=None,verified=True,q="q1"):
        d=self.deep()
        key=key or d["pending"][name]
        if isinstance(value,str):
            value=dict(decision=value,evidence="按时间递推时需保证历史观测可得",action="核查第一个窗口可用历史天数")
            if d and d.get("protocol")==2 and d["phase"]=="评审":
                if value["decision"]=="返工":
                    value["findings"]=[dict(field="validation",problem="首窗可用历史长度未明确",accept="必须明示至少七天可见记录")]
                if name in ("codex-2","deepseek") and d["rounds"][-1].get("verify"):
                    value["checks"]={k:dict(ok=True,evidence="滚动首窗的历史长度已明确")
                                     for k in d["rounds"][-1]["verify"]}
        deep_review.receive(self.board,dict(sender=name,channel=q,metadata=dict(review_agent=verified),
                                            text=key+json.dumps(value,ensure_ascii=False)))

    def round(self,verdict):
        self.reply("codex-1")
        self.reply("codex-2")
        self.reply("deepseek",verdict)
        self.assertEqual(set(self.deep()["pending"]),{"claude"})
        self.reply("claude",verdict)

    def test_round_trip_and_reapproval(self):
        self.start_review().raise_for_status()
        d=self.deep()
        old=d["pending"]["codex-2"]
        data=self.board.path.parent
        prompt=deep_review.task(data,"q1","codex-2",old)
        self.assertIn("空值数",prompt)
        self.assertNotIn("history.csv",prompt)
        self.assertNotIn("库存",prompt)
        self.round("返工")
        self.assertIsNone(deep_review.task(data,"q1","codex-2",old))
        self.reply("codex-1",dict(patch=dict(validation="逐周滚动，不足一周的首个窗口不计入测试")))
        self.assertEqual(self.post().json()["config"]["validation"],"滚动验证")
        self.reply("codex-2",key=old)
        self.assertFalse(self.deep()["rounds"][-1]["votes"])
        self.round("通过")
        self.assertEqual(self.deep()["phase"],"通过")
        self.assertFalse(self.deep()["pending"])
        review=dict(revision=2,fingerprint=self.ticket,decision="通过",note="确认修订后的时间划分")
        self.assertEqual(self.post("review",**review).status_code,409)
        s=self.post("deep_adopt",revision=2,fingerprint=self.ticket).json()
        self.assertNotEqual(s["fingerprint"],self.ticket)
        self.assertFalse(s["approved"])
        self.assertTrue(self.post("review",**dict(review,revision=3,fingerprint=s["fingerprint"])).json()["approved"])
        self.assertIn("逐周滚动",self.pg(model_ticket=s["fingerprint"]).json()["config"]["goal"])
        self.assertEqual(self.pg(model_ticket=self.ticket).status_code,409)

    def test_identity_partial_replay_stop_and_retry(self):
        self.start_review().raise_for_status()
        d=self.deep()
        key=d["pending"]["codex-1"]
        self.reply("claude",key=key)
        self.reply("codex-1",key=key,verified=False)
        self.reply("codex-1",key=key,q="q2")
        self.assertEqual(self.deep(),d)
        self.reply("codex-1",key=key)
        self.reply("codex-1","阻塞",key=key)
        self.assertEqual(self.deep()["rounds"][0]["votes"]["codex-1"]["decision"],"通过")
        args=dict(revision=2,fingerprint=self.ticket)
        self.assertEqual(self.post("deep_retry",pending=d["pending"],**args).status_code,409)
        self.post("deep_retry",pending=self.deep()["pending"],**args).raise_for_status()
        self.assertEqual(set(self.deep()["pending"]),{"codex-2","deepseek"})
        self.assertNotEqual(d["pending"]["deepseek"],self.deep()["pending"]["deepseek"])
        old=self.deep()["pending"]["deepseek"]
        self.post("deep_stop",revision=3).raise_for_status()
        self.reply("deepseek",key=old)
        self.assertEqual(self.deep()["phase"],"已停止")
        self.assertFalse(self.deep()["pending"])

    def test_block_and_override(self):
        self.start_review().raise_for_status()
        for n in deep_review.ROLES:
            self.reply(n,"阻塞" if n=="deepseek" else "通过")
        self.reply("claude","通过")
        self.assertIn("claude",self.deep()["errors"])
        self.reply("claude","阻塞")
        self.assertEqual(self.deep()["phase"],"阻塞")
        self.assertEqual(self.post("review",revision=2,fingerprint=self.ticket,decision="通过",note="手动").status_code,409)

    def test_patch_constraints_and_budget(self):
        self.start_review().raise_for_status()
        for i in range(2):
            self.round("返工")
            self.reply("codex-1",dict(patch=dict(goal="换一个问题")))
            self.assertIn("codex-1",self.deep()["errors"])
            self.reply("codex-1",dict(patch=dict(validation=f"重新检查周期性，按{i+1}月划分")))
        self.round("返工")
        self.assertEqual(self.deep()["phase"],"返工已达上限")
        self.assertFalse(self.deep()["pending"])
        self.assertEqual(len(self.deep()["rounds"]),3)

    def test_unresolved_item_cannot_be_waived(self):
        self.start_review().raise_for_status()
        self.round("返工")
        self.reply("codex-1",dict(patch=dict(reason="与首窗无关的修改")))
        self.assertIn("validation",self.deep()["errors"]["codex-1"])
        self.reply("codex-1",dict(patch=dict(validation="明确逐周向前滚动")))
        d=self.deep()
        issue,=d["rounds"][-1]["verify"]
        self.assertEqual(d["findings"][issue]["by"],"deepseek")
        self.assertIn(issue,deep_review.task(self.board.path.parent,"q1","codex-2",d["pending"]["codex-2"]))
        self.reply("codex-1")
        self.reply("deepseek")
        vote=dict(decision="通过",evidence="首个窗口历史长度依然存疑",action="必须明确至少七个可用观测")
        self.reply("codex-2",vote)
        self.assertIn("codex-2",self.deep()["errors"])
        vote["checks"]={issue:dict(ok=False,evidence="没有明确首窗的可见记录数量")}
        self.reply("codex-2",vote)
        self.assertNotIn("claude",self.deep()["pending"])
        self.reply("codex-2",dict(vote,decision="返工"))
        self.reply("claude","通过")
        self.assertIn("claude",self.deep()["errors"])
        self.reply("claude","返工")
        self.reply("codex-1",dict(patch=dict(validation="至少七个可用观测后才开始滚动验证")))
        self.round("通过")
        self.assertEqual(self.deep()["phase"],"通过")
        self.assertEqual(len(self.deep()["findings"]),1)

    def test_pause_resume_and_single_retry(self):
        self.start_review().raise_for_status()
        self.reply("codex-1")
        before=self.deep()
        args=dict(revision=2,fingerprint=self.ticket,pending=before["pending"])
        self.board.review_online=lambda:{"codex-2"}
        self.assertEqual(self.post("deep_retry",target="codex-1",**args).status_code,409)
        self.post("deep_retry",target="codex-2",**args).raise_for_status()
        current=self.deep()
        self.assertEqual(before["pending"]["deepseek"],current["pending"]["deepseek"])
        self.assertNotEqual(before["pending"]["codex-2"],current["pending"]["codex-2"])
        self.post("deep_pause",revision=3,pending=current["pending"]).raise_for_status()
        self.reply("deepseek",key=current["pending"]["deepseek"])
        self.assertFalse(self.deep()["pending"])
        self.assertEqual(self.deep()["phase"],"已暂停")
        self.assertEqual(self.post("deep_resume",revision=4,fingerprint=self.ticket).status_code,409)
        self.board.review_online=lambda:set(deep_review.TEAM)
        self.post("deep_resume",revision=4,fingerprint=self.ticket).raise_for_status()
        self.assertEqual(set(self.deep()["pending"]),{"codex-2","deepseek"})
        self.assertNotEqual(current["pending"]["deepseek"],self.deep()["pending"]["deepseek"])
        self.reply("codex-2")
        self.reply("deepseek")
        self.reply("claude")
        self.assertEqual(self.deep()["phase"],"通过")

    def test_no_untracked_leader_rework(self):
        self.start_review().raise_for_status()
        for n in deep_review.ROLES:
            self.reply(n)
        self.reply("claude","返工")
        self.assertIn("claude",self.deep()["errors"])
        self.reply("claude",dict(decision="返工",evidence="未解释非负约束如何保证",action="补足非负约束的假设依据",
                                 findings=[dict(field="assumptions",problem="未声明观测需求值的符号",accept="明确历史日需求量非负")]))
        self.assertEqual(self.deep()["phase"],"修订")
        self.reply("codex-1",dict(patch=dict(assumptions="日需求量非负，周期为七天")))
        self.round("通过")
        self.assertEqual(self.deep()["phase"],"通过")

    def test_legacy_inflight_review(self):
        self.start_review().raise_for_status()
        path=self.board.path.parent/"modeler-q1.json"
        record=json.loads(path.read_text("utf8"))
        for field in ("protocol","findings","sent_at"):
            record["deep"].pop(field)
        path.write_text(json.dumps(record),encoding="utf8")
        self.round("返工")
        self.reply("codex-1",dict(patch=dict(validation="明确七天滞后可用历史")))
        self.round("通过")
        self.assertEqual(self.deep()["phase"],"通过")

    def test_receipt_validation_and_distinct_findings(self):
        with self.assertRaises(ValueError):
            deep_review.parse('{"checks":{"R1-1":false,"R1-1":true}}')
        self.start_review().raise_for_status()
        item=dict(field="validation",problem="验证首窗历史长度不明",accept="明确至少七天可用历史")
        vote=dict(decision="返工",evidence="需检查可见数据范围和变量",action="核查首窗和公式说明",
                  findings=[item,dict(item,field="goal")])
        self.reply("codex-2",vote)
        self.assertFalse(self.deep()["findings"])
        vote["findings"][1]=dict(field="equation",problem="未明确预测结果取值区间",accept="明确预测结果的非负约束")
        self.reply("codex-2",vote)
        self.reply("codex-1")
        self.reply("deepseek")
        self.reply("claude","返工")
        self.assertEqual(list(self.deep()["findings"]),["R1-1","R1-2"])
        self.reply("codex-1",dict(patch=dict(validation="至少七天可用历史")))
        self.assertIn("equation",self.deep()["errors"]["codex-1"])
        self.reply("codex-1",dict(patch=dict(validation="至少七天可用历史",equation=r"\hat y_t=\max(0,y_{t-7})")))
        self.reply("codex-2",dict(decision="通过",evidence="验证首窗和公式均通过",action="下一步核实历史数据情况",
                                 checks={"R1-1":dict(ok=True,evidence="用七天的历史作为首窗")}))
        self.assertIn("codex-2",self.deep()["errors"])
        self.round("通过")
        self.assertEqual(self.deep()["phase"],"通过")

    def test_invalid_patch_and_escalation(self):
        self.start_review().raise_for_status()
        self.round("返工")
        self.reply("codex-1",dict(patch=dict(validation="滚动验证")))
        self.assertIn("重复",self.deep()["errors"]["codex-1"])
        pending=self.deep()["pending"]
        self.reply("codex-1",dict(patch=dict(symbols=[])))
        self.assertEqual(pending,self.deep()["pending"])
        self.reply("codex-1",dict(blocked="需要补全原始观测才能继续"))
        self.reply("claude","阻塞")
        self.assertEqual(self.deep()["phase"],"阻塞")

    def test_offline_and_stale_inputs(self):
        self.board.review_online=lambda:{"codex-1","claude","codex-2"}
        self.assertEqual(self.start_review().status_code,409)
        self.assertIsNone(self.deep())
        self.board.review_online=lambda:set(deep_review.TEAM)
        self.post("deep_start",**self.args).raise_for_status()
        self.csv.write_text("day,y\n1,100\n",encoding="utf8")
        self.reply("codex-2")
        self.assertEqual(self.deep()["phase"],"已失效")
        self.assertFalse(self.deep()["pending"])

    def test_separate_deepseek_queue(self):
        a=json.dumps(dict(channel="q1"))
        b=json.dumps(dict(channel="q1",review_key="task"))
        self.assertEqual(wrapper_api.queue_batch([a,b,a]),[a,a])
        self.assertEqual(wrapper_api.queue_batch([b,a,b]),[b])

    def test_worker_lifecycle_and_pause_in_repair(self):
        import room_io
        s=self.start_review().json()
        self.assertEqual(s["seats"]["codex-1"]["status"],"排队中")
        queue=self.board.path.parent/"codex-1_queue.jsonl"
        wakes=room_io.take(queue)
        self.assertEqual(self.post("deep_poll").json()["seats"]["codex-1"]["status"],"已领取")
        room_io.finish(queue,wakes,"执行超时")
        self.assertEqual(self.post("deep_poll").json()["seats"]["codex-1"]["reason"],"执行超时")
        args=dict(revision=2,fingerprint=self.ticket,pending=self.deep()["pending"])
        self.post("deep_retry",target="codex-1",**args).raise_for_status()
        self.assertEqual(self.post("deep_poll").json()["seats"]["codex-1"]["status"],"排队中")
        self.round("返工")
        self.post("deep_pause",revision=3,pending=self.deep()["pending"]).raise_for_status()
        self.csv.write_text("day,y\n1,8\n",encoding="utf8")
        self.assertEqual(self.post("deep_resume",revision=4,fingerprint=self.ticket).status_code,409)
        self.csv.write_text("day,y\n1,4\n2,\n3,5\n",encoding="utf8")
        self.post("deep_resume",revision=4,fingerprint=self.ticket).raise_for_status()
        self.assertEqual(self.deep()["phase"],"修订")
        self.assertEqual(list(self.deep()["pending"]),["codex-1"])
        self.assertEqual(len(self.deep()["findings"]),1)

    def test_leader_delivery_requires_exact_turn(self):
        from room_io import Delivery
        path=self.board.path.parent/"log.jsonl"
        normal=Delivery(path,"claude","q1",[{"message_id":0}])
        deep=Delivery(path,"claude","q1",[{"message_id":0,"review_key":"【深审·2】"}])
        self.board.store.add("claude","【深审·1】过期",channel="q1",metadata={"review_agent":True})
        self.assertFalse(normal.sent())
        self.assertFalse(deep.sent())
        self.board.store.add("claude","【深审·2】本轮",channel="q1",metadata={"review_agent":True})
        self.assertTrue(deep.sent())
        self.assertFalse(normal.sent())

    def test_no_change_pass_and_revocation(self):
        self.start_review().raise_for_status()
        self.round("通过")
        review=dict(revision=2,fingerprint=self.ticket,decision="通过",note="人工核对")
        self.assertTrue(self.post("review",**review).json()["approved"])
        self.post("deep_start",revision=3,fingerprint=self.ticket).raise_for_status()
        self.assertEqual(self.pg(model_ticket=self.ticket).status_code,409)
        key=self.deep()["pending"]["deepseek"]
        self.post("save",revision=4,config=dict(self.plan(),goal="更换目标")).raise_for_status()
        self.reply("deepseek",key=key)
        self.assertIsNone(self.deep())

    def test_review_and_staleness(self):
        c=self.plan()
        s=self.post("save",config=c,revision=0).json()
        self.assertEqual(self.post("save",config=c,revision=0).status_code,409)
        self.assertEqual(self.post(q="q2").json()["config"]["goal"],"")
        self.assertEqual(self.pg(model_ticket=s["fingerprint"]).status_code,409)
        review=dict(revision=1,fingerprint=s["fingerprint"],decision="通过",note="人工核对滚动切分和目标单位")
        self.assertEqual(self.post("review",**dict(review,note=" ")).status_code,400)
        r=self.post("review",**review).json()
        self.assertTrue(r["approved"])
        ticket=r["fingerprint"]
        pc=self.pg().json()["config"]
        self.assertEqual(self.pg("save",revision=0,config=dict(pc,goal="旧任务",seed=99)).status_code,200)
        filled=self.pg(model_ticket=ticket).json()["config"]
        self.assertEqual(filled["experiment"]["methods"],["last","seasonal"])
        self.assertEqual(filled["seed"],99)
        self.assertIn("非负",filled["goal"])
        self.assertEqual(self.pg("save",revision=1,model_ticket=ticket,config=dict(filled,goal="不同目标")).status_code,409)
        self.assertEqual(self.pg().json()["config"]["goal"],"旧任务")
        self.assertEqual(self.pg("save",revision=1,model_ticket=ticket,config=filled).status_code,200)
        self.csv.write_text("day,y\n1,9\n",encoding="utf8")
        self.assertFalse(self.post().json()["approved"])
        self.assertEqual(self.pg(model_ticket=ticket).status_code,409)
        self.assertEqual(self.pg("check",revision=2,config=filled).status_code,409)
        self.assertTrue(self.pg().json()["model_stale"])
        self.assertEqual(self.pg("save",revision=2,config=filled,model_ticket=None).status_code,200)
        self.assertEqual(self.post("review",**dict(review,revision=2)).status_code,409)
        revised=self.post("save",revision=2,config=dict(c,goal="重新预测")).json()
        self.assertFalse(revised["approved"])
        self.assertIsNone(revised["review"])

    def test_named_question_and_metric_direction(self):
        c=dict(self.plan(),goal="",problem="问题二：最大化总利润，且不得超过预算。\n问题三：进行综合评价。")
        for q,expected in [("q2","optimization"),("q3","evaluation")]:
            rec=self.post("analyze",q,config=c,revision=0).json()["recommendation"]
            self.assertEqual(rec["family"],expected)
            self.assertEqual(rec["options"][expected]["direction"],"max")

    def test_single_handoff_and_revocation(self):
        c=dict(self.plan(),inputs=[],formula=True,candidate="")
        fp=self.post("save",config=c,revision=0).json()["fingerprint"]
        self.post("review",decision="通过",revision=1,note="核对单位",fingerprint=fp).raise_for_status()
        result=self.pg(model_ticket=fp).json()["config"]
        self.assertTrue(result["formula"])
        self.assertNotIn("experiment",result)
        self.post("review",decision="阻塞",revision=2,note="需补充参数",fingerprint=fp).raise_for_status()
        self.assertEqual(self.pg(model_ticket=fp).status_code,409)

    def test_incomplete_and_conflicting(self):
        c=self.plan()
        s=self.post("save",config=dict(c,symbols=c["symbols"]*2),revision=0).json()
        self.assertTrue(any("重复" in i for i in s["issues"]))
        args=dict(revision=1,fingerprint=s["fingerprint"],note="符号有冲突")
        self.assertEqual(self.post("review",decision="通过",**args).status_code,400)
        self.assertEqual(self.post("review",decision="返工",**args).json()["review"]["decision"],"返工")
        self.assertEqual(self.post("save",config=dict(c,symbols=[{}]),revision=2).status_code,400)
        self.assertEqual(self.post("save",config=dict(c,inputs=[],formula=True,candidate=""),revision=2).status_code,200)
