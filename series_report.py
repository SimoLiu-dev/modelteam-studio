"""Merge versioned drafts and keep each question's original evidence intact."""
import io
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from fastapi import HTTPException, Response

import delivery_report as report
import delivery_paths
import paper_workspace as paper


def merge_references(draft, question, citations):
    entries = {key:value for key,_,value in
               (map(str.strip,line.partition("|")) for line in draft["references"].splitlines() if line.strip())}
    aliases = {}
    for key,value in entries.items():
        alias = key
        if key in citations and citations[key]!=value:
            index = 1
            while True:
                alias = f"{question}-{index}-{key}"[:50]
                if alias not in entries and alias not in citations:
                    break
                index += 1
            aliases[key] = alias
        citations[alias] = value
    if not aliases:
        return draft

    def rename(match):
        alias = aliases.get(match[2])
        return f"[@{alias}]" if alias else match[0]

    return {field:paper.TOKEN.sub(rename,text) for field,text in draft.items() if field!="references"}


def combine(data, parts):
    fields = dict(paper.EMPTY)
    fields["title"] = data["name"]
    citations = {}
    keywords = {}
    appendices = []
    metrics = []
    for q in data["order"]:
        question = data["questions"][q]
        # Older deliveries populated "problem" with the complete operator prompt.
        # Keep the verified question ZIP intact and edit only the combined copy.
        draft = dict(parts[q]["draft"])
        if parts[q].get("report",{}).get("problemSource")!="summary":
            topic = question.get("title","").strip()
            draft["problem"] = topic if topic and not report.OPERATIONS.search(topic) else draft["title"]
            first, stop, rest = draft["analysis"].partition("。")
            if stop and rest.strip() and re.search(r"(?:题面|原题|本题|问题)[^。\n]{0,15}要求",first):
                draft["problem"] = first+stop
                draft["analysis"] = rest.strip()
        for key, value in draft.items():
            if key!="log":
                draft[key] = report.paper_prose(value)
                if key!="references" and report.OPERATIONS.search(draft[key]):
                    raise ValueError(q+" 的论文含派工或执行指令，请核对分题稿。")
        # Preserve technical audit sentences in the log, not in the discussion.
        sentences = re.split(r"(?<=。)",draft["validation"])
        for index,sentence in enumerate(sentences):
            if (re.search(r"figures/result_q\d+_",sentence) and "退出码" in sentence
                    and not re.search(r"\$|\[@|\[\[|\n",sentence.strip())):
                draft["log"] += "\n图表核验记录\n"+sentence.strip()
                sentences[index] = ""
        draft["validation"] = "".join(sentences)
        draft = merge_references(draft,q,citations)
        for word in re.split("[;；，,]", draft["keywords"]):
            if word.strip():
                keywords.setdefault(word.strip().casefold(),word.strip())
        label = "第 "+q[1:]+" 问"
        narrative, records = [], []
        for line in draft["validation"].splitlines():
            if re.fullmatch(r"[^=\n]+ = \[\["+q+r":[^\]]+\]\]",line):
                records.append(line)
            elif line.strip() not in (delivery_paths.QUESTION_NOTE,delivery_paths.REPLAY_NOTE) and not re.fullmatch(
                    r"(?:在项目根目录复现的两条命令为|复现命令（[^）]*）)",line.strip()):
                narrative.append(line)
        if records:
            metrics.append(label+"核验指标\n"+"\n".join(records))
        draft["validation"] = "\n".join(narrative).strip() or ("逐项核验结果见附录。" if records else "")
        if "[[" in draft.get("appendix",""):
            detail = draft["appendix"].removeprefix("复现与核验见交付清单。本文为自动生成的分题草稿，须独立复核。")
            appendices.append(label+"详细图\n"+detail.strip())
        for field in ("abstract","problem","analysis","assumptions","symbols","methods",
                      "validation","discussion","conclusion","log"):
            heading = label
            if field=="methods":
                heading += "　"+draft["title"]
            if field=="analysis" and question["depends"]:
                heading += "　使用"+"、".join("第 "+p[1:]+" 问" for p in question["depends"])+"的结果表"
            fields[field] += heading+"\n"+draft[field].strip()+"\n\n"
    fields["references"] = "\n".join(k+" | "+v for k,v in citations.items())
    # Keep the dependency explanation separate from the model's own conclusions.
    bridges = []
    for q in data["order"]:
        for parent in data["questions"][q]["depends"]:
            n = parts[parent]["report"]["rows"]
            bridges.append(f"第 {parent[1:]} 问的 {n} 行结果作为第 {q[1:]} 问的输入，交接前后文件指纹一致。")
    if bridges:
        fields["analysis"] = "跨问数据关系\n"+"\n".join(bridges)+"\n\n"+fields["analysis"]
    fields["keywords"] = "；".join(keywords.values())
    fields["appendix"] = ("各问复现脚本、图表与核验清单见 questions/。跨问交接关系见 review/dependencies.json。"
                          "\n"+delivery_paths.REPLAY_NOTE)
    if appendices:
        fields["appendix"] += "\n\n"+"\n\n".join(appendices)
    if metrics:
        fields["appendix"] += "\n\n"+"\n\n".join(metrics)
    if any(len(v)>80000 for v in fields.values()):
        raise ValueError("合稿章节超过论文手 8 万字符限制。")
    return {k:v.strip() for k,v in fields.items()}


def archive(series):
    uid = series.data["id"]
    if not re.fullmatch("[0-9a-f]{32}",uid):
        raise ValueError("交付编号无效。")
    return series.board.path.parent / ("series-"+uid+".zip")


def timeline(series):
    """Evidence of overlapping worker turns, not an estimate of CPU time."""
    data=series.data
    runs=[]
    for q in data["order"]:
        task=series.task(q)
        coder=task["team"]["programmer"]
        for event in task["events"]:
            meta=event["metadata"]
            if (event["sender"]==coder and meta.get("phase") in ("执行","返工")
                    and meta.get("claimed") and meta["claimed"]<=event["timestamp"]):
                runs.append(dict(question=q,agent=coder,phase=meta["phase"],
                                 claimed=meta["claimed"],reported=event["timestamp"]))
    overlaps=[]
    for i,left in enumerate(runs):
        for right in runs[i+1:]:
            if left["agent"]==right["agent"] or left["question"]==right["question"]:
                continue
            seconds=min(left["reported"],right["reported"])-max(left["claimed"],right["claimed"])
            if seconds>0:
                overlaps.append(dict(questions=[left["question"],right["question"]],seconds=round(seconds,3)))
    return dict(limit=data.get("parallel",1),turns=runs,overlaps=overlaps)


def merge(series):
    data = series.data
    board = series.board
    parts = {q:series.check(q) for q in data["order"]}
    draft = combine(data,parts)
    if data.get("outline"):
        draft["log"]+="\n自主拆题 · "+data["team"]["leader"]+(" · 计划经人工修订" if data.get("edited") else "")
    for r in data.get("judgments",[]):
        draft["log"]+="\n独立模拟评审 · "+r["seat"]+" · "+r["decision"]
    if data.get("analysis"):
        review=board.engine.tasks[data["review"]]
        audit=["整题深审 · "+e["sender"]+" · "+e["metadata"]["phase"] for e in review["events"][1:]]
        draft["log"]="\n".join([*audit,draft["log"]])
        if len(draft["log"])>80000:
            raise ValueError("整题使用记录过长，请精简后重试。")
    draft = {key:delivery_paths.clean_text(value,board.project) for key,value in draft.items()}
    items,_ = paper.collect(board,data["order"])
    compiled = paper.compile_text(draft,items,library=board.knowledge)
    if compiled["errors"]:
        raise ValueError(compiled["errors"][0])
    if (compiled["review"]["body_figures"]!=len(parts) or
            compiled["review"]["appendix_figures"]!=sum(bool(item["report"].get("summary")) for item in parts.values())):
        raise ValueError("合稿正文或附录图数量与分题核验记录不符。")
    word = paper.word(board,compiled,items)
    compiled["review"]["flow"] = delivery_paths.check_flow(word)
    delivery_paths.check_document(word,"paper/manuscript.docx")
    edges = []
    for q in data["order"]:
        extra = report.spec(series.task(q)).get("extra",[])
        for parent,path in zip(data["questions"][q]["depends"],extra,strict=True):
            source = f"results/{parent}_results.csv"
            expected = parts[parent]["report"]["sha256"][source]
            if parts[q]["report"]["sha256"].get(path)!=expected:
                raise ValueError(q+" 的交接表与上游结果不一致。")
            edges.append(dict(parent=parent,child=q,source=source,input=path,sha256=expected))
    handoffs = {(edge["child"],edge["input"]) for edge in edges}
    external_inputs = {q:{name:parts[q]["report"]["sha256"][name]
                          for name in parts[q]["report"]["inputs"] if (q,name) not in handoffs}
                       for q in data["order"]}
    external_inputs = {q:files for q,files in external_inputs.items() if files}
    manifest = dict(order=data["order"],edges=edges,external_inputs=external_inputs,
                    word_sha256=report.digest(word),
                    checks=compiled["issues"],paper_review=compiled["review"],
                    packages={q:r["checksum"] for q,r in parts.items()})
    if "originalDeadline" in data:
        manifest.update(original_deadline=data["originalDeadline"],deadline=data["deadline"])
    path = archive(series)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp=Path(folder)/"combined.zip"
        with zipfile.ZipFile(tmp,"w") as z:
            manifest["replay_tools"] = delivery_paths.add_tools(z)
            z.writestr("开始复现.txt","复现工具在 replay/，步骤见 review/复现说明.txt。\n")
            z.writestr("review/复现说明.txt",delivery_paths.instructions(bool(external_inputs)))
            z.writestr("paper/manuscript.docx",word)
            z.writestr("paper/draft.json",json.dumps(draft,ensure_ascii=False,indent=2))
            z.writestr("review/dependencies.json",json.dumps(manifest,ensure_ascii=False,indent=2))
            z.writestr("review/AI.txt",draft["log"])
            z.writestr("review/timeline.json",json.dumps(timeline(series),ensure_ascii=False,indent=2))
            if data.get("rerun"):
                z.writestr("review/rerun.json",json.dumps(delivery_paths.clean_tree(data["rerun"],board.project),ensure_ascii=False,indent=2))
            if data.get("outline"):
                z.writestr("review/plan.json",json.dumps(delivery_paths.clean_tree(data["outline"],board.project),ensure_ascii=False,indent=2))
            if data.get("judgments"):
                z.writestr("review/judge.json",json.dumps(delivery_paths.clean_tree(data["judgments"],board.project),ensure_ascii=False,indent=2))
            if data.get("analysis"):
                z.writestr("review/intake.txt",delivery_paths.clean_text(data["analysis"],board.project))
            for q in data["order"]:
                response = report.result(board,series.task(q),True)
                if tmp.stat().st_size+len(response.body)>256*1024*1024:
                    raise ValueError("总包超过 256 MiB，请精简产物。")
                delivery_paths.check_question(response.body,q)
                z.writestr("questions/"+q+".zip",response.body)
        checksum = report.digest(tmp.read_bytes())
        os.replace(tmp,path)
    data["issues"] = compiled["issues"]
    return checksum


def download(series, revision, draft):
    d = series.data
    if not d or revision!=d["revision"] or d["state"]!="待人工验收":
        raise HTTPException(409,"请刷新交付进度。")
    try:
        for q in d["order"]:
            series.check(q)
        path = archive(series)
        if path.is_symlink() or path.stat().st_size>257*1024*1024:
            raise ValueError
        raw = path.read_bytes()
        if report.digest(raw)!=d["checksum"]:
            raise ValueError
        if draft:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                return dict(questions=d["order"],draft=json.loads(z.read("paper/draft.json")))
        return Response(raw,media_type="application/zip")
    except (ValueError,OSError,KeyError) as exc:
        raise HTTPException(409,"分题配置、交接、证据或总包变化，请重新核验。") from exc
