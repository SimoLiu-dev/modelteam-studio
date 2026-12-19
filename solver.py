"""Local CLI for trusted Python modeling code. Never called by a web request."""
import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv/solver/Scripts/python.exe"
PHASES = ("小样本", "正式求解", "核验")
MARKER = "【Python复现】"

HINTS = {
    "SyntaxError":"检查语法、括号和全角符号",
    "IndentationError":"检查代码块缩进",
    "TabError":"统一空格与制表符",
    "AssertionError":"复算边界、约束与单位，保留原断言",
    "KeyError":"核对输入列名、分隔符与关联键",
    "ValueError":"检查类型转换、缺失值和数组形状",
    "IndexError":"检查空样本、下标与边界",
    "NameError":"检查变量定义与导入",
    "TypeError":"核对参数数量和类型",
    "ModuleNotFoundError":"核对编程手环境与声明的依赖",
    "FileNotFoundError":"检查 --input 和相对路径",
    "UnicodeDecodeError":"核对文件编码，保留原始附件",
    "ZeroDivisionError":"检查零分母与退化算例",
    "OverflowError":"检查数值尺度与运算范围",
    "TimeoutExpired":"检查循环终止条件，先缩小算例",
}


def diagnostic_text(diag):
    if not isinstance(diag,dict) or str(diag.get("kind")) not in HINTS:
        return ""
    kind=str(diag["kind"])
    line=diag.get("line")
    where=f"第 {line} 行 · " if type(line) is int and 0<line<=10000000 else ""
    return where+kind+" · "+HINTS[kind]


def run_step(cmd,log,**kwargs):
    # Keep stderr out of receipts and chat. Only classify allowlisted exception names and line numbers.
    with tempfile.TemporaryFile() as err:
        try:
            result=subprocess.run(cmd,stderr=err,**kwargs)
        except subprocess.TimeoutExpired:
            log["diagnostic"]={"kind":"TimeoutExpired"}
            raise
        err.seek(max(0,err.tell()-32768))
        tail=err.read().decode("utf8","replace")
        if tail:
            sys.stderr.write(tail)
        if result.returncode:
            lines=re.findall(r'File "[^"\n]*[/\\]'+re.escape(Path(cmd[4]).name)+r'", line (\d{1,8})',tail)
            kinds=re.findall(r"^([A-Za-z]+Error)(?::|$)",tail,re.M)
            if kinds and kinds[-1] in HINTS:
                log["diagnostic"]=dict(kind=kinds[-1],line=int(lines[-1]) if lines else None)
        return result


def task_id(q, inputs, seed, timeout, hashes):
    """Bind a requested run to its input versions and numeric settings."""
    payload = [q, sorted((name, hashes[name]) for name in inputs), seed, timeout]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()[:20]


def invocation(q, inputs=(), seed=42, timeout=300):
    parts = [str(ENV), str(ROOT/"solver.py"), q, "--seed", str(seed), "--timeout", str(timeout)]
    for name in inputs:
        parts.extend(["--input", name])
    return "& " + " ".join("'" + s.replace("'", "''") + "'" for s in parts)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def atomic(path, data):
    tmp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def csv_rows(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("未生成本轮结果表 " + path.name)
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f, strict=True)
        columns = [x.strip() for x in next(rows, [])]
        if not columns or not all(columns) or len(columns) != len(set(columns)):
            raise ValueError("CSV 表头为空或重复")
        count = 0
        for count, row in enumerate(rows, 1):
            if len(row) != len(columns) or not any(x.strip() for x in row):
                raise ValueError(f"CSV 第 {count+1} 行列数错误或整行为空")
            for cell in row:
                try:
                    val = float(cell)
                except ValueError:
                    continue
                if not math.isfinite(val):
                    raise ValueError(f"CSV 第 {count+1} 行出现非有限值")
        if not count:
            raise ValueError("CSV 没有数据行")
        return count


def validate_metrics(data):
    """Validate optional metrics reported by the independent checker."""
    if not isinstance(data, dict) or not 1 <= len(data) <= 20:
        raise ValueError("核验指标须包含 1–20 项")
    for name, metric in data.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,59}", name):
            raise ValueError("核验指标名称不合法")
        if not isinstance(metric, dict) or not (
            {"value","unit"} <= metric.keys() <= {"value","unit","lower_bound","upper_bound"}
        ):
            raise ValueError("核验指标须有 value 和 unit，可选 lower_bound、upper_bound")
        unit = metric["unit"]
        if not isinstance(unit, str) or not re.fullmatch(r"[\w /.*^%°−-]{1,30}", unit):
            raise ValueError("核验指标单位不合法")
        for field in ("value", "lower_bound", "upper_bound"):
            if field in metric and (type(metric[field]) not in (int, float)
                                    or not math.isfinite(metric[field])):
                raise ValueError("核验指标必须是有限数值")
        if "lower_bound" in metric and metric["value"] < metric["lower_bound"]:
            raise ValueError("核验指标低于下限：" + name)
        if "upper_bound" in metric and metric["value"] > metric["upper_bound"]:
            raise ValueError("核验指标超过上限：" + name)
    return data


def checked_file(root, name):
    p = root / name
    if (not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root)
            or p.parent.is_junction() or p.parent.is_symlink()):
        raise ValueError("文件缺失或位于项目外：" + name)
    return p


def child_env(work,seed):
    env = {k:v for k,v in os.environ.items() if not re.search(
        "TOKEN|PASSWORD|SECRET|API_KEY|^ANTHROPIC|^AGENTCHATTR|^PYTHONPATH|^PYTHONHOME", k, re.I)}
    env.update(PYTHONHASHSEED=str(seed), MODEL_SEED=str(seed),
               PYTHONUTF8="1", MPLBACKEND="Agg", MPLCONFIGDIR=str(work/".mpl"))
    return env


def execute(args):
    q = args.question
    root = Path.cwd().resolve()
    target = root / "results"
    if not target.is_dir() or target.is_symlink() or target.is_junction():
        raise ValueError("项目根目录须包含本地 results 目录")
    output = f"results/{q}_results.csv"
    receipt = target / f"{q}_run.json"
    manifest = target / f"{q}_manifest.json"
    scripts = [f"src/{q}_solve.py", f"src/{q}_check.py"]
    started = time.time()
    log = dict(question=q, started=started, status="running", steps=[], phase="准备")
    atomic(receipt, log)
    try:
        inputs = []
        for name in args.input:
            p = Path(name)
            if len(p.parts)!=2 or p.parts[0]!="inputs" or ":" in name or p.name in (".",".."):
                raise ValueError("--input 只接受 inputs/ 下的文件")
            inputs.append(p.as_posix())
        files = {name:checked_file(root,name) for name in scripts+inputs}
        hashes = {name:digest(path) for name,path in files.items()}
        command = invocation(q,inputs,args.seed,args.timeout)
        with tempfile.TemporaryDirectory(dir=root, prefix=".solve-") as folder, \
             tempfile.TemporaryDirectory(dir=root, prefix=".check-") as checker_folder:
            work = Path(folder)
            checker = Path(checker_folder)
            for subdir in ("src","results","inputs"):
                (work/subdir).mkdir()
            for name,path in files.items():
                shutil.copyfile(path,work/name)
            env = child_env(work,args.seed)
            table = work / output
            for index,phase in enumerate(PHASES):
                log["phase"] = phase
                atomic(receipt, log)
                cmd = [sys.executable,"-B","-X","utf8",scripts[int(index==2)]]
                if index == 0:
                    cmd.append("--smoke")
                tick = time.monotonic()
                print(f"[{phase}] {cmd[4:]}",flush=True)
                # The checker sees only its own code, declared inputs and the new CSV.
                if index == 2:
                    for subdir in ("src","results","inputs"):
                        (checker/subdir).mkdir()
                    for name in [scripts[1], *inputs, output]:
                        source = checked_file(work,name) if name == output else files[name]
                        shutil.copyfile(source,checker/name)
                        if digest(checker/name) != hashes[name]:
                            raise ValueError("核验前文件已变化，请重跑")
                result = run_step(cmd, log, cwd=checker if index==2 else work,
                                        env=dict(env,MPLCONFIGDIR=str(checker/".mpl")) if index==2 else env,
                                        timeout=args.timeout,
                                        stdin=subprocess.DEVNULL)
                step = dict(phase=phase, code=result.returncode, seconds=round(time.monotonic()-tick,3))
                log["steps"].append(step)
                if result.returncode:
                    raise ValueError(f"{phase}退出码 {result.returncode}，请检查上方错误信息")
                if index==0:
                    if table.exists():
                        table.unlink()
                if index==1:
                    log["rows"] = csv_rows(table)
                    hashes[output] = digest(table)
            metrics_name = f"results/{q}_metrics.json"
            if any(digest(checked_file(checker,name)) != hashes[name] for name in [scripts[1], *inputs, output]):
                raise ValueError("核验脚本改动了代码、输入副本或结果表")
            if (checker / metrics_name).exists():
                metrics_file = checked_file(checker, metrics_name)
                if metrics_file.stat().st_size > 16000:
                    raise ValueError("核验指标文件过大")
                log["metrics"] = validate_metrics(json.loads(metrics_file.read_text("utf-8-sig")))
            # Re-run from clean inputs without sharing caches or prior output.
            log["phase"] = "独立复跑"
            atomic(receipt, log)
            with tempfile.TemporaryDirectory(dir=root, prefix=".replay-") as other:
                clean = Path(other)
                for subdir in ("inputs","src","results"):
                    (clean/subdir).mkdir()
                for name,path in files.items():
                    shutil.copyfile(path,clean/name)
                again = dict(env,MPLCONFIGDIR=str(clean/".mpl"))
                tick=time.monotonic()
                run_step([sys.executable,"-B","-X","utf8",scripts[0]],log,cwd=clean,
                         env=again,timeout=args.timeout,stdin=subprocess.DEVNULL).check_returncode()
                replay_hash=digest(checked_file(clean,output))
                if replay_hash != hashes[output]:
                    log["mismatch"] = True
                    raise ValueError("独立复跑结果不一致，请固定随机种子并移除计时列")
                log["replay"]={"sha256":replay_hash,"seconds":round(time.monotonic()-tick,3)}
            log["phase"] = "校验文件"
            if any(digest(checked_file(work,name))!=sha for name,sha in hashes.items()):
                raise ValueError("执行期间代码、输入副本或结果被改动")
            if any(digest(path)!=hashes[name] for name,path in files.items()):
                raise ValueError("原始输入或代码在运行时已变动，请重跑")
            deps = {d.metadata["Name"]:d.version for d in importlib.metadata.distributions() if d.metadata["Name"]}
            data = dict(schema_version=1,random_seed=args.seed,key_parameters=dict(question=q,timeout=args.timeout),
                        command=command,input_files=[],runtime=dict(name="python",version=platform.python_version(),
                        platform=platform.platform(),dependencies=deps))
            for name in inputs:
                path=checked_file(root,name)
                if digest(path) != hashes[name]:
                    raise ValueError("输入文件版本不一致")
                data["input_files"].append(dict(path=name,sha256=hashes[name],size_bytes=path.stat().st_size))
            data["artifacts"] = dict(hashes)
            data["checker"] = {"rows":log["rows"], "metrics":log.get("metrics",{})}
            # The private work directory on Windows has owner-only inheritance.
            # Create a fresh file beside the destination before the atomic rename.
            published = target / ("." + uuid.uuid4().hex + ".csv.tmp")
            try:
                shutil.copyfile(table,published)
                if digest(published) != hashes[output]:
                    raise ValueError("发布时结果文件发生变化")
                published.replace(root/output)
            finally:
                published.unlink(missing_ok=True)
            # Publish the validated checker output as a separate, trackable artifact.
            # The manifest and run receipt remain authoritative for this run.
            if "metrics" in log:
                atomic(root / metrics_name, log["metrics"])
            atomic(manifest,data)
            hashes[manifest.relative_to(root).as_posix()] = digest(manifest)
            log.update(status="ok",phase="完成",hashes=hashes,finished=time.time(),
                       seed=args.seed,timeout=args.timeout,inputs=inputs)
            atomic(receipt,log)
            print(f"OK {output} rows={log['rows']} SHA256={hashes[output]}")
    except Exception as exc:
        log.update(status="error", error=type(exc).__name__, finished=time.time())
        atomic(receipt,log)
        raise


def main():
    for stream in (sys.stdout,sys.stderr):
        stream.reconfigure(encoding="utf8",errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--input", action="append", default=[])
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--timeout",type=int,default=300)
    parser.add_argument("--fix",action="store_true",help="备份后修复解析器定位的全角标点，运行失败时回滚")
    args = parser.parse_args()
    if not re.fullmatch("q[1-9][0-9]{0,2}",args.question) or not (0<=args.seed<2**32 and 1<=args.timeout<=7200):
        parser.error("使用 q1…q999、32 位非负种子和 1–7200 秒超时")
    try:
        import repair
        with repair.attempt([f"src/{args.question}_{role}.py" for role in ("solve","check")],args.fix):
            execute(args)
    except Exception as exc:
        print(f"求解未通过：{exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
