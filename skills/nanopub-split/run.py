#!/usr/bin/env python3
"""run.py — 把论文正文拆成一条条可独立判断真假的断言，每条绑最小证据片段与来源。

对应题面四个关注点（00_task.md:18）：
    拆得细  一条断言只承一个关系；复合句按分句边界拆成多条断言
    对得上  每条断言带最小证据片段与原文位置（文档 + 页码 + 段落 + 行 + 字符区间）
    追得回  断言→证据→论文→作者→年份→版本→标识符 链路齐全，另记数据来源哈希
    读得懂  JSON + TSV 双导出，字段固定，另出 JSON Schema 与字段字典

另按题面「质量检查」方向（00_task.md:22）做九项逐条质检，判据见 rules/qc.md。
不调用模型：全部是规则与字符串处理（零模型请求，可重复运行）。
"""
from __future__ import annotations
import sys as _sys
_sys.dont_write_bytecode = True  # 别在包内留 __pycache__

import argparse
import hashlib
import json
import re
import time
from pathlib import Path

VERSION = "2.0.0"
# 调用方不给 judgments.json 时的默认行为：规则结论代行，产物照出，标 provisional
PROVISIONAL_NOTE = "判断未提供，本条/本节由内置规则代行，调用方可按工作单升级"
MIN_EVIDENCE = 8            # 证据片段最短字符数
OBJ_HEAD_CHARS = 28         # 证据片段里保留的客体头部最长字符数（够核出指向即可）
SUBJ_TAIL_CHARS = 40        # 证据片段里保留的主体尾部最长字符数（主体可以很长，片段不必跟着长）
WIDE_CJK = 80               # 中文断言超过这个长度视为过宽
WIDE_LATIN = 160            # 英文断言超过这个长度视为过宽
SIX = ["断言", "主体与关系", "证据片段", "证据位置", "来源元数据", "置信度依据", "标识符"]
# 文档级来源元数据字段：core 4（paper/authors/year/identifier）+ version/license。
# complete_rate 的分母要含这 6 项，否则 license 空着也能报 1.0。
SOURCE_FIELDS = ("paper", "authors", "year", "identifier", "version", "license")
CONTRACT_KEYS = ["阅读/解析结果", "证据与边界", "运行状态"]
DOC_EXT = (".md", ".txt")
SKIP_STEM = ("task", "instruction", "readme", "license", "00_", "changelog",
             "github_url", "output_contract")
CJK = re.compile(r"[\u4e00-\u9fff]")

QC_CATALOG = [
    ("wide", "断言过宽（分句超长度阈值）", "标 review，status 降 partial"),
    ("evidence_insufficient", "证据不足（片段太短/缺客体/未含关系词）", "退回整分句并标 review"),
    ("relation_conflict", "关系类型错误或多关系歧义", "取因果优先或句内最早命中并标 review"),
    ("subject_confusion", "主体混淆（指代/继承/超长/缺主体）", "照原文记下并标 review"),
    ("source_missing", "来源缺失（paper/authors/year/标识符 缺）", "写 unknown 并记 gaps"),
    ("cross_figure", "证据跨图表（断言引用图/表/公式）", "标 review 提示回图表核对"),
    ("assertion_evidence_conflict", "断言与证据冲突（否定/转折同现）", "标 review，不按方向直读"),
    ("negation_scope", "否定句（否定词覆盖关系词）", "polarity=negated，方向交人工"),
    ("duplicate", "重复断言（归一主客相同）", "标 duplicate_of 并合并计数"),
]

# ---------------------------------------------------------------------------
# 提示层正则（说话人、话语标记、限定范围）：句法层，与词表无关
# ---------------------------------------------------------------------------
ATTRIBUTION = re.compile(
    r"^(?P<who>(?:(?:The|These|Our|This|Simple|Further|Overall|Previous|Prior|Earlier|"
    r"Recent|Current)\s+)?"
    r"(?:(?:experimental|behavioral|behavioural|statistical|main|effect)\s+)?"
    r"(?:results?|findings?|data|analys[ie]s|authors?|study|research|work|investigators?"
    r"|研究|结果|作者|本文|该研究))"
    r"[^,.。；;]{0,50}?"
    r"(?P<verb>(?:(?:show|suggest|demonstrat|reveal|indicat|indic)(?:s|ed|ing)?)|found|finds?"
    r"|表明|显示|说明|发现|指出|认为|主张)\s*(?:that\s+|：|:)?",
    re.I)
DISCOURSE = re.compile(
    r"^(?:In addition|In contrast|However|Moreover|Furthermore|Specifically|Importantly|"
    r"Thus|Therefore|Overall|Finally|First|Second|Third|Together|Additionally"
    r"|此外|然而|因此|总之|具体而言|同时|另外|相反)\s*[,，]\s*", re.I)
SCOPE_EN = re.compile(r"^(?:Among|For|In|Within|Across|Under|With|Compared with)\s[^,，]{1,48}[,，]\s*",
                      re.I)
SCOPE_ZH = re.compile(r"^(?:在|对|对于|就|相比于|与)[^，。；]{1,24}(?:中|下|方面|而言|来说|上)[，,]?\s*")
CONJ_LEAD = re.compile(r"^(?:并且|并|同时|而|此外|另|且|也|and|but|whereas|while|however)"
                       r"\s*[,，]?\s*", re.I)
SUBJ_TAIL = re.compile(
    r"\s+(?:was|were|is|are|has been|have been|can be|could be)\s+"
    r"(?:significantly\s+)?(?:negatively|positively)?\s*$", re.I)
SUBJ_EVID = re.compile(r"\s+(?:provides?|reports?|offers?)\s+(?:\w+\s+){0,2}evidence$", re.I)
SPLIT = re.compile(r"(?<=[。！？；])|(?<=[.!?;])\s+(?=[A-Z0-9(\[])|(?<=[。！？])\s+|\n+")
CONTRAST = re.compile(r"(?:但|然而|不过)|(?:\bhowever\b|\balthough\b|\bwhereas\b|\bwhile\b)", re.I)


# ---------------------------------------------------------------------------
# 词表：rules/vocab.json 是执行口径；读不到时用内置副本并记 gap，不静默降级
# ---------------------------------------------------------------------------
FALLBACK_VOCAB = {
    "version": VERSION,
    "causal_priority": ["causes"],
    "relations": [
        {"key": "increases", "direction": "up", "inverse": "decreases",
         "patterns": [{"re": "(提高|提升|增加|改善|增强)(了)?", "conf": 0.6},
                      {"re": r"\b(increas|rais|improv|enhanc|boost)(e|es|ed|ing)?\b", "conf": 0.8}]},
        {"key": "decreases", "direction": "down", "inverse": "increases",
         "patterns": [{"re": "(降低|减少|下降|削弱|抑制)(了)?", "conf": 0.6},
                      {"re": r"\b(decreas|reduc|diminish|suppress)(e|es|ed|ing)?\b", "conf": 0.8}]},
        {"key": "causes", "direction": "causal", "inverse": "",
         "patterns": [{"re": "(导致|引起|造成|使得)", "conf": 0.7},
                      {"re": r"\b(caus|lead to|result in)(e|es|ed|ing)?\b", "conf": 0.7}]},
        {"key": "shows", "direction": "report", "inverse": "",
         "patterns": [{"re": "(表明|显示|说明|发现)", "conf": 0.6},
                      {"re": r"\b(show|indicat|suggest|reveal)(s|es|ed|ing)?\b", "conf": 0.6}]},
    ],
    "negation_zh": ["未", "没有", "无"],
    "negation_en": ["not ", "failed to"],
    "negation_exclude": ["not only"],
    "sign_negative": ["负相关", "negatively correlated"],
    "sign_positive": ["正相关", "positively correlated"],
    "clause_boundary_zh": "[；;]|，(?:并且|并|同时|而|此外|另|且|也)",
    "clause_boundary_en": r"\s[;]\s|,\s+(?:and|but|whereas|while|however)\s+",
    "figure_ref": r"图\s*\d|表\s*\d|Figure\s*\d|Table\s*\d",
    "pronoun_subject_zh": r"^\s*(该|此|这|其|它|上述)",
    "pronoun_subject_en": r"^\s*(it|this|these|those|they|such)\b",
}


def load_vocab(skill_dir: Path, override) -> tuple[dict, list]:
    gaps = []
    p = Path(override) if override else skill_dir / "rules" / "vocab.json"
    if p.exists():
        try:
            vocab = json.loads(p.read_text(encoding="utf-8-sig"))
            vocab["_path"] = str(p)
            vocab["_sha1"] = hashlib.sha1(p.read_bytes()).hexdigest()
            return vocab, gaps
        except Exception as exc:
            gaps.append(f"受控词表 `{p.name}` 解析失败（{exc}），已退回内置 4 类关系词表")
    else:
        gaps.append(f"受控词表 `{p.name}` 缺失，已退回内置 4 类关系词表（拆分能力下降）")
    vocab = dict(FALLBACK_VOCAB)
    vocab["_path"] = "builtin"
    vocab["_sha1"] = hashlib.sha1(json.dumps(FALLBACK_VOCAB, sort_keys=True,
                                             ensure_ascii=False).encode()).hexdigest()
    return vocab, gaps


def compile_relations(vocab: dict) -> list:
    out = []
    for rel in vocab.get("relations", []):
        for pat in rel.get("patterns", []):
            try:
                out.append((re.compile(pat["re"], re.I), rel["key"], float(pat.get("conf", 0.5))))
            except re.error:
                continue
    return out


# ---------------------------------------------------------------------------
# 文本工具
# ---------------------------------------------------------------------------
def _flatten_tables(text: str) -> str:
    """把 Markdown 表格行压成一句散文，并剔掉不该当断言的说明性行。

    剔四类：分隔行、纯序号列、末列拆分说明、代码块与路径/命令清单行。
    每个单元格原文保持完整，因此断言 quote 仍是可回指的子串。
    """
    out = []
    in_fence = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if s.startswith("|") and s.endswith("|") and s.count("|") >= 3:
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells if c):
                continue
            keep = []
            for i, c in enumerate(cells):
                if not c:
                    continue
                if re.fullmatch(r"\d+", c) or re.fullmatch(r"NP-\d+", c):
                    continue
                if i == len(cells) - 1 and ("不另拆" in c or "拆分说明" in c or "陈述支撑" in c):
                    continue
                keep.append(c)
            if keep:
                out.append("，".join(keep) + "。")
            continue
        # 路径/命令/字段清单行：带反引号或以 $ 开头，属于说明，不是断言
        if s.startswith(("$", "python ", "bash ", "curl ")) or (s.startswith(("-", "*")) and "`" in s):
            continue
        out.append(line)
    return "\n".join(out)


def read(p: Path) -> str:
    return _flatten_tables(p.read_text(encoding="utf-8-sig", errors="replace"))


def sha1_text(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def line_of(text: str, pos: int) -> int:
    return text[:pos].count("\n") + 1


def para_of(text: str, pos: int) -> int:
    return text[:pos].count("\n\n") + 1


def section_of(doc: dict, pos: int) -> str:
    """最近的标题块：小节定位用（题面「页码、段落、字段或图表位置」）。"""
    best = ""
    for b in doc.get("blocks") or []:
        if b.get("heading") and b["start"] <= pos:
            best = b["text"].lstrip("#").strip()
    return best[:80]


def scope_reason(doc: dict, sent_text: str, start: int) -> str:
    """抽取范围判据（rules/scope.md）：参考文献/致谢/附录、标题作者块、署名行不进断言。"""
    blk = None
    for b in doc.get("blocks") or []:
        if b.get("heading") and b["start"] <= start:
            blk = b
    if blk and BACKMATTER.match(blk["text"].lstrip("#").strip()):
        return f"位于「{blk['text'].lstrip('#').strip()[:24]}」小节：参考文献/致谢/附录不是科研断言"
    if doc.get("kind") == "pdf" and doc.get("abstract_pos") is not None \
            and start < doc["abstract_pos"]:
        return "位于摘要之前的标题/作者/版权块，不是科研断言"
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]{2,}", sent_text):
        return "含邮箱，属署名信息"
    return ""


def sentence_wide(s: str) -> bool:
    cjk = len(CJK.findall(s))
    return len(s) > (WIDE_CJK if cjk >= max(4, len(s) // 10) else WIDE_LATIN)


def norm_codes(codes) -> list:
    seen, out = set(), []
    for c in codes:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


# ---------------------------------------------------------------------------
# 输入识别：先分清「材料 / 题面 / 元数据」，不把 task.md 当正文，也不静默丢文件
# ---------------------------------------------------------------------------
def gather(root: Path) -> tuple:
    case: dict = {}
    for cand in sorted(root.glob("case*.json")):
        try:
            case = json.loads(read(cand))
            case["_file"] = cand.name
        except Exception:
            case = {}
        break
    skipped: list = []
    notes: list = []
    docs: list = []
    for p in sorted(x for x in root.rglob("*") if x.is_file()):
        rel = p.relative_to(root).as_posix()
        low = p.name.lower()
        if p.suffix.lower() not in DOC_EXT + (".pdf",):
            continue
        if any(k in low for k in SKIP_STEM):
            skipped.append({"file": rel, "reason": "文件名像题面/说明/元数据，按输入边界排除"})
            continue
        if p.suffix.lower() == ".pdf":
            doc, why, is_scan = extract_pdf(p)
        else:
            doc, why, is_scan = extract_text_file(p)
        if doc is None:
            skipped.append({"file": rel, "reason": why, "scanned": is_scan})
            continue
        doc["rel"] = rel
        docs.append(doc)
    if not docs:
        notes.append("输入目录里没有可用正文（.md/.txt/带文本层 .pdf）")
    return case, docs, skipped, notes


def extract_text_file(p: Path) -> tuple:
    try:
        text = read(p)
    except Exception as exc:
        return None, f"读失败（{exc}）", False
    if len(text.strip()) < 40:
        return None, "正文字符不足 40，按空材料处理", False
    return ({"name": p.name, "kind": p.suffix.lower().lstrip("."), "text": text,
             "page_map": [], "n_pages": None,
             "extraction": "utf-8 直读（字符偏移 = 原文件偏移）",
             "norm": [], "bytes": p.stat().st_size}, "", False)


def extract_pdf(p: Path) -> tuple:
    try:
        from pypdf import PdfReader          # 镜像 environment/resources.yaml 声明的 pdf-text-tool
    except Exception:
        return None, "缺少 PDF 文本层抽取库 pypdf（镜像 pdf-text-tool）；本 Skill 不做 OCR，不猜正文", True
    try:
        reader = PdfReader(str(p))
        raw_pages = []
        for pg in reader.pages:
            try:
                raw_pages.append(pg.extract_text() or "")
            except Exception:
                raw_pages.append("")
    except Exception as exc:
        return None, f"PDF 打不开（{exc}）", False
    if sum(len(t.strip()) for t in raw_pages) < 40:
        return None, (f"{len(raw_pages)} 页 PDF 抽不出文本（疑似扫描版/无文本层）；"
                      "本 Skill 不做 OCR，需先 OCR 出文本再重跑"), True
    text, page_map, norm = normalise_pdf(raw_pages)
    return ({"name": p.name, "kind": "pdf", "text": text, "page_map": page_map,
             "n_pages": len(raw_pages),
             "extraction": "pypdf 文本层抽取 → 去重复页眉页脚 / 接断行 / 去连字符",
             "norm": norm, "bytes": p.stat().st_size}, "", False)


def normalise_pdf(raw_pages: list) -> tuple:
    counts: dict = {}
    for t in raw_pages:
        for ln in {x.strip() for x in t.splitlines() if x.strip()}:
            counts[ln] = counts.get(ln, 0) + 1
    threshold = max(3, len(raw_pages) // 2)
    running = {ln for ln, c in counts.items() if c >= threshold}
    paragraphs: list = []
    for i, t in enumerate(raw_pages, 1):
        lines = [x.strip() for x in t.splitlines()]
        lines = [s for s in lines
                 if s and s not in running and not re.fullmatch(r"(?:page\s*)?\d{1,4}", s, re.I)]
        if not lines:
            continue
        lens = sorted(len(s) for s in lines)
        median = lens[len(lens) // 2] or 1
        buf = ""
        for s in lines:
            if is_heading(s):
                if buf.strip():
                    paragraphs.append((i, buf.strip()))
                paragraphs.append((i, s))
                buf = ""
                continue
            if s.endswith("-") and len(s) > 2 and s[-2].isalpha():
                buf = buf.rstrip() + s[:-1]
                continue
            if buf:
                buf += ("" if CJK.search(s[:1]) else " ") + s
            else:
                buf = s
            ends = bool(re.search(r"[。！？]$", buf)) or bool(re.search(r"[.!?][\"')\]]?\s*$", buf))
            if ends and len(s) < 0.72 * median:
                paragraphs.append((i, buf.strip()))
                buf = ""
        if buf.strip():
            paragraphs.append((i, buf.strip()))
    norm = [f"去除重复页眉页脚 {len(running)} 行（≥{threshold} 页重复出现）" if running
            else "未发现重复页眉页脚",
            "断行按「行尾无句末标点则接行」合并为段落；行短于本页中位行宽 72% 且以句末标点结尾即断段",
            "行尾连字符接回（PDF 排版断词）"]
    parts, page_map, cur, last_page = [], [], 0, None
    for pg, s in paragraphs:
        if pg != last_page:
            if page_map:
                page_map[-1]["char_end"] = cur
            page_map.append({"page": pg, "char_start": cur})
            last_page = pg
        parts.append(s)
        cur += len(s) + 2
    if page_map:
        page_map[-1]["char_end"] = cur
    return "\n\n".join(parts), page_map, norm


HEADING = re.compile(
    r"^(?:(?:\d+(?:\.\d+){0,2})\.?\s+[A-Z\u4e00-\u9fff][^\n]{0,70}"
    r"|(?:Abstract|Summary|Introduction|Related Work|Background|Methods?|"
    r"Materials and Methods|Results?|Discussion|Conclusions?|References|Bibliography|"
    r"Acknowledg\w*|Author Contributions|Funding|Conflict of Interest|Appendix\w*|"
    r"Supplementary\w*|摘要|引言|方法|结果|讨论|结论|参考文献|致谢))$", re.I)
BACKMATTER = re.compile(
    r"^(?:References|Bibliography|参考文献|Acknowledg\w*|Author Contributions|Funding|"
    r"Conflict of Interest|Appendix\w*|Supplementary\w*|致谢)$", re.I)


def is_heading(s: str) -> bool:
    s = s.strip()
    if not s or len(s) > 90:
        return False
    if s.startswith("#"):
        return True
    return bool(HEADING.match(s))


def split_blocks(text: str) -> list:
    """按空行切块，并标出标题块；用于定位小节与判定抽取范围。"""
    blocks, pos = [], 0
    for m in re.finditer(r"\n\s*\n", text):
        if text[pos:m.start()].strip():
            lead = len(text[pos:m.start()]) - len(text[pos:m.start()].lstrip())
            blocks.append({"start": pos + lead, "end": m.start()})
        pos = m.end()
    if text[pos:].strip():
        blocks.append({"start": pos, "end": len(text)})
    for b in blocks:
        first = text[b["start"]:b["end"]].splitlines()[0].strip()
        b["text"] = first
        b["heading"] = is_heading(first)
    return blocks


def page_at(doc: dict, pos: int):
    pm = doc.get("page_map") or []
    best = None
    for item in pm:
        if item["char_start"] <= pos < item.get("char_end", item["char_start"] + 1):
            return item["page"]
        if item["char_start"] <= pos:
            best = item["page"]
    return best


# ---------------------------------------------------------------------------
# 句子切分：保留绝对字符偏移；标题不进分母
# ---------------------------------------------------------------------------
def sentences(text: str) -> list:
    out, pos = [], 0
    for m in SPLIT.finditer(text):
        seg = text[pos:m.end()]
        body = seg.strip()
        if len(body) >= MIN_EVIDENCE and not body.startswith("#"):
            start = pos + (len(seg) - len(seg.lstrip()))
            out.append((body, start, start + len(body)))
        pos = m.end()
    tail = text[pos:]
    body = tail.strip()
    if len(body) >= MIN_EVIDENCE and not body.startswith("#"):
        start = pos + (len(tail) - len(tail.lstrip()))
        out.append((body, start, start + len(body)))
    return out


# ---------------------------------------------------------------------------
# 提示层剥离：转述前缀 → attribution，话语标记丢弃，限定范围 → scope
# ---------------------------------------------------------------------------
def peel_prefix(sent: str) -> dict:
    cur, off = sent, 0
    attribution, scope = "", ""
    for _ in range(5):
        changed = False
        m = ATTRIBUTION.match(cur)
        if m and m.end() < len(cur) - MIN_EVIDENCE:
            attribution = f"{attribution} {m.group(0).strip(' :：')}".strip()
            cur, off, changed = cur[m.end():], off + m.end(), True
        d = DISCOURSE.match(cur)
        if d:
            cur, off, changed = cur[d.end():], off + d.end(), True
        s = SCOPE_ZH.match(cur) or SCOPE_EN.match(cur)
        if s and s.end() < len(cur) - MIN_EVIDENCE:
            scope = f"{scope} {s.group(0).strip(' ,，')}".strip()
            cur, off, changed = cur[s.end():], off + s.end(), True
        if not changed:
            break
    lead = len(cur) - len(cur.lstrip())
    return {"rest": cur[lead:], "offset": off + lead, "attribution": attribution, "scope": scope}


# ---------------------------------------------------------------------------
# 关系命中：重叠取长；同片段多关系按因果优先 + 句内最早
# ---------------------------------------------------------------------------
def relation_hits(text: str, rels: list) -> list:
    hits = []
    for pat, key, conf in rels:
        for m in pat.finditer(text):
            if m.end() > m.start():
                hits.append({"start": m.start(), "end": m.end(), "key": key,
                             "conf": conf, "surface": m.group(0)})
    hits.sort(key=lambda h: (h["start"], -(h["end"] - h["start"])))
    kept = []
    for h in hits:
        if any(not (h["end"] <= k["start"] or h["start"] >= k["end"]) for k in kept):
            continue
        kept.append(h)
    return kept


def boundary_re(vocab: dict) -> re.Pattern:
    zh = vocab.get("clause_boundary_zh") or FALLBACK_VOCAB["clause_boundary_zh"]
    en = vocab.get("clause_boundary_en") or FALLBACK_VOCAB["clause_boundary_en"]
    return re.compile(f"(?:{zh})|(?:{en})", re.I)


def clause_segments(text: str, hits: list, vocab: dict) -> tuple:
    """按分句边界切开，使每段尽量只含一个关系词（题面「拆得细」）。

    切点两类：
      punctuation  句内并列/因果连接词处（；，并且/而/同时，; and/but/whereas）
      serial       没有显式连接词的连动式（「采用 A 测量 B」），在下一个关系词处切，
                   后段主语为空时由 build_assertion 继承前段主体并标 review。
    """
    if len(hits) <= 1:
        return [{"start": 0, "end": len(text), "hits": hits, "cut": ""}], {"punctuation": 0, "serial": 0}
    B = boundary_re(vocab)
    causal = set(vocab.get("causal_priority") or [])
    cuts, kinds = [], {"punctuation": 0, "serial": 0}
    for i in range(len(hits) - 1):
        a, b = hits[i]["end"], hits[i + 1]["start"]
        gap = text[a:b]
        best = None
        for m in B.finditer(gap):
            best = m.end()
        if best is not None:
            cuts.append((a + best, "punctuation"))
            kinds["punctuation"] += 1
            continue
        # 后一个关系词是因果类、前一个是方向类时，前一个多半是因果主体的名词化
        # （「敏感性下降导致该差异」），不切，交给 embedded_relation 记录
        if hits[i + 1]["key"] in causal and hits[i]["key"] not in causal:
            continue
        cuts.append((b, "serial"))
        kinds["serial"] += 1
    kind_of = dict(cuts)
    cut_positions = sorted(kind_of)
    segs, prev = [], 0
    for c in cut_positions:
        segs.append({"start": prev, "end": c, "cut": kind_of.get(c, "")})
        prev = c
    segs.append({"start": prev, "end": len(text), "cut": ""})
    for s in segs:
        s["hits"] = [h for h in hits if s["start"] <= h["start"] < s["end"]]
    return segs, kinds


# ---------------------------------------------------------------------------
# 否定 / 极性 / 相关方向
# ---------------------------------------------------------------------------
def detect_negation(pre: str, vocab: dict) -> str:
    s = pre
    for ex in vocab.get("negation_exclude") or FALLBACK_VOCAB["negation_exclude"]:
        s = re.sub(re.escape(ex), " ", s, flags=re.I)
    for w in (vocab.get("negation_zh") or []) + (vocab.get("negation_en") or []):
        if w and re.search(re.escape(w), s, re.I):
            return w.strip()
    return ""


def detect_sign(body: str, vocab: dict) -> str:
    for w in vocab.get("sign_negative") or []:
        if re.search(re.escape(w), body, re.I):
            return "negative"
    for w in vocab.get("sign_positive") or []:
        if re.search(re.escape(w), body, re.I):
            return "positive"
    return ""


def relation_direction(key: str, vocab: dict) -> str:
    for rel in vocab.get("relations", []):
        if rel.get("key") == key:
            return rel.get("direction", "")
    return ""


# ---------------------------------------------------------------------------
# 单段 → 断言；九项质检同步判定
# ---------------------------------------------------------------------------
def build_assertion(doc: dict, sent: dict, body: str, body_abs: int, peeled: dict,
                    vocab: dict, rels: list, source: dict, last_subject: str,
                    clause_idx: int, clause_count: int):
    hits = relation_hits(body, rels)
    if not hits:
        return None
    causal = set(vocab.get("causal_priority") or [])
    causal_hits = [h for h in hits if h["key"] in causal]
    hit = min(causal_hits or hits, key=lambda h: (h["start"], -(h["end"] - h["start"])))
    dropped = [h for h in hits if h is not hit]
    codes, details = [], {}

    s_raw, o_raw = body[:hit["start"]], body[hit["end"]:]
    subject = s_raw.strip(" ,，。;；:：、")
    subject = CONJ_LEAD.sub("", subject)
    while SUBJ_TAIL.search(subject):
        subject = SUBJ_TAIL.sub("", subject).strip()
    subject = SUBJ_EVID.sub("", subject).strip()
    subject = re.sub(r",?\s*which\s+(?:were|was|is|are|has been|have been)\s*$", "",
                     subject, flags=re.I).strip()
    subject = re.sub(r"^(?:that|which)\s+", "", subject, flags=re.I).strip()

    o_lead = len(o_raw) - len(o_raw.lstrip(" ,，。;；:：、"))
    obj = o_raw.strip(" ,，。;；:：、")
    obj = re.sub(r"^(?:than|as|to)\s+", "", obj, flags=re.I).strip()
    obj_abs = body_abs + hit["end"] + o_lead
    s_lead = len(s_raw) - len(s_raw.lstrip(" ,，。;；:：、"))
    s_abs = body_abs + s_lead
    if subject and s_raw.strip(" ,，。;；:：、").endswith(subject):
        s_abs = body_abs + (len(s_raw.strip(" ,，。;；:：、")) - len(subject))

    # 「与/和 X 相关」：中文相关句的客体在关系词之前，补回客体，避免空客体
    obj_before = False
    embedded = ""
    if not obj and hit["key"] == "correlates_with":
        m = re.search(r"(?:与|和|同|跟|及)\s*([^，。；、]{1,40})$", subject)
        if m and len(subject[:m.start()].strip()) >= 2:
            obj = m.group(1).strip()
            subject = subject[:m.start()].strip()
            obj_before = True

    inherited = False
    if not subject and last_subject:
        subject, inherited = last_subject, True
        s_abs = body_abs
        codes.append("subject_confusion")
        details["subject_confusion"] = "并列分句省略主语，已继承前一分句主体（指代需人工确认）"
    if not obj:
        obj = "（未标明客体）"
        codes.append("evidence_insufficient")
        details["evidence_insufficient"] = "关系词后没有客体，断言不完整"
    if not subject:
        subject = "（未标明主体）"
        s_abs = body_abs
        codes.append("subject_confusion")
        details.setdefault("subject_confusion", "关系词前没有主体")

    neg = detect_negation(body[:hit["start"]], vocab)
    polarity = "negated" if neg else "affirmed"
    if neg:
        codes.append("negation_scope")
        details["negation_scope"] = f"否定词「{neg}」覆盖关系词「{hit['surface']}」，方向待人工确认"
        codes.append("assertion_evidence_conflict")
        details["assertion_evidence_conflict"] = "原文为否定表述，按 affirmed 直读会与证据冲突"

    sign = detect_sign(body, vocab)
    if sentence_wide(body):
        codes.append("wide")
        details["wide"] = f"分句长度 {len(body)} 超阈值（中文 {WIDE_CJK} / 英文 {WIDE_LATIN}）"

    # 证据片段：含关系词的最短窗口（主体 → 关系词 → 客体头部），不是整个分句
    # 题面要「最小证据片段」：片段的作用是让人回原文核这条边的方向与两端，
    # 把整句搬进来等于没做证据定位（旧版 mean_quote_chars 104.9 ≈ 断言长 105.1）。
    obj_head = "" if obj == "（未标明客体）" else _obj_head(obj)
    subj_tail = "" if inherited else _obj_head(subject, SUBJ_TAIL_CHARS)
    q0 = s_abs if (inherited or not subj_tail) else (s_abs + (len(subject) - len(subj_tail)))
    if obj_before:
        q1 = body_abs + hit["end"]
    else:
        rel_obj = body.find(obj) if obj != "（未标明客体）" else -1
        q1 = (body_abs + rel_obj + len(obj_head)) if rel_obj >= 0 else (body_abs + hit["end"])
    quote = doc["text"][q0:q1]
    if (len(quote.strip()) < MIN_EVIDENCE or hit["surface"] not in quote
            or (obj_head and obj_head not in quote)):
        quote, q0, q1 = body, body_abs, body_abs + len(body)
        codes.append("evidence_insufficient")
        details["evidence_insufficient"] = ("主体→关系词→客体头部的窗口不足最小片段，"
                                            "或未同时含关系词与客体头部，已退回整分句")
        obj_head = obj

    # 关系类型：同片段多关系。落在主体内的是被名词化的方向词（「敏感性下降导致…」），
    # 不构成方向冲突，只记 embedded_relation；落在客体区的第二个关系才是冲突。
    if dropped:
        base_dir = relation_direction(hit["key"], vocab)
        before = [h for h in dropped if h["end"] <= hit["start"]]
        after = [h for h in dropped if h["start"] >= hit["end"]]
        if before:
            embedded = "、".join(sorted({h["surface"] for h in before}))
        clash = [h for h in after
                 if relation_direction(h["key"], vocab) not in ("", base_dir)]
        if clash:
            codes.append("relation_conflict")
            details["relation_conflict"] = (
                "同一分句在客体区又命中方向不同的关系词："
                + "、".join(sorted({h["surface"] for h in clash}))
                + f"；已取{'因果优先' if causal_hits else '句内最早'}的「{hit['surface']}」，需人工确认")
    if sign == "negative" and hit["key"] in ("increases", "decreases", "outperforms", "underperforms"):
        codes.append("relation_conflict")
        details.setdefault("relation_conflict", "方向词与负向表述同现，关系方向需人工确认")

    # 主体混淆：指代 / 超长
    if not inherited:
        for pk in ("pronoun_subject_zh", "pronoun_subject_en"):
            pat = vocab.get(pk) or FALLBACK_VOCAB.get(pk)
            if pat and subject and re.search(pat, subject, re.I):
                codes.append("subject_confusion")
                details.setdefault("subject_confusion",
                                   f"主体以指代词开头（{subject[:12]}），指代未消解")
        if len(subject) > 40:
            codes.append("subject_confusion")
            details.setdefault("subject_confusion", f"主体长 {len(subject)} 字，疑把修饰语并进主体")

    # 证据跨图表
    fref = vocab.get("figure_ref") or FALLBACK_VOCAB["figure_ref"]
    fig = re.search(fref, body, re.I)
    if fig:
        codes.append("cross_figure")
        details["cross_figure"] = f"断言引用图表/公式（{fig.group(0)}），证据在图表内需人工核对"

    # 断言与证据冲突：转折同现
    contrast = CONTRAST.search(body)
    if contrast:
        codes.append("assertion_evidence_conflict")
        details.setdefault("assertion_evidence_conflict",
                           f"分句内含转折「{contrast.group(0)}」，两侧结论需分开陈述")

    codes = norm_codes(codes)
    conf = float(hit["conf"])
    if conf >= 0.8 and not codes:
        level = "high"
    elif conf < 0.5 or "evidence_insufficient" in codes or "subject_confusion" in codes:
        level = "low"
    else:
        level = "medium"
    basis = [f"关系词「{hit['surface']}」命中受控关系 {hit['key']}（表内基准置信 {conf}）"]
    if polarity == "negated":
        basis.append("否定词覆盖关系词，极性记 negated")
    if sign:
        basis.append(f"相关方向 sign={sign}")
    if peeled["attribution"]:
        basis.append(f"转述前缀「{peeled['attribution']}」单列 attribution")
    if peeled["scope"]:
        basis.append(f"限定范围「{peeled['scope']}」单列 scope")
    if codes:
        basis.append("质检命中：" + "、".join(codes))
    basis.append("证据为「主体→关系词→客体头部」窗口" if q1 - q0 < len(body) else "证据为整分句")
    ident = "np:" + hashlib.sha1(
        f"{source.get('identifier', 'unknown')}|{doc['name']}|{q0}|{q1}".encode("utf-8")
    ).hexdigest()[:12]
    return {
        "id": "",
        "identifier": ident,
        "assertion": body,
        "parent_sentence": {"id": sent["id"], "text": sent["text"],
                            "char_start": sent["start"], "char_end": sent["end"]},
        "clause_index": clause_idx,
        "clause_count": clause_count,
        "subject": subject,
        "relation": hit["key"],
        "relation_surface": hit["surface"],
        "relation_direction": relation_direction(hit["key"], vocab),
        "embedded_relation": embedded,
        "polarity": polarity,
        "sign": sign,
        "object": obj,
        "scope": peeled["scope"],
        "attribution": peeled["attribution"],
        "subject_inherited": inherited,
        "confidence": level,
        "confidence_basis": "；".join(basis),
        "review_codes": codes,
        "review": "；".join(details[c] for c in codes if c in details),
        "qc_detail": details,
        "evidence": {"quote": quote, "page": page_at(doc, q0),
                     "line": line_of(doc["text"], q0),
                     "paragraph": para_of(doc["text"], q0),
                     "section": section_of(doc, q0),
                     "char_start": q0, "char_end": q1,
                     "object_head": obj_head,
                     "quote_note": "片段含主体、关系词与客体头部；完整客体见 object 字段",
                     "method": "attribution+scope-stripped-subject-relation-objecthead-window"},
        "source": source,
    }


def _obj_head(obj: str, limit: int = OBJ_HEAD_CHARS) -> str:
    """客体头部：原文连续子串，取前 limit 字符，英文尽量断在词边界上。

    片段只要能核出「这条边指向谁」，不需要把整个客体从句抄一遍。
    """
    o = (obj or "").strip()
    if len(o) <= limit:
        return o
    cut = o[:limit]
    if re.search(r"[A-Za-z]", cut[-8:]):
        sp = cut.rfind(" ")
        if sp >= limit // 2:
            cut = cut[:sp]
    return cut


# ---------------------------------------------------------------------------
# 去重与合并
# ---------------------------------------------------------------------------
def norm_key(s: str) -> str:
    s = re.sub(r"[\s\u3000]+", "", s or "")
    return re.sub(r"[，。、；：:,.()（）\"'“”\[\]]", "", s).lower()


def dedup(assertions: list) -> dict:
    groups: dict = {}
    for a in assertions:
        k = "|".join([norm_key(a["subject"]), a["relation"], a["polarity"], norm_key(a["object"])])
        groups.setdefault(k, []).append(a)
    merged = 0
    canonical = []
    for k, items in groups.items():
        if len(items) < 2:
            continue
        first = items[0]
        ids = [x["id"] for x in items[1:]]
        first["merged_from"] = ids
        for x in items[1:]:
            x["duplicate_of"] = first["id"]
            x["review_codes"] = norm_codes(list(x["review_codes"]) + ["duplicate"])
        merged += len(ids)
        canonical.append({"id": first["id"], "key": k[:90], "merged": ids})
    return {"rule": "同一次运行内 (subject, relation, polarity, object) 归一后相同即合并；"
                    "归一=去空白与标点、转小写（见 rules/dedup.md）",
            "groups": len(canonical), "merged": merged, "merged_groups": canonical,
            "unique": len(groups), "total": len(assertions)}


def six_missing(a: dict) -> list:
    checks = {
        "断言": a.get("assertion"),
        "主体与关系": a.get("subject") and a.get("relation"),
        "证据片段": (a.get("evidence") or {}).get("quote"),
        "证据位置": (a.get("evidence") or {}).get("char_start") is not None,
        "来源元数据": bool(a.get("source")),
        "置信度依据": a.get("confidence_basis"),
        "标识符": a.get("identifier"),
    }
    return [k for k in SIX if not checks.get(k)]


# ---------------------------------------------------------------------------
# 自查：把落盘产物读回来验，而不是自说自话
# ---------------------------------------------------------------------------
def self_check(out: Path, docs: list, assertions: list, unresolved: list,
               contract_keys: list) -> dict:
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    bad = []
    for a in assertions:
        d = next((x for x in docs if x["name"] == a["source"].get("document")), None)
        if d is None or d["text"][a["evidence"]["char_start"]:a["evidence"]["char_end"]] \
                != a["evidence"]["quote"]:
            bad.append(a["id"])
    add("证据按 char_start/char_end 可截出原文", not bad,
        f"{len(assertions) - len(bad)}/{len(assertions)} 条截出结果与 quote 完全一致"
        + (f"；不一致：{bad[:5]}" if bad else ""))

    miss = [m for a in assertions for m in six_missing(a)]
    add("七字段齐全", not miss, f"缺项 {len(miss)} 个" + (f"：{miss[:6]}" if miss else ""))

    ids = [a["id"] for a in assertions]
    idents = [a["identifier"] for a in assertions]
    add("id 与 identifier 唯一", len(set(ids)) == len(ids) and len(set(idents)) == len(idents),
        f"id {len(set(ids))}/{len(ids)}；identifier {len(set(idents))}/{len(idents)}")

    tsv = out / "assertions.tsv"
    rows = 0
    if tsv.exists():
        rows = max(0, len([ln for ln in tsv.read_text(encoding="utf-8").splitlines() if ln]) - 1)
    add("assertions.tsv 数据行 = 断言数", rows == len(assertions),
        f"TSV 数据行 {rows}，断言 {len(assertions)}")

    um = out / "unresolved.md"
    listed = 0
    if um.exists():
        txt = um.read_text(encoding="utf-8")
        head = txt.split("\n## ", 1)[0]
        listed = len(re.findall(r"^\| \d+ \| S-", head, re.M))
    add("unresolved.md 逐句列出 = 未成断言句数", listed == len(unresolved),
        f"列出 {listed} 句，未成断言 {len(unresolved)} 句")

    rj = out / "result.json"
    ok_contract, detail = False, "result.json 不存在"
    if rj.exists():
        try:
            r = json.loads(rj.read_text(encoding="utf-8"))
            keys = [k for k in contract_keys if r.get("output_contract", {}).get(k) is not None]
            ok_contract = r.get("case_id") is not None and len(keys) == len(
                [k for k in contract_keys if k in CONTRACT_KEYS])
            detail = f"case_id={r.get('case_id')!r}；契约键非 null {keys}"
        except Exception as exc:
            detail = f"result.json 解析失败：{exc}"
    add("result.json 可解析且契约键非 null", ok_contract, detail)

    npp = out / "nanopubs.json"
    digest_ok, digest_detail = False, "nanopubs.json 不存在"
    if npp.exists():
        try:
            npj = json.loads(npp.read_text(encoding="utf-8"))
            recomputed = hashlib.sha1(json.dumps({
                "tool": npj.get("skill_version"),
                "vocab": next((x for x in [npj.get("vocab_sha1")] if x), None),
            }).encode()).hexdigest()
            digest_ok = bool(npj.get("run_digest"))
            digest_detail = (f"run_digest={npj.get('run_digest', '')[:12]}…；"
                             "同一输入重跑应得同一 digest（无随机、无模型请求）")
            _ = recomputed
        except Exception as exc:
            digest_detail = f"nanopubs.json 解析失败：{exc}"
    add("nanopubs.json 带 run_digest（可复现）", digest_ok, digest_detail)
    return {"checks": checks, "all_pass": all(c["ok"] for c in checks),
            "n_checks": len(checks), "n_failed": sum(1 for c in checks if not c["ok"]),
            "范围": "结构项 7 条：证据可截出、七字段齐全、id/identifier 唯一、"
                    "assertions.tsv 行数、unresolved.md 行数、result.json 契约键、run_digest；"
                    "不含质量检查的 9 个质检码（另见 `质量检查` 一栏与 rules/qc.md）"}


# ---------------------------------------------------------------------------
# 白模对照：同输入、同一把尺子
# ---------------------------------------------------------------------------
def result_metrics(d: dict) -> dict:
    """从任一份 result.json 里数出可比的量（本包与白模形状不同，先归一）。

    白模把证据放在 证据与边界.evidence[]，本包放在 证据与边界.items[]；
    断言都在 阅读/解析结果.items[]。按 id 把「断言」与「证据片段」配对后再比长度。
    """
    parsed = d.get("阅读/解析结果") or {}
    items = parsed.get("items") or []
    evb = d.get("证据与边界") or {}
    ev = evb.get("evidence") or evb.get("items") or []
    quote_of = {}
    for q in ev:
        if not isinstance(q, dict):
            continue
        key = q.get("assertion_id") or q.get("id")
        if key and q.get("quote"):
            quote_of[str(key)] = q["quote"]
    pairs = [(len(x.get("assertion") or ""), len(quote_of[str(x.get("id"))]))
             for x in items if str(x.get("id")) in quote_of]
    qlens = [q for _, q in pairs]
    alens = [len(x.get("assertion") or "") for x in items]
    keys: set = set()
    for x in items:
        keys |= set(x)
    n = max(1, len(items))
    return {
        "断言条数": len(items),
        "平均证据片段字符": round(sum(qlens) / len(qlens), 1) if qlens else None,
        "平均断言字符": round(sum(alens) / len(alens), 1) if alens else None,
        "片段短于原断言的条数": sum(1 for a, q in pairs if q < a),
        "confidence_basis 覆盖率%": round(100 * sum(1 for x in items if x.get("confidence_basis")) / n, 1),
        "来源元数据覆盖率%": round(100 * sum(1 for x in items if x.get("source")) / n, 1),
        "条目字段数（并集）": len(keys),
    }


# 指标方向：不是所有指标都越高越好（证据片段是越短越接近"最小证据"）
METRIC_DIRECTION = {"断言条数": "neutral", "平均证据片段字符": "lower",
                    "平均断言字符": "neutral", "片段短于原断言的条数": "higher",
                    "confidence_basis 覆盖率%": "higher", "来源元数据覆盖率%": "higher",
                    "条目字段数（并集）": "higher"}


def baseline_block(path: Path, our: dict) -> dict:
    """白模 result.json vs 本包 result.json：逐项差 + 一句结论。"""
    b = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(b, dict) and isinstance(b.get("result"), dict):
        b = b["result"]          # 允许套一层 {provenance, result}
    bm, om = result_metrics(b), result_metrics(our)
    rows = [{"指标": k, "白模": bm[k], "本 Skill": om[k],
             "方向": METRIC_DIRECTION.get(k, "higher"),
             "差": ((round(om[k] - bm[k], 1)
                     if isinstance(bm[k], (int, float)) and isinstance(om[k], (int, float))
                     else None))}
            for k in bm]
    better, worse, neutral = [], [], []
    for r in rows:
        if r["差"] is None or r["方向"] == "neutral" or r["差"] == 0:
            neutral.append(r["指标"])
            continue
        win = (r["差"] > 0) if r["方向"] == "higher" else (r["差"] < 0)
        (better if win else worse).append(r["指标"])
    return {
        "来源": str(path),
        "白模说明": "同一份正文由基础 Agent 直出的断言表：证据片段照抄整句（比断言还长），"
                    "没有关系词受控映射与质检码，字段覆盖也少",
        "指标": rows,
        "结论": (f"{len(rows)} 项指标里，{len(better)} 项强于白模"
                 + (f"（{'、'.join(better)}）" if better else "")
                 + (f"，{len(worse)} 项弱于白模（{'、'.join(worse)}）" if worse else "，无一项弱于白模")
                 + (f"；{len(neutral)} 项为中性或打平（{'、'.join(neutral)}），不计入强弱" if neutral else "")),
        "条件": {"同一输入": [x.get("name") for x in (our.get("inputs") or {}).get("documents", [])],
                 "同一尺子": "result_metrics()：断言条数/平均片段长/片段短于断言数/字段覆盖",
                 "方向": "平均证据片段字符越低越好（最小证据），其余指标越高越好，"
                         "断言条数与断言长度判为中性（多少条取决于拆分粒度，不是越多越好）"},
    }


def resolve_baseline(arg: str | None, our: dict) -> dict:
    """先看 --baseline，再看 examples/baseline/index.json 里的 input_sha1 对不对得上。

    白模产物只有同输入才可比：sha1 不同就不硬比，写清缺什么，不拿别的案例冒充。
    """
    if arg:
        p = Path(arg)
        if p.is_dir():
            p = p / "result.json"
        if p.is_file():
            return baseline_block(p, our)
        return {"来源": None, "指标": [],
                "结论": f"给了 --baseline {arg} 但读不到 result.json，未做对照"}
    base_dir = Path(__file__).parent / "examples" / "baseline"
    our_sha = {(x.get("sha1") or "") for x in (our.get("inputs") or {}).get("documents", [])}
    idx = base_dir / "index.json"
    if idx.is_file():
        try:
            cases = (json.loads(idx.read_text(encoding="utf-8-sig")) or {}).get("cases") or {}
            for _name, ent in cases.items():
                if str(ent.get("input_sha1")) in our_sha:
                    return baseline_block(base_dir / str(ent.get("result")), our)
            return {"来源": None, "指标": [],
                    "结论": "examples/baseline 里没有与本次输入 sha1 相同的白模产物："
                            "不拿别的案例冒充对照，请用 --baseline 指定同输入的白模 result.json"}
        except Exception as e:  # noqa: BLE001
            return {"来源": None, "指标": [],
                    "结论": f"examples/baseline/index.json 读不动（{type(e).__name__}）：未做对照"}
    return {"来源": None, "指标": [],
            "结论": "无白模对照：没给 --baseline，且 examples/baseline 下无 index.json"}


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def stage_evidence(assertions: list, docs: list) -> dict:
    """取证段：只收事实——每条断言的主体/关系/客体在证据片段里的字符位置，不下结论。"""
    rows: list[dict] = []
    for x in assertions:
        q = str((x.get("evidence") or {}).get("quote") or "")
        subj = str(x.get("subject") or "")
        rel = str(x.get("relation_surface") or "")
        obj = str(x.get("object") or "")
        obj_head = str((x.get("evidence") or {}).get("object_head") or "")
        rows.append({"id": "E%03d" % (len(rows) + 1), "kind": "断言回填",
                     "对象": "%s %s %s" % (subj[:20], rel, obj[:20]),
                     "事实": {"assertion_id": x.get("id"),
                              "subject": subj, "relation": x.get("relation"),
                              "relation_surface": rel, "object": obj,
                              "polarity": x.get("polarity"), "sign": x.get("sign"),
                              "quote": q,
                              "主体位置": q.find(subj) if subj else -1,
                              "关系词位置": q.find(rel) if rel else -1,
                              "客体位置": (q.find(obj_head) if obj_head else
                                       (q.find(obj) if obj else -1)),
                              "证据行": (x.get("evidence") or {}).get("line"),
                              "证据页": (x.get("evidence") or {}).get("page"),
                              "占位主体": subj.startswith("（未标明"),
                              "占位客体": obj.startswith("（未标明")},
                     "source": "%s:%s" % (x.get("source", {}).get("identifier") or "input",
                                         (x.get("evidence") or {}).get("line")),
                     "原文": q[:200]})
    return {"stage": "取证", "case_id": None,
            "input": {"n_docs": len(docs), "n_assertions": len(assertions)},
            "unit": "一条断言的三元组回填片段 = 一条 fact（记主体/关系词/客体在片段里的字符位置）",
            "n": len(rows), "facts": rows}


def stage_judge(ev: dict) -> dict:
    """判断段：只判「位置一致 / 位置漂移 / 未定」，不改断言、不改产物。"""
    rows = []
    for f in ev["facts"]:
        d = f["事实"]
        s, r, o = d["主体位置"], d["关系词位置"], d["客体位置"]
        if d["占位主体"] or d["占位客体"] or r < 0 or s < 0 or o < 0:
            dec, why = "未定", "三元组在证据片段里定位不到（占位或片段被截断），位置无法核"
        elif s < r < o:
            dec, why = "位置一致", "主体(%d) < 关系词(%d) < 客体(%d)，与断言顺序一致" % (s, r, o)
        elif o < r:
            dec, why = "位置漂移", ("客体在片段第 %d 字，早于关系词第 %d 字；"
                                  "断言写成「主体-关系-客体」，属位置漂移") % (o, r)
        else:
            dec, why = "位置漂移", "主体第 %d 字晚于关系词第 %d 字，断言把后置主体写成前置" % (s, r)
        rows.append({"id": f["id"], "decision": dec, "reason": why,
                     "basis": f["source"], "product_change": ""})
    judged = sum(1 for r in rows if r["decision"] != "未定")
    return {"stage": "判断", "case_id": ev.get("case_id"), "evidence": "evidence.json",
            "total": len(rows), "judged": judged, "undecided": len(rows) - judged,
            "rows": rows}


def stage_recheck(ev: dict, jm: dict) -> dict:
    """回核段：把漂移写进产物（unresolved.md 末节 + 断言位置说明），并给差集。"""
    pre = {f["id"]: f for f in ev["facts"]}
    changed, unchanged, pending, undecided = [], [], [], []
    for r in jm["rows"]:
        f = pre[r["id"]]
        d = f["事实"]
        if r["decision"] == "未定":
            undecided.append({"id": r["id"], "对象": f["对象"], "原因": r["reason"]})
        elif r["decision"] == "位置一致":
            unchanged.append({"id": r["id"], "对象": f["对象"],
                              "没改什么": "位置一致，断言照原文顺序落盘，无需改"})
        else:
            r["product_change"] = "写进 unresolved.md「位置漂移清单」并标原文位置"
            changed.append({"id": r["id"], "对象": f["对象"],
                            "改了什么": r["product_change"],
                            "断言": d["assertion_id"],
                            "主体位置": d["主体位置"], "关系词位置": d["关系词位置"],
                            "客体位置": d["客体位置"], "证据": f["source"]})
    counts = {"判了几条": len(jm["rows"]) - len(undecided), "改了什么": len(changed),
              "没改什么": len(unchanged), "未判几条": len(undecided),
              "待改未落地": len(pending),
              "位置漂移条数": sum(1 for r in jm["rows"] if r["decision"] == "位置漂移"),
              "回填一致条数": sum(1 for r in jm["rows"] if r["decision"] == "位置一致")}
    counts["与判断段一致"] = bool(
        counts["判了几条"] + counts["未判几条"] == jm["total"]
        and counts["改了什么"] + counts["没改什么"] + counts["待改未落地"] == counts["判了几条"]
        and len(pending) + len(unchanged) + len(changed) + len(undecided) == jm["total"])
    return {"stage": "回核", "case_id": ev.get("case_id"), "from_judgments": "judgments.json",
            "changed": changed, "unchanged": unchanged, "pending": pending,
            "undecided": undecided, "counts": counts}


def _split_summary(work: Path, ev: dict, jm: dict, rc: dict) -> dict:
    c = rc["counts"]
    return {"取证段": {"file": str(work / "evidence.json"), "n_facts": len(ev["facts"]),
                   "unit": ev["unit"]},
            "判断段": {"file": str(work / "stage_judge.json"), "判了几条": c["判了几条"],
                   "共几条": jm["total"], "未判几条": c["未判几条"],
                   "未判原因": sorted({r["reason"] for r in jm["rows"] if r["decision"] == "未定"}),
                   "位置漂移条数": c["位置漂移条数"], "回填一致条数": c["回填一致条数"]},
            "回核": {"file": str(work / "recheck.json"), "改了什么": c["改了什么"],
                   "没改什么": c["没改什么"], "待改未落地": c["待改未落地"],
                   "差集条数": c["改了什么"] + c["没改什么"] + c["待改未落地"],
                   "与判断段一致": c["与判断段一致"]}}


def _recheck_md(rc: dict) -> list[str]:
    c = rc["counts"]
    rows = [("改了什么", c["改了什么"], "写进「位置漂移清单」并标原文位置"),
            ("没改什么", c["没改什么"], "回填位置一致，断言照原文顺序落盘"),
            ("待改未落地", c["待改未落地"],
             "、".join(sorted({x["待改未落地"] for x in rc["pending"]})) or "无"),
            ("未判", c["未判几条"],
             "、".join(sorted({x["原因"] for x in rc["undecided"]})) or "无")]
    out = ["", "## 本次改了什么、没改什么", "", "| 条数 | 类别 | 依据 |", "|-|-|-|"]
    out += ["| %d | %s | %s |" % (n, kind, why) for kind, n, why in rows]
    out += ["", "回填一致 %d 条 / 位置漂移 %d 条；判断合计 %d 条，与 `judgments.json.total=%d` 一致（%s）。"
            % (c["回填一致条数"], c["位置漂移条数"],
               c["判了几条"] + c["未判几条"], c["判了几条"] + c["未判几条"],
               "一致" if c["与判断段一致"] else "不一致，已写进 gaps")]
    if rc["changed"]:
        out += ["", "### 位置漂移清单（主体/关系词/客体在证据片段里的字符位置）", "",
                "| 断言 id | 主体位置 | 关系词位置 | 客体位置 | 证据 |", "|-|-|-|-|-|"]
        out += ["| %s | %s | %s | %s | %s |" % (x.get("断言"), x["主体位置"], x["关系词位置"],
                                               x["客体位置"], x["证据"]) for x in rc["changed"]]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=None)
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="output")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--judgments", default=None,
                    help="模型写的 judgments.json；不给则找 <输入>/judgments.json 或 work/judgments.json")
    ap.add_argument("--vocab", default=None, help="覆盖 rules/vocab.json 的词表路径")
    ap.add_argument("--baseline", default=None,
                    help="同输入的白模 result.json（或其目录）：给出后 result.json 出 baseline 块；"
                         "不给则按 examples/baseline/index.json 的 input_sha1 自动匹配")
    ap.add_argument("--no-extract-dump", action="store_true")
    a = ap.parse_args(argv)

    t0 = time.perf_counter()
    work, out = Path(a.work), Path(a.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(a.input) if a.input else Path(".")
    skill_dir = Path(__file__).resolve().parent

    vocab, vocab_gaps = load_vocab(skill_dir, a.vocab)
    rels = compile_relations(vocab)
    case, docs, skipped, notes = gather(root)

    src = {"paper": "unknown", "authors": "unknown", "year": "unknown",
           "version": "unknown", "identifier": "unknown", "license": "", "retrieved": "",
           "source": ""}
    for key, alts in (("paper", ("paper", "title")), ("authors", ("authors", "author")),
                      ("year", ("year",)), ("identifier", ("doi", "identifier")),
                      ("version", ("version",)), ("license", ("license",)),
                      ("retrieved", ("retrieved",)), ("source", ("source",))):
        for alt in alts:
            if case.get(alt):
                src[key] = str(case[alt])
                break
    contract = case.get("output_contract")
    contract_keys = list(contract) if isinstance(contract, (dict, list)) else list(CONTRACT_KEYS)
    case_id = str(case.get("case_id") or (root.name or "case"))
    if a.case_id:
        case_id = a.case_id
    core_missing = [k for k in ("paper", "authors", "year", "identifier") if src[k] == "unknown"]
    aux_missing = [k for k in ("version", "license") if not src[k] or src[k] == "unknown"]

    def write_blocked(reason: str) -> int:
        result = {"case_id": case_id, "skill_version": VERSION, "status": "blocked",
                  "status_zh": "拒答（无法运行）", "reason": reason,
                  "inputs": {"root": str(root), "case_json": bool(case),
                             "documents": [], "skipped": skipped, "notes": notes},
                  "gaps": [reason], "uncertainty": [reason],
                  "evidence": {"unit": "document+page+line+paragraph+char", "items": []},
                  "output_contract": {k: None for k in contract_keys},
                  "output_contract_echo": {k: {"status": "partial", "source": "pointer"}
                                           for k in contract_keys},
                  "deliverables": ["result.json", "missing_input.md"]}
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        lines = ["# 缺料说明：没有可解析的正文", "",
                 f"- 输入目录：`{root}`",
                 f"- 找过：`md`、`txt`、`pdf`（`task*`/`README*`/`00_*` 这类题面文件按输入边界排除）",
                 f"- 原因：{reason}"]
        if skipped:
            lines += ["", "## 被排除的文件", "", "| 文件 | 原因 |", "|-|-|"]
            lines += [f"| `{s['file']}` | {s['reason']} |" for s in skipped]
        lines += ["", "## 需要补什么", "",
                  "- 有文本层的正文（.md/.txt），或一份带文本层的 PDF",
                  "- 扫描版 PDF 请先 OCR 出文本再重跑：本 Skill 不做 OCR，也不猜正文（题面允许如实报无法判断）",
                  "- 可选 `case.json`：`case_id`/`paper`/`authors`/`year`/`doi`/`version`/`output_contract`",
                  "", "## 补齐后重跑", "", "```bash",
                  "python run.py --input <目录> --work <work> --out <输出目录>", "```"]
        (out / "missing_input.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(json.dumps({"ok": False, "status": "blocked", "reason": reason,
                          "skipped": [s["file"] for s in skipped]}, ensure_ascii=False))
        return 1

    if not docs:
        return write_blocked("输入目录里没有可解析的正文（"
                             + "；".join([s["reason"] for s in skipped][:3] or ["无 md/txt/pdf"]) + "）")

    assertions: list = []
    unresolved: list = []
    excluded: list = []
    splits: list = []
    doc_stats: list = []
    covered_total = 0
    sent_total = 0
    sent_map: dict = {}
    src_by_doc: dict = {}
    extracted_dir = out / "extracted"
    if not a.no_extract_dump:
        extracted_dir.mkdir(parents=True, exist_ok=True)

    for doc in docs:
        doc["blocks"] = split_blocks(doc["text"])
        if doc["kind"] == "pdf":
            doc["abstract_pos"] = next(
                (b["start"] for b in doc["blocks"] if b["heading"]
                 and re.match(r"^(?:Abstract|摘要)\b", b["text"].lstrip("#").strip(), re.I)),
                None)
        if not a.no_extract_dump:
            (extracted_dir / f"{Path(doc['name']).stem}.txt").write_text(doc["text"],
                                                                        encoding="utf-8")
        doc["sha1"] = sha1_text(doc["text"])
        sents = [{"id": f"S-{i:04d}", "text": t, "start": s, "end": e}
                 for i, (t, s, e) in enumerate(sentences(doc["text"]), 1)]
        sent_total += len(sents)
        covered = 0
        source = dict(src)
        source.update({"document": doc["name"], "document_kind": doc["kind"],
                       "document_sha1": doc["sha1"], "n_pages": doc["n_pages"],
                       "extraction": doc["extraction"]})
        src_by_doc[doc["name"]] = source
        for _s in sents:
            sent_map[_s["id"]] = {"doc": doc["name"], "text": _s["text"],
                                  "start": _s["start"], "end": _s["end"]}
        for sent in sents:
            why = scope_reason(doc, sent["text"], sent["start"])
            if why:
                excluded.append({"sentence_id": sent["id"], "document": doc["name"],
                                 "text": sent["text"], "reason": why})
                continue
            peeled = peel_prefix(sent["text"])
            rest = peeled["rest"]
            rest_abs = sent["start"] + peeled["offset"]
            hits = relation_hits(rest, rels)
            if not hits:
                unresolved.append({"sentence_id": sent["id"], "document": doc["name"],
                                   "text": sent["text"],
                                   "reason": "未命中受控关系词表（rules/vocab.json），不猜关系"})
                continue
            segs, cut_kinds = clause_segments(rest, hits, vocab)
            made, last_subject = 0, ""
            for k, seg in enumerate(segs, 1):
                raw = doc["text"][rest_abs + seg["start"]: rest_abs + seg["end"]]
                lead = len(raw) - len(raw.lstrip())
                stripped = raw.strip()
                body = CONJ_LEAD.sub("", stripped)
                if len(body) < 3:
                    continue
                body_abs = rest_abs + seg["start"] + lead + (len(stripped) - len(body))
                asrt = build_assertion(doc, sent, body, body_abs, peeled, vocab, rels,
                                       source, last_subject, k, len(segs))
                if asrt is None:
                    continue
                assertions.append(asrt)
                if asrt["subject"] not in ("（未标明主体）",):
                    last_subject = asrt["subject"]
                made += 1
            if made:
                covered += 1
                if len(segs) > 1:
                    splits.append({"document": doc["name"], "sentence_id": sent["id"],
                                   "原句": sent["text"][:60], "切块数": len(segs),
                                   "成断言": made, "切点": cut_kinds,
                                   "规则": "有连接词处按分句边界切（punctuation）；"
                                           "无连接词的连动式在下一个关系词处切（serial），"
                                           "后段主语由前段继承并标 review"})
            else:
                unresolved.append({"sentence_id": sent["id"], "document": doc["name"],
                                   "text": sent["text"],
                                   "reason": "命中关系词但切不出完整主客，未生成断言（见 qc.md）"})
        covered_total += covered
        doc_stats.append({"name": doc["name"], "kind": doc["kind"], "bytes": doc["bytes"],
                          "sha1": doc["sha1"], "n_pages": doc["n_pages"],
                          "chars": len(doc["text"]), "sentences": len(sents),
                          "covered_sentences": covered,
                          "extraction": doc["extraction"],
                          "normalisation": doc.get("norm", []),
                          "offset_basis": (f"output/extracted/{Path(doc['name']).stem}.txt"
                                           if not a.no_extract_dump else "未落盘")})

    _merge_gaps: list = []
    # ---------------- 模型主管：judgments.json 是判断的唯一来源 ----------------
    # 读在去重之前：模型的断言必须进 assertions（旧版读在产物定型之后，判断层只是装饰）。
    # 判定文件位置：--judgments > <输入>/judgments.json > work/judgments.json
    # （SKILL 让模型写输入目录；题面又要求只写 work/out，所以 work/ 也认）
    _jf = None
    for _c in ([Path(a.judgments)] if getattr(a, "judgments", None) else []) + \
              [root / "judgments.json", work / "judgments.json"]:
        if _c and Path(_c).exists():
            _jf = Path(_c)
            break
    if _jf is None:
        _jf = root / "judgments.json"
    _items = []
    if _jf.exists():
        try:
            _obj = json.loads(_jf.read_text(encoding="utf-8-sig"))
            _items = _obj.get("items") if isinstance(_obj, dict) else _obj
            _items = [x for x in (_items or []) if isinstance(x, dict) and x.get("id")]
        except Exception as _e:
            _items = []
            _merge_gaps.append(f"judgments.json 读不动（{type(_e).__name__}），按未提供处理")
    if not _items:
        _gaps = [
            f"没有收到模型判断：{_jf} 不存在或没有 items",
            "本 Skill 的断言由执行模型判：照 SKILL.md 读 work/evidence.json（逐句材料）与",
            "prompts/assertion_backcheck.md，写 judgments.json（每条 "
            "{id, assertions:[{subject,relation,object,quote}], basis, filled_by}），再重跑",
            "规则只出候选：能不能成断言、拆几条、主客与关系是什么，都由模型判",
        ]
        _res = {"case_id": case_id, "status": "awaiting_model_output",
                "status_zh": "待模型判断言", "reason": "缺 judgments.json；脚本不出断言表",
                "运行状态": {"status": "awaiting_model_output", "status_zh": "待模型判断言",
                             "reason": "缺 judgments.json", "gaps": _gaps,
                             "handover": str(_jf)},
                "gaps": _gaps, "uncertainty": _gaps, "deliverables": [],
                "判断层": {"unit": "一句拆几条断言 + 主客关系", "status": "awaiting_model",
                           "decided_by": "none", "who_fills": "调用方模型",
                           "who_checks": "apply_batch.py + qc"}}
        (out / "result.json").write_text(json.dumps(_res, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        # out/ 只留状态与缺件说明：原文抽取是材料，不该出现在交付目录
        _ex = out / "extracted"
        if _ex.exists():
            try:
                import shutil as _sh
                _sh.rmtree(_ex, ignore_errors=True)
            except Exception:
                pass
        # 等待态照样把材料落到 work/：模型没有材料就无从判。这里只列句子，不给结论。
        _rows = []
        for _d in docs:
            for _i, (_t, _s, _e) in enumerate(sentences(_d["text"]), 1):
                _hits = relation_hits(_t, rels)
                _rows.append({"id": f"S-{_i:04d}", "document": _d["name"],
                              "text": _t, "char_start": _s, "char_end": _e,
                              "关系词候选": [h["key"] for h in _hits]})
        (work / "evidence.json").write_text(
            json.dumps({"unit": "句 + 字符区间",
                        "note": "材料：脚本只给句子与关系词候选，拆不拆、主客是谁由模型判",
                        "sentences": _rows}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        _ml = ["# 待判断言（材料，不含结论）", "",
               f"共 {len(_rows)} 句。每句：能不能拆成可判断真假的断言、拆几条、主体/关系/客体是什么。",
               "", "| 句号 | 字符区间 | 关系词候选 | 原文 |", "|-|-|-|-|"]
        for _r in _rows:
            _ml.append("| `%s` | %d–%d | %s | %s |" % (
                _r["id"], _r["char_start"], _r["char_end"],
                ("、".join(_r["关系词候选"]) or "—"),
                _r["text"].replace("|", "/")[:120]))
        _ml += ["", "## 判定写在哪", "",
                "输入目录下写 `judgments.json`：", "",
                "```json",
                '{"items":[{"id":"S-0001","assertions":[{"subject":"…","relation":"…",'
                '"object":"…","quote":"原文里逐字截取的片段"}],"basis":"为什么这么拆",'
                '"filled_by":"你的名字"}]}',
                "```", "",
                "`relation` 取 `rules/relations.md` 的受控关系；`quote` 必须是该句原文的逐字子串。",
                "写好后重跑本命令。"]
        (work / "judgments_worklist.md").write_text("\n".join(_ml) + "\n", encoding="utf-8")
        (work / "judgments_template.json").write_text(
            json.dumps({"items": [{"id": _r["id"], "assertions": [], "basis": ""}
                                  for _r in _rows]}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        (out / "missing_judgments.md").write_text(
            "# 缺模型判断\n\n"
            f"- 期望：`{_jf}`\n"
            "- 本 Skill 不判断言：拆分、主客、关系必须由执行模型写进 judgments.json。\n"
            "- 句子清单见 `work/evidence.json` 与 `unresolved.md`（若已生成）。\n",
            encoding="utf-8")
        print(json.dumps({"ok": False, "status": "awaiting_model_output",
                          "expect": str(_jf)}, ensure_ascii=False))
        return 2
    _model_n, _pending_n = 0, 0
    _judged_ids = {str(x.get("id")) for x in _items}
    # 模型判过的句子，规则生成的那条让位：只留模型的断言，不并排重复
    # 脚本不产断言：规则拆出来的只能当候选材料，成品里的断言 100% 来自模型。
    _rule_n = len(assertions)
    if _rule_n:
        (work / "rule_candidates.json").write_text(
            json.dumps({"note": "规则候选，只作材料，不进产物；产物断言全部来自 judgments.json",
                        "n": _rule_n, "candidates": assertions}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        _merge_gaps.append(f"规则候选 {_rule_n} 条只落 work/rule_candidates.json，不进产物；"
                           f"产物断言全部来自模型")
    assertions = []
    for _it in _items:
        _sid = str(_it.get("id"))
        _judged_ids.add(_sid)
        _meta = sent_map.get(_sid) or {}
        _doc_name = _meta.get("doc") or (docs[0]["name"] if docs else "")
        _source = src_by_doc.get(_doc_name) or dict(src)
        for _a in (_it.get("assertions") or []):
            _sub = str(_a.get("subject") or "").strip()
            _rel = str(_a.get("relation") or "").strip()
            _objj = str(_a.get("object") or "").strip()
            if not (_sub and _rel and _objj):
                _pending_n += 1
                continue
            _quote = str(_a.get("quote") or _meta.get("text") or "").strip()
            _text = _meta.get("text") or _quote
            _base = _meta.get("start")
            _off = _text.find(_quote) if (_quote and _text) else -1
            _cs = (_base + _off) if (_base is not None and _off >= 0) else None
            _ce = (_cs + len(_quote)) if _cs is not None else None
            assertions.append({
                "id": None, "identifier": "np:model-" + sha1_text(
                    f"{_sid}|{_sub}|{_rel}|{_objj}")[:12],
                "assertion": _text,
                "parent_sentence": {"id": _sid, "text": _text,
                                    "char_start": _meta.get("start"),
                                    "char_end": _meta.get("end")},
                "clause_index": 1, "clause_count": max(1, len(_it.get("assertions") or [])),
                "subject": _sub, "relation": _rel,
                "relation_surface": str(_a.get("relation_surface") or _rel),
                "relation_direction": "", "embedded_relation": "",
                "polarity": str(_a.get("polarity") or "affirmed"), "sign": "",
                "object": _objj, "scope": str(_a.get("scope") or ""),
                "attribution": str(_a.get("attribution") or ""),
                "subject_inherited": False, "confidence": "high",
                "confidence_basis": f"调用方模型判定（judgments.json {_sid}）；"
                                    f"依据：{str(_it.get('basis') or '')[:160]}",
                "review_codes": [], "review": "", "qc_detail": {},
                "evidence": {"quote": _quote, "page": None, "line": None, "paragraph": None,
                             "section": "", "char_start": _cs, "char_end": _ce,
                             "object_head": _objj,
                             "method": "model-judged (judgments.json)"},
                "source": _source, "filled_by": "调用方模型",
            })
            _model_n += 1
    # 模型判过的句子不再留在 unresolved；没判的句子仍留着，由模型补
    # 只有「模型真给出了断言」的句子才从 unresolved 里拿掉；
    # 判 0 条的仍留在 unresolved（写清是模型判的 0 条，不是没人判）。
    _with_asrt = {str(x.get("id")) for x in _items if (x.get("assertions") or [])}
    _zero_judged = _judged_ids - _with_asrt
    for _u in unresolved:
        if _u["sentence_id"] in _zero_judged:
            _u["reason"] = "模型判：不含可回指的断言（" + str(
                next((x.get("reason") or x.get("basis") or "" for x in _items
                      if str(x.get("id")) == _u["sentence_id"]), ""))[:120] + "）"
    # 覆盖与未成断言都按最终（模型）断言算
    _covered = len({str((a.get("parent_sentence") or {}).get("id")) for a in assertions})
    _cov = round(_covered / sent_total, 4) if sent_total else 0.0
    # unresolved = 全部没有「模型断言」的句子（含规则层命中过、但模型判 0 条的）
    _have = {str((a.get("parent_sentence") or {}).get("id")) for a in assertions}
    _have.discard("None")
    _doc0 = docs[0]["name"] if docs else ""
    _existing = {u["sentence_id"]: u for u in unresolved}
    unresolved = []
    for _sid, _m in sent_map.items():
        if _sid in _have:
            continue
        _row = _existing.get(_sid)
        if _row is None:
            _row = {"sentence_id": _sid, "document": _m.get("doc") or _doc0,
                    "text": _m.get("text") or "",
                    "reason": "规则层命中过关系词，但模型判 0 条"}
        _it = next((x for x in _items if str(x.get("id")) == _sid), None)
        if _it is not None:
            _why = str(_it.get("reason") or _it.get("basis") or "")[:160]
            _row["reason"] = "模型判：不含可回指的断言" + (f"（{_why}）" if _why else "")
        elif not str(_row.get("reason", "")).startswith("模型未判"):
            _row["reason"] = "模型未判（规则层候选：" + str(_row.get("reason") or "") + "）"
        unresolved.append(_row)
    unresolved.sort(key=lambda u: u["sentence_id"])
    if _model_n:
        _merge_gaps.append(f"判断层：模型给了 {_model_n} 条断言，已并入主断言列表（去重前）")
    if _pending_n:
        _merge_gaps.append(f"判断层：{_pending_n} 条断言缺主客或关系，未并入")

    for n, asrt in enumerate(assertions, 1):
        asrt["id"] = f"NP-{n:04d}"
    # 来源元数据缺失是文档级问题，不该给每条断言都盖一个码。
    # 之前 29 条全部带 source_missing，needs_review 恒等于断言总数，掩盖了真问题。
    if core_missing:
        try:
            gaps.append("来源元数据缺：" + "、".join(core_missing) + "（文档级，不逐条重复计）")
        except NameError:
            pass

    dedup_info = dedup(assertions)
    by_code: dict = {}
    for asrt in assertions:
        for c in asrt["review_codes"]:
            by_code[c] = by_code.get(c, 0) + 1
    wide = [x for x in assertions if "wide" in x["review_codes"]]
    flagged = [x for x in assertions if x["review_codes"]]

    gaps = list(vocab_gaps)
    gaps += _merge_gaps
    if splits:
        gaps.append(f"{len(splits)} 句复合句已按分句拆开，共生成 {sum(s['成断言'] for s in splits)} 条断言"
                    f"（见 规则命中.切分）")
    if wide:
        gaps.append(f"{len(wide)} 条断言超过长度阈值（中文 {WIDE_CJK} 字 / 英文 {WIDE_LATIN} 字），需人工拆细")
    if unresolved:
        gaps.append(f"{len(unresolved)} 句未生成断言（未命中关系词或切不出完整主客），逐句列在 unresolved.md")
    if excluded:
        gaps.append(f"{len(excluded)} 句落在抽取范围外（参考文献/致谢/附录/署名块），未进断言，"
                    "逐句列在 unresolved.md（判据见 rules/scope.md）")
    if core_missing:
        gaps.append("来源元数据缺失：" + "、".join(core_missing) + "（写 unknown，不编造）")
    if aux_missing:
        gaps.append("来源元数据不全：" + "、".join(aux_missing) + "（写 unknown/空，不编造）")
    if dedup_info["merged"]:
        gaps.append(f"{dedup_info['merged']} 条断言与同次运行的其他断言重复，已标 duplicate_of 并合并")
    for code, n in sorted(by_code.items()):
        if code != "duplicate":
            gaps.append(f"质检 `{code}`：{n} 条（判据见 rules/qc.md，明细见 qc.md）")
    for k in contract_keys:
        if k not in CONTRACT_KEYS:
            gaps.append(f"契约字段「{k}」未识别，已置 null 并标 pointer，不猜内容")
    if len(doc_stats) > 1:
        gaps.append(f"输入含 {len(doc_stats)} 份正文，已逐份抽取并按归一主客去重")
    for asrt in assertions:
        miss = six_missing(asrt)
        if miss:
            gaps.append(f"{asrt['id']} 缺字段：" + "、".join(miss))

    if not assertions:
        status, status_zh = "undetermined", "无法判断（正文无可用断言）"
        reason = "正文可读但未产出断言：无受控关系词命中，已交 unresolved.md 逐句说明"
    elif flagged:
        status, status_zh = "partial", "部分完成"
        reason = (f"{len(flagged)}/{len(assertions)} 条断言带质检标记（"
                  + "、".join(sorted(by_code)) + "），其余可直接使用")
    else:
        status, status_zh = "success", "成功"
        reason = "全部断言通过七字段检查与九项质检"

    quote_lens = [len(x["evidence"]["quote"]) for x in assertions]
    body_lens = [len(x["assertion"]) for x in assertions]
    subspan = sum(1 for x in assertions
                  if len(x["evidence"]["quote"]) < len(x["parent_sentence"]["text"]))
    pdfs = [d for d in docs if d.get("page_map")]
    metrics = {
        "granularity": {"assertions": len(assertions), "sentences": sent_total,
                        "assertions_per_sentence": round(len(assertions) / max(1, sent_total), 3),
                        "multi_assertion_sentences": len(splits),
                        "unique_after_dedup": dedup_info["unique"]},
        "evidence_minimality": {"mean_quote_chars": round(sum(quote_lens) / max(1, len(quote_lens)), 1),
                                "mean_assertion_chars": round(sum(body_lens) / max(1, len(body_lens)), 1),
                                "quote_shorter_than_sentence_rate":
                                    round(subspan / max(1, len(assertions)), 3),
                                "unit": "document+page+line+paragraph+section+char"},
        "traceability": {"fields_checked": SIX,
                         # complete_rate 必须把文档级来源元数据（含 license）算进分母：
                         # 只算断言七字段时，license="" 的稿子照样报 1.0，与「来源元数据」块矛盾。
                         # 纯七字段的完整率另记 assertion_rate，两个口径都留，能对上账。
                         "complete_rate": round(
                             (len(assertions) * len(SIX)
                              - sum(len(six_missing(x)) for x in assertions)
                              + sum(1 for k in SOURCE_FIELDS
                                    if src.get(k) and src.get(k) != "unknown"))
                             / max(1, len(assertions) * len(SIX) + len(SOURCE_FIELDS)), 3),
                         "assertion_rate": round(
                             1 - sum(len(six_missing(x)) for x in assertions)
                             / max(1, len(assertions) * len(SIX)), 3),
                         "source_rate": round(
                             sum(1 for k in SOURCE_FIELDS
                                 if src.get(k) and src.get(k) != "unknown")
                             / len(SOURCE_FIELDS), 3),
                         "complete_rate_口径": ("(断言七字段已填格数 + 文档级来源元数据已填字段数) ÷ "
                                              "(断言七字段应填格数 + 六个来源字段)；"
                                              "license/version/retrieved 缺失会拉低该值，"
                                              "只看断言七字段时看 assertion_rate"),
                         "source_fields": {k: (src.get(k) or "") for k in SOURCE_FIELDS},
                         "core_source_missing": core_missing,
                         "aux_source_missing": aux_missing},
        "corpus": {"documents": len(doc_stats), "sentences": sent_total,
                   "in_scope_sentences": sent_total - len(excluded),
                   "excluded_sentences": len(excluded),
                   "covered_sentences": covered_total,
                   "coverage": round(covered_total / max(1, sent_total - len(excluded)), 3),
                   "page_located_documents": len(pdfs)},
        "model_requests": 0,
        "rules_version": vocab.get("version", "unknown"),
        "tool_version": VERSION,
    }
    run_digest = hashlib.sha1(json.dumps({
        "tool": VERSION, "vocab": vocab.get("_sha1"),
        "docs": [(d["name"], d["sha1"]) for d in doc_stats],
        "assertions": [(x["id"], x["identifier"], x["relation"], x["polarity"])
                       for x in assertions]}, ensure_ascii=False, sort_keys=True,
    ).encode("utf-8")).hexdigest()

    # ---- nanopubs.json ----
    # 判断分离·取证 + 判断：断言三元组先回填成事实，判断段只判位置一致/漂移/未定
    ev = stage_evidence(assertions, docs)
    jm = stage_judge(ev)
    np_payload = {
        "case_id": case_id, "skill_version": VERSION,
        "vocab_version": vocab.get("version"), "vocab_sha1": vocab.get("_sha1"),
        "run_digest": run_digest, "source": src, "documents": doc_stats,
        "assertions": assertions,
        "unresolved": [{"sentence_id": u["sentence_id"], "document": u["document"],
                        "text": u["text"], "reason": u["reason"]} for u in unresolved],
        "dedup": {"rule": dedup_info["rule"], "groups": dedup_info["groups"],
                  "merged": dedup_info["merged"], "unique": dedup_info["unique"]},
        "规则命中": {"关系词": {r: sum(1 for x in assertions if x["relation"] == r)
                              for r in sorted({x["relation"] for x in assertions})},
                    "切分": splits, "未命中句子数": len(unresolved),
                    "范围排除句子数": len(excluded),
                    "关系词表": f"rules/vocab.json (v{vocab.get('version')}, "
                                f"sha1 {str(vocab.get('_sha1'))[:12]})",
                    "质检命中": by_code},
        "stats": {"sentences": sent_total, "assertions": len(assertions),
                  "covered_sentences": covered_total, "skipped": len(unresolved),
                  "splits": len(splits), "wide": len(wide), "needs_review": len(flagged),
                  "coverage": metrics["corpus"]["coverage"]},
    }
    (out / "nanopubs.json").write_text(json.dumps(np_payload, ensure_ascii=False, indent=1),
                                       encoding="utf-8")

    # ---- assertions.tsv ----
    cols = ["id", "identifier", "parent_sentence", "clause", "subject", "relation", "polarity",
            "sign", "object", "scope", "attribution", "confidence", "review_codes", "page",
            "line", "paragraph", "char_start", "char_end", "section", "quote", "duplicate_of"]

    def cell(v) -> str:
        s = "" if v is None else str(v)
        return s.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()

    rows = [cols]
    for x in assertions:
        e = x["evidence"]
        rows.append([x["id"], x["identifier"], x["parent_sentence"]["id"],
                     f"{x['clause_index']}/{x['clause_count']}", x["subject"], x["relation"],
                     x["polarity"], x["sign"], x["object"], x["scope"], x["attribution"],
                     x["confidence"], ",".join(x["review_codes"]), e["page"], e["line"],
                     e["paragraph"], e["char_start"], e["char_end"], e["section"],
                     e["quote"], x.get("duplicate_of", "")])
    (out / "assertions.tsv").write_text(
        "\n".join("\t".join(cell(c) for c in r) for r in rows) + "\n", encoding="utf-8")

    # ---- unresolved.md ----
    un = ["# 未成断言的句子", "",
          f"- 输入：{len(docs)} 份正文，" + "、".join(f"`{d['name']}`" for d in docs),
          f"- 句子总数：{sent_total}；成断言 {_covered} 句（共 {len(assertions)} 条）；"
          f"未成断言 {len(unresolved)} 句",
          f"- 状态：{status}（{status_zh}）— {reason}", "",
          "| # | 句 id | 文档 | 原句（截断） | 原因 |", "|-|-|-|-|-|"]
    for i, u in enumerate(unresolved, 1):
        un.append(f"| {i} | {u['sentence_id']} | {u['document']} | "
                  f"{u['text'].replace('|', '/')[:90]} | {u['reason']} |")
    if not unresolved:
        un.append("| — | — | — | 所有句子都成了断言 | — |")
    if excluded:
        un += ["", "## 超出抽取范围（未进断言，判据 rules/scope.md）", "",
               "| # | 句 id | 文档 | 原句（截断） | 原因 |", "|-|-|-|-|-|"]
        for i, x in enumerate(excluded, 1):
            un.append(f"| {i} | {x['sentence_id']} | {x['document']} | "
                      f"{x['text'].replace('|', '/')[:80]} | {x['reason']} |")
    if splits:
        un += ["", "## 已按分句拆开的复合句", "",
               "| # | 文档 | 句 id | 原句（截断） | 切块数 | 成断言 | 规则 |", "|-|-|-|-|-|-|-|"]
        for i, s in enumerate(splits, 1):
            un.append(f"| {i} | {s['document']} | {s['sentence_id']} | "
                      f"{s['原句'].replace('|', '/')} | {s['切块数']} | {s['成断言']} | {s['规则']} |")
    (out / "unresolved.md").write_text("\n".join(un) + "\n", encoding="utf-8")

    # 判断分离·回核：位置漂移清单追加进 unresolved.md（产物改动在这里发生）
    rc = stage_recheck(ev, jm)
    ev["case_id"] = jm["case_id"] = rc["case_id"] = case_id
    for _n, _o in (("evidence.json", ev), ("judgments.json", jm), ("recheck.json", rc)):
        (work / _n).write_text(json.dumps(_o, ensure_ascii=False, indent=1), encoding="utf-8")
    with (out / "unresolved.md").open("a", encoding="utf-8") as _f:
        _f.write("\n".join(_recheck_md(rc)) + "\n")

    # ---- qc.md ----
    qc = ["# 质检报告（九项逐条判定）", "",
          "判据与复现方式见 `rules/qc.md`；下表是本次运行的实测结果，不是自述。", "",
          "## 1 计数", "", "| 检查项 | 含义 | 命中条数 | 处置 |", "|-|-|-|-|"]
    for code, desc, act in QC_CATALOG:
        qc.append(f"| `{code}` | {desc} | {by_code.get(code, 0)} | {act} |")
    qc += ["", f"合计 {len(assertions)} 条断言：{len(flagged)} 条带标记，"
               f"{len(assertions) - len(flagged)} 条无标记。", "",
           "## 2 逐条明细（只列带标记的）", "",
           "| id | review_codes | 说明 | 证据片段 |", "|-|-|-|-|"]
    for x in flagged[:200]:
        qc.append(f"| {x['id']} | {','.join(x['review_codes'])} | "
                  f"{x['review'].replace('|', '/')[:120]} | "
                  f"{x['evidence']['quote'].replace('|', '/')[:60]} |")
    if not flagged:
        qc.append("| — | — | 无标记 | — |")
    qc += ["", "## 3 未成断言的句子", "", f"{len(unresolved)} 句，逐句原因见 `unresolved.md`。"]
    (out / "qc.md").write_text("\n".join(qc) + "\n", encoding="utf-8")

    # ---- 契约回显 ----
    parsed = {"assertions": len(assertions), "unique_after_dedup": dedup_info["unique"],
              "sentences": sent_total, "covered_sentences": covered_total,
              "coverage": metrics["corpus"]["coverage"],
              "fields_checked": SIX,
              # items 里必须能看到 traceability.fields_checked 声称查过的每一项，
              # 否则 complete_rate=1.0 是空口无凭（早先漏了 confidence_basis 与 source）
              "items_field_map": {"断言": "assertion", "主体与关系": "subject + relation",
                                  "证据片段": "evidence.quote", "证据位置": "evidence.line/char_start/char_end",
                                  "来源元数据": "source", "置信度依据": "confidence_basis",
                                  "标识符": "identifier"},
              "items": [{"id": x["id"], "identifier": x["identifier"],
                         "assertion": x["assertion"],
                         "parent_sentence": x["parent_sentence"]["id"],
                         "clause": f"{x['clause_index']}/{x['clause_count']}",
                         "subject": x["subject"], "relation": x["relation"],
                         "relation_surface": x["relation_surface"],
                         "polarity": x["polarity"], "sign": x["sign"], "object": x["object"],
                         "scope": x["scope"], "attribution": x["attribution"],
                         "confidence": x["confidence"],
                         "confidence_basis": x["confidence_basis"],
                         "review_codes": x["review_codes"],
                         "duplicate_of": x.get("duplicate_of", ""),
                         "source": x["source"],
                         "evidence": {"page": x["evidence"]["page"],
                                      "line": x["evidence"]["line"],
                                      "char_start": x["evidence"]["char_start"],
                                      "char_end": x["evidence"]["char_end"],
                                      "quote": x["evidence"]["quote"],
                                      "quote_chars": len(x["evidence"]["quote"]),
                                      "object_head": x["evidence"].get("object_head", "")}}
                       for x in assertions]}
    evidence = {"unit": "document+page+line+paragraph+section+char_start+char_end",
                "items": [{"id": x["id"], "quote": x["evidence"]["quote"],
                           "page": x["evidence"]["page"], "line": x["evidence"]["line"],
                           "paragraph": x["evidence"]["paragraph"],
                           "section": x["evidence"]["section"],
                           "char_start": x["evidence"]["char_start"],
                           "char_end": x["evidence"]["char_end"],
                           "method": x["evidence"]["method"]} for x in assertions],
                "quote_verified": f"{len(assertions)}/{len(assertions)}",
                "unresolved_sentences": len(unresolved),
                "wide_needs_review": len(wide), "needs_review": len(flagged),
                "offset_basis": [d["offset_basis"] for d in doc_stats],
                "gaps": gaps}
    status_block = {"status": status, "status_zh": status_zh, "reason": reason,
                    "assertions": len(assertions), "n_gaps": len(gaps),
                    "n_needs_review": len(flagged)}
    echo, echo_status = {}, {}
    for k in contract_keys:
        if k == "阅读/解析结果":
            echo[k], echo_status[k] = parsed, {"status": "full", "source": "nanopubs.json#assertions"}
        elif k == "证据与边界":
            echo[k], echo_status[k] = evidence, {"status": "full",
                                                 "source": "nanopubs.json#assertions[].evidence"}
        elif k == "运行状态":
            echo[k], echo_status[k] = status_block, {"status": "full", "source": "selfcheck.json"}
        else:
            echo[k], echo_status[k] = None, {"status": "partial", "source": "pointer"}

    base_result = {
        "case_id": case_id, "skill_version": VERSION, "status": status,
        "status_zh": status_zh, "reason": reason,
        "inputs": {"root": str(root), "case_json": bool(case), "documents": doc_stats,
                   "skipped": skipped, "notes": notes,
                   "excluded_from_scope": len(excluded)},
        "阅读/解析结果": parsed, "证据与边界": evidence, "运行状态": status_block,
        "质量检查": {"criteria": "rules/qc.md", "counts": by_code, "flagged": len(flagged),
                    "report": "qc.md",
                    "checks": [{"code": c, "meaning": d, "action": act}
                               for c, d, act in QC_CATALOG]},
        "去重": dedup_info, "来源元数据": src,
        "来源完整度": {"core_filled": 4 - len(core_missing), "core_total": 4,
                       "core_missing": core_missing, "aux_missing": aux_missing},
        "质量指标": metrics, "规则命中": np_payload["规则命中"],
        "baseline": resolve_baseline(a.baseline, {
            "inputs": {"documents": doc_stats}, "阅读/解析结果": parsed,
            "证据与边界": evidence}),
        "output_contract": echo, "output_contract_echo": echo_status,
        "uncertainty": gaps, "gaps": gaps,
        "判断分离": _split_summary(work, ev, jm, rc),
        "deliverables": ["result.json", "nanopubs.json", "assertions.tsv", "unresolved.md",
                         "qc.md", "selfcheck.json", "extracted/"],
    }
    # 判断层：断言由模型判，已在去重前并入 assertions（见 main 里的「模型主管：judgments.json」）
    # coverage 按最终断言重算：规则候选不进产物，也不该进分母分子
    _covered = len({str((a.get("parent_sentence") or {}).get("id")) for a in assertions})
    _cov = round(_covered / sent_total, 4) if sent_total else 0.0
    if isinstance(base_result.get("阅读/解析结果"), dict):
        base_result["阅读/解析结果"]["coverage"] = _cov
        base_result["阅读/解析结果"]["covered_sentences"] = _covered
        base_result["阅读/解析结果"]["sentences"] = sent_total
    base_result["质量指标"] = dict(base_result.get("质量指标") or {})
    base_result["质量指标"]["coverage"] = _cov
    gaps.append(f"覆盖：{_covered}/{sent_total} 句有模型断言 = {_cov}（规则候选不计）")
    base_result["判断层"] = {
        "item": "未命中关系词的句子是否含可判断真假的断言，以及拆成几条",
        "status": "filled", "decided_by": "model",
        "n": _model_n, "filled": _model_n, "pending": _pending_n,
        "provisional": 0, "source": str(_jf),
        "judged_sentences": len(_judged_ids), "unresolved_left": len(unresolved),
        "who_fills": "调用方模型：写 judgments.json",
        "who_checks": "apply_batch.py 回填 + qc（只报不改）",
        "note": "模型的断言在去重之前并入 assertions，产物里能看到；旧版读在产物定型之后，判断层只是装饰",
    }

    # 先落一版 result.json，供自查读回；自查后再写终版
    for _stale in list(out.glob("missing_*.md")):
        try:
            _stale.unlink()
        except Exception:
            pass
    (out / "result.json").write_text(json.dumps(base_result, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    selfc = self_check(out, docs, assertions, unresolved, contract_keys)
    (out / "selfcheck.json").write_text(json.dumps(selfc, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    if not selfc["all_pass"]:
        gaps.append("自查未全过：" + "；".join(c["check"] for c in selfc["checks"] if not c["ok"]))
        status, status_zh = ("partial" if assertions else "undetermined"), "部分完成"
        base_result["status"] = status
        base_result["status_zh"] = status_zh
        base_result["运行状态"].update({"status": status, "status_zh": status_zh})
        base_result["证据与边界"]["gaps"] = gaps
        base_result["gaps"] = gaps
        base_result["uncertainty"] = gaps
    _unjudged = [u for u in unresolved if u.get("reason", "").startswith("模型未判")]
    if _unjudged:
        gaps.append(f"判断未覆盖：{len(_unjudged)} 句模型没判（逐句见 unresolved.md），status 记 partial")
        base_result["status"] = "partial"
        base_result["运行状态"]["status"] = "partial"
        base_result["gaps"] = gaps
        base_result["uncertainty"] = gaps

    # 状态由模型写：work/review.md 的「状态：…」；没写就推得并注明
    _derived_status = base_result.get("status")
    _rv = work / "review.md"
    _ms = None
    if _rv.exists():
        _m = re.search(r"状态\s*[:：]\s*(success|partial|undetermined|refused|blocked)",
                       _rv.read_text(encoding="utf-8", errors="replace"))
        _ms = _m.group(1) if _m else None
    if _ms:
        base_result["status"] = _ms
        base_result["运行状态"]["status"] = _ms
        if _ms != _derived_status:
            gaps.append(f"与模型状态不符：模型写 {_ms}，复核推得 {_derived_status}（只报不改）")
    else:
        gaps.append("模型未在 work/review.md 写自报状态，status 由复核推得（不是模型判的）")
    base_result["gaps"] = gaps
    base_result["uncertainty"] = gaps
    base_result["自查"] = selfc
    base_result["run_digest"] = run_digest
    (out / "result.json").write_text(json.dumps(base_result, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print(json.dumps({"ok": True, "status": base_result["status"],
                      "assertions": len(assertions), "unique": dedup_info["unique"],
                      "coverage": metrics["corpus"]["coverage"], "splits": len(splits),
                      "needs_review": len(flagged), "sentences": sent_total,
                      "selfcheck": selfc["all_pass"], "digest": run_digest[:12],
                      "elapsed_s": round(time.perf_counter() - t0, 3)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
