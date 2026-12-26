"""Portability rules for published contest drafts and replay bundles."""
import hashlib
import io
import json
from pathlib import Path
import re
from xml.etree import ElementTree
import zipfile

TOOLS = (
    "series_replay.py", "solver.py", "repair.py", "model_plot.py", "summary_chart.py",
    "solver-requirements.txt",
)
ROOT = Path(__file__).resolve().parent
LOCAL = re.compile(
    r"(?<![\w/@.-])(?:file:/+[A-Za-z]:[\\/]+|file:/+|[A-Za-z]:[\\/]+|"
    r"\\\\[\w.-]+[\\/]+|/(?:Users|home|root|tmp|private|var|mnt|Volumes|workspaces?)/)"
    r"""[^\s"'<>，。、；：“”‘’）】\[\]{}|]+""",
    re.I,
)
REPLAY_NOTE = "整题复现命令见 review/复现说明.txt。"
QUESTION_NOTE = "单独复跑时，从项目目录运行编程手的求解和绘图命令。整题包支持从空目录复跑。"
FENCE = re.compile(r"(?ms)^[ \t]*(~~~|\x60{3})(?:powershell|pwsh|sh|bash|cmd|bat)?[ \t]*\n(.*?)^[ \t]*\1[ \t]*$")
QUOTED = re.compile(r"""(["'\x60])([^\n]*?)\1""")
REPLAY_TARGET = re.compile(r"(?i)(?:[\\/]solver\.py|src[\\/]q[1-9]\d{0,2}_plot\.py)\b")
CUE = re.compile(r"(?:项目根目录复现命令为|复现时在项目根目录运行以下 (?:PowerShell )?命令)[。！!：:]*")
LOCAL_RECEIPT = re.compile(r"\bresults/q[1-9]\d{0,2}_(run|manifest)\.json\b")


def machine_command(line):
    text = line.strip()
    return (LOCAL.search(text) and REPLAY_TARGET.search(text) and
            (text.startswith("& ") or re.match(r"""(?:"[^"]+"|'[^']+'|\S*python(?:\.exe)?\b)""",text,re.I)))


def clean_text(text, project, *, note=REPLAY_NOTE):
    """Make known paths relative, and redirect commands tied to a local interpreter."""
    def fence(match):
        lines = [line for line in match[2].splitlines() if line.strip()]
        return note if lines and all(machine_command(line) for line in lines) else match[0]

    text = FENCE.sub(fence,text)
    roots = [(Path(project).as_posix().rstrip("/"),""),(ROOT.as_posix().rstrip("/"),"replay/")]

    def relative(raw):
        normalized = raw.replace("\\","/")
        for root, prefix in roots:
            sensitive = not re.match(r"^[A-Za-z]:",root)
            value = normalized if sensitive else normalized.casefold()
            base = root if sensitive else root.casefold()
            if value==base:
                return prefix.rstrip("/") or "."
            if value.startswith(base+"/"):
                tail = normalized[len(root)+1:]
                if tail and not {"","..","."}.intersection(tail.split("/")) and ":" not in tail:
                    return prefix+tail
        return "（本机路径已省略）"

    def quoted(match):
        return match[1]+relative(match[2])+match[1] if LOCAL.match(match[2]) else match[0]

    lines = []
    for line in text.splitlines():
        edited = note if machine_command(line) else LOCAL.sub(
            lambda match:relative(match[0]),QUOTED.sub(quoted,CUE.sub("",line)))
        edited = LOCAL_RECEIPT.sub(lambda match:"本机运行回执" if match[1]=="run" else "本机求解清单",edited)
        if edited != note or not lines or lines[-1] != note:
            lines.append(edited)
    return "\n".join(lines).strip()


def clean_tree(value, project):
    """Clean prose in the plan and evaluation records without changing their keys."""
    if isinstance(value,str):
        return clean_text(value,project)
    if isinstance(value,dict):
        return {key:clean_tree(item,project) for key,item in value.items()}
    if isinstance(value,list):
        return [clean_tree(item,project) for item in value]
    return value


def text_values(value):
    if isinstance(value,str):
        yield value
    elif isinstance(value,dict):
        yield from value
        for item in value.values():
            yield from text_values(item)
    elif isinstance(value,list):
        for item in value:
            yield from text_values(item)


def verify_text(data, name):
    text = data.decode("utf-8-sig","replace")
    values = text_values(json.loads(text)) if name.endswith(".json") else [text]
    if any(LOCAL.search(value) for value in values):
        raise ValueError("交付文件含本机绝对路径，请改为相对路径后重新交付 · "+name)


def check_flow(data):
    """Verify pagination constraints in new managed drafts, without guessing page numbers."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    m = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
    with zipfile.ZipFile(io.BytesIO(data)) as doc:
        body = ElementTree.fromstring(doc.read("word/document.xml")).find(w+"body")
    paragraphs = body.findall(w+"p")
    counts = dict(headings=0, captions=0, displays=0, formula_leads=0)
    def enabled(p, key):
        prop = p.find(w+"pPr/"+w+key)
        return prop is not None and prop.get(w+"val","1") not in ("false","0","off")
    def style(p):
        node = p.find(w+"pPr/"+w+"pStyle")
        return node.get(w+"val") if node is not None else ""
    for i,p in enumerate(paragraphs):
        following = paragraphs[i+1] if i+1<len(paragraphs) else None
        if style(p) in ("Heading1","Heading2"):
            if (following is None or not enabled(p,"keepNext") or enabled(following,"pageBreakBefore")
                    or not ("".join(following.itertext()).strip() or following.find(".//"+w+"drawing") is not None)):
                raise ValueError("章节标题缺少后续内容或分页保护")
            counts["headings"] += 1
        if p.find(".//"+w+"drawing") is not None:
            if (following is None or not enabled(p,"keepNext") or style(following)!="Caption"
                    or enabled(following,"pageBreakBefore")):
                raise ValueError("插图与图注缺少同页保护")
            counts["captions"] += 1
        if p.find(m+"oMathPara") is not None:
            if not enabled(p,"keepLines"):
                raise ValueError("独立公式缺少分页保护")
            counts["displays"] += 1
        elif (following is not None and following.find(m+"oMathPara") is not None
              and style(p) not in ("Heading1","Heading2")):
            text = "".join(p.itertext()).strip()
            if text and text[-1] in (":","："):
                if not enabled(p,"keepNext") or enabled(following,"pageBreakBefore"):
                    raise ValueError("公式引导段缺少同页保护")
                counts["formula_leads"] += 1
    return counts


def check_document(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as doc:
        for entry in doc.infolist():
            if not entry.filename.startswith("word/") or not entry.filename.endswith((".xml",".rels")):
                continue
            root = ElementTree.fromstring(doc.read(entry))
            if entry.filename.endswith(".rels"):
                values = [node.get("Target","") for node in root]
            else:
                paragraphs = root.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p")
                values = ["".join(p.itertext()) for p in paragraphs]
            for value in values:
                if LOCAL.search(value):
                    raise ValueError("Word 中仍有本机绝对路径 · "+name)


def check_question(data, q):
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        for entry in bundle.infolist():
            name = entry.filename
            if name.endswith(".docx"):
                check_document(bundle.read(entry),f"{q}/{name}")
            elif name.endswith((".py",".json",".txt",".csv",".md")):
                verify_text(bundle.read(entry),f"{q}/{name}")


def add_tools(archive):
    hashes = {}
    for filename in TOOLS:
        name = "replay/"+filename
        data = (ROOT/filename).read_bytes()
        archive.writestr(name,data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


def instructions(external):
    attachment = ("需另行取得原始附件。按 review/dependencies.json 的 external_inputs 将同版本文件放入解压目录下的 inputs，再给运行命令加 --inputs inputs。"
                  if external else "此包无需另行提供原始附件。跨问输入会由本次复跑重新生成。")
    return (
        "保留原始整题 ZIP，并在任意目录解压。以下命令在解压目录运行，"
        "把 ../series-delivery.zip 换成原 ZIP 的相对路径。仅对信任的脚本执行复跑。\n\n"
        "先校验包，普通 Python 3.12 或更新版本即可，无需安装 ModelTeam Studio：\n"
        'python -X utf8 replay/series_replay.py "../series-delivery.zip"\n\n'
        "Windows PowerShell 复跑（旧版 Python 若无法安装固定依赖，请使用 Python 3.14）：\n"
        "python -m venv replay/.venv/solver\n"
        "./replay/.venv/solver/Scripts/python.exe -m pip install -r replay/solver-requirements.txt\n"
        './replay/.venv/solver/Scripts/python.exe -X utf8 replay/series_replay.py "../series-delivery.zip" --run --output replayed\n\n'
        "macOS/Linux 可用同一命令流程，将解释器换为 replay/.venv/solver/bin/python。\n"
        +attachment+"\n"
        "绘图需要可用字体。跨系统的字体或渲染器不同可能影响图像字节。"
        "返回码 0 表示本次校验通过，1 表示未完成或数据不符，2 表示数据通过但部分图像需目视比较。"
        "Word 分页、图面和参考文献事实仍需人工审阅。\n"
    )
