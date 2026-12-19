"""Validate delimited formulas and convert them to editable Word equations."""
import re
from functools import lru_cache

from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

DOLLAR = re.compile(r"(?<!\\)\$\$|(?<!\\)\$")
RAW_TEX = re.compile(r"\\(?:frac|sqrt|begin|end|mathrm|mathbf|operatorname)\s*\{|\\(?:alpha|beta|theta|lambda|sum|int)(?![\w\\])")


def pieces(text):
    """Yield (text, delimiter), rejecting an incomplete or nested formula."""
    offset, start, delimiter = 0, None, None
    for match in DOLLAR.finditer(text):
        if start is None:
            if match.start() > offset:
                yield text[offset:match.start()].replace(r"\$", "$"), ""
            start, delimiter = match.end(), match.group()
        else:
            formula = text[start:match.start()].strip()
            if match.group() != delimiter or not formula or len(formula)>3000:
                raise ValueError("公式定界符不匹配、内容为空或超过 3000 字")
            yield formula, delimiter
            offset, start = match.end(), None
    if start is not None:
        raise ValueError("公式缺少闭合定界符。美元符号请写成 \\$ 或使用币种文字")
    if offset < len(text):
        yield text[offset:].replace(r"\$", "$"), ""


@lru_cache(maxsize=128)
def convert(formula):
    try:
        from latex2mathml.converter import convert as to_mathml
        from mathml2omml import convert as to_omml
    except ImportError as exc:
        raise ValueError("缺少 Word 公式组件，请运行环境检测与修复") from exc
    if re.search(r"\\(?:def|gdef|newcommand|renewcommand|input|include)\b",formula):
        raise ValueError("公式仅接受数学命令")
    try:
        result = to_omml(to_mathml(formula))
        element = parse_xml(f"<m:oMath {nsdecls('m')}>"+result.removeprefix("<m:oMath>").removesuffix("</m:oMath>")+"</m:oMath>")
    except Exception as exc:
        raise ValueError("Word 公式无法转换 · "+formula[:80]) from exc
    terms = [item.text or "" for item in element.iter(qn("m:t"))]
    if not any(s.strip() for s in terms) or any(re.search(r"\\[A-Za-z]+",s) for s in terms):
        raise ValueError("Word 公式含未识别命令 · "+formula[:80])
    return result


def append(paragraph, formula, delimiter):
    result = convert(formula)
    expr = parse_xml(result.replace("<m:oMath>",f"<m:oMath {nsdecls('m')}>",1))
    if delimiter == "$$":
        frame = OxmlElement("m:oMathPara")
        props = OxmlElement("m:oMathParaPr")
        alignment = OxmlElement("m:jc")
        alignment.set(qn("m:val"),"center")
        props.append(alignment)
        frame.append(props)
        frame.append(expr)
        expr = frame
        paragraph.paragraph_format.keep_together = True
    paragraph._p.append(expr)
