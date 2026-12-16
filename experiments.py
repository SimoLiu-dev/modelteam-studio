"""Paired modeling experiments. Only the local CLI executes trusted project scripts."""
import argparse
import contextlib
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid

import solver
import room_io

FAMILIES = {
    "regression": ("数值回归", "mean ols ridge", "mae", "min",
                   "用训练集均值衡量模型是否有用。线性回归便于解释，相关特征多时加岭回归。只在训练折拟合标准化和正则强度。"),
    "forecast": ("时间预测", "last moving trend", "mae", "min",
                 "末值作基线，移动均值平滑噪声，趋势模型检验持续变化。按时间滚动验证，统一预测步长，禁用未来信息。"),
    "classification": ("类别判别", "majority logistic tree", "macro_f1", "max",
                       "多数类作基线。逻辑回归用于线性边界，浅树处理交互。使用分层验证，重复个体按组隔离，逐类检查召回率。"),
    "optimization": ("约束优化", "greedy local anneal", "cost", "min",
                     "贪心作可行基线，局部搜索改善邻域，模拟退火探索局部最优以外的解。统一评估预算，先核可行性，再比目标值。"),
    "clustering": ("聚类分群", "kmeans ward mixture", "silhouette", "max",
                   "比较质心、层次和混合分布假设。统一缩放、距离和候选簇数，另核小簇与重抽样稳定性，轮廓系数不能替代业务解释。"),
    "evaluation": ("综合评价", "equal_weight topsis", "rank_stability", "max",
                   "先统一指标方向和尺度。以等权加总为基线，与理想解距离法对照，扰动权重检查排序稳定性。"),
    "mechanism": ("机理分析", "simplified dynamic", "residual", "min",
                  "先列守恒关系、初值和边界，再比较简化模型与动态方程。用解析极限或独立观测验证。"),
    "custom": ("自定义实验", "baseline candidate", "loss", "min",
               "明确简明基线、样本键、约束与评价口径。只对同一问题、同一预算下的可比数值排名。"),
}
RULES = [
    ("optimization", r"最优化|最小化成本|最大化|规划|调度|路径|背包|选址|排程|分配|优化|可行解"),
    ("clustering", r"聚类|分群|分簇|无监督"),
    ("evaluation", r"综合评价|综合评分|综合排名|层次分析法|熵权|topsis|评价指标体系"),
    ("mechanism", r"机理分析|微分方程|守恒定律|动力学|扩散方程|传热"),
    ("classification", r"分类|判别|阳性|违约|类别|召回率|准确率|f1\b"),
    ("forecast", r"时间序列|未来|趋势|下一?(?:个)?[天周月年]|时序|滚动|forecast"),
    ("regression", r"回归|预测|估计|拟合|误差|mae|rmse|regress"),
]
NAME = r"[a-z][a-z0-9_]{0,19}"


def recommend(goal, profiles):
    fields = [col for profile in profiles.values() for col in profile["columns"]]
    temporal = any(re.search(r"日期|时间|年月|^(date|timestamp|time|year|month|day)$",c["name"],re.I) for c in fields)
    family = next((k for k,pattern in RULES if re.search(pattern,goal,re.I)), "custom")
    if temporal and family=="regression" and "预测" in goal:
        family = "forecast"
    hints = []
    if temporal:
        hints.append("检测到时间字段，确认是否应按时间切分。")
    if any(c["missing"] or c["nonfinite"] for c in fields):
        hints.append("抽样发现空白或非有限值，请先区分缺测与合法空项。")
    if not goal.strip() or family=="custom":
        hints.append("任务类型不明确，请手选并补充目标变量与评估规则。")
    return dict(family=family,hints=hints,options=FAMILIES)


def validate(plan):
    if not isinstance(plan,dict) or set(plan)!={"family","methods","metric","direction","repeats","chart"}:
        raise ValueError("实验配置不完整")
    names = plan["methods"]
    if (not isinstance(names,list) or not 2<=len(names)<=6 or
            any(not isinstance(n,str) or not re.fullmatch(NAME,n) for n in names)
            or len(set(names)) != len(names)):
        raise ValueError("请输入 2–6 个不同方案，使用小写字母开头的英文、数字或下划线，最多 20 字符")
    if not isinstance(plan["metric"],str) or not re.fullmatch(NAME,plan["metric"]):
        raise ValueError("主指标须以小写字母开头，限英文小写、数字、下划线，最多 20 字符")
    if (not isinstance(plan["family"],str) or plan["family"] not in FAMILIES or
            plan["direction"] not in ("min","max") or type(plan["chart"]) is not bool or
            type(plan["repeats"]) is not int or not 2<=plan["repeats"]<=10):
        raise ValueError("请指定问题类型、指标方向和 2–10 次重复")
    return plan


def identity(task,plan):
    return hashlib.sha256(json.dumps([task,plan],sort_keys=True).encode()).hexdigest()[:20]


def scripts(q,plan):
    return [f"src/{q}_algo_{m}.py" for m in plan["methods"]] + [f"src/{q}_score.py"]


def arguments(q,config):
    p = config["experiment"]
    parts = [q,"--family",p["family"],"--methods",*p["methods"],"--metric",p["metric"],
             "--direction",p["direction"],"--repeats",str(p["repeats"]),"--seed",str(config["seed"]),
             "--timeout",str(config["timeout"])]
    for name in config["inputs"]:
        parts.extend(["--input",name])
    if p["chart"]:
        parts.append("--chart")
    return parts


def quote(args):
    return " ".join("'"+a.replace("'","''")+"'" for a in args)


def key_digest(path, expected_rows, pooled=None):
    with path.open(encoding="utf-8-sig",newline="") as f:
        rows=csv.reader(f,strict=True)
        header=next(rows)
        ids=set()
        for row in rows:
            if not row or not row[0].strip() or row[0] in ids:
                raise ValueError("结果首列必须是非空、唯一的样本键")
            ids.add(row[0])
    if type(expected_rows) is not int or not ids or len(ids)!=expected_rows:
        raise ValueError("样本键数量与结果行数不符")
    if pooled is not None:
        pooled.update(hashlib.sha256(key.encode()).digest() for key in ids)
    return hashlib.sha256(json.dumps([header,sorted(ids)]).encode()).hexdigest()


def summarize(plan, seed, trials):
    """Recompute paired statistics. Never rank a partial or unpaired matrix."""
    names = plan["methods"]
    seeds = [(seed+i) % 2**32 for i in range(plan["repeats"])]
    grid = {(m,s) for m in names for s in seeds}
    by_key = {(t["method"],t["seed"]):t for t in trials}
    if set(by_key)!=grid or len(trials)!=len(grid):
        raise ValueError("实验轮次不完整或重复")
    if len({t["unit"] for t in trials}) != 1:
        raise ValueError("指标单位不一致，拒绝排名")
    for t in trials:
        solver.validate_metrics({plan["metric"]:{"value":t["value"],"unit":t["unit"]}})
        if type(t["seconds"]) not in (int,float) or not math.isfinite(t["seconds"]) or t["seconds"]<0:
            raise ValueError("耗时记录无效")
        if (not re.fullmatch("[a-f0-9]{64}",t["keys"]) or not re.fullmatch("[a-f0-9]{64}",t["sha256"])
                or t["sha256"]!=t["replay"] or t.get("rescored")!=t["value"]):
            raise ValueError("缺少一致的复跑或样本证据")
    for s in seeds:
        if len({by_key[m,s]["keys"] for m in names}) != 1:
            raise ValueError("同一种子的样本键或表头不一致，拒绝排名")
    sign = 1 if plan["direction"]=="max" else -1
    scores = []
    for m in names:
        batch = [by_key[m,s] for s in seeds]
        values = [item["value"] for item in batch]
        gains = [sign*(by_key[m,s]["value"]-by_key[names[0],s]["value"]) for s in seeds]
        scores.append(dict(method=m,mean=statistics.mean(values),sd=statistics.stdev(values),
            worst=min(values) if sign==1 else max(values),gain=statistics.mean(gains),
            wins=sum(g>0 for g in gains),ties=gains.count(0),seconds=statistics.median(t["seconds"] for t in batch)))
    if not all(math.isfinite(v) for r in scores for k,v in r.items() if k!="method"):
        raise ValueError("统计量超出数值范围")
    scores.sort(key=lambda r:-sign*r["mean"])
    for i,r in enumerate(scores):
        r["rank"] = scores[i-1]["rank"] if i and r["mean"]==scores[i-1]["mean"] else i+1
        r["pareto"] = not any(sign*other["mean"]>=sign*r["mean"] and other["seconds"]<=r["seconds"]
            and (other["mean"]!=r["mean"] or other["seconds"]!=r["seconds"]) for other in scores)
    return scores


def table_bytes(rows):
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def result_files(q,plan):
    files=[f"results/{q}_comparison.csv",f"results/{q}_trials.csv",f"results/{q}_comparison.md"]
    if plan["chart"]:
        files.extend(f"figures/compare_{q}{s}" for s in (".svg",".pdf",".png","_grayscale.png","_preview.png"))
    return files


def pooled_keys(plan,trials,paths,q,verify=False):
    baseline=plan["methods"][0]
    total=sum(t["rows"] for t in trials if t["method"]==baseline)
    pooled=set() if total<=250000 else None
    for t in trials:
        collect=pooled if t["method"]==baseline else None
        if verify or collect is not None:
            path=paths[output_name(q,t["method"],t["seed"])]
            if key_digest(path,t["rows"],collect)!=t["keys"]:
                raise ValueError("样本键与记录不一致")
    return dict(total=total,unique=len(pooled) if pooled is not None else None)


def repeat_evidence(plan,trials,coverage=None):
    key_sets=len({t["keys"] for t in trials})
    outputs={m:len({t["sha256"] for t in trials if t["method"]==m}) for m in plan["methods"]}
    n=plan["repeats"]
    note=f"{n} 组实验中，样本键与表头的组合有 {key_sets} 种。"
    if coverage is not None:
        total,unique=coverage["total"],coverage["unique"]
        if unique is None:
            note+="每个方案累计超过 25 万条记录，未统计跨轮重叠。"
        else:
            if type(unique) is not int or not 0<unique<=total:
                raise ValueError("跨轮样本计数异常")
            note+=f"每个方案累计 {total} 条记录，跨轮去重后有 {unique} 个样本键。"
            if total>unique:
                note+="存在跨轮重叠，请核实键是否为全局标识。"
    if key_sets<n:
        note+="部分轮次重复使用相同的键与表头。"
    repeated=[f"{m}（{count}/{n}）" for m,count in outputs.items() if count<n]
    if repeated:
        note+="存在字节完全相同的结果文件，去重后文件数/轮数为 "+"、".join(repeated)+"。"
    note+="仅凭这些指纹无法判定样本独立性。"
    return dict(key_sets=key_sets,outputs=outputs,coverage=coverage,note=note)


def report(q,plan,seed,unit,rows,evidence=None):
    baseline=plan["methods"][0]
    count=plan["repeats"]
    direction="越大越好" if plan["direction"]=="max" else "越小越好"
    best="、".join(r["method"] for r in rows if r["rank"]==1)
    frontier="、".join(r["method"] for r in rows if r["pareto"])
    lines=[f"# {q} · {FAMILIES[plan['family']][0]}方案对比","",
        f"按 {count} 组配对实验的 {plan['metric']} 均值排名，{best} 居首。主指标单位为 {unit}，{direction}。"
        f"基线为 {baseline}，起始种子为 {seed}。","",
        "| 名次 | 方案 | 均值 | 样本标准差 | 最差值 | 对基线提升量 | 胜 / 平 / 负 | 耗时中位数（秒） |",
        "|---:|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        wins,ties=row["wins"],row["ties"]
        record="—" if row["method"]==baseline else f"{wins} / {ties} / {count-wins-ties}"
        lines.append(f"| {row['rank']} | {row['method']} | {row['mean']:.7g} | {row['sd']:.5g} | {row['worst']:.7g} | "
                     f"{row['gain']:+.5g} | {record} | {row['seconds']:.5g} |")
    lines.extend(["","## 如何解读","",
        f"- 同时考虑平均表现与耗时，本次没有被其他方案同时超越的方案为 {frontier}。"
        "耗时包含进程启动和读取输入，排除小样本、核验和复跑。短任务的排序容易受本机负载影响。",
        "- 提升量按原指标单位计算，正值表示优于基线。胜平负逐个种子与基线比较，等值并列。",
        "- 各方案共用评分脚本。每组核对样本键、独立复跑结果和第二次评分。请另查训练集泄漏、可行性与计算预算。",
        "- 重复组可能共享样本，波动范围不等于置信区间。排名仅对本次配置成立，不能据此推断统计显著性。",
        "",f"逐次记录见 {q}_trials.csv，复现参数、运行环境与文件指纹见 {q}_experiment.json。"])
    if evidence:
        lines.extend(["","## 重复运行核查","",evidence["note"]])
    if plan["chart"]:
        lines.extend(["",f"![主指标和耗时](../figures/compare_{q}.png)"])
    return ("\n".join(lines)+"\n").encode("utf8")


def inspect(board,q,paths,tag=None,after=0,force=False):
    name=f"results/{q}_experiment.json"
    def invalid(reason):
        return dict(ok=False,reason=reason,files=[])
    if name not in paths:
        return invalid("暂无实验记录")
    try:
        if paths[name].stat().st_size>512000:
            raise ValueError
        data=json.loads(paths[name].read_text("utf8"))
        if data["question"]!=q or not after<=data["started"]<=time.time()+2:
            return invalid("记录早于本轮对比，请重新运行")
        p=validate(data["plan"])
        if tag and data["id"]!=tag:
            return invalid("已有实验与当前输入、参数或方案不一致")
        if data["status"]!="ok":
            finished=len(data["trials"])
            total=len(p["methods"])*p["repeats"]
            label="执行中" if data["status"]=="running" else "失败"
            diag=solver.diagnostic_text(data.get("diagnostic"))
            return dict(invalid(f"{label} · 已完成 {finished}/{total} · "+str(data.get("step",""))[:100]+" "+diag),
                        running=data["status"]=="running",completed=finished,total=total,id=data["id"])
        inputs=data["inputs"]
        if (type(data["seed"]) is not int or not 0<=data["seed"]<2**32 or
                type(data["timeout"]) is not int or not 1<=data["timeout"]<=7200 or not isinstance(inputs,list)):
            raise ValueError
        if not all(isinstance(k,str) and k.startswith("inputs/") for k in inputs):
            raise ValueError
        expected=set(scripts(q,p)+inputs+result_files(q,p))
        trials=data["trials"]
        scores=summarize(p,data["seed"],trials)
        for t in trials:
            trial_key=output_name(q,t["method"],t["seed"])
            if data["hashes"][trial_key]!=t["sha256"]:
                raise ValueError
            expected.add(trial_key)
        if expected!=set(data["hashes"]):
            raise ValueError
        base=solver.task_id(q,inputs,data["seed"],data["timeout"],data["hashes"])
        if identity(base,p)!=data["id"]:
            raise ValueError
        for k,sha in data["hashes"].items():
            if k not in paths or board.digest(paths[k],force)!=sha:
                return invalid("实验后文件变动或缺失 · "+k)
        version=data.get("report_version",1)
        if version not in (1,2,3):
            raise ValueError
        coverage=data["coverage"] if version==3 else None
        if force:
            observed=pooled_keys(p,trials,paths,q,verify=True)
            if version==3 and observed!=coverage:
                raise ValueError
        evidence=repeat_evidence(p,trials,coverage)
        markdown=report(q,p,data["seed"],trials[0]["unit"],scores,evidence if version>=2 else None)
        for k,blob in zip(result_files(q,p)[:3],(table_bytes(scores),table_bytes(trials),markdown)):
            if hashlib.sha256(blob).hexdigest()!=data["hashes"][k]:
                raise ValueError
        return dict(ok=True,reason="全部方案复跑、复评一致，样本键和单位已核对。"+evidence["note"],
                    repeat_evidence=evidence,files=sorted(expected|{name}),
                    receipt_hash=board.digest(paths[name],force),
                    scores=scores,unit=trials[0]["unit"],plan=p,seed=data["seed"],id=data["id"])
    except (KeyError,IndexError,ValueError,TypeError,OSError,OverflowError,AttributeError,csv.Error,StopIteration):
        return invalid("实验记录不完整或统计量与明细不符，请重跑")


def output_name(q,method,seed):
    return f"results/{q}_trial_{method}_{seed}.csv"


def rescore(work,q,args,seed,run,record):
    """Check the scorer itself for randomness or accidental reliance on solver side files."""
    with tempfile.TemporaryDirectory(dir=work) as folder:
        clean=Path(folder)
        for sub in ("src","inputs","results"):
            (clean/sub).mkdir()
        script=f"src/{q}_check.py"
        names=[*args.input,script,f"results/{q}_results.csv"]
        for name in names:
            shutil.copyfile(solver.checked_file(work,name),clean/name)
        env=solver.child_env(clean,seed)
        cmd=[sys.executable,"-B","-X","utf8",script]
        solver.run_step(cmd,record,cwd=clean,env=env,timeout=args.timeout,stdin=subprocess.DEVNULL).check_returncode()
        metrics=solver.checked_file(clean,f"results/{q}_metrics.json")
        if metrics.stat().st_size>16000:
            raise ValueError("复评分数文件过大")
        again=solver.validate_metrics(json.loads(metrics.read_text("utf-8-sig")))
        if again!=run["metrics"] or any(solver.digest(solver.checked_file(clean,k))!=run["hashes"][k] for k in names):
            raise ValueError("评分复跑不一致，检查随机源和评分脚本")
        return again[args.metric]["value"]


def trial(root,stage,q,method,seed,args,record):
    with tempfile.TemporaryDirectory(dir=stage) as folder:
        work=Path(folder)
        for sub in ["inputs","src","results"]:
            (work/sub).mkdir()
        mapping={f"src/{q}_solve.py":f"src/{q}_algo_{method}.py",f"src/{q}_check.py":f"src/{q}_score.py"}
        for name in args.input:
            mapping[name]=name
        for target,source in mapping.items():
            shutil.copyfile(solver.checked_file(root,source),work/target)
            if solver.digest(work/target)!=record["hashes"][source]:
                raise ValueError("实验期间输入、算法或评分器发生变化")
        receipt=work/f"results/{q}_run.json"
        try:
            with contextlib.chdir(work):
                solver.execute(argparse.Namespace(question=q,input=args.input,seed=seed,timeout=args.timeout))
        except Exception:
            if receipt.is_file():
                failed=json.loads(receipt.read_text("utf8"))
                record["step"]+=" · "+failed["phase"]
                record["diagnostic"]=failed.get("diagnostic")
            raise
        run=json.loads(receipt.read_text("utf8"))
        if args.metric not in run.get("metrics",{}):
            raise ValueError("评分器未写入指定主指标")
        metric=run["metrics"][args.metric]
        record["step"]+=" · 复评"
        rescored=rescore(work,q,args,seed,run,record)
        if not record.get("runtime"):
            record["runtime"]=json.loads((work/f"results/{q}_manifest.json").read_text("utf8"))["runtime"]
        path=stage/output_name(q,method,seed)
        shutil.copyfile(work/f"results/{q}_results.csv",path)
        sha=solver.digest(path)
        if sha!=run["replay"]["sha256"]:
            raise ValueError("独立复跑结果不一致")
        return dict(method=method,seed=seed,value=metric["value"],unit=metric["unit"],
                    seconds=run["steps"][1]["seconds"],rows=run["rows"],keys=key_digest(path,run["rows"]),
                    sha256=sha,replay=run["replay"]["sha256"],rescored=rescored)


def run(args):
    root=Path.cwd().resolve()
    q=args.question
    p=validate({k:getattr(args,k) for k in ("family","methods","metric","direction","repeats","chart")})
    if not re.fullmatch(r"q[1-9][0-9]{0,2}",q) or not 0<=args.seed<2**32 or not 1<=args.timeout<=7200:
        raise ValueError("题号、种子或超时不合法")
    if len(set(args.input))!=len(args.input) or any(not re.fullmatch(r"inputs/[^./~\\:@\x00-\x1f][^/\\:@\x00-\x1f]*",k) for k in args.input):
        raise ValueError("只接受 inputs/ 第一层文件")
    for sub in ["src","results"]+(["figures"] if p["chart"] else []):
        if not (root/sub).is_dir() or (root/sub).resolve()!=root/sub:
            raise ValueError("缺少本地目录 "+sub)
    receipt=root/f"results/{q}_experiment.json"
    hashes={k:solver.digest(solver.checked_file(root,k)) for k in args.input}
    tag=identity(solver.task_id(q,args.input,args.seed,args.timeout,hashes),p)
    trials=[]
    record=dict(question=q,id=tag,plan=p,inputs=args.input,seed=args.seed,timeout=args.timeout,hashes=hashes,
                started=time.time(),status="running",trials=trials,step="准备",report_version=3,
                arguments=arguments(q,dict(experiment=p,inputs=args.input,seed=args.seed,timeout=args.timeout)))
    solver.atomic(receipt,record)
    try:
        for name in scripts(q,p):
            record["step"]="检查 "+name
            hashes[name]=solver.digest(solver.checked_file(root,name))
        with tempfile.TemporaryDirectory(dir=root,prefix=".bench-") as folder:
            stage=Path(folder)
            (stage/"results").mkdir()
            (stage/"figures").mkdir()
            for i in range(p["repeats"]):
                seed=(args.seed+i)%2**32
                offset=i%len(p["methods"])
                for method in p["methods"][offset:]+p["methods"][:offset]:
                    record["step"]=f"{method} · 种子 {seed}"
                    solver.atomic(receipt,record)
                    current=trial(root,stage,q,method,seed,args,record)
                    if trials and current["unit"]!=trials[0]["unit"]:
                        raise ValueError("指标单位不一致，拒绝排名")
                    if trials and trials[-1]["seed"]==seed and current["keys"]!=trials[-1]["keys"]:
                        raise ValueError("同一种子的样本键或表头不一致，拒绝排名")
                    trials.append(current)
            record["step"]="汇总"
            scores=summarize(p,args.seed,trials)
            outputs=result_files(q,p)
            for k,rows in zip(outputs[:2],(scores,trials)):
                (stage/k).write_bytes(table_bytes(rows))
            staged={k:stage/k for k in (output_name(q,t["method"],t["seed"]) for t in trials)}
            record["coverage"]=pooled_keys(p,trials,staged,q)
            evidence=repeat_evidence(p,trials,record["coverage"])
            (stage/outputs[2]).write_bytes(report(q,p,args.seed,trials[0]["unit"],scores,evidence))
            if p["chart"]:
                record["step"]="导出对比图"
                from experiment_plot import render
                render(stage/"figures"/f"compare_{q}",scores,trials,p)
            if any(solver.digest(solver.checked_file(root,k))!=v for k,v in hashes.items()):
                raise ValueError("实验过程中代码或输入已改变")
            outputs += [output_name(q,t["method"],t["seed"]) for t in trials]
            for k in outputs:
                hashes[k]=solver.digest(stage/k)
                dest=root/k
                tmp=dest.with_name("."+uuid.uuid4().hex+".tmp")
                try:
                    shutil.copyfile(stage/k,tmp)
                    tmp.replace(dest)
                finally:
                    tmp.unlink(missing_ok=True)
            record.update(status="ok",step="完成",finished=time.time(),python=sys.version.split()[0])
            solver.atomic(receipt,record)
            for row in scores:
                print(f"{row['rank']}  {row['method']}  {row['mean']:.8g} ± {row['sd']:.4g}")
    except Exception as exc:
        record["status"]="error"
        if type(exc) is ValueError and record["step"]!="导出对比图":
            record["step"]+=" · "+str(exc)[:100]
        solver.atomic(receipt,record)
        raise


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("question")
    cli.add_argument("--input",action="append",default=[])
    cli.add_argument("--methods",nargs="+",required=True)
    cli.add_argument("--metric",required=True)
    cli.add_argument("--direction",choices=("min","max"),required=True)
    cli.add_argument("--family",default="custom")
    cli.add_argument("--repeats",type=int,default=3)
    cli.add_argument("--seed",type=int,default=42)
    cli.add_argument("--timeout",type=int,default=300)
    cli.add_argument("--chart",action="store_true")
    cli.add_argument("--fix",action="store_true")
    args=cli.parse_args()
    try:
        import repair
        root=Path.cwd().resolve()
        if not re.fullmatch(r"q[1-9][0-9]{0,2}",args.question) or (root/"results").resolve()!=root/"results":
            raise ValueError("请检查题号及 results 目录")
        with room_io.locked(root/"results"/("."+args.question+"_experiment")), repair.attempt(scripts(args.question,vars(args)),args.fix):
            run(args)
    except Exception as exc:
        print(f"实验未通过 · {exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
