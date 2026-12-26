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

PLOT_VERSION = 2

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


def draw(report, folder):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":9, "axes.spines.top":False,
                        "axes.spines.right":False, "axes.labelcolor":"#25354b",
                        "axes.grid":True, "grid.alpha":.19, "axes.axisbelow":True,
                        "pdf.fonttype":42})
    fig, (a,b) = plt.subplots(1, 2, figsize=(8.3, 3.4), layout="constrained")
    results = report["results"]
    if report["options"]["mode"] in ("paired","fixed-policy"):
        cells = [results[k] for k in report["jobs"]]
        levels = [float(k.split("=")[-1]) for k in report["jobs"]]
        x = levels
        raptor = report["options"]["mode"]=="fixed-policy" or (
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
    if not source or hash_file(source) != report["sha256"]:
        raise ValueError("科研源表已变化")
    if not ENV.is_file():
        raise ValueError("请先从编程手安装 Python 求解绘图环境")
    # Ignore execution counters when identifying the analysis.
    report = {k:v for k,v in report.items() if k not in ("new","reused","budget","token")}
    content = dict(report=report, review=review, plotVersion=PLOT_VERSION)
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
    if report["options"]["mode"] in ("paired","fixed-policy"):
        for job in report["jobs"]:
            cell=report["results"][job]
            caption += (f"\n{job}，A {cell['A']}/{cell['count']}，B {cell['B']}/{cell['count']}，"
                        f"差值 {cell['delta_pp']:.4g} 个百分点，逐场景剔除范围 "
                        f"{cell['low_pp']:.4g} 至 {cell['high_pp']:.4g} 个百分点。")
    if review:
        label=("补充复评" if review.get("initialReview") else
               "独立复核" if review["decision"]=="通过" else "原始择优实验的独立复核")
        caption += "\n研究假设："+review["proposal"]["hypothesis"]+"\n"+label+"："+review["note"]
        if review["decision"]!="通过":
            caption += ("\n补充复评未通过。仅作为待复核证据。" if review.get("initialReview") else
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
        pointer = root/"results"/f"{q}_research.json"
        if pointer.is_symlink():
            raise ValueError("科研登记路径异常")
        room_io.atomic(pointer, research.encode(manifest))
        return manifest


def current(board, q):
    paths = board.files()
    pointer = paths.get(f"results/{q}_research.json")
    if not pointer:
        return None
    try:
        obj = room_io.read_snapshot(pointer)
        version = obj["version"]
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
        if report["source"] != obj["source"] or report["sha256"] != obj["sourceHash"]:
            return None
        if paths[expected["data"]].read_bytes() != csv_text(report).encode("utf8"):
            return None
        if data["caption"] != obj["caption"] or data["review"] != obj["review"]:
            return None
        return obj
    except (OSError, ValueError, KeyError, TypeError):
        return None


def manuscript_evidence(board, manifest):
    """Use measured data for paper prose; retain the full reviewer transcript in JSON."""
    payload=room_io.read_snapshot(board.project/manifest["files"]["report"])
    report=payload["report"]
    mode=report["options"]["mode"]
    cells=[report["results"][job] for job in report["jobs"]]
    review=manifest["review"]
    status=("独立复核通过。" if review and review["decision"]=="通过" else
            "该实验尚未通过独立复核，结果供进一步核验。")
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
    if mode=="paired":
        text=report["detail"]+"\n"+"\n".join(
            f"{job}：A 命中 {c['A']}/{c['count']}，B 命中 {c['B']}/{c['count']}，"
            f"差值 {c['delta_pp']:.4g} 个百分点，逐场景剔除范围 {c['low_pp']:.4g} 至 {c['high_pp']:.4g} 个百分点。"
            for job,c in zip(report["jobs"],cells))
        return dict(mode=mode,text=text+"\n"+"\n".join(report["notes"])+status,
                    caption="双方案参数敏感性及逐场景剔除范围")
    return dict(mode=mode,text=report["detail"]+"\n"+"\n".join(report["notes"])+status,
                caption="滚动预测窗口选择与留出段噪声扰动检验")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    draw(json.loads((folder/"input.json").read_text("utf8")), folder)
