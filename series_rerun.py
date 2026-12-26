"""Preview and confirm a new delivery round against the current local evidence."""
import json
import time
import uuid

from fastapi import HTTPException

import cooperation
import delivery
import delivery_report as report
import room_io


def fingerprint(value):
    return report.digest(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def config_stamp(board, q, question):
    path = board.path.parent / f"programmer-{q}.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError(q+" 请先在编程手保存单方案配置。")
    revision = room_io.read_snapshot(path)["revision"]
    try:
        state = delivery.configuration(board, q, revision)
    except ValueError as exc:
        raise ValueError(f"{q} · {exc}") from exc
    if len(state["config"]["inputs"])+len(question["depends"]) > 64:
        raise ValueError(q+" 交接后输入超过 64 份。")
    return dict(revision=revision, tag=state["task_id"], configHash=fingerprint(state["config"]))


def affected(data, roots):
    """The saved order is topological, so a single pass includes all descendants."""
    todo = set(roots)
    for q in data["order"]:
        if todo.intersection(data["questions"][q]["depends"]):
            todo.add(q)
    return todo


def evidence(series, q, task, files):
    """Bind even already-dirty files to the preview, so a second edit invalidates it."""
    board = series.board
    path, archive = report.locations(board, task)
    if path.is_symlink() or archive.is_symlink():
        raise ValueError(q+" 交付路径异常。")
    if not path.is_file():
        raise ValueError(q+" 分题清单未就绪，请等待组稿或检查记录。")
    info = room_io.read_snapshot(path)
    if info["state"] != "待人工验收":
        return "分题核验未通过", fingerprint(info)
    checks = info["report"]
    if checks["question"] != q or checks["task"] != task["uid"]:
        raise ValueError(q+" 分题清单与任务不匹配。")
    actual = {k:board.digest(files[k], True) if k in files else None for k in checks["sha256"]}
    package = board.digest(archive, True) if archive.is_file() else None
    stamp = fingerprint([info, actual, package])
    changes = [k for k, v in checks["sha256"].items() if actual[k] != v]
    if changes:
        return "文件变动 · "+changes[0], stamp
    if package != info["checksum"]:
        return "分题包缺失或已变动", stamp
    return "", stamp


def inspect(series):
    d, b = series.data, series.board
    if not d or not d["order"] or d["state"] not in ("已暂停","需处理","待人工验收"):
        raise ValueError("请先确认分题计划并暂停后续派发。")
    if d["team"] != b.team or b.contest.plan:
        raise ValueError("请恢复原团队并确认没有其他竞赛计划。")
    channels = set(d["order"])
    if d.get("deep") or d.get("judge"):
        channels.add("general")
    if not channels.issubset(b.contest.channels()):
        raise ValueError("请先恢复本轮使用的频道。")
    tasks = {q:series.task(q) for q in d["order"]}
    tasks.update({k:b.engine.tasks.get(d.get(k)) for k in ("review","judgeTask")})
    paused = {k:t for k,t in tasks.items() if series.interrupted(t, True)}
    allowed = {t["uid"] for t in paused.values()}
    if any(t["channel"] in channels and t["state"] not in cooperation.TERMINAL and t["uid"] not in allowed
           for t in b.engine.tasks.values()):
        raise ValueError("频道仍有未结束的回合，请等待完成或在驾驶舱处理。")

    files = b.files()
    configs, reasons, stamps = {}, {}, {}
    verified = {}
    for q in d["order"]:
        cfg = configs[q] = config_stamp(b, q, d["questions"][q])
        old = d["configs"][q]
        if old["revision"] != cfg["revision"] or old.get("configHash",cfg["configHash"]) != cfg["configHash"]:
            reasons[q] = "编程配置已修改"
        elif old["tag"] != cfg["tag"]:
            reasons[q] = "输入附件已修改"
    review = bool(d.get("deep") and (reasons or not d.get("analysis")))
    for q in d["order"]:
        task = tasks[q]
        if not task:
            if q in d["tasks"] or q in d["done"]:
                raise ValueError(q+" 缺少原始任务记录，请核对后重建计划。")
            continue
        # An existing handoff is immutable. Never propose a rerun that would
        # silently adopt a user's overwrite or collide with a poisoned snapshot.
        extra = delivery.spec(task).get("extra", [])
        parents = d["questions"][q]["depends"]
        for parent, name in zip(parents, extra, strict=True):
            if parent not in verified:
                continue
            sha = verified[parent]["report"]["sha256"][f"results/{parent}_results.csv"]
            if name != f"inputs/handoff_{parent}_{sha[:16]}.csv":
                raise ValueError(q+" 交接记录与上游不一致，请核对计划。")
            if name in files and b.digest(files[name], True) != sha:
                raise ValueError(q+" 交接表内容冲突，请备份并移走异常文件后再预览："+name)
            if name not in files:
                if (b.project/name).exists() or (b.project/name).is_symlink():
                    raise ValueError(q+" 交接表路径不可用，请先核对："+name)
                reasons.setdefault(q, "缺少前置交接表")
        if task["state"] == "待复核":
            reason, stamps[q] = evidence(series, q, task, files)
            if reason:
                reasons.setdefault(q, reason)
            elif q not in reasons:
                try:
                    verified[q] = series.check(q)
                except HTTPException as exc:
                    raise ValueError(q+" 文件或知识库引用已变化，请先核对。") from exc
        elif task["state"] == "已终止":
            reasons.setdefault(q, "原任务已终止")

    todo = affected(d, reasons)
    for q in d["order"]:
        if q in todo and q not in reasons:
            parents = [p for p in d["questions"][q]["depends"] if p in todo]
            reasons[q] = "依赖 "+"、".join(parents)
    retained = [q for q in d["order"] if q in verified and q not in todo]
    pending = [q for q in d["order"] if q not in todo and q not in verified]
    rerun = [q for q in d["order"] if q in todo]
    judge = bool(d.get("judge"))
    members = len(b.team["members"])
    seats = 2 if judge or d.get("parallel",1)>1 else members
    turns = len(rerun) * cooperation.remaining_turns(None, seats)
    turns += sum(cooperation.remaining_turns(tasks[q], seats) for q in pending)
    turns += int(judge) + (cooperation.remaining_turns(None, members-int(judge)) if review else 0)
    interrupted = [k for k in paused if k in todo or k in ("review","judgeTask")]
    result = dict(revision=d["revision"], rerun=rerun, retained=retained, pending=pending,
                  reasons=reasons, interrupted=interrupted, turns=turns if todo else 0,
                  review=review, judge=judge, deadline=d["deadline"],
                  retainedPackages={q:verified[q]["checksum"] for q in retained})
    versions = {k:(t["uid"],t["updated"]) for k,t in tasks.items() if t}
    result["token"] = fingerprint([result, configs, stamps, versions])
    return result, configs


def start(series, body):
    # Called under both locks. Never accept question IDs or evidence from the browser.
    plan, configs = inspect(series)
    if not plan["rerun"] or plan["token"] != body.get("token"):
        raise ValueError("变更范围或文件已更新，请重新预览。")
    d, b = series.data, series.board
    deadline = body.get("deadline", d["deadline"])
    if type(deadline) is not int or not time.time() < deadline < 253402300800:
        raise ValueError("已截止，请设置将来的截止时间。")
    if not set(b.team["members"]).issubset(b.review_online()):
        raise ValueError("请等待本轮团队席位上线后重试。")
    # A fresh batch isolates restart reconciliation and preserves the previous ZIP.
    new = dict(d, id=uuid.uuid4().hex, configs=configs, done=list(plan["retained"]), deadline=deadline,
               tasks={q:uid for q,uid in d["tasks"].items() if q not in plan["rerun"]})
    if deadline != d["deadline"]:
        new.setdefault("originalDeadline", d["deadline"])
    for key in ("judgeTask","judgeInputs","judgments","fixes","checksum","issues","rerunTime"):
        new.pop(key, None)
    if plan["review"]:
        new.pop("analysis", None)
        new.pop("review", None)
        new.pop("awaitingReview", None)
        new["reviewPendingCheck"] = True
    new["rerun"] = {k:plan[k] for k in ("rerun","retained","retainedPackages","pending","reasons","turns","review","judge")}
    for k in plan["interrupted"]:
        b.engine.control(d[k] if k in ("review","judgeTask") else d["tasks"][k], "stop")
    series.data = new
    try:
        series.save("推进中")
    except Exception:
        series.data = d
        raise
    series.advance(retry=True)
