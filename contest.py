"""Room-local competition plans. Progress is derived from verified stage reviews."""
from graphlib import CycleError, TopologicalSorter
import json
import re
import time
from uuid import uuid4

from fastapi import HTTPException

import contest_schedule
import quality
import room_io
import team_roles

QUESTION = re.compile(r"q[1-9][0-9]{0,2}")
INTRO = "general/审题"
PAPER = "general/论文"
FINAL = "general/交付检查"
RESTARTABLE = {"待启动", "待返工", "已终止", "文件变动", "需重做", "需核查"}


def graph(questions):
    dependencies = {q["channel"]: q["depends"] for q in questions}
    try:
        order = list(TopologicalSorter(dependencies).static_order())
    except CycleError as exc:
        raise ValueError("分题之间存在循环依赖，请检查前置题目") from exc
    plots = {q["channel"] for q in questions if q["plot"]}
    steps = {INTRO: []}
    for ch in order:
        steps[ch+"/建模"] = [INTRO] + [key+"/复核" for key in dependencies[ch]]
        steps[ch+"/求解"] = [ch+"/建模"]
        if ch in plots:
            steps[ch+"/绘图"] = [ch+"/求解"]
        steps[ch+"/复核"] = [ch+"/绘图" if ch in plots else ch+"/求解"]
    steps[PAPER] = [ch+"/复核" for ch in order]
    steps[FINAL] = [PAPER]
    return steps


def validate(data, channels):
    if not isinstance(data, dict):
        raise ValueError("请填写竞赛计划")
    name, deadline = data.get("name"), data.get("deadline")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError("请填写比赛名称，最多 80 字")
    if type(deadline) is not int or not time.time() < deadline < 253402300800:
        raise ValueError("请设置将来的截止时间")
    if any(type(data.get(field)) is not bool for field in ("auto","python")):
        raise ValueError("请检查交接和复现设置")
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise ValueError("请至少选择一个分题频道")
    clean, selected = [], set()
    for item in questions:
        if not isinstance(item, dict):
            raise ValueError("分题配置无效")
        ch, title, deps = item.get("channel"), item.get("title"), item.get("depends")
        if not isinstance(ch,str) or not QUESTION.fullmatch(ch) or ch not in channels or ch in selected:
            raise ValueError("请选择不同的现有分题频道")
        if not isinstance(title,str) or len(title.strip()) > 300 or type(item.get("plot")) is not bool:
            raise ValueError("每问说明最多 300 字，请检查绘图选项")
        if not isinstance(deps,list) or any(not isinstance(d,str) for d in deps):
            raise ValueError("前置题目无效")
        clean.append(dict(channel=ch,title=title.strip(),depends=sorted(set(deps)),plot=item["plot"]))
        selected.add(ch)
    if any(not selected.issuperset(item["depends"]) for item in clean):
        raise ValueError("前置题目必须包含在计划内")
    graph(clean)
    return dict(name=name.strip(), deadline=deadline, questions=clean, auto=data["auto"],
                python=data["python"], **contest_schedule.settings(data, clean, time.time()))


class Contest:
    def __init__(self, board, channels):
        self.board = board
        self.engine = board.engine
        self.channels = channels
        self.path = board.path.parent/"contest.json"
        self.plan = room_io.read_snapshot(self.path) if self.path.exists() else None
        if self.plan:
            self.plan.update(contest_schedule.settings(self.plan, self.plan["questions"], self.path.stat().st_mtime))

    def _check(self, revision):
        current = self.plan["revision"] if self.plan else None
        if revision != current:
            raise ValueError("竞赛计划已更新，请刷新")

    def _save(self, plan):
        saved = dict(plan, revision=uuid4().hex) if plan else None
        room_io.atomic(self.path, json.dumps(saved, ensure_ascii=False, indent=2))
        self.plan = saved

    def _busy(self):
        return {t["channel"] for t in self.engine.tasks.values() if t["state"] not in ("已终止", "待复核")}

    def configure(self, data, revision):
        with self.board.lock, self.engine.lock:
            self._check(revision)
            if getattr(self.board, "series", None) and self.board.series.active():
                raise ValueError("整题交付正在运行，请先停止自动推进。")
            plan = validate(data, self.channels())
            if plan["python"] and not team_roles.can_code(self.board.team["programmer"]):
                raise ValueError("Python 复现需要由 Codex 或 Claude 担任编程手")
            if self.plan:
                if plan["questions"] != self.plan["questions"] and self._started():
                    raise ValueError("已有竞赛任务，分题和依赖已固定。可修改截止时间和自动推进设置。")
                self._save(dict(self.plan, **plan))
            else:
                scope = {"general", *(q["channel"] for q in plan["questions"])}
                if scope & self._busy():
                    raise ValueError("所选频道有未完成任务，请先处理")
                self._save(dict(plan, id=uuid4().hex, paused=False))

    def _started(self):
        return any((t.get("source") or {}).get("contest") == self.plan["id"]
                   for t in self.engine.tasks.values())

    def update(self, action, revision):
        with self.board.lock, self.engine.lock:
            self._check(revision)
            if not self.plan or action not in ("pause","resume","close"):
                raise ValueError("无效的竞赛操作")
            if action == "close":
                if any((t.get("source") or {}).get("contest") == self.plan["id"]
                       and t["state"] not in ("已终止","待复核") for t in self.engine.tasks.values()):
                    raise ValueError("请先完成或终止当前竞赛任务")
                self._save(None)
            else:
                self._save(dict(self.plan, paused=action=="pause"))

    def _nodes(self, rows):
        by_key = {r["channel"]+"/"+r["stage"]:r for r in rows if r.get("contest") == self.plan["id"]}
        busy = self._busy()
        available = set(self.channels())
        nodes = {}
        for key, requires in graph(self.plan["questions"]).items():
            channel, stage = key.split("/")
            row = by_key.get(key)
            waiting = [dep for dep in requires if nodes[dep]["status"] != "已通过"]
            status = row["status"] if row else "待启动"
            if row and status == "已通过" and row["quality"]["issues"]:
                status = "需核查"
            if row and row.get("upstream_issue") and status not in ("进行中","已暂停","待处理"):
                status = "需重做"
            if waiting and status not in ("进行中","已暂停","待处理"):
                status = "等待前置"
            reason = ""
            if channel not in available:
                reason = "请恢复频道 "+channel
            elif waiting:
                reason = "等待 " + "、".join(waiting)
            elif channel in busy:
                reason = "本频道有任务在执行"
            elif self.plan["paused"]:
                reason = "竞赛已暂停推进"
            elif time.time() >= self.plan["deadline"]:
                reason = "已到截止时间"
            nodes[key] = dict(key=key, channel=channel, stage=stage, requires=requires,
                              status=status, ready=not reason and status in RESTARTABLE,
                              reason=reason, uid=row["uid"] if row else None,
                              revision=row["revision"] if row else 0)
        return nodes, by_key

    def view(self, verify=False):
        with self.board.lock, self.engine.lock:
            result = dict(plan=self.plan, channels=[c for c in self.channels() if QUESTION.fullmatch(c)],
                          now=time.time(), can_code=team_roles.can_code(self.board.team["programmer"]))
            if not self.plan:
                return result
            nodes, rows = self._nodes(self.board.view(verify=verify)["rows"])
            if verify:
                result["records"] = {
                    key: dict(summary=row["text"], note=row["note"], reviewed=row.get("reviewed"),
                              evidence=row["evidence"], issues=row["quality"]["issues"],
                              status=nodes[key]["status"], uid=row["uid"])
                    for key, row in rows.items()
                }
            passed = sum(item["status"] == "已通过" for item in nodes.values())
            status = "进行中"
            if passed == len(nodes):
                status = "已完成"
            elif result["now"] >= self.plan["deadline"]:
                status = "已截止"
            elif self.plan["paused"]:
                status = "已暂停"
            tasks = [t for t in self.engine.tasks.values() if (t.get("source") or {}).get("contest")==self.plan["id"]]
            result.update(nodes=list(nodes.values()), passed=passed, status=status,
                          schedule=contest_schedule.forecast(self.plan, nodes, self.engine.tasks, result["now"]),
                          started=bool(tasks), used=sum(t["used"] for t in tasks),
                          evidence=sorted({path for key,row in rows.items()
                                           if nodes[key]["status"]=="已通过" for path in row["evidence"]}))
            return result

    def _prepare(self, key, expected, text=None):
        nodes, rows = self._nodes(self.board.view(verify=True)["rows"])
        item = nodes.get(key)
        if not item or item["uid"] != expected:
            raise ValueError("赛程已更新，请查看最新进度")
        if not item["ready"]:
            raise ValueError(item["reason"] or "本阶段已有成果，请先复核或记录返工意见")
        ancestors = set(item["requires"])
        for node in reversed(list(nodes.values())):
            if node["key"] in ancestors:
                ancestors.update(node["requires"])
        parents, files, material = [], set(), []
        for name in nodes:
            if name not in ancestors:
                continue
            row = rows[name]
            parents.append(dict(uid=row["uid"],revision=row["revision"],node=name))
            files.update(row["evidence"])
            if name in item["requires"]:
                material.append(f"{name} · {row['note'][:400]}\n{row['text'][:1000]}")
            elif item["stage"] in ("复核", "论文") and row["stage"] in ("建模", "求解"):
                material.append(f"{name} · {row['text'][:500]}")
        source = dict(contest=self.plan["id"], node=key, parents=parents, files=sorted(files),
                      stage="竞赛计划", revision=1, uid=f"{self.plan['id']}:{key}:{expected}")
        ch, stage = item["channel"], item["stage"]
        source["difficulty"] = self.plan["difficulty"].get(ch, 2)
        questions = [q["channel"]+" "+q["title"] for q in self.plan["questions"]
                     if ch in ("general",q["channel"])]
        python = stage == "求解" and self.plan["python"]
        if python and not team_roles.can_code(self.board.team["programmer"]):
            raise ValueError("请切换为可执行代码的编程手，或在计划中关闭 Python 复现")
        if text is None:
            text = f"@{self.board.team['leader']} 【{ch} · {stage}】"
            if python:
                text += f"【Python复现】用已安装的 solver.py 执行 src/{ch}_solve.py 与 src/{ch}_check.py，提交复跑记录。"
            if stage == "绘图":
                run = rows[ch+"/求解"].get("solver")
                if run and run.get("result_sha256"):
                    text += f"【编程手·{run['task_id']}】【结果指纹·{run['result_sha256']}】"
            if stage == "审题":
                text += "阅读建模任务.md 和 inputs/，分解每问目标、数据、假设、依赖与验收口径，说明缺失材料。"
            else:
                text += quality.INSTRUCTIONS[stage]
        elif python and "【Python复现】" not in text:
            raise ValueError("竞赛计划要求 Python 复现，请勾选复现选项或调整计划")
        context = ["竞赛项目 "+self.plan["name"], *questions]
        if ch != "general":
            context.append(f"只处理 {ch}，文件名标明 {ch}，图名遵循 model_plot 规范。")
        if stage == "论文":
            context.append("合并所有分题的论证、图表和结论，统一符号和单位，写入 paper/。")
        if stage == "交付检查":
            context.append("核对整篇论文和全部分题证据，将交付清单单独保存到 review/。")
        if key in rows:
            previous = rows[key]
            context.append("本轮重做，请核查旧产物和以下意见："+previous["note"])
        context += material
        if files:
            context.append("已验收文件只读："+"、".join(sorted(files)))
        text += "\n" + "\n".join(context).replace("@","＠")
        return text, source

    def includes(self, ch, stage):
        plan = self.plan
        return bool(plan and ch+"/"+stage in graph(plan["questions"]))

    def bind(self, ch, stage, text):
        """Apply competition gates to the usual chat and assistant drafts too."""
        key = ch+"/"+stage
        if not self.includes(ch, stage):
            return text, None
        current = next((r for r in self.board.rounds() if r["channel"]==ch and r["stage"]==stage),None)
        uid = current["uid"] if current else None
        if (self.engine.tasks.get(uid,{}).get("source") or {}).get("contest") != self.plan["id"]:
            uid = None
        return self._prepare(key, uid, text)

    def launch(self, key, revision, expected):
        with self.board.lock, self.engine.lock:
            self._check(revision)
            if not self.plan or not isinstance(key,str):
                raise ValueError("请先创建竞赛计划")
            text, source = self._prepare(key, expected)
            return self.engine.start("user",text,key.split("/")[0],source=source)

    def after_review(self, uid):
        """Only launch newly unlocked successors, never silently redo a prior stage."""
        if not self.plan or not self.plan["auto"]:
            return {}
        source = self.engine.tasks.get(uid,{}).get("source") or {}
        if source.get("contest") != self.plan["id"]:
            return {}
        started, warnings = [], []
        with self.engine.lock:
            nodes, _ = self._nodes(self.board.view()["rows"])
            schedule = contest_schedule.forecast(self.plan, nodes, self.engine.tasks, time.time())
            for key in schedule["priority"]:
                item = nodes[key]
                if source["node"] not in item["requires"] or item["uid"] or not item["ready"]:
                    continue
                try:
                    self.launch(item["key"], self.plan["revision"], None)
                    started.append(item["key"])
                except (ValueError,OSError) as exc:
                    warnings.append(item["key"]+" "+str(exc))
        return dict(started=started, warnings=warnings)


def install(app, board):
    import app as server
    race = board.contest = Contest(board, lambda: list(server.room_settings["channels"]))

    @app.get("/api/contest")
    def view(verify: bool = False):
        return race.view(verify=verify)

    @app.post("/api/contest")
    def change(body:dict):
        action, revision = body.get("action"), body.get("revision")
        try:
            if action == "save":
                race.configure(body.get("plan"), revision)
            elif action == "launch":
                race.launch(body.get("key"), revision, body.get("uid"))
            else:
                race.update(action, revision)
            return race.view()
        except (ValueError,OSError) as exc:
            raise HTTPException(409, str(exc)) from exc
