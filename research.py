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
GRID_ENGINE = "0.18.1-1"
CONTINUOUS = ("continuous", "monte-carlo")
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
    require(len(data) <= LIMIT, "数据文件上限为 4 MiB")
    return data


def table(data,source=""):
    if source.lower().endswith(".json"):
        from research_lab import records
        return records(data)
    separator="\t" if source.lower().endswith(".tsv") else ","
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=separator, strict=True)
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


def series_values(rows, options):
    t, y = options["time"], options["target"]
    require(t != y and len(rows) >= 40, "时间与目标列须不同，至少需要 40 行")
    try:
        times = [date.fromisoformat(r[t]).toordinal() for r in rows]
    except ValueError:
        times = [number(r[t]) for r in rows]
    step = times[1] - times[0]
    require(step > 0 and all(math.isclose(b-a, step, rel_tol=1e-7)
                            for a, b in zip(times, times[1:])), "时间须递增且等间隔，可用整数期号或 ISO 日期")
    return [number(r[y]) for r in rows]


def forecast(rows, options):
    values = series_values(rows,options)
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


def paired_grid(rows, options, *, binary):
    p, y, v = (options[k] for k in ("parameter", "outcome", "variant"))
    scenario = [k.strip() for k in options["scenario"].split(",")]
    fields = [p, y, v, *scenario]
    require(len(set(fields)) == len(fields) and set(fields) <= rows[0].keys(), "参数、结果、方案和场景须选不同的有效列")
    filters = parse_filters(options["filters"],rows[0])
    sweep=None
    if "program" in options:
        import research_code
        require(not binary and options["mode"] in CONTINUOUS,"自编指标仅支持连续配对实验")
        try:
            transform,columns=research_code.prepare(options["program"],rows[0].keys()-{v,y,*scenario,*filters})
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc
        sweep=options["program"].get("sweep")
        if sweep:
            require(options.get("labels",{}).get("parameter"),"模拟须标明扰动参数名称")
            # Check the original pairing independently before projecting a baseline.
            original={k:v for k,v in options.items() if k!="program"}
            observed,_,_,ids=paired_grid(rows,original,binary=False)
            require(sweep["baseline"] in {float(k.rsplit("=",1)[1]) for k in observed},"基准水平不存在")
            require(len(ids)*2*len(sweep["levels"])<=20000,"模拟实验超过 2 万行")
    if not binary:
        require(y not in filters,"不能用待分析的连续指标筛选样本")
    grid = {}
    variants = set()
    for row in rows:
        if any(row[k] != val for k, val in filters.items()):
            continue
        level, variant = number(row[p]), row[v]
        case = tuple(row[k] for k in scenario)
        value = number(row[y])
        if sweep and level!=sweep["baseline"]:
            continue
        require(variant and len(variant) <= 80 and all(case),"场景和方案不能为空")
        require(not binary or value in (0,1),"命中结果只允许 0 或 1")
        variants.add(variant)
        for z in (sweep["levels"] if sweep else [level]):
            cell = grid.setdefault(float(z), {}).setdefault(variant, {})
            require(case not in cell, "同一参数和方案下场景重复，请补充场景列或筛选条件")
            if "program" in options:
                try:
                    cell[case]=transform(value,{k:number(row[k]) for k in columns},z)
                except ValueError as exc:
                    raise HTTPException(400,str(exc)) from exc
            else:
                cell[case] = int(value) if binary else value
    require(len(variants) == 2 and 2 <= len(grid) <= 32, "筛选后须有两种方案和 2–32 个参数水平")
    left, right = sorted(variants)
    cases = next(iter(next(iter(grid.values())).values())).keys()
    require(len(cases) >= 2 and all(group.keys() == variants and all(d.keys() == cases for d in group.values())
                                    for group in grid.values()), "各水平两方案须覆盖相同的至少两个场景")
    parameter="z" if sweep else p
    jobs = {f"{parameter}={level!r}": grid[level] for level in sorted(grid)}
    return jobs,left,right,sorted(cases)


def validate_labels(values):
    fields={"parameter","parameterUnit","outcome","unit","a","b"}
    require(isinstance(values,dict) and set(values)<=fields,"图表标签字段不正确")
    for key,value in values.items():
        require(isinstance(value,str) and value.isprintable() and len(value)<=
                (12 if key in ("unit","parameterUnit") else 28) and
                not any(c in value for c in ("[[","]]","$","\\","[@")),"图表名称或单位过长或含特殊标记")
    labels={k:v.strip() for k,v in values.items() if v.strip()}
    require(not labels.get("a") or labels["a"]!=labels.get("b"),"两种方案须使用不同名称")
    return labels


def chart_labels(report,review=None):
    options=report["options"]
    left,_,rest=report["detail"].removeprefix("A=").partition("，B=")
    right=rest.partition("。按 ")[0]
    labels=dict(parameter=options["parameter"],parameterUnit="",outcome=options["outcome"],unit="",a=left,b=right)
    labels.update(validate_labels((review or {}).get("proposal",{}).get("labels",{})))
    labels.update(validate_labels(options.get("labels",{})))
    require(labels["a"]!=labels["b"],"图例名称重复，请分别填写两个方案名称")
    return labels


def continuous(rows, options):
    jobs,left,right,cases=paired_grid(rows,options,binary=False)
    n=len(cases)
    mc=options["mode"]=="monte-carlo"
    detail=(f"A={left}，B={right}。按 {options['parameter']} 分组，每组 {n} 个配对场景。"
            f"以 {options['outcome']} 的 B−A 配对均值差比较，保留原单位。正值仅表示 B 较大。")
    if "program" in options:
        program=options["program"]
        labels=validate_labels(options.get("labels",{}))
        require(labels.get("outcome"),"自编指标需要标注新指标名称")
        detail=(f"A={left}，B={right}。按 {options['parameter']} 分组，每组 {n} 个配对场景。"
                f"以自编指标 {labels['outcome']} 的 B−A 配对均值差比较。{program['method']} "
                f"通过 {len(program['tests'])} 个自测，代码指纹 {digest(program)[:12]}。")
        if "sweep" in program:
            detail=detail.replace(f"按 {options['parameter']} 分组",
                f"按 {labels['parameter']} 模拟分组（固定 {options['parameter']}={program['sweep']['baseline']}）")
    if mc:
        draws,seed=options["draws"],options["seed"]
        require(type(draws) is int and 200<=draws<=5000,"蒙特卡洛重复次数应为 200–5000")
        require(type(seed) is int and 0<=seed<=2147483647,"随机种子须为 0–2147483647 的整数")
        require(draws*n*len(jobs)<=3000000,"重采样超过 300 万个配对值，请减少重复次数或缩小实验范围")
        detail+=(f"使用种子 {seed} 对场景有放回重采样 {draws} 次，各水平同步抽取相同场景。"
                 "报告逐水平 95% 百分位区间（线性插值）及差值为正的重采样比例。")
    else:
        detail+="逐一移除一个完整场景，记录配对均值差范围。"

    def run(job, done):
        a,b=([jobs[job][variant][s] for s in cases] for variant in (left,right))
        diffs=[y-x for x,y in zip(a,b)]
        def without(value):
            i=diffs.index(value)
            return fmean(diffs[:i]+diffs[i+1:])
        cell=dict(count=n,mean_a=fmean(a),mean_b=fmean(b),delta=fmean(diffs),
                  loo_low=without(max(diffs)),loo_high=without(min(diffs)))
        if mc:
            # Reinitialise per level so sorting, partial cache hits and replay preserve pairing.
            rng=random.Random(seed)
            samples=sorted(fmean(rng.choices(diffs,k=n)) for _ in range(draws))
            def percentile(p):
                index=(draws-1)*p
                lo=int(index)
                return samples[lo]+(samples[lo+1]-samples[lo])*(index-lo)
            cell.update(ci_low=percentile(.025),ci_high=percentile(.975),
                        positive_fraction=sum(x>0 for x in samples)/draws)
        return cell

    def evaluate(done):
        deltas=[cell["delta"] for cell in done.values()]
        notes=[f"各水平 B−A 配对均值差为 {min(deltas):.6g} 至 {max(deltas):.6g}，单位与原指标相同。"]
        if min(deltas)<0<max(deltas):
            notes.append("方案排序随参数反转，请分别解释各水平。")
        if mc:
            notes.append("蒙特卡洛配对自助法假设场景独立且有代表性。区间逐水平计算，不保证同时覆盖。正差比例不代表方案胜出的概率。")
            if any(c["ci_low"]<=0<=c["ci_high"] for c in done.values()):
                notes.append("至少一个水平的 95% 区间包含零，方向尚不明确。")
            if any(c["ci_low"]==c["ci_high"] for c in done.values()):
                notes.append("存在零宽区间，请检查样本差异及场景多样性。")
        if n<10:
            notes.append("每组不足 10 个场景，仅作探索性比较，增加抽样次数不能替代新增场景。")
        notes.append("逐场景剔除范围仅表示样本敏感性，不是置信区间。")
        return notes
    return list(jobs),run,evaluate,detail


def rule_levels(plan,proposal):
    """Resolve inclusive ranges to actual measured levels, never interpolated points."""
    rules=proposal["rules"]
    require(isinstance(rules,list) and 1<=len(rules)<=32 and type(proposal.get("requireCI",False)) is bool,
            "请提供 1–32 条验收规则，requireCI 须为布尔值")
    levels={float(job.rsplit("=",1)[1]):job for job in plan["jobs"]}
    assigned={}
    for rule in rules:
        require(isinstance(rule,dict) and set(rule)=={"start","end","op","threshold"}
                and rule["op"] in (">","<") and all(type(rule[k]) in (int,float)
                and abs(rule[k])<=1e100 for k in ("start","end","threshold")),
                "验收规则须包含数值起点、终点、阈值及严格比较符号")
        start,end=rule["start"],rule["end"]
        require(start in levels and end in levels and start<=end,"验收区间端点必须是已观测水平且顺序正确")
        for level in levels:
            if start<=level<=end:
                require(level not in assigned,"验收规则不能重复覆盖同一参数水平")
                assigned[level]=rule
    expected={"higher":{">"},"lower":{"<"},"reversal":{"<",">"}}
    require({r["op"] for r in rules}==expected[proposal["claim"]] and
            all((r["threshold"]>=0 if r["op"]==">" else r["threshold"]<=0) for r in rules),
            "验收规则方向或阈值与 B−A 假设不符")
    return [(level,levels[level],assigned[level]) for level in sorted(assigned)]


def assess(report,proposal):
    """Test a predeclared direction without treating an approved review as a positive result."""
    if report["options"]["mode"]=="arena":
        from research_lab import verdict, TEST
        return verdict(report["results"][TEST],report["options"]["minGain"])
    if report["options"]["mode"] not in CONTINUOUS:
        return None
    claim=proposal.get("claim")
    labels={"higher":"全部水平 B 较大","lower":"全部水平 B 较小","reversal":"不同水平发生方向反转"}
    require(isinstance(claim,str) and claim in labels,"连续指标假设须指定 higher、lower 或 reversal")
    cells=list(report["results"].values())
    mc=report["options"]["mode"]=="monte-carlo"
    if "rules" in proposal:
        checks=[]
        pending=proposal.get("requireCI",False) and not mc
        for level,job,rule in rule_levels(report,proposal):
            c=report["results"][job]
            larger=rule["op"]==">"
            bounds=[c["delta"],c["loo_low" if larger else "loo_high"]]
            if mc:
                bounds.append(c["ci_low" if larger else "ci_high"])
            limiting=(min if larger else max)(bounds)
            threshold=rule["threshold"]
            passed=limiting>threshold if larger else limiting<threshold
            checks.append(dict(level=level,op=rule["op"],threshold=threshold,limiting=limiting,passed=passed))
        supported=not pending and all(row["passed"] for row in checks)
        status="pending" if pending else "passed" if supported else "failed"
        verdict={"pending":"尚需逐水平 95% 重采样区间。","passed":"满足预设判据。","failed":"未满足预设判据。"}
        scope="、".join((f"{r['start']:g}" if r["start"]==r["end"] else f"[{r['start']:g}, {r['end']:g}]")
                       +f" 时 B−A {r['op']} {r['threshold']:g}" for r in proposal["rules"])
        measures="均值差、删一范围和逐水平 95% 区间" if mc else "均值差和删一范围"
        return dict(claim=claim,checks=checks,status=status,supported=supported,
                    text=f"预设条件为参数取 {scope}。按{measures}核对，"
                         f"{sum(c['passed'] for c in checks)}/{len(checks)} 个指定水平符合当前条件。"+verdict[status])
    require("requireCI" not in proposal,"要求重采样区间时须同时提供规则")
    low,high=("ci_low","ci_high") if mc else ("loo_low","loo_high")
    positive=sum(c[low]>0 and c["delta"]>0 for c in cells)
    negative=sum(c[high]<0 and c["delta"]<0 for c in cells)
    supported={"higher":positive==len(cells),"lower":negative==len(cells),
               "reversal":positive>0 and negative>0}[claim]
    return dict(claim=claim,supported=supported,positive=positive,negative=negative,total=len(cells),
                text=f"预设方向「{labels[claim]}」按逐水平{'95% 重采样区间' if mc else '删一范围'}核对，"
                     f"严格为正 {positive} 组、严格为负 {negative} 组，共 {len(cells)} 组。"
                     +("满足方向判据。" if supported else "未满足方向判据。"))


def acceptance_rows(report, assessment):
    """Keep every measured level, including those excluded by the predeclared rules."""
    checks={c["level"]:c for c in assessment["checks"]}
    rows=[]
    for job in report["jobs"]:
        level=float(job.rsplit("=",1)[1])
        metrics=report["results"][job]
        check=checks.get(level)
        row=dict(level=level,metrics=metrics,status="observed")
        if check:
            direction="low" if check["op"]==">" else "high"
            keys=("delta","loo_"+direction,"ci_"+direction)
            status="pending" if assessment["status"]=="pending" else "passed" if check["passed"] else "failed"
            row.update(status=status,op=check["op"],threshold=check["threshold"],limiting=check["limiting"],
                       limitingMetrics=[k for k in keys if metrics.get(k)==check["limiting"]])
        rows.append(row)
    return rows


def paired(rows, options):
    jobs,left,right,cases=paired_grid(rows,options,binary=True)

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
        if len(jobs) < 3 or len(cases) < 10:
            notes.append("参数水平不足 3 个或场景不足 10 个，建议扩大样本。")
        return notes

    return list(jobs), run, evaluate, (f"A={left}，B={right}，每组 {len(cases)} 个配对场景。"
        "按参数比较命中数及 B−A 百分点差，区间为逐一移除单个场景后的范围。若各水平重新择优，请补做固定策略验证。")


def cached(path, key):
    for entry in cache_entries(path):
        if entry["key"] == key:
            return entry["results"]
    return {}


def cache_entries(path):
    if path.is_file() and path.stat().st_size < 512*1024:
        try:
            data = json.loads(path.read_text(encoding="utf8"))
            if not isinstance(data,dict):
                return []
            entries=data.get("entries",[data])
            if not isinstance(entries,list) or len(entries)>8:
                return []
            return [entry for entry in entries if isinstance(entry,dict)
                    and isinstance(entry.get("key"),str)
                    and isinstance(entry.get("results"),dict)
                    and digest(entry["results"])==entry.get("checksum")]
        except (KeyError, TypeError, ValueError):
            pass
    return []


def remember(path,key,results):
    entries=[entry for entry in cache_entries(path) if entry["key"]!=key]
    entries.append(dict(key=key,results=results,checksum=digest(results)))
    room_io.atomic(path,encode(dict(entries=entries[-8:])))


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


def parse_filters(value, columns):
    filters={}
    for pair in value.split(",") if value else []:
        key, sep, raw=pair.partition("=")
        key, raw=key.strip(),raw.strip()
        require(sep and raw and key in columns and key not in filters,
                "筛选格式为 列=值，多项用英文逗号分隔")
        filters[key]=raw
    return filters


def fixed_grid_rows(rows, options):
    """Freeze one declared policy per variant and scenario; match every other level."""
    p,y,v=(options[k] for k in ("parameter","outcome","variant"))
    scenario=[k.strip() for k in options["scenario"].split(",")]
    policy=[k.strip() for k in options["strategy"].split(",")]
    fields=[p,y,v,*scenario,*policy]
    columns=set(rows[0])
    require(len(set(fields))==len(fields) and set(fields)<=columns,
            "参数、结果、方案、场景和策略列须互不重复且真实存在")
    reference=number(options["reference"])
    filters=parse_filters(options["filters"],columns)
    selectors=parse_filters(options["selected"],columns)
    require(not {p,y}.intersection(filters) and not {p,y}.intersection(selectors)
            and all(filters[k]==selectors[k] for k in filters.keys() & selectors.keys()),
            "基准筛选条件不能包含扰动参数或结果，也不能与固定筛选矛盾")
    selected, index, cases_by_level={}, {}, {}
    for row in rows:
        if any(row[k]!=val for k,val in filters.items()):
            continue
        level=number(row[p])
        case=tuple(row[k] for k in [v,*scenario])
        strategy=tuple(row[k] for k in policy)
        require(all(case) and len(case[0])<=80 and any(strategy),"方案、场景和策略标识不能为空")
        key=(level,case,strategy)
        require(key not in index,"同参数、方案、场景和策略下存在重复记录")
        index[key]=row
        cases_by_level.setdefault(level,set()).add(case)
        if level==reference and all(row[k]==val for k,val in selectors.items()):
            require(case not in selected,"基准水平同一方案场景选出了多个策略，请完善选中筛选")
            selected[case]=strategy
    levels=sorted(cases_by_level)
    require(reference in cases_by_level and 2<=len(levels)<=32,"需要有效基准值和 2–32 个参数水平")
    require(set(selected)==cases_by_level[reference] and all(cases==set(selected) for cases in cases_by_level.values()),
            "基准选中策略须覆盖全部方案场景，各参数水平须包含相同方案场景")
    fixed=[]
    for level in levels:
        for case,strategy in selected.items():
            require((level,case,strategy) in index,"参数水平缺少固定策略的对应仿真")
            fixed.append(index[level,case,strategy])
    return fixed


def fixed_policy_grid(rows, options):
    p=options["parameter"]
    reference=number(options["reference"])
    policy=[k.strip() for k in options["strategy"].split(",")]
    fixed=fixed_grid_rows(rows,options)
    jobs,run,evaluate,detail=paired(fixed,dict(options,mode="paired",filters=""))
    return jobs,run,evaluate,detail.split("若各水平")[0]+(
        f"在 {p}={reference:g} 按基准选中条件逐方案场景冻结策略列 {', '.join(policy)}，"
        "跨各参数水平匹配完全相同的场景及策略。该检验仍基于当前样本，不能替代外部验证。")


def worst_case(rows, options):
    """Compare each variant's minimum hit rate across levels, with paired scenario deletion."""
    p,y,v=(options[k] for k in ("parameter","outcome","variant"))
    scenario=[k.strip() for k in options["scenario"].split(",")]
    matched=fixed_grid_rows(rows,options)
    grid={}
    for row in matched:
        case=tuple(row[k] for k in scenario)
        value=number(row[y])
        require(value in (0,1),"跨水平最坏情形要求二元结果")
        grid.setdefault(number(row[p]),{}).setdefault(row[v],{})[case]=int(value)
    variants=sorted(next(iter(grid.values())))
    require(len(variants)==2,"最坏情形比较须有两个方案")
    a,b=variants
    # The paired analysis also verifies this invariant, but this function is replayable alone.
    cases=set(next(iter(grid.values()))[a])
    require(len(cases)>=2 and all(cells.keys()==set(variants) and
            all(set(values)==cases and all(x in (0,1) for x in values.values()) for values in cells.values())
            for cells in grid.values()),"跨水平最坏情形要求完整配对二元结果")
    counts={level:{variant:sum(values.values()) for variant,values in cells.items()} for level,cells in grid.items()}
    minima={variant:min(cell[variant] for cell in counts.values()) for variant in variants}
    differences=[]
    for case in cases:
        lower={variant:min(counts[level][variant]-grid[level][variant][case] for level in grid)
               for variant in variants}
        differences.append(lower[b]-lower[a])
    n=len(cases)
    return dict(A_min=minima[a],B_min=minima[b],count=n,
                delta_pp=100*(minima[b]-minima[a])/n,
                synchronized_low_pp=100*min(differences)/(n-1),
                synchronized_high_pp=100*max(differences)/(n-1),
                positive_deletions=sum(d>0 for d in differences),
                zero_deletions=sum(d==0 for d in differences),
                negative_deletions=sum(d<0 for d in differences))


def algorithm_for(mode):
    if mode=="arena":
        from research_lab import arena
        return arena
    if mode in CONTINUOUS:
        return continuous
    return {"forecast":forecast,"paired":paired,"fixed-policy":fixed_policy,
            "fixed-policy-grid":fixed_policy_grid}[mode]


def engine_for(mode):
    if mode=="arena":
        return "arena-1"
    if mode in CONTINUOUS:
        return "continuous-1"
    return GRID_ENGINE if mode=="fixed-policy-grid" else ENGINE


def verify_reports(raw, q, report, prior=None):
    """Verify both stages against the same source before review, publication or replay."""
    for item in ([report, prior] if prior is not None else [report]):
        require(item["question"]==q and item["source"]==report["source"],
                "科研报告与当前小问或来源不一致")
        recompute(raw,item)


def next_options(original,review):
    suggestion=review.get("supplement")
    if suggestion is None:
        require("固定" in review["note"] and original["mode"]=="paired",
                         "评审意见没有可自动执行的结构化补充建议")
        # Legacy v0.18.0 raptor proposals retain their original interpretation.
        return dict(original,mode="fixed-policy")
    require(isinstance(suggestion,dict),"补充建议格式错误")
    kind=suggestion.get("kind")
    if kind=="bootstrap":
        draws=suggestion.get("draws")
        require(original["mode"] in CONTINUOUS and type(draws) is int and
                max(199,original.get("draws",0))<draws<=5000,
                "重采样须基于连续指标，增加至 200–5000 次并保持原种子")
        return dict(original,mode="monte-carlo",draws=draws,seed=original.get("seed",181))
    if kind=="more-noise":
        repeats=suggestion.get("repeats")
        require(original["mode"] in ("forecast","arena") and type(repeats) is int
                         and original["repeats"]<repeats<=20,"增加扰动须保持原预测设置并增加至最多 20 次")
        return dict(original,repeats=repeats)
    require(kind=="fixed-policy" and original["mode"]=="paired",
                     "补充类型与原实验不匹配")
    names=("strategy","reference","filters","selected")
    if type(suggestion.get("reference")) in (int,float):
        suggestion=dict(suggestion,reference=str(suggestion["reference"]))
    require(all(isinstance(suggestion.get(k),str) and len(suggestion[k])<=512 for k in names),
                     "固定策略补充缺少策略列、基准或筛选条件")
    # Before executing the plan its columns and values are validated against the CSV.
    # The split must retain exactly the original selection scope at the reference.
    def pairs(value):
        parsed=[p.partition("=") for p in value.split(",") if p.strip()]
        require(all(sep and k.strip() and v.strip() for k,sep,v in parsed),"筛选格式无效")
        return {(k.strip(),v.strip()) for k,_,v in parsed}
    require(pairs(original["filters"])==pairs(suggestion["filters"])|pairs(suggestion["selected"]),
                     "补充实验必须保留原有基准选择条件")
    return dict(original,mode="fixed-policy-grid",**{k:suggestion[k].strip() for k in names})


def verify_publication(raw,q,report,review):
    review=review or {}
    initial=review.get("initialReport")
    verify_reports(raw,q,report,initial)
    if "chart" in report:
        require(report["chart"]==chart_labels(report,review),"科研图例或单位与原始配置不一致")
    history=review.get("history",[])
    require(isinstance(history,list) and len(history)<=2,"科研补充历史异常")
    previous=initial
    decision=review.get("initialReview")
    def verify_claim(item,verdict):
        if item["options"]["mode"]=="arena":
            proposal=review.get("proposal") or {}
            require(proposal==verdict.get("proposal") and
                    proposal.get("candidates")==item["options"]["candidates"] and
                    proposal.get("minGain")==item["options"]["minGain"] and
                    assess(item,proposal)==verdict.get("assessment"),"预测方案、降幅或验收记录不一致")
        if item["options"]["mode"] in CONTINUOUS:
            require(item["options"].get("program")==review["proposal"].get("program"),
                    "自编指标与预设实验不一致")
            require(verdict.get("proposal")==review.get("proposal") and
                    assess(item,review["proposal"])==verdict.get("assessment"),
                    "方向判据或预设假设与实测记录不一致")
    if initial and decision:
        verify_claim(initial,decision)
    for item in history:
        prior=item["report"]
        require(previous and decision and decision["decision"]=="补充" and
                prior["options"]==next_options(previous["options"],decision),"科研补充历史与原建议不一致")
        verify_reports(raw,q,prior)
        require(prior["source"]==report["source"],"科研补充历史来源不一致")
        previous,decision=prior,item["review"]
        verify_claim(previous,decision)
    if decision:
        require(previous and decision["decision"]=="补充" and
                report["options"]==next_options(previous["options"],decision),"复评与补充设置不一致")
    if review:
        verify_claim(report,review)


def recompute(raw, report):
    require(digest(raw)==report["sha256"] and report["engine"]==engine_for(report["options"]["mode"]),
            "科研源表或算法版本不符")
    keys, rows=table(raw,report["source"])
    options=report["options"]
    rows,prep=prepare_rows(keys,rows,options)
    require(report.get("preparation")==prep,"数据清洗记录与原始表不一致")
    algorithm=algorithm_for(options["mode"])
    jobs, run, evaluate, detail=algorithm(rows,options)
    results={}
    for job in jobs:
        results[job]=run(job,results)
    require(jobs==report["jobs"] and results==report["results"] and detail==report["detail"]
            and evaluate(results)==report["notes"],"科研复算与报告不一致")
    if "diagnostics" in report:
        from research_diagnostics import assess as diagnose
        require(options["mode"]=="arena" and report["diagnostics"]==diagnose(rows,options,results),
                "留出稳定性诊断与复算不一致")
    if "worst_case" in report:
        require(options["mode"]=="fixed-policy-grid" and worst_case(rows,options)==report["worst_case"],
                "跨水平最坏情形复算与报告不一致")
    return results


def prepare_rows(keys,rows,options):
    if "clean" not in options:
        return rows,None
    from research_lab import clean
    cleaned=clean(keys,rows,options["clean"])
    return cleaned,dict(before=len(rows),after=len(cleaned),sha256=digest(cleaned))


def handle(board, q, body):
    require(re.fullmatch(r"q[1-9][0-9]{0,2}", q), "无效分题")
    action = body.get("action")
    require(action in ("sources", "inspect", "profile", "plan", "run"), "无效操作")
    files = board.files()
    result = f"results/{q}_results.csv"
    sources = sorted((s for s in files if s == result or s.startswith("inputs/") and s.lower().endswith((".csv",".tsv",".json",".xlsx"))),
                     key=lambda s: (s != result, not s.lower().endswith(".csv"), s))
    if action == "sources" or (not sources and action == "inspect"):
        return dict(sources=sources)
    source = body.get("source", sources[0] if sources else "")
    require(source in sources, "请选择当前小问的结果表或 inputs 中的 CSV、TSV、JSON")
    raw = snapshot(files[source])
    require(not source.lower().endswith(".xlsx"),"请先选择 Excel 工作表并生成快照")
    keys, rows = table(raw,source)
    if action=="profile":
        from research_lab import profile
        recipe=body.get("clean",{})
        cleaned,prep=prepare_rows(keys,rows,dict(clean=recipe))
        return dict(source=source,sha256=digest(raw),clean=recipe,preparation=prep,
                    **profile(keys,cleaned))
    if action == "inspect":
        inspected=dict(sources=sources, source=source, columns=keys, options=defaults(keys), rows=len(rows))
        if {"r_m","n","hit","D_m","beta_deg","alpha_deg","tau1_s","tau2_s","escape","best_hunt","best_escape","h_s"}<=set(keys):
            inspected["fixedOptions"]=dict(inspected["options"],mode="fixed-policy-grid",
                                          strategy="alpha_deg,tau1_s,tau2_s,escape",reference="1",
                                          filters="h_s=0.01",selected="best_hunt=1,best_escape=1")
        return inspected
    opts = body.get("options", defaults(keys))
    require(isinstance(opts, dict) and opts.get("mode") in ("paired", "forecast","arena","fixed-policy","fixed-policy-grid",*CONTINUOUS), "请选择实验类型")
    series = opts["mode"] in ("forecast","arena")
    fields = ("time", "target") if series else ("parameter", "variant", "outcome", "scenario", "filters")
    if opts["mode"]=="fixed-policy-grid":
        fields+=("strategy","reference","selected")
    require(all(isinstance(opts.get(k), str) and len(opts[k]) <= 512 for k in fields), "实验设置不完整")
    options = {k: opts[k].strip() for k in fields}
    options["mode"] = opts["mode"]
    if "clean" in opts:
        options["clean"]=opts["clean"]
    rows,prep=prepare_rows(keys,rows,options)
    if options["mode"]=="arena":
        from research_lab import DEFAULT,training_signal
        candidates=opts.get("candidates")
        if "candidates" not in opts:
            candidates=DEFAULT
            if opts.get("time") in keys and opts.get("target") in keys:
                signal=training_signal(series_values(rows,options))
                if signal["lagMAE"]<.9*signal["naiveMAE"]:
                    candidates=[dict(kind="lag",window=signal["lag"]),*DEFAULT[1:]]
        options.update(candidates=candidates,minGain=opts.get("minGain",0))
    if options["mode"] in CONTINUOUS and "labels" in opts:
        options["labels"]=validate_labels(opts["labels"])
    if "program" in opts:
        require(options["mode"] in CONTINUOUS,"仅连续指标支持自编实验")
        options["program"]=opts["program"]
    if options["mode"]=="monte-carlo":
        options.update(draws=opts.get("draws",1000),seed=opts.get("seed",181))
    if series:
        require(options["time"] in keys and options["target"] in keys, "预测列不存在")
        options["repeats"] = opts.get("repeats", 3)
    algorithm = algorithm_for(options["mode"])
    jobs, run, evaluate, detail = algorithm(rows, options)
    engine=engine_for(options["mode"])
    info = dict(engine=engine, question=q, source=source, sha256=digest(raw), options=options)
    if prep:
        info["preparation"]=prep
    key = digest([engine, q, source, info["sha256"], {k:v for k,v in options.items() if k != "repeats"}])
    path = board.path.parent / f"research-{q}.json"
    require(not path.is_symlink(), "无效缓存路径")
    previous = cached(path, key)
    missing = [j for j in jobs if j not in previous]
    budget = body.get("budget", 10)
    require(type(budget) is int and 0 <= budget <= 32, "新增实验预算应为 0–32")
    plan = dict(**info, detail=detail, jobs=jobs, new=len(missing), reused=len(jobs)-len(missing),
                budget=budget, modelCalls=0)
    if options["mode"] in CONTINUOUS:
        chart_labels(plan)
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
        remember(path,key,previous)
    report=dict(**plan, results=selected, notes=notes)
    if options["mode"]=="arena":
        from research_diagnostics import assess as diagnose
        report["diagnostics"]=diagnose(rows,options,selected)
    if options["mode"]=="fixed-policy-grid":
        report["worst_case"]=worst_case(rows,options)
    return report


def install(app, board):
    @app.post("/api/research/{q}")
    def research(q: str, body: dict):
        with board.lock:
            try:
                require(re.fullmatch(r"q[1-9][0-9]{0,2}", q), "无效分题")
                if body.get("action")=="external-replay":
                    import research_external_replay
                    return research_external_replay.replay(board,q,body)
                if body.get("action") in ("external-preview","external-register","external-status"):
                    import research_external
                    return research_external.handle(board,q,body)
                if body.get("action") in ("sheets","sheet-preview","sheet-import"):
                    import research_excel
                    return research_excel.handle(board,body)
                if body.get("action") in ("history","history-open","history-compare","history-pin",
                                          "history-unpin","history-select"):
                    import research_history
                    return research_history.handle(board,q,body)
                if body.get("action")=="team-audit":
                    import research_team
                    return research_team.audit(board,q,body)
                if body.get("action") in ("team-start","team-status","team-resume","team-supplement-plan","team-supplement","team-recheck","team-manual"):
                    import research_team
                    return research_team.action(board,q,body)
                if body.get("action")=="publish":
                    import research_artifacts
                    params=dict(body,action="plan",budget=0)
                    plan=handle(board,q,params)
                    require(plan["sha256"]==body.get("sha256"),"源数据已变化，请重新运行")
                    report=handle(board,q,dict(params,action="run",token=plan["token"]))
                    result=research_artifacts.publish(board,q,report)
                    if research_artifacts.current(board,q)!=result:
                        return dict(result,archived=True)
                    return result
                result=handle(board,q,body)
                if body.get("action")=="plan" and board.engine:
                    result["remainingTurns"]=board.engine.usage()["remaining"]
                return result
            except (UnicodeError, csv.Error):
                raise HTTPException(400, "请使用 UTF-8 编码的规范 CSV")
            except OSError:
                raise HTTPException(409, "无法读取数据或保存实验缓存，请检查文件权限")
            except ValueError as exc:
                raise HTTPException(409,str(exc)) from exc
            except subprocess.SubprocessError:
                raise HTTPException(409,"科研绘图失败，请检查本地求解环境")
