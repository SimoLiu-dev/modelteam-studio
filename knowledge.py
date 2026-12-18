"""Local, per-room document library. Raw uploads never enter the chat or project tree."""
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import unicodedata
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel, Field

MAX_BYTES = 12 * 1024 * 1024
MAX_CHARS = 1_000_000
TYPES = {".txt", ".md", ".docx", ".pdf"}
ALIASES = (
    ("层次分析", "ahp"), ("灰色预测", "gm11"), ("主成分分析", "pca"),
    ("随机森林", "random forest"), ("时间序列", "time series"),
    ("线性规划", "linear programming"), ("遗传算法", "genetic algorithm"),
    ("均方根误差", "rmse"), ("平均绝对误差", "mae"), ("支持向量机", "svm"),
    ("优劣解距离法", "topsis"), ("蒙特卡洛", "monte carlo"),
    ("灵敏度分析", "敏感性分析", "sensitivity analysis"),
)


class InvalidDocument(ValueError):
    pass


def sections(raw, ext):
    stream = io.BytesIO(raw)
    if ext == ".pdf":
        from pypdf import PdfReader
        pdf = PdfReader(stream)
        if pdf.is_encrypted:
            raise InvalidDocument("请先在本机解密 PDF。")
        if len(pdf.pages) > 400:
            raise InvalidDocument("PDF 最多 400 页，请拆分后导入。")
        for i, page in enumerate(pdf.pages, 1):
            yield f"第 {i} 页", page.extract_text() or ""
    elif ext == ".docx":
        with zipfile.ZipFile(stream) as z:
            if len(z.infolist()) > 1500 or sum(i.file_size for i in z.infolist()) > 48*1024*1024:
                raise InvalidDocument("Word 解压后过大，请精简图片或拆分。")
        from docx import Document
        from docx.table import Table
        stream.seek(0)
        for i, block in enumerate(Document(stream).iter_inner_content(), 1):
            if isinstance(block, Table):
                yield f"正文块 {i} · 表格", "\n".join(" | ".join(c.text for c in row.cells) for row in block.rows)
            else:
                yield f"正文块 {i}", block.text
    else:
        text = raw.decode("utf-8-sig")
        if "\0" in text:
            raise InvalidDocument("仅支持 UTF-8 文本。")
        for i, line in enumerate(text.splitlines(), 1):
            yield f"第 {i} 行", line


def split(raw, ext):
    chunks, size = [], 0
    buffer, start, end = "", "", ""

    def flush():
        if buffer:
            location = start if start == end else start+" 至 "+end
            chunks.append((location, buffer))

    for label, body in sections(raw, ext):
        body = body.replace("\x00", "").strip()
        if not body:
            continue
        size += len(body)
        if size > MAX_CHARS:
            raise InvalidDocument("解析后超过 100 万字符，请拆分文档。")
        if ext == ".pdf" or len(buffer)+len(body) > 720:
            flush()
            buffer = ""
        if not buffer:
            start = label
        end = label
        while len(body) > 720:
            chunks.append((label, body[:720]))
            body = body[640:]
        buffer = (buffer+"\n"+body).strip()
    flush()
    if not chunks:
        raise InvalidDocument("未提取到正文。扫描件请先在本地进行 OCR。")
    return chunks


def parse(raw, ext):
    if ext in {".txt", ".md"}:
        return split(raw, ext)
    # Keep slow or malformed binary input off the HTTP worker's interpreter.
    try:
        proc = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), ext],
                              input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=25, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise InvalidDocument("解析超时，请拆分或简化文档。") from None
    if proc.returncode:
        raise InvalidDocument("无法读取文档，请检查格式与完整性。")
    result = json.loads(proc.stdout)
    if isinstance(result, str):
        raise InvalidDocument(result)
    return result


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def tokens(text):
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", normalize(text)):
        if word[0].isascii():
            yield word[:60]
        else:
            for i in range(len(word)-1):
                yield word[i:i+2]
            yield from word


class Library:
    def __init__(self, folder):
        self.path = Path(folder)/"knowledge-v1.sqlite3"

    @contextmanager
    def db(self):
        if self.path.is_symlink():
            raise InvalidDocument("知识库路径不可用。")
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE IF NOT EXISTS docs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, digest TEXT UNIQUE,
                    count INTEGER, added INTEGER DEFAULT (unixepoch()));
                CREATE VIRTUAL TABLE IF NOT EXISTS parts USING fts5(
                    terms, title, body UNINDEXED, loc UNINDEXED, doc UNINDEXED);
            """)
            with db:
                yield db

    def documents(self):
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT id,name,count,added FROM docs ORDER BY id DESC")]

    def ingest(self, name, raw):
        name = re.split(r"[/\\]", name)[-1].strip()
        ext = Path(name).suffix.lower()
        if ext not in TYPES or len(name) > 180 or any(ord(c)<32 for c in name):
            raise InvalidDocument("支持 PDF、DOCX、Markdown 和 TXT，文件名最多 180 字符。")
        if not raw or len(raw)>MAX_BYTES:
            raise InvalidDocument("文件为空或超过 12 MB。")
        digest = hashlib.sha256(raw).hexdigest()
        with self.db() as db:
            existing = db.execute("SELECT id,name FROM docs WHERE digest=?", (digest,)).fetchone()
            if existing:
                return dict(existing, duplicate=True)
        chunks = parse(raw, ext)
        title = " ".join(tokens(Path(name).stem))
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("INSERT OR IGNORE INTO docs(name,digest,count) VALUES(?,?,?)",
                             (name,digest,len(chunks)))
            if not cur.rowcount:
                return dict(db.execute("SELECT id,name FROM docs WHERE digest=?", (digest,)).fetchone(),duplicate=True)
            key = cur.lastrowid
            db.executemany("INSERT INTO parts VALUES(?,?,?,?,?)",
                           ((" ".join(tokens(body)),title if i==0 else "",body,loc,key) for i,(loc,body) in enumerate(chunks)))
        return dict(id=key, name=name, duplicate=False, count=len(chunks))

    def remove(self, key):
        with self.db() as db:
            db.execute("DELETE FROM parts WHERE doc=?", (key,))
            return bool(db.execute("DELETE FROM docs WHERE id=?", (key,)).rowcount)

    def search(self, query, document=None):
        q = normalize(query)
        def phrase(text):
            # Chinese bigrams are contiguous in the index. Match an entire alias,
            # so that “AHP” cannot retrieve arbitrary occurrences of “分析”.
            units = [t for t in tokens(text) if t.isascii() or len(t)>1]
            return '"'+" ".join(units)+'"' if units else None

        terms = set(tokens(q))
        if not terms:
            return []
        terms = {t for t in terms if len(t)>1 or t.isascii() or len(q)==1} or terms
        aliases = set()
        for group in ALIASES:
            if any((a in q if not a.isascii() else re.search(r"(?<![a-z0-9])"+a+r"(?![a-z0-9])", q)) for a in group):
                aliases.update(group)
        expressions = {phrase(a) for a in aliases}
        if q not in aliases:
            expressions.update('"'+t+'"' for t in terms)
        expr = " OR ".join(sorted(expressions))
        sql = """SELECT parts.rowid AS part,doc,name,loc,body,bm25(parts,1,0.25) AS rank
                 FROM parts JOIN docs ON docs.id=parts.doc WHERE parts MATCH ?"""
        args = [expr]
        if document is not None:
            sql += " AND doc=?"
            args.append(document)
        with self.db() as db:
            order = " ORDER BY rank,parts.rowid LIMIT 100"
            rows = db.execute(sql+order,args).fetchall()
            # A long source can fill the first page with partial or title hits.
            if len(rows)==100 and phrase(q):
                exact = db.execute(sql+order,["terms : "+phrase(q),*args[1:]]).fetchall()
                rows = list({r["part"]:r for r in [*exact,*rows]}.values())
        def score(row):
            body = normalize(row["body"])
            return (q in body, any(a in body for a in aliases), -row["rank"])
        return [dict(part=r["part"],doc=r["doc"],name=r["name"],location=r["loc"],text=r["body"])
                for r in sorted(rows,key=score,reverse=True)[:12]]


    def context(self, document, part):
        with self.db() as db:
            rows = db.execute("""SELECT rowid AS part,loc AS location,body AS text FROM parts
                                 WHERE doc=? AND rowid BETWEEN ? AND ? ORDER BY rowid""",
                              (document,part-1,part+1)).fetchall()
        if not any(r["part"]==part for r in rows):
            return None
        return [dict(row) for row in rows if row["part"]!=part]


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=120)
    document: int | None = Field(default=None, gt=0, le=2**63-1)


def install(app, folder):
    library = Library(folder)

    @app.get("/api/knowledge")
    def documents():
        return library.documents()

    @app.post("/api/knowledge")
    def upload(file: UploadFile):
        try:
            return library.ingest(file.filename or "", file.file.read(MAX_BYTES+1))
        except InvalidDocument as exc:
            raise HTTPException(422, str(exc)) from exc
        except UnicodeError as exc:
            raise HTTPException(422, "请将文本另存为 UTF-8 后导入。") from exc

    @app.post("/api/knowledge/search")
    def search(body: Query):
        return library.search(body.query,body.document)

    @app.get("/api/knowledge/{key}/context/{part}")
    def context(key: int, part: int):
        if not (0 < key < 2**63 and 0 < part < 2**63-1):
            raise HTTPException(404, "片段不存在。")
        rows = library.context(key,part)
        if rows is None:
            raise HTTPException(404, "片段已移除，请重新检索。")
        return rows

    @app.delete("/api/knowledge/{key}")
    def delete(key: int):
        if not 0 < key < 2**63 or not library.remove(key):
            raise HTTPException(404, "文档不存在。")
        return {"ok":True}


if __name__ == "__main__":
    try:
        print(json.dumps(split(sys.stdin.buffer.read(MAX_BYTES+1),sys.argv[1])))
    except InvalidDocument as exc:
        print(json.dumps(str(exc)))
