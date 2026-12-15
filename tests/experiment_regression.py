"""Run with the numerical Python. Verify forecasts against closed-form univariate fits."""
import csv
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as base:
        project=Path(base)
        for folder in ("inputs","src","results","review","figures"):
            (project/folder).mkdir()
        randomizer=random.Random(832)
        x=[randomizer.uniform(-8,8) for _ in range(40)]
        y=[4+2*v for v in x]
        with (project/"inputs/example.csv").open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f)
            writer.writerow(["输入 A","目标"])
            writer.writerows(zip(x,y))
        args=["q2","--family","regression","--input","inputs/example.csv","--methods","mean","ols","ridge"]
        for tool,extra in [("starter.py",["--target=目标","--feature=输入 A","--unit=m"]),
                           ("experiments.py",["--metric","rmse","--direction","min","--repeats","3"])]:
            proc=subprocess.run([sys.executable,"-X","utf8",ROOT/tool,*args,*extra],cwd=project,capture_output=True,timeout=120)
            assert proc.returncode==0,proc.stderr.decode("utf8",errors="replace")
        record=json.loads((project/"results/q2_experiment.json").read_text("utf8"))
        assert len(record["trials"])==9
        for trial in record["trials"]:
            seed=trial["seed"]
            ids=list(range(40))
            random.Random(seed).shuffle(ids)
            train=ids[:32]
            test=sorted(ids[32:])
            mean=sum(x[i] for i in train)/len(train)
            # Training-standardized ridge with penalty 1 shrinks slope by n/(n+1).
            slope={"mean":0,"ols":2,"ridge":2*32/33}[trial["method"]]
            expected=[4+2*mean+slope*(x[i]-mean) for i in test]
            error=math.sqrt(sum((val-y[i])**2 for val,i in zip(expected,test))/8)
            with (project/f"results/q2_trial_{trial['method']}_{seed}.csv").open(encoding="utf8") as f:
                actual=list(csv.DictReader(f))
            assert [int(row["row_id"])-1 for row in actual]==test
            assert max(abs(float(row["prediction"])-v) for row,v in zip(actual,expected))<1e-10
            assert math.isclose(error,trial["value"],abs_tol=1e-10)
        print("PASS · 3 methods x 3 splits, 72 predictions and 9 RMSEs independently recomputed")


if __name__=="__main__":
    main()
