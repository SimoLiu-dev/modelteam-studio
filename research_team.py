"""Two independent, durable model turns around a bounded local experiment."""
import json
import uuid

from fastapi import HTTPException
import deep_review
import research
import research_artifacts
import room_io
import series_agents


def path(board,q):
    return board.path.parent/f"research-team-{q}.json"


def load(board,q):
    p = path(board,q)
    research.require(not p.is_symlink(),"科研任务路径异常")
    return room_io.read_snapshot(p) if p.exists() else {}


def save(board,q,state):
    room_io.atomic(path(board,q), research.encode(state))


def start_task(board,q,state,role,seat,message):
    source = dict(stage="自主科研", uid=state["id"]+"-"+role, revision=1,
                  parents=[], files=[state["plan"]["source"]], solo="research-"+role,
                  seat=seat, researchId=state["id"])
    # Recover a committed task if the process stopped between dispatch and state save.
    for task in board.engine.tasks.values():
        if (task.get("source") or {}).get("uid")==source["uid"]:
            return task["uid"]
    if seat not in board.review_online():
        raise ValueError("科研席位离线："+seat)
    stage = "对比实验" if role=="plan" else "复核"
    return board.engine.start("user", f"@{seat} 【{q} · {stage}】【自主科研】\n"+
                              message.replace("@","＠"), q, source=source)


def response(task):
    return series_agents.response(task)


def supplement(board,q,state,budget):
    p=state["plan"]
    args=dict(source=p["source"],options=dict(p["options"],mode="fixed-policy"),budget=budget)
    plan=research.handle(board,q,dict(action="plan",**args))
    research.require(plan["sha256"]==p["sha256"],"源数据已变化，需要重新科研")
    result=research.handle(board,q,dict(action="run",token=plan["token"],**args))
    state["supplement"]=result
    state["publication"]=research_artifacts.publish(board,q,result,state["review"])
    state["phase"]="补充已核验，待复评"
    save(board,q,state)
    return state


def progress(board,q,state):
    if state.get("phase") not in ("规划","执行","复核","绘图","复评"):
        return state
    # The plan fingerprint includes cache counts, so verify the data and settings
    # independently before reusing a computation completed before a restart.
    try:
        p = state["plan"]
        args = dict(source=p["source"], options=p["options"], budget=p["budget"])
        fresh = research.handle(board,q,dict(action="plan",**args))
        if fresh["sha256"]!=p["sha256"]:
            raise ValueError("源数据已变化，需要新建科研任务")
        if state["phase"]=="规划":
            msg = ("阅读实验计划及数据字段，仅提出一个可检验的假设和验收标准。"
                   "本地执行器已经限定方案、样本、预算和算法，请在该范围内规划，提出一个需保留的局限。"
                   "严格返回 JSON {\"hypothesis\":\"...\",\"criterion\":\"...\",\"limitation\":\"...\"}；"
                   "不执行代码，不修改项目。以下为数据："+research.encode(p))
            uid = state["tasks"].get("plan") or start_task(board,q,state,"plan",state["planner"],msg)
            state["tasks"]["plan"]=uid
            save(board,q,state)
            task=board.engine.tasks[uid]
            if task["state"]!="待复核":
                if task["state"] in ("待处理","已终止","已暂停"):
                    raise ValueError("规划回报未完成，请检查协作任务")
                return state
            obj=response(task)
            if not all(deep_review.valid_text(obj.get(k),500) for k in ("hypothesis","criterion","limitation")):
                raise ValueError("实验假设、验收标准或局限缺失")
            state["proposal"]={k:obj[k] for k in ("hypothesis","criterion","limitation")}
            state["phase"]="执行"
            save(board,q,state)
        if state["phase"]=="执行":
            result=research.handle(board,q,dict(action="run",token=fresh["token"],**args))
            state["report"]=result
            state["phase"]="复核"
            save(board,q,state)
        if state["phase"]=="复核":
            msg=("你是独立科研评委。根据实际本地运行的逐项结果、假设和验收标准，核查结论与局限。"
                 "明确适用范围，判断是否满足当前假设；需要补实验则给出具体建议。禁止编造运行或数字。"
                 "仅返回 JSON {\"decision\":\"通过或补充或阻塞\",\"note\":\"具体依据及局限 8–500 字\"}。"
                 "通过只表示当前证据可引用，不代表模型普遍正确。材料："+research.encode(
                      dict(proposal=state["proposal"], report=state["report"])))
            uid=state["tasks"].get("review") or start_task(board,q,state,"review",state["reviewer"],msg)
            state["tasks"]["review"]=uid
            save(board,q,state)
            task=board.engine.tasks[uid]
            if task["state"]!="待复核":
                if task["state"] in ("待处理","已终止","已暂停"):
                    raise ValueError("独立复核未完成，请检查协作任务")
                return state
            obj=response(task)
            if obj.get("decision") not in ("通过","补充","阻塞") or not deep_review.valid_text(obj.get("note"),500):
                raise ValueError("独立复核格式无效")
            state["review"]=dict(decision=obj["decision"],note=obj["note"],seat=state["reviewer"],task=uid,
                                 proposal=state["proposal"])
            if obj["decision"]!="通过":
                state["phase"]="待补充" if obj["decision"]=="补充" else "阻塞"
                save(board,q,state)
                return state
            state["phase"]="绘图"
            save(board,q,state)
        if state["phase"]=="绘图":
            state["publication"]=research_artifacts.publish(board,q,state["report"],state["review"])
            state["phase"]="已完成"
            save(board,q,state)
        if state["phase"]=="复评":
            msg=("独立复评：根据原始实验、上次复核及补充固定策略实测结果，判断先前要求是否满足。"
                 "仅返回 JSON {\"decision\":\"通过或补充或阻塞\",\"note\":\"具体依据及局限 8–500 字\"}。"
                 "材料："+research.encode(dict(initial=state["report"],review=state["review"],
                                              supplement=state["supplement"])))
            uid=state["tasks"].get("final") or start_task(board,q,state,"final",state["reviewer"],msg)
            state["tasks"]["final"]=uid
            save(board,q,state)
            task=board.engine.tasks[uid]
            if task["state"]!="待复核":
                if task["state"] in ("待处理","已终止","已暂停"):
                    raise ValueError("补充复评未完成，请检查协作任务")
                return state
            obj=response(task)
            if obj.get("decision") not in ("通过","补充","阻塞") or not deep_review.valid_text(obj.get("note"),500):
                raise ValueError("补充复评格式无效")
            state["finalReview"]=dict(decision=obj["decision"],note=obj["note"],seat=state["reviewer"],
                                      task=uid,proposal=state["proposal"],initialReview=state["review"])
            state["publication"]=research_artifacts.publish(board,q,state["supplement"],state["finalReview"])
            state["phase"]="已完成" if obj["decision"]=="通过" else "补充未通过"
            save(board,q,state)
    except (ValueError, OSError, HTTPException, RuntimeError, KeyError) as exc:
        state["reason"]=str(exc.detail if isinstance(exc,HTTPException) else exc)[:300]
        state["resumePhase"]=state["phase"]
        state["phase"]="需处理"
        save(board,q,state)
    except Exception as exc:
        state["reason"]="科研步骤异常："+type(exc).__name__
        state["resumePhase"]=state["phase"]
        state["phase"]="需处理"
        save(board,q,state)
    return state


def completed(board,task):
    q=task["channel"]
    with board.lock:
        state=load(board,q)
        if state.get("id")==task["source"].get("researchId"):
            return progress(board,q,state)


def action(board,q,body):
    op=body["action"]
    state=load(board,q)
    if op=="team-status":
        return state
    if op=="team-resume":
        if state.get("phase")=="需处理":
            state["phase"]=state["resumePhase"]
            state.pop("reason",None)
            save(board,q,state)
        return progress(board,q,state)
    if op=="team-supplement":
        research.require(state.get("phase")=="待补充" and state.get("review",{}).get("decision")=="补充",
                         "当前任务没有待补充的评审意见")
        p=state["plan"]
        research.require("固定" in state["review"]["note"] and p["options"]["mode"]=="paired",
                         "当前补充要求需要人工选择实验")
        return supplement(board,q,state,body.get("budget",3))
    if op=="team-recheck":
        research.require(state.get("phase")=="补充已核验，待复评" and body.get("modelBudget")==1
                         and type(body["modelBudget"]) is int,"补充复评需要单独确认一次模型唤醒")
        research.require(not state["tasks"].get("final"),"补充复评已派发")
        state["modelBudget"]=3
        state["phase"]="复评"
        save(board,q,state)
        return progress(board,q,state)
    research.require(op=="team-start","无效科研任务操作")
    research.require(state.get("phase") not in ("规划","执行","复核","绘图","复评","需处理"),"已有科研任务，请先查看或继续")
    research.require(type(body.get("modelBudget")) is int and body["modelBudget"]==2,"自主科研需确认两次模型唤醒")
    online=getattr(board,"review_online",lambda:set())()
    planner=board.team["modeler"]
    if planner not in online:
        planner=board.team["leader"]
    reviewer=next((n for n in [board.team["reviewer"],*board.team["members"]]
                   if n!=planner and n in online),None)
    research.require(planner in online and reviewer,"需要至少两名在线、不同席位")
    plan=research.handle(board,q,dict(body,action="plan"))
    research.require(body.get("token")==plan["token"],"请重新预览实验计划")
    research.require(plan["new"]<=plan["budget"],"本地实验超出预算")
    research.require(not any(t["channel"]==q and t["state"] not in ("待复核","已终止") for t in board.engine.tasks.values()),
                     "当前小问存在协作任务")
    research.require(not getattr(board,"series",None) or not board.series.reserved(q),"整题交付正在使用此小问")
    state=dict(id=uuid.uuid4().hex,phase="规划",plan=plan,planner=planner,reviewer=reviewer,
               tasks={},modelBudget=2)
    save(board,q,state)
    return progress(board,q,state)
