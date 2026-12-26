"""Local programming workbench. Inspect files without importing or executing project code."""
import csv
import json
import math
import re
from fastapi import HTTPException

import room_io
import experiments
from solver import ENV, ROOT, invocation, task_id
from starter import SUPPORTED


def validate(config):
    if not isinstance(config, dict) or set(config)-{"experiment"} != {"goal", "inputs", "formula", "seed", "timeout"}:
        raise ValueError("配置不完整，请重新载入")
    if "experiment" in config:
        experiments.validate(config["experiment"])
    if not isinstance(config["goal"], str) or len(config["goal"]) > 1600:
        raise ValueError("任务说明最多 1600 字")
    if type(config["formula"]) is not bool:
        raise ValueError("请确认是否为纯公式题")
    for key, upper, lower in (("seed", 2**32-1, 0), ("timeout", 7200, 1)):
        value = config[key]
        if type(value) is not int or not lower <= value <= upper:
            raise ValueError(f"{key} 须为 {lower} 到 {upper} 的整数")
    names = config["inputs"]
    if not isinstance(names, list) or len(names) > 64 or any(
            not isinstance(k, str) or not re.fullmatch(r"inputs/[^\\/:@\x00-\x1f]+", k)
            or k.split("/")[1].startswith((".", "~")) for k in names):
        raise ValueError("仅支持 inputs 第一层的普通文件，文件名请避免 @，最多 64 项")
    if len(set(names)) != len(names) or (names and config["formula"]):
        raise ValueError("请勿重复选择文件，纯公式题应取消全部输入")
    return config


def script_check(paths, name):
    if name not in paths:
        return "缺少脚本"
    try:
        with paths[name].open("rb") as f:
            source = f.read(1024*1024+1)
        if len(source) > 1024*1024:
            return "超过 1 MiB，请人工检查"
        if not source.strip():
            return "脚本为空"
        compile(source, name, "exec", dont_inherit=True)
    except SyntaxError as e:
        return f"语法或编码错误 · 第 {e.lineno or 1} 行"
    except (ValueError, OSError, RecursionError, OverflowError):
        return "无法解析"
    return "语法正常"


def inspect_input(p):
    size = p.stat().st_size
    if not size:
        raise ValueError("文件为空")
    label = f"{size:,} B"
    if p.suffix.lower() in (".csv", ".tsv"):
        with p.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter="\t" if p.suffix.lower()==".tsv" else ",", strict=True)
            header = [s.strip() for s in next(reader, [])]
            if not header or not all(header) or len(set(header)) != len(header):
                return label+" · 表头空白或重复，请确认读取方式", None
            columns = [dict(name=name[:64],numeric=0,missing=0,nonfinite=0) for name in header[:40]]
            count = 0
            for row in reader:
                if len(row) != len(header):
                    return label+f" · 第 {reader.line_num} 行列数不一致", None
                for col, raw in zip(columns,row):
                    value = raw.strip()
                    if not value:
                        col["missing"] += 1
                        continue
                    try:
                        number = float(value)
                    except ValueError:
                        continue
                    col["numeric" if math.isfinite(number) else "nonfinite"] += 1
                count += 1
                if count == 50:
                    break
            return (label+f" · {len(header)} 列，抽查 {count} 行",
                    dict(rows=count,columns=columns,truncated=len(header)>len(columns)))
    return label+" · 可读取", None


class TableLimit(ValueError):
    pass


def read_table(path, keys, columns):
    if path.stat().st_size > 8*1024*1024:
        raise TableLimit("表超过 8 MiB，请离线核验")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not set(keys+columns) <= set(fields):
            raise ValueError("核对列缺失或重复")
        for i, row in enumerate(reader, 1):
            if i > 50000:
                raise TableLimit("表超过 5 万行，请离线核验")
            if None in row or None in row.values():
                raise ValueError("列数不一致")
            key = tuple(row[k] for k in keys)
            values = tuple(float(row[k]) for k in columns)
            if not all(key) or not all(math.isfinite(v) for v in values):
                raise ValueError("键为空或数值非有限")
            yield key, values


def check_chart(chart, paths, q, current):
    if chart["changed"]:
        return "risk", "来源或产物变动，请重绘"
    v = chart.get("verification")
    if not isinstance(v, dict) or v.get("source") != f"results/{q}_results.csv":
        return "wait", "未绑定本问结果表，需人工核对来源或变换"
    if not current:
        return "wait", "先核实本问求解回执"
    try:
        if v.get("kind") == "paired_binary":
            from summary_chart import check
            if chart["name"]!=f"result_{q}_summary" or v["source"] not in chart["files"]:
                raise ValueError("摘要图必须绑定本问求解表")
            count = check(paths[v["source"]],paths[f"figures/{chart['name']}.csv"],v["plan"])
            if count!=v["rows"]:
                raise ValueError("摘要图行数与清单不符")
            return "ok", f"按相同配对场景独立汇总 {count} 个分组与系列"
        keys, columns = v["keys"], v["columns"]
        if (not isinstance(keys, list) or not isinstance(columns, list) or not keys or not columns
                or len(keys+columns) > 64 or not all(isinstance(k,str) for k in keys+columns)
                or len(set(keys+columns)) != len(keys+columns) or v["source"] not in chart["files"]):
            raise ValueError("缺少有效的关联键或数值列")
        ref = {}
        for key, values in read_table(paths[v["source"]], keys, columns):
            if key in ref:
                raise ValueError("结果表关联键重复")
            ref[key] = values
        count = 0
        table = paths["figures/"+chart["name"]+".csv"]
        seen = set()
        for count, (key, values) in enumerate(read_table(table, keys, columns), 1):
            if key not in ref:
                return "risk", f"绘图表第 {count} 条在结果表中找不到对应键"
            seen.add(key)
            for index,(x,y) in enumerate(zip(values,ref[key]),1):
                if abs(x-y) > 1e-12+1e-10*abs(y):
                    return "risk", f"绘图表第 {count} 条、第 {index} 个核验列与结果不符"
        if not count or count != v["rows"]:
            return "risk", "绘图表行数与清单不符"
        return "ok", (f"按 {', '.join(keys)} 复算 {count} 行 · {', '.join(columns)} 一致"
                      f" · 覆盖 {len(seen)}/{len(ref)} 个结果键")
    except TableLimit as exc:
        return "wait", str(exc)
    except (KeyError, TypeError, csv.Error, ValueError, OSError, OverflowError):
        return "risk", "逐行核验失败，请检查键是否唯一、列名、缺失值与数值格式"


def inspect_task(board, q, config):
    paths = board.files()
    candidates = sorted(k for k in paths if k.startswith("inputs/") and "@" not in k)
    issues, notes, hashes, profiles = [], {}, {}, {}
    for k in config["inputs"]:
        if k not in candidates:
            issues.append(k+" 缺失或不在可用文件中")
            continue
        try:
            hashes[k] = board.digest(paths[k], True)
            notes[k], profile = inspect_input(paths[k])
            if profile is not None:
                profiles[k] = profile
        except (UnicodeError, csv.Error):
            notes[k] = "请确认文件编码与分隔符"
        except (ValueError, OSError):
            issues.append(k+" 为空或不可读")
    if not config["inputs"] and not config["formula"]:
        issues.append("请选择本问输入，或确认纯公式题")
    if not ENV.is_file():
        issues.append("未发现编程手 Python 环境，请先完成安装")
    scripts = {name:script_check(paths, name) for name in
               (f"src/{q}_{s}.py" for s in ("solve","check","plot"))}
    args = q, config["inputs"], config["seed"], config["timeout"]
    tag = None if issues else task_id(*args, hashes)
    rows = [row for row in board.rounds() if row["channel"] == q]
    receipt = board.latest_run(rows, q, paths, True)
    receipt["current"] = bool(receipt["ok"] and tag and tag == receipt["task_id"])
    if receipt["ok"] and not receipt["current"]:
        receipt["reason"] = "已有复跑记录与当前配置不匹配，请检查输入和参数"
    charts = []
    plot = next((r for r in rows if "plot_time" in r), {"channel":q,"plot_time":0})
    for chart in board.audited_charts(plot, paths, receipt, True):
        tone, note = chart["audit"], chart["audit_note"]
        if tone == "ok" and not receipt["current"]:
            tone, note = "wait", "已有图表对应其他配置，请先核实本问求解回执"
        charts.append(dict(name=chart["name"], tone=tone, note=note))
    comparison=None
    if "experiment" in config:
        plan=config["experiment"]
        key=experiments.identity(tag,plan) if tag else None
        cmd=experiments.arguments(q,config)
        row=next((r for r in rows if r["stage"]=="对比实验"),{})
        summary=experiments.inspect(board,q,paths,key,row.get("started_at",0),True) if key else dict(ok=False,reason="请完成输入配置")
        if row and row.get("experiment_id")!=key and summary["ok"]:
            summary=dict(ok=False,reason="当前方案与最近一次派工不同，请重新派工")
        checks={k:script_check(paths,k) for k in experiments.scripts(q,plan)}
        comparison=dict(id=key,args=experiments.quote(cmd),summary=summary,scripts=checks,
                        command="& "+experiments.quote([str(ENV),str(ROOT/"experiments.py"),*cmd]) if key else "")
        if (key and len(config["inputs"])==1 and len(profiles)==1 and config["inputs"][0].lower().endswith(".csv")
                and plan["family"] in SUPPORTED and plan["metric"] in ("mae","rmse") and plan["direction"]=="min"):
            args_common=[q,"--family",plan["family"],"--input",config["inputs"][0]]
            comparison["study"]="& "+experiments.quote([str(ENV),str(ROOT/"study.py"),*args_common,
                                                       "--metric",plan["metric"],"--seed",str(config["seed"])])
            if set(plan["methods"])<=set(SUPPORTED[plan["family"]]) and all(v=="缺少脚本" for v in checks.values()):
                cmd=[str(ENV),str(ROOT/"starter.py"),*args_common,"--methods",*plan["methods"]]
                comparison["starter"]="& "+experiments.quote(cmd)
    return dict(question=q, config=config, candidates=candidates, issues=issues, notes=notes, profiles=profiles,
                recommendation=experiments.recommend(config["goal"],profiles),comparison=comparison,
                scripts=scripts, task_id=tag, command=invocation(*args) if tag else "",
                receipt=receipt, charts=charts,
                failures=[item["agent"]+" · "+item["reason"] for item in
                          room_io.failures(board.path.parent) if item["channel"] == q])


def install(app, board):
    import research
    research.install(app, board)

    @app.post("/api/programmer/{q}")
    def workbench(q: str, body: dict):
        if not re.fullmatch(r"q[1-9][0-9]{0,2}", q):
            raise HTTPException(400, "请选择 q1 至 q999 分题频道")
        path = board.path.parent / f"programmer-{q}.json"
        with board.lock:
            try:
                if path.is_symlink():
                    raise OSError
                saved = json.loads(path.read_text("utf8")) if path.exists() else dict(
                    revision=0, config=dict(goal="", inputs=[], formula=False, seed=42, timeout=300))
                action = body.get("action")
                if action not in ("load", "save", "check"):
                    raise ValueError("未知操作")
                if action != "load" and body.get("revision") != saved["revision"]:
                    raise HTTPException(409, "配置已在别处更新，请关闭后重新打开")
                config = validate(saved["config"] if action == "load" else body["config"])
                ticket=body.get("model_ticket",saved.get("model_ticket"))
                stale=False
                if ticket:
                    from modeler import handoff, matches
                    try:
                        proposed=handoff(board,q,ticket,config)
                        if action=="load" and body.get("model_ticket"):
                            config=proposed
                        elif not matches(proposed,config):
                            raise HTTPException(409,"已修改建模内容，请在建模手修订，或先解除建模关联")
                    except HTTPException:
                        if action!="load" or body.get("model_ticket"):
                            raise
                        stale=True
                result = inspect_task(board, q, config)
                if action in ("load","check"):
                    import modeler, model_debate
                    _,source=modeler.load(board,q)
                    if source.get("debate"):
                        original=modeler.inspect(board,q,source["config"])
                        result["debate"]=model_debate.snapshot(board,q,source,original["fingerprint"]!=source["fingerprint"])
                result.update(model_ticket=ticket,model_stale=stale)
                previous = saved["config"].get("experiment") or saved.get("last_experiment")
                if action == "save":
                    saved = dict(config=config, revision=saved["revision"]+1)
                    if ticket:
                        saved["model_ticket"]=ticket
                    if "experiment" not in config:
                        if body.get("last_experiment") is not None:
                            try:
                                previous = experiments.validate(body["last_experiment"])
                            except ValueError:
                                pass  # An incomplete draft must not replace the last valid plan.
                        if previous:
                            saved["last_experiment"] = previous
                    room_io.atomic(path, json.dumps(saved, ensure_ascii=False))
                return dict(result, revision=saved["revision"], last_experiment=saved.get("last_experiment"))
            except (OSError, KeyError, TypeError, json.JSONDecodeError):
                raise HTTPException(409, "本地配置或项目文件不可读，请检查后重试")
            except ValueError as exc:
                raise HTTPException(400, str(exc))
