"""Register reproducible forecast output from an independently written project script.

Only parse declared files and calculate metrics from observed history. No submitted
script is executed here; script identity is recorded for a subsequent replay.
"""
from datetime import date, timedelta
from statistics import fmean
from pathlib import Path
import json

import research
import room_io

FIELDS={"source","time","target","script","backtest","horizon","nominal","forecast","method"}
EXTRA={"远期预测摘要":"abstract","远期预测方法":"methods","远期预测验证":"validation",
       "远期预测局限":"discussion","远期预测结论":"conclusion","远期预测复现":"appendix"}


def descriptor(q):
    return f"results/{q}_forecast_evidence.json"


def receipt_path(board,q):
    return board.project/"review"/f"{q}_forecast_receipt.json"


def day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError,ValueError) as exc:
        raise ValueError("预测日期须为 ISO 日期 YYYY-MM-DD") from exc


def number(value):
    research.require(type(value) in (int,float) or isinstance(value,str),"数值格式错误")
    return research.number(str(value))


def inspect(board,q):
    paths=board.files()
    name=descriptor(q)
    research.require(name in paths,"缺少预测证据描述文件 "+name)
    raw=research.snapshot(paths[name])
    data=json.loads(raw)
    research.require(isinstance(data,dict) and FIELDS<=set(data)<=FIELDS|{"reference"},"预测证据描述字段不完整")
    if "reference" in data:
        import re
        ref=data["reference"]
        research.require(isinstance(ref,dict) and set(ref)=={"key","text"} and isinstance(ref["key"],str)
                         and re.fullmatch("[A-Za-z0-9_-]{1,50}",ref["key"]) and isinstance(ref["text"],str)
                         and 5<=len(ref["text"])<=500 and ref["text"].isprintable() and "|" not in ref["text"],
                         "参考文献须提供有效键和单行完整条目")
    def file(key,folder,suffix):
        rel=data[key]
        research.require(isinstance(rel,str) and rel.startswith(folder+"/") and rel.lower().endswith(suffix) and rel in paths,
                         "预测证据文件无效："+key)
        return research.snapshot(paths[rel])
    history=file("source","inputs",(".csv",".tsv",".json"))
    code=file("script","src",(".py",))
    predictions=file("backtest","results",(".csv",))
    research.require(data["source"]!=data["backtest"] and isinstance(data["method"],str) and
                     5<=len(data["method"].strip())<=1500 and all(c.isprintable() or c=="\n" for c in data["method"]) and
                     not any(x in data["method"] for x in ("[[","[@","$","\\")),"请提供纯文本方法说明")
    keys,rows=research.table(history,data["source"])
    t,y=data["time"],data["target"]
    research.require(isinstance(t,str) and isinstance(y,str) and t in keys and y in keys and t!=y,"源表日期或指标列不正确")
    dates=[day(r[t]) for r in rows]
    research.require(all((a-b).days==1 for a,b in zip(dates[1:],dates)),"源表日期须严格逐日连续")
    actual=dict(zip(dates,[number(r[y]) for r in rows]))
    h,nominal=data["horizon"],data["nominal"]
    research.require(type(h) is int and 1<=h<=366 and type(nominal) in (int,float) and 0<nominal<1,
                     "预测步长须 1–366 天，名义覆盖率须在 0 和 1 之间")
    _,pred=research.table(predictions,data["backtest"])
    required={"origin","target","prediction","lower","upper"}
    research.require(required<=pred[0].keys(),"回测表缺少 origin、target、prediction、lower、upper")
    errors=[]; covered=[]; below=above=0
    prev=None
    for row in pred:
        origin,target=day(row["origin"]),day(row["target"])
        research.require(origin in actual and target in actual and (target-origin).days==h and
                         (prev is None or target>prev),"回测须按目标日升序，不可重复且预测步长一致")
        prev=target
        p=number(row["prediction"])
        v=actual[target]
        if "actual" in row:
            research.require(number(row["actual"])==v,"回测实值与源表不一致")
        errors.append(abs(v-p))
        if row["lower"] or row["upper"]:
            lo,hi=number(row["lower"]),number(row["upper"])
            research.require(lo<=p<=hi,"区间必须按下界、点预测、上界排列")
            below+=int(v<lo)
            above+=int(v>hi)
            covered.append(lo<=v<=hi)
    research.require(len(errors)>=10 and len(covered)>=10,"至少需要 10 条滚动回测及 10 条历史区间")
    future=data["forecast"]
    research.require(isinstance(future,dict) and set(future)=={"origin","target","point","lower","upper"},"未来预测字段不完整")
    origin,target=day(future["origin"]),day(future["target"])
    research.require(origin==dates[-1] and (target-origin).days==h,"目标日须为源表末日后的指定步长")
    point,lo,hi=(number(future[k]) for k in ("point","lower","upper"))
    research.require(lo<=point<=hi,"未来区间顺序不正确")
    fingerprints={name:research.digest(raw),data["source"]:research.digest(history),
                  data["script"]:research.digest(code),data["backtest"]:research.digest(predictions)}
    metrics=dict(count=len(errors),mae=fmean(errors),intervalCount=len(covered),hits=sum(covered),
                 coverage=sum(covered)/len(covered),below=below,above=above)
    # Include all dependencies so any changed source/code/output invalidates the evidence.
    info=dict(schema=1,question=q,descriptor=name,definition=data,hashes=fingerprints,metrics=metrics)
    info["version"]=research.digest(info)[:16]
    return info


def current(board,q):
    path=receipt_path(board,q)
    if not path.exists() or path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
        return None
    try:
        receipt=room_io.read_snapshot(path)
        return receipt if inspect(board,q)==receipt else None
    except (ValueError,OSError,TypeError,KeyError,research.HTTPException):
        return None


def handle(board,q,body):
    action=body["action"]
    if action=="external-status":
        from research_external_replay import current as replay_current
        receipt=current(board,q)
        return dict(available=descriptor(q) in board.files(),receipt=receipt,replay=replay_current(board,q,receipt))
    info=inspect(board,q)
    if action=="external-preview":
        from research_external_replay import current as replay_current
        registered=current(board,q)
        return dict(info,token=research.digest(info),registered=registered==info,replay=replay_current(board,q,registered))
    research.require(body.get("token")==research.digest(info),"预测证据已变化，请重新预览")
    path=receipt_path(board,q)
    research.require(not path.is_symlink() and not path.parent.is_symlink() and not path.parent.is_junction(),
                     "预测证据登记路径异常")
    path.parent.mkdir(exist_ok=True)
    room_io.atomic(path,research.encode(info))
    return info


def sections(info,replay=None):
    d,m=info["definition"],info["metrics"]
    f=d["forecast"]
    prediction=(f"从 {f['origin']} 预测 {d['horizon']} 日后的 {f['target']}，"
                f"点预测 {number(f['point']):.6g}，区间 [{number(f['lower']):.6g}, {number(f['upper']):.6g}]，"
                f"单位与源表 {d['target']} 列相同。")
    calibration=(f"同预测步长的 {m['count']} 条回测按源表日期和实值重算，MAE {m['mae']:.6g}。"
                 f"其中提交区间 {m['intervalCount']} 条，命中 {m['hits']} 条，历史覆盖率 {100*m['coverage']:.2f}%，"
                 f"低于下界 {m['below']} 条，高于上界 {m['above']} 条。"
                 f"名义覆盖率为 {100*d['nominal']:.2f}%。")
    caution=("历史覆盖低于名义水平，区间校准不足。" if m["coverage"]<d["nominal"] else
             "历史覆盖率达到名义水平，仍受样本范围和依赖性限制。")
    provenance=("求解程序与源表已登记指纹，训练是否使用未来信息及程序能否独立重跑仍需核验。"
                if not replay else "在空目录中使用登记源表和程序重新运行，回测表及描述文件均与登记指纹逐字节一致。"
                "训练数据的时间边界仍需独立审查。")
    reproduction=("使用已确认可信的程序复跑后核对登记文件指纹及各项统计。" if not replay else
                  "本机独立目录复跑已完成，退出码 0，两个输出指纹一致。复现记录见 review/"+info["question"]+"_forecast_replay.json。")
    return {"远期预测摘要":prediction+caution,"远期预测方法":d["method"],
            "远期预测验证":calibration,"远期预测局限":caution+
               "已核对提交表的日期、实值、误差和覆盖率。"+provenance,
            "远期预测结论":prediction+caution,
            "远期预测复现":f"证据版本 {info['version']}，源表 {d['source']}，程序 {d['script']}，回测表 {d['backtest']}。"
                +reproduction}
