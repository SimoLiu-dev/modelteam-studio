"""Shared figure styling and audited export for the modeling room."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import tempfile
import warnings

os.environ.setdefault("MPLBACKEND","Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.container import BarContainer
from matplotlib.font_manager import fontManager
from PIL import Image

INK, BLUE, TEAL, GOLD, RUST = "#142F46","#1465A7","#007B73","#F1BC53","#B54A22"
PALETTE = [BLUE, RUST, TEAL, "#7353A5","#A55D83", GOLD]


def style():
    available={f.name for f in fontManager.ttflist}
    fonts=[f for f in ("Microsoft YaHei","Noto Sans CJK SC","Source Han Sans SC","SimHei","SimSun") if f in available][:1]+["DejaVu Sans"]
    mpl.rcParams.update({"font.family":fonts,"font.size":9,"pdf.fonttype":42,"svg.fonttype":"path",
        "text.color":INK,"axes.labelcolor":INK,"axes.edgecolor":"#8394A4","axes.spines.top":False,
        "axes.spines.right":False,"axes.linewidth":.65,"axes.labelsize":9,"axes.titlesize":10,
        "axes.prop_cycle":mpl.cycler(color=PALETTE),"xtick.color":"#42576A","ytick.color":"#42576A",
        "xtick.labelsize":8,"ytick.labelsize":8,"xtick.major.size":3,"ytick.major.size":3,
        "lines.linewidth":1.65,"grid.color":"#DCE4E9","grid.linewidth":.6,"axes.axisbelow":True,
        "legend.frameon":False,"savefig.bbox":None,"figure.facecolor":"white","axes.facecolor":"white"})


def audit_layout(fig):
    """Inspect visible text after rendering. Hidden ticks can be outside the plot."""
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    issues=[]
    texts=list(fig.texts)
    for legend in fig.legends:
        texts.extend(legend.get_texts())
    for ax in fig.axes:
        if not ax.get_visible() or not ax.axison:
            continue
        for axis in (ax.xaxis,ax.yaxis):
            lo,hi=sorted(axis.get_view_interval())
            visible=[t.label1 for t in axis.get_major_ticks() if lo<=t.get_loc()<=hi and t.label1.get_visible()]
            texts.extend(visible)
            labels=[v.get_window_extent(renderer) for v in visible if v.get_text()]
            if any(a.overlaps(b) for i,a in enumerate(labels) for b in labels[i+1:]):
                issues.append(("ticks","刻度文字重叠，请减少刻度或加宽画布"))
    for ax in fig.axes:
        if ax.get_visible():
            texts.extend(ax.texts)
            if ax.axison:
                texts.extend([ax.title,ax.xaxis.label,ax.yaxis.label,ax.xaxis.offsetText,ax.yaxis.offsetText])
            if ax.get_legend() is not None:
                texts.extend(ax.get_legend().get_texts())
    bounds=fig.bbox.padded(1)
    for obj in texts:
        if not obj.get_visible() or not obj.get_text().strip():
            continue
        box=obj.get_window_extent(renderer)
        if not bounds.contains(box.x0,box.y0) or not bounds.contains(box.x1,box.y1):
            issues.append(("crop","文字超出画布："+obj.get_text()[:30]))
    return issues


def export_figure(fig,prefix,*,dpi,tight=False,grayscale_preview=True):
    files=[]
    for ext in ("svg","pdf","png"):
        dest=Path(prefix+"."+ext)
        metadata = {"CreationDate":None} if ext=="pdf" else {}
        fig.savefig(dest,dpi=dpi,bbox_inches="tight" if tight else None,facecolor="white",metadata=metadata)
        files.append(dest)
    if grayscale_preview:
        gray=Path(prefix+"_grayscale.png")
        with Image.open(files[-1]) as im:
            im.convert("L").save(gray,dpi=(dpi,dpi))
        files.append(gray)
    return files


def validate(fig):
    problems = [msg for _,msg in audit_layout(fig)]
    for ax in fig.axes:
        if not ax.axison or not ax.get_visible():
            continue
        if not ax.get_xlabel() or not ax.get_ylabel():
            problems.append("坐标轴缺少名称或单位说明")
        for obj in ax.containers:
            if isinstance(obj,BarContainer):
                lo,hi = sorted(ax.get_ylim() if obj.orientation=="vertical" else ax.get_xlim())
                if not lo<=0<=hi:
                    problems.append("柱状图的数值轴须包含零点")
        for line in ax.lines:
            if not np.isfinite(line.get_xydata()).all():
                problems.append("折线中存在非有限值，请显式处理缺失或分段")
    if problems:
        raise ValueError("\n".join(problems))


def fingerprint(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def compare_result(data, source, keys, columns):
    """Verify plotted rows against the supplied result table, allowing subsets."""
    import pandas as pd
    if not keys or not columns or set(keys)&set(columns):
        raise ValueError("请提供独立的键和数值列")
    fields=[*keys,*columns]
    if len(set(fields))!=len(fields) or set(fields)-set(data.columns):
        raise ValueError("绘图表缺少核验列或列名重复")
    ref=pd.read_csv(source,encoding="utf-8-sig",usecols=fields)
    if ref[keys].isna().any().any() or data[keys].isna().any().any():
        raise ValueError("关联键含缺失值")
    joined=data[fields].merge(ref,on=keys,how="left",validate="many_to_one",suffixes=("","_expected"))
    for col in columns:
        x=joined[col].to_numpy(dtype=float)
        y=joined[col+"_expected"].to_numpy(dtype=float)
        if not (np.isfinite(x).all() and np.isfinite(y).all() and np.allclose(x,y,rtol=1e-10,atol=1e-12)):
            raise ValueError("找不到结果行或数值不一致："+col)
    return dict(keys=keys,columns=columns,rows=len(joined),rtol=1e-10,atol=1e-12)


def publish(fig, name, *, claim, note, sources, data, dpi=400, match=None, summary=None):
    """data is a pandas DataFrame of plotted values, sources are project-relative paths."""
    if not re.fullmatch(r"(raw|process|result)_q[1-9]\d{0,2}_[a-z0-9_]{1,48}",name):
        raise ValueError("图名示例 result_q1_capacity")
    if not claim.strip() or not note.strip() or not sources or not 300<=dpi<=600:
        raise ValueError("必须注明结论、计算口径、来源及 300–600 dpi")
    if data.empty or data.isna().any().any() or not np.isfinite(data.select_dtypes("number").to_numpy(dtype=float)).all():
        raise ValueError("绘图表为空或含未处理的缺失值、无穷值")
    base=Path.cwd().resolve()
    folder=base/"figures"
    folder.mkdir(exist_ok=True)
    if folder.resolve()!=folder:
        raise ValueError("请使用项目内的 figures 目录")
    paths=[Path(p).resolve() for p in sources]
    if any(not p.is_relative_to(base) or not p.is_file() for p in paths):
        raise ValueError("数据来源须为本项目中的实际文件")
    hashes={p.relative_to(base).as_posix():fingerprint(p) for p in paths}
    verification=None
    if match is not None and summary is not None:
        raise ValueError("逐行图和摘要图须分别发布")
    if match is not None:
        source=Path(match["source"]).resolve()
        if source not in paths or source.suffix.lower()!=".csv":
            raise ValueError("核对表必须是 sources 中的 CSV")
        verification=compare_result(data,source,match["keys"],match["columns"])
        verification["source"]=source.relative_to(base).as_posix()
    validate(fig)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        prefix=Path(tmp)/name
        with warnings.catch_warnings():
            warnings.filterwarnings("error",message="Glyph .* missing.*")
            files=export_figure(fig,str(prefix),dpi=dpi,tight=False,grayscale_preview=True)
        if len(files)!=4:
            raise ValueError("导出格式不全")
        data.to_csv(str(prefix)+".csv",index=False,encoding="utf-8-sig")
        if summary is not None:
            from summary_chart import check
            source = Path(summary["source"]).resolve()
            if source not in paths or source.suffix.lower()!=".csv":
                raise ValueError("摘要图必须绑定 sources 中的求解表")
            count = check(source,prefix.with_suffix(".csv"),summary["plan"])
            verification = dict(kind="paired_binary",source=source.relative_to(base).as_posix(),
                                plan=summary["plan"],rows=count)
        for suffix in ("","_grayscale"):
            with Image.open(str(prefix)+suffix+".png") as im:
                im.thumbnail((1160,960))
                im.save(str(prefix)+suffix+"_preview.png")
        if any(fingerprint(base/key)!=value for key,value in hashes.items()):
            raise ValueError("出图期间来源文件发生变动")
        outputs=list(Path(tmp).iterdir())
        report=dict(verification=verification,claim=claim,note=note,dpi=dpi,rows=len(data),sources=hashes,
                    outputs={"figures/"+p.name:fingerprint(p) for p in outputs})
        prefix.with_suffix(".json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        for file in outputs+[prefix.with_suffix(".json")]:
            stage=folder/("."+Path(tmp).name+file.name)
            shutil.copyfile(file,stage)
            stage.replace(folder/file.name)
    return report
