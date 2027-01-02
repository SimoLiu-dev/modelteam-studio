"""Check an exported contest ZIP and replay its trusted solver and plot scripts."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from xml.etree import ElementTree

import solver


LIMIT = 257 * 1024 * 1024


def check_size(archive):
    if sum(entry.file_size for entry in archive.infolist()) > LIMIT:
        raise ValueError("交付内容解压后超过大小上限")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_checked(archive, path, expected):
    entry = archive.getinfo(path)
    if entry.file_size > LIMIT:
        raise ValueError("单个文件过大 · " + path)
    data = archive.read(entry)
    if digest(data) != expected:
        raise ValueError("文件与交付指纹不一致 · " + path)
    return data


def input_name(path):
    if not isinstance(path, str) or not re.fullmatch(r'inputs/[^/\\:<>"|?*\x00-\x1f]+', path):
        raise ValueError("输入路径格式无效")
    name = path.split("/", 1)[1]
    if name != name.rstrip(" .") or getattr(os.path, "isreserved", lambda _: False)(name):
        raise ValueError("输入文件名无效 · " + path)
    return name


def load_question(archive, question, expected):
    name = f"questions/{question}.zip"
    with zipfile.ZipFile(io.BytesIO(read_checked(archive, name, expected))) as bundle:
        check_size(bundle)
        checks = json.loads(bundle.read("review/checks.json"))
        if checks["question"] != question:
            raise ValueError("小问与核验清单不匹配 · " + question)
        scripts = [f"src/{question}_{role}.py" for role in ("solve", "check", "plot")]
        result = f"results/{question}_results.csv"
        main = f"figures/result_{question}_main"
        outputs = [result, main+".csv", main+".png", main+"_grayscale.png", main+".pdf"]
        metrics = f"results/{question}_metrics.json"
        if metrics in bundle.namelist():
            outputs.append(metrics)
        files = {p:read_checked(bundle, p, checks["sha256"][p]) for p in scripts+outputs}
        if metrics in files and json.loads(files[metrics]) != checks["metrics"]:
            raise ValueError("指标与核验清单不一致 · " + question)
        chart = json.loads(read_checked(bundle, main+".json", checks["sha256"][main+".json"]))
        if (chart["verification"]["source"] != result or
                any(chart["sources"].get(p) != checks["sha256"][p] for p in (result,scripts[-1])) or
                any(chart["outputs"].get(p) != checks["sha256"][p] for p in outputs if p.startswith(main))):
            raise ValueError("图表与求解数据的绑定不一致 · " + question)
        summary = f"figures/result_{question}_summary"
        if checks.get("summary"):
            verification = json.loads(read_checked(bundle,summary+".json",checks["sha256"][summary+".json"]))
            paired = verification["verification"]
            if (paired["kind"]!="paired_binary" or paired["source"]!=result or
                    any(verification["sources"].get(p)!=checks["sha256"][p] for p in (result,scripts[-1]))):
                raise ValueError("摘要图与求解数据的绑定不一致 · " + question)
            for suffix in (".csv",".png","_grayscale.png",".pdf"):
                path = summary+suffix
                if verification["outputs"].get(path)!=checks["sha256"][path]:
                    raise ValueError("摘要图与清单不一致 · " + path)
                files[path] = read_checked(bundle,path,checks["sha256"][path])
                outputs.append(path)
    return checks, files, scripts, outputs


def load_delivery(path):
    if path.stat().st_size > LIMIT:
        raise ValueError("交付包超过大小上限")
    with zipfile.ZipFile(path) as archive:
        check_size(archive)
        manifest = json.loads(archive.read("review/dependencies.json"))
        if "replay_tools" in manifest:
            tools = manifest["replay_tools"]
            expected = {f"replay/{name}" for name in
                        ("series_replay.py","solver.py","repair.py","model_plot.py","summary_chart.py","solver-requirements.txt")}
            if not isinstance(tools,dict) or set(tools)!=expected:
                raise ValueError("随包复现工具清单不完整")
            for name, fingerprint in tools.items():
                read_checked(archive,name,fingerprint)
        order = manifest["order"]
        if (not 2 <= len(order) <= 20 or
                any(not re.fullmatch(r"q[1-9][0-9]{0,2}", q) for q in order) or
                len(set(order)) != len(order)):
            raise ValueError("分题顺序无效")
        questions = {q:load_question(archive, q, manifest["packages"][q]) for q in order}
        word = read_checked(archive, "paper/manuscript.docx", manifest["word_sha256"])
        with zipfile.ZipFile(io.BytesIO(word)) as document:
            check_size(document)
            images = {digest(document.read(n)) for n in document.namelist() if n.startswith("word/media/")}
            if "paper_review" in manifest:
                root = ElementTree.fromstring(document.read("word/document.xml"))
                ns = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
                if len(list(root.iter(ns+"oMath")))!=manifest["paper_review"]["equations"]:
                    raise ValueError("Word 原生公式数量与交付记录不一致")
        required = {checks["sha256"][p] for checks,_,_,outputs in questions.values() for p in outputs
                    if p.endswith(("_main.png","_summary.png"))}
        for q, supplement in manifest.get("research",{}).items():
            if (q not in questions or supplement["source"]!=f"results/{q}_results.csv"
                    or questions[q][0]["sha256"].get(supplement["source"])!=supplement["sourceHash"]):
                raise ValueError("科研补充与分题求解来源不一致")
            version=supplement["version"]
            if not re.fullmatch(r"[a-f0-9]{16}",version):
                raise ValueError("科研成果版本无效")
            stem=f"{q}_research_{version}"
            expected=dict(data=f"results/{stem}.csv",figure=f"figures/{stem}.png",
                          vector=f"figures/{stem}.pdf",report=f"results/{stem}.json",paper=f"paper/{stem}.md")
            if expected!=supplement["files"]:
                raise ValueError("科研成果路径不一致")
            for label,name in expected.items():
                read_checked(archive,"research/"+name,supplement["hashes"][label])
            required.add(supplement["hashes"]["figure"])
        if manifest.get("research"):
            tools=manifest.get("research_tools",{})
            expected_tools={"replay/"+name for name in ("research.py","research_artifacts.py","research_replay.py","room_io.py")}
            if set(tools) not in (expected_tools,expected_tools|{"replay/research_code.py"},
                                  expected_tools|{"replay/research_code.py","replay/research_lab.py"},
                                  expected_tools|{"replay/research_code.py","replay/research_lab.py","replay/research_diagnostics.py"}):
                raise ValueError("科研复现工具缺失")
            if "replay/research_diagnostics.py" not in tools and any(
                    "diagnostics" in json.loads(archive.read("research/"+s["files"]["report"]))["report"]
                    for s in manifest["research"].values()):
                raise ValueError("缺少留出稳定性诊断复现工具")
            if "replay/research_lab.py" not in tools:
                for entry in manifest["research"].values():
                    opts=json.loads(archive.read("research/"+entry["files"]["report"]))["report"]["options"]
                    if opts["mode"]=="arena" or "clean" in opts:
                        raise ValueError("缺少数据实验室复现工具")
            if "replay/research_code.py" not in tools and any(
                    "program" in json.loads(archive.read("research/"+s["files"]["report"]))["report"]["options"]
                    for s in manifest["research"].values()):
                raise ValueError("缺少自编指标复现工具")
            for name,fingerprint in tools.items():
                read_checked(archive,name,fingerprint)
            import research_replay
            research_replay.verify(archive,manifest["research"],questions)
        if not required<=images:
            raise ValueError("Word 内嵌图与交付主图不一致")
    links = {}
    for edge in manifest["edges"]:
        parent, child, path = edge["parent"], edge["child"], edge["input"]
        input_name(path)
        if (order.index(parent) >= order.index(child) or (child,path) in links or
                path not in questions[child][0]["inputs"] or edge["source"] != f"results/{parent}_results.csv" or
                edge["sha256"] != questions[parent][0]["sha256"][edge["source"]] or
                edge["sha256"] != questions[child][0]["sha256"][path]):
            raise ValueError("交接路径、顺序或指纹不一致 · " + path)
        links[child,path] = parent
    if "external_inputs" in manifest:
        external = {q:{name:checks["sha256"][name] for name in checks["inputs"] if (q,name) not in links}
                    for q,(checks,*_) in questions.items()}
        if {q:inputs for q,inputs in external.items() if inputs} != manifest["external_inputs"]:
            raise ValueError("外部附件清单与分题记录不一致")
    return questions, links


def collect_inputs(questions, links, originals):
    inputs = {}
    for q,(checks,*_) in questions.items():
        for path in checks["inputs"]:
            name = input_name(path)
            if (q,path) in links:
                continue
            if originals is None:
                raise ValueError("请用 --inputs 指定原始附件所在的 inputs 目录 · "+path)
            source = originals/name
            if not source.is_file() or source.is_symlink():
                raise ValueError("原始附件缺失或为符号链接 · " + path)
            data = source.read_bytes()
            if digest(data) != checks["sha256"][path]:
                raise ValueError("原始附件与交付版本不同 · " + path)
            inputs[q,path] = data
    return inputs


def replay(questions, links, originals, python, output=None):
    supplied = collect_inputs(questions, links, originals)
    if output is not None:
        output.mkdir()
        for name in ("results","figures"):
            (output/name).mkdir()
    regenerated = {}
    figure_changes = []
    for q,(checks,files,scripts,outputs) in questions.items():
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f"modelteam-{q}-") as folder:
            work = Path(folder)
            for name in ("src","inputs","results","figures"):
                (work/name).mkdir()
            for path in scripts:
                (work/path).write_bytes(files[path])
            for path in checks["inputs"]:
                parent = links.get((q,path))
                (work/path).write_bytes(regenerated[parent] if parent else supplied[q,path])
            seed, timeout = checks["seed"], checks["timeout"]
            flags = [arg for path in checks["inputs"] for arg in ("--input",path)]
            env = solver.child_env(work,seed)
            env["PYTHONPATH"] = str(solver.ROOT)
            subprocess.run([python,"-B","-X","utf8",str(solver.ROOT/"solver.py"),q,
                            "--seed",str(seed),"--timeout",str(timeout),*flags],cwd=work,env=env,
                           stdin=subprocess.DEVNULL,check=True,timeout=4*timeout+30)
            subprocess.run([python,"-B","-X","utf8",scripts[-1]],cwd=work,env=env,
                           stdin=subprocess.DEVNULL,check=True,timeout=timeout)
            receipt = json.loads((work/f"results/{q}_run.json").read_text("utf8"))
            if receipt["metrics"] != checks["metrics"] or receipt["rows"] != checks["rows"]:
                raise ValueError("复跑后的求解行数或核验指标发生变化 · "+q)
            for path in outputs:
                if not (work/path).is_file():
                    raise ValueError("脚本未生成文件 · "+path)
                if solver.digest(work/path) == checks["sha256"][path]:
                    print("一致 · "+path,flush=True)
                elif path.endswith((".png",".pdf")):
                    figure_changes.append(path)
                    print("文件指纹不同，需目视比较 · "+path,flush=True)
                else:
                    raise ValueError("复跑数据与交付版本不同 · "+path)
            if output is not None:
                for path in outputs:
                    shutil.copyfile(work/path,output/path)
            regenerated[q] = (work/f"results/{q}_results.csv").read_bytes()
        print(f"{q}：{time.monotonic()-started:.2f} 秒，种子 {seed}",flush=True)
    print("求解、指标和图表数据复现通过。")
    if figure_changes:
        print(f"{len(figure_changes)} 份图像文件有字节差异，图面一致性待复核。")
    print("Word 已核对内嵌主图。分页、公式与最终版式需打开成稿验收。")
    return 2 if figure_changes else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path,help="整题交付 ZIP")
    parser.add_argument("--inputs",type=Path,help="外部原始 inputs 目录")
    parser.add_argument("--output",type=Path,help="保存已复算的结果和图表，目录必须尚不存在")
    default_python = solver.ENV if os.name=="nt" else solver.ROOT/".venv/solver/bin/python"
    parser.add_argument("--python",type=Path,default=default_python,help="编程手 Python 解释器")
    parser.add_argument("--run",action="store_true",help="在临时目录执行 ZIP 中的脚本，仅用于可信项目")
    args = parser.parse_args()
    try:
        questions, links = load_delivery(args.archive)
        print("交付文件指纹、跨问依赖和 Word 主图一致 · "+" → ".join(questions),flush=True)
        if args.run:
            return replay(questions, links, args.inputs, args.python.resolve(), args.output)
        return 0
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        print(f"验收未完成 · {exc}",file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
