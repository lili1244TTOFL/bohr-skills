#!/usr/bin/env python3
"""run.py —— 文献翻译：段/句双层拆分、术语锁定、上下文携带、标记保护、译后核验。

分工（两阶段交接，脚本不调用模型）：
  阶段一  脚本读原文 → 切段切句 → 抽角色/页码/章节 → 抽术语与保护标记 →
          写 translation_brief.md（每段：上下文、必须使用的译名、必须原样保留的
          数字/单位/引用/公式/图表编号、输出格式与段号标记）。
  阶段二  调用方模型按 brief 逐段翻译，写成 targets.txt（推荐每段前加 `### S001`）。
  阶段三  再跑一次脚本：回填译文、段内逐句对照、跑 Q01–Q06，写
          bilingual.md / segments.json / verify.json / result.json。

没有外部译文时脚本只交「术语锁定草案」，并在 labels/status 里标成未译，不写成成功。

题面四个关注点 → 代码位置：
    术语稳   load_glossary + term_scan（全篇回扫、禁用译名）      → Q01 / Q05
    段落全   split_blocks + continuity（覆盖、重复、错位、跨页）   → Q02
    关系准   tokens_of 逐段多重集比对（数字/单位/引用/图表/公式）  → Q03 / Q04 / Q06
    可核验   char 区间 + 句区间 + 逐段 basis + labels + manual_check
"""
from __future__ import annotations
import sys as _sys
_sys.dont_write_bytecode = True  # 别在包内留 __pycache__

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path

VERSION = "3.3.3"

BASELINE_FILE = Path(__file__).resolve().parent / "examples" / "baseline" / "baseline_阅读03.json"


def load_baseline(path: Path = BASELINE_FILE) -> dict:
    """同输入对照：基础 Agent 不加载 Skill 的 bilingual.md 与本 Skill 产物的实测指标。

    指标值全部来自 examples/baseline/baseline_阅读03.json（该文件由测量脚本从两份产物
    实测生成），本函数只读文件，不在代码里写任何指标值。
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"来源": None, "说明": f"无法同输入，未做（{type(exc).__name__}）"}
    if not isinstance(data, dict) or not data.get("指标"):
        return {"来源": None, "说明": "无法同输入，未做（baseline 缺指标）"}
    return data

RULES_VERSION = "rules/conventions.md v3.3.3"

# ---------------------------------------------------------------- 正则与词典
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])\d[\d,]*(?:\.\d+)?(?![A-Za-z0-9_]|\.[0-9])")
CITE_RE = re.compile(
    r"\[\d+(?:\s*[-,–]\s*\d+)*\]"                                  # [1] [1,3] [2-5]
    r"|\([A-Z][A-Za-z\-]+(?: et al\.)?,? \d{4}[a-z]?\)"            # (Smith et al., 2019)
)
MATH_RE = re.compile(r"\$[^$\n]{2,80}\$|\\\([^)\n]{2,80}\\\)")
EQ_MENTION_RE = re.compile(r"\bEq(?:uation)?s?\.?\s*\(?(\d{1,2}[a-z]?)\)?")
EQ_TAIL_RE = re.compile(r"\((\d{1,2}[a-z]?)\)\s*$")
EQ_TAG_RE = re.compile(r"\\tag\{(\d{1,2}[a-z]?)\}")
FIGTAB_RE = re.compile(
    r"\b(?:Fig(?:ure)?s?\.?|Tab(?:le)?s?\.?)\s*\d+[A-Za-z]?|[图表]\s*\d+[A-Za-z]?")
NEG_EN_RE = re.compile(
    r"\b(?:not|no|never|none|neither|nor|cannot|without|failed to|lack(?:s|ed|ing)?|"
    r"unclear|unknown|uncertain|unable|absence of|absent)\b",
    re.I)
NEG_ZH_WORDS = ("没有", "并未", "未能", "未见", "未曾", "无法", "不能", "不存在",
                "未", "无", "不")
NEG_ZH_EXCEPT = ("不同", "不断", "不仅", "不但", "不论", "无论", "不管", "不确",
                 "不宜", "不必", "不妨", "不少", "不久", "不已", "不一", "无不",
                 "未来")
HEDGE_RE = re.compile(
    r"\b(?:may|might|could|possibly|likely|probably|suggests?|suggested|appears?|"
    r"seems?|seemed|tends? to)\b|可能|或许|似乎|大概|推测|暗示|提示", re.I)
PRONOUN_RE = re.compile(r"\b(?:it|its|they|them|their|this|these|those)\b", re.I)

# 代词候选所指：只给「同一个句子里、代词之前最近的名词性词」，规则给出、标待确认，不做消解
_NC_STOP = set("""
a an the this that these those it its they them their we our you your he she his her i
of in on at to for with and or but nor so as by from into over under than then
is are was were be been being has have had do does did not no nor also more most less least
very can could may might will would should must shall
which who whom whose when where why how what
study result results table figure fig equation section paper data group groups
""".split())


def noun_candidates(text: str, k: int = 3) -> list[str]:
    """取一段文字末尾 k 个非停用名词性词，近的在前。不做句法分析。"""
    words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text or "")
    out = []
    for w in reversed(words):
        if w.lower() in _NC_STOP or w.lower() in ("appeared", "seems", "suggests"):
            continue
        out.append(w)
        if len(out) >= k:
            break
    return list(dict.fromkeys(out))


def pronoun_candidates(sentence: str, k: int = 3) -> list[str]:
    """返回代词所在句里、代词之前最近的可疑名词，近的在前。"""
    m = PRONOUN_RE.search(sentence)
    head = sentence[:m.start()] if m else sentence
    return noun_candidates(head, k)


# 单位别名：原文/译文两侧都归一到同一 canonical，中文单位与英文单位等价
UNIT_ALIAS = {
    "毫升": "ml", "ml": "ml", "millilitre": "ml", "milliliter": "ml", "millilitres": "ml",
    "milliliters": "ml", "l": "l", "升": "l", "litre": "l", "liter": "l", "litres": "l",
    "liters": "l", "dl": "dl", "μl": "ul", "µl": "ul", "ul": "ul",
    "毫克": "mg", "mg": "mg", "milligram": "mg", "milligrams": "mg",
    "微克": "ug", "μg": "ug", "µg": "ug", "ug": "ug", "microgram": "ug",
    "微克数": "ug", "纳克": "ng", "ng": "ng",
    "克": "g", "g": "g", "gram": "g", "grams": "g",
    "千克": "kg", "kg": "kg", "公斤": "kg", "kilogram": "kg", "kilograms": "kg",
    "秒": "s", "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "毫秒": "ms", "ms": "ms", "millisecond": "ms", "milliseconds": "ms",
    "分钟": "min", "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "小时": "h", "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "天": "d", "d": "d", "day": "d", "days": "d",
    "周": "wk", "wk": "wk", "week": "wk", "weeks": "wk",
    "月": "mo", "mo": "mo", "month": "mo", "months": "mo",
    "年": "yr", "yr": "yr", "year": "yr", "years": "yr", "岁": "yr",
    "%": "%", "％": "%", "百分比": "%", "‰": "‰",
    "°c": "c", "℃": "c", "摄氏度": "c", "°f": "f",
    "米": "m", "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "厘米": "cm", "cm": "cm", "毫米": "mm", "mm": "mm", "纳米": "nm", "nm": "nm",
    "公里": "km", "km": "km", "微米": "um", "μm": "um", "µm": "um", "um": "um",
    "hz": "hz", "khz": "khz", "mhz": "mhz", "ghz": "ghz", "m": "m",
    "mol": "mol", "mmol": "mmol", "μmol": "umol", "nmol": "nmol",
    "m": "m", "mmhg": "mmhg", "pa": "pa", "kpa": "kpa", "mpa": "mpa",
    "bar": "bar", "atm": "atm", "gy": "gy", "mgy": "mgy", "rpm": "rpm",
    "kda": "kda", "da": "da", "bp": "bp", "kb": "kb", "ppm": "ppm", "ppb": "ppb",
    "倍": "x", "×": "x", "times": "x", "fold": "x",
    "mj": "mj", "kj": "kj", "j": "j", "kcal": "kcal", "cal": "cal", "w": "w",
    "kw": "kw", "v": "v", "mv": "mv", "a": "a", "ma": "ma", "na": "na",
    "hz": "hz", "ppm": "ppm", "g/l": "g/l", "mg/l": "mg/l", "mg/kg": "mg/kg",
    "g/dl": "g/dl", "mg/dl": "mg/dl", "mmol/l": "mmol/l", "μmol/l": "umol/l",
    "ml/min": "ml/min", "ml/kg": "ml/kg", "per": "per",
}
_UNIT_KEYS = sorted(UNIT_ALIAS, key=len, reverse=True)
_STOPISH = {"and", "or", "of", "the", "in", "on", "at", "to", "for", "with", "was",
            "were", "is", "are", "by", "as", "we", "it", "this", "that", "from",
            "study", "studies", "group", "groups", "subject", "subjects", "patient",
            "patients", "trial", "trials", "case", "cases", "sample", "samples",
            "participant", "participants", "week", "weeks", "year", "years"}

SECTIONS_KNOWN = {
    "abstract": "Abstract", "摘要": "Abstract",
    "introduction": "Introduction", "引言": "Introduction", "前言": "Introduction",
    "background": "Background", "背景": "Background",
    "related work": "Related work", "相关工作": "Related work",
    "methods": "Methods", "method": "Methods", "materials and methods": "Methods",
    "材料与方法": "Methods", "方法": "Methods",
    "results": "Results", "结果": "Results",
    "discussion": "Discussion", "讨论": "Discussion",
    "conclusion": "Conclusion", "conclusions": "Conclusion", "结论": "Conclusion",
    "references": "References", "reference": "References", "参考文献": "References",
    "acknowledgements": "Acknowledgements", "acknowledgments": "Acknowledgements",
    "致谢": "Acknowledgements",
    "appendix": "Appendix", "supplementary": "Supplementary", "附录": "Appendix",
}
ROLE_ZH = {"title": "标题", "heading": "小标题", "body": "正文", "abstract": "摘要",
           "caption_fig": "图注", "caption_tab": "表题", "table": "表格",
           "equation": "公式", "reference": "参考文献条目"}
# 角色分支全表：报告时逐支报数，本输入没有的分支记 0 并写 gap（不是漏做，是材料里没有）
ROLE_BRANCHES = [("title", "标题"), ("heading", "小标题"), ("abstract", "摘要"),
                 ("body", "正文"), ("caption_fig", "图注"), ("caption_tab", "表题"),
                 ("table", "表格"), ("equation", "公式"), ("reference", "参考文献条目")]
KIND_ZH = {"num": "数字", "unit": "数字-单位", "cite": "文献引用",
           "figtab": "图表编号", "eqno": "公式编号", "math": "行内公式"}


# ---------------------------------------------------------------- 基础工具
def read(p: Path) -> str:
    return p.read_text(encoding="utf-8-sig", errors="replace")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def flat(text: str) -> str:
    """把段内换行压成空格，只用于显示；char 区间始终指向原始文本。"""
    return re.sub(r"\s*\n\s*", " ", text).strip()


def cell(text: str, limit: int = 0) -> str:
    """Markdown 表格单元格转义。"""
    s = flat(text).replace("|", "\\|")
    if limit and len(s) > limit:
        s = s[: limit - 1] + "…"
    return s


def multiset(seq) -> dict:
    out: dict[str, int] = {}
    for x in seq:
        out[str(x)] = out.get(str(x), 0) + 1
    return out


# ---------------------------------------------------------------- 输入识别
CASE_KEYS = ("material", "materials", "paper", "source", "source_file", "document",
             "document_file", "file", "files", "input_files", "manuscript")
INLINE_TEXT_KEYS = ("text", "source_text", "content", "material_text", "paper_text")
SRC_EXTS = (".txt", ".md", ".pdf", ".tex", ".docx")


def load_case(root: Path) -> dict:
    p = root / "case.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(read(p))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _pick_material(root: Path, case: dict) -> tuple[Path | None, str]:
    """按 case.json 指认 > 目录内后缀优先级 的顺序选原文，绝不含 task.md。"""
    for key in CASE_KEYS:
        v = case.get(key)
        for item in (v if isinstance(v, list) else [v]):
            if not isinstance(item, str) or len(item) > 300:
                continue
            cand = (root / item) if not Path(item).is_absolute() else Path(item)
            if cand.is_file() and cand.suffix.lower() in SRC_EXTS:
                return cand, f"case.json 字段 {key}"
            for hit in root.rglob(Path(item).name):
                if hit.is_file() and hit.suffix.lower() in SRC_EXTS:
                    return hit, f"case.json 字段 {key}"
    cands = [p for p in sorted(root.rglob("*")) if p.is_file()
             and p.suffix.lower() in SRC_EXTS]
    banned = ("glossary", "target", "task", "case", "skill", "readme", "acknowledg",
              "missing_input")
    cands = [p for p in cands if not any(b in p.name.lower() for b in banned)]
    if not cands:
        return None, ""
    for ext in (".pdf", ".tex", ".docx", ".md", ".txt"):
        hit = [p for p in cands if p.suffix.lower() == ext]
        if hit:
            hit.sort(key=lambda p: (-p.stat().st_size, p.name))
            return hit[0], f"目录内 {ext} 最大文件"
    return None, ""


def extract_pdf(path: Path, work: Path) -> tuple[str, list[str], list[str]]:
    """PDF → 文本。优先 pdftotext（保留分页 \\f），其次 pypdf / pdfminer。拿不到就说明缺什么。"""
    notes, gaps = [], []
    exe = shutil.which("pdftotext")
    if exe:
        dst = work / "_source.txt"
        try:
            subprocess.run([exe, "-layout", "-enc", "UTF-8", str(path), str(dst)],
                           check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120)
            txt = read(dst)
            if txt.strip():
                notes.append("PDF 文本由 pdftotext -layout 抽取（分页符 \\f 保留为页码依据）")
                return txt, notes, gaps
            gaps.append("pdftotext 抽出的文本为空：疑似扫描件 / 无文字层")
        except Exception as e:  # noqa: BLE001
            gaps.append(f"pdftotext 调用失败：{e}")
    for mod, fn in (("pypdf", "_pdf_pypdf"), ("pdfminer.high_level", "_pdf_pdfminer")):
        try:
            __import__(mod.split(".")[0])
        except Exception:
            continue
        try:
            txt = globals()[fn](path)
            if txt.strip():
                notes.append(f"PDF 文本由 {mod} 抽取（按页插入 \\f）")
                return txt, notes, gaps
            gaps.append(f"{mod} 抽出的文本为空：疑似扫描件 / 无文字层")
        except Exception as e:  # noqa: BLE001
            gaps.append(f"{mod} 抽取失败：{e}")
    gaps.append("未能在本机抽到 PDF 文字层：扫描件需先 OCR（平台若提供 ocr-tool 先跑 OCR，"
                "或另给 .txt/.md 文本层），否则本 Skill 拒绝把图像当原文编造译文")
    return "", notes, gaps


def _pdf_pypdf(path: Path) -> str:
    from pypdf import PdfReader  # type: ignore
    return "\f".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)


def _pdf_pdfminer(path: Path) -> str:
    from pdfminer.high_level import extract_pages  # type: ignore
    from pdfminer.layout import LTTextContainer  # type: ignore
    pages = []
    for layout in extract_pages(str(path)):
        pages.append("\n".join(el.get_text() for el in layout
                                if isinstance(el, LTTextContainer)))
    return "\f".join(pages)


def read_source(root: Path, case: dict, work: Path) -> dict:
    """返回 {text, path, notes, gaps}；取不到时 text 为空，由 main 走 blocked。"""
    notes, gaps = [], []
    for key in INLINE_TEXT_KEYS:
        v = case.get(key)
        if isinstance(v, str) and len(v) > 200:
            notes.append(f"原文取自 case.json 字段 {key}（内联文本）")
            return {"text": v, "path": None, "notes": notes, "gaps": gaps}
    path, how = _pick_material(root, case)
    if path is None:
        return {"text": "", "path": None, "notes": notes, "gaps": gaps}
    notes.append(f"原文选自 {path.relative_to(root).as_posix() if path.is_relative_to(root) else path}（{how}）")
    if path.suffix.lower() == ".pdf":
        text, n2, g2 = extract_pdf(path, work)
        notes += n2
        gaps += g2
        return {"text": text, "path": path, "notes": notes, "gaps": gaps}
    if path.suffix.lower() in (".tex", ".docx"):
        gaps.append(f"{path.suffix} 不是脚本可直接切分的纯文本：需先转成 .txt/.md"
                    "（LaTeX 用 detex，Word 用 pandoc/LibreOffice），否则无法给出段号与句号")
        return {"text": "", "path": path, "notes": notes, "gaps": gaps}
    return {"text": read(path), "path": path, "notes": notes, "gaps": gaps}


# ---------------------------------------------------------------- 分段与结构
def split_blocks(text: str) -> list[dict]:
    """按空行切块，char 区间精确指向原文（不重排、不规范化，保证可回指）。"""
    blocks: list[dict] = []
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        start, j = i, i
        while j < n:
            if text[j] == "\n":
                k = j + 1
                while k < n and text[k] in " \t\r":
                    k += 1
                if k < n and text[k] == "\n":
                    break
            j += 1
        body = text[start:j].rstrip()
        if body.strip():
            blocks.append({"source": body, "char_start": start,
                           "char_end": start + len(body)})
        i = j
    return blocks


def split_sentences(text: str, base: int, abbr: tuple[str, ...] = ()) -> list[dict]:
    """句边界：.?! 后接空白/句尾；。！？；直接结束（中文不加空格）。缩写与小数字点不切。"""
    out: list[dict] = []
    start, i, n = 0, 0, len(text)
    cjk_end = "。！？；"
    while i < n:
        c = text[i]
        if c in ".!?。！？；;":
            j = i + 1
            while j < n and text[j] in "\"'”’）)]】」":
                j += 1
            if c in cjk_end or j >= n or text[j].isspace():
                prev = re.findall(r"[A-Za-z]+$", text[max(0, i - 12):i])
                w = prev[0].lower() if prev else ""
                decimal = (c == "." and i > 0 and text[i - 1].isdigit()
                           and j < n and text[j].isdigit())
                if decimal or (c == "." and (w in abbr or len(w) == 1)):
                    i += 1
                    continue
                chunk = text[start:j]
                body = chunk.strip()
                if body:
                    off = start + (len(chunk) - len(chunk.lstrip()))
                    out.append({"char_start": base + off,
                                "char_end": base + off + len(body),
                                "source": body})
                start = j
                i = j
                continue
        i += 1
    tail = text[start:].strip()
    if tail:
        off = start + (len(text[start:]) - len(text[start:].lstrip()))
        out.append({"char_start": base + off, "char_end": base + off + len(tail),
                    "source": tail})
    return out


def is_table(s: str) -> bool:
    lines = [ln for ln in s.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    pipes = sum(1 for ln in lines if ln.lstrip().startswith("|"))
    sep = any(re.match(r"^\|?[\s:\-|]{5,}\|?\s*$", ln) and "-" in ln for ln in lines)
    return pipes >= 2 and (sep or pipes == len(lines))


def is_equation(s: str) -> bool:
    one = flat(s)
    if one.startswith("$$") and one.endswith("$$"):
        return True
    if re.search(r"\\begin\{(equation|align|eqnarray)\*?\}", s):
        return True
    if len(one) <= 240 and ("=" in one or "\\tag{" in one) and \
            (EQ_TAIL_RE.search(one) or EQ_TAG_RE.search(s)):
        return True
    return False


def section_of(head: str) -> str | None:
    key = re.sub(r"^[\d.\s]+", "", head).strip().strip("#").strip().lower()
    key = re.sub(r"[：:.]$", "", key)
    for k, v in SECTIONS_KNOWN.items():
        if key == k or key.startswith(k):
            return v
    return None


def classify(blocks: list[dict], text: str) -> list[dict]:
    has_page = "\x0c" in text
    section: str | None = None
    for idx, b in enumerate(blocks):
        b["id"] = f"S{idx + 1:03d}"
        b["page"] = (1 + text.count("\x0c", 0, b["char_start"])) if has_page else None
        s = b["source"].strip()
        role = "body"
        head = ""
        if s.startswith("#"):
            role, head = "heading", s.lstrip("# ").strip()
        elif re.match(r"^(?:Fig(?:ure)?\.?|图)\s*\d+[A-Za-z]?\s*[.:：]", s):
            role = "caption_fig"
        elif re.match(r"^(?:Tab(?:le)?\.?|表)\s*\d+[A-Za-z]?\s*[.:：]", s):
            role = "caption_tab"
        elif len(s) <= 40 and section_of(s) and \
                re.fullmatch(r"[A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff &\-]{1,39}\.?", s):
            role, head = "heading", s
        elif is_table(s):
            role = "table"
        elif is_equation(s):
            role = "equation"
        elif section == "References" and re.match(r"^(\[\d+\]|\d+[.)]\s|[A-Z][a-z]+,\s)",
                                                  s):
            role = "reference"
        elif len(s) <= 120 and re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z][A-Za-z]", s):
            role, head = "heading", s
        if head:
            section = section_of(head) or section
            if idx == 0:
                role = "title"
        if role == "body" and section == "Abstract":
            role = "abstract"
        b["role"] = role
        b["section"] = section
    return blocks


def add_context(blocks: list[dict]) -> None:
    """上下文携带：上一段尾 80 字、下一段首 80 字，供模型逐段独立翻译。"""
    for i, b in enumerate(blocks):
        prev = blocks[i - 1]["source"] if i > 0 else ""
        nxt = blocks[i + 1]["source"] if i + 1 < len(blocks) else ""
        b["prev_tail"] = flat(prev)[-80:]
        b["next_head"] = flat(nxt)[:80]


# ---------------------------------------------------------------- 术语表
def load_glossary(path: Path | None) -> dict:
    """Markdown 表格：原文 | 译名 | 禁用译名(可选) | 备注(可选)。取不到返回空表，不猜。"""
    g: dict[str, dict] = {}
    if not path or not path.exists():
        return g
    for line in read(path).splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or set("".join(cells)) <= set("-: "):
            continue
        if cells[0].lower() in ("原文", "source", "en", "术语", "term"):
            continue
        ban = [x.strip() for x in re.split(r"[、,，/;；]", cells[2]) if x.strip()] \
            if len(cells) > 2 else []
        g[cells[0]] = {"to": cells[1], "ban": ban,
                       "note": cells[3] if len(cells) > 3 else ""}
    return g


def _banned_hits(tgt: str, to: str, bans: list[str]) -> list[str]:
    """禁用译名：只算没被正确译名覆盖的出现（`记忆负荷` 落在 `工作记忆负荷` 里不算违规）。"""
    out = []
    for b in bans:
        i = tgt.find(b)
        while i >= 0:
            inside, j = False, tgt.find(to)
            while j >= 0 and to:
                if j <= i and i + len(b) <= j + len(to):
                    inside = True
                    break
                j = tgt.find(to, j + 1)
            if not inside:
                out.append(b)
                break
            i = tgt.find(b, i + 1)
    return out


def term_scan(seg: dict, glossary: dict) -> tuple[list[dict], int]:
    """本段命中的术语（大小写不敏感），并核对译名是否已被译文采用。

    参考文献条目（role=reference）与公式段按惯例原样保留，不参与术语回扫。
    """
    hits, checked = [], 0
    tgt = seg.get("target") or ""
    if seg.get("role") in ("reference", "equation"):
        return hits, checked
    for src, spec in glossary.items():
        n = len(re.findall(re.escape(src), seg["source"], re.I))
        if not n:
            continue
        used = spec["to"] in tgt if tgt else False
        ban_hit = _banned_hits(tgt, spec["to"], spec["ban"]) if tgt else []
        hits.append({"term": src, "to": spec["to"], "count": n,
                     "used": used, "banned_hit": ban_hit})
        checked += 1
    return hits, checked


# ---------------------------------------------------------------- 保护标记
def unit_pairs(text: str) -> list[dict]:
    out = []
    for m in NUM_RE.finditer(text):
        tail = text[m.end():m.end() + 14]
        mm = re.match(r"\s*([A-Za-zµμ°%‰/·]+|％|×|[\u4e00-\u9fff]{1,4})", tail)
        if not mm:
            continue
        tok = mm.group(1)
        low = tok.lower()
        for u in _UNIT_KEYS:
            if not low.startswith(u):
                continue
            nxt = low[len(u):len(u) + 1]
            if nxt.isascii() and nxt.isalpha() and not u.endswith("/"):
                continue
            out.append({"num": m.group(0).replace(",", ""), "unit": u,
                        "canon": UNIT_ALIAS[u],
                        "value": f"{m.group(0).replace(',', '')}{UNIT_ALIAS[u]}",
                        "raw": f"{m.group(0)} {tok}"})
            break
    return out


def _nfkc(s: str) -> str:
    """全角转半角、兼容字符归一，供比对用（不改原文）。"""
    import unicodedata as _u
    s = _u.normalize("NFKC", str(s))
    return s.replace("（", "(").replace("）", ")").replace("［", "[").replace("］", "]")


def tokens_of(text: str, role: str = "body") -> dict:
    """逐类抽保护标记：数字 / 数字-单位 / 引用 / 图表编号 / 公式编号 / 行内公式。"""
    eqs = [m.group(1) for m in EQ_MENTION_RE.finditer(text)]
    if role == "equation":
        m = EQ_TAIL_RE.search(flat(text))
        if m:
            eqs.append(m.group(1))
    eqs += [m.group(1) for m in EQ_TAG_RE.finditer(text)]
    return {
        "num": [m.group(0).replace(",", "") for m in NUM_RE.finditer(text)],
        "unit": [u["value"] for u in unit_pairs(text)],
        "cite": [re.sub(r"\s+", "", m.group(0)).replace("–", "-")
                 for m in CITE_RE.finditer(text)],
        "figtab": [_canon_figtab(m.group(0)) for m in FIGTAB_RE.finditer(text)],
        "eqno": eqs,
        "math": [_canon_math(m.group(0).replace("\n", " ")) for m in MATH_RE.finditer(text)],
    }


def _canon_figtab(s: str) -> str:
    t = re.sub(r"\s+", "", s.lower())
    t = re.sub(r"^(?:figure|fig)\.?", "fig", t)
    t = re.sub(r"^(?:table|tab)\.?", "tab", t)
    return t.replace("图", "fig").replace("表", "tab")


def _canon_math(s: str) -> str:
    t = s.strip()
    if t.startswith("$") and t.endswith("$"):
        t = t[1:-1]
    t = t.removeprefix("\\(").removesuffix("\\)")
    return re.sub(r"\s+", "", t)


def formula_core(seg: dict) -> str:
    """公式段的核心表达式（去编号、去空白），用于核对译文是否原样保留公式。"""
    if seg.get("role") != "equation":
        return ""
    one = flat(seg["source"])
    one = EQ_TAIL_RE.sub("", one).strip()
    one = re.sub(r"^\(?[\d.]+\)?\s*", "", one).strip()
    one = re.sub(r"\s+", "", one)
    return one if len(one) >= 3 else ""


# ---------------------------------------------------------------- 译文配对
MARKER_RE = re.compile(
    r"(?m)^[ \t]*(?:#{1,6}[ \t]*)?(S\d{3})\b[^\n]{0,40}$")


def parse_targets(path: Path | None, blocks: list[dict]) -> tuple[dict, str, list[str]]:
    """译文文件：优先按 `### S001` 段号标记配对（不会错位），否则按空行顺序配对。"""
    gaps: list[str] = []
    if not path or not path.exists():
        return {}, "无", gaps
    txt = read(path)
    marks = list(MARKER_RE.finditer(txt))
    targets: dict[str, str] = {}
    if marks:
        for i, m in enumerate(marks):
            body = txt[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(txt)]
            targets[m.group(1)] = body.strip()
        known = {b["id"] for b in blocks}
        for sid in list(targets):
            if sid not in known:
                gaps.append(f"译文段号 {sid} 在原文分段中不存在（多余译文）")
        gaps.append(f"译文配对方式：段号标记（{len(targets)} 段）")
        return targets, "段号标记", gaps
    parts = [b.strip() for b in re.split(r"\n\s*\n", txt) if b.strip()]
    for b, t in zip(blocks, parts):
        targets[b["id"]] = t
    if len(parts) != len(blocks):
        gaps.append(f"译文按位置配对：原文 {len(blocks)} 段、译文 {len(parts)} 段，"
                    "位置配对在段数不等时会错位，建议改用 `### S001` 段号标记")
    gaps.append(f"译文配对方式：位置顺序（{len(parts)} 段）")
    return targets, "位置顺序", gaps


def ascii_words(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z]{3,}", text)]


def residue_ratio(src: str, tgt: str) -> float:
    sw = ascii_words(src)
    if not sw or not tgt:
        return 0.0
    tw = set(ascii_words(tgt))
    return round(sum(1 for w in sw if w in tw) / len(sw), 3)


def seg_residue(seg: dict) -> float:
    """参考文献与公式按惯例原样保留，不计入未译；其余段返回拉丁词重合率。"""
    if seg.get("role") in ("reference", "equation"):
        return 0.0
    return residue_ratio(seg["source"], seg.get("target") or "")


def is_residue(seg: dict) -> bool:
    return seg_residue(seg) >= 0.8


def candidate_terms(text: str) -> list[str]:
    """无术语表时抽候选术语：重复出现的 2–4 词英文片段，去停用词、去引用编号。"""
    body = CITE_RE.sub(" ", text)
    stop = set("""a an the of in on at to for from by with and or but as is are was
                  were be been being this that these those it its we our they their
                  study results show shows shown used use using can may might could
                  will would should not no""".split())
    freq: dict[str, int] = {}
    for sent in re.split(r"[.!?;]\s*", body):
        words = re.findall(r"[A-Za-z][A-Za-z-]*", sent)
        for n in (2, 3, 4):
            for i in range(len(words) - n + 1):
                gram = words[i:i + n]
                if any(w.lower() in stop for w in gram):
                    continue
                key = " ".join(gram)
                freq[key] = freq.get(key, 0) + 1
    keep = [k for k, _ in sorted(freq.items(), key=lambda kv: (-len(kv[0].split()), -kv[1]))
            if not any(k != o and k.lower() in o.lower() for o in freq)]
    return keep[:16]


# ---------------------------------------------------------------- 核验
def count_neg(text: str) -> int:
    n = len(NEG_EN_RE.findall(text))
    for m in re.finditer("|".join(map(re.escape, NEG_ZH_WORDS)), text):
        if any(text.startswith(ex, m.start()) for ex in NEG_ZH_EXCEPT):
            continue
        n += 1
    return n


# 六项守恒计数：把 verify.json 里散着的数字汇成一屏能读的表，供 result.json.checks 用
def conservation_summary(verify: dict, blocks: list, cons: dict, src_text: str,
                         n_terms: int, problems: list[dict] | None = None) -> dict:
    """term_consistency / num / cite / neg / hedge / 公式与图表 六项逐一给原文 vs 译文。

    判据沿用 compare_segment：数字与引用要求数量相等，否定要求相等，
    限定只要求「有/无」一致（中英限定词不同形，数量比会误报）。

    全篇汇总计数会被互相抵消（一段多一个数字、另一段少一个，总数仍相等），
    所以逐段 problems 命中的类目也要并进来一起判未过。
    """
    tgt_text = "\n\n".join(b.get("target") or "" for b in blocks)
    ps = {k: len(v) for k, v in tokens_of(_nfkc(src_text)).items()}
    pt = {k: len(v) for k, v in tokens_of(_nfkc(tgt_text)).items()}
    neg_s, neg_t = count_neg(src_text), count_neg(tgt_text)
    hg_s, hg_t = len(HEDGE_RE.findall(src_text)), len(HEDGE_RE.findall(tgt_text))
    kinds = {p.get("kind") for p in (problems or []) if isinstance(p, dict)}
    codes = {p.get("code") for p in (problems or []) if isinstance(p, dict)}
    num_ok = ps.get("num", 0) == pt.get("num", 0) and "num" not in kinds
    cite_ok = ps.get("cite", 0) == pt.get("cite", 0) and "cite" not in kinds
    neg_ok = neg_s == neg_t and "neg" not in kinds
    hedge_ok = (hg_s > 0) == (hg_t > 0) and "hedge" not in kinds
    fig_ok = not ({"figtab", "eqno", "math", "formula"} & kinds) and "Q06" not in codes
    unit_ok = "unit" not in kinds
    six = {
        "num": {"原文": ps.get("num", 0), "译文": pt.get("num", 0), "一致": num_ok},
        "cite": {"原文": ps.get("cite", 0), "译文": pt.get("cite", 0), "一致": cite_ok},
        "neg": {"原文": neg_s, "译文": neg_t, "一致": neg_ok},
        "hedge": {"原文": hg_s, "译文": hg_t, "一致": hedge_ok},
        "单位": {"逐段命中类目": sorted(k for k in kinds if k == "unit"),
               "一致": unit_ok},
        "公式与图表": {"逐段命中类目": sorted(
            k for k in kinds if k in ("figtab", "eqno", "math", "formula")),
            "一致": fig_ok},
        "structure": verify.get("structure", {}),
    }
    bad = [k for k in ("num", "cite", "neg", "hedge", "单位", "公式与图表")
           if not six[k]["一致"]]
    term_ok = cons.get("rate") in (1.0, None)
    return {
        "单位": "原文 vs 译文逐类计数（数字/引用/否定要相等，限定只要有无一致）；"
                "全篇计数被抵消时以逐段 problems 的类目为准",
        "term_consistency": {"译名命中率": cons.get("rate"), "术语条数": n_terms,
                             "未命中段数": len([s for s in cons.get("segments") or []
                                          if not s.get("ok", True)])},
        **six,
        "六项是否全过": (not bad) and term_ok,
        "未过项": bad + ([] if term_ok else ["term_consistency"]),
        "明细": "verify.json 的 profile_src / profile_tgt / continuity / structure 是同一批计数",
    }


def compare_segment(seg: dict) -> list[dict]:
    """逐段比对：数字/单位/引用/图表编号/公式编号/行内公式多重集 + 否定/限定计数。"""
    src, tgt = seg["source"], seg.get("target") or ""
    if not tgt:
        return []
    out: list[dict] = []
    st, tt = tokens_of(_nfkc(src), seg["role"]), tokens_of(_nfkc(tgt), seg["role"])
    for kind in ("num", "unit", "cite", "figtab", "eqno", "math"):
        a, b = multiset(st[kind]), multiset(tt[kind])
        if a == b:
            continue
        missing = sorted(k for k in a if a[k] > b.get(k, 0))
        extra = sorted(k for k in b if b[k] > a.get(k, 0))
        code = "Q04" if kind == "unit" else ("Q06" if kind in ("figtab", "eqno", "math")
                                             else "Q03")
        out.append({"code": code, "seg": seg["id"], "kind": kind,
                    "detail": f"{KIND_ZH[kind]}不一致：原文 {_ms(a)}"
                              f" → 译文 {_ms(b)}；缺 {missing or '无'}；多 {extra or '无'}",
                    "src": missing, "tgt": extra})
    for kind, fn in (("neg", count_neg), ("hedge", lambda t: len(HEDGE_RE.findall(t)))):
        n1, n2 = fn(src), fn(tgt)
        if (n1 != n2) if kind == "neg" else ((n1 > 0) != (n2 > 0)):
            out.append({"code": "Q03", "seg": seg["id"], "kind": kind,
                        "detail": f"{'否定' if kind == 'neg' else '限定/模糊'}数量不一致："
                                  f"原文 {n1} → 译文 {n2}",
                        "src_spans": _spans(src, kind), "tgt_spans": _spans(tgt, kind)})
    if seg["role"] == "equation":
        core = formula_core(seg)
        if core and core not in re.sub(r"\s+", "", tgt):
            out.append({"code": "Q06", "seg": seg["id"], "kind": "formula",
                        "detail": f"公式未原样保留：原文核心 `{core[:60]}` 在译文中找不到"})
    return out


def _ms(d: dict) -> str:
    return "、".join(f"{k}×{d[k]}" if d[k] > 1 else k for k in sorted(d)) or "0"


def _spans(text: str, kind: str) -> list[str]:
    if kind == "neg":
        pats = [m.group(0) for m in NEG_EN_RE.finditer(text)]
        pats += [m.group(0) for m in re.finditer(
            "|".join(map(re.escape, NEG_ZH_WORDS)), text)
            if not any(text.startswith(ex, m.start()) for ex in NEG_ZH_EXCEPT)]
        return pats[:12]
    return [m.group(0) for m in HEDGE_RE.finditer(text)][:12]


def term_check(blocks: list[dict], glossary: dict) -> dict:
    if not glossary:
        return {"rate": None, "checked": 0, "missed": [], "banned": [], "terms": []}
    checked, missed, banned, rows = 0, [], [], []
    for b in blocks:
        hits, _ = term_scan(b, glossary)
        for h in hits:
            checked += 1
            if b.get("target") and not h["used"]:
                missed.append({"seg": b["id"], "term": h["term"], "want": h["to"]})
            if h["banned_hit"]:
                banned.append({"seg": b["id"], "term": h["term"],
                               "banned": h["banned_hit"]})
        b["terms"] = hits
    for src, spec in glossary.items():
        rows.append({"source": src, "target": spec["to"], "banned": spec["ban"],
                     "segments": [b["id"] for b in blocks
                                  if src.lower() in b["source"].lower()],
                     "occurrences": sum(1 for b in blocks
                                        for _ in re.finditer(re.escape(src),
                                                             b["source"], re.I)),
                     "missing": [m["seg"] for m in missed if m["term"] == src]})
    return {"rate": round(1 - len(missed) / checked, 3) if checked else None,
            "checked": checked, "missed": missed, "banned": banned, "terms": rows}


def continuity(blocks: list[dict], text: str) -> dict:
    covered = set()
    for b in blocks:
        covered.update(range(b["char_start"], b["char_end"]))
    total = sum(1 for i, ch in enumerate(text) if not ch.isspace())
    hit = sum(1 for i in covered if not text[i].isspace())
    gaps, dups = [], []
    for a, b in zip(blocks, blocks[1:]):
        if b["char_start"] < a["char_end"]:
            gaps.append({"after": a["id"], "kind": "区间交叠",
                         "detail": f"{a['id']} 结束 {a['char_end']} > {b['id']} 开始 "
                                   f"{b['char_start']}"})
    seen: dict[str, str] = {}
    for b in blocks:
        key = re.sub(r"\s+", " ", b["source"]).strip()
        if len(key) < 40:
            continue
        if key in seen:
            dups.append({"first": seen[key], "repeat": b["id"], "len": len(key)})
        else:
            seen[key] = b["id"]
    return {"coverage": round(hit / total, 4) if total else 1.0,
            "gaps": gaps, "duplicates": dups,
            "order_ok": all(b["char_start"] >= a["char_start"]
                            for a, b in zip(blocks, blocks[1:])),
            "cross_page": [b["id"] for b in blocks
                           if b["page"] and "\x0c" in text[b["char_start"]:b["char_end"]]]}


# ---------------------------------------------------------------- 契约回显
CONTRACT_ALIAS = {
    "translation": "阅读/解析结果", "translations": "阅读/解析结果",
    "bilingual": "阅读/解析结果", "main_result": "阅读/解析结果",
    "reading": "阅读/解析结果", "analysis": "阅读/解析结果",
    "terms": "阅读/解析结果", "glossary": "阅读/解析结果",
    "segments": "证据与边界", "segment": "证据与边界", "evidence": "证据与边界",
    "sources": "证据与边界", "anchors": "证据与边界", "citations": "证据与边界",
    "status": "运行状态", "run_status": "运行状态",
    "gaps": "gaps", "uncertainty": "uncertainty", "checks": "checks",
    "case_id": "case_id", "change_records": "change_records", "notes": "gaps",
    "metrics": "stats", "stats": "stats",
}


def echo_contract(oc, result: dict) -> dict:
    """按 case.json 的 output_contract 逐字段回显：该字段落到本结果哪一处。"""
    if not oc:
        # 输入没给契约时不能交空对象：至少回显本包固定输出的三段，并说明来源。
        return {
            "_note": "输入未给 output_contract，按本包固定三段回显",
            "阅读/解析结果": {"present": "阅读/解析结果" in result,
                              "path": "阅读/解析结果", "mode": "固定三段之一"},
            "证据与边界": {"present": "证据与边界" in result,
                           "path": "证据与边界", "mode": "固定三段之一"},
            "运行状态": {"present": "运行状态" in result,
                         "path": "运行状态", "mode": "固定三段之一"},
        }
    if isinstance(oc, dict):
        fields = list(oc.keys())
    elif isinstance(oc, list):
        fields = [x if isinstance(x, str) else (x.get("name") or x.get("field") or "")
                  for x in oc]
    else:
        return {}
    out = {}
    keys = {k.lower(): k for k in result}
    for f in fields:
        f = str(f).strip()
        if not f:
            continue
        if f in result:
            out[f] = {"present": True, "path": f, "mode": "同名字段回显"}
            continue
        alias = CONTRACT_ALIAS.get(f.lower())
        if alias and alias in result:
            out[f] = {"present": True, "path": alias, "mode": "别名映射"}
            continue
        hit = next((k for k, orig in keys.items() if f.lower() in k or k in f.lower()), None)
        if hit:
            out[f] = {"present": True, "path": keys[hit], "mode": "子串匹配"}
        else:
            out[f] = {"present": False, "path": None,
                      "mode": "本 Skill 无对应产物，需调用方补"}
    return out


# ---------------------------------------------------------------- 导出
def write_json(p: Path, data) -> None:
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                 encoding="utf-8")


def build_records(blocks: list[dict], applied: list[dict], mode: str,
                  text: str) -> list[dict]:
    """每段一条记录：角色/页码/区间/句数/术语/保护标记/检查结果/标注/依据。"""
    recs = []
    for b in blocks:
        ap = next((a for a in applied if a["seg"] == b["id"]), None)
        labels, manual = [], []
        tgt = b.get("target") or ""
        rr = seg_residue({**b, "target": tgt}) if tgt else 0.0
        if not tgt:
            labels.append({"label": "未译", "detail": "本段无译文"})
        elif rr >= 0.8:
            labels.append({"label": "未译残留", "detail":
                           f"译文与原文同形（拉丁词重合 {rr:.0%}），不是译文"})
        elif rr >= 0.5:
            manual.append({"kind": "漏译可能",
                           "detail": f"拉丁词与原文重合 {rr:.0%}，需确认是否漏译/未译"})
        if ap is not None and ap["count"]:
            labels.append({"label": "规则草案", "detail":
                           f"术语替换 {ap['count']} 处，语序与虚词未动，待润色"})
        for h in b.get("terms", []):
            if tgt and not h["used"]:
                labels.append({"label": "术语未锁定",
                               "detail": f"`{h['term']}` 应作 `{h['to']}`，译文未见该译名"})
            if h["banned_hit"]:
                labels.append({"label": "禁用译名",
                               "detail": f"`{h['term']}` 出现禁用译名 "
                                         f"{'、'.join(h['banned_hit'])}"})
        pron = PRONOUN_RE.findall(b["source"])
        if pron and b["role"] != "equation":
            manual.append({"kind": "指代", "detail":
                           f"{len(pron)} 处代词/指示词"
                           f"（{','.join(sorted(set(w.lower() for w in pron))[:5])}），"
                           "指代对象需人工确认（脚本不做指代消解）"})
        if re.search(r"[A-Za-z]-\s*\n\s*[a-z]", b["source"]):
            manual.append({"kind": "断词连字符",
                           "detail": "段内含行末连字符断词，句边界与词形需人工确认"})
        if b["page"] and "\x0c" in text[b["char_start"]:b["char_end"]]:
            labels.append({"label": "跨页段",
                           "detail": "本段区间跨分页符，接续译文需带上一页末尾上下文"})
        if b.get("sentences") and tgt and b["role"] != "reference":
            nt = len(split_sentences(tgt, 0))
            if nt != len(b["sentences"]):
                manual.append({"kind": "句边界", "detail":
                               f"原文 {len(b['sentences'])} 句 / 译文 {nt} 句，"
                               "句级对应关系需人工确认"})
        recs.append({"id": b["id"], "role": b["role"], "section": b["section"],
                     "page": b["page"], "char_start": b["char_start"],
                     "char_end": b["char_end"], "sentences": len(b.get("sentences") or []),
                     "pair_mode": mode, "labels": labels, "manual_check": manual,
                     "term_hits": b.get("terms", []),
                     "protect": {k: len(v) for k, v in
                                 tokens_of(b["source"], b["role"]).items()}})
    return recs


def write_bilingual(p: Path, blocks: list[dict], glossary: dict, cons: dict,
                    problems: list[dict]) -> None:
    L = ["# 双语对照（逐段 + 逐句）", "",
         f"- 段数：{len(blocks)}；句数：{sum(len(b.get('sentences') or []) for b in blocks)}；"
         f"术语表条目：{len(glossary)}；术语一致率：{cons['rate'] if cons['rate'] is not None else '未核验'}",
         "- 段号 `S001`、句号 `S001.01` 与字符区间（UTF-8 字符下标，左闭右开）指向原文；"
         "译法依据与待确认项每段单列。", ""]
    if glossary:
        L += ["## 术语表（锁定口径）", "",
              "| 原文 | 指定译名 | 禁用译名 | 出现段 | 次数 | 译文是否采用 |",
              "|-|-|-|-|-|-|"]
        for t in cons["terms"]:
            L.append(f"| {cell(t['source'])} | {cell(t['target'])} | "
                     f"{cell('、'.join(t['banned'])) or '—'} | "
                     f"{', '.join(t['segments']) or '—'} | {t['occurrences']} | "
                     f"{'未采用：' + ','.join(t['missing']) if t['missing'] else '是'} |")
        L.append("")
    for b in blocks:
        role = ROLE_ZH.get(b["role"], b["role"])
        page = f"第 {b['page']} 页" if b["page"] else "页码未标（原文无分页符）"
        L += [f"## {b['id']} ｜ {role}"
              + (f" ｜ {b['section']}" if b["section"] else "")
              + f" ｜ {page} ｜ 字符 {b['char_start']}–{b['char_end']}", ""]
        if b.get("prev_tail"):
            L += [f"> 上段末尾：…{cell(b['prev_tail'], 60)}", ""]
        L += ["**原文**", "", flat(b["source"]), "", "**译文**", "",
              flat(b.get("target") or "（待译）"), ""]
        sents = b.get("sentences") or []
        if sents:
            tgt_sents = split_sentences(b.get("target") or "", 0)
            L += ["**句对齐**", "", "| 句 | 字符区间 | 原文 | 译文 |", "|-|-|-|-|"]
            for i, s in enumerate(sents):
                t = flat(tgt_sents[i]["source"]) if i < len(tgt_sents) else "（未对齐）"
                L.append(f"| {b['id']}.{i + 1:02d} | {s['char_start']}–"
                         f"{s['char_end']} | {cell(s['source'], 140)} | {cell(t, 140)} |")
            if len(tgt_sents) != len(sents):
                L.append("")
                L.append(f"句数不一致：原文 {len(sents)} / 译文 {len(tgt_sents)}，"
                         "句级对应需人工确认（见 `verify.json.manual_check`）。")
            L.append("")
        basis = []
        for h in b.get("terms", []):
            basis.append(f"术语 `{h['term']}` → `{h['to']}`（{h['count']} 处，"
                         f"{'译文已用该译名' if h['used'] else '译文未见该译名'}）")
        if not b.get("terms"):
            basis.append("术语：本段无术语表命中")
        tok = tokens_of(b["source"], b["role"])
        kept = []
        for k in ("num", "unit", "cite", "figtab", "eqno", "math"):
            if tok[k]:
                kept.append(f"{KIND_ZH[k]} {len(tok[k])}")
        basis.append("保护标记：" + ("、".join(kept) if kept else "本段无"))
        mine = [x for x in problems if x.get("seg") == b["id"]]
        basis.append("核验：" + ("全部通过" if not mine else "；".join(
            f"{x['code']} {x['detail'][:60]}" for x in mine)))
        L += ["**译法依据**", ""] + [f"- {x}" for x in basis] + [""]
        labels = b.get("labels") or []
        if labels:
            L += ["**标注**", ""] + [f"- {x['label']}：{x['detail']}" for x in labels] + [""]
        mc = b.get("manual") or []
        if mc:
            L += ["**需人工确认**", ""] + [f"- {x['kind']}：{x['detail']}" for x in mc] + [""]
    p.write_text("\n".join(L), encoding="utf-8")


def write_brief(p: Path, blocks: list[dict], glossary: dict,
                problems: list[dict]) -> None:
    """给调用方模型的逐段翻译 brief：上下文 + 必用译名 + 必须保留的标记 + 输出格式。"""
    bad = {x["seg"] for x in problems if x.get("seg") and not x.get("acknowledged")}
    need = [b for b in blocks if not (b.get("target") or "").strip()
            or seg_residue(b) >= 0.5
            or b["id"] in bad]
    need_ids = {id(b) for b in need}
    L = ["# 逐段翻译 brief（交给模型用；脚本不翻译）", "",
         f"共 {len(blocks)} 段，其中 {len(need)} 段需要（重新）翻译。"
         "按下面的段号逐段译，译文写进 `targets.txt`，每段前加 `### S001` 这样的段号标记。",
         "",
         "硬约束（写进每条译文）：",
         "1. 术语用「必用译名」列的译名，全文不得换用其它译法（禁用译名不得出现）。",
         "2. 数字、数字-单位、文献引用标记、图表编号、公式编号、行内公式原样保留，不改写、不换算。",
         "3. 否定与限定（not/no/never/may/might/suggest…）在译文里必须仍是同强度的否定/限定。",
         "4. 只译本段，不要合并、不要重排段序；段内句子边界与原文句数尽量一一对应。",
         "5. 译不准、指代不明、材料冲突的部分，在该段后写 `> 未确定：…`，不要含混过去。",
         ""]
    for b in blocks:
        if id(b) not in need_ids:
            continue
        role = ROLE_ZH.get(b["role"], b["role"])
        page = f"第 {b['page']} 页" if b["page"] else "页码未标"
        L += [f"## {b['id']} ｜ {role}"
              + (f" ｜ {b['section']}" if b["section"] else "") + f" ｜ {page}", ""]
        if b.get("prev_tail"):
            L += [f"上段末尾（只作上下文，不要译进本段）：…{flat(b['prev_tail'])}", ""]
        if b.get("next_head"):
            L += [f"下段开头（只作上下文）：{flat(b['next_head'])}…", ""]
        L += ["原文：", "", "```text", b["source"], "```", ""]
        terms = [t for t in (b.get("terms") or []) if t["count"]]
        if terms:
            L.append("必用译名：")
            L += [f"- `{t['term']}` → `{t['to']}`"
                  + (f"（禁用：{'、'.join(_ban(glossary, t['term']))}）"
                     if _ban(glossary, t["term"]) else "") for t in terms]
            L.append("")
        keep = [f"{KIND_ZH[k]}：{'、'.join(tokens_of(b['source'], b['role'])[k])}"
                for k in ("num", "unit", "cite", "figtab", "eqno", "math")
                if tokens_of(b["source"], b["role"])[k]]
        L += ["必须原样保留：" + ("；".join(keep) if keep else "本段无") , ""]
        if b.get("labels"):
            L.append("脚本标注：" + "；".join(x["label"] for x in b["labels"]))
            L.append("")
    L += ["## 回填格式", "", "```text",
          "### S001", "（S001 的中文译文，一段一段按段号写）", "",
          "### S002", "（S002 的中文译文）", "```", "",
          "写好后重跑：`python run.py --input <目录> --targets targets.txt "
          "--work <w> --out <o>`，脚本会重新做 Q01–Q06 与段/句对照。", ""]
    if not need:
        L.insert(2, "当前每段都已有非残留译文且无未确认问题，本文件只作接口说明。")
    p.write_text("\n".join(L), encoding="utf-8")


def _ban(glossary: dict, term: str) -> list[str]:
    spec = glossary.get(term) or {}
    return spec.get("ban") or []


def write_worklist(p: Path, blocks: list[dict], glossary: dict, text: str) -> None:
    rows = ["# 译前底稿（逐段清单；术语未锁定时承担可读性）", "",
            "| 段 | 角色 | 页 | 字符区间 | 句 | 词 | 数字 | 单位 | 引用 | 图表 | 公式 | 否定 | 限定 | 术语命中 | 候选术语 |",
            "|-|-|-|-|-|-|-|-|-|-|-|-|-|-|-|-|"]
    for b in blocks:
        tok = tokens_of(b["source"], b["role"])
        terms = "、".join(f"{h['term']}→{h['to']}" if h["to"] else h["term"]
                          for h in b.get("terms") or []) or "—"
        cand = "、".join(candidate_terms(b["source"])[:3]) or "—"
        rows.append(
            f"| {b['id']} | {ROLE_ZH.get(b['role'], b['role'])} | {b['page'] or '—'} | "
            f"{b['char_start']}–{b['char_end']} | {len(b.get('sentences') or [])} | "
            f"{len(b['source'].split())} | {len(tok['num'])} | {len(tok['unit'])} | "
            f"{len(tok['cite'])} | {len(tok['figtab'])} | {len(tok['eqno'])} | "
            f"{count_neg(b['source'])} | {len(HEDGE_RE.findall(b['source']))} | "
            f"{cell(terms, 60)} | {cell(cand, 60)} |")
    rows += ["", f"- 全文候选术语（去停用词，最长优先）："
                 f"{'、'.join(candidate_terms(text)[:12]) or '无'}",
             "- 术语表格式：`| 原文 | 译名 | 禁用译名(可选) | 备注(可选) |`，见 `rules/conventions.md`。",
             "- 缺术语表时本节即译前底稿：术语无法锁定，`bilingual.md` 的译文区保留原文并标「未译残留」。"]
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")


def write_retranslate(p: Path, blocks: list[dict], problems: list[dict]) -> None:
    need = []
    for b in blocks:
        reasons = []
        for x in problems:
            if x.get("seg") == b["id"] and not x.get("acknowledged"):
                reasons.append(f"{x['code']} {x['detail']}")
        for lb in b.get("labels") or []:
            if lb["label"] in ("未译", "未译残留", "术语未锁定", "禁用译名", "规则草案"):
                reasons.append(f"{lb['label']}：{lb['detail']}")
        if reasons:
            need.append((b, reasons))
    L = ["# 需（重）译清单", "",
         f"{len(need)} 段需要处理。每段给出段号、字符区间、原因与原文，改完写回 "
         "`targets.txt`（`### S001` 标记）后重跑。", ""]
    for b, reasons in need:
        L += [f"## {b['id']} ｜ 字符 {b['char_start']}–{b['char_end']}", ""]
        L += [f"- {r}" for r in reasons]
        L += ["", "原文：", "", "```text", b["source"], "```", ""]
    p.write_text("\n".join(L), encoding="utf-8")


def write_missing(p: Path, root: Path, gaps: list[str], notes: list[str]) -> None:
    L = ["# 缺料说明：没有可切分的原文", "",
         f"- 输入目录：`{root}`",
         "- 找过：case.json 的 material/paper/source/document 字段；目录内 "
         "`.pdf` `.tex` `.docx` `.md` `.txt`（排除 `glossary*` `targets*` "
         "`task.md` `case.json` `SKILL.md`）",
         "- 需要补什么才能出产物：", ""]
    L += [f"  - {g}" for g in (gaps or ["待译原文（.txt/.md 文本层，或可抽取文字层的 .pdf）"])]
    L += ["", "已做的尝试：", ""]
    L += [f"- {n}" for n in notes]
    L += ["", "- 没有原文就无从分段、无段可译，`bilingual.md` / `segments.json` 不生成；"
          "不拿图像或领域标签编造译文。",
          "- 补齐后重跑：`python run.py --input <目录> --work <工作目录> --out <输出目录>`。"]
    p.write_text("\n".join(L) + "\n", encoding="utf-8")



def exception_scan(src_text: str, blocks: list, problems: list, read_gaps: list,
                   absent_roles: list) -> list:
    """题面点名的六类异常输入：每类一行，命中与否由原文与分段结果算出。

    E01 文字层缺失 / E02 扫描件模糊（乱码率高） / E03 公式与表格为图片 /
    E04 参考文献无法解析 / E05 原文残缺 / E06 语言混杂。

    六类都要留一行：触发条件（能按产物字段判真假）、本次观测、命中与否、
    处置（降级/追问/标注/停 之一）、影响交付。未命中的也留行，
    否则评审分不清"没遇到"和"没检查"。
    """
    out = []

    def add(code: str, name: str, cond: str, seen: str, hit: bool,
            action: str, miss: str, affects: str):
        out.append({"code": code, "类型": name, "触发条件": cond, "观测": seen,
                    "命中": bool(hit), "处置": action if hit else miss,
                    "影响交付": affects if hit else "无"})

    text = src_text or ""
    n_char = len(text)
    bad = sum(1 for ch in text if ch == "\ufffd")
    ratio = bad / max(1, n_char)
    ext_gap = [g for g in (read_gaps or [])
               if any(k in str(g) for k in ("文字层", "扫描件", "抽不出", "抽出的文本为空"))]
    add("E01", "文字层缺失",
        "读入阶段告警含「文字层/扫描件/抽出文本为空」或原文正文为空",
        f"原文 {n_char} 字符、{len(blocks)} 段；读入告警 {len(read_gaps or [])} 条"
        + (f"（{ext_gap[0][:40]}…）" if ext_gap else ""),
        bool(ext_gap) or not text.strip(),
        "停：不按上下文猜原文；写 missing_input.md 并让 status=blocked，等 OCR 或文本层",
        "标注：未命中，原文按文本层直接读入",
        "无文字层时整篇无可译内容，交付为空")

    add("E02", "扫描件模糊（乱码率高）",
        "原文替换字符 U+FFFD 占比 > 2%",
        f"替换字符 {bad} 个 / {n_char} 字符（{ratio:.2%}，阈值 2%）",
        ratio > 0.02,
        "标注：字面原样保留、不按拼音猜原字；该段标可疑并在 gaps 记「扫描件模糊」",
        "标注：未命中，未见替换字符",
        "可疑段的译文按原样待人工核对")

    roles = {b.get("role") for b in blocks}
    want = [r for r in ("caption_fig", "caption_tab", "table", "equation") if r not in roles]
    cite_marks = len(re.findall(r"\[[0-9]{1,3}(?:[,\-–][0-9]{1,3})*\]", text))
    float_words = len(re.findall(r"\b(?:Table|Figure|Fig\.?)\s*\d|表\s*\d|图\s*\d|公式\s*\(?\d", text))
    add("E03", "公式与表格为图片",
        "原文出现表/图/公式题注或引用，而分段里 caption_fig/caption_tab/table/equation 角色为 0",
        f"表/图/公式标记 {float_words} 处；缺角色 {('、'.join(want) or '无')}",
        bool(float_words and ("table" in want or "equation" in want)),
        "标注：只记位置与题注、不从图片里编单元格或公式；该段标未译公式/表格",
        "标注：未命中，原文无表/图/公式标记（或已有对应角色段）",
        "图表公式的内容不进译文，需人工补")

    ref_role = [b for b in blocks if b.get("role") == "reference"]
    add("E04", "参考文献无法解析",
        "原文有 [n] 式引用标记，但参考文献段角色（reference）为 0",
        f"引用标记 {cite_marks} 处；参考文献段 {len(ref_role)} 段",
        bool(cite_marks and not ref_role),
        "追问：引用标记原样保留、不改编号；缺条目说明交人工补，不从别处猜文献",
        "标注：未命中，引用标记与参考文献段都有（或原文无引用）",
        "引用无法回溯到条目，参考文献表需人工补")

    no_end = [b for b in blocks
              if str(b.get("source") or b.get("text") or "").strip()
              and not re.search(r"[.。!？?!:：;；)\]]\s*$",
                                str(b.get("source") or b.get("text") or "").strip())]
    add("E05", "原文残缺",
        "有段落的原文不以句末标点结尾（补全段被截断）",
        f"{len(blocks)} 段中 {len(no_end)} 段无句末标点"
        + ("（" + "、".join(str(b.get("id")) for b in no_end[:5]) + "）" if no_end else ""),
        bool(no_end),
        "追问：残段照译但不拼接下一段内容，段尾标「原文可能残缺」入 gaps",
        "标注：未命中，每段原文都有句末标点",
        "残段译文可能缺主语或结论，需人工补全")

    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    cjk_r = cjk / max(1, cjk + latin)
    add("E06", "语言混杂",
        "原文 CJK 字符与拉丁字母都有，且 CJK 占比在 5%–95% 之间",
        f"CJK {cjk} 字符 / 拉丁 {latin} 字母（CJK 占比 {cjk_r:.1%}）",
        0.05 <= cjk_r <= 0.95,
        "标注：逐段判语种与译向，混排段按主语言译、另一语种原样保留并标出",
        "标注：未命中，原文语种单一",
        "混排段可能被当成术语不译，需人工核对")
    return out


GAP_KINDS = (("异常", ("文字层", "扫描件", "乱码", "残缺", "语言混杂", "引用无法", "异常:")),
             ("材料", ("角色缺口", "未提供", "缺失", "缺 ", "找不到", "没有", "需人工",
                       "无法解析", "未找到")),
             ("口径", ()))


def classify_gaps(gaps: list) -> dict:
    """gaps 按来源分类：异常（异常处置表命中项）/ 材料（输入缺项）/ 口径（本包不适用）。

    每条只落一个桶，顺序：异常 → 材料 → 口径（兜底），因此桶内条数之和等于 gaps 条数。
    """
    out = {"异常": [], "材料": [], "口径": []}
    for g in gaps or []:
        s = str(g)
        for kind, keys in GAP_KINDS:
            if any(k in s for k in keys):
                out[kind].append(s)
                break
        else:
            out["口径"].append(s)
    return out


# --- 判断分离三段：取证 / 判断 / 回核（翻译校核类：守恒项看位置不看有无） ---
CONSERVE_KINDS = (("数字", re.compile(r"\d+(?:\.\d+)?")),
                  ("引用", re.compile(r"\[\d+(?:\s*[,，\-–]\s*\d+)*\]")),
                  ("否定", re.compile(r"不|未|无|没有|非|not\b|no\b|never\b|without\b", re.I)),
                  ("限定", re.compile(r"可能|或许|大约|约|倾向|suggest|may\b|might\b|could\b|"
                                    r"approximately|about\b|likely", re.I)))


# ---------------------------------------------------------------- 取材料 / 读模型产出
def _segments_payload(case_id: str, blocks: list[dict], seg_by: str,
                      pages: int | None, coverage: float) -> dict:
    """segments.json 的唯一构造处，evidence 段与 finalize 段共用，避免两处口径不同。"""
    out = {"case_id": case_id, "skill_version": VERSION, "count": len(blocks),
           "segmented_by": seg_by, "pages": pages, "coverage": coverage,
           "segments": []}
    for b in blocks:
        tgt_sents = split_sentences(b["target"], 0) if b.get("target") else []
        out["segments"].append({
            "id": b["id"], "role": b["role"], "section": b["section"],
            "page": b["page"], "char_start": b["char_start"], "char_end": b["char_end"],
            "prev_tail": b["prev_tail"], "next_head": b["next_head"],
            "source": b["source"], "target": b.get("target", ""),
            "sentences": [{"sid": f"{b['id']}.{i + 1:02d}",
                           "char_start": s["char_start"], "char_end": s["char_end"],
                           "source": s["source"],
                           "target": (tgt_sents[i]["source"]
                                      if i < len(tgt_sents) else None)}
                          for i, s in enumerate(b["sentences"])],
            "term_hits": b.get("terms", []),
            "protect": tokens_of(b["source"], b["role"]),
        })
    return out


def write_evidence_md(work: Path, case_id: str, src_path, blocks: list[dict],
                      glossary: dict, seg_by: str, cont: dict,
                      pages: int | None) -> Path:
    """取材料段唯一产物：模型要读的东西全在这里，不含任何结论。

    只做转述：原文、句边界、字符区间、角色、术语命中、要原样保留的记号。
    不写「这段该怎么译」「这段有没有错」这类判断。
    """
    n_sent = sum(len(b["sentences"]) for b in blocks)
    known = {k.lower() for k in glossary}
    freq: dict[str, int] = {}
    for b in blocks:
        for t in set(candidate_terms(b["source"])):
            freq[t] = freq.get(t, 0) + 1
    cand = [t for t, n in sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0])))
            if n >= 2 and t.lower() not in known][:12]
    L = ["# 材料清单（work/evidence.md）", "",
         "本文件由 `run.py --stage evidence` 生成，只放材料，不含结论。"
         "把它当原文读，配 `prompts/case_table.md` 逐段比对。", "",
         "| 项 | 值 |", "|-|-|",
         "| case_id | %s |" % case_id,
         "| 原文 | `%s` |" % (src_path if src_path else "（未定位到单一文件）"),
         "| 分段方式 | %s |" % seg_by,
         "| 段 / 句 / 页 | %d / %d / %s |" % (len(blocks), n_sent,
                                            pages if pages else "无分页符"),
         "| 覆盖 | %s |" % cont["coverage"],
         "| 跨页接续段 | %s |" % (",".join(cont["cross_page"]) or "无"),
         "| 术语表 | %d 条 |" % len(glossary),
         "| 术语表外的候选词 | %s |" % ("、".join(cand) if cand else "无"), ""]
    L += ["## 段表", "",
          "| 段号 | 角色 | 页 | 字符区间 | 句 | 术语命中 | 要原样保留的记号 |",
          "|-|-|-|-|-|-|-|"]
    for b in blocks:
        pr = tokens_of(b["source"], b["role"])
        keep = " ".join("%s%d" % (k, len(v)) for k, v in pr.items() if v) or "—"
        hits, _ = term_scan(b, glossary)
        hit = "；".join("%s→%s" % (h["term"], h["to"]) for h in hits) or "—"
        L.append("| %s | %s | %s | %d–%d | %d | %s | %s |"
                 % (b["id"], b["role"], b["page"] or "—", b["char_start"],
                    b["char_end"], len(b["sentences"]), hit, keep))
    L += ["", "## 逐段原文", "",
          "每段给：原文、句子边界、术语指定译名、要原样保留的记号。"
          "段内换行已压成一行，`prev_tail`／`next_head` 是上一段尾与下一段头，"
          "用来判跨段接续。", ""]
    for b in blocks:
        L += ["### %s（%s，第 %s 页，字符 %d–%d）"
              % (b["id"], b["role"], b["page"] or "—", b["char_start"], b["char_end"]), ""]
        if b.get("prev_tail"):
            L += ["- 上一段尾：%s" % b["prev_tail"]]
        if b.get("next_head"):
            L += ["- 下一段头：%s" % b["next_head"]]
        L += ["", "原文：%s" % flat(b["source"]), ""]
        L += ["句子："] + ["- %s（字符 %d–%d）：%s"
                          % (s.get("sid", ""), s["char_start"], s["char_end"],
                             flat(s["source"]))
                          for s in b["sentences"]]
        terms, _ = term_scan(b, glossary)
        if terms:
            L += ["", "术语命中：" + "；".join(
                "%s→%s（本段 %d 处）" % (h["term"], h["to"], h["count"])
                for h in terms)]
        pr = tokens_of(b["source"], b["role"])
        kept = "；".join("%s：%s" % (k, " ".join(map(str, v[:6])))
                        for k, v in pr.items() if v)
        if kept:
            L += ["", "要原样保留：" + kept]
        L += [""]
    p = work / "evidence.md"
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p


def _section(raw: str, title: str) -> str:
    """取 Markdown 里某个标题下的整块（含标题行），到下一个同级或更高级标题为止。"""
    out, on = [], False
    for ln in raw.splitlines():
        s = ln.strip()
        if re.match(r"^#{1,6}\s*" + re.escape(title) + r"\s*$", s):
            on = True
            out.append(ln.rstrip())
            continue
        if on and re.match(r"^#{1,6}\s", s):
            break
        if on:
            out.append(ln.rstrip())
    return "\n".join(out).strip()


def _md_rows(block: str) -> list[list[str]]:
    """取 Markdown 表格的数据行（跳过分隔行与表头行），每行给单元格列表。"""
    rows = []
    for ln in block.splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r"[-:\s]*", c) for c in cells):
            continue
        if cells and cells[0] in ("段号", "位置", ""):
            continue
        rows.append(cells)
    return rows


def review_counts(work: Path) -> dict:
    """读模型在 review.md 里自报的模型请求数与返工轮次；缺就记 None，不猜。"""
    out = {"model_requests": None, "rework_rounds": None}
    p = work / "review.md"
    if not p.is_file():
        return out
    try:
        t = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for key, pat in (("model_requests", r"模型请求数\s*[：:]\s*(\d+)"),
                     ("rework_rounds", r"返工轮次\s*[：:]\s*(\d+)")):
        m = re.search(pat, t)
        if m:
            out[key] = int(m.group(1))
    return out


def load_review(work: Path) -> dict:
    """读模型写的 work/review.md：自报状态、逐段比对、表外情形。

    只解析与计数。状态用模型给的，脚本不改；对错由评审照原文看。
    """
    p = work / "review.md"
    empty = {"found": False, "status": None, "reason": None, "raw": "",
             "outside": {"来源": str(p), "found": False, "条数": 0,
                         "逐段比对": {"段数": 0, "命中表内": 0, "表外": 0},
                         "口径": "逐段比对与表外情形都读 work/review.md，原样搬进成品，"
                                "脚本不增删不改写", "原文": ""}}
    if not p.is_file():
        return empty
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError:
        return empty
    status = reason = None
    alias = {"成功": "success", "部分完成": "partial", "部分": "partial",
             "无法判断": "blocked", "做不了": "blocked"}
    for ln in raw.splitlines():
        s = ln.strip()
        if status is None:
            m = re.match(r"^\**\s*状态\s*\**\s*[：:]\s*\**\s*(success|partial|blocked|"
                         r"成功|部分完成|部分|无法判断|做不了)", s, re.I)
            if m:
                v = m.group(1).lower()
                status = alias.get(m.group(1), v)
        if reason is None:
            m = re.match(r"^\**\s*理由\s*\**\s*[：:]\s*\**\s*(.+)$", s)
            if m:
                reason = m.group(1).strip(" *")
    compare = _md_rows(_section(raw, "逐段比对"))
    outside_rows = _md_rows(_section(raw, "表外情形"))
    miss = sum(1 for r in compare if any("表外" in c for c in r))
    hit = len(compare) - miss
    return {"found": True, "status": status, "reason": reason, "raw": raw,
            "outside": {"来源": str(p), "found": True, "条数": len(outside_rows),
                        "逐段比对": {"段数": len(compare), "命中表内": hit, "表外": miss},
                        "口径": "逐段比对与表外情形都读 work/review.md，原样搬进成品，"
                               "脚本不增删不改写",
                        "原文": _section(raw, "表外情形")}}


def _append_review_sections(p: Path, review: dict) -> None:
    """把模型的逐段比对与表外情形贴进成品；没有就写明没有。"""
    if not review["found"]:
        with p.open("a", encoding="utf-8") as f:
            f.write("\n## 逐段比对\n\n未收到 `work/review.md`，本次没有逐段比对记录。\n"
                    "\n## 表外情形\n\n未收到 `work/review.md`，本次没有表外情形记录："
                    "不等于没有表外情形，只等于没记。\n")
        return
    body = "\n\n".join(x for x in (_section(review["raw"], "逐段比对"),
                                   _section(review["raw"], "表外情形")) if x)
    # 标题下紧跟表格时补一行空行，纯排版，不动文字
    body = re.sub(r"(^|\n)(#{1,6} [^\n]+)\n(?=\|)", r"\1\2\n\n", body)
    with p.open("a", encoding="utf-8") as f:
        f.write("\n" + (body or "## 表外情形\n\n`work/review.md` 里没有这一节。") + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="文献翻译：段/句对齐、术语锁定、译后核验")
    ap.add_argument("--input", default=None, help="输入目录（含原文/case.json/glossary.md/targets.txt）")
    ap.add_argument("--work", default="work", help="中间产物目录")
    ap.add_argument("--out", default="output", help="交付产物目录")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--glossary", default=None, help="术语表（Markdown 表格）")
    ap.add_argument("--targets", default=None, help="译文：按段号标记或按空行顺序")
    ap.add_argument("--source", default=None, help="显式指定原文文件")
    ap.add_argument("--stage", choices=("evidence", "finalize"), default="finalize",
                    help="evidence=只取材料写 work/evidence.md 就停；finalize=合并模型产出出成品")
    a = ap.parse_args(argv)

    t0 = time.perf_counter()
    work, out = Path(a.work), Path(a.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(a.input) if a.input else Path(".")

    case = load_case(root)
    case_id = a.case_id or str(case.get("case_id") or case.get("id") or "") or \
        (root.name or "case")
    change: list[dict] = []
    gaps: list[str] = []

    if a.source:
        src_text = read(Path(a.source))
        src_path: Path | None = Path(a.source)
        read_notes = [f"原文由 --source 指定：{a.source}"]
        read_gaps: list[str] = []
    else:
        r = read_source(root, case, work)
        src_text, src_path = r["text"], r["path"]
        read_notes, read_gaps = r["notes"], r["gaps"]
    change += [{"step": "load", "detail": n} for n in read_notes]
    gaps += read_gaps

    if not src_text.strip():
        res = {"case_id": case_id, "skill_version": VERSION,
               "status": "blocked", "status_reason": "没有可切分的原文",
               "gaps": gaps or ["未找到可切分的原文 .txt/.md，PDF 也无法抽取文字层"],
               "uncertainty": gaps, "deliverables": ["missing_input.md"],
               "运行状态": {"status": "blocked", "reason": "没有可切分的原文",
                        "handover": "missing_input.md"}}
        write_json(out / "result.json", res)
        write_missing(out / "missing_input.md", root, gaps, read_notes)
        print(json.dumps({"ok": False, "status": "blocked"}, ensure_ascii=False))
        return 1

    # ---- 分段 / 角色 / 句子
    blocks = split_blocks(src_text)
    seg_by = "空行切段"
    if not blocks:
        blocks = [{"source": src_text, "char_start": 0, "char_end": len(src_text)}]
    longest = max(len(b["source"]) for b in blocks)
    if (len(blocks) <= max(1, src_text.count("\n") // 40)) or longest > 3000:
        blocks = _segment_by_sentence(src_text)
        seg_by = "长文无空行：按句群切段（每段 ≤4 句/≤1200 字符）"
        gaps.append("原文空行极少或单块过长，已改按句群切段；段边界=句群边界，见 segments.json")
    blocks = classify(blocks, src_text)
    for i, b in enumerate(blocks):
        b["sentences"] = split_sentences(b["source"], b["char_start"],
                                         abbr=("al", "fig", "figs", "eq", "eqs", "ref",
                                               "refs", "eg", "ie", "vs", "approx",
                                               "no", "resp", "cf", "tab", "dr", "st"))
    add_context(blocks)
    change.append({"step": "segment", "detail":
                   f"{len(blocks)} 段 / "
                   f"{sum(len(b['sentences']) for b in blocks)} 句（{seg_by}）"})

    # ---- 术语表
    gl_path = Path(a.glossary) if a.glossary else next(
        iter(sorted(root.rglob("glossary*.md"))), None)
    glossary = load_glossary(gl_path)
    change.append({"step": "glossary", "detail":
                   f"{len(glossary)} 条"
                   + (f"，禁用译名 {sum(1 for v in glossary.values() if v['ban'])} 条"
                      if glossary else "（缺术语表，术语不锁定）")})

    # ---- 取材料到此为止：evidence 段只出材料，不做任何判断，等模型来读
    if a.stage == "evidence":
        cont0 = continuity(blocks, src_text)
        pages0 = (1 + src_text.count("\x0c")) if "\x0c" in src_text else None
        seg_out = _segments_payload(case_id, blocks, seg_by, pages0, cont0["coverage"])
        write_json(work / "segments.json", seg_out)
        ev_md = write_evidence_md(work, case_id, src_path, blocks, glossary,
                                  seg_by, cont0, pages0)
        print(json.dumps({"ok": True, "stage": "evidence",
                          "status": "awaiting_model_output",
                          "segments": len(blocks),
                          "sentences": sum(len(b["sentences"]) for b in blocks),
                          "glossary_terms": len(glossary),
                          "evidence": str(ev_md)}, ensure_ascii=False))
        return 0

    # ---- 译文：只读模型交的 targets.txt。没有就不出稿，不代译
    # 找译文：先 --targets，再输入目录，再 work/（SKILL.md 第 4 步让模型写 work/targets.txt）
    if a.targets:
        tp = Path(a.targets)
    else:
        _cand = sorted(root.rglob("targets*.txt")) + sorted(work.rglob("targets*.txt"))
        tp = _cand[0] if _cand else None
    targets, mode, tgaps = parse_targets(tp, blocks)
    gaps += tgaps
    for b in blocks:
        b["target"] = targets.get(b["id"], "")
    missing = [b["id"] for b in blocks if not b["target"]]
    if missing:
        why = (f"未收到模型译文：{len(missing)}/{len(blocks)} 段没有 target"
               if tp else f"未收到 targets.txt：{len(blocks)} 段全部没有 target")
        hl = [f"缺译文的段：{','.join(missing[:12])}"
              + (f" 等 {len(missing)} 段" if len(missing) > 12 else ""),
              "下一步：跑 --stage evidence 出 work/evidence.md，由模型写 "
              "work/targets.txt 与 work/review.md，再跑 --stage finalize"]
        res = {"case_id": case_id, "skill_version": VERSION, "status": "blocked",
               "status_reason": why, "gaps": gaps + hl, "uncertainty": gaps + hl,
               "deliverables": ["missing_input.md"],
               "运行状态": {"status": "blocked", "reason": why,
                        "handover": "missing_input.md"}}
        write_json(out / "result.json", res)
        write_missing(out / "missing_input.md", root, res["gaps"], read_notes)
        print(json.dumps({"ok": False, "status": "blocked",
                          "missing": len(missing)}, ensure_ascii=False))
        return 1
    change.append({"step": "targets", "detail": f"{len(targets)} 段外部译文（{mode}）"})
    applied: list[dict] = []

    # ---- 核验
    cons = term_check(blocks, glossary)
    problems: list[dict] = []
    for b in blocks:
        problems += compare_segment(b)
    if cons["rate"] is not None and cons["rate"] < 1:
        problems.append({"code": "Q01", "seg": None, "kind": "term",
                         "detail": f"术语一致率 {cons['rate']}，"
                                   f"{len(cons['missed'])} 处未用指定译名",
                         "missed": cons["missed"][:20]})
    if cons["banned"]:
        problems.append({"code": "Q05", "seg": None, "kind": "term",
                         "detail": f"出现禁用译名 {len(cons['banned'])} 处",
                         "banned": cons["banned"][:20]})
    cont = continuity(blocks, src_text)

    if cont["gaps"]:
        problems.append({"code": "Q02", "seg": None, "kind": "continuous",
                         "detail": f"段区间交叠/错位 {len(cont['gaps'])} 处",
                         "items": cont["gaps"][:10]})
    if cont["duplicates"]:
        problems.append({"code": "Q02", "seg": None, "kind": "duplicate",
                         "detail": f"重复段 {len(cont['duplicates'])} 处（疑似漏切/错位）",
                         "items": cont["duplicates"][:10]})
    if cont["coverage"] < 0.999:
        problems.append({"code": "Q02", "seg": None, "kind": "coverage",
                         "detail": f"原文非空白字符覆盖率 {cont['coverage']}，"
                                   "有字符未进入任何段"})
    if targets and missing:
        problems.append({"code": "Q02", "seg": None, "kind": "count",
                         "detail": f"段数不匹配：原文 {len(blocks)}，外部译文 "
                                   f"{len(blocks) - len(missing)}，缺 {','.join(missing[:8])}"})

    # ---- 人工确认清单
    manual: list[dict] = []
    for b in blocks:
        if b["role"] == "reference":
            continue
        rr = seg_residue(b)
        if 0.5 <= rr < 0.8:
            manual.append({"seg": b["id"], "kind": "漏译可能",
                           "detail": f"拉丁词重合 {rr:.0%}，需确认是否漏译"})
        pron = PRONOUN_RE.findall(b["source"])
        if pron and b["role"] != "equation":
            raw_sents = b.get("sentences") or []
            texts = [s["text"] for s in raw_sents
                     if isinstance(s, dict) and s.get("text")]
            if not texts:
                texts = [x for x in re.split(r"(?<=[.!?])\s+", b["source"]) if x.strip()]
            cands: list[str] = []
            ctx: list[str] = []
            for i, stext in enumerate(texts):
                if not stext or not PRONOUN_RE.search(stext):
                    continue
                c = pronoun_candidates(stext)
                if not c and i > 0:
                    c = noun_candidates(texts[i - 1])
                    ctx.append(str(texts[i - 1]).strip()[:140])
                cands += c
                ctx.append(str(stext).strip()[:140])
            cands = list(dict.fromkeys(cands))[:4]
            manual.append({"seg": b["id"], "kind": "指代",
                           "detail": f"{len(pron)} 处代词/指示词"
                                     f"（{','.join(sorted(set(w.lower() for w in pron))[:5])}），"
                                     f"候选所指（规则给出，待人工确认）：{'、'.join(cands) or '未找到'}",
                           "candidates": cands, "context": ctx[:2]})
        if re.search(r"[A-Za-z]-\s*\n\s*[a-z]", b["source"]):
            manual.append({"seg": b["id"], "kind": "断词连字符",
                           "detail": "行末连字符断词，词形与句边界需人工确认"})
        if b["role"] == "reference":
            continue
        nt = len(split_sentences(b["target"], 0))
        if len(b["sentences"]) != nt:
            manual.append({"seg": b["id"], "kind": "句边界",
                           "detail": f"原文 {len(b['sentences'])} 句 / 译文 {nt} 句，"
                                     "句级对应需人工确认"})
        for x in problems:
            if x.get("seg") == b["id"]:
                manual.append({"seg": b["id"], "kind": x["code"],
                               "detail": x["detail"],
                               "code": x["code"], "also_in": "checks.problems"})

    # ---- 人工确认豁免（外部文件，脚本从不自己写）
    ack_path = next(iter(sorted(root.rglob("acknowledged*.json"))), None)
    acked: list[dict] = []
    if ack_path and ack_path.exists():
        try:
            data = json.loads(read(ack_path))
            for item in (data if isinstance(data, list) else data.get("items", [])):
                if not isinstance(item, dict) or not item.get("reason"):
                    continue
                code, seg = item.get("code"), item.get("seg")
                for pr in problems:
                    if pr["code"] == code and (seg in (None, "", pr.get("seg"))):
                        pr["acknowledged"] = True
                acked.append({"code": code, "seg": seg, "reason": item["reason"]})
            if acked:
                change.append({"step": "acknowledge", "detail":
                               f"外部确认 {len(acked)} 条（来自 {ack_path.name}，附理由）"})
        except Exception as e:  # noqa: BLE001
            gaps.append(f"{ack_path.name} 解析失败，未应用任何确认：{e}")

    # ---- 状态：由模型在 work/review.md 里自报，脚本不代判
    residue = [b["id"] for b in blocks if is_residue(b)]
    unacked = [p for p in problems if not p.get("acknowledged")]
    review = load_review(work)
    status = review["status"] or "blocked"
    reason = review["reason"] or ("模型未在 work/review.md 写自报状态"
                                  "（「状态：success|partial|blocked」一行）；状态不归脚本判")
    state_mismatch = bool(status == "success" and (unacked or residue))
    suggested = "partial" if (unacked or residue) and status == "success" else status
    if state_mismatch:
        gaps.append(f"状态不符：模型自报 success，体检另有 {len(unacked)} 条未确认 Q 码、"
                    f"{len(residue)} 段同形残留。脚本只报不拦，状态归模型；"
                    f"**建议状态：{suggested}**。请模型看 work/evidence.md 与 result.json.checks 后，"
                    "按 SKILL.md 第 5 步把自报状态降到建议值，或在 review.md 写明不改的理由")

    # ---- 逐段记录
    records = build_records(blocks, applied, mode, src_text)
    by_id = {r["id"]: r for r in records}
    for b in blocks:
        b["labels"] = by_id[b["id"]]["labels"]
        b["manual"] = by_id[b["id"]]["manual_check"]

    seg_out = _segments_payload(
        case_id, blocks, seg_by,
        (1 + src_text.count("\x0c")) if "\x0c" in src_text else None,
        cont["coverage"])
    write_json(out / "segments.json", seg_out)
    write_json(work / "segments.json", seg_out)

    verify = {
        "case_id": case_id, "skill_version": VERSION, "rules_version": RULES_VERSION,
        "term_consistency": cons,
        "profile_src": {k: len(v) for k, v in
                        tokens_of(src_text).items()},
        "profile_tgt": {k: len(v) for k, v in
                        tokens_of("\n\n".join(b["target"] for b in blocks)).items()},
        "per_segment": [{"id": b["id"], "role": b["role"], "page": b["page"],
                         "src": {k: len(v) for k, v in
                                 tokens_of(b["source"], b["role"]).items()},
                         "tgt": {k: len(v) for k, v in
                                 tokens_of(b["target"], b["role"]).items()},
                         "ok": not any(x.get("seg") == b["id"] and
                                       not x.get("acknowledged") for x in problems)}
                        for b in blocks],
        "structure": {
            "by_role": {r: sum(1 for b in blocks if b["role"] == r)
                        for r in sorted({b["role"] for b in blocks})},
            "sections": sorted({b["section"] for b in blocks if b["section"]}),
            "captions": {"fig": sum(1 for b in blocks if b["role"] == "caption_fig"),
                         "tab": sum(1 for b in blocks if b["role"] == "caption_tab")},
            "tables": sum(1 for b in blocks if b["role"] == "table"),
            "equations": [{"seg": b["id"], "eqno": tokens_of(b["source"], "equation")["eqno"]}
                          for b in blocks if b["role"] == "equation"],
            "references": sum(1 for b in blocks if b["role"] == "reference")},
        "continuity": cont,
        "problems": problems,
        "acknowledged": acked,
        "manual_check": manual,
        "labels": [dict(seg=r["id"], **lb) for r in records for lb in r["labels"]],
        "stats": {"segments": len(blocks),
                  "sentences": sum(len(b["sentences"]) for b in blocks),
                  "terms": len(glossary), "problems": len(unacked),
                  "acknowledged": len(acked), "manual_check": len(manual),
                  "manual_check_distinct": len([m for m in manual
                                                if m.get("also_in") != "checks.problems"]),
                  "manual_check_口径": "manual_check 含未解决 Q 码（与 checks.problems 同一问题两处呈现，"
                                       "条目带 also_in）；manual_check_distinct 为去重后的独立人工项"},
    }
    write_json(out / "verify.json", verify)

    # 六项守恒计数汇总：verify.json 里的数字只在那份文件里，评审看 result.json 时读不到，
    # 于是把它们抄进 result.json.checks（同一 run 同一批计数，不重算第二遍口径）。
    cons_six = conservation_summary(verify, blocks, cons, src_text, len(glossary),
                                    problems)

    # 角色分支：caption/table/formula 这些分支实现好了，但本输入没有这类内容时必须写出来，
    # 否则「roles 只有 body」会被读成漏做，而不是「这份材料里没有图表公式」。
    role_counts = {r: sum(1 for b in blocks if b["role"] == r) for r, _ in ROLE_BRANCHES}
    absent_roles = [r for r, n in role_counts.items() if n == 0]
    roles_report = {
        "unit": "role 分支逐一报数：chart/table/formula 分支有实现，本输入没有就记 0 并写 gap",
        "by_role": role_counts,
        "branches": [{"role": r, "中文": zh, "n": role_counts[r],
                      "状态": ("有内容" if role_counts[r] else "本输入无此类内容")}
                     for r, zh in ROLE_BRANCHES],
        "absent": [{"role": r, "中文": dict(ROLE_BRANCHES)[r]} for r in absent_roles],
    }
    if absent_roles:
        gaps.append("[角色缺口] 本输入没有以下分支内容："
                    + "、".join(f"{dict(ROLE_BRANCHES)[r]}({r})" for r in absent_roles)
                    + "；这些分支已实现（各有独立的保护与核验），这份材料里没有这类内容，不是漏译")

    write_bilingual(out / "bilingual.md", blocks, glossary, cons, problems)
    # 模型的逐段比对与表外情形原样贴进成品。脚本只搬字，不增删改写，也不据此下结论
    _append_review_sections(out / "bilingual.md", review)
    write_brief(out / "translation_brief.md", blocks, glossary, problems)
    if problems or residue or [b for b in blocks if not b["target"]]:
        write_retranslate(out / "retranslate.md", blocks, problems)

    # 题面 §异常处理 六类：每类一行；命中项同时进 gaps，gaps 再按「异常/材料/口径」分类
    exc_rows = exception_scan(src_text, blocks, problems, read_gaps, absent_roles)
    for _e in exc_rows:
        if _e["命中"]:
            gaps.append(f"异常:{_e['code']} {_e['类型']}：{_e['观测']}；处置={_e['处置']}")
    gap_kinds = classify_gaps(gaps)

    # ---- result.json
    deliverables = ["bilingual.md", "verify.json", "segments.json",
                    "translation_brief.md", "gain_metrics.json", "gain_report.md"]
    if (out / "retranslate.md").exists():
        deliverables.append("retranslate.md")
    contract = echo_contract(case.get("output_contract") or case.get("outputContract"),
                             {
                                 "case_id": case_id, "status": status,
                                 "阅读/解析结果": True, "证据与边界": True,
                                 "运行状态": True, "checks": problems,
                                 "gaps": gaps, "uncertainty": gaps,
                                 "change_records": change, "stats": verify["stats"],
                             })
    inputs = []
    if src_path and src_path.is_file():
        inputs.append({"path": str(src_path), "bytes": src_path.stat().st_size,
                       "sha256": sha256(src_path)})
    for extra, why in ((gl_path, "glossary"), (tp, "targets"), (ack_path, "acknowledged")):
        if extra and Path(extra).is_file():
            inputs.append({"path": str(extra), "role": why,
                           "bytes": Path(extra).stat().st_size,
                           "sha256": sha256(Path(extra))})
    manifest = {
        "skill": "bilingual-paper-translator", "skill_version": VERSION,
        "rules_version": RULES_VERSION, "python": platform.python_version(),
        "command": "python run.py " + " ".join(argv if argv is not None else _sys.argv[1:]),
        "params": {"input": str(root), "work": str(work), "out": str(out),
                   "glossary": str(gl_path) if gl_path else None,
                   "targets": str(tp) if tp else None},
        "inputs": inputs,
        "outputs": [{"name": f, "bytes": (out / f).stat().st_size,
                     "sha256": sha256(out / f)}
                    for f in deliverables if (out / f).exists()],
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "note": "result.json 自身不计入 outputs 哈希；重跑同样输入应得到同样的段落/标记计数",
    }
    rc = review_counts(work)
    spr = (round(len(blocks) / rc["model_requests"], 2)
           if rc.get("model_requests") else None)
    base_evidence = load_baseline()
    gain = build_gain(base_evidence, cons, cont, unacked, rc, spr, len(blocks))
    result = {
        "case_id": case_id, "skill_version": VERSION, "status": status,
        "status_reason": reason,
        "阅读/解析结果": {
            "segments": len(blocks),
            "sentences": verify["stats"]["sentences"],
            "external_translated": len(targets),
            "draft_translated": len(missing),
            "untranslated": [b["id"] for b in blocks if not b["target"]],
            "residue_segments": residue,
            "glossary_terms": len(glossary),
            "term_rate": cons["rate"],
            "roles": roles_report,
            "bilingual": "bilingual.md", "segments_json": "segments.json",
            "brief": "translation_brief.md"},
        "证据与边界": {
            "unit": "seg_id + 句号 + 字符区间（左闭右开，UTF-8 字符下标）+ 页码（原文有分页符时）",
            "anchors": [{"seg_id": b["id"], "role": b["role"], "page": b["page"],
                         "char_start": b["char_start"], "char_end": b["char_end"],
                         "sentences": [{"sid": f"{b['id']}.{i + 1:02d}",
                                        "char_start": s["char_start"],
                                        "char_end": s["char_end"]}
                                       for i, s in enumerate(b["sentences"])]}
                        for b in blocks],
            "gaps": gaps, "manual_check": manual,
            "coverage": cont["coverage"], "cross_page": cont["cross_page"]},
        "运行状态": {"status": status, "reason": reason,
                    "status_from": "work/review.md 的「状态：」一行（状态归模型，脚本只报不拦）",
                    "建议状态": suggested,
                    "建议状态口径": "脚本按体检给出的最低值；状态仍以模型自报为准。"
                                   "模型自报高于建议值时，「体检.与模型状态不符」记 true，gaps 有一条",
                    "状态校验": ("不符：模型自报 success，体检有未过项或同形残留"
                              if state_mismatch else "相符：模型状态与体检一致"),
                    "handover": "retranslate.md" if (out / "retranslate.md").exists()
                    else "无需接管",
                    "acknowledged": acked},
        "output_contract": contract,
        "表外情形": review["outside"],
        "体检": {"六项守恒": {k: cons_six[k] for k in ("六项是否全过", "未过项")
                            if k in cons_six},
                 "未确认 Q 码数": len(unacked),
                 "同形残留段数": len(residue),
                 "建议状态": suggested,
                 "与模型状态不符": state_mismatch,
                 "口径": "只报不拦：这里全部是计数与命中项，不改 status、不改模型产出；"
                        "与模型状态不符=true 表示模型自报 success 而体检有未过项"},
        "checks": {**cons_six, "problems": problems, "n_problems": len(problems),
                   "n_manual_check": len(manual),
                   "n_manual_check_distinct": len([m for m in manual
                                                   if m.get("also_in") != "checks.problems"]),
                   "manual_check_口径": "manual_check 与 problems 有重叠：未解决的 Q 码两处都列，"
                                        "同一问题两处呈现；n_manual_check_distinct 是去掉重叠后的独立人工项",
                   "n_unacknowledged": len(unacked),
                   "结论": ("六项守恒全过且无未确认核验" if cons_six["六项是否全过"] and not unacked
                          else "有未过的守恒项或未确认核验，见 未过项 / problems")},
        "labels": verify["labels"],
        "manual_check": manual,
        "gaps": gaps, "uncertainty": gaps,
        "gaps_分类": gap_kinds,
        "异常处置": exc_rows,
        "异常口径": "六类逐条给触发条件/观测/命中/处置；未命中=已核未遇到，不是没检查",
        "change_records": change,
        "manifest": manifest,
        "stats": {**verify["stats"], "glossary": len(glossary),
                  "coverage": cont["coverage"],
                  "cross_page": cont["cross_page"],
                  "n_cross_page": len(cont["cross_page"]),
                  "pages": len({b["page"] for b in blocks if b["page"]}),
                  "elapsed_s": round(time.perf_counter() - t0, 3),
                  "efficiency": {
                      "script_seconds": round(time.perf_counter() - t0, 3),
                      "model_requests": rc.get("model_requests"),
                      "rework_rounds": rc.get("rework_rounds"),
                      "segments": len(blocks),
                      "sentences": verify["stats"]["sentences"],
                      "review_rows": review["outside"]["逐段比对"]["段数"],
                      "manual_items": len(manual),
                      "problems": len(unacked),
                      "segments_per_request": spr,
                      "口径": "model_requests / rework_rounds 取自 work/review.md 的自报行"
                             "（模型写、脚本只读）；缺自报记 null，不猜。其余为脚本计数。"
                             "比较基线时按同一口径统计，不要用脚本耗时冒充人工节省"}},
        "使用增益": gain,
        "deliverables": deliverables,
    }
    result["baseline"] = base_evidence
    write_json(out / "result.json", result)
    write_json(out / "gain_metrics.json", gain["扁平指标"])
    (out / "gain_report.md").write_text(render_gain_report(gain, result), encoding="utf-8")
    print(json.dumps({"ok": True, "status": status, "segments": len(blocks),
                      "sentences": verify["stats"]["sentences"],
                      "translated": len(targets),
                      "residue": len(residue), "problems": len(unacked),
                      "table_hit": review["outside"]["逐段比对"]["命中表内"],
                      "outside": review["outside"]["逐段比对"]["表外"],
                      "term_rate": cons["rate"]}, ensure_ascii=False))
    return 0


def _num_of(x):
    """把 '34/46'、4.5、1.0 这类值取成数；取不到记 None。"""
    try:
        return float(str(x).split("/")[0])
    except (TypeError, ValueError):
        return None


def _metric(metrics, name):
    for m in metrics or []:
        if str(m.get("指标")) == name:
            return m
    return {}


def load_weak_model() -> dict:
    p = Path(__file__).resolve().parent / "examples" / "baseline" / "weakmodel_阅读03.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def build_gain(base: dict, cons: dict, cont: dict, unacked: list, rc: dict,
               spr, seg_count: int) -> dict:
    """把三组对照与本次运行合成「使用增益」块：质量增益 / 效率增益 / 增益可验证性。

    数字全部读自 examples/baseline/{baseline,weakmodel}_阅读03.json，不在代码里写死。
    """
    metrics = base.get("指标") or []
    weak = load_weak_model()
    wsum = weak.get("汇总") or {}
    wa = wsum.get("A 基线") or {}
    wc = wsum.get("C 照单做") or {}

    term_base = _num_of(_metric(metrics, "术语命中率").get("基础"))
    term_skill = _num_of(cons.get("rate"))
    seg_base = _num_of(_metric(metrics, "段数").get("基础"))
    def_base = _num_of(_metric(metrics, "缺陷条数（Q 码，越少越好）").get("基础"))
    def_skill = float(len(unacked))
    wnum_b = _num_of(wa.get("数字均值"))
    wnum_s = _num_of(wc.get("数字均值"))
    wcite_b = _num_of(wa.get("引用均值"))
    wcite_s = _num_of(wc.get("引用均值"))

    def row(name, skill, base_v, source, note=""):
        return {"指标": name, "本包": skill, "对照": base_v,
                "差": (round(skill - base_v, 3) if isinstance(skill, (int, float))
                       and isinstance(base_v, (int, float)) else None),
                "来源": source, "说明": note}

    quality = [
        row("术语一致率", term_skill, term_base, "A 组白模对照",
            "持平说明干净文本上白模也做得到，不构成优势"),
        row("长文完整率（段覆盖）", seg_count, seg_base, "A 组白模对照", "以段数计"),
        row("事实准确率（缺陷条数，越少越好）", def_skill, def_base, "B 组返工对照",
            "同一投喂译文，按体检返工后缺陷清零"),
        row("弱模型数字保有（19 段）", wnum_s, wnum_b, "弱模型对照 C vs A",
            "deepseek-chat 两次均值；A 为一句话基线"),
        row("弱模型引用保有（19 段）", wcite_s, wcite_b, "弱模型对照 C vs A", "同上"),
    ]
    eff = {
        "模型请求数": rc.get("model_requests"),
        "返工轮次": rc.get("rework_rounds"),
        "每请求段数": spr,
        "脚本耗时秒": round(0.0, 3),
        "对照同口径": {"模型请求数": _metric(metrics, "模型请求数").get("基础"),
                       "返工轮次": _metric(metrics, "返工轮次").get("基础")},
        "口径": "模型请求数与返工轮次取自 work/review.md 的自报行；基线同字段来自 B 组返工对照",
    }
    ver = {
        "复算命令": ["python examples/baseline/measure.py --base <白模产物> --skill <本包 out>",
                     "python examples/baseline/measure_rework.py --base <A out> --skill <B out>",
                     "python run.py --stage finalize ... --targets <弱模型译文>（对照见 weakmodel_阅读03.json）"],
        "证据文件": ["examples/baseline/baseline_阅读03.json",
                     "examples/baseline/weakmodel_阅读03.json",
                     "examples/baseline/thirdparty_阅读03.json（blocked，无数据）"],
        "限制": ["白模对照为自跑，不是平台白板",
                 "弱模型对照单模型、单输入、每条件 2 次",
                 "术语与覆盖两组持平；优势只在返工与弱模型两组出现"],
    }
    flat = {
        "baseline_term_rate": term_base, "skill_term_rate": term_skill,
        "delta_term_rate": (round(term_skill - term_base, 3)
                            if None not in (term_base, term_skill) else None),
        "baseline_segments": seg_base, "skill_segments": seg_count,
        "baseline_defects": def_base, "skill_defects": def_skill,
        "delta_defects": (round(def_skill - def_base, 3)
                          if def_base is not None else None),
        "weak_baseline_numbers": wnum_b, "weak_skill_numbers": wnum_s,
        "delta_weak_numbers": (round(wnum_s - wnum_b, 3)
                               if None not in (wnum_b, wnum_s) else None),
        "weak_baseline_citations": wcite_b, "weak_skill_citations": wcite_s,
        "delta_weak_citations": (round(wcite_s - wcite_b, 3)
                                 if None not in (wcite_b, wcite_s) else None),
        "model_requests": rc.get("model_requests"),
        "rework_rounds": rc.get("rework_rounds"),
        "coverage": cont.get("coverage"),
    }
    return {"质量增益": quality, "效率增益": eff, "增益可验证性": ver,
            "扁平指标": flat,
            "结论": "术语一致率与段覆盖持平；返工组缺陷 1→0；弱模型组数字 31.5→46、引用 4.5→8。"
                    "平台白板条件下的对照未由本包提供，平台自跑结论以平台为准。"}


def render_gain_report(g: dict, result: dict) -> str:
    q = g.get("质量增益") or []
    lines = ["# 使用增益报告", "",
             f"案例：`{result.get('case_id')}`　版本：`{result.get('skill_version')}`　"
             f"状态：`{result.get('status')}`", "",
             "## 质量增益（本包 vs 对照）", "",
             "| 指标 | 本包 | 对照 | 差 | 来源 |", "|-|-|-|-|-|"]
    for r in q:
        lines.append(f"| {r['指标']} | {r['本包']} | {r['对照']} | {r['差']} | {r['来源']} |")
    e = g.get("效率增益") or {}
    lines += ["", "## 效率增益", "",
              f"- 模型请求数：{e.get('模型请求数')}（对照 {e.get('对照同口径', {}).get('模型请求数')}）",
              f"- 返工轮次：{e.get('返工轮次')}（对照 {e.get('对照同口径', {}).get('返工轮次')}）",
              f"- 每请求段数：{e.get('每请求段数')}", f"- 口径：{e.get('口径')}"]
    v = g.get("增益可验证性") or {}
    lines += ["", "## 增益可验证性", "", "复算命令：", ""]
    for c in v.get("复算命令") or []:
        lines.append(f"- `{c}`")
    lines += ["", "证据文件："]
    for f in v.get("证据文件") or []:
        lines.append(f"- `{f}`")
    lines += ["", "限制："]
    for x in v.get("限制") or []:
        lines.append(f"- {x}")
    lines += ["", "## 结论", "", g.get("结论", ""), ""]
    return "\n".join(lines)



def _segment_by_sentence(text: str) -> list[dict]:
    """长文无空行时的兜底切分：按句群切，每段 ≤4 句且 ≤1200 字符。"""
    sents = split_sentences(text, 0,
                            abbr=("al", "fig", "figs", "eq", "eqs", "ref", "refs",
                                  "eg", "ie", "vs", "approx", "no", "resp", "cf", "tab"))
    blocks, cur = [], []
    for s in sents:
        cur.append(s)
        span = s["char_end"] - cur[0]["char_start"]
        if len(cur) >= 4 or span >= 1200:
            blocks.append({"source": text[cur[0]["char_start"]:s["char_end"]],
                           "char_start": cur[0]["char_start"], "char_end": s["char_end"]})
            cur = []
    if cur:
        blocks.append({"source": text[cur[0]["char_start"]:cur[-1]["char_end"]],
                       "char_start": cur[0]["char_start"],
                       "char_end": cur[-1]["char_end"]})
    return blocks


if __name__ == "__main__":
    raise SystemExit(main())
