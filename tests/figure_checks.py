"""Run with the numerical environment from the repository root."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model_plot import style,plt,audit_layout,export_figure,Image,validate

style()
fig,ax=plt.subplots(figsize=(5,3),layout="constrained")
ax.plot([0,1],[1,2])
ax.set(xlabel="Day",ylabel="Cost (USD)")
validate(fig)
label=fig.text(1.2,.4,"clipped")
assert any(kind=="crop" for kind,_ in audit_layout(fig))
label.remove()
ax.set_xticks([.5,.501],["close","closer"])
assert any(kind=="ticks" for kind,_ in audit_layout(fig))
ax.set_xticks([0,1])
with tempfile.TemporaryDirectory() as d:
    files=export_figure(fig,str(Path(d)/"plot"),dpi=300)
    assert len(files)==4 and all(p.stat().st_size>100 for p in files)
    with Image.open(files[-1]) as gray,Image.open(files[-2]) as color:
        assert gray.mode=="L" and gray.size==color.size
plt.close(fig)
print("OK: layout, vector exports and grayscale")
