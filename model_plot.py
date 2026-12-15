"""Shared figure styling and audited export for the modeling room."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import warnings

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/".venv/model-python/figure"))
os.environ.setdefault("MPLBACKEND","Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.container import BarContainer
from setup_style import setup_style
from visual_qa import audit_layout
from export_figure import export_figure
from PIL import Image

INK, BLUE, TEAL, GOLD, RUST = "#142F46","#1465A7","#007B73","#F1BC53","#B54A22"
PALETTE = [BLUE, RUST, TEAL, "#7353A5","#A55D83", GOLD]


def style():
    setup_style(journal="general",lang="zh",use_sciplots=False,constrained_layout=False)
    mpl.rcParams.update({"font.family":["Microsoft YaHei","DejaVu Sans"],"font.size":9,
        "text.color":INK,"axes.labelcolor":INK,"axes.edgecolor":"#8394A4","axes.spines.top":False,
        "axes.spines.right":False,"axes.linewidth":.65,"axes.labelsize":9,"axes.titlesize":10,
        "axes.prop_cycle":mpl.cycler(color=PALETTE),"xtick.color":"#42576A","ytick.color":"#42576A",
        "xtick.labelsize":8,"ytick.labelsize":8,"xtick.major.size":3,"ytick.major.size":3,
        "lines.linewidth":1.65,"grid.color":"#DCE4E9","grid.linewidth":.6,"axes.axisbelow":True,
        "legend.frameon":False,"savefig.bbox":None,"figure.facecolor":"white","axes.facecolor":"white"})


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


def publish(fig, name, *, claim, note, sources, data, dpi=400, match=None):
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
