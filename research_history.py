"""Versioned research receipts. A pin protects the paper selection, not the source data."""
import re
import research
import research_artifacts
import room_io


def pin_path(board,q):
    return board.path.parent/f"research-pin-{q}.json"


def pin(board,q):
    path=pin_path(board,q)
    research.require(not path.is_symlink(),"锁定记录路径异常")
    return room_io.read_snapshot(path) if path.exists() else None


def remember(board,q,receipt):
    path=board.project/"results"/f"{q}_receipt_{receipt['version']}.json"
    research.require(not path.is_symlink(),"实验历史路径异常")
    if path.exists():
        research.require(room_io.read_snapshot(path)==receipt,"历史回执不一致，请先检查项目文件")
    else:
        room_io.atomic(path,research.encode(receipt))


def register(board,q,receipt):
    pointer=board.project/"results"/f"{q}_research.json"
    research.require(not pointer.is_symlink(),"科研登记路径异常")
    previous=research_artifacts.current(board,q)
    if previous:
        remember(board,q,previous)
    remember(board,q,receipt)
    if not pin(board,q):
        room_io.atomic(pointer,research.encode(receipt))


def record(board,q,version):
    research.require(isinstance(version,str) and re.fullmatch("[0-9a-f]{16}",version),"无效历史版本")
    receipt=research_artifacts.current(board,q,version)
    if not receipt:
        receipt=research_artifacts.current(board,q)
    research.require(receipt and receipt["version"]==version,"源表或历史成果已变化，请先恢复原文件")
    paths=board.files()
    payload=room_io.read_snapshot(paths[receipt["files"]["report"]])
    raw=research.snapshot(paths[receipt["source"]])
    research.verify_publication(raw,q,payload["report"],payload["review"])
    research.require(research_artifacts.current(board,q,version)==receipt or
                     research_artifacts.current(board,q)==receipt,"核验期间成果已变化")
    return receipt,payload["report"]


def summary(board,q):
    active=research_artifacts.current(board,q)
    selected=active["version"] if active else None
    files=board.files()
    entries={}
    for name,path in files.items():
        match=re.fullmatch(f"results/{q}_receipt_([0-9a-f]{{16}}).json",name)
        if match:
            entries[match[1]]=path
    if active:
        entries.setdefault(selected,files[f"results/{q}_research.json"])
    versions=[]
    for version,path in sorted(entries.items(),key=lambda pair:pair[1].stat().st_mtime,reverse=True):
        row=dict(version=version,time=path.stat().st_mtime)
        try:
            receipt=room_io.read_snapshot(path)
            review=receipt.get("review") or {}
            proposal=review.get("proposal",{})
            row.update(title=proposal.get("hypothesis") or receipt["source"],
                       source=receipt["source"],decision=review.get("decision","本地实验"),
                       status=review.get("assessment",{}).get("status"),custom=bool(proposal.get("program")))
        except (ValueError,TypeError,KeyError,AttributeError,OSError):
            row["title"]="回执不可读"
        versions.append(row)
    return dict(active=selected,pin=pin(board,q),versions=versions)


def handle(board,q,body):
    op=body["action"]
    if op=="history":
        return summary(board,q)
    key=body.get("version")
    if op=="history-open":
        receipt,report=record(board,q,key)
        return dict(receipt=receipt,report=report)
    if op=="history-compare":
        other=body.get("other")
        research.require(key!=other,"请选两个不同版本")
        (_,a),(_,b)=record(board,q,key),record(board,q,other)
        def scope(r):
            return {k:v for k,v in r["options"].items() if k not in ("mode","draws","seed")}
        research.require(all(r["options"]["mode"] in research.CONTINUOUS and "chart" in r for r in (a,b))
                         and a["source"]==b["source"] and a["sha256"]==b["sha256"] and
                         a["jobs"]==b["jobs"] and a["chart"]==b["chart"] and scope(a)==scope(b),
                         "仅可比较同一源表、口径、代码和单位的连续指标实验")
        return dict(chart=a["chart"],versions=[key,other],rows=[
            dict(level=float(j.rsplit("=",1)[1]),cells=[r["results"][j] for r in (a,b)]) for j in a["jobs"]])
    state=summary(board,q)
    research.require(body.get("active")==state["active"] and body.get("pin")==state["pin"],
                     "论文选择已变化，请刷新历史")
    if op=="history-unpin":
        research.require(state["pin"] and key==state["pin"],"当前没有对应的锁定版本")
        room_io.atomic(pin_path(board,q),"null")
    else:
        research.require(not state["pin"],"请先解除论文版本锁定")
        receipt,_=record(board,q,key)
        if op=="history-pin":
            research.require(key==state["active"],"只能锁定当前引用版本")
            remember(board,q,receipt)
            room_io.atomic(pin_path(board,q),research.encode(key))
        elif op=="history-select":
            register(board,q,receipt)
        else:
            raise ValueError("无效历史操作")
    return summary(board,q)
