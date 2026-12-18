"""Contest elapsed-time estimates. All budgets are minutes, timestamps are Unix seconds."""
from math import ceil
from statistics import median

BASE = {"审题": 20, "建模": 45, "求解": 70, "绘图": 35, "复核": 30}
WEIGHT = {1: 0.7, 2: 1.0, 3: 1.5}
REVIEW = 5


def settings(data, questions, start):
    channels = {item["channel"] for item in questions}
    levels = data.get("difficulty", {})
    if not isinstance(levels, dict) or not channels.issuperset(levels) or any(
            type(level) is not int or level not in WEIGHT for level in levels.values()):
        raise ValueError("请选择计划内分题的难度")
    minutes = max(0, (data["deadline"] - start) / 60)
    paper = data.get("paper_min", max(1, min(480, round(minutes * .15))))
    final = data.get("final_min", max(1, min(120, round(minutes * .05))))
    if any(type(v) is not int or not 1 <= v <= 10080 for v in (paper, final)):
        raise ValueError("论文和终检各需预留 1–10080 分钟，请填写整数")
    return dict(difficulty={ch: levels.get(ch, 2) for ch in channels}, paper_min=paper, final_min=final)


def forecast(plan, nodes, tasks, now):
    # Sample only accepted work in this plan. The last message precedes human approval.
    levels = plan["difficulty"]
    samples = []
    for node in nodes.values():
        if node["status"] != "已通过" or node["stage"] not in BASE:
            continue
        task = tasks[node["uid"]]
        end = task["events"][-1]["timestamp"]
        difficulty = task["source"].get("difficulty", levels.get(node["channel"], 2))
        elapsed = (end - task["started"]) / 60
        if elapsed >= 1:
            samples.append((end, elapsed / (BASE[node["stage"]] * WEIGHT[difficulty])))
    recent = sorted(samples)[-7:]
    # Shrink towards baseline for small samples. A stalled task cannot dominate the forecast.
    pace = 1.0
    if recent:
        ratio = max(.4, min(2.5, median(v for _, v in recent)))
        pace += (ratio - 1) * min(len(recent)/3, 1)

    remaining = {}
    reserves = {"论文": plan["paper_min"], "交付检查": plan["final_min"]}
    for key, item in nodes.items():
        stage, status = item["stage"], item["status"]
        if status == "已通过":
            remaining[key] = 0
        elif status == "待复核":
            remaining[key] = min(REVIEW, reserves.get(stage, REVIEW))
        else:
            budget = (reserves[stage] if stage in reserves else
                      BASE[stage] * WEIGHT[levels.get(item["channel"], 2)] * pace + REVIEW)
            if status == "进行中":
                elapsed = max(0, now - tasks[item["uid"]]["started"]) / 60
                budget = max(min(REVIEW, budget), budget - elapsed)
            remaining[key] = ceil(budget)

    # Backward pass on the topologically ordered DAG. Shared successors count once.
    tail, successor = {}, {}
    for key in reversed(nodes):
        tail[key] = remaining[key] + tail.get(key, 0)
        if not remaining[key]:
            continue
        for dep in nodes[key]["requires"]:
            if remaining[dep] and tail[key] > tail.get(dep, 0):
                tail[dep] = tail[key]
                successor[dep] = key

    path = []
    first = max(tail, key=tail.get)
    parallel, serial = tail[first], sum(remaining.values())
    while first and nodes[first]["stage"] not in reserves and remaining[first]:
        path.append(first)
        first = successor.get(first)
    deadline = plan["deadline"]
    left = (deadline - now) / 60
    risk = ("已完成" if not serial else "已截止" if left <= 0 else
            "紧急" if left < parallel else "偏紧" if left < serial else "正常")
    priority = [k for k, n in nodes.items() if n["ready"] or n["status"] in
                ("待复核", "待处理", "已暂停", "进行中")]
    # When time is tight prefer work that can be unblocked by a quick human decision.
    def rank(key):
        status = nodes[key]["status"]
        action = status in ("待复核", "待处理", "已暂停")
        return (status == "进行中", not action if left < serial else False, -tail[key])

    priority.sort(key=rank)
    if plan["paused"] or left <= 0:
        priority.clear()
    return dict(risk=risk, pace=round(pace, 2), samples=len(recent), priority=priority,
                path=path, parallel_min=parallel, serial_min=serial,
                paper_at=deadline - 60*sum(reserves.values()), final_at=deadline - 60*plan["final_min"],
                stages={key: dict(minutes=remaining[key], latest_start=deadline - 60*tail[key])
                        for key in nodes if remaining[key]})
