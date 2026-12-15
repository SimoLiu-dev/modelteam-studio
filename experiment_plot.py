"""Export paired score distributions and end-to-end solve times for a completed experiment."""
import math
import warnings
from model_plot import style, plt, export_figure, Image, INK, BLUE, RUST, TEAL


def render(prefix,scores,trials,plan):
    style()
    n=len(scores)
    counts=plan["repeats"]
    height=2.35+.54*n
    fig=plt.figure(figsize=(7.3,height),dpi=130)
    try:
        low=0.93/height
        span=1-1.96/height
        left=fig.add_axes([.214,low,.437,span])
        right=fig.add_axes([.74,low,.222,span])
        main=plan["metric"]+" ("+trials[0]["unit"]+")"
        direction="越小越好" if plan["direction"]=="min" else "越大越好"
        for ax,title in [(left,"a   主指标  ·  "+direction),(right,"b   求解耗时")]:
            ax.set_title(title,loc="left",fontsize=10,weight="bold",color=INK,pad=12)
            ax.set_ylim(n-.5,-.5)
            ax.set_yticks(range(n))
            ax.set_yticklabels([row["method"] for row in scores] if ax==left else [])
            ax.set_axisbelow(True)
            ax.grid(axis="x",color="#DFE6EB",lw=.7)
            ax.spines["left"].set_visible(False)
            ax.tick_params(axis="y",length=0,pad=9,labelsize=8)
            ax.locator_params(axis="x",nbins=4)
            ax.margins(x=.12)
        left.set_xlabel(main,fontsize=9,labelpad=7)
        right.set_xlabel("时间 (s)",fontsize=9,labelpad=7)
        right.set_xlim(left=0,right=max(.001,max(t["seconds"] for t in trials)*1.18))
        for i,row in enumerate(scores):
            name=row["method"]
            base=name==plan["methods"][0]
            col=RUST if base else BLUE
            if base:
                for ax in [left,right]:
                    ax.axhspan(i-.46,i+.46,color="#FCF2E6",zorder=-2)
            group=[r for r in trials if r["method"]==name]
            if len(group)!=counts or any(not math.isfinite(t["value"]) for t in group):
                raise ValueError("图表输入缺失")
            offsets=[i+.42*(k/(counts-1)-.5) for k in range(counts)]
            for ax,field,center,color in [(left,"value",row["mean"],col),(right,"seconds",row["seconds"],TEAL)]:
                values=[r[field] for r in group]
                ax.hlines(i,min(values),max(values),color=color,lw=1,zorder=1)
                ax.scatter(values,offsets,s=14,facecolors="white",edgecolors=color,lw=.8,zorder=2)
                ax.scatter([center],[i],s=31,marker="D" if ax==left else "s",c=color,lw=0,zorder=3)
        fig.text(.034,1-.25/height,"配对实验",fontsize=13,weight="bold",color=INK)
        fig.text(.966,1-.25/height,f"{n} 个方案   /   每方案 {counts} 组   /   基线  "+plan["methods"][0],
                 ha="right",fontsize=8.5,color="#445D70")
        fig.text(.034,.085/height,"空心点为各次观测，横线为范围。菱形表示均值，方形表示中位数。耗时含进程启动，不含核验与复跑。",
                 color="#445D70",fontsize=7.8)
        fig.canvas.draw()
        # Categorical row labels are shared by both panels.
        for label in left.get_yticklabels():
            for size in (8,7.5,7,6.5):
                label.set_fontsize(size)
                if label.get_window_extent().x0>=5:
                    break
        fig.canvas.draw()
        if any(label.get_window_extent().x0<0 for label in left.get_yticklabels()):
            raise ValueError("方案名过长，请使用较短英文标识")
        from model_plot import audit_layout
        issues=[msg for _,msg in audit_layout(fig)]
        if issues:
            raise ValueError(" / ".join(issues))
        with warnings.catch_warnings():
            warnings.filterwarnings("error",message="Glyph .* missing.*")
            export_figure(fig,str(prefix),dpi=400,tight=False,grayscale_preview=True)
        with Image.open(str(prefix)+".png") as im:
            im.thumbnail((1160,920))
            im.save(str(prefix)+"_preview.png")
    finally:
        plt.close(fig)
