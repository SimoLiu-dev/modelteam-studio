"""Local, preview-first experiments on bounded CSV snapshots."""
import csv
import hashlib
import io
import json
import math
import random
import re
import subprocess
from datetime import date
from statistics import fmean, pstdev

try:
    from fastapi import HTTPException
except ImportError:
    # A portable experiment replay only needs standard-library calculations.
    class HTTPException(ValueError):
        def __init__(self, status_code, detail):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail
import room_io

ENGINE = "0.18.0-1"
LIMIT = 4 * 1024 * 1024


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else encode(value).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise HTTPException(400, message)


def snapshot(path):
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT, "CSV 上限为 4 MiB")
    return data


def table(data):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    keys = [v.strip() for v in next(reader, [])]
    require(2 <= len(keys) <= 64 and len(set(keys)) == len(keys)
            and all(0 < len(k) <= 80 for k in keys), "需要 2–64 个非空且不重复的列名")
    rows = []
    for row in reader:
        if not row:
            continue
        require(len(row) == len(keys), f"第 {reader.line_num} 行列数不一致")
        require(len(rows) < min(20000, 400000 // len(keys)), "超过 2 万行或 40 万个单元格")
        rows.append(dict(zip(keys, (v.strip() for v in row))))
    require(rows, "CSV 没有数据")
    return keys, rows


def number(value):
    try:
        n = float(value)
    except ValueError:
        n = math.nan
    require(math.isfinite(n) and abs(n) <= 1e100, "数值列存在缺失、非有限数或超大值")
    return n


def defaults(keys):
    if {"r_m", "n", "hit", "D_m", "beta_deg", "best_hunt", "best_escape", "h_s"} <= set(keys):
        return dict(mode="paired", parameter="r_m", outcome="hit", variant="n",
                    scenario="D_m,beta_deg", filters="best_hunt=1,best_escape=1,h_s=0.01")
    return dict(mode="forecast", time=keys[0], target=keys[1], repeats=3)


def forecast(rows, options):
    t, y = options["time"], options["target"]
    require(t != y and len(rows) >= 40, "时间与目标列须不同，至少需要 40 行")
    try:
        times = [date.fromisoformat(r[t]).toordinal() for r in rows]
    except ValueError:
        times = [number(r[t]) for r in rows]
    step = times[1] - times[0]
    require(step > 0 and all(math.isclose(b-a, step, rel_tol=1e-7)
                            for a, b in zip(times, times[1:])), "时间须递增且等间隔，可用整数期号或 ISO 日期")
    values = [number(r[y]) for r in rows]
    a, b = len(rows)*3//5, len(rows)*4//5
    scale = pstdev(values[:a])
    repeats = options["repeats"]
    require(type(repeats) is int and 1 <= repeats <= 20, "扰动次数应为 1–20")
    windows = [1, 3, 7, 14]
    jobs = [f"窗口 {w}" for w in windows] + ["末段验证"] + [f"噪声 {i+1}" for i in range(repeats)]

    def mae(w, start, end, history):
        return fmean(abs(values[i]-fmean(history[i-w:i])) for i in range(start, end))

    def run(job, done):
        if job in jobs[:4]:
            w = windows[jobs.index(job)]
            return dict(window=w, mae=mae(w, a, b, values))
        best = min((done[k] for k in jobs[:4]), key=lambda d: d["mae"])["window"]
        if job == jobs[4]:
            return dict(window=best, mae=mae(best, b, len(rows), values),
                        naive=mae(1, b, len(rows), values))
        seed = 180 + jobs.index(job)-5
        rng = random.Random(seed)
        noisy = [v + rng.gauss(0, scale*.1) for v in values]
        return dict(seed=seed, window=best, mae=mae(best, b, len(rows), noisy))

    def evaluate(done):
        test = done[jobs[4]]
        valid = min(done[k]["mae"] for k in jobs[:4])
        worst = max(done[k]["mae"] for k in jobs[5:])
        notes = [f"验证段选出窗口 {test['window']}，末段 MAE {test['mae']:.6g}，上期值基线 {test['naive']:.6g}。"]
        if test["mae"] >= test["naive"]:
            notes.append("末段未超越上期值基线，优先保留简单方案。")
        if test["mae"] > valid * 1.25:
            notes.append("末段误差比验证段高出 25% 以上，需排查分布变化或过拟合。")
        if not scale:
            notes.append("训练段为常数，噪声强度为零，无法判断抗噪性。")
        elif worst > test["mae"] * 1.25:
            notes.append("最差扰动使误差上升超过 25%，建议检查异常值处理。")
        if repeats < 5 or len(rows)-b < 20:
            notes.append("扰动不足 5 次或末段不足 20 期，建议扩充验证。")
        return notes

    return jobs, run, evaluate, (f"单步滚动预测 · 训练 {a} / 验证 {b-a} / 留出 {len(rows)-b} 期。"
        "按验证 MAE 选均值窗口，留出段仅使用每期之前的观测。"
        f"仅扰动历史输入，正态噪声标准差 {scale*.1:.6g}（训练标准差的 10%），种子从 180 开始。仅评估内置基线。")


def paired(rows, options):
    p, y, v = (options[k] for k in ("parameter", "outcome", "variant"))
    scenario = [k.strip() for k in options["scenario"].split(",")]
    fields = [p, y, v, *scenario]
    require(len(set(fields)) == len(fields) and set(fields) <= rows[0].keys(), "参数、结果、方案和场景须选不同的有效列")
    filters = {}
    for pair in options["filters"].split(",") if options["filters"] else []:
        key, sep, val = pair.partition("=")
        key, val = key.strip(), val.strip()
        require(sep and val and key in rows[0] and key not in filters, "筛选格式为 列=值，多项用英文逗号分隔")
        filters[key] = val
    grid = {}
    variants = set()
    for row in rows:
        if any(row[k] != val for k, val in filters.items()):
            continue
        level, variant = number(row[p]), row[v]
        case = tuple(row[k] for k in scenario)
        value = number(row[y])
        require(variant and len(variant) <= 80 and all(case) and value in (0, 1), "场景和方案不能为空，结果只允许 0 或 1")
        variants.add(variant)
        cell = grid.setdefault(level, {}).setdefault(variant, {})
        require(case not in cell, "同一参数和方案下场景重复，请补充场景列或筛选条件")
        cell[case] = int(value)
    require(len(variants) == 2 and 2 <= len(grid) <= 32, "筛选后须有两种方案和 2–32 个参数水平")
    left, right = sorted(variants)
    cases = next(iter(next(iter(grid.values())).values())).keys()
    require(len(cases) >= 2 and all(group.keys() == variants and all(d.keys() == cases for d in group.values())
                                    for group in grid.values()), "各水平两方案须覆盖相同的至少两个场景")
    jobs = {f"{p}={level!r}": grid[level] for level in sorted(grid)}

    def run(job, done):
        a, b = (jobs[job][k] for k in (left, right))
        diffs = [b[c]-a[c] for c in cases]
        n, total = len(cases), sum(diffs)
        return dict(A=sum(a.values()), B=sum(b.values()), count=n, delta_pp=100*total/n,
                    low_pp=100*(total-max(diffs))/(n-1), high_pp=100*(total-min(diffs))/(n-1))

    def evaluate(done):
        gains = [d["delta_pp"] for d in done.values()]
        notes = [f"B−A 命中率差 {min(gains):.4g} 至 {max(gains):.4g} 个百分点，仅适用于所选场景。"]
        if min(gains) < 0 < max(gains):
            notes.append("方案排序随参数反转，建议在反转区间加密采样。")
        elif any(d["low_pp"] <= 0 <= d["high_pp"] for d in done.values()):
            notes.append("移除单个场景后可能打平或反转，请复核关键场景。")
        if len(grid) < 3 or len(cases) < 10:
            notes.append("参数水平不足 3 个或场景不足 10 个，建议扩大样本。")
        return notes

    return list(jobs), run, evaluate, (f"A={left}，B={right}，每组 {len(cases)} 个配对场景。"
        "按参数比较命中数及 B−A 百分点差，区间为逐一移除单个场景后的范围。若各水平重新择优，请补做固定策略验证。")


def cached(path, key):
    if path.is_file() and path.stat().st_size < 65536:
        try:
            data = json.loads(path.read_text(encoding="utf8"))
            if data["key"] == key and digest(data["results"]) == data["checksum"]:
                return data["results"]
        except (KeyError, TypeError, ValueError):
            pass
    return {}


def fixed_policy(rows, options):
    """Freeze selected per-scenario strategies at the reference radius."""
    require(options == dict(defaults(list(rows[0])), mode="fixed-policy"),
            "固定策略补充目前支持迅猛龙完整仿真表")
    scenario = ("n","D_m","beta_deg")
    policy = ("alpha_deg","tau1_s","tau2_s","escape")
    require(set(policy)<=rows[0].keys(),"固定策略列不完整")
    selected, index = {}, {}
    for row in rows:
        if row["h_s"]!="0.01":
            continue
        case=tuple(row[k] for k in scenario)
        strategy=tuple(row[k] for k in policy)
        level=number(row["r_m"])
        key=(level,case,strategy)
        require(key not in index,"固定策略原始场景重复")
        index[key]=row
        if level==1 and row["best_escape"]==row["best_hunt"]=="1":
            require(case not in selected,"基准半径选择的策略重复")
            selected[case]=strategy
    levels=sorted({key[0] for key in index})
    require(levels==[.5,1,1.5] and len(selected)==80,"固定策略需要三个半径及 80 个基准方案场景")
    fixed=[]
    for level in levels:
        for case,strategy in selected.items():
            require((level,case,strategy) in index,"固定策略在其他半径缺少对应仿真")
            fixed.append(index[level,case,strategy])
    jobs, run, evaluate, detail=paired(fixed,dict(options,mode="paired",filters=""))
    return jobs,run,evaluate,detail.split("若各水平")[0]+(
        "在 r_m=1 m 选定每个初始场景的双方策略，固定 alpha_deg、tau1_s、tau2_s、escape，"
        "跨 0.5、1、1.5 m 直接匹配已有仿真（h_s=0.01 s）。基准策略按场景选择，仍非外部验证。")


def recompute(raw, report):
    require(digest(raw)==report["sha256"] and report["engine"]==ENGINE,"科研源表或算法版本不符")
    _, rows=table(raw)
    options=report["options"]
    algorithm={"forecast":forecast,"paired":paired,"fixed-policy":fixed_policy}[options["mode"]]
    jobs, run, evaluate, detail=algorithm(rows,options)
    results={}
    for job in jobs:
        results[job]=run(job,results)
    require(jobs==report["jobs"] and results==report["results"] and detail==report["detail"]
            and evaluate(results)==report["notes"],"科研复算与报告不一致")
    return results


def handle(board, q, body):
    require(re.fullmatch(r"q[1-9][0-9]{0,2}", q), "无效分题")
    action = body.get("action")
    require(action in ("sources", "inspect", "plan", "run"), "无效操作")
    files = board.files()
    result = f"results/{q}_results.csv"
    sources = sorted((s for s in files if s == result or s.startswith("inputs/") and s.lower().endswith(".csv")),
                     key=lambda s: (s != result, s))
    if action == "sources" or (not sources and action == "inspect"):
        return dict(sources=sources)
    source = body.get("source", sources[0] if sources else "")
    require(source in sources, "请选择当前小问的结果 CSV 或 inputs 中的 CSV")
    raw = snapshot(files[source])
    keys, rows = table(raw)
    if action == "inspect":
        return dict(sources=sources, source=source, columns=keys, options=defaults(keys), rows=len(rows))
    opts = body.get("options", defaults(keys))
    require(isinstance(opts, dict) and opts.get("mode") in ("paired", "forecast","fixed-policy"), "请选择实验类型")
    series = opts["mode"] == "forecast"
    fields = ("time", "target") if series else ("parameter", "variant", "outcome", "scenario", "filters")
    require(all(isinstance(opts.get(k), str) and len(opts[k]) <= 512 for k in fields), "实验设置不完整")
    options = {k: opts[k].strip() for k in fields}
    options["mode"] = opts["mode"]
    if series:
        require(options["time"] in keys and options["target"] in keys, "预测列不存在")
        options["repeats"] = opts.get("repeats", 3)
    algorithm = {"forecast":forecast,"paired":paired,"fixed-policy":fixed_policy}[options["mode"]]
    jobs, run, evaluate, detail = algorithm(rows, options)
    info = dict(engine=ENGINE, question=q, source=source, sha256=digest(raw), options=options)
    key = digest([ENGINE, q, source, info["sha256"], {k:v for k,v in options.items() if k != "repeats"}])
    path = board.path.parent / f"research-{q}.json"
    require(not path.is_symlink(), "无效缓存路径")
    previous = cached(path, key)
    missing = [j for j in jobs if j not in previous]
    budget = body.get("budget", 10)
    require(type(budget) is int and 0 <= budget <= 32, "新增实验预算应为 0–32")
    plan = dict(**info, detail=detail, jobs=jobs, new=len(missing), reused=len(jobs)-len(missing),
                budget=budget, modelCalls=0)
    plan["token"] = digest(plan)
    if action == "plan":
        return plan
    if body.get("token") != plan["token"]:
        raise HTTPException(409, "数据、配置或缓存已变化，请重新预览")
    require(len(missing) <= budget, "超出新增实验预算，请调整后重新预览")
    for job in missing:
        previous[job] = run(job, previous)
    selected = {j: previous[j] for j in jobs}
    notes = evaluate(selected)
    if board.files().get(source) != files[source] or snapshot(files[source]) != raw:
        raise HTTPException(409, "实验期间数据发生变化，请重新预览")
    if missing:
        room_io.atomic(path, encode(dict(key=key, results=previous, checksum=digest(previous))))
    return dict(**plan, results=selected, notes=notes)


def install(app, board):
    @app.post("/api/research/{q}")
    def research(q: str, body: dict):
        with board.lock:
            try:
                require(re.fullmatch(r"q[1-9][0-9]{0,2}", q), "无效分题")
                if body.get("action") in ("team-start","team-status","team-resume","team-supplement","team-recheck"):
                    import research_team
                    return research_team.action(board,q,body)
                if body.get("action")=="publish":
                    import research_artifacts
                    params=dict(body,action="plan",budget=0)
                    plan=handle(board,q,params)
                    require(plan["sha256"]==body.get("sha256"),"源数据已变化，请重新运行")
                    report=handle(board,q,dict(params,action="run",token=plan["token"]))
                    return research_artifacts.publish(board,q,report)
                return handle(board, q, body)
            except (UnicodeError, csv.Error):
                raise HTTPException(400, "请使用 UTF-8 编码的规范 CSV")
            except OSError:
                raise HTTPException(409, "无法读取数据或保存实验缓存，请检查文件权限")
            except ValueError as exc:
                raise HTTPException(409,str(exc)) from exc
            except subprocess.SubprocessError:
                raise HTTPException(409,"科研绘图失败，请检查本地求解环境")
