import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from model_board import Board
from store import MessageStore


class SolverTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "含空格 的项目"
        for folder in ("inputs","src","results"):
            (self.p/folder).mkdir(parents=True)
        self.script = self.p/"src/q1_solve.py"
        self.check = self.p/"src/q1_check.py"
        self.raw = self.p/"inputs/参数.csv"
        self.csv = self.p/"results/q1_results.csv"
        self.raw.write_text("2")
        self.script.write_text(
            "from pathlib import Path\nn=int(Path('inputs/参数.csv').read_text())\n"
            "Path('results/q1_results.csv').write_text('value\\n'+str(n*2)+'\\n')", encoding="utf8")
        self.check.write_text("from pathlib import Path\nassert Path('results/q1_results.csv').read_text().splitlines()[1]=='4'")
        self.store=MessageStore(str(self.p.parent/"chat.jsonl"))
        self.board=Board(self.p,self.p.parent,self.store)
        self.request()

    def test_metric_lower_and_upper_limits(self):
        from solver import validate_metrics
        metric=dict(value=387,unit="对",lower_bound=368,upper_bound=403)
        for value in (368,387,403):
            validate_metrics({"coverage":dict(metric,value=value)})
        validate_metrics({"coverage":dict(value=0,unit="对",lower_bound=0)})
        for update in (dict(value=367),dict(value=404),dict(lower_bound=404),
                       dict(lower_bound=float("nan")),dict(lower_bound=True),dict(typo=0)):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_metrics({"coverage":dict(metric,**update)})

    def request(self):
        self.uid=self.store.add("user","@claude 【第 1 问 · 求解】【Python复现】",channel="q1")["uid"]
        self.summary=self.store.add("claude","【阶段汇总】值为 4",channel="q1")["uid"]

    def run_solver(self,*extra):
        cmd = [sys.executable, "-X", "utf8", str(Path(__file__).resolve().parents[1]/"solver.py"),
               "q1", "--input", "inputs/参数.csv", *extra]
        return subprocess.run(cmd,cwd=self.p,capture_output=True,encoding="utf8")

    def approve(self):
        return self.board.decide(self.uid,self.summary,0,"通过","核算通过",["results/q1_results.csv"])

    def test_success_and_stale(self):
        r=self.run_solver()
        self.assertEqual(r.returncode,0,r.stderr)
        manifest=json.loads((self.p/"results/q1_manifest.json").read_text("utf8"))
        self.assertEqual(manifest["runtime"]["name"],"python")
        self.assertIn("dependencies",manifest["runtime"])
        self.assertEqual(manifest["input_files"][0]["path"],"inputs/参数.csv")
        self.assertTrue(self.board.view()["rows"][0]["solver"]["ok"])
        self.approve()
        self.raw.write_text("3")
        row=self.board.view()["rows"][0]
        self.assertFalse(row["solver"]["ok"])
        self.assertEqual(row["status"],"文件变动")

    def test_old_run_not_current(self):
        self.assertEqual(self.run_solver().returncode,0)
        self.request()
        with self.assertRaises(ValueError):
            self.approve()

    def test_failure_preserves_previous(self):
        self.csv.write_text("old")
        self.check.write_text("raise AssertionError('units')")
        r=self.run_solver()
        self.assertNotEqual(r.returncode,0)
        self.assertIn("units",r.stderr)
        self.assertEqual(self.csv.read_text(),"old")
        with self.assertRaises(ValueError):
            self.approve()

    def test_invalid_table(self):
        self.script.write_text("open('results/q1_results.csv','w').write('x,y\\n2,NaN\\n')")
        self.assertNotEqual(self.run_solver().returncode,0)
        self.assertFalse(self.csv.exists())

    def test_no_output_does_not_reuse(self):
        self.csv.write_text("value\n4")
        self.script.write_text("pass")
        self.assertNotEqual(self.run_solver().returncode,0)
        self.assertEqual(self.csv.read_text(),"value\n4")

    def test_escape(self):
        self.assertNotEqual(self.run_solver("--input","../chat.jsonl").returncode,0)


    def test_checker_must_not_edit_results(self):
        self.check.write_text("open('results/q1_results.csv','w').write('changed')")
        r=self.run_solver()
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(self.csv.exists())

    def test_bad_receipt(self):
        self.assertEqual(self.run_solver().returncode,0)
        report=self.p/"results/q1_run.json"
        log=json.loads(report.read_text("utf8"))
        log["steps"][1]["code"]=1
        report.write_text(json.dumps(log))
        self.assertFalse(self.board.view()["rows"][0]["solver"]["ok"])
        with self.assertRaises(ValueError):
            self.approve()

    def test_reject_nondeterminism(self):
        self.script.write_text("import uuid;open('results/q1_results.csv','w').write('id\\n'+uuid.uuid4().hex)")
        self.check.write_text("pass")
        self.assertNotEqual(self.run_solver().returncode,0)
        self.assertFalse(self.csv.exists())

    def test_checker_metrics_bound_to_verified_results(self):
        with self.check.open("a", encoding="utf8") as f:
            f.write("\nPath('results/q1_metrics.json').write_text("
                    "'{\"max_residual\":{\"value\":1e-15,\"unit\":\"m\",\"upper_bound\":2e-15}}')\n")
        self.assertEqual(self.run_solver().returncode, 0)
        facts = self.board.summary_evidence("q1")
        self.assertEqual(facts["solver"]["metrics"]["max_residual"]["value"], 1e-15)
        self.assertEqual(json.loads((self.p/"results/q1_metrics.json").read_text()),facts["solver"]["metrics"])
        self.csv.write_text("value\n5\n")
        self.assertFalse(self.board.summary_evidence("q1")["solver"]["ok"])

    def test_checker_metrics_over_threshold(self):
        self.check.write_text("from pathlib import Path\n"
                              "Path('results/q1_metrics.json').write_text("
                              "'{\"max_residual\":{\"value\":3e-15,\"unit\":\"m\",\"upper_bound\":2e-15}}')\n")
        self.assertNotEqual(self.run_solver().returncode, 0)
        self.assertFalse(self.csv.exists())

    def test_only_checker_can_supply_metrics(self):
        with self.script.open("a", encoding="utf8") as f:
            f.write("\nPath('results/q1_metrics.json').write_text("
                    "'{\"bogus\":{\"value\":99,\"unit\":\"m\"}}')\n")
        result = self.run_solver()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.board.summary_evidence("q1")["solver"]["metrics"], {})

    def test_editing_receipt_does_not_change_verified_numbers(self):
        self.assertEqual(self.run_solver().returncode, 0)
        path = self.p/"results/q1_run.json"
        record = json.loads(path.read_text("utf8"))
        for change in (dict(rows=88), dict(seed=9), dict(metrics={"bogus":{"value":3,"unit":"m"}})):
            path.write_text(json.dumps(dict(record,**change)),encoding="utf8")
            with self.subTest(field=next(iter(change))):
                self.assertFalse(self.board.summary_evidence("q1")["solver"]["ok"])
