"""Read stage progress from local chat. Only explicit browser reviews are authoritative."""
import hashlib
import csv
import math
import json
import quality
import room_io
import programmer
import code_workspace
import paper_workspace
import team_roles
import modeler
import experiments
from pathlib import Path
import re
import threading
import time
from fastapi import HTTPException
from model_room import FOLDERS
from solver import MARKER, PHASES, invocation, validate_metrics, task_id, csv_rows, diagnostic_text

STAGES = ("审题", "建模", "求解", "对比实验", "绘图", "复核", "论文", "交付检查")
START = re.compile(r"@("+team_roles.AGENT.pattern+r")\s*【[^】\n·]+·\s*(" + "|".join(STAGES) + r")\s*】", re.I)
EXT = set(".md .txt .csv .tsv .json .xlsx .xls .mat .py .m .r .jl .ipynb .pdf .docx .tex .bib .svg .png .jpg .jpeg .parquet .npy .npz".split())


class Board:
    def __init__(self, project, data, store, team=None):
        self.project = Path(project).resolve()
        self.path = Path(data) / "stage-reviews.json"
        self.store = store
        self.team = team or team_roles.LEGACY
        self.engine = None
        self.contest = None
        self.lock = threading.RLock()
        self.cache = {}
        self.plot_cache = {}
        self.row_counts = {}

    @staticmethod
    def trackable(key):
        path = Path(key)
        if path.name.startswith((".", "~")) or path.suffix.lower() not in EXT:
            return False
        return len(path.parts) == 1 or (len(path.parts) == 2 and (
            path.parts[0] in FOLDERS or re.fullmatch(r"q[0-9]{1,3}", path.parts[0]) is not None))

    def files(self):
        paths = {}
        question_dirs = [p.name for p in self.project.iterdir() if re.fullmatch(r"q[0-9]{1,3}", p.name)]
        for name in ("", *FOLDERS, *question_dirs):
            folder = self.project / name
            if not folder.is_dir() or folder.is_symlink() or folder.is_junction():
                continue
            try:
                for p in folder.iterdir():
                    if p.name.startswith((".", "~")) or p.suffix.lower() not in EXT:
                        continue
                    if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(self.project):
                        paths[p.relative_to(self.project).as_posix()] = p
            except OSError:
                continue
        return paths

    def digest(self, p, force=False):
        stat = p.stat()
        key = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
        if not force and self.cache.get(p, (None,))[0] == key:
            return self.cache[p][1]
        with p.open("rb") as f:
            result = hashlib.file_digest(f, "sha256").hexdigest()
        self.cache[p] = (key, result)
        return result

    def rounds(self, histories=None):
        messages = self.store.get_recent(2**31)
        if not self.engine:
            return self._parse(messages)
        # Keep independent rounds isolated from ordinary chat and reused channel IDs.
        rows = self._parse(m for m in messages if not (m.get("metadata") or {}).get("cooperation"))
        if histories is None:
            histories = self.engine.archive()
        for record in histories.values():
            state = record["state"]
            for row in self._parse(record["events"]):
                row["managed"]=True
                if state in ("已终止", "已暂停", "待处理"):
                    row["status"] = state
                rows.append(row)
        latest = {}
        for row in sorted(rows, key=lambda r:r["started_at"], reverse=True):
            latest.setdefault((row["channel"],row["stage"]),row)
        return list(latest.values())

    def _parse(self, messages):
        current, latest = {}, {}
        for msg in messages:
            ch, sender = msg.get("channel","general"), msg.get("sender","")
            text = msg.get("text","").strip()
            if not msg.get("uid") or msg.get("type") != "chat" or text.startswith(("【深审·","【论证·")):
                continue
            if sender != "system" and not team_roles.AGENT.fullmatch(sender):
                match = START.match(text[:160])
                if match:
                    lead, stage = match[1].lower(), match[2]
                    current[ch] = latest[ch,stage] = dict(
                        uid=msg["uid"], channel=ch, stage=stage, leader=lead, request=msg["id"], started_at=msg["timestamp"],
                        summary="", text="", responses=[], status="进行中")
                    if stage=="对比实验":
                        tag=re.search(r"【编程手·([0-9a-f]{20})】",text[:160])
                        current[ch]["experiment_id"]=tag[1] if tag else "missing"
                        params=re.search(r"^【实验参数】([^\r\n]+)",text,re.M)
                        if params:
                            current[ch]["experiment_args"]=params[1]
                    if stage=="复核":
                        audit=re.search(r"【编程手·([0-9a-f]{20})】【实验指纹·([0-9a-f]{64})】",text[:240])
                        if audit:
                            current[ch].update(experiment_id=audit[1], audit_hash=audit[2])
                    if stage=="绘图":
                        current[ch]["plot_time"] = msg["timestamp"]
                        tag = re.search(r"【编程手·([0-9a-f]{20})】", text[:160])
                        if tag and re.fullmatch(r"q[1-9][0-9]{0,2}",ch):
                            current[ch]["plot_task"] = tag[1]
                            match_hash = re.search(r"【结果指纹·([0-9a-f]{64})】",text[:240])
                            if match_hash:
                                current[ch]["plot_hash"] = match_hash[1]
                    if stage=="求解" and MARKER in text and re.fullmatch(r"q[1-9][0-9]{0,2}",ch):
                        current[ch]["requested_at"] = msg["timestamp"]
                        tag = re.search(r"【编程手·([0-9a-f]{20})】", text[:160])
                        if tag:
                            current[ch]["task_id"] = tag[1]
                            params = re.search(r"^【运行参数】([^\r\n]+)", text, re.M)
                            if params:
                                current[ch]["run_args"] = params[1]
                elif ch in current and re.search(r"@"+re.escape(current[ch]["leader"])+r"(?![\w-])",text,re.I):
                    current.pop(ch, None)
                continue
            row = current.get(ch)
            if row is None:
                continue
            meta = msg.get("metadata") or {}
            managed_summary = meta.get("cooperation") == row["uid"] and meta.get("phase") == "汇总"
            if (sender == row["leader"] or managed_summary) and text.startswith("【阶段汇总】"):
                row.update(leader=sender, summary=msg["uid"], text=text[:3000], status="待复核", message=msg["id"])
                current.pop(ch)
            elif sender != row["leader"] and team_roles.AGENT.fullmatch(sender) and sender not in row["responses"]:
                row["responses"].append(sender)
        return sorted(latest.values(), key=lambda r:r["request"], reverse=True)

    def solver_info(self, row, paths, force=False):
        q = row["channel"]
        label = f"results/{q}_run.json"
        info = {"ok":False, "files":[], "steps":[], "reason":"等待本轮运行记录"}
        if label not in paths:
            return info
        try:
            if paths[label].stat().st_size > 256000:
                raise ValueError
            data = json.loads(paths[label].read_text("utf8"))
            if data["question"] != q or not (row["requested_at"] <= data["started"] <= time.time()+2):
                info["reason"]="运行记录早于本轮任务，请重新求解"
                return info
            if data["phase"] not in (*PHASES, "准备", "独立复跑", "校验文件", "完成"):
                raise ValueError
            if not math.isfinite(data["started"]):
                raise ValueError
            info["phase"] = data["phase"]
            info["started"] = data["started"]
            for step, phase in zip(data["steps"], PHASES):
                if step["phase"] != phase or type(step["code"]) is not int:
                    raise ValueError
                seconds = float(step["seconds"])
                if not math.isfinite(seconds) or seconds < 0:
                    raise ValueError
                info["steps"].append({"phase":phase,"code":step["code"],"seconds":seconds})
            if data["status"] != "ok":
                info["diagnostic"]=diagnostic_text(data.get("diagnostic"))
                info["reason"]=data["phase"]+("未通过" if data["status"]=="error" else "尚未完成")
                if data.get("error") == "TimeoutExpired":
                    info["reason"] = data["phase"] + "超时，请缩小算例或检查循环与时间上限"
                elif data.get("mismatch"):
                    info["reason"] = "独立复跑结果不一致，检查随机种子、行顺序与计时列"
                return info
            if data["phase"]!="完成" or len(data["steps"])!=3 or any(step["code"] for step in info["steps"]):
                raise ValueError
            inputs = data["inputs"]
            if not isinstance(inputs,list) or any(not isinstance(k,str) or not k.startswith("inputs/") for k in inputs):
                raise ValueError
            required = {f"src/{q}_solve.py",f"src/{q}_check.py",f"results/{q}_results.csv",
                        f"results/{q}_manifest.json", *inputs}
            if required != set(data["hashes"]) or type(data["rows"]) is not int or data["rows"]<1:
                raise ValueError
            if data.get("replay",{}).get("sha256") != data["hashes"].get(f"results/{q}_results.csv"):
                return dict(info,reason="缺少独立复跑记录，请使用升级后的 solver.py 重新运行")
            changed = [k for k in sorted(required) if k not in paths or self.digest(paths[k],force)!=data["hashes"][k]]
            if changed:
                info["reason"]="运行后文件变动或缺失："+"、".join(changed)
                return info
            if type(data["seed"]) is not int or type(data["timeout"]) is not int:
                raise ValueError
            manifest_name = f"results/{q}_manifest.json"
            if paths[manifest_name].stat().st_size > 1024*1024:
                raise ValueError
            manifest = json.loads(paths[manifest_name].read_text("utf8"))
            expected = {k:v for k,v in data["hashes"].items() if k != manifest_name}
            if (manifest["random_seed"] != data["seed"] or manifest["artifacts"] != expected
                    or manifest["key_parameters"] != {"question":q,"timeout":data["timeout"]}
                    or [(i["path"],i["sha256"]) for i in manifest["input_files"]] != [(k,expected[k]) for k in inputs]):
                return dict(info, reason="复现清单与运行回执的输入、参数或文件指纹不符")
            # Older manifests did not independently record the checker output.
            if "checker" in manifest:
                if manifest["checker"] != {"rows":data["rows"], "metrics":data.get("metrics",{})}:
                    return dict(info, reason="清单与运行回执的行数或核验指标不符，请重新运行")
            else:
                table = f"results/{q}_results.csv"
                fingerprint = expected[table]
                if force or fingerprint not in self.row_counts:
                    self.row_counts[fingerprint] = csv_rows(paths[table])
                if "metrics" in data or self.row_counts[fingerprint] != data["rows"]:
                    return dict(info, reason="旧版回执的指标或行数无法确认，请重新运行")
            actual = task_id(q, inputs, data["seed"], data["timeout"], data["hashes"])
            if row.get("task_id", actual) != actual:
                return dict(info, reason="本轮指定的输入版本、种子或超时与运行记录不符")
            elapsed = float(data["replay"]["seconds"])
            if not math.isfinite(elapsed) or elapsed < 0:
                raise ValueError
            info.update(task_id=actual, inputs=inputs, replay_seconds=elapsed)
            metrics = validate_metrics(data["metrics"]) if "metrics" in data else {}
            info.update(metrics=metrics, result_sha256=data["hashes"][f"results/{q}_results.csv"])
            info.update(ok=True, reason="小样本、求解与核验通过，独立复跑结果和文件指纹一致", files=sorted(required | {label}),
                        rows=data["rows"],seed=data["seed"],command=invocation(q,inputs,data["seed"],data["timeout"]))
        except (KeyError, OSError, ValueError, TypeError, OverflowError, AttributeError, csv.Error):
            info["reason"]="运行记录不完整或无法读取，请检查后重跑"
        return info

    def charts(self,row,paths,force=False):
        items=[]
        ch=row["channel"]
        q=ch if re.fullmatch(r"q[1-9][0-9]{0,2}",ch) else r"q[1-9][0-9]{0,2}"
        for key,p in sorted(paths.items()):
            if not re.fullmatch(r"figures/(raw|process|result)_"+q+r"_[a-z0-9_]{1,48}[.]json",key):
                continue
            try:
                if p.stat().st_mtime < row["plot_time"]:
                    continue
                if p.stat().st_size>256000:
                    raise ValueError
                data=json.loads(p.read_text("utf8"))
                required={key[:-5]+ext for ext in (".csv",".png",".pdf",".svg","_grayscale.png","_preview.png","_grayscale_preview.png")}
                if set(data["outputs"])!=required or not data["sources"] or not 300<=data["dpi"]<=600:
                    raise ValueError
                hashes={**data["sources"],**data["outputs"]}
                stale=[k for k,v in hashes.items() if k not in paths or self.digest(paths[k],force)!=v]
                items.append(dict(name=p.stem,claim=str(data["claim"])[:280],note=str(data["note"])[:400],
                                  dpi=data["dpi"],verification=data.get("verification"),files=[key,*hashes],changed=stale))
            except (OSError,TypeError,KeyError,ValueError,AttributeError):
                items.append(dict(name=p.stem,claim="清单缺项或不可读",note="",files=[],changed=[key]))
        return items

    def latest_run(self, rows, channel, paths, force=False):
        run = next((r for r in rows if r["channel"] == channel and "requested_at" in r),
                   {"channel":channel, "requested_at":0})
        return self.solver_info(run,paths,force)

    def audited_charts(self, row, paths, solver, force=False):
        q = row["channel"]
        charts = self.charts(row,paths,force)
        if not re.fullmatch(r"q[1-9][0-9]{0,2}", q):
            return charts
        for chart in charts:
            if "plot_task" in row and (not solver["ok"] or row["plot_task"] != solver["task_id"]
                    or row.get("plot_hash",solver["result_sha256"]) != solver["result_sha256"]):
                tone, note = "risk", "绘图任务与当前求解回执不一致，请核实参数和结果版本后重新出图"
            elif chart["changed"] or not solver["ok"]:
                tone, note = programmer.check_chart(chart,paths,q,False)
            else:
                # The manifest contains the hashes already checked in charts().
                name = chart["name"]
                key = self.digest(paths[chart["files"][0]],force),solver["result_sha256"]
                cached = self.plot_cache.get(name)
                if force or not cached or cached[0] != key:
                    self.plot_cache[name] = key, programmer.check_chart(chart,paths,q,True)
                tone, note = self.plot_cache[name][1]
            chart.update(audit=tone, audit_note=note)
        return charts

    def summary_evidence(self, channel):
        """Return current evidence from files, excluding model-generated conclusions."""
        with self.lock:
            rows = [row for row in self.rounds() if row["channel"] == channel]
            latest = rows[0] if rows else {}
            if not re.fullmatch(r"q[1-9][0-9]{0,2}", channel):
                return {"scope": "请在对应分题频道核对", "solver": {"ok":False}, "charts":[]}
            paths = self.files()
            experiment = next((r for r in rows if "experiment_id" in r),None)
            comparison = self.experiment_info(experiment, paths, True) if experiment else None
            if latest.get("experiment_id"):
                return {"scope":"本轮对比实验", "request":latest["request"], "comparison":comparison,
                        "solver":{"ok":False,"reason":"实验记录与普通求解分开保存"}, "charts":[]}
            required = latest.get("requested_at")
            solver = self.latest_run(rows, channel, paths, True)
            plot = next((r for r in rows if "plot_time" in r), {"channel":channel,"plot_time":0})
            charts = self.audited_charts(plot, paths, solver, True)
            return {
                "scope": "本轮求解" if required else "本题已有产物",
                "request": latest.get("request"),
                "comparison": comparison,
                "solver": solver,
                "charts": [{"name": chart["name"], "changed": chart["changed"], "note": chart["note"],
                            "audit":chart["audit"], "audit_note":chart["audit_note"],
                            "verification": chart.get("verification") if chart["audit"]=="ok" else None}
                           for chart in charts[:24]],
            }

    def experiment_info(self,row,paths,force=False):
        if not re.fullmatch(r"q[1-9][0-9]{0,2}",row["channel"]) or row["experiment_id"]=="missing":
            return dict(ok=False,files=[],reason="请从编程手辅助面板生成分题实验草稿")
        audit=row.get("audit_hash")
        result=experiments.inspect(self,row["channel"],paths,row["experiment_id"],0 if audit else row["started_at"],force)
        if audit and result["ok"] and audit!=result["receipt_hash"]:
            return dict(ok=False,files=[],reason="实验回执已变化，请依据新结果重新发起复核")
        return result

    def saved(self):
        return json.loads(self.path.read_text("utf8")) if self.path.exists() else {}

    def review_versions(self, selected=None):
        # Cheap change tokens for the review dialog. Approval separately hashes the selected contents.
        versions = {}
        for key, path in self.files().items():
            if selected is not None and key not in selected:
                continue
            try:
                stat = path.stat()
                versions[key] = f"{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}-{stat.st_ctime_ns}"
            except OSError:
                continue
        return versions

    def view(self, verify=False):
        with self.lock:
            histories = self.engine.archive() if self.engine else {}
            paths, saved, rows = self.files(), self.saved(), self.rounds(histories)
            if verify:
                self.cache.clear()
            for row in rows:
                if "experiment_id" in row:
                    row["comparison"]=self.experiment_info(row,paths,verify)
                if "plot_time" in row:
                    run = self.latest_run(rows,row["channel"],paths) if row["channel"].startswith("q") else {}
                    row["charts"]=self.audited_charts(row,paths,run,verify)
                if "requested_at" in row:
                    row["solver"] = self.solver_info(row,paths)
                reviews = saved.get(row["uid"], [])
                row.update(revision=len(reviews), note="", evidence={}, changed=[])
                if not reviews or reviews[-1]["summary"] != row["summary"]:
                    continue
                last = reviews[-1]
                row.update(note=last["note"], evidence=last["evidence"], reviewed=last["time"])
                row["status"] = "待返工" if last["decision"] == "返工" else "已通过"
                for key, digest in last["evidence"].items():
                    try:
                        if key in paths and self.digest(paths[key]) == digest:
                            continue
                    except OSError:
                        pass
                    row["changed"].append(key)
                invalid_plot = any(c.get("audit")=="risk" for c in row.get("charts",[]))
                invalid_run = any(not row[k]["ok"] for k in ("solver","comparison") if k in row)
                if (row["changed"] or invalid_plot or invalid_run) and row["status"] == "已通过":
                    row["status"] = "文件变动"
            for row in rows:
                history = histories.get(row["uid"])
                if not history:
                    continue
                problem = quality.changed_source(self, history["source"], cached=not verify)
                if problem and row["status"] == "已通过":
                    row["status"] = "文件变动"
                row["deliveries"] = quality.inspect_outputs(self, history, paths, verify=verify)
                row["unplanned"] = history["unplanned"]
                row["manual_paths"] = [key for key in history["owners"] if not self.trackable(key)]
                row["quality"] = quality.assessment(row, history, problem)
                row["next_stage"] = quality.NEXT.get(row["stage"])
                source = history["source"] or {}
                if self.contest and self.contest.plan and source.get("contest") == self.contest.plan["id"]:
                    row["contest"] = source["contest"]
                    row["contest_revision"] = self.contest.plan["revision"]
                    row["contest_auto"] = self.contest.plan["auto"] and not self.contest.plan["paused"] and time.time() < self.contest.plan["deadline"]
                    row["upstream_issue"] = problem
                    row["next_stage"] = None
            return {"rows": rows, "files": sorted(paths)}

    def handoff(self, uid, revision, use_python=True):
        # Lock in the same order as view(). A concurrent request cannot slip in
        # between checking the approved source and starting its successor.
        if not self.engine or type(revision) is not int or type(use_python) is not bool:
            raise ValueError("请核对交接配置")
        with self.lock, self.engine.lock:
            rows = self.view(verify=True)["rows"]
            row = next((item for item in rows if item["uid"] == uid), None)
            if (not row or not row.get("next_stage") or row["revision"] != revision
                    or row["status"] != "已通过" or row["quality"]["issues"]):
                raise ValueError("请核对上阶段的复核版本、阻塞和文件变动后再交接")
            channel = row["channel"]
            if any(item["channel"] == channel and item["started_at"] > row["started_at"]
                   for item in rows):
                raise ValueError("频道已进入新一轮，请检查最新进度")
            request = self.engine.tasks[uid]["events"][0]["text"]
            text = quality.handoff_text(row, self.team, use_python, request)
            source = dict(uid=uid, revision=revision, stage=row["stage"], files=sorted(row["evidence"]))
            return self.engine.start("user", text, channel, source=source)

    def decide(self, uid, summary, revision, decision, note, files, versions=None, contest_revision=None):
        if decision not in ("通过","返工") or not isinstance(note,str) or len(note)>800:
            raise ValueError("请检查复核意见，最多 800 字。")
        if not isinstance(files,list) or any(not isinstance(k,str) for k in files):
            raise ValueError("请检查所选文件。")
        with self.lock:
            saved = self.saved()
            rows = self.rounds()
            row = next((r for r in rows if r["uid"] == uid), None)
            if not row or row["summary"] != summary or len(saved.get(uid,[])) != revision:
                raise ValueError("该轮已更新，请刷新后再复核。")
            if row.get("managed") and self.contest:
                source = self.engine.tasks[uid].get("source") or {}
                plan = self.contest.plan
                expected = plan["revision"] if plan and source.get("contest") == plan["id"] else None
                if expected != contest_revision:
                    raise ValueError("竞赛设置已更新，请刷新后确认交接方式。")
            previous = saved.get(uid,[])
            bound = set(previous[-1]["evidence"]) if previous else set()
            paths = self.files()
            receipts = {}
            if decision == "通过":
                if row.get("managed"):
                    task = self.engine.tasks[uid]
                    outputs = quality.inspect_outputs(self, task, paths, verify=True)
                    issues = quality.output_problems(outputs)
                    if issues:
                        raise ValueError("请先核查交付文件：" + "、".join(issues))
                    if not note.strip() and any(not self.trackable(key) for key in task.get("owners", {})):
                        raise ValueError("有文件超出自动核验范围，请填写人工核验依据")
                    receipts = {item["path"]: item["sha256"] for item in outputs}
                    bound.update(receipts)
                    files = sorted(set(files) | receipts.keys())
                    problem = quality.changed_source(self, self.engine.tasks[uid].get("source"))
                    if problem:
                        raise ValueError(problem)
                if any(f["channel"]==row["channel"] and f["time"]>=row.get("started_at",0)
                       for f in room_io.failures(self.path.parent)):
                    raise ValueError("本轮仍有未处理的失败记录，请先检查交付与接管状态。")
                if not summary:
                    raise ValueError("尚无本轮阶段汇总。")
                if row["stage"] in ("求解","论文","交付检查") and not files and "requested_at" not in row:
                    raise ValueError("请勾选实际产物后再确认。")
            if not note.strip() and (decision == "返工" or (not files and "plot_time" not in row and "requested_at" not in row and "experiment_id" not in row)):
                raise ValueError("请填写返工原因或无文件时的核验依据。")
            if "experiment_id" in row and decision=="通过":
                comparison=self.experiment_info(row,paths,True)
                if not comparison["ok"]:
                    raise ValueError(comparison["reason"])
                bound.update(comparison["files"])
                files=sorted(set(files)|set(comparison["files"]))
            if "requested_at" in row:
                info = self.solver_info(row,paths,True)
                bound.update(info["files"])
            if len(set(files)-bound)>40:
                raise ValueError("除自动绑定或已复核的文件外，最多再选择 40 个文件。")
            if decision=="通过" and "plot_time" in row:
                run = self.latest_run(rows,row["channel"],paths,True) if row["channel"].startswith("q") else {}
                charts=self.audited_charts(row,paths,run,True)
                if not charts or any(c["changed"] for c in charts):
                    raise ValueError("缺少本轮出图记录，或文件已改变。请重新出图。")
                for chart in charts:
                    if chart.get("audit") == "risk":
                        raise ValueError(chart["name"]+" · "+chart["audit_note"])
                    if "plot_task" in row and chart.get("audit") == "wait" and not note.strip():
                        raise ValueError("有图表未能自动对照结果，请填写人工复核依据")
                if "plot_task" in row:
                    files = sorted(set(files) | set(run["files"]))
                files=sorted(set(files).union(*(c["files"] for c in charts)))
            if decision=="通过" and "requested_at" in row:
                if not info["ok"]:
                    raise ValueError(info["reason"])
                files = sorted(set(files) | set(info["files"]))
            if any(k not in paths for k in files):
                raise ValueError("证据文件不存在或不在清单内。")
            evidence = {key:self.digest(paths[key], True) for key in files}
            if any(evidence[key] != digest for key, digest in receipts.items()):
                raise ValueError("验收时交付文件已变化，请重新核对。")
            if decision == "通过" and versions is not None:
                if not isinstance(versions, dict):
                    raise ValueError("证据文件版本无效，请重新打开复核面板")
                current = self.review_versions(set(files))
                for key in files:
                    if key not in current or current[key] != versions.get(key):
                        raise ValueError("复核期间文件已变化，请刷新后重新核对：" + key)
            saved.setdefault(uid,[]).append(dict(time=time.strftime("%Y-%m-%d %H:%M:%S"),
                summary=summary, decision=decision, note=note.strip(), evidence=evidence))
            room_io.atomic(self.path,json.dumps(saved,ensure_ascii=False,indent=2))

            result = {"ok": True}
            if decision == "通过" and self.contest and self.contest.plan:
                try:
                    result.update(self.contest.after_review(uid))
                except (ValueError, OSError) as exc:
                    result["warnings"] = [str(exc)]
            return result


def install(app, project, data, store, team=None):
    board = Board(project, data, store,team)
    import cooperation
    cooperation.install(app, board)
    import contest
    contest.install(app, board)
    programmer.install(app, board)
    code_workspace.install(app, board)
    paper_workspace.install(app, board)
    modeler.install(app, board)

    @app.get("/api/model-preview/{name}")
    def preview(name:str):
        from fastapi.responses import FileResponse
        if not re.fullmatch(r"(?:(raw|process|result)_q[1-9][0-9]{0,2}_[a-z0-9_]{1,48}(_grayscale)?|compare_q[1-9][0-9]{0,2})_preview[.]png",name):
            raise HTTPException(404)
        path=board.files().get("figures/"+name)
        if path is None:
            raise HTTPException(404)
        return FileResponse(path,media_type="image/png",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    @app.get("/api/model-board")
    def board_view(verify: bool = False):
        result = board.view(verify)
        result["versions"] = board.review_versions()
        result["failures"] = room_io.failures(board.path.parent)
        result["leader"] = board.team["leader"]
        if team_roles.provider(result["leader"]) == "claude":
            result["leader_model"] = room_io.leader_model()
        return result

    @app.post("/api/model-recovery")
    def recover(body: dict):
        if body.get("action") not in ("retry","discard"):
            raise HTTPException(400,"无效操作")
        try:
            room_io.retry(board.path.parent, body.get("id"),body["action"]=="discard")
        except (OSError, ValueError) as exc:
            raise HTTPException(409,"任务已变更，请刷新") from exc
        return {"ok":True}

    @app.post("/api/model-board/handoff")
    def handoff(body: dict):
        try:
            return {"uid": board.handoff(body.get("uid"), body.get("revision"), body.get("python", True))}
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/model-board")
    def review(body: dict):
        try:
            return board.decide(contest_revision=body.get("contest_revision"), versions=body.get("versions"), **{k:body[k] for k in ("uid","summary","revision","decision","note","files")})
        except (KeyError, ValueError) as err:
            raise HTTPException(400, str(err)) from err
        except OSError as err:
            raise HTTPException(409, "文件正在变更或不可读，请检查后刷新。") from err

    return board
