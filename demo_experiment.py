"""Create a new self-contained forecasting example. Never overwrites an existing project."""
import csv
import json
import math
from pathlib import Path
import random
import sys
import subprocess

METHODS = {
    "last": "    return past[-1]",
    "moving": "    return sum(past[-7:])/7",
    "trend": """    y = past[-7:]
    slope = sum((i-3)*v for i,v in enumerate(y))/28
    return sum(y)/7 + slope*4""",
    "seasonal": "    return past[-7]",
}

ALGORITHM = '''"""One-step forecast. Uses only observations strictly before the prediction day."""
import csv
import os
import sys


def predict(past):
{method}


if "--smoke" in sys.argv:
    assert predict([4.0]*7)==4.0
else:
    with open("inputs/history.csv", encoding="utf8") as f:
        demand = [float(row["demand"]) for row in csv.DictReader(f)]
    start = 28 + int(os.environ["MODEL_SEED"]) % 10
    with open("results/q1_results.csv", "w", newline="", encoding="utf8") as f:
        out = csv.writer(f)
        out.writerow(["day","prediction"])
        for day in range(start,start+14):
            out.writerow([day, predict(demand[:day])])
'''

SCORER = '''"""Shared independent MAE scorer for the 14-day rolling evaluation."""
import csv
import json
import math
import os

with open("inputs/history.csv", encoding="utf8") as f:
    actual = {int(r["day"]):float(r["demand"]) for r in csv.DictReader(f)}
with open("results/q1_results.csv",encoding="utf8") as f:
    rows = list(csv.DictReader(f))
start = 28 + int(os.environ["MODEL_SEED"]) % 10
days = [int(r["day"]) for r in rows]
if days != list(range(start,start+14)):
    raise ValueError("wrong evaluation window")
predictions = [float(r["prediction"]) for r in rows]
if any(not math.isfinite(x) or x<0 for x in predictions):
    raise ValueError("invalid demand")
mae = math.fsum(abs(actual[d]-p) for d,p in zip(days,predictions))/len(days)
with open("results/q1_metrics.json","w",encoding="utf8") as f:
    json.dump({"mae":{"value":mae,"unit":"件"}},f)
'''


def create(root):
    root.mkdir()
    for folder in ("src","results","figures","review","inputs"):
        (root/folder).mkdir()
    rng=random.Random(7)
    with (root/"inputs/history.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(("day","demand"))
        for day in range(56):
            writer.writerow((day,round(90+.45*day+10*math.sin(2*math.pi*day/7)+rng.gauss(0,1.5))))
    for name,body in METHODS.items():
        (root/f"src/q1_algo_{name}.py").write_text(ALGORITHM.format(method=body),encoding="utf8")
    (root/"src/q1_score.py").write_text(SCORER,encoding="utf8")
    (root/"示例说明.md").write_text(
        "# 日需求预测 · 合成数据\n\n在第 1 问勾选 history.csv，选择多方案对比、时间预测。"
        "输入 last moving trend seasonal，主指标 mae，越小越好，首个种子 42，重复 5 次，勾选对比图。\n\n"
        "依次为前一日、过去七日均值、过去七日线性外推和上周同日。每组从第 28 + 种子模 10 天开始，"
        "预测连续 14 天，每天预测后才加入当天实际需求。各组窗口重叠，不能视为独立样本或据此宣称显著性。"
        "该数据刻意设置周周期与趋势，仅演示工具，不代表实际业务。",encoding="utf8")


def configure(root,state):
    import model_room
    data=model_room.prepare(root,state)
    settings=dict(goal="示例说明.md 中的合成日需求预测。按相同的滚动窗口比较已有四个方案，约束预测非负，单位为件。"
                       "先审阅现有脚本并复跑，不改动输入和评分规则。区分运行时间与预测表现，窗口重叠不做显著性声明。",
                  seed=42,timeout=300,inputs=["inputs/history.csv"],formula=False,
                  experiment=dict(family="forecast",methods=list(METHODS),metric="mae",direction="min",repeats=5,chart=True))
    with (data/"programmer-q1.json").open("x",encoding="utf8") as f:
        json.dump(dict(revision=1,config=settings),f,ensure_ascii=False)
    return settings


def run_example(root,state):
    import experiments
    from solver import ROOT, ENV
    if not ENV.is_file():
        raise ValueError("请先安装编程手 Python 环境")
    create(root)
    config=configure(root,state)
    subprocess.run([ENV,"-X","utf8",ROOT/"experiments.py",*experiments.arguments("q1",config)],
                   cwd=root,check=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL,timeout=300,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return root


if __name__=="__main__":
    create(Path(sys.argv[1]))
