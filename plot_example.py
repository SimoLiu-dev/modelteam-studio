"""Run in the example directory, with AgentChattr on sys.path."""
from pathlib import Path
import itertools
import json
import sys
sys.path.insert(0,str(Path.home()/"Documents/Codex/AgentChattr"))
from model_plot import style, publish, plt, BLUE, INK, TEAL, RUST, GOLD, fingerprint
import pandas as pd

style()
items = pd.read_csv("inputs/items.csv").set_index("id")
solved = pd.read_csv("results/q1_results.csv")
files = ["inputs/items.csv","results/q1_results.csv"]
run=json.loads(Path("results/q1_run.json").read_text("utf8"))
assert run["status"]=="ok" and all(fingerprint(Path(p))==run["hashes"][p] for p in files)
points=[]
for bits in itertools.product([0,1],repeat=len(items)):
    group=items.loc[[bool(b) for b in bits]]
    points.append(("".join(group.index),int(group.weight.sum()),int(group.value.sum())))
def winners(c):
    best=max(v for _,w,v in points if w<=c)
    return sorted((k,w,v) for k,w,v in points if w<=c and v==best)
cap=10
opt=winners(cap)
assert opt==sorted(solved.itertuples(index=False,name=None)) and len(opt)==2
caps=list(range(6,15))
profits=[winners(c)[0][2] for c in caps]
best=opt[0][2]
fig=plt.figure(figsize=(7.1,5.05),dpi=130)
def title(x,y,n,s):
    fig.text(x,y,n,color=TEAL,weight="bold",fontsize=11)
    fig.text(x+.039,y,s,weight="bold",fontsize=10)
fig.text(.056,.92,f"容量 {cap} kg 时，两种组合均获得 {best} 元最高收益",fontsize=15,weight="bold")
fig.text(.056,.87,f"0–1 背包     /     {len(items)} 件物品，每件最多选一次     /     穷举 {len(points)} 种组合，{sum(w<=cap for _,w,_ in points)} 种满足容量约束",fontsize=8.6,color="#456177")
title(.056,.788,"a","单件物品的重量与收益")
title(.54,.788,"b","容量变化对最高收益的影响")
a=fig.add_axes([.126,.485,.302,.255])
a.scatter(items.weight,items.value,s=36,c=BLUE,linewidths=.7,edgecolors=INK,zorder=3)
for k,row in items.iterrows():
    a.annotate(k,(row.weight,row.value),xytext=(6,1),textcoords="offset points",fontsize=8.5,weight="bold")
a.set(xlabel="重量（kg）",ylabel="收益（元）",xlim=(1.6,6.75),ylim=(1.5,12.5),xticks=items.weight,yticks=[3,6,9,12])
a.grid(axis="y")
b=fig.add_axes([.613,.485,.332,.255])
b.step(caps,profits,where="post",color=TEAL,marker="o",mfc="white",ms=4)
b.axvline(cap,color=RUST,ls="--",lw=.9)
b.plot(cap,best,"D",color=RUST,ms=5)
b.annotate(f"{best} 元",(cap,best),xytext=(-31,9),textcoords="offset points",color=RUST,weight="bold",fontsize=8.5)
b.set(xlabel="容量（kg）",ylabel="最高收益（元）",xticks=caps[::2],ylim=(min(profits)-1,max(profits)+1),yticks=[12,16,20,24])
b.grid(axis="y")
title(.056,.345,"c","两种最优组合的收益构成")
c=fig.add_axes([.144,.165,.783,.143])
colors=dict(zip(items.index,[INK,BLUE,TEAL,GOLD,"#244768"]))
for i,(name,kg,val) in enumerate(opt):
    start=0
    for k in name:
        v=int(items.loc[k,"value"])
        c.barh(i,v,left=start,height=.79,color=colors[k],edgecolor="white",lw=1.4)
        c.text(start+v/2,i,f"{k}   {v}",ha="center",va="center",color=INK if colors[k]==GOLD else "white",fontsize=9,weight="bold")
        start+=v
    c.text(-.25,i,name,va="center",ha="right",weight="bold",fontsize=9)
    c.text(val+.25,i,f"{kg} kg",va="center",fontsize=8)
c.set(xlim=(0,best),ylim=(1.5,-.5))
c.axis("off")
fig.text(.056,.089,"条内数字为单件收益（元）。阶梯图按整数容量计算，容量增加不一定带来更高收益。",fontsize=8,color="#41586A")
fig.text(.056,.043,"数据来源  /  合成测试数据 items.csv     ·     动态规划求解，独立枚举核对",color="#53697A",fontsize=7.7)
rows=[["a",k,r.weight,r.value] for k,r in items.iterrows()]+[["b","最优",x,y] for x,y in zip(caps,profits)]+[["c",k,w,v] for k,w,v in opt]
publish(fig,"result_q1_capacity",claim=f"{cap} kg 容量下有两种最优组合，收益均为 {best} 元",
        note="a 单件，b 容量上界，c 最优组合。重量单位 kg，收益单位元。",sources=files+["src/q1_plot.py"],
        data=pd.DataFrame(rows,columns=["panel","items","weight_or_capacity_kg","value_yuan"]))
