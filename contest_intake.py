"""Local contest outline extraction. Preview never writes files or contacts agents."""
import json
from pathlib import Path
import re
import sqlite3

from fastapi import HTTPException, UploadFile

import delivery
import knowledge
import programmer
import room_io

LIMIT = 80000
CN = "一二三四五六七八九十"
NUM = rf"(?:\d{{1,3}}|[{CN}]{{1,3}})"
HEAD = re.compile(rf"^(?:问题\s*[(（]?({NUM})[)）]?|第\s*({NUM})\s*问|(?:task|question|problem|q)\s*#?\s*(\d{{1,3}}))"
                  rf"(?![\d{CN}])(?:(?:\*\*)?[ \t]*[:：、.．\-—](?:\*\*)?|[ \t]+|$)",re.I)
LIST = re.compile(rf"^(?:[（(]({NUM})[)）]|({NUM})[.．、)）](?!\d))")
REF = re.compile(rf"(?:问题\s*[(（]?({NUM})|第\s*({NUM})\s*问|(?:\btask|\bquestion|\bproblem|\bq)\s*#?\s*(\d{{1,3}}))"
                 rf"(?![\d{CN}])|上一问|previous (?:task|question|problem)",re.I)
NEGATIVE = re.compile(r"(?:不依赖|无需|不使用|不考虑|独立于|independent of|without)\s*(?:使用|参考|考虑|using)?\s*$",re.I)
ATTACH = re.compile(rf"(?:附件|附表|attachment|file)\s*[-_#]?\s*({NUM})(?![\d{CN}])",re.I)
FILENAME = re.compile(r"[\w.-]{1,160}\.(?:xlsx?|csv|tsv|json|mat|parquet|np[yz]|txt|pdf|docx|png|jpe?g)(?![a-z0-9])",re.I)


def number(raw):
    if raw.isdecimal():
        return int(raw)
    if raw in CN and len(raw)==1:
        return CN.index(raw)+1
    if raw=="二十":
        return 20
    if len(raw)==2 and raw[0]=="十" and raw[1] in CN[:9]:
        return 11+CN.index(raw[1])
    raise ValueError("请使用 1–20 编号。")


def first_number(match):
    return next((number(v) for v in match.groups() if v),None)


def dependencies(body, index, notes):
    found = set()
    for group in re.finditer(r"(?<!上)前([两一二三四五六七八九十\d]{1,3})问",body):
        if NEGATIVE.search(body[max(0,group.start()-36):group.start()]):
            continue
        count = number(group[1].replace("两","二"))
        if count==1 and index>1 or count==index-1 and count>0:
            found.update(range(index-count,index))
        else:
            notes.append("请核对前置关系 · "+group[0])
    for m in REF.finditer(body):
        if NEGATIVE.search(body[max(0,m.start()-36):m.start()]):
            continue
        n = first_number(m)
        if n is None:
            n = index-1
        if 0<n<index:
            found.add(n)
        elif n!=index:
            notes.append("请核对前置关系 · "+m[0])
    return ["q"+str(n) for n in sorted(found)]


def attachments(body, files, notes):
    normalized = knowledge.normalize(body)
    names = {f:knowledge.normalize(Path(f).name) for f in files}
    chosen = set()
    for m in FILENAME.finditer(normalized):
        hits = [k for k,v in names.items() if m[0].endswith(v) and
                (m[0]==v or not re.match(r"[a-z0-9_.-]",m[0][-len(v)-1]))]
        if hits:
            chosen.add(max(hits,key=lambda k:len(names[k])))
        else:
            notes.append("未匹配文件 · "+m[0])
    for m in ATTACH.finditer(normalized):
        n = first_number(m)
        hits = [k for k,v in names.items() if any(first_number(x)==n for x in ATTACH.finditer(v))]
        if len(hits)==1:
            chosen.add(hits[0])
        elif not chosen.intersection(hits):
            notes.append(("对应多个文件，请手选 · " if hits else "未匹配附件 · ")+m[0])
    return sorted(chosen)


def split(text, files):
    if not isinstance(text,str) or len(text)>LIMIT or "\0" in text:
        raise ValueError("请提供不超过 8 万字符的赛题文本。")
    lines = [line.strip() for line in text.splitlines()]
    headings = [re.sub(r"^(?:#{1,6}\s*|[-*•]\s+)", "",line).removeprefix("**") for line in lines]
    for pattern in (HEAD,LIST):
        markers = [(i,m) for i,line in enumerate(headings) if (m:=pattern.match(line))]
        if len(markers)>=2:
            break
    if not 2<=len(markers)<=20:
        raise ValueError("请将 2–20 问分别另起一行，以“问题一”、“第 2 问”或“Task 1:”等编号开头。")
    if [first_number(m) for _,m in markers]!=list(range(1,len(markers)+1)):
        raise ValueError("题号有重复或跳号。请从 1 开始连续编号，每问单独起行。")
    intro = "\n".join(lines[:markers[0][0]]).strip()
    name = intro.split("\n")[0].lstrip("# ").strip("*")[:80]
    questions = []
    for index,(start,marker) in enumerate(markers,1):
        stop = markers[index][0] if index<len(markers) else len(lines)
        body = "\n".join([headings[start][marker.end():],*lines[start+1:stop]]).strip()
        if not body:
            raise ValueError(f"第 {index} 问缺少正文。")
        notes = []
        goal = body
        if intro:
            if len(intro)<=400 and len(body)+len(intro)+12<=1600:
                goal = "背景："+intro+"\n本问："+body
            else:
                notes.append("较长的公共背景未写入，请补充相关约束。")
        if len(goal)>1600:
            notes.append("本问超过 1600 字，请精简后再保存。")
        questions.append(dict(channel=f"q{index}",line=start+1,title=" ".join(body.split())[:300],goal=goal,
                              depends=dependencies(body,index,notes),inputs=attachments(body,files,notes),
                              warnings=list(dict.fromkeys(notes))[:12]))
    return dict(name=name,questions=questions)


def join_parts(parts):
    # The library splits long paragraphs into 720-character chunks with an 80-character overlap.
    chunks = []
    previous = ""
    size = 0
    for loc,body in parts:
        overlap = previous==loc and chunks and len(chunks[-1])>=720 and chunks[-1][-80:]==body[:80]
        segment = body[80:] if overlap else body
        size += len(segment)+(1 if chunks and not overlap else 0)
        if size>LIMIT:
            raise ValueError("赛题超过 8 万字符，请选择相关段落粘贴。")
        if overlap:
            chunks[-1]+=segment
        else:
            chunks.append(segment)
        previous = loc
    if not chunks:
        raise ValueError("未找到正文，请刷新知识库后重试。")
    return "\n".join(chunks)


def candidates(board):
    return sorted(name for name in board.files() if name.startswith("inputs/") and
                  "@" not in name and not name.startswith("inputs/handoff_"))


def preview(board, text):
    files = candidates(board)
    draft = split(text,files)
    channels = set(board.contest.channels())
    for item in draft["questions"]:
        q = item["channel"]
        if q not in channels:
            raise ValueError(f"请先在聊天室新增 {q} 等缺少的分题频道，然后重新拆题。")
        path = board.path.parent/f"programmer-{q}.json"
        if path.is_symlink():
            raise ValueError(q+" 配置路径异常。")
        if path.exists():
            saved = room_io.read_snapshot(path)
            cfg = programmer.validate(saved["config"])
            item["saved"] = dict(revision=saved["revision"],goal=cfg["goal"],inputs=cfg["inputs"],
                                 experiment="experiment" in cfg)
    return dict(draft,files=files)


def prepare(board, plan, drafts):
    """Preflight every selected question under the room lock before creating any new config."""
    questions = {item["channel"]:item for item in plan["questions"]}
    if not isinstance(drafts,dict) or drafts.keys()!=questions.keys():
        raise ValueError("勾选的小问与预览不一致，请重新拆题。")
    pending = {}
    available = set(candidates(board))
    revisions = {}
    for q,item in questions.items():
        row = drafts[q]
        if not isinstance(row,dict) or type(row.get("revision")) is not int:
            raise ValueError("分题预览无效，请重新拆题。")
        path = board.path.parent/f"programmer-{q}.json"
        if path.is_symlink():
            raise ValueError(q+" 配置路径异常。")
        revision = row["revision"]
        if revision:
            cfg = delivery.saved_configuration(board,q,revision)
        else:
            if path.exists():
                raise ValueError(q+" 已在别处保存，请重新拆题。")
            cfg = programmer.validate(dict(goal=row.get("goal"),inputs=row.get("inputs"),
                                           formula=row.get("formula"),seed=42,timeout=300))
            if not cfg["goal"].strip():
                raise ValueError(q+" 请填写求解目标。")
            if not available.issuperset(cfg["inputs"]):
                raise ValueError(q+" 请检查输入文件，不能手选历史交接表。")
            pending[path] = json.dumps(dict(config=cfg,revision=1),ensure_ascii=False)
        if len(cfg["inputs"])+len(item["depends"])>64:
            raise ValueError(q+" 交接后输入超过 64 份。")
        issues = programmer.inspect_task(board,q,cfg)["issues"]
        if issues:
            raise ValueError(q+" · "+"、".join(issues))
        revisions[q] = revision or 1
    created = []
    try:
        for path,content in pending.items():
            with path.open("x",encoding="utf8") as f:
                created.append(path)
                f.write(content)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return revisions


def install(app,series):
    b=series.board

    @app.get("/api/series/inputs")
    def available_inputs():
        with b.lock:
            return candidates(b)

    @app.post("/api/series/document")
    def document(file:UploadFile):
        ext=Path(file.filename or "").suffix.lower()
        raw=file.file.read(knowledge.MAX_BYTES+1)
        if ext not in knowledge.TYPES or not 0<len(raw)<=knowledge.MAX_BYTES:
            raise HTTPException(422,"请选择 12 MB 以内的 PDF、DOCX、TXT 或 Markdown 文件。")
        try:
            return {"text":join_parts(knowledge.parse(raw,ext))}
        except UnicodeError as exc:
            raise HTTPException(422,"请将文本另存为 UTF-8 后导入。") from exc
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/series/preview")
    def read(body:dict):
        try:
            doc=body.get("document")
            if doc is not None:
                if type(doc) is not int or not 0<doc<2**63:
                    raise ValueError("请选择知识库文档。")
                with b.knowledge.db() as db:
                    return {"text":join_parts(db.execute(
                        "SELECT loc,body FROM parts WHERE doc=? ORDER BY rowid",(doc,)))}
            with b.lock:
                return preview(b,body.get("text"))
        except (OSError,sqlite3.Error,KeyError,TypeError) as exc:
            raise HTTPException(409,"请检查文档与分题配置是否可读。") from exc
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
