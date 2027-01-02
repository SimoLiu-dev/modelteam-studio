"""Post-selection diagnostics for a frozen one-step forecast."""
import math
import random
from statistics import fmean, median

BLOCK_DRAWS = 2000
BLOCK_SEED = 2303


def compare(losses, baseline, indices):
    if not indices:
        return None
    mae = fmean(losses[i] for i in indices)
    base = fmean(baseline[i] for i in indices)
    return dict(count=len(indices),mae=mae,baseline=base,
                gain=100*(1-mae/base) if base else None)


def assess(rows, options, result):
    from research import series_values
    from research_lab import BASE, TEST, predictor
    y=series_values(rows,options)
    a,b=len(y)*3//5,len(y)*4//5
    selected=result[TEST]["selected"]
    if selected:
        spec=options["candidates"][selected-1]
        _,predict=predictor(spec,y[:a])
        lag=7 if spec["kind"]=="formula" else spec["window"]
    else:
        predict=lambda history,i:history[i-1]
        lag=1
    losses=[abs(y[i]-predict(y,i)) for i in range(b,len(y))]
    baseline=[abs(y[i]-y[i-1]) for i in range(b,len(y))]
    n=len(losses)
    halves=[compare(losses,baseline,list(indices)) for indices in (range(n//2),range(n//2,n))]
    # Only positive-valued series permit the ratio diagnostic. Flag both the
    # observed day and the following model lookback; keep every input unchanged.
    flagged=[]
    if all(value>0 for value in y):
        for i in range(max(7,b-lag),len(y)):
            ratio=y[i]/median(y[i-7:i])
            if ratio<.5 or ratio>2:
                flagged.append(i)
    excluded={j for i in flagged for j in range(max(b,i),min(len(y),i+lag+1))}
    remaining=[i for i in range(n) if i+b not in excluded]
    sensitivity=compare(losses,baseline,remaining)
    block=min(7,n)
    differences=[base-loss for base,loss in zip(baseline,losses)]
    # Circular block bootstrap, preserving paired errors on each day. The
    # cumulative sums keep the number of operations modest even for long tables.
    prefix=[0.]
    for d in differences*2:
        prefix.append(prefix[-1]+d)
    def sum_block(start,width):
        return prefix[start+width]-prefix[start]
    rng=random.Random(BLOCK_SEED)
    full,tail=divmod(n,block)
    draws=[]
    for _ in range(BLOCK_DRAWS):
        value=sum(sum_block(rng.randrange(n),block) for _ in range(full))
        if tail:
            value+=sum_block(rng.randrange(n),tail)
        draws.append(value/n)
    draws.sort()
    def quantile(p):
        pos=(len(draws)-1)*p
        i=int(pos)
        return draws[i]+(draws[min(i+1,len(draws)-1)]-draws[i])*(pos-i)
    return dict(schema=1,halves=halves,flagRule="positive-ratio-7",
                flags=[rows[i][options["time"]] for i in flagged],
                excluded=len(excluded),lookback=lag,remaining=sensitivity,
                meanDelta=fmean(differences),interval=[quantile(.025),quantile(.975)],
                block=block,draws=BLOCK_DRAWS,seed=BLOCK_SEED)


def text(data):
    def describe(s):
        if not s:
            return "无剩余评分日期"
        gain=s["gain"]
        return f"{s['count']} 期，入选 MAE {s['mae']:.6g}，基线 {s['baseline']:.6g}"+(
            "，基线误差为零" if gain is None else f"，相对降幅 {gain:.3g}%")
    low,high=data["interval"]
    lines=["冻结模型后按留出段时间顺序分两半检验："+ "；".join(describe(s) for s in data["halves"])+"。",
           f"同日配对绝对误差改善均值 {data['meanDelta']:.6g}，"
           f"{data['block']} 期循环块重采样 {data['draws']} 次（种子 {data['seed']}），"
           f"探索性 95% 区间 [{low:.6g}, {high:.6g}]。短样本和非平稳性限制区间解释。"]
    if low<=0<=high:
        lines.append("区间包含零，改善的稳定性尚未证实。")
    if data["flags"]:
        dates="、".join(data["flags"][:12])
        if len(data["flags"])>12:
            dates+=f" 等 {len(data['flags'])} 期"
        lines.append(f"正值序列的前七期中位数比例异常日期：{dates}。"
                     f"保留原始输入，仅排除异常期及其后最多 {data['lookback']} 期的评分（共 {data['excluded']} 期），"
                     +describe(data["remaining"])+"。此结果只用于影响诊断。")
    else:
        lines.append("正值序列采用相对前七期中位数的 0.5–2 倍范围提示异常；未发现或该规则不适用。")
    return "\n".join(lines)
