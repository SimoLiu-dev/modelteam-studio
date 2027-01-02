"""Portable research charts, evidence and source-bound publication receipts."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import room_io

PLOT_VERSION = 4


def quantity(name,unit):
    return f"{name} ({unit})" if unit else name

def hash_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def csv_text(report):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("experiment", "metric", "value"))
    for job in report["jobs"]:
        writer.writerows((job, metric, value) for metric,value in sorted(report["results"][job].items()))
    return out.getvalue()


def chart_names(labels, cn, version=PLOT_VERSION):
    import textwrap
    names = [labels["a"], labels["b"]]
    difference = names[1] + " − " + names[0]
    if version == 3:
        # Reproduce the original line breaks for archived figures.
        if len(difference) > (19 if cn else 36):
            difference = textwrap.fill(difference, 17 if cn else 30)
        return [textwrap.fill(s, 14 if cn else 24) for s in names], difference
    if len(difference) <= (19 if cn else 36):
        return names, difference
    # Keep numeric qualifiers intact and use the legend as the key for the axis.
    import re
    legends = []
    for key, name in zip("AB", names):
        if len(name) > (18 if cn else 26):
            breaks = [m.start() for m in re.finditer(r"[（(\s]", name)
                      if 4 <= m.start() <= len(name)-4]
            if not breaks:
                breaks = [i for i in range(1,len(name))
                          if not (name[i-1].isascii() and name[i].isascii())]
            if breaks:
                at = min(breaks, key=lambda i: abs(i-len(name)/2))
                name = name[:at].rstrip() + "\n" + name[at:].lstrip()
        legends.append(f"{key} · {name}")
    return legends, "均值差 B − A" if cn else "Mean difference B − A"


def draw(report, folder, version=PLOT_VERSION):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":9, "axes.spines.top":False,
                        "axes.spines.right":False, "axes.labelcolor":"#25354b",
                        "axes.grid":True, "grid.alpha":.19, "axes.axisbelow":True,
                        "pdf.fonttype":42})
    results = report["results"]
    if not report.get("chart"):
        fig, (a,b) = plt.subplots(1, 2, figsize=(8.3, 3.4), layout="constrained")
    if report["options"]["mode"] in ("continuous","monte-carlo"):
        labels=report.get("chart")
        cn=labels and any("\u3400"<=ch<="\u9fff" for s in labels.values() for ch in s)
        if labels:
            from matplotlib import font_manager
            fonts={f.name for f in font_manager.fontManager.ttflist}
            cjk=next((font for font in ("Microsoft YaHei","Noto Sans CJK SC","SimHei","SimSun","PingFang SC") if font in fonts),None)
            if cn and not cjk:
                raise ValueError("请安装中文字体或使用英文图表标签")
            plt.rcParams.update({"font.family":[cjk,"DejaVu Sans"] if cn else ["DejaVu Sans"],
                                 "text.parse_math":False})
            fig,(a,b)=plt.subplots(1,2,figsize=(9.1,3.8),layout="constrained")
        cells=[results[job] for job in report["jobs"]]
        x=[float(job.rsplit("=",1)[1]) for job in report["jobs"]]
        bootstrap=report["options"]["mode"]=="monte-carlo"
        low,high=("ci_low","ci_high") if bootstrap else ("loo_low","loo_high")
        legends, difference = chart_names(labels, cn, version) if labels else (("A","B"), None)
        for key,legend,color,style in [("mean_a",legends[0],"#24619a","o-"),("mean_b",legends[1],"#ad531d","s--")]:
            a.plot(x,[c[key] for c in cells],style,label=legend,color=color,lw=1.6,ms=4)
        a.set(title="Paired means",ylabel="Mean outcome")
        a.legend(frameon=False)
        b.axhline(0,color="#697789",ls=":",lw=1)
        b.vlines(x,[c[low] for c in cells],[c[high] for c in cells],color="#24619a",lw=1.6)
        for key in (low,high):
            b.scatter(x,[c[key] for c in cells],marker="_",color="#24619a",s=50)
        b.plot(x,[c["delta"] for c in cells],"D-",color="#ad531d",ms=4,lw=1.2)
        b.set(title="95% paired bootstrap intervals" if bootstrap else "Leave-one-out range",ylabel="Mean difference (B minus A)")
        for ax in (a,b):
            ax.set_xlabel(quantity(labels["parameter"],labels["parameterUnit"]) if labels else "Parameter level")
            if len(x)<=8 and min(y-x0 for x0,y in zip(x,x[1:]))>(x[-1]-x[0])/12:
                ax.set_xticks(x)
        if labels:
            a.set(title="配对场景均值" if cn else "Paired means",
                  ylabel=quantity(labels["outcome"],labels["unit"]))
            a.legend(frameon=False,fontsize=8)
            title=("95% 配对重采样区间" if bootstrap else "逐场景剔除范围") if cn else b.get_title()
            b.set(title=title,ylabel=quantity(difference,labels["unit"]))
            ambiguous=[(v,c["delta"]) for v,c in zip(x,cells) if c[low]<=0<=c[high]]
            if ambiguous:
                b.scatter(*zip(*ambiguous),s=47,marker="D",facecolor="white",edgecolor="#ad531d",
                          linewidth=1.6,zorder=4,label="区间包含零" if cn else "Range includes zero")
                b.legend(frameon=False,fontsize=8)
            for ax in (a,b):
                ax.ticklabel_format(style="plain",useOffset=False,axis="x")
                ax.grid(axis="x",visible=False)
    elif report["options"]["mode"]=="arena":
        opts=report["options"]
        cut=1+len(opts["candidates"])
        test=results[report["jobs"][cut]]
        names=["Naive"]+[s["kind"].title()+(" "+str(s["window"]) if "window" in s else "")
                         for s in opts["candidates"]]
        vals=[results[j]["mae"] for j in report["jobs"][:cut]]
        a.barh(names,vals,color=["#126e68" if i==test["selected"] else "#afc7df" for i in range(cut)])
        a.invert_yaxis()
        a.set(title="Validation error",xlabel="MAE")
        a.grid(axis="y",visible=False)
        noises=[results[j]["mae"] for j in report["jobs"][cut+1:]]
        b.scatter(range(1,len(noises)+1),noises,color="#ac581b",marker="D",label="Perturbed")
        b.axhline(test["mae"],color="#126e68",label=names[test["selected"]])
        b.axhline(test["naive"],color="#536882",ls="--",label="Naive")
        b.set(title="One-step holdout",xlabel="Noise replicate",ylabel="MAE",ylim=(0,None))
        b.legend(frameon=False,fontsize=8)
        from matplotlib.ticker import MaxNLocator
        b.xaxis.set_major_locator(MaxNLocator(nbins=6,integer=True))
        fig.set_layout_engine("constrained")
    elif report["options"]["mode"] in ("paired","fixed-policy","fixed-policy-grid"):
        cells = [results[k] for k in report["jobs"]]
        levels = [float(k.split("=")[-1]) for k in report["jobs"]]
        x = levels
        raptor = report["options"]["mode"]=="fixed-policy" or (report["options"]["mode"]=="paired" and
            report["options"].get("parameter")=="r_m" and report["options"].get("variant")=="n")
        labels = {"A":"Single raptor","B":"Two raptors"} if raptor else {"A":"A","B":"B"}
        xlabel = "Capture radius (m)" if raptor else report["options"]["parameter"]
        for key, marker, color, ls in [("A","o","#24619a","-"),("B","s","#ad531d","--")]:
            a.plot(x, [100*c[key]/c["count"] for c in cells], marker=marker,
                   color=color, ls=ls, lw=1.8, label=labels[key])
        ticks = [f"{v:g}" for v in levels]
        for ax in (a,b):
            ax.set(xticks=list(x), xticklabels=ticks, xlabel=xlabel)
            if len(ticks)>8:
                ax.tick_params(axis="x", labelrotation=70, labelsize=6)
        a.set(ylim=(0,105), ylabel="Hit rate (%)", title="Paired outcomes")
        a.legend(frameon=False)
        delta = [c["delta_pp"] for c in cells]
        b.errorbar(x, delta, yerr=[[c["delta_pp"]-c["low_pp"] for c in cells],
                                   [c["high_pp"]-c["delta_pp"] for c in cells]],
                   marker="D", color="#24619a", capsize=4, lw=1.5)
        b.axhline(0, color="#697789", ls=":", lw=1)
        b.set(ylabel="B minus A (percentage points)", title="Leave-one-out sensitivity")
    else:
        cells = [results[k] for k in report["jobs"][:4]]
        base = results[report["jobs"][4]]
        noises = [results[k]["mae"] for k in report["jobs"][5:]]
        a.plot([c["window"] for c in cells], [c["mae"] for c in cells], color="#24619a", marker="o")
        a.set(xlabel="Window (periods)", ylabel="MAE", title="Validation-window sensitivity")
        b.scatter(range(1, len(noises)+1), noises, color="#ad531d", marker="D", label="Perturbed")
        b.axhline(base["mae"], color="#24619a", label="Clean holdout")
        b.axhline(base["naive"], color="#697789", ls="--", label="Naive holdout")
        b.set(xlabel="Noise replicate", ylabel="MAE", title="Holdout noise response")
        b.legend(frameon=False, fontsize=8)
    for ax in (a,b):
        ax.title.set_fontweight("semibold")
    fig.savefig(folder/"figure.png", dpi=300, facecolor="white")
    fig.savefig(folder/"figure.pdf", metadata={"CreationDate":None, "ModDate":None})
    plt.close(fig)


def publish(board, q, report, review=None):
    from solver import ENV
    import research

    paths = board.files()
    source = paths.get(report["source"])
    if not source:
        raise ValueError("科研源表已变化")
    research.verify_publication(research.snapshot(source),q,report,review)
    if not ENV.is_file():
        raise ValueError("请先从编程手安装 Python 求解绘图环境")
    # Ignore execution counters when identifying the analysis.
    report = {k:v for k,v in report.items() if k not in ("new","reused","budget","token")}
    if report["options"]["mode"] in research.CONTINUOUS:
        report["chart"]=research.chart_labels(report,review)
        if (review or {}).get("assessment",{}).get("checks"):
            # Preserve the evidence keys of manuscripts created with older prose.
            report["proseVersion"]=3
    content = dict(report=report, review=review, plotVersion=PLOT_VERSION if "chart" in report else 2)
    version = research.digest(content)[:16]
    stem = f"{q}_research_{version}"
    root = board.project
    for folder in ("results", "figures", "paper"):
        p = root/folder
        if not p.is_dir() or p.is_symlink() or p.is_junction():
            raise ValueError("科研输出目录异常："+folder)
    destinations = dict(data=f"results/{stem}.csv", figure=f"figures/{stem}.png",
                        vector=f"figures/{stem}.pdf", report=f"results/{stem}.json",
                        paper=f"paper/{stem}.md")
    caption = report["detail"] + "\n" + "\n".join(report["notes"])
    if report["options"]["mode"] in ("paired","fixed-policy","fixed-policy-grid"):
        for job in report["jobs"]:
            cell=report["results"][job]
            caption += (f"\n{job}，A {cell['A']}/{cell['count']}，B {cell['B']}/{cell['count']}，"
                        f"差值 {cell['delta_pp']:.4g} 个百分点，逐场景剔除范围 "
                        f"{cell['low_pp']:.4g} 至 {cell['high_pp']:.4g} 个百分点。")
    if report.get("worst_case"):
        caption+="\n"+worst_case_text(report["worst_case"])
    if report["options"]["mode"] in research.CONTINUOUS:
        caption+="\n"+continuous_text(report)
        if review:
            caption+="\n"+review["assessment"]["text"]
    if review:
        label=("补充复评" if review.get("initialReview") else
               "独立复核" if review["decision"]=="通过" or review.get("supplement") else "原始择优实验的独立复核")
        caption += "\n研究假设："+review["proposal"]["hypothesis"]+"\n"+label+"："+review["note"]
        if review["decision"]!="通过":
            caption += ("\n补充复评未通过。仅作为待复核证据。" if review.get("initialReview") else
                        "\n补充实验结果已由本机核验，仍待独立复评。" if review.get("supplement") else
                        "\n已按复核建议补算固定策略，补充结果已由本机核验，仍待独立复评。")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"input.json").write_text(research.encode(report), encoding="utf8")
        subprocess.run([str(ENV), str(Path(__file__).resolve()), str(folder)],
                       cwd=folder, capture_output=True, timeout=45, check=True)
        if hash_file(source) != report["sha256"]:
            raise ValueError("绘图期间源表已变化")
        content["caption"] = caption
        generated = dict(data=csv_text(report).encode("utf8"), figure=(folder/"figure.png").read_bytes(),
                         vector=(folder/"figure.pdf").read_bytes(),
                         report=research.encode(content).encode("utf8"),
                         paper=("# "+q+" · 检验与灵敏度分析\n\n"+caption+"\n\n"
                                f"![科研实验](../{destinations['figure']})\n\n"
                                f"绘图表 {destinations['data']}，源表 {report['source']}。\n").encode("utf8"))
        manifest = dict(version=version, source=report["source"], sourceHash=report["sha256"],
                        review=review, caption=caption, files=destinations, hashes={})
        for key, relative in destinations.items():
            target = root/relative
            if target.is_symlink() or target.exists() and not target.is_file():
                raise ValueError("科研成果路径异常")
            data = generated[key]
            if target.exists() and target.read_bytes() != data:
                raise ValueError("同版本科研成果已修改，请保留原文件后重新生成")
            if not target.exists():
                fd, temp = tempfile.mkstemp(dir=target.parent, prefix=".research-")
                try:
                    with os.fdopen(fd,"wb") as stream:
                        stream.write(data)
                    os.replace(temp,target)
                finally:
                    Path(temp).unlink(missing_ok=True)
            manifest["hashes"][key] = hash_file(target)
        import research_history
        research_history.register(board,q,manifest)
        return manifest


def current(board, q, archived=None):
    import research
    paths = board.files()
    pointer = paths.get(f"results/{q}_receipt_{archived}.json" if archived else f"results/{q}_research.json")
    if not pointer:
        return None
    try:
        obj = room_io.read_snapshot(pointer)
        version = obj["version"]
        if archived and version!=archived:
            return None
        import re
        if not re.fullmatch(r"[a-f0-9]{16}",version):
            return None
        stem = f"{q}_research_{version}"
        expected = dict(data=f"results/{stem}.csv", figure=f"figures/{stem}.png",
                        vector=f"figures/{stem}.pdf", report=f"results/{stem}.json", paper=f"paper/{stem}.md")
        if obj["files"] != expected or hash_file(paths[obj["source"]]) != obj["sourceHash"]:
            return None
        if not all(hash_file(paths[k]) == obj["hashes"][label] for label,k in expected.items()):
            return None
        data = room_io.read_snapshot(paths[expected["report"]])
        report = data["report"]
        identity={key:data[key] for key in ("report","review","plotVersion")}
        if report["question"]!=q or research.digest(identity)[:16]!=version:
            return None
        if report["source"] != obj["source"] or report["sha256"] != obj["sourceHash"]:
            return None
        if paths[expected["data"]].read_bytes() != csv_text(report).encode("utf8"):
            return None
        if data["caption"] != obj["caption"] or data["review"] != obj["review"]:
            return None
        return obj
    except (OSError, ValueError, KeyError, TypeError):
        return None


def continuous_text(report):
    lines=[]
    labels=report.get("chart")
    for job in report["jobs"]:
        c=report["results"][job]
        level=(f"{labels['parameter']}为 {float(job.rsplit('=',1)[-1]):g} {labels['parameterUnit']}".rstrip()
               if labels else job)
        line=(f"{level}，A、B 均值分别为 {c['mean_a']:.6g} 和 {c['mean_b']:.6g}，"
              f"B−A 为 {c['delta']:.6g}，逐场景剔除范围为 {c['loo_low']:.6g} 至 {c['loo_high']:.6g}。")
        if "ci_low" in c:
            line+=(f"95% 配对重采样区间为 {c['ci_low']:.6g} 至 {c['ci_high']:.6g}，"
                   f"正差比例为 {c['positive_fraction']:.2%}。")
        lines.append(line)
    return "\n".join(lines)


def acceptance_scope(report,check):
    import research
    levels=research.acceptance_rows(report,check)
    unit=report["chart"]["parameterUnit"]
    def describe(group):
        return "、".join(f"{r['level']:g}" for r in group) + (" "+unit if unit else "")
    tested=[r for r in levels if r["status"]!="observed"]
    observed=[r for r in levels if r["status"]=="observed"]
    kind="模拟" if report["options"].get("program",{}).get("sweep") else "实测"
    scope=f"预设验收覆盖{report['chart']['parameter']}为 {describe(tested)} 的{kind}水平。"
    if report.get("proseVersion")==3:
        origin="模拟" if report["options"].get("program",{}).get("sweep") else "参数"
        scope=f"预设验收选定的{origin}水平为{report['chart']['parameter']} {describe(tested)}。"
    failed=[r for r in tested if r["status"]=="failed"]
    if failed:
        scope+=f"其中 {describe(failed)} 未达到预设阈值。"
    if observed:
        scope+=f"{describe(observed)} 仅作观察，不参与假设验收。"
    return scope


def continuous_sections(report,review):
    """Build distinct, version-bound passages directly from the measured cells."""
    names=report["chart"]
    a,b=names["a"],names["b"]
    param,unit=names["parameter"],names["unit"]
    xunit=names["parameterUnit"]
    outcome=names["outcome"]
    rows=[(job.rsplit("=",1)[-1],report["results"][job]) for job in report["jobs"]]
    mc=report["options"]["mode"]=="monte-carlo"
    low,high=("ci_low","ci_high") if mc else ("loo_low","loo_high")
    interval="逐水平 95% 配对重采样区间" if mc else "逐场景剔除范围"
    check=(review or {}).get("assessment",{})
    n=rows[0][1]["count"]
    detail=(f"比较{a}（A）与{b}（B），以{quantity(outcome,unit)}为指标。"
            f"{len(rows)} 档{param}共用 {n} 个场景。差值按 B−A 计算。")
    if "program" in report["options"]:
        method=report["options"]["program"]["method"]
        if report.get("proseVersion")==3:
            method=method.rstrip("。")
        detail+="指标计算方法如下。"+method+"。"
    if mc:
        detail+=(f"按场景同步有放回重采样 {report['options']['draws']} 次，随机种子为 {report['options']['seed']}。"
                 "逐水平取配对均值差的第 2.5 和 97.5 百分位数。正差比例只描述重采样频率。")
    uncertain=[f"{float(x):g}" for x,c in rows if c[low]<=0<=c[high]]
    discussion=(f"{interval}在{param}为 {'、'.join(uncertain)} {xunit} 时包含零，"
                "差异方向仍不确定。" if uncertain else f"各档{interval}均未触及零。")
    if mc:
        for x,c in rows:
            if c[low]<=0<=c[high] and not c["loo_low"]<=0<=c["loo_high"]:
                discussion+=(f"例如在 {float(x):g} {xunit} 下，逐一移除场景后差值为 "
                             f"{c['loo_low']:.4g} 至 {c['loo_high']:.4g} {unit}，"
                             f"重采样区间则为 [{c[low]:.4g}, {c[high]:.4g}] {unit}。")
                break
    discussion+=("各参数水平共用同一批场景，独立抽样单位是场景。"
                 "删一范围用于衡量单个场景的影响，不能代替抽样误差估计。")
    if mc:
        discussion+="重采样要求场景具有代表性，逐档区间不保证同时覆盖。"
    if n<10:
        discussion+="每组不足 10 个场景，仅供探索性比较。"
    targets={c["level"] for c in check.get("checks",[])}
    scope=acceptance_scope(report,check) if targets and report.get("proseVersion") in (2,3) else ""
    selected=[row for row in rows if float(row[0]) in targets] or rows
    if len(selected)>2:
        selected=sorted([min(selected,key=lambda r:r[1]["delta"]),max(selected,key=lambda r:r[1]["delta"])],
                        key=lambda r:float(r[0]))
        if selected[0]==selected[1]:
            selected=selected[:1]
    verdict={"passed":"满足预设判据。","failed":"未满足预设判据。",
             "pending":"抽样不确定性尚待核验。"}.get(check.get("status"),check.get("text",""))
    summary=f"在 {len(rows)} 档{param}下，使用 {n} 个配对场景比较{a}和{b}的{outcome}。"
    for x,c in selected:
        change="增加" if c["delta"]>0 else "减少"
        amount=f"{change} {abs(c['delta']):.4g} {unit}" if c["delta"] else "不变"
        summary+=f"{param}为 {float(x):g} {xunit} 时，{b}相对{a}的平均{outcome}{amount}。"
    if uncertain:
        summary+=f"在 {'、'.join(uncertain)} {xunit} 下，{interval}包含零，差异方向仍不确定。"
    if check.get("status") in ("passed","failed"):
        summary+=(f"{len(targets)} 个指定水平的检验结果" if scope else "指定水平的检验结果")+verdict
    else:
        summary+=verdict
    conclusion="".join(f"{param}为 {float(x):g} {xunit} 时，{b}与{a}的{outcome}均值差为 "
                       f"{c['delta']:.4g} {unit}，{interval}为 [{c[low]:.4g}, {c[high]:.4g}] {unit}。"
                       for x,c in selected)
    if check.get("status") in ("passed","failed"):
        conclusion+=("上述差异仅适用于给定的场景与参数水平。"
                     +{"higher":"第二方案指标更高","lower":"第二方案指标更低","reversal":"方案排序反转"}[check["claim"]]
                     +"的假设"+verdict)
    else:
        conclusion+=verdict
    sweep=report["options"].get("program",{}).get("sweep")
    if sweep:
        basis=f"固定原参数 {report['options']['parameter']}={sweep['baseline']:g}，以下为情景模拟结果。"
        summary=basis+summary
        detail=basis+detail
        conclusion+="该推演仅适用于所设扰动模型，仍需外部数据验证。"
    return dict(summary=summary,discussion=scope+discussion,conclusion=conclusion,
                caption=("情景模拟 · " if sweep else "")+f"不同{quantity(param,xunit)}下{a}与{b}的{quantity(outcome,unit)}均值及差值的{interval}",
                text=detail+"\n"+continuous_text(report)+"\n"+check.get("text",""))


def manuscript_evidence(board, manifest):
    """Use measured data for paper prose; retain the full reviewer transcript in JSON."""
    payload=room_io.read_snapshot(board.project/manifest["files"]["report"])
    report=payload["report"]
    mode=report["options"]["mode"]
    cells=[report["results"][job] for job in report["jobs"]]
    review=manifest["review"]
    status=("独立复核通过。" if review and review["decision"]=="通过" else
            "该实验尚未通过独立复核，结果供进一步核验。")
    if mode in ("continuous","monte-carlo"):
        if report.get("chart"):
            sections=continuous_sections(report,review)
            sections["text"]+=status
            return dict(mode=mode,**sections)
        check=review["assessment"]["text"] if review else ""
        interval="逐水平 95% 配对重采样区间" if mode=="monte-carlo" else "逐场景剔除范围"
        name=report["options"]["outcome"]
        return dict(mode=mode,text="\n".join([report["detail"],continuous_text(report),
                     *report["notes"],check+status]),caption=f"{name} 的双方案均值、配对差及{interval}",
                    summary=report["detail"].split("。")[0]+"。"+name+" 的"+report["notes"][0]+check)
    if mode=="arena":
        from research_lab import TEST
        test=report["results"][TEST]
        winner=report["jobs"][test["selected"]]
        opts=report["options"]
        main=report["notes"][0]
        scope=report["notes"][1]
        discussion="留出段仅用于检验一次冻结的预测方案。重复据此调参会削弱独立性。"+report["notes"][2]
        stability=""
        if report.get("diagnostics"):
            from research_diagnostics import text
            diagnostics=report["diagnostics"]
            discussion+="\n"+text(diagnostics)
            low,high=diagnostics["interval"]
            gains=[s["gain"] for s in diagnostics["halves"] if s["gain"] is not None]
            if low<=0<=high or len(gains)==2 and min(gains)<0<max(gains):
                stability="留出稳定性诊断显示，模型优势尚未充分证实。"
        if review:
            discussion+="研究局限为"+review["proposal"]["limitation"]
        return dict(mode=mode,summary=f"针对 {opts['target']} 比较 {len(opts['candidates'])+1} 种滚动预测方案。"+main+scope+stability,
                    text="\n".join([*([] if report.get("diagnostics") else [report["detail"]]),*report["notes"],status]),
                    caption="各候选模型的验证误差及入选方案在留出段的噪声响应",
                    discussion=discussion,conclusion=f"{winner}在留出段的平均绝对误差为 {test['mae']:.6g}。"+scope+
                    "该结论限于本序列和本次时间划分。"+stability)
    if mode=="fixed-policy":
        levels="、".join(f"{float(job.split('=')[-1]):g}" for job in report["jobs"])
        hits_a="、".join(f"{c['A']}/{c['count']}" for c in cells)
        hits_b="、".join(f"{c['B']}/{c['count']}" for c in cells)
        gains="、".join(f"{c['delta_pp']:g}" for c in cells)
        minimum=min(c["low_pp"] for c in cells)
        text=(f"固定基准捕获半径为 1 m 时各场景选定的追猎与逃逸策略，将其匹配到 {levels} m "
              f"的已有仿真结果中，每组包含 {cells[0]['count']} 个相同初始距离和方位的配对场景。"
              f"单龙命中数依次为 {hits_a}，双龙为 {hits_b}，净增益分别为 {gains} 个百分点。"
              f"逐一剔除单个场景后，最小净增益仍为 {minimum:.2f} 个百分点。"
              "该范围衡量对单场景变化的敏感程度，结论限于所选策略、场景与参数范围。"+status)
        summary=f"固定基准半径的策略后，双龙在三个捕获半径下的配对净增益为 {gains} 个百分点，逐场景剔除后最低仍为 {minimum:.2f} 个百分点。"
        return dict(mode=mode,text=text,summary=summary,caption="固定基准策略下单龙与双龙命中率及逐场景剔除敏感性范围")
    if mode in ("paired","fixed-policy-grid"):
        text=report["detail"]+"\n"+"\n".join(
            f"{job}：A 命中 {c['A']}/{c['count']}，B 命中 {c['B']}/{c['count']}，"
            f"差值 {c['delta_pp']:.4g} 个百分点，逐场景剔除范围 {c['low_pp']:.4g} 至 {c['high_pp']:.4g} 个百分点。"
            for job,c in zip(report["jobs"],cells))
        evidence=dict(mode=mode,text=text+"\n"+"\n".join(report["notes"])+status,
                      caption="双方案参数敏感性及逐场景剔除范围")
        if mode=="fixed-policy-grid":
            gains=[c["delta_pp"] for c in cells]
            low=min(c["low_pp"] for c in cells)
            high=max(c["high_pp"] for c in cells)
            mapping=report["detail"].split("，每组",1)[0]
            evidence.update(caption="固定基准策略下的双方案配对敏感性及逐场景剔除范围",
                            summary=f"固定基准策略后（{mapping}），各参数水平的 B−A 命中率差为 {min(gains):.4g} 至 {max(gains):.4g} 个百分点，逐场景剔除总范围为 {low:.4g} 至 {high:.4g} 个百分点。")
            if report.get("worst_case"):
                evidence["text"]+="\n"+worst_case_text(report["worst_case"])
                evidence["summary"]+=f"两方案分别取跨水平最低命中率后，B−A 的差为 {report['worst_case']['delta_pp']:.4g} 个百分点。"
        return evidence
    return dict(mode=mode,text=report["detail"]+"\n"+"\n".join(report["notes"])+status,
                caption="滚动预测窗口选择与留出段噪声扰动检验")


def worst_case_text(metric):
    return (f"两方案各自跨参数水平最低命中数为 A {metric['A_min']}/{metric['count']}、"
            f"B {metric['B_min']}/{metric['count']}，最低命中率差 B−A 为 {metric['delta_pp']:.4g} 个百分点。"
            f"同步移除同一个场景后重新求两方案最低值，差值范围为 {metric['synchronized_low_pp']:.4g} 至 "
            f"{metric['synchronized_high_pp']:.4g} 个百分点，"
            f"{metric['positive_deletions']}/{metric['count']} 次严格为正。")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    draw(json.loads((folder/"input.json").read_text("utf8")), folder)
