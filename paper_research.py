"""Version-bound methods and conservative checks on explicitly named manuscript metrics."""
import math
import re

EXTRA={"科研问题":"problem","科研分析":"analysis","科研假设":"assumptions",
       "科研符号":"symbols","科研方法":"methods","科研复现":"appendix"}


def sections(report,review,version):
    opt=report["options"]
    proposal=review["proposal"]
    prep=report.get("preparation")
    cleaning="读取原表，去除单元格首尾空白。"
    if prep:
        operations=[]
        if opt["clean"].get("dropBlank"):
            operations.append("排除全空行")
        if opt["clean"].get("deduplicate"):
            operations.append("完全重复行仅保留首次出现")
        cleaning+=f"数据处理前 {prep['before']} 行，处理后 {prep['after']} 行。"
        if operations:
            cleaning+="，".join(operations)+"。"
    if opt["mode"]=="arena":
        problem=f"利用按 {opt['time']} 排列的历史观测预测下一期 {opt['target']}，检验选定模型能否改善上期值基线。"
        assumption="假定观测等间隔且每次预测前已取得上一期真实观测。留出段不参与模型选择。"
        symbols="t 表示期号，MAE 为平均绝对误差，RMSE 为均方根误差，二者单位与预测目标相同。"
        method=report["detail"]
        kinds={s["kind"] for s in opt["candidates"]}
        for kind,description in (
            ("mean","均值模型以窗口内观测的算术平均值预测下一期。"),
            ("lag","季节滞后模型采用指定滞后期的观测值。"),
            ("trend","趋势模型在最近窗口上拟合带截距的最小二乘直线并外推一期。"),
            ("ridge","岭自回归使用训练段均值和标准差归一化，常数段按单位尺度处理。以滞后观测预测下一期，最小化均方误差与 0.01 倍系数平方和之和，不另拟合截距。")):
            if kind in kinds:
                method+=description
        for spec in opt["candidates"]:
            if spec["kind"]=="formula":
                method+="自编公式的计算依据为"+spec["program"]["method"].rstrip("。")+"。"
        method+="\n$$MAE=\\frac{1}{n}\\sum_{t=1}^{n}|y_t-\\hat{y}_t|$$"
    else:
        names=report["chart"]
        problem=f"比较{names['a']}与{names['b']}在不同{names['parameter']}水平下的{names['outcome']}。"
        assumption="各水平沿用同一批配对场景。抽样推断以场景之间相互独立、场景对目标总体有代表性为前提。"
        symbols=f"A 表示{names['a']}，B 表示{names['b']}，n 表示每个水平的配对场景数，D 表示平均配对差。"
        method="各参数水平分别计算同一场景两方案的差，再取场景平均。"
        if opt.get("program"):
            method+=opt["program"]["method"].rstrip("。")+"。"
            if opt["program"].get("sweep"):
                method+="固定基准行进行扰动，所得数值为情景推演。"
        if opt["mode"]=="monte-carlo":
            method+=f"按场景同步配对重采样 {opt['draws']} 次，随机种子为 {opt['seed']}，报告逐水平百分位区间。"
        method+="\n$$D=\\frac{1}{n}\\sum_{i=1}^{n}(B_i-A_i)$$"
    return {"科研问题":problem,"科研分析":cleaning+"研究假设为"+proposal["hypothesis"],
            "科研假设":assumption,"科研符号":symbols,"科研方法":method,
            "科研复现":f"科研版本 {version}，算法 {report['engine']}，源表 SHA-256 为 {report['sha256']}。"
                      "独立复核通过表示证据可引用，假设是否成立以预设判据为准。"}


def facts(report):
    if report["options"]["mode"]=="arena":
        cell=report["results"]["末段验证"]
        return {"留出 MAE":[cell["mae"]],"基线 MAE":[cell["naive"]],"留出 RMSE":[cell["rmse"]]}
    return {"均值差":{key.rsplit("=",1)[-1]:report["results"][key]["delta"] for key in report["jobs"]}}


def audit(draft,items,token):
    """Only compare unlinked literals with named metrics. Warnings never alter prose."""
    by_q={v["q"]:v["facts"] for v in items.values() if v.get("facts")}
    if not by_q:
        return []
    entries=[]
    pattern=re.compile(r"(留出\s*RMSE|留出\s*MAE|基线\s*MAE|均值差)\s*(?:为|是|=|约为|：|:)\s*"
                       r"([+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)(?![\d.%％])",re.I)
    for field in ("abstract","methods","validation","discussion","conclusion"):
        for line in draft[field].splitlines():
            scope={k.split(":")[0] for k,_ in token.findall(line) if k in items and k.split(":")[0] in by_q}
            scope.update(re.findall(r"(?<!\w)(q[1-9]\d{0,2})(?!\d)",line))
            if not scope and len(by_q)==1:
                scope=set(by_q)
            for hit in pattern.finditer(token.sub(" ",line)):
                name="".join(hit[1].split()).upper()
                raw=hit[2].replace("−","-")
                q=next(iter(scope)) if len(scope)==1 else ""
                choices=next((vs for k,vs in by_q.get(q,{}).items() if k.replace(" ","")==name),[])
                if isinstance(choices,dict):
                    levels=re.findall(r"(?:水平|频率|参数)\s*(?:为|是|=|：|:)?\s*([+\-]?\d+(?:\.\d+)?)",line)
                    choices=[val for lvl,val in choices.items() if len(levels)==1 and float(lvl)==float(levels[0])]
                value=float(raw)
                if len(choices)!=1:
                    status="需确认小问或参数水平"
                elif math.isfinite(value) and math.isclose(value,choices[0],rel_tol=5e-5,abs_tol=1e-12):
                    status="数值相符"
                else:
                    status=f"与记录不符，记录为 {choices[0]:.8g}"
                entries.append(dict(field=field,q=q,literal=hit[0],status=status))
                if len(entries)>=80:
                    entries.append(dict(field=field,q="",literal="审查上限",status="仅列出前 80 项，请分段检查"))
                    return entries
    return entries
