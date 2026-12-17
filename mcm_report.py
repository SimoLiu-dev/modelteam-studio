"""2027 COMAP MCM/ICM manuscript settings and local PDF preflight."""
import io
import re

YEAR = 2027
LIMIT = 25_000_000
AI_TITLE = "Report on Use of AI"
CONTROL = re.compile(r"[0-9]{1,15}")
DEFAULT = {"style": "cumcm", "team": "", "problem": "", "ai": "undecided"}
NEW = {**DEFAULT, "style": "mcm"}


def settings(raw):
    if not isinstance(raw, dict) or not raw.keys() <= DEFAULT.keys():
        raise ValueError("论文格式配置不合法")
    profile = DEFAULT | raw
    if (profile["style"] not in ("cumcm", "mcm") or
        profile["ai"] not in ("undecided", "no", "yes") or
        not isinstance(profile["team"], str) or
        (profile["team"] and not CONTROL.fullmatch(profile["team"])) or
        profile["problem"] not in ("", "A", "B", "C", "D", "E", "F")):
        raise ValueError("请检查队伍编号、题号和 AI 使用选项")
    return profile


def warnings(profile, text, log):
    issues = []
    if not profile["team"]:
        issues.append("填写 Team Control Number")
    if not profile["problem"]:
        issues.append("选择 COMAP 赛题 A–F")
    if profile["ai"] == "undecided":
        issues.append("确认是否使用了 AI")
    if profile["ai"] == "yes" and not log.strip():
        issues.append("填写 Report on Use of AI 并核对正文标注与参考文献")
    if profile["ai"] == "no" and log.strip():
        issues.append("已选择未使用 AI，但稿件中仍有使用记录，请核对")
    for label, value in text.items():
        if re.search(r"[\u3400-\u9fff]", value):
            issues.append(label+" · 检查英文表达和引用文字")
    return issues


def pdf_check(blob, filename, profile):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    if len(blob) >= LIMIT:
        raise ValueError("提交 PDF 必须小于 25 MB")
    if not blob.startswith(b"%PDF-"):
        raise ValueError("请选择 PDF 文件")
    try:
        doc = PdfReader(io.BytesIO(blob))
        if doc.is_encrypted:
            raise ValueError("请检查未加密的 PDF")
        total = len(doc.pages)
        if not total or total > 200:
            raise ValueError("PDF 页数异常，请在阅读器中检查")
        lines = [[line.strip() for line in page.extract_text().splitlines() if line.strip()]
                 for page in doc.pages]
    except (PdfReadError, OSError, RecursionError, KeyError, IndexError, TypeError) as exc:
        raise ValueError("无法读取 PDF，请从排版软件重新导出") from exc
    issues, manual = [], []
    if not profile["team"] or filename != profile["team"]+".pdf":
        issues.append("文件应以队伍控制编号命名，例如 0000000.pdf")
    header = re.compile(r"Team\s*#\s*"+re.escape(profile["team"])+
                        r"\s*,?\s*Page\s+([0-9]+)(?:\s+of\s+[0-9]+)?\s*$", re.I)
    missing = []
    report = None
    for number, page_lines in enumerate(lines, 1):
        match = next((m for line in page_lines[:4] if (m := header.fullmatch(line))), None)
        if not match or int(match[1]) != number or not profile["team"]:
            missing.append(number)
        content = [line for line in page_lines[:5] if not header.fullmatch(line)]
        if number > 1 and content and content[0].casefold() == AI_TITLE.casefold():
            if report is None:
                report = number
            else:
                issues.append("检测到多个 AI 使用报告标题，请核对第 "+str(number)+" 页")
    solution = report-1 if report else total
    if solution > 25:
        issues.append(f"主报告共 {solution} 页，超过 25 页上限")
    if missing:
        manual.append("请核对这些页顶部的队伍编号与页码 · "+", ".join(map(str,missing)))
    if "summary sheet" not in " ".join(lines[0][:16]).casefold():
        manual.append("第一页未识别到 Summary Sheet 标题，请打开 PDF 确认")
    if profile["ai"] == "yes" and report is None:
        issues.append("未识别到另起页的 Report on Use of AI，请检查标题及位置")
    if profile["ai"] == "no" and report:
        issues.append("选择了未使用 AI，但 PDF 中识别到 AI 使用报告")
    if profile["ai"] == "undecided":
        manual.append("请先设置 AI 使用情况")
    if any(not page_lines for page_lines in lines):
        manual.append("部分页面无法提取文字，请核对文本、页眉和排列顺序")
    manual.append("请人工核对首页官方版式、字号、英文、匿名、引文、AI 披露及所选赛题的专门要求")
    return dict(total=total, solution=solution, ai_pages=total-solution,
                size=len(blob), issues=issues, manual=manual)
