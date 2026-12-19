"""Recompute and draw a paired binary-outcome summary from a solver CSV."""
import csv
import re
from decimal import Decimal, InvalidOperation

FIELDS = ["group","series","hits","scenarios"]
KEYS = {"group","series","scenario","outcome","where","labels","xlabel","ylabel"}


def validate(plan):
    if not isinstance(plan,dict) or plan.keys()!=KEYS:
        raise ValueError("摘要图声明缺少字段")
    names = [plan[k] for k in ("group","series","scenario","outcome")]
    if not all(isinstance(k,str) and re.fullmatch(r"\w{1,60}",k) for k in names) or len(set(names))!=4:
        raise ValueError("摘要图分组、系列、场景和结果列必须各不相同")
    where, labels = plan["where"], plan["labels"]
    if (not isinstance(where,dict) or len(where)>12 or
            not all(isinstance(k,str) and re.fullmatch(r"\w{1,60}",k) and isinstance(v,str)
                    and 1<=len(v)<=60 for k,v in where.items()) or set(where)&set(names)):
        raise ValueError("摘要图筛选条件须为其他列的精确文本值")
    if (not isinstance(labels,dict) or not 2<=len(labels)<=4 or
            not all(isinstance(k,str) and 1<=len(k)<=32 and isinstance(v,str)
                    and v.strip() and 1<=len(v)<=20 for k,v in labels.items()) or
            len(set(labels.values()))!=len(labels)):
        raise ValueError("摘要图需声明 2–4 个不同的系列标签")
    if any(not isinstance(plan[k],str) or not plan[k].strip() or len(plan[k])>36 for k in ("xlabel","ylabel")):
        raise ValueError("摘要图须注明坐标轴及适用单位")
    return names


def sort_group(value):
    try:
        number = Decimal(value)
        if number.is_finite():
            return (0, number, value)
    except InvalidOperation:
        pass
    return (1, value, value)


def rows(source, plan):
    names = validate(plan)
    if source.stat().st_size>8*1024*1024:
        raise ValueError("结果表超过 8 MiB 摘要核验上限")
    groups = {}
    labels, where = plan["labels"], plan["where"]
    with source.open(encoding="utf-8-sig",newline="") as stream:
        reader = csv.DictReader(stream,strict=True)
        fields = reader.fieldnames or []
        if len(set(fields))!=len(fields) or not set(names+list(where))<=set(fields):
            raise ValueError("摘要图所用列缺失或重复")
        for index, row in enumerate(reader,1):
            if index>50000 or None in row or None in row.values():
                raise ValueError("结果表超过 5 万行或存在列数错误")
            if any(row[k]!=v for k,v in where.items()):
                continue
            group, series, scenario, outcome = (row[k] for k in names)
            if not (1<=len(group)<=20 and scenario and series in labels and outcome in ("0","1")):
                raise ValueError("摘要图分组、场景、系列或二元结果无效")
            bucket = groups.setdefault(group,{}).setdefault(series,{})
            if scenario in bucket:
                raise ValueError("摘要图中同一分组、系列及场景存在多条记录")
            bucket[scenario] = int(outcome)
    if not 1<=len(groups)<=12:
        raise ValueError("正文摘要图须覆盖 1–12 个分组")
    result = []
    for group in sorted(groups,key=sort_group):
        values = groups[group]
        if set(values)!=set(labels) or any(set(v)!=set(next(iter(values.values()))) for v in values.values()):
            raise ValueError("摘要图各系列必须覆盖同一组配对场景")
        for series in labels:
            data = values[series]
            result.append((group,series,sum(data.values()),len(data)))
    return result


def check(source, exported, plan):
    actual = rows(source,plan)
    with exported.open(encoding="utf-8-sig",newline="") as stream:
        table = csv.reader(stream,strict=True)
        if (next(table,None)!=FIELDS or
                any(list(map(str,expected))!=next(table,None) for expected in actual) or
                next(table,None) is not None):
            raise ValueError("摘要图绘图表与本机重新汇总不一致")
    return len(actual)


def publish(name, *, claim, source, script, plan):
    """Render a body-sized figure with count labels and distinguishable hatches."""
    from pathlib import Path
    import pandas as pd
    from model_plot import PALETTE, plt, publish as export, style

    values = rows(Path(source),plan)
    data = pd.DataFrame(values,columns=FIELDS)
    style()
    fig, ax = plt.subplots(figsize=(6.15,3.38))
    fig.subplots_adjust(left=.15,right=.97,bottom=.22,top=.81)
    groups = list(dict.fromkeys(data["group"]))
    n = len(plan["labels"])
    width = .8/n
    for i,(key,label) in enumerate(plan["labels"].items()):
        part = data[data["series"]==key]
        x = [j+width*(i-(n-1)/2) for j in range(len(groups))]
        bars = ax.bar(x,part["hits"],width=width*.86,label=label,
                      color=PALETTE[i],hatch=("","///","..","xx")[i],edgecolor="#18334a",linewidth=.6)
        if n*len(groups)<=24:
            ax.bar_label(bars,[f"{v}/{total}" for v,total in zip(part["hits"],part["scenarios"])],
                         fontsize=9,padding=3)
    ax.set(xticks=range(len(groups)),xticklabels=groups,xlabel=plan["xlabel"],ylabel=plan["ylabel"],
           ylim=(0,max(data["scenarios"])*1.20))
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.grid(axis="y",color="#dce4ec")
    fig.legend(loc="upper center",bbox_to_anchor=(.54,.985),ncol=n,frameon=False)
    try:
        return export(fig,name,claim=claim,note="每组各系列使用相同场景，柱上标注命中数 / 场景数。",
                      sources=[script,source],data=data,dpi=350,summary={"source":source,"plan":plan})
    finally:
        plt.close(fig)
