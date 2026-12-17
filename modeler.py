"""Per-question model specifications. No project code execution or model calls."""
import csv
import hashlib
import json
import re
import time
from fastapi import HTTPException

import experiments
import deep_review
import model_debate
import programmer
import room_io

FIELDS = {
    "problem": ("题面", 24000), "goal": ("目标", 400), "constraints": ("约束与边界", 400),
    "output": ("交付要求", 200), "assumptions": ("假设与依据", 300),
    "reason": ("选型依据", 300), "validation": ("验证方法", 300),
    "equation": ("数学定义", 600), "baseline": ("基线", 20), "candidate": ("候选", 20),
    "metric": ("指标", 20), "family": ("类型", 30), "direction": ("方向", 3)
}
KINDS = ["观测量", "决策变量", "参数", "派生量", "索引"]
HEAD = re.compile(r"(?m)^[ \t#*]*(?:问题\s*([一二三四五六七八九十百\d]+)|第\s*([一二三四五六七八九十百\d]+)\s*问|[Qq](\d+)\b|[（(](\d+)[）)])[ \t*：:、.]*")
SUGGEST = {
    "forecast": ("last","moving","末值预测","移动均值","仅在时间有序、步长一致时使用，核对缺期与季节性。"),
    "regression": ("mean","ridge","训练均值","岭回归","目标应为连续量，标准化参数只能从训练折估计。"),
    "classification": ("majority","logistic","多数类","逻辑回归","需要已知类别标签，独立统计少数类召回率。"),
    "optimization": ("greedy","local","贪心构造","局部搜索","先验证可行性，明确目标方向和可比较的计算预算。"),
    "clustering": ("kmeans","ward","K 均值","层次聚类","检查尺度、距离定义和异常样本对分群稳定性的影响。"),
    "evaluation": ("equal_weight","topsis","等权加总","TOPSIS","稳定性只反映排名对扰动的敏感程度。还需验证指标体系的合理性。"),
    "mechanism": ("simplified","dynamic","简化方程","动态方程","优先验证量纲、边界和守恒性，无法识别的参数要给出依据或范围。"),
    "custom": ("baseline","candidate","自定基线","自定候选","缺少足够的类型线索，请先明确可检验的结论。")
}


def empty():
    return {**dict.fromkeys(FIELDS,""),"family":"custom","direction":"min","inputs":[],"formula":False,"symbols":[]}


def validate(c):
    if not isinstance(c,dict) or set(c)!=set(empty()):
        raise ValueError("建模配置不完整")
    for key,(label,limit) in FIELDS.items():
        if not isinstance(c[key],str) or len(c[key])>limit or "\0" in c[key]:
            raise ValueError(f"{label}须为最多 {limit} 字的文本")
    if c["family"] not in SUGGEST or c["direction"] not in ("min","max"):
        raise ValueError("未知模型类型或指标方向")
    programmer.validate(dict(goal=c["goal"],seed=42,timeout=300,inputs=c["inputs"],formula=c["formula"]))
    if not isinstance(c["symbols"],list) or len(c["symbols"])>40:
        raise ValueError("每问最多 40 个符号")
    for row in c["symbols"]:
        if (not isinstance(row,dict) or set(row)!={"name","meaning","unit","kind"} or
                any(not isinstance(s,str) or len(s)>100 for s in row.values()) or row["kind"] not in KINDS):
            raise ValueError("检查符号表，单项最多 100 字")
    return c


def ordinal(raw):
    if raw.isdecimal():
        return int(raw) if len(raw)<=3 else None
    digits={ch:n for n,ch in enumerate("一二三四五六七八九",1)}
    if "百" in raw:
        a,b=raw.split("百",1)
        return digits.get(a,1)*100+(ordinal(b) or 0)
    if "十" in raw:
        a,b=raw.split("十",1)
        return digits.get(a,1)*10+digits.get(b,0)
    return digits.get(raw)


def decompose(text):
    markers=list(HEAD.finditer(text))
    chunks=[(ordinal(next(v for v in m.groups() if v)),m.group().strip(" #*：:、."),
             text[m.end():markers[i+1].start() if i+1<len(markers) else None])
            for i,m in enumerate(markers[:30])] or [(None,"题面",text)]
    result=[]
    for number,name,part in chunks:
        lines=[s.strip() for s in re.split(r"[。；\n！？]",part) if s.strip()]
        if not lines:
            continue
        def extract(pattern):
            return "；".join(s for s in lines if re.search(pattern,s))
        result.append(dict(number=number,name=name,goal=(extract("求解|求出|预测|估计|评价|分析|优化|设计|制定|确定|计算|建立|最大化|最小化") or lines[0])[:400],
                           constraints=extract("不[能得少超低高]|非负|至少|至多|上限|下限|限制|约束|满足|限于|[≥≤<>]")[:400],
                           output=extract("提交|给出|输出|绘制|画出|列表|报告|说明理由")[:200],
                           dependency=extract(r"(?:根据|基于|利用|结合|沿用).{0,16}(?:问题|第.{1,3}问|前一问|上问)")[:120]))
    return result


def specification(c):
    lines=[label+"："+c[k].strip() for k,(label,_) in FIELDS.items()
           if k in ("goal","constraints","output","assumptions","reason","validation","equation")]
    lines.append("符号："+ "；".join(f"{r['name']}={r['meaning']}（{r['unit']}，{r['kind']}）" for r in c["symbols"]))
    lines.append(f"基线 {c['baseline']}，候选 {c['candidate'] or '无'}，{c['metric']} {'越小越好' if c['direction']=='min' else '越大越好'}")
    return "\n".join(lines)


def inspect(board,q,c,force=True):
    paths=board.files()
    candidates=sorted(k for k in paths if k.startswith("inputs/") and "@" not in k)
    profiles,hashes,notes={},{},{}
    issues=[]
    if not c["inputs"] and not c["formula"]:
        issues.append("选择输入文件或确认纯公式题")
    for name in c["inputs"]:
        if name not in candidates:
            issues.append("附件缺失 · "+name)
            continue
        try:
            hashes[name]=board.digest(paths[name],force)
            notes[name],profile=programmer.inspect_input(paths[name])
            if profile is not None:
                profiles[name]=profile
                if not profile["rows"]:
                    issues.append("数据表无记录 · "+name)
        except (OSError,ValueError,csv.Error):
            issues.append("附件为空或无法读取 · "+name)
    for k,(label,_) in FIELDS.items():
        if k not in ("candidate","problem") and not c[k].strip():
            issues.append("待填 · "+label)
    if not c["symbols"] or any(not v.strip() for r in c["symbols"] for v in r.values()):
        issues.append("请补齐符号、含义和单位，无量纲填 1")
    if len({re.sub(r"\s+","",r["name"]) for r in c["symbols"]})!=len(c["symbols"]):
        issues.append("存在重复符号")
    if any(c[k] and not re.fullmatch(experiments.NAME,c[k]) for k in ("baseline","candidate","metric")):
        issues.append("方案和指标标识用小写字母开头，仅含小写字母、数字或下划线")
    if c["candidate"] and c["candidate"]==c["baseline"]:
        issues.append("候选与基线不能同名")
    if len(specification(c))>1600:
        issues.append("交接说明超过编程手 1600 字上限，请精简")
    questions=decompose(c["problem"])
    focus=c["goal"].strip() or next((p["goal"] for p in questions if p["number"] in (None,int(q[1:]))),"")
    rec=experiments.recommend(focus,profiles)
    family=rec["family"]
    if family=="forecast" and not profiles:
        rec["hints"].append("未抽查到时间表，请先核对时间索引、历史长度和预测步长。")
    if family=="regression" and any(len(p["columns"])>=p["rows"]>0 for p in profiles.values()):
        rec["hints"].append("抽样行数不多于字段数，需检查全表有效样本数、冗余列和共线性。")
    options={}
    for key,(base,candidate,first,second,caution) in SUGGEST.items():
        label,_,metric,direction,why=experiments.FAMILIES[key]
        if key=="optimization" and re.search("最大化|利润最大|收益最大",focus):
            metric,direction="objective","max"
        options[key]=dict(label=label,baseline=base,candidate=candidate,first=first,second=second,
                          metric=metric,direction=direction,why=why,caution=caution)
    rec["options"]=options
    return dict(question=q,config=c,issues=issues,questions=questions,candidates=candidates,profiles=profiles,
                notes=notes,recommendation=rec,focus=focus,fingerprint=fingerprint(q,c,hashes))


def fingerprint(q,c,hashes):
    payload=json.dumps([q,c,hashes],sort_keys=True,ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def load(board,q):
    path=board.path.parent/f"modeler-{q}.json"
    if path.is_symlink():
        raise OSError
    record=room_io.read_snapshot(path) if path.exists() else dict(config=empty(),revision=0)
    if not isinstance(record,dict) or type(record.get("revision")) is not int:
        raise ValueError("建模档案损坏")
    return path,record


def approved(record,state):
    review=record.get("review") or {}
    return (not state["issues"] and deep_review.ready(record,state["fingerprint"]) and review.get("decision")=="通过" and
            record.get("fingerprint")==review.get("fingerprint")==state["fingerprint"])


def handoff(board,q,ticket,previous):
    """Called inside the board lock. Only prepare a draft, never persist or dispatch."""
    _,record=load(board,q)
    c=validate(record["config"])
    state=inspect(board,q,c)
    if not approved(record,state) or ticket!=state["fingerprint"]:
        raise HTTPException(409,"建模方案或附件已变化，请回到建模手重新审查")
    config=dict(goal=specification(c),inputs=c["inputs"],formula=c["formula"],
                seed=previous["seed"],timeout=previous["timeout"])
    if c["candidate"]:
        config["experiment"]=dict(family=c["family"],methods=[c["baseline"],c["candidate"]],
                                  metric=c["metric"],direction=c["direction"],repeats=3,chart=True)
    return programmer.validate(config)


def matches(proposed,actual):
    """Only runtime options may be edited while the reviewed plan stays linked."""
    for key in ("inputs","formula","goal"):
        if proposed[key]!=actual[key]:
            return False
    a,b=proposed.get("experiment",{}),actual.get("experiment",{})
    return all(a.get(k)==b.get(k) for k in ("family","methods","metric","direction"))


def install(app,board):
    @app.post("/api/modeler/{q}")
    def api(q:str,body:dict):
        if not re.fullmatch(r"q[1-9][0-9]{0,2}",q):
            raise HTTPException(400,"请选择 q1 至 q999")
        with board.lock:
            try:
                path,record=load(board,q)
                action=body.get("action")
                if action=="debate_poll":
                    debate=record.get("debate")
                    stale=bool(debate and inspect(board,q,record["config"],force=False)["fingerprint"]!=debate["fingerprint"])
                    return dict(question=q,revision=record["revision"],debate=model_debate.snapshot(board,q,record,stale))
                if action=="deep_poll":
                    return dict(question=q,revision=record["revision"],deep=record.get("deep"),
                                seats=deep_review.seats(board,record.get("deep")))
                commands=("deep_start","deep_stop","deep_retry","deep_pause","deep_resume")
                debate_actions=("debate_start","debate_retry","debate_stop","debate_verify")
                if action not in ("load","analyze","save","review","deep_adopt",*commands,*debate_actions):
                    raise ValueError("未知操作")
                if action!="load" and body.get("revision")!=record["revision"]:
                    raise HTTPException(409,"其他窗口已修改本问，请重新打开")
                c=validate(body["config"] if action in ("save","analyze") else record["config"])
                state=inspect(board,q,c)
                fp=state["fingerprint"]
                if action in debate_actions:
                    model_debate.command(board,q,path,record,state,body)
                if action in commands:
                    deep_review.command(board,q,path,record,state,body)
                if action=="deep_adopt":
                    if record.get("debate",{}).get("pending"):
                        raise HTTPException(409,"请先停止或完成多模型论证")
                    d=record.get("deep")
                    if (not d or d["phase"]!="通过" or deep_review.unresolved(d) or not d["changes"] or d.get("adopted")
                            or state["issues"] or fp!=record.get("fingerprint") or fp!=body.get("fingerprint")):
                        raise HTTPException(409,"请确认修订稿通过深审且原稿与附件未变化")
                    c=validate({**c,**d["changes"]})
                    state=inspect(board,q,c)
                    fp=state["fingerprint"]
                    if state["issues"] or fp!=d["rounds"][-1]["fingerprint"]:
                        raise HTTPException(409,"修订稿已变化，请重新深审")
                    d["adopted"]=True
                    record.pop("debate",None)
                    record.update(config=c,fingerprint=fp)
                if action=="save":
                    if record.get("fingerprint")!=fp:
                        record.pop("review",None)
                        record.pop("deep",None)
                        record.pop("debate",None)
                    record.update(config=c,fingerprint=fp)
                if action=="review":
                    if not record["revision"] or record.get("fingerprint")!=fp or body.get("fingerprint")!=fp:
                        raise HTTPException(409,"方案或附件已变动，请重新检查并保存")
                    choice,note=body.get("decision"),body.get("note")
                    if choice not in ("通过","返工","阻塞") or not isinstance(note,str) or not 1<=len(note.strip())<=800:
                        raise ValueError("请选择结论并填写 1–800 字审查依据")
                    if choice=="通过" and state["issues"]:
                        raise ValueError("请先处理待补项")
                    if choice=="通过" and not deep_review.ready(record,fp):
                        raise HTTPException(409,"深审尚未通过，或需先采纳修订稿")
                    record["review"]=dict(decision=choice,note=note.strip(),fingerprint=fp,at=time.time(),source="manual")
                if action in ("save","review","deep_adopt"):
                    record["revision"]+=1
                    room_io.atomic(path,json.dumps(record,ensure_ascii=False))
                return dict(state,revision=record["revision"],review=record.get("review"),deep=record.get("deep"),
                            debate=model_debate.snapshot(board,q,record,record.get("fingerprint")!=fp),
                            debate_issues=model_debate.blockers(state),
                            seats=deep_review.seats(board,record.get("deep")),
                            stale=bool(record["revision"] and record.get("fingerprint")!=fp),
                            approved=approved(record,state))
            except (OSError,KeyError,TypeError,json.JSONDecodeError):
                raise HTTPException(409,"本问档案或附件不可读")
            except ValueError as exc:
                raise HTTPException(400,str(exc))
