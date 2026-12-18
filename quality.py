"""Observable checks and transition rules for managed modeling stages."""
import hashlib
import re
from pathlib import PureWindowsPath

import team_roles

NEXT = {
    "审题": "建模", "建模": "求解", "求解": "绘图", "对比实验": "复核",
    "绘图": "复核", "复核": "论文", "论文": "交付检查",
}
INSTRUCTIONS = {
    "建模": "列出假设与约束，比较基线和备选模型，说明选型和验证方法。",
    "求解": "实现已通过的模型，保存求解过程、结果表和独立校验记录，列明运行命令与单位。",
    "绘图": "用 model_plot.publish 生成图表和来源清单，引用结果列时用 match 按键核对。",
    "复核": "独立复算指标，检查模型假设、敏感性及图表数据，保存复核意见。",
    "论文": "按证据撰写论文草稿，给出每个数字、图表与引用的来源。缺少的材料单独列出。",
    "交付检查": "逐项核对复现命令、论文、图表、引用和匿名要求，生成检查清单，禁止提交。",
}


def handoff_text(row, team, use_python, request):
    stage = NEXT[row["stage"]]
    channel = row["channel"]
    header = f"@{team['leader']} 【{channel} · {stage}】"
    if (stage == "求解" and use_python and re.fullmatch(r"q[1-9]\d{0,2}", channel)
            and team_roles.can_code(team["programmer"])):
        header += "【Python复现】使用已安装的 solver.py。"
    if stage == "绘图" and row.get("solver", {}).get("result_sha256"):
        run = row["solver"]
        header += f"【编程手·{run['task_id']}】【结果指纹·{run['result_sha256']}】"
    if row["stage"] == "对比实验":
        header += f"【编程手·{row['experiment_id']}】【实验指纹·{row['comparison']['receipt_hash']}】"
    paths = "、".join(row["evidence"]) or "本轮依据为人工核验意见"
    source = (f"原任务：{request[:2400]}\n上阶段 {row['stage']}，核验意见：{row['note']}\n"
              f"已核验证据（只读）：{paths}\n上阶段摘要：{row['text']}")
    return header + INSTRUCTIONS[stage] + "\n" + source.replace("@", "＠")


def changed_source(board, source, *, cached=False):
    """Recheck the exact approval and its files before each downstream wake."""
    if not source:
        return ""
    try:
        parents = source.get("parents", [source])
        if not parents:
            return ""
        saved = board.saved()
        required = {}
        if source.get("contest"):
            latest = {}
            with board.engine.lock:
                for task in board.engine.tasks.values():
                    origin = task.get("source") or {}
                    if origin.get("contest") == source["contest"]:
                        key = origin["node"]
                        if key not in latest or latest[key]["started"] < task["started"]:
                            latest[key] = task
        for parent in parents:
            if source.get("contest") and latest.get(parent["node"], {}).get("uid") != parent["uid"]:
                return "前置阶段已重做：" + parent["node"]
            reviews = saved.get(parent["uid"], [])
            if not reviews or len(reviews) != parent["revision"] or reviews[-1]["decision"] != "通过":
                return "上阶段复核意见已更新，请重新交接"
            for key, expected in reviews[-1]["evidence"].items():
                if key in required and required[key] != expected:
                    return "前置阶段文件版本不一致：" + key
                required[key] = expected
        files = board.files()
        for key, expected in required.items():
            if key not in files:
                return "交接文件缺失：" + key
            if cached:
                actual = board.digest(files[key])
            else:
                with files[key].open("rb") as stream:
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != expected:
                return "交接文件已变化：" + key
    except (OSError, ValueError):
        return "暂时无法读取交接证据，请检查文件后重派"
    return ""


def write_plan(text, members, occupied):
    """A declaration reserves a project-relative file until the round ends."""
    owners = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("【写入"):
            continue
        match = re.fullmatch(r"【写入\s+@([\w-]+)】\s*(.+)", line)
        if not match or match[1] not in members:
            raise ValueError("按每行一个文件声明写入人，例如【写入 @席位名】src/q1_solve.py")
        owner, raw = match.groups()
        if raw.startswith("`") and raw.endswith("`"):
            raw = raw[1:-1]
        path = PureWindowsPath(raw)
        if (path.anchor or not path.parts or path.parts[0].casefold() == "inputs"
                or any(p in ("..", ".") or p.endswith((" ", ".")) for p in path.parts)
                or any(c in raw for c in '<>:"|?*')):
            raise ValueError("写入声明须使用项目内的相对文件路径，inputs 只读")
        key = path.as_posix().casefold()
        if key in occupied:
            raise ValueError(f"写入冲突：{key} 已分配给 {occupied[key]}")
        if key in owners and owners[key] != owner:
            raise ValueError(f"写入冲突：{key} 同时分配给 {owners[key]} 和 {owner}")
        owners[key] = owner
    return owners


def capture_outputs(board, task, agent):
    """Fingerprint only files visible to the existing evidence browser."""
    owned = [key for key, owner in task.get("owners", {}).items()
             if owner == agent and board.trackable(key)]
    if not owned:
        return {}
    paths = {name.casefold(): path for name, path in board.files().items()}
    receipts = {}
    for key in owned:
        path = paths.get(key)
        if path is None:
            receipts[key] = None
            continue
        try:
            receipts[key] = board.digest(path, force=True)
        except OSError:
            receipts[key] = None
    return receipts


def inspect_outputs(board, task, paths, *, verify=False):
    receipts = task.get("receipts", {})
    if not receipts:
        return []
    names = {name.casefold(): name for name in paths}
    rows = []
    for key, expected in receipts.items():
        name = names.get(key, key)
        if expected is None:
            status = "未交付或无法核验"
        elif name not in paths:
            status = "回报后缺失"
        else:
            try:
                status = "一致" if board.digest(paths[name], force=verify) == expected else "回报后变动"
            except OSError:
                status = "无法读取"
        rows.append(dict(path=name, owner=task["owners"][key], status=status, sha256=expected))
    return rows


def output_problems(rows):
    return [f"{item['owner']} · {item['path']} · {item['status']}"
            for item in rows if item["status"] != "一致"]


def unplanned_files(before, after, owners):
    # This measures the whole project during the task. Other channels can be active.
    return sorted(name for name in before.keys() | after.keys()
                  if name.casefold() not in owners and before.get(name) != after.get(name))


def rework_target(task, sender, text):
    if not text.startswith("【返工】"):
        return None
    match = re.match(r"【返工】\s*@([\w-]+)\s+\S", text)
    peers = set(task["team"]["members"]) - {task["team"]["leader"], sender}
    if (match and match[1] in peers and task["phase"] in ("交叉复核", "汇总")
            and task.get("reworks", 0) < task["limits"].get("reworks", 0)):
        return match[1]
    return None


def blocked(events):
    latest = {}
    for event in events[1:]:
        phase = event["metadata"]["phase"]
        if phase == "派工":
            continue
        text = event["text"].removeprefix("【阶段汇总】").strip()
        group = "执行" if phase == "返工" else phase
        latest[group, event["sender"]] = text.startswith("【阻塞】")
    return sorted({name for (_, name), flag in latest.items() if flag})


def assessment(row, history, source_problem=""):
    events = history["events"]
    phases = {m["metadata"].get("phase") for m in events}
    team = history["team"]
    peers = set(team["members"]) - {team["leader"]}
    reports = {m["sender"] for m in events if m["metadata"].get("phase") == "执行"}
    issues = [source_problem] if source_problem else []
    issues.extend(output_problems(row.get("deliveries", [])))
    for key in ("solver", "comparison"):
        if key in row and not row[key]["ok"]:
            issues.append(row[key]["reason"])
    if "charts" in row and (not row["charts"] or any(
            c["changed"] or c.get("audit") == "risk" for c in row["charts"])):
        issues.append("图表缺失、变动或数据核验异常")
    if row["changed"]:
        issues.append("证据变动：" + "、".join(row["changed"]))
    if row["status"] == "待返工":
        issues.append("人工复核要求返工")
    blockers = blocked(events)
    has_evidence = bool(row.get("deliveries") or row["evidence"] or row["note"] or row.get("charts")
                        or row.get("solver", {}).get("ok") or row.get("comparison", {}).get("ok"))
    checks = {
        "执行回报齐全": peers <= reports,
        "复核及汇总完成": bool(row["summary"]) and (len(peers) == 1 or "交叉复核" in phases),
        "无未解决阻塞": bool(row["summary"]) and not blockers,
        "有可核验依据": has_evidence and not issues,
        "人工验收通过": row["status"] == "已通过",
    }
    if blockers:
        issues.append("报告阻塞：" + "、".join(blockers))
    return dict(score=20 * sum(checks.values()), checks=checks, issues=issues)
