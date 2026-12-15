"""Independent checks of the synthetic forecast benchmark, run on an existing demo."""
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys


def verify(root):
    def read(path):
        with (root/path).open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))
    data=[float(row["demand"]) for row in read("inputs/history.csv")]
    results=read("results/q1_trials.csv")
    manifest=json.loads((root/"results/q1_experiment.json").read_text("utf8"))
    assert len(results)==20 and manifest["status"]=="ok"
    for name,sha in manifest["hashes"].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==sha
    errors={}
    for row in results:
        m,s=row["method"],int(row["seed"])
        preds=read(f"results/q1_trial_{m}_{s}.csv")
        start=28+s%10
        assert [int(r["day"]) for r in preds]==list(range(start,start+14))
        total=0
        for r in preds:
            i=int(r["day"])
            window=data[i-7:i]
            value={"last":data[i-1],"seasonal":data[i-7],"moving":statistics.mean(window),
                   "trend":sum(w*y for w,y in zip([-2,-1,0,1,2,3,4],window))/7}[m]
            assert math.isclose(float(r["prediction"]),value,abs_tol=1e-10)
            total+=abs(value-data[i])
        score=total/14
        assert math.isclose(float(row["value"]),score,abs_tol=1e-10)
        assert row["value"]==row["rescored"] and row["sha256"]==row["replay"]
        errors[m,s]=score
    assert len(errors)==20
    summary=read("results/q1_comparison.csv")
    assert [r["method"] for r in summary]==["seasonal","last","moving","trend"]
    for r in summary:
        vals=[errors[r["method"],i] for i in range(42,47)]
        assert math.isclose(statistics.mean(vals),float(r["mean"]),abs_tol=1e-10)
        assert math.isclose(statistics.stdev(vals),float(r["sd"]),abs_tol=1e-10)
        assert sum(errors["last",s]>errors[r["method"],s] for s in range(42,47))==int(r["wins"])
    print("PASS · 280 forecasts, 20 MAEs, 4 summaries and",len(manifest["hashes"]),"file hashes")


if __name__=="__main__":
    verify(Path(sys.argv[1]))
