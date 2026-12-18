"""Seat assignment shared by the Windows launcher, room and agent wrappers."""
import json
import os
import re

PROVIDERS = ("codex", "claude", "deepseek")
LABELS = {"leader": "总控", "modeler": "建模手", "programmer": "编程手", "reviewer": "复核手"}
ENV = "AGENTCHATTR_MODEL_TEAM"
AGENT = re.compile(r"(?:codex|claude|deepseek)(?:-[1-9][0-9]*)?")
LEGACY = {"members": ["codex-1", "codex-2", "deepseek", "claude"], "leader": "claude",
          "modeler": "codex-1", "programmer": "codex-2", "reviewer": "deepseek"}


def seats(counts):
    return [base if count == 1 else f"{base}-{slot}"
            for base, count in zip(PROVIDERS, counts) for slot in range(1,count+1)]


def provider(name):
    return name.split("-")[0]


def can_code(name):
    return provider(name) in ("codex", "claude")


def plan(counts, seat_count=None, overrides=None):
    counts = list(counts)
    if len(counts) != len(PROVIDERS) or any(
        type(count) is not int or not 0 <= count <= 4 for count in counts
    ) or not 1 <= sum(counts) <= 4:
        raise ValueError("请选择有效的模型与席位分配")
    enabled = [i for i,count in enumerate(counts) if count]
    seat_count = max(2,sum(counts)) if seat_count is None else seat_count
    if type(seat_count) is not int or seat_count not in (2,3,4):
        raise ValueError("请选择 2、3 或 4 个席位")
    if len(enabled) > seat_count:
        raise ValueError("模型种类数超过席位数，请减少模型或增加席位")
    while sum(counts) > seat_count:
        index = max(enabled,key=lambda i:(counts[i],i))
        counts[index] -= 1
    while sum(counts) < seat_count:
        index = min(enabled,key=lambda i:(counts[i],i))
        counts[index] += 1
    members = seats(counts)
    choices = overrides or {}
    if any(key not in LABELS or name not in members for key,name in choices.items()):
        raise ValueError("分工只能选择已启用的席位")
    default_leader = min(members,key=lambda n:("claude","codex","deepseek").index(provider(n)))
    role = {"members": members, "leader": choices.get("leader",default_leader)}
    claimed = {role["leader"],*choices.values()}
    for key in ("modeler","programmer","reviewer"):
        if key in choices:
            role[key] = choices[key]
            continue
        candidates = members
        if key == "reviewer":
            candidates = sorted(members,key=lambda n:provider(n)!="deepseek")
        else:
            local = [n for n in members if can_code(n)]
            candidates = sorted(local or members,key=lambda n:provider(n)!="codex")
        # With two local seats, the modeler can also code while the lead reviews.
        fallback = candidates[0]
        if key == "programmer":
            fallback = next((n for n in candidates if n != role["leader"]), fallback)
        role[key] = next((n for n in candidates if n not in claimed),fallback)
        claimed.add(role[key])
    return tuple(counts), role


def current():
    config = os.environ.get(ENV)
    if not config:
        return None
    result = json.loads(config)
    members = result["members"]
    if (set(result) != {"members",*LABELS} or not isinstance(members,list)
            or not 1 <= len(members) <= 4 or len(set(members)) != len(members)
            or any(not AGENT.fullmatch(name) for name in members)
            or any(result[key] not in members for key in LABELS)):
        raise ValueError("团队席位配置无效")
    return result


def name_for_slot(team, base, slot):
    seats = (base,f"{base}-1") if slot == 1 else (f"{base}-{slot}",)
    return next((name for name in seats if name in team["members"]),None)


def review_config(team):
    reviewers = list(dict.fromkeys(n for n in
        (team["modeler"],team["programmer"],team["reviewer"],*team["members"]) if n != team["leader"]))
    return dict(leader=team["leader"],reviewers=reviewers,verifiers=reviewers[-2:],
                reviser=team["modeler"])
