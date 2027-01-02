"""Local data profiling and bounded one-step forecasting. No execution of supplied Python."""
from datetime import date
import json
import math
import random
from statistics import fmean, median, pstdev, quantiles

from research import number, require

DEFAULT = [{"kind":"mean","window":3}, {"kind":"trend","window":7}, {"kind":"ridge","window":3}]
BASE = "上期值"
TEST = "末段验证"


def records(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj)==len(pairs), "JSON 字段重复")
        return obj
    try:
        rows=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("请选择 UTF-8 JSON 记录数组") from exc
    require(isinstance(rows,list) and 1<=len(rows)<=20000 and isinstance(rows[0],dict),"需要 1–20000 条 JSON 对象记录")
    keys=list(rows[0])
    require(2<=len(keys)<=64 and len(keys)*len(rows)<=400000 and
            all(k.strip()==k and 0<len(k)<=80 and k.isprintable() for k in keys),"表头或数据规模不符合限制")
    for row in rows:
        require(isinstance(row,dict) and row.keys()==rows[0].keys(),"JSON 各行字段须相同")
        for key in keys:
            value=row[key]
            require(value is None or type(value) in (int,float,str),"仅支持扁平数值、文本和空值")
            row[key]="" if value is None else str(value).strip()
    return keys,rows


def profile(keys, rows):
    fields=[]
    for key in keys:
        values=[r[key] for r in rows if r[key]]
        numeric=[]
        invalid=0
        for v in values:
            try:
                n=float(v)
            except ValueError:
                continue
            if math.isfinite(n) and abs(n)<=1e100:
                numeric.append(n)
            else:
                invalid+=1
        item=dict(name=key, missing=len(rows)-len(values), unique=len(set(values)),
                  numeric=len(numeric),invalid=invalid,kind="空列")
        if numeric and len(numeric)==len(values):
            item.update(kind="数值",minimum=min(numeric),maximum=max(numeric),median=median(numeric))
            if len(numeric)>=4:
                lo,_,hi=quantiles(numeric,n=4,method="inclusive")
                margin=1.5*(hi-lo)
                item["outliers"]=sum(x<lo-margin or x>hi+margin for x in numeric)
        elif values:
            item["kind"]="混合" if numeric or invalid else "文本"
            if not numeric:
                try:
                    for v in values:
                        date.fromisoformat(v)
                    item["kind"]="日期"
                except ValueError:
                    pass
        fields.append(item)
    return dict(fields=fields,duplicates=len(rows)-len({tuple(r[k] for k in keys) for r in rows}),
                blank=sum(not any(r.values()) for r in rows))


def clean(keys,rows,recipe):
    require(isinstance(recipe,dict) and set(recipe)<= {"dropBlank","deduplicate"} and
            all(type(v) is bool for v in recipe.values()),"无效的清洗设置")
    seen=set()
    output=[]
    for row in rows:
        if recipe.get("dropBlank") and not any(row.values()):
            continue
        if recipe.get("deduplicate"):
            key=tuple(row[k] for k in keys)
            if key in seen:
                continue
            seen.add(key)
        output.append(row)
    require(output,"清洗后没有可用数据")
    return output


def ridge(train, width):
    """Centered, scaled AR with L2 penalty 0.01 times the number of training pairs."""
    center,scale=fmean(train),pstdev(train) or 1.
    z=[(y-center)/scale for y in train]
    n=len(z)-width
    matrix=[[0.]*(width+1) for _ in range(width)]
    for i in range(width,len(z)):
        row=z[i-width:i+1]
        for j,a in enumerate(row[:-1]):
            for k,b in enumerate(row):
                matrix[j][k]+=a*b/n
    for i,row in enumerate(matrix):
        row[i]+=.01
    for i,row in enumerate(matrix):
        pivot=row[i]
        row[:]=[v/pivot for v in row]
        for j,other in enumerate(matrix):
            if j!=i:
                other[:]=[a-other[i]*b for a,b in zip(other,row)]
    weights=[row[-1] for row in matrix]
    return lambda history,i: center+sum(w*(v-center) for w,v in zip(weights,history[i-width:i]))


def predictor(spec,train):
    require(isinstance(spec,dict),"候选模型须为对象")
    kind=spec.get("kind")
    if kind=="formula":
        import research_code
        require(set(spec)=={"kind","program"} and isinstance(spec["program"],dict) and
                "sweep" not in spec["program"],"预测公式只能使用历史特征")
        fn,_=research_code.prepare(spec["program"],{"lag2","lag7","mean3","mean7"})
        def custom(h,i):
            return fn(h[i-1],dict(lag2=h[i-2],lag7=h[i-7],mean3=fmean(h[i-3:i]),mean7=fmean(h[i-7:i])))
        return "自编公式",custom
    w=spec.get("window")
    require(set(spec)=={"kind","window"} and kind in ("mean","trend","lag","ridge") and
            type(w) is int and 2<=w<=(8 if kind=="ridge" else 20),"候选模型类型或窗口不合法")
    if kind=="mean":
        return f"均值 {w}",lambda h,i:fmean(h[i-w:i])
    if kind=="lag":
        return f"季节滞后 {w}",lambda h,i:h[i-w]
    if kind=="ridge":
        return f"岭回归 {w}",ridge(train,w)
    mid=(w-1)/2
    denom=sum((j-mid)**2 for j in range(w))
    weights=[1/w+(w-mid)*(j-mid)/denom for j in range(w)]
    return f"趋势 {w}",lambda h,i:sum(a*b for a,b in zip(weights,h[i-w:i]))


def training_signal(values):
    """Compare past-only lag errors on one common training interval."""
    train=values[:len(values)*3//5]
    last=min(20,len(train)//3)
    errors={k:fmean(abs(train[i]-train[i-k]) for i in range(last,len(train)))
            for k in range(1,last+1)}
    lag=min(errors,key=errors.get)
    center=(len(train)-1)/2
    slope=sum((i-center)*v for i,v in enumerate(train))/sum((i-center)**2 for i in range(len(train)))
    return dict(slope=slope,lag=lag,lagMAE=errors[lag],naiveMAE=errors[1],horizon=len(train)-last)


def arena(rows,options):
    from research import series_values
    y=series_values(rows,options)
    a,b=len(y)*3//5,len(y)*4//5
    specs=options["candidates"]
    require(isinstance(specs,list) and 2<=len(specs)<=4,"请设计 2–4 个候选模型")
    models={BASE:lambda h,i:h[i-1]}
    for spec in specs:
        name,fn=predictor(spec,y[:a])
        require(name not in models,"请提供不同的模型，每组仅可有一个自编公式")
        if spec["kind"]=="formula":
            for i in range(7,a):
                try:
                    fn(y,i)
                except ValueError as exc:
                    raise ValueError(f"自编公式在训练段第 {i+1} 期失败，请修正定义域。{exc}") from exc
        models[name]=fn
    repeats=options["repeats"]
    require(type(repeats) is int and 1<=repeats<=20,"扰动次数应为 1–20")
    threshold=options["minGain"]
    require(type(threshold) in (int,float) and 0<=threshold<100,"预设降幅须在 0 至 100% 之间，不含 100")
    jobs=[*models,TEST]+[f"噪声 {i+1}" for i in range(repeats)]
    sigma=pstdev(y[:a])*.1

    def metrics(name,start,end,h):
        errors=[abs(y[i]-models[name](h,i)) for i in range(start,end)]
        require(all(math.isfinite(e) and e<1e105 for e in errors),"预测数值异常，检查模型尺度")
        return dict(mae=fmean(errors),rmse=math.sqrt(fmean(e*e for e in errors)),count=len(errors))

    def run(job,done):
        if job in models:
            return metrics(job,a,b,y)
        winner=min(models,key=lambda k:done[k]["mae"])
        if job==TEST:
            return dict(metrics(winner,b,len(y),y),naive=metrics(BASE,b,len(y),y)["mae"],
                        selected=list(models).index(winner))
        seed=180+jobs.index(job)-len(models)-1
        rng=random.Random(seed)
        noisy=[v+rng.gauss(0,sigma) for v in y]
        return dict(metrics(winner,b,len(y),noisy),seed=seed)

    def evaluate(done):
        test=done[TEST]
        chosen=jobs[test["selected"]]
        worst=max(done[j]["mae"] for j in jobs[len(models)+1:])
        notes=[f"验证段选出{chosen}，留出 MAE {test['mae']:.6g}，基线 MAE {test['naive']:.6g}，留出 RMSE {test['rmse']:.6g}。",
               verdict(test,threshold)["text"],f"{repeats} 次扰动中最高 MAE 为 {worst:.6g}。"]
        if not sigma:
            notes.append("训练期为常数，扰动幅度为零，不支持抗噪结论。")
        if test["mae"]>1.25*done[chosen]["mae"]:
            notes.append("留出误差较验证段升高超过 25%，请排查过拟合或分布变化。")
        return notes

    signal=training_signal(y)
    detail=(f"单步预测，按时间顺序划分训练 {a}、验证 {b-a}、留出 {len(y)-b} 期。"
            f"训练段斜率 {signal['slope']:.5g}，训练内最后 {signal['horizon']} 期误差最低的滞后为 {signal['lag']} 期"
            f"（MAE {signal['lagMAE']:.5g}，上期值 {signal['naiveMAE']:.5g}），只作候选线索。"
            f"比较{'、'.join(models)}，以验证 MAE 最小选型，同分按列出顺序。"
            f"留出 MAE 须严格低于上期值基线的 {100-threshold:g}%。"
            f"仅用过去观测滚动预测，训练后固定参数。仅扰动历史输入，正态噪声标准差 {sigma:.6g}，种子从 180 开始。")
    return jobs,run,evaluate,detail


def verdict(test,threshold):
    ok=test["mae"]<test["naive"]*(1-threshold/100)
    message="达到预设降幅" if ok else "未达到预设降幅"
    if not test["naive"]:
        message="基线误差为零，无法进一步降低，假设未获支持"
    return dict(status="supported" if ok else "unsupported",supported=ok,text=message+"。")
