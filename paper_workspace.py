"""Project manuscript, versioned evidence links and editable Word drafts."""
import hashlib
import io
import json
import re

from fastapi import HTTPException, Request, Response
import experiments
import mcm_report as mcm
import modeler
import paper_math
import paper_research
import research_external
import room_io

SECTIONS = [
    ("title", "论文题目", "体现研究对象、关键方法和目标。"),
    ("abstract", "摘要", "最后写。按问题交代方法、定量结果和适用范围。"),
    ("keywords", "关键词", "用分号分隔研究对象、模型和算法。"),
    ("problem", "问题重述", "逐问明确已知量、限制条件和输出。"),
    ("analysis", "问题分析", "解释各问关系、数据处理与方案选择。"),
    ("assumptions", "模型假设", "列出依据、适用区间及违反假设的影响。"),
    ("symbols", "符号说明", "逐行列出符号、含义、单位和取值范围。"),
    ("methods", "模型建立与求解", "按问题写目标、推导、约束、算法和结果。用右侧证据插入指标与图。"),
    ("validation", "检验与灵敏度分析", "报告基线、验证集、误差和参数扰动。区分复现和模型有效性。"),
    ("discussion", "模型评价与推广", "说明优点、失败情形和推广边界。"),
    ("conclusion", "结论", "逐问作答，不引入未经验证的新数字。"),
    ("references", "参考文献", "每行一条，如 smith | 作者. 题名. 年份. DOI 或网址。在正文输入 [@smith]。"),
    ("appendix", "附录", "列出支撑材料，补入完整可运行源程序、交互命令及复现说明。"),
    ("log", "AI 使用记录", "记录工具、版本、日期、用途、关键交互、采纳内容和人工核验。单独保存，不自动并入论文。"),
]
EMPTY = {key: "" for key, *_ in SECTIONS}
ENGLISH = {
    "title":"Report Title", "abstract":"Summary", "keywords":"Keywords",
    "problem":"Problem Restatement", "analysis":"Approach", "assumptions":"Assumptions",
    "symbols":"Notations", "methods":"Model Development and Solution",
    "validation":"Validation and Sensitivity Analysis", "discussion":"Strengths and Limitations",
    "conclusion":"Conclusions", "references":"References", "appendix":"Appendices",
    "log":mcm.AI_TITLE,
}
TOKEN = re.compile(r"\[\[([^\]\n]+)\]\]|\[@([^\]\n]+)\]")
RESEARCH_FIELDS={"科研摘要":"abstract","科研实验结论":"validation","科研实验图":"validation",
                 "科研讨论":"discussion","科研结论":"conclusion"}
KEY = re.compile(r"[A-Za-z0-9_-]{1,50}")


def collect(board, questions, *, verify=()):
    paths, rows = board.files(), board.rounds()
    items, notes = {}, []

    def add(label, text, source, version, image=None):
        digest = hashlib.sha256(json.dumps([source, version, text]).encode()).hexdigest()[:16]
        key = f"{q}:{label}:{digest}"
        items[key] = dict(label=label, q=q, text=str(text), source=source, image=image)
        return key

    for q in questions:
        import research_artifacts
        research = research_artifacts.current(board,q)
        if research:
            source = research["files"]["report"]
            evidence=research_artifacts.manuscript_evidence(board,research)
            result_key=add("科研实验结论", evidence["text"], source, research["version"])
            add("科研实验图", evidence["caption"],
                research["files"]["figure"], research["hashes"]["figure"], research["files"]["figure"])
            review=research.get("review") or {}
            payload=room_io.read_snapshot(board.project/source)
            report=payload["report"]
            if q in verify:
                from research import verify_publication, snapshot, HTTPException as ResearchError
                try:
                    verify_publication(snapshot(paths[research["source"]]),q,report,payload["review"])
                except ResearchError as exc:
                    raise ValueError(q+" 科研复算失败 · "+str(exc.detail)) from exc
                if research_artifacts.current(board,q)!=research:
                    raise ValueError(q+" 复算期间科研版本已变化")
            if ("discussion" in evidence and review.get("decision")=="通过" and
                    review["assessment"].get("status")!="pending"):
                for label,key in (("科研摘要","summary"),("科研讨论","discussion"),("科研结论","conclusion")):
                    add(label,evidence[key],source,research["version"])
                items[result_key]["facts"]=paper_research.facts(report)
                for label,text in paper_research.sections(report,review,research["version"]).items():
                    add(label,text,source,research["version"])
        elif f"results/{q}_research.json" in paths:
            notes.append(q+" 科研实验源数据或成果已变化，请重新发布后更新引用")
        external=research_external.current(board,q)
        if external:
            from research_external_replay import current as replay_current
            replay=replay_current(board,q,external)
            for label, text in research_external.sections(external,replay).items():
                key=add(label,text,external["descriptor"],external["version"])
                if label=="远期预测方法" and external["definition"].get("reference"):
                    items[key]["reference"]=external["definition"]["reference"]
        elif research_external.receipt_path(board,q).exists():
            notes.append(q+" 远期预测证据或关联文件已变化，请重新预览登记")
        path, record = modeler.load(board, q)
        if path.exists():
            c = modeler.validate(record["config"])
            state = modeler.inspect(board, q, c)
            if modeler.approved(record, state):
                if c["symbols"]:
                    symbols = "\n".join("　".join(s[k] for k in ("name","meaning","unit","kind")) for s in c["symbols"])
                    add("符号说明", symbols, "已通过建模审查", state["fingerprint"])
                for field in ("goal", "assumptions", "equation", "validation", "reason"):
                    if c[field]:
                        add(modeler.FIELDS[field][0], c[field], "已通过建模审查", state["fingerprint"])
            else:
                notes.append(q+" 建模方案尚未通过或已变更")
        run = board.latest_run(rows, q, paths, True)
        if run["ok"]:
            src = f"results/{q}_run.json"
            for key, m in run["metrics"].items():
                add(key, f"{m['value']} {m['unit']}", src, [run["task_id"], run["result_sha256"]])
            if not run["metrics"]:
                notes.append(q+" 已复跑，但没有声明独立核验指标")
            plot = next((r for r in rows if r["channel"] == q and "plot_time" in r),
                        {"channel": q, "plot_time": 0})
            for chart in board.audited_charts(plot, paths, run, True):
                name = chart["name"]
                img = "figures/"+name+".png"
                if chart["audit"] == "ok" and not chart["changed"] and img in paths:
                    add(name, chart["claim"], img, board.digest(paths[img], True), img)
                else:
                    notes.append(name+" 未通过图表核验")
        elif f"results/{q}_run.json" in paths:
            notes.append(q+" "+run["reason"])
        comparison = next((r for r in rows if r["channel"] == q and "experiment_id" in r), None)
        result = (board.experiment_info(comparison, paths, True) if comparison else
                  experiments.inspect(board, q, paths, force=True))
        if result["ok"]:
            plan = result["plan"]
            for s in result["scores"]:
                label = s["method"]+" · "+plan["metric"]
                add(label, f"{s['mean']:.8g} ± {s['sd']:.8g} {result['unit']}",
                    f"results/{q}_experiment.json", result["receipt_hash"])
        elif f"results/{q}_experiment.json" in paths:
            notes.append(q+" "+result["reason"])
    return items, notes


def compose_research(draft,items,questions,*,extended=False):
    """Update generated references only. The caller owns preview and explicit saving."""
    updated=dict(draft)
    for q in dict.fromkeys(questions):
        keys={item["label"]:key for key,item in items.items() if item["q"]==q}
        fields={**RESEARCH_FIELDS,**paper_research.EXTRA} if extended else RESEARCH_FIELDS
        have_research=fields.keys()<=keys.keys()
        external=research_external.EXTRA
        external_fields=external if extended else {k:v for k,v in external.items() if v in ("abstract","validation","discussion","conclusion")}
        have_external=external_fields.keys()<=keys.keys()
        if not have_research and not have_external:
            raise ValueError(q+" 暂无可成稿的完整复核证据，请先完成复评或更新实验")
        available={**(fields if have_research else {}),**(external_fields if have_external else {})}
        for label,field in available.items():
            ref=items[keys[label]].get("reference")
            if ref:
                key,value=ref["key"],ref["text"]
                existing=[line.partition("|")[2].strip() for line in updated["references"].splitlines()
                          if line.partition("|")[0].strip()==key]
                if existing and existing!=[value]:
                    raise ValueError("参考文献键 "+key+" 已存在不同内容，请核对")
                if not existing:
                    updated["references"]+=("\n" if updated["references"] else "")+key+" | "+value
            token="[["+keys[label]+"]]"
            pattern=r"\[\["+re.escape(q+":"+label+":")+r"[0-9a-f]{16}\]\]"
            text,count=re.subn(pattern,lambda _:token,updated[field])
            if not count:
                text+=("\n" if text else "")+token
            if ref and not any("[@"+ref["key"]+"]" in value for field_name,value in updated.items() if field_name!="references"):
                text=text.replace(token,token+" [@"+ref["key"]+"]",1)
            if len(text)>80000:
                raise ValueError("科研成稿超出章节长度限制，请精简后重试")
            updated[field]=text
    return updated


def compile_text(draft, items, profile=None, library=None):
    profile = profile or mcm.DEFAULT
    english = profile["style"] == "mcm"
    issues, errors, refs, cited, figures = [], [], {}, [], []
    labels, placements, appendix_figures = {}, {}, []
    formula_count = 0
    for line in draft["references"].splitlines():
        if not line.strip():
            continue
        key, _, value = map(str.strip, line.partition("|"))
        if not KEY.fullmatch(key) or not value or key in refs:
            errors.append("参考文献格式错误或键重复 · "+line[:42])
        else:
            refs[key] = value

    if library is not None:
        sources = []
        for key, value in refs.items():
            match = re.fullmatch(r"kb([1-9][0-9]{0,17})p([1-9][0-9]{0,17})", key)
            if match:
                sources.append((key, *map(int, match.groups())))
                if value.startswith("待核对"):
                    issues.append("补全作者、题名与出版信息 · "+key)
        for key in library.missing(sources) if sources else []:
            errors.append("知识库原文已移除，请复核并更新文献键 · "+key)

    def resolve(match):
        nonlocal extra_lines
        token, key = match.groups()
        if key and key in refs:
            if key not in cited:
                cited.append(key)
            return f"[{cited.index(key)+1}]"
        if token in items:
            item = items[token]
            if not item["image"]:
                extra_lines += item["text"].count("\n")
                return item["text"]
            if field in ("title","abstract","keywords"):
                errors.append(title+" · 图片请放到正文")
            if token not in labels:
                figures.append(token)
                placements[token] = (field,raw.count("\n",0,match.start())+extra_lines)
                if field == "appendix":
                    appendix_figures.append(token)
                    index = "A"+str(len(appendix_figures))
                else:
                    index = str(len(figures)-len(appendix_figures))
                labels[token] = ("Figure " if english else ("附图 " if field=="appendix" else "图 "))+index
            return labels[token]
        errors.append(title+" · 引用缺失或已变更 "+match[0][:90])
        return match[0]

    rendered = {}
    for field, title, _ in SECTIONS:
        if field in ("references", "log"):
            continue
        if english:
            title = ENGLISH[field]
        raw = draft[field].strip()
        extra_lines = 0
        if not raw and not (english and field == "appendix"):
            issues.append("待补 · "+title)
        text = TOKEN.sub(resolve, raw)
        try:
            for line in text.splitlines():
                parts = list(paper_math.pieces(line))
                if any(delimiter=="$$" for _,delimiter in parts) and len(parts)!=1:
                    raise ValueError("独立公式须单独占一行")
                for value, delimiter in parts:
                    if delimiter:
                        paper_math.convert(value)
                        formula_count += 1
                    elif paper_math.RAW_TEX.search(value):
                        raise ValueError("发现未放入公式定界符的 LaTeX 命令")
        except ValueError as exc:
            errors.append(title+" · "+str(exc))
        if "[[" in text or "[@" in text or "]]" in text:
            errors.append(title+" · 请检查引用标记")
        if re.search(r"(?<![\w\[])\[\d{1,4}\](?!\])",raw):
            issues.append(title+" · 检查手写文献编号，建议使用 [@文献键]")
        if re.search(r"待填|待补|TODO|XXX", text, re.I):
            issues.append(title+" · 有占位文字")
        if re.search(r"大学|学院|学号|指导教师|参赛队号|赛区|[\w.-]+@[\w.-]+[.]\w+", text):
            issues.append(title+" · 检查是否暴露身份")
        rendered[field] = text
    if not refs:
        issues.append("未填写参考文献")
    for key in refs:
        if key not in cited:
            issues.append("文献未引用 · "+key)
    rendered["references"] = "\n".join(f"[{i}] {refs[k]}" for i,k in enumerate(
        cited+[key for key in refs if key not in cited],1))
    if not english and not draft["log"].strip():
        issues.append("请确认 AI 使用情况并按赛规留存记录")
    if english:
        issues.extend(mcm.warnings(profile, {ENGLISH[k]: v for k,v in rendered.items()}, draft["log"]))
        if any(re.search(r"[\u3400-\u9fff]",items[k]["text"]) for k in figures):
            issues.append("图注含中文，请在 Word 中翻译并检查图内文字")
    if not any("[[" in draft[k] for k in ("methods","validation","conclusion")):
        issues.append("求解、检验和结论尚未关联项目证据")
    audit=paper_research.audit(draft,items,TOKEN)
    for row in audit:
        if row["status"]!="数值相符":
            title=next(name for key,name,_ in SECTIONS if key==row["field"])
            issues.append(title+" · "+row["q"]+" 手写值 "+row["literal"]+" · "+row["status"])
    return dict(text=rendered, audit=audit, figures=figures, figure_labels=labels, figure_placements=placements, issues=issues,
                review=dict(equations=formula_count,references=len(refs),cited=len(cited),
                            body_figures=len(figures)-len(appendix_figures),appendix_figures=len(appendix_figures)),
                errors=list(dict.fromkeys(errors)))


def word(board, compiled, items, profile=None, log=""):
    from docx import Document
    from docx.shared import Cm, Inches, Pt
    from docx.oxml import OxmlElement as xml
    from docx.oxml.ns import qn
    from docx.opc.constants import RELATIONSHIP_TYPE
    profile = profile or mcm.DEFAULT
    english = profile["style"] == "mcm"
    doc = Document()
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.core_properties.comments = ""
    section = doc.sections[0]
    section.page_width, section.page_height = (Inches(8.5), Inches(11)) if english else (Cm(21), Cm(29.7))
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(2.6)
    counter = section.header.paragraphs[0] if english else section.footer.paragraphs[0]
    counter.alignment = 2 if english else 1
    if english:
        counter.add_run("Team # "+(profile["team"] or "[Control Number]")+", Page ")
    page = xml("w:fldSimple")
    page.set(qn("w:instr"), "PAGE")
    counter._p.append(page)
    if english:
        counter.add_run(" of ")
        pages = xml("w:fldSimple")
        pages.set(qn("w:instr"), "NUMPAGES")
        counter._p.append(pages)
        update = xml("w:updateFields")
        update.set(qn("w:val"), "true")
        doc.settings.element.append(update)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(12)
    normal.font.name = "Times New Roman"
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.widow_control = True
    normal.paragraph_format.space_after = Pt(5)
    for style in ("Heading 1","Heading 2","Title"):
        doc.styles[style].paragraph_format.keep_with_next = True
        doc.styles[style].paragraph_format.keep_together = True
    doc.styles["Caption"].paragraph_format.keep_together = True
    doc.styles["Caption"].paragraph_format.keep_with_next = False
    text = compiled["text"]
    if english:
        for name, size in (("Header", 12), ("Title", 18), ("Heading 1", 14), ("Caption", 12)):
            doc.styles[name].font.name = "Times New Roman"
            doc.styles[name].font.size = Pt(size)
        cells = doc.add_table(rows=1,cols=3).rows[0].cells
        for cell, label in zip(cells, ("Problem Chosen\n"+(profile["problem"] or "[A–F]"),
                                       f"{mcm.YEAR}\nMCM/ICM\nSummary Sheet",
                                       "Team Control Number\n"+(profile["team"] or "[Control Number]"))):
            cell.text = label
            cell.paragraphs[0].alignment = 1
    def add_paragraph(line, style=None):
        if not english and not style and re.fullmatch(r"第 \d+ 问(?:　.*|详细图|核验指标)?|跨问数据关系",line):
            style = "Heading 2"
        paragraph = doc.add_paragraph(style=style)
        if style=="Heading 2":
            paragraph.paragraph_format.space_before = Pt(7)
            paragraph.paragraph_format.space_after = Pt(3)
            paragraph.paragraph_format.keep_with_next = True
        if line.strip().startswith("$$"):
            paragraph.paragraph_format.keep_together = True
            paragraph.alignment = 1
        for value, delimiter in paper_math.pieces(line):
            if delimiter:
                paper_math.append(paragraph,value,delimiter)
            else:
                paragraph.add_run(value)
        return paragraph

    def add_reference(line):
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.keep_together = True
        for part in re.split(r"(https?://[^\s<>，。；]+)",line):
            if not part.startswith(("https://","http://")):
                paragraph.add_run(part)
                continue
            target = part.rstrip(".,);]")
            link = xml("w:hyperlink")
            link.set(qn("r:id"),paragraph.part.relate_to(target,RELATIONSHIP_TYPE.HYPERLINK,is_external=True))
            run = paragraph.add_run(target)
            run.font.underline = True
            link.append(run._r)
            paragraph._p.append(link)
            paragraph.add_run(part[len(target):])

    add_paragraph(text["title"],"Title").alignment = 1
    summary_heading = doc.add_heading("Summary" if english else "摘要",1)
    summary_heading.alignment = 1
    summary_heading.paragraph_format.keep_with_next = True
    for line in text["abstract"].splitlines():
        if line.strip():
            add_paragraph(line)
    add_paragraph(("Keywords: " if english else "关键词　")+text["keywords"])
    paths = board.files()
    remaining = list(compiled["figures"])
    total = 0
    for i,(field,title,_) in enumerate(SECTIONS[3:-1],1):
        if field=="references" and not text[field].strip():
            continue
        if english:
            title = ENGLISH[field]
            if field == "appendix" and not text[field]:
                continue
        heading = doc.add_heading((f"{i}　" if field not in ("references","appendix") else "")+title,1)
        if i==1 or field == "appendix":
            heading.paragraph_format.page_break_before = True
        heading.paragraph_format.keep_with_next = True
        lines = text[field].splitlines()
        for line_number,line in enumerate(lines):
            if not line.strip():
                continue
            attached = [key for key in remaining if compiled["figure_placements"][key]==(field,line_number)]
            if field=="references":
                add_reference(line)
            elif not (len(attached)==1 and line.strip()==compiled["figure_labels"][attached[0]]):
                paragraph = add_paragraph(line)
                if field=="appendix" and re.match(r"^[\w.-]+ = ",line):
                    paragraph.paragraph_format.space_after = Pt(2)
                    paragraph.paragraph_format.line_spacing = 1.1
                    paragraph.paragraph_format.keep_together = True
                    for run in paragraph.runs:
                        run.font.size = Pt(10.5)
                next_line = next((item.strip() for item in lines[line_number+1:] if item.strip()), "")
                if attached or next_line.startswith("$$"):
                    paragraph.paragraph_format.keep_with_next = True
            for key in attached:
                label = compiled["figure_labels"][key]
                item = items[key]
                path = paths[item["image"]]
                total += path.stat().st_size
                if total > 50000000:
                    raise ValueError("图片总体积过大，请精简配图")
                data = path.read_bytes()
                version = hashlib.sha256(data).hexdigest()
                if hashlib.sha256(json.dumps([item["source"],version,item["text"]]).encode()).hexdigest()[:16] != key.split(":")[-1]:
                    raise ValueError("图片已变化，请重新核验")
                shape = doc.add_picture(io.BytesIO(data), width=Cm(15))
                if shape.height > Cm(19):
                    shape.width = int(shape.width * Cm(19) / shape.height)
                    shape.height = Cm(19)
                doc.paragraphs[-1].alignment = 1
                doc.paragraphs[-1].paragraph_format.line_spacing = 1.0
                doc.paragraphs[-1].paragraph_format.keep_with_next = True
                doc.add_paragraph(label+"　"+item["text"],style="Caption").alignment = 1
                remaining.remove(key)
    if remaining:
        raise ValueError("图片请在正文段落中首次引用")
    if english and profile["ai"] == "yes":
        doc.add_heading(mcm.AI_TITLE,1).paragraph_format.page_break_before = True
        for line in log.strip().splitlines():
            doc.add_paragraph(line)
    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()


def install(app, board):
    @app.post("/api/manuscript/pdf")
    async def pdf(request: Request, filename: str, team: str = "", ai: str = "undecided"):
        if not request.client or request.client.host not in {"127.0.0.1","::1","localhost"}:
            raise HTTPException(403)
        from starlette.concurrency import run_in_threadpool
        try:
            profile = mcm.settings(dict(style="mcm",team=team,ai=ai))
            data = bytearray()
            async for chunk in request.stream():
                if len(data)+len(chunk) >= mcm.LIMIT:
                    raise ValueError("提交 PDF 必须小于 25 MB")
                data.extend(chunk)
            return await run_in_threadpool(mcm.pdf_check, data, filename, profile)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/manuscript")
    def manuscript(body: dict, request: Request):
        if not request.client or request.client.host not in {"127.0.0.1","::1","localhost"}:
            raise HTTPException(403)
        with board.lock:
            try:
                path = board.path.parent/"manuscript.json"
                if path.is_symlink():
                    raise ValueError("稿件路径异常")
                saved = room_io.read_snapshot(path) if path.exists() else dict(revision=0,draft=EMPTY,questions=["q1"])
                action = body.get("action")
                if action not in ("load","save","check","word","compose","compose-full"):
                    raise ValueError("未知操作")
                data = saved if action=="load" else body
                fallback = mcm.DEFAULT if path.exists() else mcm.NEW
                profile = mcm.settings(data.get("profile",saved.get("profile",fallback)))
                draft, qs = data["draft"], data["questions"]
                if (not isinstance(draft,dict) or draft.keys()!=EMPTY.keys() or
                    any(not isinstance(s,str) or len(s)>80000 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]",s) for s in draft.values())
                    or not isinstance(qs,list) or not 1<=len(qs)<=20
                    or not all(isinstance(q,str) and re.fullmatch(r"q[1-9]\d{0,2}",q) for q in qs)):
                    raise ValueError("请填写 q1 至 q999 的小问，每节最多 8 万字")
                rev = saved["revision"]
                if action == "save":
                    if body.get("revision") != rev:
                        raise HTTPException(409,"另一窗口已保存，请先下载本地备份再重载")
                    rev += 1
                    room_io.atomic(path,json.dumps(dict(revision=rev,draft=draft,questions=qs,profile=profile),ensure_ascii=False))
                    return {"revision":rev}
                verify=set()
                if action in ("compose","compose-full","word","check"):
                    verify={q for q in qs if any("[["+q+":科研" in v for v in draft.values())}
                    if action.startswith("compose"):
                        verify.update([body["question"]] if body.get("question") else qs)
                items, notes = collect(board,list(dict.fromkeys(qs)),verify=verify)
                if action.startswith("compose"):
                    if body.get("revision")!=rev:
                        raise HTTPException(409,"稿件已有新版本，请刷新后再成稿")
                    target=body.get("question","")
                    if target and target not in qs:
                        raise ValueError("请选择稿件内的小问")
                    draft=compose_research(draft,items,[target] if target else qs,extended=action=="compose-full")
                result = compile_text(draft,items,profile,getattr(board,"knowledge",None))
                if action == "word":
                    if result["errors"]:
                        raise ValueError(result["errors"][0])
                    return Response(word(board,result,items,profile,draft["log"]),media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                # 大纲始终用中文标题，英文标题作为副标签随数据返回（Word 导出仍按 ENGLISH 输出）。
                sections = [(key, zh, tip, ENGLISH[key]) for key, zh, tip in SECTIONS]
                return dict(revision=rev,draft=draft,questions=qs,sections=sections,profile=profile,
                            items=items,notes=notes,compiled=result)
            except (OSError,ValueError,KeyError,TypeError) as exc:
                raise HTTPException(422,str(exc)[:180] if isinstance(exc,ValueError) else "文件或配置异常，请核对项目")
