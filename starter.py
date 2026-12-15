"""Generate self-contained benchmark scripts for one reviewed UTF-8 CSV. CLI only."""
import argparse
import inspect
import csv
from pathlib import Path
import re
import sys

import solver

SUPPORTED={"forecast":("last","moving","trend","seasonal"),"regression":("mean","ols","ridge")}


def dataset():
    import csv
    import math
    import os
    import random
    from datetime import datetime

    with open(SOURCE,encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream,strict=True)
        fields=reader.fieldnames or []
        if len(fields)!=len(set(fields)) or not all(fields) or not {TARGET,*FEATURES}<=set(fields):
            raise ValueError("缺少指定字段或表头重复")
        rows=list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("输入列数不一致")
    n=len(rows)
    seed=int(os.environ.get("MODEL_SEED","42"))

    def number(text):
        v=float(text)
        if not math.isfinite(v):
            raise ValueError("目标或特征有缺失或非有限值，请先处理")
        return v

    y=[number(row[TARGET]) for row in rows]
    if FAMILY=="forecast":
        order=[row[FEATURES[0]].strip() for row in rows]
        try:
            times=[number(t) for t in order]
        except ValueError:
            times=[datetime.fromisoformat(t) for t in order]
        if any(a>=b for a,b in zip(times,times[1:])):
            raise ValueError("时间列须严格递增，不能有重复时刻")
        if n<PERIOD+HORIZON+9:
            raise ValueError("时序记录不足，至少需要周期加验证长度再加 9 行")
        end=n-seed%10
        test=list(range(end-HORIZON,end))
        return [],y,[],test
    x=[[number(row[k]) for k in FEATURES] for row in rows]
    if n<max(10,2*len(FEATURES)+5):
        raise ValueError("回归样本过少，请减少特征或增加样本")
    indices=list(range(n))
    random.Random(seed).shuffle(indices)
    cut=n-max(2,n//5)
    return x,y,indices[:cut],sorted(indices[cut:])


def solve():
    import csv
    import math
    import sys
    x,y,train,test=dataset()
    if FAMILY=="forecast":
        def predict(i):
            window=y[i-PERIOD:i]
            if METHOD=="last":
                return window[-1]
            if METHOD=="seasonal":
                return window[0]
            avg=math.fsum(window)/PERIOD
            if METHOD=="moving":
                return avg
            center=(PERIOD-1)/2
            slope=math.fsum((j-center)*v for j,v in enumerate(window))/math.fsum((j-center)**2 for j in range(PERIOD))
            return avg+slope*(PERIOD-center)
    else:
        import numpy as np
        X=np.array(x,dtype=float)
        target=np.array(y,dtype=float)[train]
        center=X[train].mean(axis=0)
        scale=X[train].std(axis=0)
        scaled=(X-center)/np.where(scale>0,scale,1)
        intercept=float(target.mean())
        if METHOD=="mean":
            beta=np.zeros(X.shape[1])
        elif METHOD=="ols":
            beta=np.linalg.lstsq(scaled[train],target-intercept,rcond=None)[0]
        else:
            Z=scaled[train]
            beta=np.linalg.solve(Z.T@Z+np.eye(Z.shape[1]),Z.T@(target-intercept))
        def predict(i):
            return float(scaled[i]@beta)+intercept

    if "--smoke" in sys.argv:
        assert test and not set(test)&set(train)
        assert math.isfinite(predict(test[0]))
        return
    with open(f"results/{QUESTION}_results.csv","w",encoding="utf8",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["row_id","prediction"])
        writer.writerows((i+1,predict(i)) for i in test)


def score():
    import csv
    import json
    import math
    _,y,_,test=dataset()
    with open(f"results/{QUESTION}_results.csv",encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream,strict=True)
        if reader.fieldnames!=["row_id","prediction"]:
            raise ValueError("预测表字段不正确")
        rows=list(reader)
    if [int(r["row_id"])-1 for r in rows]!=test:
        raise ValueError("缺少约定样本、行序错误或混入训练数据")
    errors=[float(r["prediction"])-y[i] for r,i in zip(rows,test)]
    if not errors or not all(math.isfinite(e) for e in errors):
        raise ValueError("预测值为空或非有限")
    values={"mae":math.fsum(map(abs,errors))/len(test),
            "rmse":math.sqrt(math.fsum(e*e for e in errors)/len(test))}
    with open(f"results/{QUESTION}_metrics.json","w",encoding="utf8") as f:
        json.dump({k:{"unit":UNIT,"value":v} for k,v in values.items()},f)


def create(root,q,source,family,target,features,period,horizon,unit,methods):
    if not re.fullmatch(r"q[1-9][0-9]{0,2}",q) or not re.fullmatch(r"inputs/[^./~\\:@\x00-\x1f][^/\\:@\x00-\x1f]*",source):
        raise ValueError("请指定 q1–q999 与 inputs/ 下的 CSV 文件")
    if not source.lower().endswith(".csv") or family not in SUPPORTED or not set(methods)<=set(SUPPORTED[family]):
        raise ValueError("内置模板只支持指定的回归或时间预测方案和单个 CSV")
    if not features or target in features or len(set(features))!=len(features) or not 2<=len(methods)<=6 or len(set(methods))!=len(methods):
        raise ValueError("请检查特征列、目标列或方案数量")
    if family=="forecast" and (len(features)!=1 or not 2<=period<=10000 or not 1<=horizon<=10000):
        raise ValueError("时间预测只选一个时间索引，请检查周期和窗口长度")
    solver.validate_metrics({"mae":dict(value=0,unit=unit)})
    src=root/"src"
    if not src.is_dir() or src.resolve()!=src or src.is_symlink() or src.is_junction():
        raise ValueError("项目应包含本地 src 目录")
    with solver.checked_file(root,source).open(encoding="utf-8-sig",newline="") as f:
        fields=next(csv.reader(f,strict=True),[])
    if not {target,*features}<=set(fields) or len(fields)!=len(set(fields)):
        raise ValueError("字段不在原始表头中或表头重复")
    settings=dict(QUESTION=q,SOURCE=source,FAMILY=family,TARGET=target,FEATURES=features,
                  PERIOD=period,HORIZON=horizon,UNIT=unit)
    common='"""本地生成的入门基线。运行前核查数据列、单位、切分和假设。"""\n'
    common+="".join(f"{k} = {v!r}\n" for k,v in settings.items())+"\n\n"+inspect.getsource(dataset)+"\n\n"
    files={src/f"{q}_algo_{m}.py":common+f"METHOD = {m!r}\n\n"+inspect.getsource(solve)+"\nsolve()\n" for m in methods}
    files[src/f"{q}_score.py"]=common+inspect.getsource(score)+"\nscore()\n"
    for path,text in files.items():
        if path.exists() or path.is_symlink():
            raise ValueError("已有同名文件，请保留原脚本并换一个小问或新项目 · "+path.name)
        compile(text,str(path),"exec")
    for path,text in files.items():
        with path.open("x",encoding="utf8") as f:
            f.write(text)
    return list(files)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--input",required=True)
    parser.add_argument("--family",choices=SUPPORTED,required=True)
    parser.add_argument("--target",required=True)
    parser.add_argument("--feature",action="append",required=True)
    parser.add_argument("--methods",nargs="+",required=True)
    parser.add_argument("--period",type=int,default=7)
    parser.add_argument("--horizon",type=int,default=14)
    parser.add_argument("--unit",required=True)
    args=parser.parse_args()
    try:
        paths=create(Path.cwd().resolve(),args.question,args.input,args.family,args.target,args.feature,
                     args.period,args.horizon,args.unit,args.methods)
        print("已生成",", ".join(p.name for p in paths),"。请审阅脚本，再使用实验命令。")
    except (ValueError,OSError,csv.Error) as exc:
        print("未生成完整模板 · "+str(exc),file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
