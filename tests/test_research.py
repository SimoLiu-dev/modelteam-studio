import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from model_board import Board
from research import install
import research
import research_artifacts


class Research(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/"inputs").mkdir()
        self.file = self.root/"inputs/sample.csv"
        self.file.write_text("t,y\n" + "".join(f"{i},{i}\n" for i in range(100)))
        app = FastAPI()
        install(app, Board(self.root, self.root, None))
        self.client = TestClient(app)

    def call(self, action="plan", **kw):
        return self.client.post("/api/research/q1", json=dict(action=action, **kw))

    def execute(self, **kw):
        response=self.call(**kw)
        self.assertEqual(response.status_code,200,response.text)
        plan = response.json()
        result = self.call("run", token=plan["token"], **kw)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_budget_and_incremental(self):
        first = self.call(budget=7).json()
        self.assertEqual(first["new"], 8)
        self.assertEqual(self.call("run", token=first["token"], budget=7).status_code, 400)
        self.assertFalse((self.root/"research-q1.json").exists())
        data = self.execute()
        self.assertEqual(data["results"]["末段验证"], dict(window=1, mae=1, naive=1))
        self.assertEqual(self.execute(budget=0)["results"], data["results"])
        more = self.execute(options=dict(data["options"], repeats=5), budget=2)
        self.assertEqual((more["new"], more["reused"]), (2, 8))
        (self.root/"research-q1.json").write_text("broken")
        self.assertEqual(self.execute()["results"], data["results"])
        (self.root/"research-q1.json").write_text("[]")
        self.assertEqual(self.execute()["results"], data["results"])

    def test_stale_and_validation(self):
        token = self.call().json()["token"]
        self.file.write_text(self.file.read_text().replace("99,99", "99,10000"))
        self.assertEqual(self.call("run", token=token).status_code, 409)
        self.assertEqual(self.execute()["results"]["窗口 1"]["mae"], 1)
        for bad in ["99,nan", "98,99", "100,99"]:
            self.file.write_text(self.file.read_text().rsplit("\n", 2)[0]+"\n"+bad+"\n")
            self.assertEqual(self.call().status_code, 400)
        self.assertEqual(self.call(source="../sample.csv").status_code, 400)

    def continuous_data(self):
        rows=["load,method,case,cost,batch"]
        for level,deltas in [(1,[1,2,3,4]),(2,[-2,-2,-2,-2])]:
            for case,d in enumerate(deltas):
                a=case*10+.5
                rows.extend([f"{level},alpha,{case},{a},x",f"{level},beta,{case},{a+d},x"])
        self.file.write_text("\n".join(rows)+"\n")
        return dict(mode="continuous",parameter="load",variant="method",scenario="case",
                    outcome="cost",filters="batch=x")

    def test_continuous_paired_leave_one_and_reversal(self):
        opts=self.continuous_data()
        result=self.execute(options=opts)
        cell=result["results"]["load=1.0"]
        self.assertEqual((cell["mean_a"],cell["mean_b"],cell["delta"]),(15.5,18,2.5))
        self.assertEqual((cell["loo_low"],cell["loo_high"]),(2,3))
        self.assertIn("反转","".join(result["notes"]))
        self.assertEqual(research.assess(result,{"claim":"reversal"})["supported"],True)
        self.assertFalse(research.assess(result,{"claim":"higher"})["supported"])
        self.assertEqual(self.call(options=dict(opts,filters="cost=1")).status_code,400)
        original=self.file.read_text()
        for bad in [original.split("\n",2)[0]+"\n"+original.split("\n",2)[2],
                    original+original.splitlines()[1]+"\n",original.replace("0.5,x","nan,x")]:
            self.file.write_text(bad)
            self.assertEqual(self.call(options=opts).status_code,400)

    def test_endpoint_sign_threshold_and_interval_rules(self):
        opts=self.continuous_data()
        result=self.execute(options=opts)
        rules=[dict(start=1,end=1,op=">",threshold=0),dict(start=2,end=2,op="<",threshold=0)]
        proposal=dict(claim="reversal",rules=rules,requireCI=True)
        self.assertFalse(research.assess(result,proposal)["supported"])
        mc=self.execute(options=dict(opts,mode="monte-carlo",draws=500,seed=19))
        check=research.assess(mc,proposal)
        self.assertTrue(check["supported"])
        self.assertEqual(check["status"],"passed")
        self.assertEqual([r["level"] for r in check["checks"]],[1,2])
        rules[1]["threshold"]=-2
        self.assertFalse(research.assess(mc,proposal)["supported"])
        rules[1]["threshold"]=0
        rules[0]["op"],rules[1]["op"]="<",">"
        self.assertFalse(research.assess(mc,proposal)["supported"])
        interval=dict(claim="higher",rules=[dict(start=1,end=2,op=">",threshold=0)])
        self.assertFalse(research.assess(mc,interval)["supported"])
        for attrs in (dict(start=3),dict(end=3),dict(threshold=True),dict(op=">="),dict(threshold=float("inf"))):
            with self.assertRaises(research.HTTPException):
                research.assess(mc,dict(interval,rules=[dict(interval["rules"][0],**attrs)]))

    def test_rule_never_substitutes_intermediate_levels_for_endpoints(self):
        opts=self.continuous_data()
        data=self.file.read_text().splitlines()
        self.file.write_text("\n".join(data+[line.replace("1,","3,",1) for line in data if line.startswith("1,")]))
        report=self.execute(options=opts)
        self.assertTrue(research.assess(report,dict(claim="reversal"))["supported"])
        rules=[dict(start=1,end=1,op=">",threshold=0),dict(start=3,end=3,op="<",threshold=0)]
        self.assertFalse(research.assess(report,dict(claim="reversal",rules=rules))["supported"])
        proposal=dict(claim="reversal",rules=rules,requireCI=True)
        pending=research.assess(report,proposal)
        rows=research.acceptance_rows(report,pending)
        self.assertEqual([r["status"] for r in rows],["pending","observed","pending"])
        self.assertNotIn("threshold",rows[1])
        check=research.assess(report,dict(proposal,requireCI=False))
        report["chart"]=dict(parameter="风速",parameterUnit="m/s",a="均分",b="前置",outcome="耗时",unit="秒")
        old=research_artifacts.continuous_sections(report,dict(assessment=check))
        self.assertNotIn("仅作观察",old["discussion"])
        report["proseVersion"]=2
        sections=research_artifacts.continuous_sections(report,dict(assessment=check))
        self.assertIn("2 m/s 仅作观察，不参与假设验收",sections["discussion"])
        self.assertIn("3 m/s 未达到预设阈值",sections["discussion"])
        self.assertIn("2 个指定水平",sections["summary"])
        report["proseVersion"]=3
        revised=research_artifacts.continuous_sections(report,dict(assessment=check))
        self.assertNotIn("实测水平",revised["discussion"])
        self.assertIn("仅作观察",revised["discussion"])

    def test_cycling_chart_keeps_percentages_whole_and_keys_the_difference_axis(self):
        labels = dict(a="balanced（去程配能50%）", b="front（去程配能60%）")
        legends, axis = research_artifacts.chart_names(labels, True)
        self.assertEqual(legends, ["A · "+labels["a"], "B · "+labels["b"]])
        self.assertEqual(axis, "均值差 B − A")
        old, _ = research_artifacts.chart_names(labels, True, 3)
        self.assertIn("5\n0%", old[0])
        self.assertEqual(research_artifacts.chart_names(dict(a="基准",b="调度"),True),
                         (["基准","调度"],"调度 − 基准"))

    def test_chart_labels_survive_preview_and_reject_ambiguous_legends(self):
        opts=self.continuous_data()
        labels=dict(parameter="负荷",parameterUnit="kW",outcome="成本",unit="元",a="基准",b="调度")
        result=self.execute(options=dict(opts,labels=labels))
        self.assertEqual(result["options"].get("labels"),labels)
        for invalid in [dict(a="调度"),dict(unit="x\ny"),dict(unit="x"*100),dict(a="[[q1:注入]]")]:
            self.assertEqual(self.call(options=dict(opts,labels=dict(labels,**invalid))).status_code,400)

    def test_monte_carlo_pairs_and_replays(self):
        opts=dict(self.continuous_data(),mode="monte-carlo",draws=500,seed=19)
        result=self.execute(options=opts)
        cell=result["results"]["load=2.0"]
        self.assertEqual((cell["ci_low"],cell["ci_high"],cell["positive_fraction"]),(-2,-2,0))
        first=result["results"]["load=1.0"]
        self.assertEqual(first["positive_fraction"],1)
        self.assertTrue(1<=first["ci_low"]<2.5<first["ci_high"]<=4)
        raw=self.file.read_bytes()
        self.assertEqual(research.recompute(raw,result),result["results"])
        original=self.file.read_text().splitlines()
        self.file.write_text("\n".join([original[0],*reversed(original[1:])]))
        self.assertEqual(result["results"],self.execute(options=opts)["results"])
        for invalid in [dict(draws=0),dict(draws=5001),dict(draws=True),dict(seed=-1),dict(seed=0.5)]:
            self.assertEqual(self.call(options=dict(opts,**invalid)).status_code,400)
        cell["ci_high"]=0
        with self.assertRaises(research.HTTPException):
            research.recompute(raw,result)

    def test_paired(self):
        opts = dict(mode="paired", parameter="p", outcome="y", variant="v", scenario="s", filters="")
        self.file.write_text("p,v,s,y\n1,a,x,1\n1,a,y,1\n1,b,x,0\n1,b,y,0\n"
                             "2,a,x,0\n2,a,y,0\n2,b,x,1\n2,b,y,1\n")
        data = self.execute(options=opts)
        self.assertIn("反转", data["notes"][1])
        self.assertEqual(data["results"]["p=1.0"]["low_pp"], -100)
        base = self.file.read_text().split("2,b,y,1")[0]
        for suffix in ["2,b,x,1", "2,b,z,1", "2,b,y,2"]:
            self.file.write_text(base+suffix+"\n")
            self.assertEqual(self.call(options=opts).status_code, 400)

    def test_real_fixed_policy_and_missing_strategy(self):
        import csv
        fields="r_m,n,hit,D_m,beta_deg,best_hunt,best_escape,h_s,alpha_deg,tau1_s,tau2_s,escape".split(",")
        with self.file.open("w",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(fields)
            for level in (.5,1,1.5):
                for n in (1,2):
                    for distance in range(5):
                        for bearing in range(8):
                            writer.writerow([level,n,int(n==2 and (level!=.5 or bearing!=0)),
                                             distance,bearing,1,1,.01,0,0,"","straight"])
        opts=dict(research.defaults(fields),mode="fixed-policy")
        report=self.execute(options=opts)
        self.assertEqual(report["results"]["r_m=0.5"]["B"],35)
        self.assertEqual(research.recompute(self.file.read_bytes(),report),report["results"])
        self.file.write_text("\n".join(self.file.read_text().splitlines()[:-1]))
        self.assertEqual(self.call(options=opts).status_code,400)

    def test_generic_fixed_policy_scope_cache_and_reproduction(self):
        import csv
        fields="load,system,hit,case,control,chosen,batch".split(",")
        with self.file.open("w",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(fields)
            for level in (1,2,3):
                for variant in ("a","b"):
                    for case in range(4):
                        for policy in ("slow","fast"):
                            chosen="fast" if level==1 else "slow"
                            hit=int(policy=="slow" or variant=="b" and (level!=3 or case!=0))
                            writer.writerow([level,variant,hit,case,policy,int(policy==chosen),1])
        original=self.file.read_bytes()
        paired=dict(mode="paired",parameter="load",variant="system",outcome="hit",
                    scenario="case",filters="chosen=1,batch=1")
        base=self.execute(options=paired)
        grid=dict(paired,mode="fixed-policy-grid",strategy="control",reference="1",
                  filters="batch=1",selected="chosen=1")
        result=self.execute(options=grid)
        self.assertEqual(result["results"]["load=3.0"]["A"],0)
        self.assertEqual(result["results"]["load=3.0"]["B"],3)
        self.assertEqual(result["results"]["load=3.0"]["delta_pp"],75)
        self.assertEqual(result["worst_case"]["delta_pp"],75)
        self.assertEqual(result["worst_case"]["positive_deletions"],4)
        self.assertEqual(result["worst_case"]["count"],4)
        self.assertEqual(research.recompute(original,result),result["results"])
        tampered=dict(result,worst_case=dict(result["worst_case"],positive_deletions=3))
        with self.assertRaises(research.HTTPException):
            research.recompute(original,tampered)
        self.assertEqual(self.execute(options=paired,budget=0)["results"],base["results"])
        self.assertEqual(self.execute(options=grid,budget=0)["results"],result["results"])
        state=dict(plan=dict(options=paired),review=dict(note="固定策略",supplement={
            "kind":"fixed-policy","strategy":"control","reference":"1","filters":"batch=1","selected":"chosen=1"}))
        import research_team
        self.assertEqual(research_team.supplement_options(state),grid)
        state["review"]["supplement"]["selected"]="chosen=0"
        with self.assertRaises(research.HTTPException):
            research_team.supplement_options(state)
        self.assertEqual(self.call(options=dict(grid,reference="4")).status_code,400)
        self.assertEqual(self.call(options=dict(grid,selected="")).status_code,400)
        # Remove a single fixed policy without deleting its whole scenario.
        missing=[line for line in original.decode().splitlines() if not line.startswith("3,b,0,0,fast,")]
        self.file.write_text("\n".join(missing)+"\n")
        self.assertEqual(self.call(options=grid).status_code,400)
        self.file.write_bytes(original+original.splitlines(keepends=True)[1])
        self.assertEqual(self.call(options=grid).status_code,400)

    def test_no_unstructured_fallback_for_new_experiments(self):
        state=self.start_continuous_team(unstructured=True)
        self.assertEqual(state["phase"],"阻塞")
        self.assertEqual(len(self.board.engine.tasks),1)
        self.assertNotIn("report",state)

    def start_continuous_team(self,auto=2,local=4,unstructured=False,design=False):
        from model_board import install as install_board
        from store import MessageStore
        import team_roles
        for name in ("results","src","figures","paper"):
            (self.root/name).mkdir(exist_ok=True)
        app=FastAPI()
        team=team_roles.plan((2,0,0))[1]
        self.board=install_board(app,self.root,self.root,MessageStore(self.root/"log.jsonl"),team)
        self.board.review_online=lambda:set(team["members"])
        self.client=TestClient(app)
        opts=self.continuous_data()
        plan=self.call(options=opts).json()
        params=dict(options=opts,token=plan["token"],modelBudget=2,supplementBudget=local)
        for invalid in (-1,True,4):
            self.assertEqual(self.call("team-start",autoBudget=invalid,**params).status_code,400)
        state=self.call("team-start",autoBudget=auto,design=design,**params).json()
        self.assertEqual(state["modelBudget"],2+auto)
        if design:
            return state
        if unstructured:
            return self.reply_research("plan",dict(hypothesis="方案 B 的成本在全部水平更高",claim="higher",
                      criterion="逐水平核对均值差和范围下界",limitation="场景数量不足以代表总体"))
        self.reply_research("plan",dict(hypothesis="方案 B 的成本在全部水平更高",claim="higher",
                    rules=[dict(start=1,end=2,op=">",threshold=0)],requireCI=True,
                    labels=dict(parameter="负荷",parameterUnit="kW",outcome="成本",unit="元",a="基准",b="调度"),
                    criterion="逐水平核对均值差和范围下界",limitation="场景数量不足以代表总体"))

    def reply_research(self,role,payload):
        state=self.call("team-status").json()
        task=self.board.engine.tasks[state["tasks"][role]]
        seat=state["planner" if role=="plan" else "reviewer"]
        key=task["steps"][0]["key"]
        self.assertTrue(self.board.engine.claim(seat,key)["readonly"])
        self.board.engine.post(seat,"q1",key,"【阶段汇总】"+research.encode(payload))
        return self.call("team-status").json()

    def ask_bootstrap(self,role,draws):
        return self.reply_research(role,dict(decision="补充",note="用配对重采样检查区间端点是否稳定",
                                  supplement=dict(kind="bootstrap",draws=draws)))

    def design_proposal(self):
        return dict(hypothesis="在给定的成本系数下方案 B 的加权成本始终更高",
                    criterion="两个端点的均值、删一和重采样下界都要大于零",
                    claim="higher",requireCI=True,limitation="线性成本模型只作场景检验",
                    rules=[dict(start=.5,end=2,op=">",threshold=0)],
                    labels=dict(parameter="费用系数",outcome="情景成本",unit="元"),
                    program=dict(code="weighted = x * z\nresult = weighted + col('load')",
                        method="固定原负荷，以系数缩放成本并加入固定费用",
                        tests=[dict(x=2,z=.5,cols={"load":1},expected=2),dict(x=4,z=2,cols={"load":1},expected=9)],
                        sweep=dict(baseline=1,levels=[.5,1,2])))

    def test_design_sweep_review_and_offline_replay(self):
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("local plotting environment unavailable")
        self.start_continuous_team(auto=1,design=True)
        state=self.reply_research("plan",self.design_proposal())
        self.assertEqual(state["phase"],"复核",state.get("reason"))
        report=state["report"]
        self.assertEqual([report["results"][j]["delta"] for j in report["jobs"]],[1.25,2.5,5])
        self.assertIn("模拟",report["detail"])
        self.assertEqual(self.ask_bootstrap("review",500)["phase"],"复评")
        finished=self.reply_research("final",dict(decision="通过",note="指标定义符合假设，推演范围仅限三个模拟水平"))
        self.assertEqual(finished["phase"],"已完成",finished.get("reason"))
        self.assertEqual(self.board.engine.usage()["used"],3)
        receipt=finished["publication"]
        self.assertIn("情景模拟",research_artifacts.manuscript_evidence(self.board,receipt)["summary"])
        reopened=self.call("history-open",version=receipt["version"])
        self.assertEqual(reopened.status_code,200,reopened.text)
        self.assertEqual(reopened.json()["report"]["options"]["program"],self.design_proposal()["program"])
        self.assertEqual(self.call("team-audit",id=finished["id"],version=receipt["version"]).status_code,200)

    def test_invalid_design_stops_before_reviewer(self):
        self.start_continuous_team(design=True)
        proposal=self.design_proposal()
        proposal["program"]["tests"][0]["expected"]=7
        state=self.reply_research("plan",proposal)
        self.assertEqual(state["phase"],"阻塞")
        self.assertIn("自测",state["reason"])
        self.assertEqual(self.board.engine.usage()["used"],1)
        self.assertEqual(len(self.board.engine.tasks),1)

    def test_quota_resume_reuses_simulation_and_does_not_duplicate_review(self):
        self.start_continuous_team(design=True,auto=1)
        e=self.board.engine
        settings=dict(total=2,revision=0,seats=dict.fromkeys(e.team["members"]))
        e.set_quota(settings)
        self.reply_research("plan",self.design_proposal())
        waiting=self.ask_bootstrap("review",500)
        self.assertEqual(waiting["phase"],"需处理")
        self.assertIn("项目剩余",waiting["reason"])
        self.assertEqual(self.call(options=waiting["plan"]["options"]).json()["remainingTurns"],0)
        self.assertEqual(self.call("team-resume").json()["tasks"],waiting["tasks"])
        e.set_quota(dict(settings,total=3,revision=1))
        resumed=self.call("team-resume").json()
        self.assertEqual(resumed["phase"],"复评")
        self.assertEqual(resumed["supplement"],waiting["supplement"])
        self.assertEqual(len(e.tasks),3)
        self.assertEqual(e.usage()["used"],2)

    def test_metric_code_limits_and_recompute(self):
        program=dict(code="a = abs(x)\nresult = sqrt(a) if a > 1 else x",
                     method="大值开方，小值保留",tests=[dict(x=1,cols={},expected=1),dict(x=-4,cols={},expected=2)])
        opts=dict(self.continuous_data(),program=program,labels=dict(outcome="变换成本"))
        result=self.execute(options=opts)
        self.assertEqual(research.recompute(self.file.read_bytes(),result),result["results"])
        for code in ("import os\nresult=x","result = x.__class__","result = x if x>0 else open('f')",
                     "result = col('method') + x","result = x/0","result = 10**1000000+x",
                     "result = [x]*10000","result = x\nresult = x","result = 0","result = "+"x+"*70+"x"):
            self.assertEqual(self.call(options=dict(opts,program=dict(program,code=code))).status_code,400,code)

    def test_version_pin_switch_compare_and_changed_assets(self):
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("local plotting environment unavailable")
        for name in ("results","figures","paper"):
            (self.root/name).mkdir()
        opts=self.continuous_data()
        def publish(o):
            data=self.execute(options=o)
            return self.call("publish",options=o,source=data["source"],sha256=data["sha256"]).json()
        a=publish(opts)["version"]
        self.assertEqual(self.call("history-pin",version=a,active=a,pin=None).json()["pin"],a)
        second=publish(dict(opts,mode="monte-carlo",draws=500,seed=19))
        b=second["version"]
        self.assertTrue(second["archived"])
        data=self.call("history").json()
        self.assertEqual((data["active"],len(data["versions"])),(a,2))
        self.assertEqual(self.call("history-select",version=b,active=a,pin=a).status_code,400)
        rows=self.call("history-compare",version=a,other=b).json()["rows"]
        self.assertEqual(rows[0]["cells"][0]["delta"],rows[0]["cells"][1]["delta"])
        self.assertEqual(self.call("history-unpin",version=a,active=a,pin=a).status_code,200)
        self.assertEqual(self.call("history-select",version=b,active=a,pin=None).json()["active"],b)
        self.assertEqual(self.call("history-select",version=a,active=a,pin=None).status_code,400)
        self.assertEqual(self.call("history-select",version=a,active=b,pin=None).json()["active"],a)
        (self.root/second["files"]["figure"]).write_bytes(b"modified")
        self.assertEqual(self.call("history-select",version=b,active=a,pin=None).status_code,400)
        self.assertEqual(self.call("history").json()["active"],a)

    def test_auto_rounds_keep_negative_findings_and_replay_history(self):
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("local plotting environment unavailable")
        self.start_continuous_team()
        first=self.ask_bootstrap("review",500)
        self.assertEqual(first["phase"],"复评",first.get("reason"))
        self.assertEqual(first["supplement"]["options"]["draws"],500)
        second=self.ask_bootstrap("final",1000)
        self.assertEqual(second["phase"],"复评",second.get("reason"))
        self.assertEqual(second["supplement"]["options"]["seed"],first["supplement"]["options"]["seed"])
        self.assertEqual(second["supplement"]["options"]["draws"],1000)
        self.assertEqual(self.call("team-resume").json()["tasks"],second["tasks"])
        result=self.reply_research("final2",dict(decision="通过",note="核验完成，存在方向反转，假设未获支持。"))
        self.assertEqual(result["phase"],"已完成",result.get("reason"))
        self.assertEqual(len(self.board.engine.tasks),4)
        self.assertEqual(result["supplementUsed"],4)
        receipt=result["publication"]
        review=receipt["review"]
        self.assertFalse(review["assessment"]["supported"])
        self.assertEqual(review["history"][0]["report"]["options"]["draws"],500)
        # Audit must survive the chat log going offline and must not start a new task.
        params=dict(id=result["id"],version=receipt["version"])
        with patch.object(self.board,"engine",None):
            response=self.call("team-audit",**params)
            self.assertEqual(response.status_code,200,response.text)
            audit=response.json()
            self.assertEqual([r["status"] for r in audit["rounds"]],["pending","failed","failed"])
            self.assertEqual(audit["dispatched"],4)
            self.assertEqual(audit["rounds"][-1]["decision"],"通过")
            self.assertEqual(audit["rounds"][-1]["levels"][1]["status"],"failed")
            self.assertIn("ci_low",audit["rounds"][-1]["levels"][1]["limitingMetrics"])
            self.assertNotIn("context",audit)
            self.assertEqual(self.call("team-audit",**dict(params,id="old")).status_code,400)
            self.assertEqual(self.call("team-audit",**dict(params,version="old")).status_code,400)
            original=self.file.read_bytes()
            self.file.write_bytes(original+b"\n")
            self.assertEqual(self.call("team-audit",**params).status_code,400)
            self.file.write_bytes(original)
            self.assertEqual(self.call("team-audit",**params).json(),audit)
        self.assertEqual(len(self.board.engine.tasks),4)
        evidence=research_artifacts.manuscript_evidence(self.board,receipt)
        self.assertIn("未满足预设判据",evidence["summary"])
        self.assertNotIn("B−A",evidence["summary"])
        self.assertIn("减少",evidence["summary"])
        self.assertIn("增加",evidence["summary"])
        self.assertIn("负荷",evidence["summary"])
        self.assertIn("kW",evidence["summary"])
        self.assertNotEqual(evidence["summary"],evidence["conclusion"])
        self.assertIn("成本",evidence["caption"])
        self.assertIn("负荷",evidence["caption"])
        self.assertIn("调度",evidence["text"])
        self.assertIn("元",evidence["text"])
        self.assertEqual(len(review["assessment"]["checks"]),2)
        import paper_workspace as paper
        items,_=paper.collect(self.board,["q1"])
        base=dict(paper.EMPTY,abstract="保留人工摘要",validation="检验草稿")
        draft=paper.compose_research(base,items,["q1"])
        self.assertEqual(base["abstract"],"保留人工摘要")
        self.assertEqual(paper.compose_research(draft,items,["q1"]),draft)
        compiled=paper.compile_text(draft,items)
        self.assertFalse(compiled["errors"])
        self.assertEqual(len(compiled["figures"]),1)
        self.assertIn("保留人工摘要",compiled["text"]["abstract"])
        for field in ("abstract","validation","discussion","conclusion"):
            self.assertIn("[[q1:",draft[field])
        self.assertIn("未满足预设判据",compiled["text"]["conclusion"])
        self.assertNotEqual(compiled["text"]["abstract"],compiled["text"]["conclusion"])
        self.assertIn("独立",compiled["text"]["discussion"])
        with self.assertRaises(ValueError):
            paper.compose_research(draft,{},["q1"])
        self.assertTrue(paper.compile_text(draft,{})["errors"])
        self.assertIn("95%",evidence["text"])
        self.assertIn("B−A",evidence["text"])
        self.assertTrue((self.root/receipt["files"]["vector"]).read_bytes().startswith(b"%PDF"))
        raw=self.file.read_bytes()
        research.verify_publication(raw,"q1",result["supplement"],review)
        import copy
        altered=copy.deepcopy(review)
        altered["initialReview"]["proposal"]["claim"]="reversal"
        with self.assertRaises(research.HTTPException):
            research.verify_publication(raw,"q1",result["supplement"],altered)
        altered=copy.deepcopy(review)
        altered["history"][0]["review"]["assessment"]["supported"]=True
        with self.assertRaises(research.HTTPException):
            research.verify_publication(raw,"q1",result["supplement"],altered)
        review["history"][0]["report"]["results"]["load=1.0"]["ci_low"]=40
        with self.assertRaises(research.HTTPException):
            research.verify_publication(raw,"q1",result["supplement"],review)

    def test_required_interval_cannot_be_waived_by_reviewer(self):
        self.start_continuous_team()
        with patch("research_artifacts.publish",return_value={"figure":"mock"}):
            state=self.reply_research("review",dict(decision="通过",note="方向已有检验结果，本次不要求区间。"))
        self.assertEqual(state["phase"],"证据不足")
        self.assertEqual(state["review"]["decision"],"通过")
        self.assertNotIn("publication",state)
        self.assertEqual(len(self.board.engine.tasks),2)

    def test_auto_rounds_stop_on_local_budget(self):
        self.start_continuous_team(local=1)
        state=self.ask_bootstrap("review",500)
        self.assertEqual(state["phase"],"待补充")
        self.assertIn("预算",state["reason"])
        self.assertEqual(len(self.board.engine.tasks),2)
        self.assertNotIn("supplement",state)

    def test_auto_rounds_stop_at_model_limit(self):
        self.start_continuous_team(auto=1)
        self.ask_bootstrap("review",500)
        with patch("research_artifacts.publish",return_value={"figure":"mock"}):
            state=self.ask_bootstrap("final",1000)
        self.assertEqual(state["phase"],"已达回合上限")
        self.assertEqual(self.call("team-resume").json()["phase"],"已达回合上限")
        self.assertEqual(len(self.board.engine.tasks),3)
        self.assertEqual(state["supplementUsed"],2)

    def test_repeated_suggestion_does_not_spend_another_turn(self):
        self.start_continuous_team()
        self.ask_bootstrap("review",500)
        state=self.ask_bootstrap("final",500)
        self.assertEqual(state["phase"],"待补充")
        self.assertEqual(state["supplementUsed"],2)
        self.assertEqual(len(self.board.engine.tasks),3)
        self.assertEqual(self.call("team-supplement-plan",budget=2).status_code,400)

    def test_turn_off_automatic_rounds_keeps_current_review(self):
        self.start_continuous_team(auto=3)
        first=self.ask_bootstrap("review",500)
        self.assertEqual(self.call("team-manual",id="old-run").status_code,400)
        response=self.call("team-manual",id=first["id"])
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["modelBudget"],3)
        self.assertEqual(response.json()["tasks"],first["tasks"])
        state=self.ask_bootstrap("final",1000)
        self.assertEqual(state["phase"],"待补充")
        self.assertEqual(len(self.board.engine.tasks),3)
        self.assertEqual(self.call("team-supplement-plan",budget=2).json()["options"]["draws"],1000)

    def test_refuse_changed_planning_direction_before_dispatch(self):
        import research_team
        self.start_continuous_team(auto=0)
        pending=self.ask_bootstrap("review",500)
        pending["proposal"]["claim"]="reversal"
        research_team.save(self.board,"q1",pending)
        self.assertEqual(self.call("team-supplement-plan",budget=2).status_code,400)
        self.assertEqual(len(self.board.engine.tasks),2)

    def test_continuous_manual_preview_and_recheck(self):
        self.start_continuous_team(auto=0)
        state=self.ask_bootstrap("review",500)
        self.assertEqual(state["phase"],"待补充")
        self.assertEqual(len(self.board.engine.tasks),2)
        plan=self.call("team-supplement-plan",budget=2).json()
        with patch("research_artifacts.publish",return_value={"figure":"mock"}):
            pending=self.call("team-supplement",budget=2,token=plan["token"]).json()
        self.assertEqual(pending["phase"],"补充已核验，待复评")
        self.assertEqual(self.call("team-recheck",modelBudget=1).json()["phase"],"复评")
        self.assertEqual(len(self.board.engine.tasks),3)

    def test_two_model_turns_with_local_executor(self):
        from model_board import install as install_board
        from store import MessageStore
        import team_roles
        for name in ("results","src","figures","paper"):
            (self.root/name).mkdir(exist_ok=True)
        app=FastAPI()
        team=team_roles.plan((2,0,0))[1]
        b=install_board(app,self.root,self.root,MessageStore(self.root/"log.jsonl"),team)
        b.review_online=lambda:set(team["members"])
        self.client=TestClient(app)
        plan=self.call().json()
        with patch("research_artifacts.publish",return_value={"figure":"mock"}):
            start=self.call("team-start",token=plan["token"],modelBudget=2)
            self.assertEqual(start.status_code,200,start.text)
            state=start.json()
            first=b.engine.tasks[state["tasks"]["plan"]]
            self.assertEqual(first["limits"]["turns"],1)
            key=first["steps"][0]["key"]
            self.assertTrue(b.engine.claim(state["planner"],key)["readonly"])
            b.engine.post(state["planner"],"q1",key,
                          '【阶段汇总】{"hypothesis":"上期值基线具有更低验证误差","criterion":"验证段选择最小 MAE 并保留末段","limitation":"样本范围有限，结果不宜外推"}')
            state=self.call("team-status").json()
            self.assertEqual(state["phase"],"复核")
            second=b.engine.tasks[state["tasks"]["review"]]
            self.assertNotEqual(state["planner"],state["reviewer"])
            key=second["steps"][0]["key"]
            self.assertTrue(b.engine.claim(state["reviewer"],key)["readonly"])
            b.engine.post(state["reviewer"],"q1",key,
                          '【阶段汇总】{"decision":"通过","note":"验证与留出数据的划分满足当前假设，保留抗噪局限。"}')
            done=self.call("team-status").json()
            self.assertEqual(done["phase"],"已完成")
            self.assertEqual(sum(t["used"] for t in b.engine.tasks.values()),2)
            self.assertEqual(self.call("team-resume").json()["phase"],"已完成")

    def test_structured_noise_supplement_preview_and_bounded_recheck(self):
        from model_board import install as install_board
        from store import MessageStore
        import team_roles
        for name in ("results","src","figures","paper"):
            (self.root/name).mkdir(exist_ok=True)
        app=FastAPI()
        team=team_roles.plan((2,0,0))[1]
        b=install_board(app,self.root,self.root,MessageStore(self.root/"log.jsonl"),team)
        b.review_online=lambda:set(team["members"])
        self.client=TestClient(app)
        plan=self.call().json()
        with patch("research_artifacts.publish",return_value={"figure":"mock"}):
            state=self.call("team-start",token=plan["token"],modelBudget=2).json()
            def reply(role,keyname,payload):
                state=self.call("team-status").json()
                task=b.engine.tasks[state["tasks"][role]]
                key=task["steps"][0]["key"]
                seat=state[keyname]
                self.assertTrue(b.engine.claim(seat,key)["readonly"])
                b.engine.post(seat,"q1",key,"【阶段汇总】"+research.encode(payload))
            reply("plan","planner",dict(hypothesis="上期值基线具有更低验证误差",criterion="留出验证并增加扰动",limitation="样本不足以推断其他序列"))
            reply("review","reviewer",dict(decision="补充",note="三次扰动太少，建议增加至八次进行复核。",supplement=dict(kind="more-noise",repeats=8)))
            self.assertEqual(self.call("team-status").json()["phase"],"待补充")
            self.assertEqual(self.call("team-supplement",budget=5).status_code,400)
            low=self.call("team-supplement-plan",budget=4).json()
            self.assertEqual((low["reused"],low["new"]),(8,5))
            self.assertEqual(self.call("team-supplement",budget=4,token=low["token"]).status_code,400)
            preview=self.call("team-supplement-plan",budget=5).json()
            done=self.call("team-supplement",budget=5,token=preview["token"]).json()
            self.assertEqual(done["phase"],"补充已核验，待复评")
            self.assertEqual(sum(t["used"] for t in b.engine.tasks.values()),2)
            import research_team
            import copy
            for field in ("report","supplement"):
                changed=copy.deepcopy(done)
                changed[field]["results"]["窗口 1"]["mae"]=42
                research_team.save(b,"q1",changed)
                refused=self.call("team-recheck",modelBudget=1)
                self.assertEqual(refused.status_code,400,refused.text)
                self.assertIn("复算",refused.json()["detail"])
                self.assertEqual(len(b.engine.tasks),2)
                self.assertEqual(research_team.load(b,"q1")["modelBudget"],2)
            research_team.save(b,"q1",done)
            self.assertEqual(self.call("team-recheck",modelBudget=1).json()["phase"],"复评")
            reply("final","reviewer",dict(decision="通过",note="八次扰动已覆盖指定范围，保留误差局限。"))
            done=self.call("team-status").json()
            self.assertEqual(done["phase"],"已完成")
            self.assertEqual(done["finalReview"]["initialReport"],done["report"])
            self.assertEqual(sum(t["used"] for t in b.engine.tasks.values()),3)

    def test_replay_checks_initial_and_supplement_reports(self):
        import io
        import zipfile
        import research_replay
        initial=self.execute()
        supplement=self.execute(options=dict(initial["options"],repeats=8),budget=5)
        record=dict(source=supplement["source"],sourceHash=supplement["sha256"],
                    files=dict(report="report.json",data="data.csv"),caption="test",
                    review=dict(decision="通过",initialReport=initial))
        questions={"q1":(None,{initial["source"]:self.file.read_bytes()})}
        def verify():
            data=io.BytesIO()
            with zipfile.ZipFile(data,"w") as archive:
                archive.writestr("research/report.json",research.encode(dict(report=supplement,review=record["review"],caption="test")))
                archive.writestr("research/data.csv",research_artifacts.csv_text(supplement))
            with zipfile.ZipFile(data) as archive:
                research_replay.verify(archive,{"q1":record},questions)
        verify()
        initial["results"]["窗口 1"]["mae"]=42
        with self.assertRaises(ValueError):
            verify()

    def test_publication_recomputes_both_reports_before_writing(self):
        import copy
        b=Board(self.root,self.root,None)
        for name in ("results","figures","paper"):
            (self.root/name).mkdir()
        initial=self.execute()
        supplement=self.execute(options=dict(initial["options"],repeats=8),budget=5)
        for field in ("initial","final"):
            reports=copy.deepcopy(dict(initial=initial,final=supplement))
            reports[field]["results"]["窗口 1"]["mae"]=42
            review=dict(decision="通过",initialReport=reports["initial"],proposal=dict(hypothesis="测试假设"),note="复核")
            with self.assertRaisesRegex(research.HTTPException,"复算"):
                research_artifacts.publish(b,"q1",reports["final"],review)
            self.assertFalse((self.root/"results/q1_research.json").exists())

    def test_publication_figure_and_stale_source(self):
        from solver import ENV
        if not ENV.is_file():
            self.skipTest("local plotting environment unavailable")
        for name in ("results","figures","paper"):
            (self.root/name).mkdir()
        result=self.execute()
        response=self.call("publish",source=result["source"],options=result["options"],sha256=result["sha256"])
        self.assertEqual(response.status_code,200,response.text)
        manifest=response.json()
        b=Board(self.root,self.root,None)
        self.assertEqual(research_artifacts.current(b,"q1"),manifest)
        evidence=research_artifacts.manuscript_evidence(b,manifest)
        self.assertIn("尚未通过独立复核",evidence["text"])
        self.assertEqual(evidence["caption"],"滚动预测窗口选择与留出段噪声扰动检验")
        self.assertTrue((self.root/manifest["files"]["figure"]).read_bytes().startswith(b"\x89PNG"))
        import research_team
        research_team.save(b,"q1",dict(phase="已完成",publication=manifest))
        self.assertEqual(self.call("team-status").json()["publication"],manifest)
        raw=self.file.read_bytes()
        self.file.write_text("t,y\n0,0\n")
        self.assertIsNone(research_artifacts.current(b,"q1"))
        stale=self.call("team-status").json()
        self.assertFalse(stale.get("publication"))
        self.assertFalse(self.call("team-resume").json().get("publication"))
        self.assertIn("重新",stale["publicationWarning"])
        self.file.write_bytes(raw)
        self.assertEqual(self.call("team-status").json()["publication"],manifest)
        import json
        path=self.root/manifest["files"]["report"]
        payload=json.loads(path.read_text("utf8"))
        payload["report"]["notes"]=["错误地声称优于基线"]
        path.write_text(research.encode(payload),"utf8")
        manifest["hashes"]["report"]=research_artifacts.hash_file(path)
        (self.root/"results/q1_research.json").write_text(research.encode(manifest),"utf8")
        self.assertIsNone(research_artifacts.current(b,"q1"))
