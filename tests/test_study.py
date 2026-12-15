import csv
import json
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

import solver


@unittest.skipUnless(solver.ENV.is_file(),"需要数值环境")
class Study(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        (self.root/"inputs").mkdir()
        (self.root/"results").mkdir()
        self.source=self.root/"inputs/data.csv"

    def launch(self,family,*extra,fail=False):
        cmd=[solver.ENV,"-X","utf8",solver.ROOT/"study.py","q1","--family",family,
             "--input","inputs/data.csv","--feature","x","--target","y","--unit","件",
             "--metric","rmse","--seed","42",*extra]
        proc=subprocess.run(cmd,cwd=self.root,capture_output=True,encoding="utf8",timeout=45)
        if fail:
            self.assertNotEqual(proc.returncode,0)
            self.assertFalse(list((self.root/"results").iterdir()))
            return
        self.assertEqual(proc.returncode,0,proc.stderr)
        folder=self.root/proc.stdout.strip()
        self.assertTrue((folder/"report.md").exists())
        with (folder/"predictions.csv").open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        info=json.loads((folder/"summary.json").read_text("utf8"))
        loss=math.sqrt(sum((float(r["actual"])-float(r["prediction"]))**2 for r in rows)/len(rows))
        self.assertAlmostEqual(info["test_loss"],loss)
        return info,folder,rows

    def test_regression_no_holdout_selection(self):
        def write(changed):
            self.source.write_text("x,y,z\n"+"".join(f"{i},{2*i+4+changed.get(i+1,0)},1\n" for i in range(60)))
        write({})
        a,path,rows=self.launch("regression","--feature","z")
        self.assertEqual(len(rows),12)
        self.assertEqual(a["alpha"],0.001)
        self.assertGreater(a["effects"][0]["removed_delta"],10)
        self.assertAlmostEqual(a["effects"][1]["removed_delta"],0)
        self.assertAlmostEqual(a["effects"][1]["plus_delta"],0)
        write({int(r["row_id"]):1000 for r in rows})
        b,other,again=self.launch("regression","--feature","z")
        self.assertNotEqual(path,other)
        self.assertTrue(path.exists())
        for key in ("alpha","effects","curve"):
            self.assertEqual(a[key],b[key])
        self.assertGreater(b["test_loss"],900)
        self.assertEqual([r["prediction"] for r in rows],[r["prediction"] for r in again])

    def test_rolling_one_step(self):
        def write(last):
            self.source.write_text("x,y\n"+"".join(f"{i},{i%7 if i<79 else last}\n" for i in range(80)))
        write(2)
        a,_,rows=self.launch("forecast","--period","7","--horizon","14")
        self.assertEqual([int(r["row_id"]) for r in rows],list(range(67,81)))
        write(999)
        b,_,again=self.launch("forecast")
        self.assertEqual(a["curve"],b["curve"])
        self.assertEqual([r["prediction"] for r in rows],[r["prediction"] for r in again])
        self.assertGreater(b["test_loss"],100)

    def test_invalid_inputs(self):
        self.source.write_text("x,y\n"+"".join(f"{i+(i>30)},{i}\n" for i in range(80)))
        self.launch("forecast",fail=True)
        self.launch("regression","--feature","y",fail=True)
        self.launch("regression","--grid","0","1",fail=True)
        self.launch("regression","--grid","3","3",fail=True)
