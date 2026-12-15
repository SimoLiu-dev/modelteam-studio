"""Standalone ridge study. Never imports scripts from the modeling project."""
import argparse
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import random
import re
import sys
import tempfile
import uuid

import numpy as np
import solver


def load(root,a):
    if not re.fullmatch(r"q[1-9][0-9]{0,2}",a.question) or not re.fullmatch(
            r"inputs/[^./~\\:@\x00-\x1f][^/\\:@\x00-\x1f]*\.[cC][sS][vV]",a.input):
        raise ValueError("请指定小问和 inputs/ 下的单个 CSV")
    solver.validate_metrics({a.metric:dict(value=0,unit=a.unit)})
    if not (0<=a.seed<2**32 and 2<=len(set(a.grid))==len(a.grid)<=20
            and all(math.isfinite(v) and 1e-10<=v<=1e10 for v in a.grid)):
        raise ValueError("检查种子，并指定 2–20 个不同的正数，范围 1e-10 至 1e10")
    if len(a.feature)>24 or len(set(a.feature))!=len(a.feature) or a.target in a.feature:
        raise ValueError("请使用 1–24 个不同特征，不可包含目标")
    path=solver.checked_file(root,a.input)
    fingerprint=solver.digest(path)
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f,strict=True)
        fields=reader.fieldnames or []
        if not all(fields) or len(fields)!=len(set(fields)) or not {a.target,*a.feature}<=set(fields):
            raise ValueError("缺列或表头为空、重复")
        rows=list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise ValueError("输入列数不一致")
    y=np.array([float(r[a.target]) for r in rows])
    n=len(y)
    if n<20:
        raise ValueError("至少需要 20 行数据")
    if a.family=="forecast":
        if len(a.feature)!=1 or not 2<=a.period<=10000 or not 1<=a.horizon<=10000 or n<a.period+a.horizon+12:
            raise ValueError("请选择一个等间隔时间列，周期至少为 2，周期与留出长度之外需至少 12 行")
        time=[r[a.feature[0]].strip() for r in rows]
        try:
            t=[float(v) for v in time]
        except ValueError:
            dates=[datetime.fromisoformat(v) for v in time]
            t=[(d-dates[0]).total_seconds() for d in dates]
        step=t[1]-t[0]
        if not math.isfinite(step) or step<=0 or not all(math.isclose(j-i,step,rel_tol=1e-7) for i,j in zip(t,t[1:])):
            raise ValueError("时间须严格递增且等间隔，请检查缺期或使用连续期号")
        p=a.period
        x=np.column_stack([y[p-1:-1],y[:-p],np.lib.stride_tricks.sliding_window_view(y,p)[:-1].mean(axis=1)])
        names=["上期值",f"滞后 {p} 期",f"过去 {p} 期均值"]
        y=y[p:]
        dev,test=np.split(np.arange(len(y)),[len(y)-a.horizon])
        blocks=np.array_split(dev[len(dev)//2:],3)
        splits=[(dev[:b[0]],b) for b in blocks]
        ids=np.arange(p+1,n+1)
    else:
        names=a.feature
        x=np.array([[float(r[k]) for k in names] for r in rows])
        order=list(range(n))
        random.Random(a.seed).shuffle(order)
        dev,test=np.split(np.array(order),[n-n//5])
        test.sort()
        splits=[(dev[~np.isin(dev,b)],b) for b in np.array_split(dev,3)]
        ids=np.arange(1,n+1)
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("请处理缺失值和非有限值")
    return x,y,names,dev,test,splits,ids,fingerprint


def fit(x,y,train,validation,alpha):
    data=x[train]
    center=data.mean(axis=0)
    sd=data.std(axis=0)
    scale=np.where(sd>0,sd,1)
    z=(data-center)/scale
    intercept=y[train].mean()
    beta=np.linalg.solve(z.T@z+alpha*np.eye(x.shape[1]),z.T@(y[train]-intercept))
    return intercept+((x[validation]-center)/scale)@beta, np.where(sd>0,beta,0)


def study(root,a):
    x,y,names,dev,test,splits,ids,fingerprint=load(root,a)
    def loss(error):
        return float(np.mean(np.abs(error)) if a.metric=="mae" else np.sqrt(np.mean(error**2)))

    def validate(data,alpha):
        errors=[]
        shifts=[]
        for train,val in splits:
            pred,beta=fit(data,y,train,val,alpha)
            errors.append(pred-y[val])
            shifts.append((len(val),beta))
        return np.concatenate(errors),shifts

    curve=[dict(alpha=v,loss=loss(validate(x,v)[0])) for v in sorted(a.grid)]
    best=min(curve,key=lambda r:r["loss"])
    alpha=best["alpha"]
    error,shifts=validate(x,alpha)
    effects=[]
    for j,name in enumerate(names):
        delta=np.concatenate([np.full(n,0.1*beta[j]) for n,beta in shifts])
        reduced=np.delete(x,j,axis=1)
        removed=validate(reduced,alpha)[0] if reduced.shape[1] else np.concatenate(
            [y[tr].mean()-y[v] for tr,v in splits])
        effects.append(dict(feature=name,removed_delta=loss(removed)-best["loss"],
                            minus_delta=loss(error-delta)-best["loss"],plus_delta=loss(error+delta)-best["loss"]))
    prediction,_=fit(x,y,dev,test,alpha)
    result=dict(settings=vars(a),source_sha256=fingerprint,script_sha256=solver.digest(Path(__file__)),
                numpy=np.__version__,python=sys.version.split()[0],alpha=alpha,curve=curve,effects=effects,
                validation_loss=best["loss"],test_loss=loss(prediction-y[test]),test_n=len(test),
                folds=[dict(train=ids[tr].tolist(),validation=ids[v].tolist()) for tr,v in splits])
    rows=[dict(row_id=int(ids[i]),actual=float(y[i]),prediction=float(v)) for i,v in zip(test,prediction)]
    return result,rows


def report(info):
    a=info["settings"]
    split=("按时间扩展训练窗口，每折固定系数，逐步使用已观测到的历史真值预测下一期。最后一段留出。"
           if a["family"]=="forecast" else "按种子打乱，留出约 20%，其余样本做三折验证。仅适用于独立样本。")
    lines=[f"# {a['question']} · 岭回归诊断","",split,
           f"按三折合并验证误差最小选择 α = {info['alpha']:.8g}。各折只用训练数据标准化。"
           f"验证 {a['metric'].upper()} 为 {info['validation_loss']:.6g} {a['unit']}，"
           f"最终留出 {info['test_n']} 条，误差为 {info['test_loss']:.6g} {a['unit']}。",
           "","| α | 验证误差 |","|---:|---:|"]
    lines.extend(f"| {r['alpha']:.8g} | {r['loss']:.6g} |" for r in info["curve"])
    if info["alpha"] in (min(a["grid"]),max(a["grid"])):
        lines.extend(["","最优值在搜索边界。若调整范围，请另留新测试数据再评估。"])
    lines.extend(["","## 灵敏度与消融","","固定选定的 α，表内为相对完整模型的验证误差变化，正值表示误差增大。"
                  "移除列后重新拟合。扰动时固定系数，将该列验证值整体平移训练标准差的 10%。",
                  "","| 特征 | 移除 | −0.1σ | +0.1σ |","|---|---:|---:|---:|"])
    for r in info["effects"]:
        label="".join(c if c.isalnum() or c==" " else f"&#{ord(c)};" for c in r["feature"])
        lines.append(f"| {label} | {r['removed_delta']:+.6g} | {r['minus_delta']:+.6g} | {r['plus_delta']:+.6g} |")
    lines.extend(["","相关特征可彼此替代。上述结果仅描述模型依赖，不能推断因果关系。"
                  "同一批验证数据参与选参与诊断，请勿据此宣称显著性。行号从数据首行记为 1。"])
    return "\n".join(lines)+"\n"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    for k in ("input","target","unit"):
        parser.add_argument("--"+k,required=True)
    parser.add_argument("--feature",action="append",required=True)
    parser.add_argument("--family",choices=["regression","forecast"],required=True)
    parser.add_argument("--metric",choices=["mae","rmse"],default="mae")
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--period",type=int,default=7)
    parser.add_argument("--horizon",type=int,default=14)
    parser.add_argument("--grid",type=float,nargs="+",default=[.001,.01,.1,1.,10.,100.])
    a=parser.parse_args()
    root=Path.cwd().resolve()
    out=root/"results"
    if not out.is_dir() or out.resolve()!=out or out.is_junction():
        raise ValueError("请检查本地 results 目录")
    with np.errstate(over="raise",invalid="raise",divide="raise"):
        info,rows=study(root,a)
    dest=out/f"{a.question}_study_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage=Path(tmp)/"study"
        stage.mkdir()
        for name,records in [("predictions",rows),("curve",info["curve"]),("effects",info["effects"])]:
            with (stage/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
                writer=csv.DictWriter(f,fieldnames=list(records[0]))
                writer.writeheader()
                for r in records:
                    if "feature" in r and r["feature"].lstrip().startswith(("=","+","-","@")):
                        r=dict(r,feature="'"+r["feature"])
                    writer.writerow(r)
        (stage/"report.md").write_text(report(info),encoding="utf8")
        info["hashes"]={p.name:solver.digest(p) for p in stage.iterdir()}
        (stage/"summary.json").write_text(json.dumps(info,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf8")
        if solver.digest(solver.checked_file(root,a.input))!=info["source_sha256"]:
            raise ValueError("实验过程中输入发生变化，请重跑")
        stage.rename(dest)
    print(dest.relative_to(root))


if __name__=="__main__":
    try:
        main()
    except (ValueError,TypeError,OSError,csv.Error,ArithmeticError,np.linalg.LinAlgError) as exc:
        sys.exit("诊断失败 · "+str(exc))
