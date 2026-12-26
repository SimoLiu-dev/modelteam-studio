"""Verify a managed solve, then freeze a separate, reviewable manuscript and evidence."""
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from datetime import datetime, timezone
import zipfile

from fastapi import HTTPException, Response

import paper_workspace as paper
import delivery_paths
import quality
import room_io
from delivery import HEADINGS, configuration, spec

LIMIT = 96 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def locations(board, task):
    uid = task["uid"]
    if not re.fullmatch("[0-9a-f]{32}", uid):
        raise ValueError("任务编号无效")
    base = board.path.parent / ("delivery-"+uid)
    return base.with_suffix(".json"), base.with_suffix(".zip")


def sections(text):
    body = text.split("【本机文件核验",1)[0]
    tags = re.split("【("+"|".join((*HEADINGS,"问题重述","参考文献"))+")】", body)
    if len(set(tags[1::2])) != len(tags[1::2]):
        raise ValueError("汇总章节重复")
    fields = dict(zip(tags[1::2], (v.strip() for v in tags[2::2])))
    missing = [h for h in HEADINGS if not fields.get(h)]
    if missing:
        raise ValueError("汇总缺少章节："+"、".join(missing))
    for key,value in fields.items():
        if key!="参考文献" and OPERATIONS.search(value):
            raise ValueError(key+"含派工或执行指令，请只保留论文内容。")
    return fields


OPERATIONS = re.compile(
    r"低额度复跑|仅一次派工|派工须|总控按系统|生产命令|不重写脚本|禁止修改其他项目|"
    r"@(?:codex|claude|deepseek)(?:-\d+)?\b|(?:^|\s)python(?:\.exe)?\s+\S*\.py\b",re.I)


def paper_prose(text):
    """Normalize generated run narration without touching citations or formulas."""
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^()\s]+)\)",r"\1 \2",text)
    text = re.sub(r"\x60((?:results|figures|review|src)/[^\x60\n]+|本机运行回执|本机求解清单|id)\x60",r"\1",text)
    text = re.sub(r"对与运行回执指纹一致的 results/q\d+_results\.csv 独立分组复算表明","按场景分组复算表明",text)
    text = re.sub(r"题意与本轮试验设定见 review/[^。\n]+\.md。","",text)
    text = re.sub(r"[，,]项目题源摘记见 review/[^。\n]+\.md","",text)
    text = re.sub(r"总控只读 results/q\d+_results\.csv，","根据结果表，",text)
    text = re.sub(r"本轮 results/q\d+_metrics\.json 及求解证据实测指标\s*","核验指标 ",text)
    text = re.sub(r"已实跑：本机运行回执\s*与\s*本机求解清单 记录[^。，\n]*退出码 0 完成，空目录复跑指纹一致，results/q\d+_metrics\.json 记录","",text)
    text = re.sub(r"求解证据确认[^。，\n]*退出码均为 0，","",text)
    text = re.sub(r"，详见\s*本机运行回执、本机求解清单、results/q\d+_metrics\.json。","。",text)
    text = re.sub(r"(?:短稿与主图|求解、独立复算及图表核验已完成，结果)供人工(?:复核|审定)。(?=\s*$)","",text)
    return text.replace("的空目录复跑指纹一致","在独立目录中复现时指纹一致")


def references(board, task):
    refs = spec(task)["refs"]
    if not refs:
        return []
    lib = board.knowledge
    if not lib.enabled():
        raise ValueError("查阅授权已关闭，已停止新增引用。")
    linked = {(r["doc"],r["part"]):r for r in lib.linked(task["channel"])}
    if any(tuple(pair) not in linked for pair in refs):
        raise ValueError("关联资料已移除，请核对来源。")
    return [linked[tuple(pair)] for pair in refs]


def verify(board, task):
    q, meta = task["channel"], spec(task)
    state = configuration(board,q,meta["revision"],meta.get("extra",()))
    if state["task_id"] != meta["task_id"]:
        raise ValueError("输入版本已变动，请重新求解。")
    paths = board.files()
    row = dict(channel=q,requested_at=task["started"],task_id=meta["task_id"],plot_time=task["started"])
    run = board.solver_info(row,paths,True)
    if not run["ok"]:
        raise ValueError(run["reason"])
    if not run["metrics"]:
        raise ValueError("独立核验脚本未提供指标。")
    charts = board.audited_charts(row,paths,run,True)
    chart = next((c for c in charts if c["name"]==f"result_{q}_main"),None)
    if not chart or chart["audit"]!="ok" or f"src/{q}_plot.py" not in chart["files"]:
        raise ValueError("缺少本轮主图、绘图脚本来源或逐行核验未通过。")
    summary = next((c for c in charts if c["name"]==f"result_{q}_summary"),None)
    if summary and (summary["audit"]!="ok" or (summary.get("verification") or {}).get("kind")!="paired_binary"
                    or f"src/{q}_plot.py" not in summary["files"]):
        raise ValueError("正文摘要图未通过配对汇总，请重绘或移除该摘要图。")
    if quality.blocked(task["events"]):
        raise ValueError("席位报告阻塞，请在驾驶舱复核。")
    events = task["events"]
    assigned = set(task["team"]["members"]) - {task["team"]["leader"]}
    responded = {m["sender"] for m in events if m["metadata"].get("phase")=="执行"}
    if not assigned <= responded or (len(assigned)>1 and not any(
            m["metadata"].get("phase")=="交叉复核" for m in events)):
        raise ValueError("缺少执行或交叉复核回报。")
    issues = quality.output_problems(quality.inspect_outputs(board,task,paths,verify=True))
    if issues:
        raise ValueError("、".join(issues))
    return state, paths, run, dict(chart,summary=summary)


def compose(board, task, state, run, chart):
    q = task["channel"]
    fields = sections(task["events"][-1]["text"])
    items, _ = paper.collect(board,[q])
    # Bind each result to the solver receipt or the verified image, never a
    # similarly named metric left by an earlier comparison experiment.
    sources_by_label = {name:f"results/{q}_run.json" for name in run["metrics"]}
    sources_by_label[chart["name"]] = f"figures/{chart['name']}.png"
    summary = chart.get("summary")
    if summary:
        sources_by_label[summary["name"]] = f"figures/{summary['name']}.png"
    labels = {item["label"]:key for key,item in items.items()
              if item["source"] == sources_by_label.get(item["label"])}
    def marker(label):
        if label not in labels:
            raise ValueError("论文证据已失效："+label)
        return "[["+labels[label]+"]]"
    metrics = "\n".join(k+" = "+marker(k) for k in run["metrics"])
    sources, notes = fields.get("参考文献","").splitlines(), []
    for row in references(board,task):
        key = f"kb{row['doc']}p{row['part']}"
        name = row["name"].replace("|"," ")
        sources.append(f"{key} | 待核对 · {name} · {row['location']}")
        notes.append(f"本问关联资料 · 文档#{row['doc']}·片段{row['part']} [@{key}]")
    stamp = datetime.fromtimestamp(task["started"], timezone.utc).isoformat(timespec="seconds")
    usage = [stamp+" · "+q+" 自动交付"]
    for event in task["events"][1:]:
        usage.append(event["sender"]+" · "+event["metadata"]["phase"])
    usage.append("请核实模型版本、关键交互及人工核验记录。")
    methods = fields["建模"]+"\n"+marker(summary["name"] if summary else chart["name"])
    appendix = "复现与核验见交付清单。本文为自动生成的分题草稿，须独立复核。"
    if summary:
        methods += "\n各场景明细见附录。"
        appendix += "\n"+marker(chart["name"])
    draft = dict(paper.EMPTY,title=fields["题名"],abstract=fields["摘要"],
                 keywords=fields["关键词"],symbols=fields["符号"],log="\n".join(usage),
                 problem=fields.get("问题重述") or fields["题名"],analysis="\n".join([fields["分析"],*notes]),
                 assumptions=fields["假设"],methods=methods,
                 validation=fields["检验"]+"\n"+metrics,discussion=fields["局限"],
                 conclusion=fields["结论"],references="\n".join(sources),
                 appendix=appendix)
    draft = {key:delivery_paths.clean_text(value if key=="log" else paper_prose(value),board.project,note=delivery_paths.QUESTION_NOTE)
             for key,value in draft.items()}
    compiled = paper.compile_text(draft,items,library=board.knowledge)
    compiled["problemSource"] = "summary" if fields.get("问题重述") else "title"
    if compiled["errors"]:
        raise ValueError(compiled["errors"][0])
    word = paper.word(board,compiled,items)
    compiled["review"]["flow"] = delivery_paths.check_flow(word)
    with zipfile.ZipFile(io.BytesIO(word)) as check:
        if check.testzip() or not any(n.startswith("word/media/") for n in check.namelist()):
            raise ValueError("Word 图片或文档结构异常。")
    delivery_paths.check_document(word,f"paper/{q}_draft.docx")
    return word, draft, compiled


def build(board, task):
    q = task["channel"]
    state, paths, run, chart = verify(board,task)
    summary = chart["summary"]
    names = sorted(set(run["files"]+chart["files"]+(summary["files"] if summary else [])))
    metrics = f"results/{q}_metrics.json"
    if metrics in paths:
        if paths[metrics].stat().st_size>16000 or room_io.read_snapshot(paths[metrics])!=run["metrics"]:
            raise ValueError("核验指标与本轮记录不一致。")
        names.append(metrics)
    if sum(paths[k].stat().st_size for k in names if k not in run["inputs"]) > LIMIT:
        raise ValueError("产物超过 96 MiB，请精简图表或结果。")
    hashes = {key:board.digest(paths[key],True) for key in names}
    word, draft, compiled = compose(board,task,state,run,chart)
    checklist = dict(question=q,task=task["uid"],rows=run["rows"],metrics=run["metrics"],
                     problemSource=compiled["problemSource"],
                     plot=chart["audit_note"],sha256=hashes,word_sha256=digest(word),
                     notes=compiled["issues"],team=task["team"],seed=run["seed"],
                     inputs=run["inputs"],timeout=state["config"]["timeout"],
                     paper_review=compiled["review"],summary=summary["audit_note"] if summary else "")
    output = io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"paper/{q}_draft.docx",word)
        z.writestr("review/AI.txt", draft["log"])
        z.writestr(f"paper/{q}_draft.json",json.dumps(draft,ensure_ascii=False,indent=2))
        z.writestr("review/checks.json",json.dumps(checklist,ensure_ascii=False,indent=2))
        z.writestr("review/README.txt","分题草稿，待人工验收。核对模型假设、图面、单位、著录、AI 披露和匿名要求。\n"
                   "不含原始输入、知识库及本机运行日志。按 checks.json 恢复 inputs/，检查脚本后用编程手同参数复跑。\n"
                   "分享前请检查脚本及结果中的敏感内容。\n"+chart["audit_note"])
        for key in names:
            if not re.fullmatch(fr"src/{q}_(solve|check|plot)\.py|results/{q}_(results\.csv|metrics\.json)|"
                                fr"figures/result_{q}_(main|summary)(_grayscale)?(_preview)?\.(csv|png|pdf|json)", key):
                continue
            if key in run["inputs"] or paths[key].stat().st_size > LIMIT:
                raise ValueError("产物路径或体积异常。")
            data = paths[key].read_bytes()
            if digest(data)!=hashes[key]:
                raise ValueError("打包时文件已变化。")
            if key.endswith((".py",".csv",".json")):
                delivery_paths.verify_text(data,key)
            z.writestr(key,data)
    references(board,task)
    if any(board.digest(paths[k],True)!=hashes[k] for k in names):
        raise ValueError("组稿期间证据变化。")
    verify(board,task)
    return output.getvalue(), checklist, draft


def assemble(board, task):
    path, archive = locations(board,task)
    try:
        package, report, draft = build(board,task)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            staged = Path(folder) / "delivery.zip"
            staged.write_bytes(package)
            os.replace(staged,archive)
        status = dict(state="待人工验收",report=report,draft=draft,checksum=digest(package))
    except Exception as exc:
        logging.exception("Automatic delivery did not pass")
        status = dict(state="需修正",reason=str(exc)[:250] if isinstance(exc,ValueError)
                      else "读取或组稿失败，请检查文件、配置和运行记录。")
    room_io.atomic(path,json.dumps(status,ensure_ascii=False))


def result(board,task,download=False):
    path, archive = locations(board,task)
    if not path.exists():
        return dict(state="组稿中",uid=task["uid"])
    if path.is_symlink() or archive.is_symlink():
        raise HTTPException(409,"交付路径异常")
    saved = room_io.read_snapshot(path)
    if download:
        if saved["state"]!="待人工验收":
            raise HTTPException(409,"尚未通过检查。")
        try:
            paths = board.files()
            if any(board.digest(paths[k],True)!=v for k,v in saved["report"]["sha256"].items()):
                raise ValueError
            if board.knowledge.missing([(str(d),d,p) for d,p in spec(task)["refs"]]):
                raise ValueError
            data = archive.read_bytes()
            if digest(data)!=saved["checksum"]:
                raise ValueError
        except (ValueError,OSError,KeyError):
            raise HTTPException(409,"文件或引用已变化，请重新核验。")
        return Response(data,media_type="application/zip")
    return dict(uid=task["uid"],**saved)
