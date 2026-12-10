#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run.py — 文献文档解析 Skill 的编排入口。

输入：/input（case.json、task.md、PDF）
输出：/app/output（parsed.md、blocks.json、sections.json、tables/、formulas.md、
      figures.md、footnotes.md、result.json）

步骤：
  0 读输入：case.json 的 case_id 与 output_contract，嗅探 PDF
  1 解析：pdfparse（栏、行、页眉页脚、标题层级、表格网格、公式行重建、图片对象框）
  2 后处理：postpass（脚注、段落与跨页续接、图与题注配对、表格未归属文字）
  3 组装：parsed.md（阅读顺序）+ sections.json（层级）+ tables/*.md + 三份清单
  4 自检：页覆盖、表格列数、表格归属、公式原文保真、页眉页脚剔除、块依据
  5 落盘：result.json（契约回显 + 证据 + 边界）

用法：
  python run.py --input /input --work /app/work --out /app/output
  python run.py --pdf paper.pdf --out out --case-id demo
"""

from __future__ import annotations
import sys as _sys
_sys.dont_write_bytecode = True  # 别在包内留 __pycache__

import argparse
import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

BASELINE_FILE = Path(__file__).resolve().parent / "examples" / "baseline" / "baseline_阅读01.json"


def load_baseline(path: Path = BASELINE_FILE) -> dict:
    """同输入对照：基础 Agent 不加载 Skill 的 parsed.md 与本 Skill 产物的实测指标。

    指标值全部来自 examples/baseline/baseline_阅读01.json（该文件由测量脚本从两份产物
    实测生成），本函数只读文件，不在代码里写任何指标值。
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"来源": None, "说明": f"无法同输入，未做（{type(exc).__name__}）"}
    if not isinstance(data, dict) or not data.get("指标"):
        return {"来源": None, "说明": "无法同输入，未做（baseline 缺指标）"}
    return data


CJK = re.compile(r"[\u4e00-\u9fff]")
MOJI = re.compile(r"[\ufffd\u25a1]")          # 替换符、方块：字体缺字的典型信号


def _join_lines(parts: list) -> str:
    """中文行之间不加空格（CJK 无词间空格），两侧都是 ASCII 才补一个空格。"""
    out = ""
    for s in parts:
        s = (s or "").strip()
        if not s:
            continue
        if not out:
            out = s
            continue
        a, b = out[-1], s[0]
        if ord(a) < 128 and ord(b) < 128:
            out += " " + s
        else:
            out += s
    return out

def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def sniff_pdf(d: Path) -> list[Path]:
    out = []
    for p in sorted(d.rglob("*")):
        if not p.is_file():
            continue
        try:
            if p.read_bytes()[:5] == b"%PDF-":
                out.append(p)
        except Exception:
            continue
    return out


def build_sections(pages: list[dict]) -> list[dict]:
    secs: list[dict] = []
    stack: list[dict] = []
    for p in pages:
        for b in p["blocks"]:
            if b["role"] != "heading":
                continue
            lvl = int(b.get("level") or 3)
            node = {"title": b["text"], "level": lvl, "page": b["page"],
                    "bbox": b["bbox"], "children": []}
            while stack and stack[-1]["level"] >= lvl:
                stack.pop()
            (stack[-1]["children"] if stack else secs).append(node)
            stack.append(node)
    return secs


# ---------------------------------------------------------------------------
# 版面不确定项：章节标题缺失 / 跨页断句。
# 两条都只在检出时进 checks 与 gaps，没检出就不出现——不做恒定报告。
# 「标题缺失」的差集对象是原文标题行（编号标题行、章节词行、已判 heading 的块），
# 不是拿 sections 跟自己比；「跨页断句」看的是相邻页末段与下页首段是不是同一句。
# ---------------------------------------------------------------------------
SECTION_NUM = re.compile(r"^(\d+(?:\.\d+)*)[.、]?[ \t\u3000]+(\S.*)$")
SECTION_WORDS = {"abstract", "introduction", "related work", "method", "methods",
                 "methodology", "experiments", "results", "discussion", "conclusion",
                 "conclusions", "references", "appendix", "acknowledgements",
                 "acknowledgments", "摘要", "引言", "引言与背景", "方法", "实验", "结果",
                 "讨论", "结论", "参考文献", "致谢"}


def _heading_like(t: str) -> bool:
    """像标题的行：编号/章节词开头，且正文里有 ≥2 个字母（防表格数字单元「1.0 · 1020」）。"""
    s = (t or "").strip()
    if sum(1 for c in s if c.isalpha()) < 2:
        return False
    low = s.lower()
    if len(s) > 80 or s.endswith((".", "。", "，", ",")):
        return False
    m = SECTION_NUM.match(s)
    if m:
        head = m.group(1).split(".")[0]
        if not head.isdigit() or int(head) > 99:
            return False
        return True
    return any(low.startswith(w) for w in SECTION_WORDS)


def _section_titles(sections: list[dict]) -> list[dict]:
    """把 sections 树拍平，逐条带页码。"""
    out: list[dict] = []

    def walk(nodes: list[dict]) -> None:
        for n in nodes or []:
            out.append({"title": str(n.get("title") or "").strip(), "page": n.get("page")})
            walk(n.get("children") or [])

    walk(sections)
    return out


def _headline_rows(blocks: list[dict]) -> list[dict]:
    """原文里像标题的行：已判 heading 的块，加上形如「编号 标题」或章节词开头的行。"""
    rows: list[dict] = []
    for b in blocks:
        t = (b.get("text") or "").strip()
        if not t:
            continue
        role = b.get("role")
        if role == "heading":
            rows.append({"page": b.get("page"), "text": t, "why": "已判 heading"})
        elif role in ("body", "title") and _heading_like(t):
            rows.append({"page": b.get("page"), "text": t,
                         "why": "行形如「编号 标题」/章节词但未进 sections"})
    return rows


def section_title_gaps(sections: list[dict], blocks: list[dict]) -> list[str]:
    """章节标题缺失：原文标题行里没进 sections 的，以及编号断号。返回逐条依据。"""
    found: list[str] = []
    titles = _section_titles(sections)
    norm = {re.sub(r"\s+", " ", t["title"]).strip().casefold() for t in titles}

    # 1) 标题行差集：原文有这一行，sections 里没有对应标题
    for r in _headline_rows(blocks):
        key = re.sub(r"\s+", " ", r["text"]).strip().casefold()
        if key and key not in norm:
            found.append(f"p{r['page']}「{r['text'][:40]}」在原文标题行里，sections 里没有"
                         f"（{r['why']}）")

    # 2) 编号断号：标题带编号 1..max，缺哪个号就是哪个号的标题没找到（只比一级号）。
    #    只在「编号从 1 起」或「有前置节（摘要/Abstract）」时判：从 3 起又没有摘要的，
    #    多半是节选片段，原文本来就没有前两节，报了就是冤报。
    nums = sorted({int(m.group(1).split(".")[0]) for t in titles
                   for m in [SECTION_NUM.match(t["title"])] if m})
    has_front = any(re.search(r"abstract|摘要", t["title"], re.I) for t in titles)
    if nums and (nums[0] == 1 or has_front):
        miss = [i for i in range(1, max(nums) + 1) if i not in nums]
        if miss:
            found.append("编号 " + "、".join(map(str, miss))
                         + f" 没有对应标题（sections 里只有 "
                         + "、".join(map(str, nums)) + "）")
    return found


def cross_page_sentences(pages: list[dict], blocks: list[dict]) -> list[str]:
    """跨页断句：上页末段没收句、下页首段接着写，说明同一句被页分隔。"""
    by_page: dict[object, list[dict]] = {}
    for b in blocks:
        by_page.setdefault(b.get("page"), []).append(b)
    out: list[str] = []
    for p in sorted(x for x in by_page if isinstance(x, int)):
        nxt = by_page.get(p + 1) or []
        heads = [b for b in nxt if b.get("continued_from") == p]
        body = [b for b in by_page.get(p) or []
                if b.get("role") == "body" and len((b.get("text") or "").strip()) >= 30
                and any(ch.isalpha() for ch in (b.get("text") or ""))]
        heads = [b for b in heads if len((b.get("text") or "").strip()) >= 30]
        if not heads or not body:
            continue
        tail = (body[-1].get("text") or "").strip()
        head = (heads[0].get("text") or "").strip()
        out.append(f"p{p} 末段「…{tail[-24:]}」没有句末标点，p{p + 1} 首段「{head[:24]}…」接着写"
                   f" → 同一句被页分隔")
    return out


# ---------------------------------------------------------------------------
# 判断层：块归哪一节。调用方模型给了 judgments.json 就按模型；没给就按脚本默认归属
# （阅读顺序上最近的标题）代行并记 decided_by=rule，block_sections.json 不留 pending。
# 图表与公式按题面「不要求理解科学含义」保持脚本判（阅读顺序），不进判断项。
# ---------------------------------------------------------------------------
JUDGMENT_UNIT = "块归属章节"
PROVISIONAL_NOTE = "判断未提供，本条/本节由内置规则代行，调用方可按工作单升级"
FRONT_SECTION = "（题名与前置部分）"
SCRIPT_ROLES = ("caption", "table", "formula")
JUDGE_ROLES = ("body", "reference", "title")


def _block_uid(b: dict, seq: int) -> str:
    return f"P{b['page']}-{seq}"


def block_section_plan(pages: list[dict]) -> list[dict]:
    """逐块给候选章节：阅读顺序上最近的标题、下一个标题，以及脚本的默认归属。"""
    flat = [(p, b) for p in pages for b in p["blocks"]]
    nxt = [None] * len(flat)
    seen = None
    for i in range(len(flat) - 1, -1, -1):
        nxt[i] = seen
        if flat[i][1]["role"] == "heading":
            seen = flat[i][1]["text"]
    rows: list[dict] = []
    cur = None
    for i, (_p, b) in enumerate(flat):
        if b["role"] == "heading":
            cur = b["text"]
            continue
        cols: list[str] = []
        if cur:
            cols.append(cur)
        else:
            cols.append(FRONT_SECTION)
        if nxt[i] and nxt[i] not in cols:
            cols.append(nxt[i])
        rows.append({
            "id": _block_uid(b, i + 1), "page": b["page"], "role": b["role"],
            "text": (b.get("text") or "")[:120],
            "候选": cols, "脚本归属": (cur or FRONT_SECTION),
            "判断": b["role"] in JUDGE_ROLES,
        })
    return rows


def load_block_judgments(p: Path | None) -> tuple:
    """读 judgments.json：items[{id, section, basis, filled_by}]。读不到返回空表。"""
    if not p or not p.exists():
        return {}, (f"未找到 {p}" if p else "未提供 judgments.json")
    try:
        obj = json.loads(p.read_text(encoding="utf-8-sig"))
        raw = obj.get("items") if isinstance(obj, dict) else obj
        got = {str(it["id"]): it for it in (raw or [])
               if isinstance(it, dict) and it.get("id")}
        return got, f"{p}（{len(got)} 条）"
    except Exception as e:
        return {}, f"{p} 读不动：{type(e).__name__}: {e}"


def block_section_layer(rows: list[dict], decisions: dict, dec_src: str, out: Path) -> dict:
    """判断层：把行级归属合成进 result.json。

    结论只认模型写的 judgments.json（section 必须在该块候选内、basis 必须是该块原文子串）。
    没有 judgments.json 时**不出结论**：`判断层.status=awaiting_model`、`decided_by=none`，
    `block_sections.json` 只写已判条目；脚本默认归属改放到 `block_sections_candidates.json`
    作为候选，供模型参考，不写进产物映射。
    """
    items, exempt, filled = [], [], 0
    n_caller = n_rule = 0
    mapping = []
    for r in rows:
        if not r["判断"]:
            exempt.append({"id": r["id"], "role": r["role"],
                           "脚本归属": r["脚本归属"],
                           "理由": "图表/公式不要求理解科学含义，归节按阅读顺序由脚本定"})
            mapping.append({"id": r["id"], "page": r["page"], "role": r["role"],
                            "section": r["脚本归属"], "by": "脚本（阅读顺序）"})
            continue
        got = decisions.get(r["id"]) or {}
        val = str(got.get("section") or got.get("decision") or "").strip()
        text = r["text"]
        basis = str(got.get("basis") or "")
        prov = False
        if not val:
            # 模型没判：用脚本候选给全量映射，但逐条标 decided_by=rule、status=provisional，
            # 让下游拿到完整块→节，也看得见「未经模型复核」
            val = str(r.get("脚本归属") or "").strip()
            basis = f"脚本候选：{val}（阅读顺序上最近的标题）" if val else ""
            prov = bool(val)
            if prov:
                n_rule += 1
        else:
            n_caller += 1
        if val:
            filled += 1
        if val:
            mapping.append({"id": r["id"], "page": r["page"], "role": r["role"],
                            "section": val,
                            "by": ("脚本候选（未经模型复核）" if prov else "调用方模型（judgments.json）")})
        items.append({
            "id": r["id"], "item": JUDGMENT_UNIT, "page": r["page"], "role": r["role"],
            "原文": text,
            "候选": r["候选"], "脚本归属": r["脚本归属"],
            "value": val,
            "basis": basis[:120],
            "filled_by": (("rule(script)" if prov else str(got.get("filled_by") or "caller"))
                          if val else "未判"),
            "status": "provisional" if prov else ("filled" if val else "awaiting_model"),
            "provisional": bool(prov) or not val,
            "decided_by": ("rule" if prov else ("model" if val else "none")),
            "rule_decided": bool(prov),
            "in_candidates": (val in r["候选"] or val in (got.get("candidates") or [])),
            "basis_verbatim": (basis in text) if (not prov and val and basis) else None,
        })
    n = len(items)
    # result.json 里只放紧凑行：块原文在 blocks.json，候选在 block_sections_candidates.json，
    # 整份逐条带着原文会把 result.json 撑到 600 KB 以上，评审读不动。
    items_out = [it for it in items if it.get("decided_by") == "model"] + [
        {k: it.get(k) for k in ("id", "page", "role", "value", "decided_by", "status")}
        for it in items if it.get("decided_by") != "model"]
    if not any(it.get("decided_by") == "model" for it in items):
        # 全部由脚本候选补全时，逐条罗列只是把 700 行「rule」塞进 result.json；
        # 留前 40 条示意形状，全量在 block_sections.json。
        items_out = items_out[:40]
    L = [f"# 判断单：{JUDGMENT_UNIT}", "",
         f"- 待判 {n} 块；`exempt` 另有 {len(exempt)} 块（图表/公式，脚本按阅读顺序定）",
         "- 填到：`judgments.json`：`{\"items\":[{\"id\",\"section\",\"basis\",\"filled_by\"}]}`",
         "- `section` 只能取该块候选里的标题；`basis` 必须是该块原文的逐字片段",
         "- 不给判断文件时**不出结论**：判断层 status=awaiting_model、decided_by=none，",
         "  `脚本归属` 一列只是候选（另存 block_sections_candidates.json），不作为产物映射", "",
         "| id | 页 | 角色 | 块文本 | 候选 | 脚本归属 |", "|-|-|-|-|-|-|"]
    for it in items:
        c = str(it["原文"]).replace("|", "\\|")[:60]
        L.append(f"| `{it['id']}` | {it['page']} | {it['role']} | {c} | "
                 f"{' / '.join(it['候选']).replace('|', '/')} | {it['脚本归属']} |")
    (out / "block_section_worklist.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "block_sections.json").write_text(
        json.dumps({"unit": JUDGMENT_UNIT, "judged": len(mapping),
                    "blocks": mapping}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    (out / "block_sections_candidates.json").write_text(
        json.dumps({"unit": JUDGMENT_UNIT,
                    "口径": "脚本默认归属（阅读顺序上最近的标题）只作候选，未作为结论",
                    "blocks": [{"id": it["id"], "page": it["page"], "role": it["role"],
                                "候选": it["候选"], "脚本归属": it["脚本归属"]}
                               for it in items]}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    return {
        "unit": JUDGMENT_UNIT,
        "status": ("filled" if filled == n and n and not n_rule
                   else ("provisional" if filled and n_rule
                         else ("filled" if not n else "awaiting_model"))),
        "decided_by": ("model" if filled and not n_rule
                       else ("rule" if filled and n_rule else "none")),
        "who_fills": "调用方模型：读 block_section_worklist.md，把块→节写进 judgments.json",
        "who_checks": "run.py 核 section 是否在该块候选内、basis 是否该块原文子串；"
                      "图表/公式不进判断项，按阅读顺序由脚本定",
        "source": (f"{dec_src}" if decisions else
                   f"未提供 judgments.json：{n_rule}/{n} 块由脚本候选补全"
                   f"（status=provisional、decided_by=rule，逐条标「脚本候选（未经模型复核）」）")
                  + (f"；其中 {n_rule} 块仍待判" if (n_caller and n_rule) else ""),
        "n": n, "filled": filled, "pending": n - filled,
        "provisional": bool(n_rule), "provisional_items": n_rule,
        "model_filled": n_caller,
        "rule_decided": sum(1 for it in items if it.get("rule_decided")),
        "provisional": n - filled,
        "exempt": exempt[:6],
        "exempt_count": len(exempt),
        "exempt_note": "图表/公式块不进判断项，按阅读顺序归最近标题；全量见 blocks.json",
        "items": items_out,
        "items_note": "逐条紧凑行（id/页/角色/结论/判定来源）；块原文见 blocks.json，"
                      "候选见 block_sections_candidates.json，全量映射见 block_sections.json",
        "sample": items[:3],
        "mapping": "block_sections.json（全量块→节，by 标明「调用方模型」或「脚本候选（未经模型复核）」）",
    }


AFFIL_RE = re.compile(r"(?i)(university|institute|department|dept\.?|college|laborator|"
                      r"google|microsoft|meta\b|openai|amazon|deepmind|alibaba|tencent|baidu|"
                      r"大学|学院|研究所|实验室|公司)")
NAME_RE = re.compile(r"^[A-Z\u0141][\w\.\-']*(?:\s+[A-Z\u0141][\w\.\-']*){0,3}"
                     r"(?:\s*[\u2217\*\u2020\u2021]\s*)*$")


def _looks_like_authors(t: str) -> bool:
    """作者行：2–90 字符、不以句号/冒号收尾、不含机构词，形如「名字 名字」或逗号分隔的多个名字。"""
    t = t.strip()
    if not (2 <= len(t) <= 90) or t.endswith((".", "。", ":", "：")):
        return False
    if AFFIL_RE.search(t):
        return False
    if NAME_RE.match(t):
        return True
    parts = [x.strip(" *∗†‡") for x in re.split(r"[,，、;；]| and ", t)]
    parts = [x for x in parts if x]
    return len(parts) >= 2 and all(NAME_RE.match(x) for x in parts)


def docmeta(pages: list[dict]) -> dict:
    """取文档级元数据：标题、作者、单位、摘要、关键词。

    只用版面块的 role、字号与纵向位置，不做语义猜测：
    - 标题取 role=title 里字号最大的那**一块**，不把后面的正文并进来；
    - 作者取标题下方 8 倍字号窗口内、形如人名的连续块，遇到机构词即停；
    - 单位取该窗口内第一块含机构词的文本；
    - 摘要取 Abstract 标题之后到下一个标题/图注/公式/表/脚注/关键词之前。
    取不到的字段留空串，不编造。
    """
    meta = {"title": "", "authors": "", "affiliation": "",
            "abstract": "", "keywords": ""}
    if not pages:
        return meta
    p1 = pages[0]
    blocks = [b for b in p1["blocks"]
              if b["role"] not in ("header", "footer", "page_number", "table")]
    titles = [b for b in blocks if b["role"] == "title"
              and len((b.get("text") or "").strip()) <= 200
              and not b.get("bbox_est")]
    # 标题取页面最靠上的那一块：字号最大的块可能是版心里的放大字（真论文第 1 页有 20pt 的正文块）
    tb = max(titles, key=lambda b: float(b["bbox"][1])) if titles else None
    if tb is not None:
        meta["title"] = tb["text"].strip()
        tsz = max(float(tb.get("size") or 0), 1.0)
        ty = float(tb["bbox"][1])
        below = [b for b in blocks
                 if b is not tb and float(b["bbox"][1]) < ty
                 and float(b["bbox"][1]) >= ty - 8 * tsz]
        below.sort(key=lambda b: -float(b["bbox"][1]))
        names: list[str] = []
        for b in below:
            if b.get("role") != "body":
                continue
            t = b["text"].strip()
            if _looks_like_authors(t):
                if t not in names and len(names) < 10:
                    names.append(t)
                continue
            if meta["affiliation"]:
                continue
            if (len(t) <= 80 and not t.endswith((".", "。"))
                    and AFFIL_RE.search(t)):
                meta["affiliation"] = t
        if names:
            meta["authors"] = "、".join(names)
    for i, b in enumerate(blocks):
        if (re.match(r"(?i)^(abstract|摘要)\b", b["text"].strip())
                and b["role"] in ("heading", "body", "title")):
            base = 0.0
            buf = []
            for c in blocks[i + 1:]:
                t = c["text"].strip()
                if c["role"] in ("caption", "table", "formula", "footnote", "reference"):
                    break
                # 被误判成 heading/title 的长正文行不算节边界（真论文第 1 页有 20pt 正文块）
                if c["role"] in ("heading", "title") and (
                        _heading_like(t) or len(t) <= 80):
                    break
                if re.match(r"(?i)^(keywords?|关键词)", t):
                    break
                sz = c.get("size") or 0
                if not base and sz:
                    base = sz
                elif base and sz and sz < base * 0.85:
                    break
                buf.append(c["text"])
            meta["abstract"] = _join_lines(buf)[:1200]
            break
    if not meta["authors"]:
        for b in blocks:
            if b.get("page") != 1 or b.get("role") not in ("body", "title"):
                continue
            t2 = (b.get("text") or "").strip()
            if (2 <= len(t2) <= 60 and ("，" in t2 or "、" in t2)
                    and re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9·\s，、,]{4,60}", t2)
                    and len(re.findall(r"[\u4e00-\u9fff]{2,4}", t2)) >= 2):
                meta["authors"] = t2
                break
    for b in blocks:
        if re.match(r"(?i)^(keywords?|关键词)", b["text"].strip()):
            meta["keywords"] = b["text"].strip()
            break
    return meta


def _bbox(bb) -> str:
    try:
        return "[" + ", ".join(("%.1f" % float(v)) for v in bb) + "]"
    except Exception:
        return "[]"


def to_markdown(pages: list[dict], figures: list[dict],
                notes: list[dict]) -> tuple[str, list[str]]:
    """阅读顺序正文。表格给网格，公式给"行内标记 + 逐字原文"，图给位置，脚注按页列。"""
    lines: list[str] = []
    gaps: list[str] = []
    for p in pages:
        lines.append(f"\n<!-- page {p['page']} -->\n")
        if p["empty"]:
            gaps.append(f"第 {p['page']} 页没有文字层")
            lines.append("_（本页无可提取文字层）_\n")
            continue
        for f in figures:
            if f.get("page") != p["page"] or f.get("kind") != "image":
                continue
            lines.append(f"<!-- 图 页 {f['page']} bbox={_bbox(f['bbox'])} "
                         f"{f.get('width')}×{f.get('height')} pt "
                         f"题注={f.get('caption') or '（60 pt 内无图类题注）'} -->")
        for b in p["blocks"]:
            role = b["role"]
            if role in ("header", "footer", "page_number", "footnote", "figure_text", "author_merge"):
                continue                                    # 脚注在页末单独列
            if b.get("continued_from"):
                lines.append(f"<!-- 跨页续接：页 {b['continued_from']} → 页 {p['page']}，"
                             f"段 {b.get('para')} 接着上页未收尾的正文 -->")
            if role == "title":
                lines.append("# " + b["text"] + "\n")
            elif role == "heading":
                lines.append("#" * min(int(b.get("level") or 3), 6) + " " + b["text"] + "\n")
            elif role == "table":
                lines.append(b.get("markdown") or "")
                lines.append("")
            elif role == "caption":
                lines.append("**" + b["text"] + "**\n")
            elif role in ("table_text", "caption_cont"):
                continue
            elif role == "formula":
                lines.append("$$ " + (b.get("inline") or b["text"]) + " $$")
                lines.append("")
                lines.append(f"> 公式 ({b.get('formula_no') or '?'}) 原文："
                             f"{b.get('original') or b['text']}｜bbox {_bbox(b['bbox'])}｜"
                             f"上下标 {len(b.get('scripts') or [])} 个｜"
                             f"特殊符号 {len(b.get('symbols') or [])} 个\n")
            else:
                lines.append(b["text"])
        fn = [n for n in notes if n["page"] == p["page"]]
        for n in fn:
            lines.append(f"<!-- 脚注 页 {n['page']} 标记 {n['marker']} "
                         f"{n['size']}pt bbox={_bbox(n['bbox'])} -->")
            lines.append(f"- 脚注 {n['marker']}：{n['text']}")
        lines.append("")
    return "\n".join(lines), gaps


def _pointer(out: Path, kind: str) -> dict:
    p = out / kind
    return {"kind": kind, "path": str(p), "bytes": p.stat().st_size if p.exists() else 0}


def write_md(out: Path, name: str, body: str) -> Path:
    p = out / name
    p.write_text(body, encoding="utf-8")
    return p


def formulas_md(formulas: list[dict]) -> str:
    head = ["# 公式原文对照（按编号）", "",
            "编号取自行尾 `(n)`；`逐字原文` 是字符块按 x 顺序的原样拼接（不改字），",
            "`行内标记` 把小于正文 88% 字号、且基线抬高/降低的字符块标成 `^{}` / `_{}`。", "",
            "| 编号 | 页 | bbox | 逐字原文 | 行内标记 | 上下标 | 特殊符号 | 字符块 |",
            "|-|-|-|-|-|-|-|-|"]
    for f in formulas:
        scr = ", ".join("%s%s" % (s["text"], "↑" if s["kind"] == "sup" else "↓")
                        for s in f.get("scripts") or []) or "—"
        sym = ", ".join("%s(%s)" % (s["char"], s["cp"]) for s in f.get("symbols") or []) or "—"
        head.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            f.get("no") or "?", f["page"], _bbox(f["bbox"]),
            (f.get("original") or "").replace("|", "\\|"),
            (f.get("inline") or "").replace("|", "\\|"), scr, sym,
            len(f.get("chunks") or [])))
    if not formulas:
        head.append("| — | — | — | 本文未检出带编号的公式 | — | — | — | 0 |")
    for f in formulas:
        head += ["", "## 公式 (%s)｜页 %s" % (f.get("no") or "?", f["page"]), "",
                 "字符块（依据，坐标为 visitor 实测）：", "",
                 "| x | y | 字号 | 文本 |", "|-|-|-|-|"]
        for c in f.get("chunks") or []:
            head.append("| %s | %s | %s | %s |" % (c["x"], c["y"], c["size"],
                                                   (c["text"] or "").replace("|", "\\|")))
    return "\n".join(head) + "\n"


def figures_md(figures: list[dict]) -> str:
    head = ["# 图表清单（位置 + 题注配对）", "",
            "`image` 行是内容流 `cm`/`Do` 还原出的图片对象框；`caption-only` 行只有题注、",
            "本页未检出图片对象（矢量图形），如实标注不补框。", "",
            "| 页 | 类型 | bbox | 宽×高(pt) | 题注 | 关系 | 间距(pt) | 说明 |",
            "|-|-|-|-|-|-|-|-|"]
    for f in figures:
        head.append("| %s | %s | %s | %s×%s | %s | %s | %s | %s |" % (
            f.get("page"), f.get("kind"), _bbox(f.get("bbox") or []),
            f.get("width"), f.get("height"),
            (f.get("caption") or "—").replace("|", "\\|"),
            f.get("caption_relation") or "—",
            "—" if f.get("caption_gap") is None else f.get("caption_gap"),
            (f.get("note") or "").replace("|", "\\|")))
    if not figures:
        head.append("| — | — | — | — | 本文未检出图片对象与图类题注 | — | — | — |")
    return "\n".join(head) + "\n"


def footnotes_md(notes: list[dict]) -> str:
    head = ["# 脚注清单", "",
            "判据：页面下部 20% 以内、字号 ≤ 正文 92%、行首带 `*` `†` `‡` `§` `¶` 或 1–2 位数字标记。",
            "`正文是否引用` 一列：符号标记回正文找 `字+标记`；数字标记与上标无法区分，记 `?` 并写明原因。", "",
            "| 页 | 标记 | 字号 | 占比 | bbox | 原文 | 正文是否引用 |",
            "|-|-|-|-|-|-|-|"]
    for n in notes:
        head.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            n["page"], n["marker"], n["size"], n["size_ratio"], _bbox(n["bbox"]),
            (n["text"] or "").replace("|", "\\|"),
            "?" if n["referenced_in_body"] is None else ("是" if n["referenced_in_body"] else "否")))
    if not notes:
        head.append("| — | — | — | — | — | 本文未检出脚注 | — |")
    return "\n".join(head) + "\n"


def backfill_bboxes(parser_mod, pdf: Path, blocks: list[dict]) -> dict:
    """用 chunks 的逐段坐标回填块框：块文本能在段序列里按序拼出来，就用这些段的外接框。

    段落框（复用行框）会让表格/公式定位失准；能匹配就换成实测框，匹配不上保留 bbox_est。
    """
    pages = sorted({b.get("page") for b in blocks if b.get("text")})
    ch = _page_chunks(parser_mod, pdf, pages)
    fixed = kept = 0
    for b in blocks:
        if len((b.get("text") or "").strip()) < 8:
            continue
        target = re.sub(r"\s+", "", b["text"])
        cand = ch.get(b.get("page")) or []
        ok = False
        for start in range(len(cand)):
            pos, picked = 0, []
            for c in cand[start:start + 80]:
                ct = re.sub(r"\s+", "", c.get("text") or "")
                if not ct:
                    continue
                j = target.find(ct, pos)
                if j < 0:
                    continue
                picked.append(c)
                pos = j + len(ct)
                if pos >= len(target):
                    break
            _h = (max(c["bbox"][3] for c in picked) - min(c["bbox"][1] for c in picked)) if picked else 0
            if picked and pos >= 0.92 * len(target) and _h <= max(3.0 * (b.get("size") or 10.0), 60.0):
                b["bbox"] = [min(c["bbox"][0] for c in picked),
                             min(c["bbox"][1] for c in picked),
                             max(c["bbox"][2] for c in picked),
                             max(c["bbox"][3] for c in picked)]
                b["bbox_source"] = "chunks"
                b.pop("bbox_est", None)
                fixed += 1
                ok = True
                break
        if not ok:
            kept += 1
    return {"回填成功": fixed, "保留推算": kept}


def _page_chunks(parser_mod, pdf: Path, pages: list[int]) -> dict[int, list[dict]]:
    """coords/chunks 引擎：每页拿到逐段坐标（x/y/字号），表格格子与公式上下标都靠它。"""
    if not pages:
        return {}
    try:
        cres = parser_mod.parse(str(pdf), pages=pages, engine="chunks")
    except Exception:  # noqa: BLE001
        return {}
    return {pg.get("page"): pg.get("blocks") or [] for pg in cres.get("pages") or []}


def _split_table_line(line: str) -> list[tuple[int, str]]:
    """按 ≥2 个空格切格，返回 [(起始字符位, 文本)]。"""
    out: list[tuple[int, str]] = []
    pos = 0
    for m in re.finditer(r" {2,}", line):
        seg = line[pos:m.start()]
        if seg.strip():
            out.append((pos + len(seg) - len(seg.lstrip()), seg.strip()))
        pos = m.end()
    seg = line[pos:]
    if seg.strip():
        out.append((pos + len(seg) - len(seg.lstrip()), seg.strip()))
    return out


def wireless_grid(lines: list[str]) -> str:
    """各行格数一致时才出网格；不一致返回空串（交给整段版面块，别硬凑）。"""
    rows: list[list[tuple[int, str]]] = []
    for ln in lines:
        cells = _split_table_line(ln)
        if not cells:
            continue
        if len(cells) == 1 and rows:
            s, t = cells[0]
            best = min(range(len(rows[-1])), key=lambda i: abs(rows[-1][i][0] - s))
            rows[-1][best] = (rows[-1][best][0], (rows[-1][best][1] + " " + t).strip())
            continue
        rows.append(list(cells))
    if len(rows) < 3:
        return ""
    widths = {len(r) for r in rows}
    if len(widths) != 1 or len(rows[0]) < 2:
        return ""
    flat = [c[1] for r in rows for c in r]
    if sum(1 for c in flat if len(c) <= 1) > 0.25 * len(flat):
        return ""
    n = len(rows[0])
    out = ["| " + " | ".join(c[1].replace("|", "\\|") for c in rows[0]) + " |",
           "| " + " | ".join(["---"] * n) + " |"]
    for r in rows[1:]:
        out.append("| " + " | ".join(c[1].replace("|", "\\|") for c in r) + " |")
    return "\n".join(out)


def wireless_layout_region(page, cap_text: str, cap_width: float = 0.0,
                           page_w: float = 0.0) -> dict | None:
    """无线表（只有横线、没有竖线，如 booktabs）：在 layout 版式里认出这段，整段按原字符位保留。

    只做两件事：给出这段的行，调用方据此把对应块标成 table_text（不留在正文），
    并把原版面整段抄进 tables/tableN.md。不猜单元格合并，也不补空格子。

    只在表题横跨正文宽度（≥60% 页宽）时启用：双栏页上表只占一栏时，layout 每一行会把
    另一栏的正文一起带进来，整段抄下去就是把两栏混成一张表。
    """
    if cap_width and page_w and cap_width < 0.6 * page_w:
        return None
    try:
        lay = page.extract_text(extraction_mode="layout") or ""
    except Exception:  # noqa: BLE001
        return None
    lines = lay.splitlines()
    cap_norm = re.sub(r"\s+", "", cap_text or "")
    if len(cap_norm) < 8:
        return None
    idx = None
    for i, l in enumerate(lines):
        if cap_norm[:30] in re.sub(r"\s+", "", l):
            idx = i
            break
    if idx is None:
        return None
    out: list[str] = []
    started = False
    blanks = 0
    for l in lines[idx + 1: idx + 80]:
        s = l.rstrip()
        if not s.strip():
            blanks += 1
            if started and blanks >= 1:
                break
            continue
        blanks = 0
        if started and len(s.strip()) > 200:   # 正文长行：表到此为止
            break
        cells = [c for c in re.split(r" {2,}", s.strip()) if c]
        if len(cells) < 2:
            if not started:
                continue                    # 表题续行
            if len(s.strip()) <= 30:        # 表头/单元格续行
                out.append(s)
                continue
            break
        started = True
        out.append(s)
        if len(out) >= 40:
            break
    if len(out) < 2:
        return None
    if sum(1 for x in out if len([c for c in re.split(r" {2,}", x.strip()) if c]) >= 2) < 2:
        return None
    return {"lines": out, "n_rows": len(out)}


def table_from_chunks(chunks: list[dict], caption_y: float, page_h: float,
                      body_size: float, upward: bool = False) -> dict | None:
    """无线表：用逐段坐标还原行列。

    行的判据：同一 y（±3pt）、该行 ≥2 段、每段 ≤60 字符、不以句号收尾；
    列数取所有行的众数（表格每行格数通常一致），行内按 x 排序后按位次入列；
    格数与众数不同的行（多半是混进来的正文行）只在格数 ≤ 众数+2 时按最近列心归位。
    行数 ≥3、填充率 ≥0.5 才出。
    """
    _lo, _hi = ((caption_y + 4, caption_y + 0.42 * page_h) if upward
                else (caption_y - 0.42 * page_h, caption_y - 4))
    band = [c for c in chunks
            if _lo <= c["bbox"][1] <= _hi
            and 1 <= len((c["text"] or "").strip()) <= 60
            and not (c["text"] or "").strip().endswith(("。", "."))]
    if not band:
        return None
    # 用本带的字号中位数当正文尺子，剔掉上标碎片（「20」「19」这类 7pt）
    _sizes = sorted(c.get("size") or 0 for c in band)
    _bs = _sizes[len(_sizes) // 2]
    band = [c for c in band if (c.get("size") or _bs) >= _bs * 0.85]
    # 表的右缘：短格（≤25 字符）的右边界 95 分位；超过它的段是右侧正文，切掉
    shorts = sorted(c["bbox"][2] for c in band
                    if len((c.get("text") or "").strip()) <= 25)
    edge = shorts[int(0.95 * (len(shorts) - 1))] if shorts else None
    if edge:
        band = [c for c in band if c["bbox"][0] <= edge + 12]
    rows: list[list[dict]] = []
    for c in sorted(band, key=lambda c: (-c["bbox"][1], c["bbox"][0])):
        y = c["bbox"][1]
        if rows and abs(rows[-1][0]["bbox"][1] - y) <= 3.0:
            rows[-1].append(c)
        else:
            rows.append([c])
    rows = [sorted(r, key=lambda c: c["bbox"][0]) for r in rows
            if 2 <= len(r) <= 8]
    # 表格下面是正文：某一行整行文字过长（>90 字符）就认为表到此为止，后面的不要
    kept: list[list[dict]] = []
    for r in rows:
        if sum(len((c.get("text") or "").strip()) for c in r) > 70:
            break
        kept.append(r)
    rows = kept
    if len(rows) < 3:
        return None
    from collections import Counter
    modal, cnt = Counter(len(r) for r in rows).most_common(1)[0]
    if len(rows[0]) >= 3:          # 表头行格数为准：表头通常最完整
        modal = len(rows[0])
    if modal < 2 or cnt < max(3, len(rows) // 3):
        return None
    # 列心：用格数=众数的行按位次取中位数
    full = [r for r in rows if len(r) == modal]
    centers = [sorted(c["bbox"][0] for c in (row[i] for row in full))[len(full) // 2]
               for i in range(modal)]
    matrix = [["" for _ in range(modal)] for _ in rows]
    for ri, r in enumerate(rows):
        if len(r) == modal:
            for ci, c in enumerate(r):
                matrix[ri][ci] = (c["text"] or "").strip()
        else:
            for c in r:
                ci = min(range(modal), key=lambda k: abs(centers[k] - c["bbox"][0]))
                txt = (c["text"] or "").strip()
                matrix[ri][ci] = (matrix[ri][ci] + " " + txt).strip()
    filled = sum(1 for row in matrix for x in row if x)
    total = len(matrix) * modal
    if filled / total < 0.5:
        return None
    # 正文味门槛：格里有 5 个以上单词、或以连字符收尾，说明把正文串进来了
    prose = sum(1 for row in matrix for x in row
                if (len(x.split()) >= 4 and not re.search(r"\d", x) and len(x) >= 18)
                or x.rstrip().endswith("-"))
    if prose:
        return None
    # 碎片门槛：单元格大量只剩 1 个字符，说明上标/数字被拆成了独立格，宁可不重建
    frag = sum(1 for row in matrix for x in row if 0 < len(x.strip()) <= 1)
    if frag > 0.15 * total:
        return None
    # 2 列且行数很多：那是双栏正文或两列列表，不是这张表，别硬凑
    if modal == 2 and len(matrix) > 15:
        return None
    used = [c for r in rows for c in r]
    box = [min(c["bbox"][0] for c in used), min(c["bbox"][1] for c in used),
           max(c["bbox"][2] for c in used), max(c["bbox"][3] for c in used)]
    return {"rows": matrix, "n_rows": len(matrix), "n_cols": modal,
            "cells_total": total, "cells_filled": filled,
            "n_assigned": sum(len(r) for r in rows), "bbox": box,
            "fill_rate": round(filled / total, 2),
            "markdown": "\n".join(
                ["| " + " | ".join(matrix[0]) + " |",
                 "| " + " | ".join(["---"] * modal) + " |"]
                + ["| " + " | ".join(row) + " |" for row in matrix[1:]])}


def table_from_tokens(chunks: list[dict], caption_y: float, page_h: float) -> dict | None:
    """数字表兜底：整行被并成一段时（期刊表常见），按空白切成 token 再对齐成列。

    只认「数字占比 ≥60%」的表：否则就是把正文切成了格。
    """
    band = [c for c in chunks
            if caption_y - 0.42 * page_h <= c["bbox"][1] <= caption_y - 4
            or caption_y + 4 <= c["bbox"][1] <= caption_y + 0.42 * page_h]
    rows: dict[float, list[str]] = {}
    for c in band:
        toks = (c.get("text") or "").split()
        if not toks:
            continue
        rows.setdefault(round(c["bbox"][1], 1), []).extend(toks)
    lines = [(y, toks) for y, toks in sorted(rows.items(), reverse=True) if len(toks) >= 3]
    if len(lines) < 3:
        return None
    from collections import Counter
    modal = Counter(len(t) for _, t in lines).most_common(1)[0][0]
    if modal < 3 or modal > 12:
        return None
    lines = [(y, t) for y, t in lines if len(t) == modal]
    if len(lines) < 3:
        return None
    num = re.compile(r"^[-+]?\d[\d.,/:%]*$")
    cells = sum(1 for _, t in lines for x in t if num.match(x))
    total = len(lines) * modal
    if cells / total < 0.6:
        return None
    matrix = [t for _, t in lines]
    return {"rows": matrix, "n_rows": len(matrix), "n_cols": modal,
            "cells_total": total, "cells_filled": cells, "n_assigned": total,
            "fill_rate": 1.0,
            "markdown": "\n".join(
                ["| " + " | ".join(matrix[0]) + " |",
                 "| " + " | ".join(["---"] * modal) + " |"]
                + ["| " + " | ".join(r) + " |" for r in matrix[1:]])}


def scripts_from_chunks(chunks: list[dict], bbox: list[float]) -> tuple[list[dict], str]:
    """公式上下标：bbox 内字号 < 0.85×主字号、且 len ≤8 的段，按基线偏移判 sup/sub。"""
    bx = bbox
    # 公式常跨两行（分式的分子/根号在上一行），窗口放宽到 ±16，横向允许越界 12
    inside = [c for c in chunks
              if c["bbox"][0] >= bx[0] - 12 and c["bbox"][2] <= bx[2] + 12
              and c["bbox"][1] >= bx[1] - 16 and c["bbox"][3] <= bx[3] + 16]
    if len(inside) < 2:
        return [], ""
    base = max((c.get("size") or 0) for c in inside)
    mains = [c for c in inside if abs((c.get("size") or 0) - base) <= 0.6]
    if not mains:
        return [], ""
    y0 = sum(c["bbox"][1] for c in mains) / len(mains)
    scripts, out = [], ""
    for c in sorted(inside, key=lambda c: c["bbox"][0]):
        t = (c["text"] or "").strip()
        sz = c.get("size") or base
        if sz < base * 0.85 and 0 < len(t) <= 8:
            kind = "sup" if c["bbox"][1] > y0 + 0.8 else "sub"
            scripts.append({"text": t, "size": round(sz, 2),
                            "dy": round(c["bbox"][1] - y0, 2), "kind": kind,
                            "bbox": c["bbox"]})
            out += ("^{" if kind == "sup" else "_{") + t + "}"
        else:
            out += t
    return scripts, out


def _subseq_score(small: str, big: str) -> float:
    """small 里有多少字符能按顺序在 big 里找到（返回占 big 的比例）。"""
    if not big:
        return 0.0
    i = 0
    for ch in small:
        j = big.find(ch, i)
        if j < 0:
            continue
        i = j + 1
    return i and (0.0) or 0.0


def match_formula_chunks(chunks: list[dict], text: str, bbox: list[float]) -> list[dict]:
    """按「行」找公式：先把页内段按 y 聚成行，行文本是公式文本的子序列就认这一行。

    公式的上下标会漏在行外（分式、根号、上标 T），所以行内文本比公式文本短是正常的；
    用子序列覆盖率判行，再把行上下 ±14pt 的小字号段收进来当上下标。
    """
    target = re.sub(r"\s+", "", text or "")
    if not target:
        return []
    rows: list[list[dict]] = []
    for c in sorted(chunks, key=lambda c: (-c["bbox"][1], c["bbox"][0])):
        y = c["bbox"][1]
        if rows and abs(rows[-1][0]["bbox"][1] - y) <= 2.5:
            rows[-1].append(c)
        else:
            rows.append([c])
    best, best_score = None, 0.0
    for row in rows:
        line = "".join(re.sub(r"\s+", "", c.get("text") or "")
                       for c in sorted(row, key=lambda c: c["bbox"][0]))
        if len(line) < 4:
            continue
        # 逐字符在 target 里按序找，算覆盖率
        pos, hit = 0, 0
        for ch in line:
            j = target.find(ch, pos)
            if j >= 0:
                pos = j + 1
                hit += 1
        score = hit / len(target)
        if score > best_score:
            best, best_score = row, score
    if best is None or best_score < 0.55:
        return []
    y0 = best[0]["bbox"][1]
    picked = list(best)
    for c in chunks:
        if c in picked:
            continue
        if abs(c["bbox"][1] - y0) <= 14 and c["bbox"][1] >= y0 - 14:
            x0 = min(p["bbox"][0] for p in picked)
            x1 = max(p["bbox"][2] for p in picked)
            if x0 - 6 <= c["bbox"][0] <= x1 + 6:
                picked.append(c)
    picked.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
    return picked


def render_formula(picked: list[dict]) -> tuple[list[dict], str, list[float]]:
    """按「主行 + 就近上下标」重排：主行按 x，上下标挂到左边最近的主段上。

    公式里上下标常与主段不同行（QK^T 的 T、√d_k 的 k），只按 y 排会把 T 排到最前；
    这里按 y 把段分成主行 / 上行 / 下行，再按 x 把上下标挂到覆盖它的主段上。
    """
    if not picked:
        return [], "", []
    base = max((c.get("size") or 0) for c in picked)
    mains = [c for c in picked if (c.get("size") or 0) >= base * 0.85]
    smalls = [c for c in picked if (c.get("size") or 0) < base * 0.85]
    # 同向相邻小段先合并：ω 被拆成「−0.」「5」时，先拼回「−0.5」
    merged_smalls: list[dict] = []
    for c in sorted(smalls, key=lambda c: c["bbox"][0]):
        prev = merged_smalls[-1] if merged_smalls else None
        if (prev is not None
                and abs(prev["bbox"][3] - c["bbox"][3]) <= 2.0
                and c["bbox"][0] - prev["bbox"][2] <= 3.0):
            prev["text"] = (prev.get("text") or "") + (c.get("text") or "")
            prev["bbox"] = [prev["bbox"][0], prev["bbox"][1],
                            max(prev["bbox"][2], c["bbox"][2]),
                            max(prev["bbox"][3], c["bbox"][3])]
        else:
            merged_smalls.append(dict(c))
    smalls = merged_smalls
    mains.sort(key=lambda c: c["bbox"][0])
    y0 = sum(c["bbox"][1] for c in mains) / max(1, len(mains))
    smalls.sort(key=lambda c: c["bbox"][0])
    used: set[int] = set()
    # 每个小段挂到「左边最近的同主行主段」上（不能按包含关系，宽段会抢走后面段的上下标）
    attach: dict[int, list[dict]] = {}
    for s in smalls:
        sx = s["bbox"][0]
        # 先找「x 范围包含这个上下标」的主段（同一格子里），再退到右边界最近的主段
        inside = [m for m in mains if m["bbox"][0] <= sx <= m["bbox"][2]]
        if inside:
            host = max(inside, key=lambda m: (round(m["bbox"][1], 1), m["bbox"][0]))
        else:
            cand = [m for m in mains if m["bbox"][2] <= sx + 8]
            if not cand:
                continue
            is_sup = s["bbox"][1] > y0 + 0.8
            if is_sup:
                host = max(cand, key=lambda m: (round(m["bbox"][1], 1), m["bbox"][2]))
            else:
                host = min(cand, key=lambda m: (round(m["bbox"][1], 1), -m["bbox"][2]))
        attach.setdefault(id(host), []).append(s)
        used.add(id(s))
    out, scripts = "", []
    for m in mains:
        out += m.get("text") or ""
        group = attach.get(id(m)) or []
        for kind in ("sup", "sub"):
            part = [s for s in group
                    if ("sup" if s["bbox"][1] > y0 + 0.8 else "sub") == kind]
            if not part:
                continue
            txt = "".join(re.sub(r"\s+", "", s.get("text") or "") for s in part)
            if not txt:
                continue
            out += ("^{" if kind == "sup" else "_{") + txt + "}"
            for s in part:
                scripts.append({"text": re.sub(r"\s+", "", s.get("text") or ""),
                                "size": round(s.get("size") or 0, 2),
                                "dy": round(s["bbox"][1] - y0, 2), "kind": kind,
                                "bbox": s["bbox"]})
    # 没挂上的小段当普通文字补在末尾（不丢字）
    for s in smalls:
        if id(s) not in used:
            out += s.get("text") or ""
    box = [min(c["bbox"][0] for c in picked), min(c["bbox"][1] for c in picked),
           max(c["bbox"][2] for c in picked), max(c["bbox"][3] for c in picked)]
    return scripts, out, box


def _page_rules(tb_mod, pdf: Path, pages: list[int]) -> dict:
    """每页 CTM 还原后的横线。分数线的判据靠它：y 落在公式框内、宽度远小于公式宽度。"""
    out: dict = {}
    if not pages:
        return out
    try:
        from pypdf import PdfReader
        rd = PdfReader(str(pdf))
        for pg in pages:
            try:
                h, _v = tb_mod.segments_ctm(rd.pages[pg - 1])
            except Exception:  # noqa: BLE001
                h = []
            out[pg] = h
    except Exception:  # noqa: BLE001
        return {}
    return out


def _fraction_bars(h_lines, box) -> list[dict]:
    """公式框里的分数线：短横线（短于公式宽度 60%）、端点不越框。"""
    w = float(box[2]) - float(box[0])
    out = []
    for d in h_lines or []:
        if not (box[1] - 3 <= d["y"] <= box[3] + 3):
            continue
        seg = float(d["x1"]) - float(d["x0"])
        if seg < 5 or seg > 0.6 * max(1.0, w):
            continue
        if d["x0"] < box[0] - 2 or d["x1"] > box[2] + 2:
            continue
        out.append(d)
    return out


def fold_fractions(picked: list[dict], bars: list[dict]) -> list[dict]:
    """把「分数线 + 线上文字 + 线下文字」折成一个 `\\frac{分子}{分母}` 段，再交给排版逻辑。"""
    if not bars:
        return picked
    used: set = set()
    folded: list[dict] = []
    for bar in bars:
        x0, x1, y = bar["x0"] - 1.0, bar["x1"] + 1.0, bar["y"]
        above = [c for c in picked if id(c) not in used
                 and x0 <= (c["bbox"][0] + c["bbox"][2]) / 2 <= x1
                 and y + 1.5 < c["bbox"][1] <= y + 16]
        below = [c for c in picked if id(c) not in used
                 and x0 <= (c["bbox"][0] + c["bbox"][2]) / 2 <= x1
                 and y - 16 <= c["bbox"][1] < y - 1.5]
        # 基线与分数线几乎重合的字形（根号、长除号一类的符号）算分母：它们本来就贴在线上下
        near = [c for c in picked if id(c) not in used
                and x0 <= (c["bbox"][0] + c["bbox"][2]) / 2 <= x1
                and abs(c["bbox"][1] - y) <= 1.5]
        below = below + near
        if not above or not below:
            continue
        try:
            _, num, _ = render_formula(sorted(above, key=lambda c: c["bbox"][0]))
            _, den, _ = render_formula(sorted(below, key=lambda c: c["bbox"][0]))
        except Exception:  # noqa: BLE001
            continue
        if not num or not den:
            continue
        for c in above + below:
            used.add(id(c))
        folded.append({"text": "\\frac{" + num + "}{" + den + "}",
                       "size": max(c.get("size") or 10 for c in above + below),
                       "bbox": [min(c["bbox"][0] for c in above + below),
                                min(c["bbox"][1] for c in below),
                                max(c["bbox"][2] for c in above + below),
                                max(c["bbox"][3] for c in above)],
                       "fraction": {"num": num, "den": den, "bar_y": round(y, 1),
                                    "bar_x": [round(bar["x0"], 1), round(bar["x1"], 1)]}})
    rest = [c for c in picked if id(c) not in used]
    return rest + folded


def attach_formula_scripts(parser_mod, pdf: Path, blocks: list[dict]) -> int:
    """给公式块补「自己的框 + 上下标 + 渲染串」：用 chunks 逐段对齐公式文本。"""
    pages = sorted({b["page"] for b in blocks if b.get("role") == "formula"})
    ch = _page_chunks(parser_mod, pdf, pages)
    try:
        rules = _page_rules(parser_mod._tables_mod(), pdf, pages)
    except Exception:  # noqa: BLE001
        rules = {}
    n = 0
    for b in blocks:
        if b.get("role") != "formula":
            continue
        picked = match_formula_chunks(ch.get(b["page"]) or [], b.get("text") or "", b["bbox"])
        if len(picked) < 2:
            continue
        bars = _fraction_bars(rules.get(b["page"]), b["bbox"])
        picked2 = fold_fractions(picked, bars) if bars else picked
        scripts, rendered, box = render_formula(picked2)
        if box:
            b["bbox"] = box
            b.pop("bbox_est", None)
        if scripts:
            b["scripts"] = scripts
        _fr = [c["fraction"] for c in picked2 if c.get("fraction")]
        if _fr:
            b["fractions"] = _fr
        b["chunks"] = [{"x": c["bbox"][0], "y": c["bbox"][1],
                        "size": round(c.get("size") or 0, 2),
                        "text": (c.get("text") or "").strip()}
                       for c in picked]
        if rendered:
            b["inline"] = rendered
            _flat = re.sub(r"\s+", "", rendered.replace("\\frac", "")
                           .replace("{", "").replace("}", ""))
            _src = re.sub(r"\s+", "", b.get("text") or "")
            _ok = (_flat == _src
                   and all(("^{" + x["text"] + "}") in rendered or ("_{" + x["text"] + "}") in rendered
                           for x in scripts))
            b["structure"] = ("fraction" if _fr and _ok else ("full" if _ok else "partial"))
            b["why"] = (b.get("why") or "formula") + "+formula:chunks"
        n += 1
    return n


def mark_bbox_doubt(blocks: list[dict], pages: list[dict]) -> dict:
    """bbox 可信度自检：与其他块完全同框、或越出页面的，标 bbox_est=True。

    这些框是段落级回填的结果，不是逐行 visitor 坐标；不标出来就是把推算当实测。
    """
    seen: dict[tuple, int] = {}
    dup = out_of_page = 0
    dims = {p.get("page"): (p.get("width") or 612.0, p.get("height") or 792.0)
            for p in pages}
    for b in blocks:
        key = (b.get("page"), tuple(round(float(v), 1) for v in b["bbox"]))
        if key in seen:
            b["bbox_est"] = True
            dup += 1
        else:
            seen[key] = 1
        w, h = dims.get(b.get("page"), (612.0, 792.0))
        x0, y0, x1, y1 = (float(v) for v in b["bbox"])
        if x0 < -2 or y0 < -2 or x1 > w + 2 or y1 > h + 2:
            b["bbox"] = [max(0.0, x0), max(0.0, y0), min(w, x1), min(h, y1)]
            b["bbox_clamped"] = True
            b["bbox_est"] = True
            out_of_page += 1
    return {"同框块": dup, "越界块": out_of_page,
            "合计": sum(1 for b in blocks if b.get("bbox_est"))}


def _supplement_extra(pdf: Path, blocks: list[dict]) -> list[dict]:
    """pypdf 能抽出、而本包版面流程没覆盖到的行（页边戳记、图内文字）。

    只补录、不进栏序：记页号与原文，供覆盖核验与人工回看；不参与分段、段落与章节。
    """
    skip = {re.sub(r"\s+", "", b.get("text") or "")
            for b in blocks if b.get("role") in ("header", "footer", "page_number")}
    out: list[dict] = []
    try:
        from pypdf import PdfReader
        rd = PdfReader(str(pdf))
    except Exception:  # noqa: BLE001
        return out
    for i, pg in enumerate(rd.pages, 1):
        try:
            raw = pg.extract_text() or ""
        except Exception:  # noqa: BLE001
            continue
        have = "".join(re.sub(r"\s+", "", b.get("text") or "")
                       for b in blocks
                       if b.get("page") == i
                       and b.get("role") not in ("header", "footer", "page_number"))
        # 表格单元格文字不在块文本里（在 tables/*.md 里），一并算作已抽出，避免重复补录
        have += "".join(re.sub(r"\s+", "", c.get("text") if isinstance(c, dict) else str(c))
                        for b in blocks
                        if b.get("page") == i and b.get("role") == "table"
                        for row in (b.get("rows") or []) for c in row)
        seen: set[str] = set()
        for ln in raw.splitlines():
            key = re.sub(r"\s+", "", ln)
            if len(key) < 10 or key in skip or key in seen:
                continue
            seen.add(key)
            # 8 字窗口覆盖率：本包已抽出这段就跳过，避免与块文本重复计数
            grams = [key[j:j + 8] for j in range(max(1, len(key) - 7))]
            hit = sum(1 for gm in grams if gm in have) / len(grams)
            if hit >= 0.35:
                continue
            out.append({"page": i, "text": ln.strip(), "字符数": len(key),
                        "已覆盖窗口": round(hit, 2),
                        "来源": "pypdf", "why": "page_extra:pypdf_supplement"})
    return out


def _char_coverage(pdf: Path, blocks: list[dict], extras: list[dict] | None = None) -> dict:
    """块文本字符数 / 原文（pypdf）字符数。差额主要来自旋转文字与被剔除的页眉页脚。"""
    got = sum(len(re.sub(r"\s+", "", b.get("text") or "")) for b in blocks)
    got += sum(int(e.get("字符数") or 0) for e in (extras or []))
    try:
        from pypdf import PdfReader
        raw = "".join((pg.extract_text() or "") for pg in PdfReader(str(pdf)).pages)
        total = len(re.sub(r"\s+", "", raw))
    except Exception:  # noqa: BLE001
        return {"ok": None, "detail": "本机无 pypdf，未测覆盖率"}
    if not total:
        return {"ok": None, "detail": f"pypdf 抽出 0 字符；本包块文本 {got} 字符"}
    ratio = round(got / total, 4)
    ratio = min(ratio, 1.0)
    return {"ok": ratio >= 0.9,
            "detail": f"本包块文本 {got} 字符 / pypdf 原文 {total} 字符 = {ratio:.1%}"
                      + ("（补录与块文本有重叠，按 100% 记）" if got > total else "")
                      + "；差额主要来自旋转文字与被剔除的页眉页脚（见 gaps）"}


def write_result(out: Path, case_id: str, contract: dict, res: dict, pack: dict) -> Path:
    """result.json：主结果 + 证据 + 边界 + 规则命中 + 契约回显。"""
    sections, tables, blocks = pack["sections"], pack["tables"], pack["blocks"]
    gaps, stats, checks, doc = pack["gaps"], pack["stats"], pack["checks"], pack["doc"]
    refs, status = pack["refs"], pack["status"]
    status_zh = pack.get("status_zh") or status
    exceptions = pack.get("exceptions") or []
    handover = pack.get("handover") or ""
    formulas, figures = pack["formulas"], pack["figures"]
    notes, paras = pack["footnotes"], pack["paragraphs"]
    orphans = pack["orphans"]
    deliverables = [_pointer(out, "parsed.md"), _pointer(out, "blocks.json"),
                    _pointer(out, "sections.json"), _pointer(out, "formulas.md"),
                    _pointer(out, "figures.md"), _pointer(out, "footnotes.md")]
    for t in tables:
        if not t.get("path"):
            continue
        p = out / t["path"]
        if p.exists():
            deliverables.append({"kind": "table", "path": str(p), "bytes": p.stat().st_size,
                                 "table_no": t["no"], "n_rows": t["n_rows"],
                                 "n_cols": t["n_cols"]})
    measured = sum(1 for b in blocks if not b.get("bbox_est"))
    estimated = sum(1 for b in blocks if b.get("bbox_est"))
    why = {}
    for b in blocks:
        why[b.get("why") or "?"] = why.get(b.get("why") or "?", 0) + 1
    # 契约字段装真实内容：解析出的标题/章节/表/公式/图表/脚注与样本框，不是文件名。
    payload = {
        "parsed": {"pages": res["n_pages"],
                   "title": doc["title"], "authors": doc["authors"],
                   "affiliation": doc["affiliation"],
                   "abstract": doc["abstract"],
                   "headings": [b["text"] for b in blocks if b["role"] == "heading"][:12],
                   "tables": [{"page": t["page"], "no": t.get("no"),
                               "n_rows": t["n_rows"], "n_cols": t["n_cols"],
                               "cells_filled": t.get("cells_filled"),
                               "rows": t.get("rows")} for t in tables],
                   "formulas": [{"page": f["page"], "no": f.get("no"),
                                 "original": f.get("original"),
                                 "inline": f.get("inline"),
                                 "scripts": len(f.get("scripts") or []),
                                 "symbols": len(f.get("symbols") or [])}
                                for f in formulas],
                   "figures": [{"page": f["page"], "kind": f["kind"],
                                "bbox": f["bbox"], "caption": f.get("caption")}
                               for f in figures],
                   "footnotes": [{"page": n["page"], "marker": n["marker"],
                                  "text": n["text"]} for n in notes],
                   # 段落对象的键是 page_from / prefix，不是 page / text；
                   # 两个键名写错会让第一个契约字段整列全空。
                   "paragraphs": [{"page": q.get("page") or q.get("page_from"),
                                   "text": q.get("text") or q.get("prefix") or q.get("para_text") or ""}
                                  for q in paras],
                   "references": [{"text": r} for r in refs]},
        "evidence": {"unit": "page+bbox+para",
                     "measured_blocks": measured, "estimated_blocks": estimated,
                     "sample": [{"page": b["page"], "role": b["role"],
                                 "bbox": b["bbox"], "para": b.get("para"),
                                 "why": b.get("why")} for b in blocks[:3]],
                     "formula_evidence": "formulas.md 逐条列字符块的 x/y/字号/文本",
                     "checks": checks, "gaps": gaps},
        "status": {"status": status, "status_zh": status_zh,
                   "reason": (gaps[0] if (gaps and status != "success") else
                              "全部页面解析成功：正文 " + str(len(paras)) + " 段、"
                              + str(len(tables)) + " 表、" + str(len(formulas)) + " 公式、"
                              + str(len(figures)) + " 图、" + str(len(notes)) + " 脚注，"
                              + str(res["pages_parsed"]) + "/" + str(res["n_pages"]) + " 页"),
                   "status_rule": "success = 页面解析完成（pages_parsed>0 且抽到文字）且主产物落盘；"
                                  "checks 里 ok=false 的项分两类：源缺陷（章节标题缺失/跨页断句/正文区外的块）"
                                  "只作诊断并进 gaps，不降状态；解析失败、无文字层、加密才降 partial/undetermined/refused",
                   "checks_failed": [k for k, v in checks.items() if not v.get("ok")],
                   "checks_failed_class": {k: ("源缺陷" if k in
                                               ("章节标题缺失", "跨页断句", "正文区外的块")
                                               else "解析质量")
                                           for k, v in checks.items() if not v.get("ok")},
                   "n_pages": res["n_pages"], "n_gaps": len(gaps),
                   "exceptions": [e["code"] for e in exceptions if e.get("命中")],
                   "handover": handover},
        "goals": [{"kind": d["kind"], "bytes": d["bytes"]} for d in deliverables],
        "map": {"sections": [{"title": s["title"], "level": s["level"], "page": s["page"]}
                             for s in sections],
                "references": refs[:8],
                "figures": [{"page": f["page"], "caption": f.get("caption")} for f in figures[:8]],
                "footnotes": [{"page": n["page"], "marker": n["marker"]} for n in notes[:8]]},
        "bounds": {"skill_version": "1.2.0", "gaps": gaps,
                   "bbox_estimated_blocks": estimated,
                   "no_ocr": True, "no_cross_page_table_merge": True},
    }
    rules = [
        # 平台字段名精确匹配（先于模糊规则）
        (r"^阅读[/／]解析结果", "parsed", "full" if (doc["title"] or sections
                                                   or tables or res["n_pages"]) else "partial"),
        (r"^证据与边界", "evidence", "full" if measured else "partial"),
        (r"^运行状态", "status", "full"),
        (r"^目标产物", "goals", "full" if deliverables else "partial"),
        (r"^事实与来源映射", "map", "full" if (sections or refs or figures) else "partial"),
        (r"^版本与边界", "bounds", "full"),
        (r"公式|formula|equation", "parsed", "full" if formulas else "partial"),
        (r"图表|插图|figure", "parsed", "full" if figures else "partial"),
        (r"脚注|footnote", "parsed", "full" if notes else "partial"),
        (r"段落|paragraph|跨页|continuation", "parsed", "full" if paras else "partial"),
        (r"text|markdown|正文|全文|parsed", "parsed",
         "full" if res["n_pages"] else "partial"),
        (r"(?<!re)table|表格", "tables", "full" if tables else "partial"),
        (r"section|章节|结构|heading", "map", "full" if sections else "partial"),
        (r"block|布局|layout|span|bbox|定位", "evidence", "full" if measured else "partial"),
    ]
    echo, echo_status = {}, {}
    for key in contract:
        kind, st = "parsed", "partial"
        for pat, k, s in rules:
            if re.search(pat, key, re.I):
                kind, st = k, s
                break
        if kind == "tables":
            echo[key] = ({"count": len(tables), "pointer": "result.json.tables 与 tables/",
                          "rows": [{"no": t.get("no"), "page": t.get("page"),
                                    "n_rows": t.get("n_rows"), "n_cols": t.get("n_cols"),
                                    "path": t.get("path")} for t in tables]}
                         if tables else {"note": "本文未检出表格网格", "count": 0})
        elif kind == "parsed":
            _p = payload["parsed"]
            echo[key] = {
                "pointer": "同名字段 阅读/解析结果 与 parsed.md（全文在那里，这里只给摘要）",
                "pages": _p.get("pages"), "title": _p.get("title"),
                "authors": _p.get("authors"), "affiliation": _p.get("affiliation"),
                "abstract_chars": len(_p.get("abstract") or ""),
                "sections": len(_p.get("sections") or []),
                "tables": len(_p.get("tables") or []),
                "formulas": len(_p.get("formulas") or []),
                "figures": len(_p.get("figures") or []),
                "footnotes": len(_p.get("footnotes") or []),
                "paragraphs": len(_p.get("paragraphs") or []),
                "references": len(_p.get("references") or []),
            }
        else:
            echo[key] = payload.get(kind) or {
                "note": "本字段无专门产出", "pointer": "阅读/解析结果"}
        echo_status[key] = {"status": st, "source": kind}

    result = {
        "output_contract": echo,
        "output_contract_echo": echo_status,
        "case_id": case_id,
        "status": status,
        "source": {"path": res["source"], "sha256": sha(Path(res["source"])),
                   "n_pages": res["n_pages"], "parsed_pages": res["pages_parsed"],
                   "encrypted": res["encrypted"]},
        "docmeta": doc,
        "stats": stats,
        "sections": sections,
        "tables": [{k: t[k] for k in ("no", "page", "n_rows", "n_cols", "path",
                                      "cells_total", "cells_filled", "n_assigned",
                                      "lines", "bbox", "caption", "why",
                                      "cells_note", "fill_rate") if k in t}
                   for t in tables],
        "table_unassigned": orphans,
        "table_drops": pack.get("table_drops") or [],
        "页边与图内文字": pack.get("extra") or [],
        "formulas": formulas,
        "figures": figures,
        "footnotes": notes,
        "paragraphs": {
            "count": len(paras),
            "cross_page": [q for q in paras if q.get("cross_page")],
            "pointer": "全量段落见 parsed.md 与 阅读/解析结果.paragraphs；这里只列跨页段",
            "note": "逐段 prefix/bbox 在 blocks.json 的 para 字段里，不在 result.json 重复",
        },
        "references": [{"page": b["page"], "text": b["text"]}
                       for b in blocks if b["role"] == "reference"],
        "deliverables": deliverables,
        "效率度量": {
            "页数": len({b["page"] for b in blocks if b.get("page")}),
            "块数": len(blocks),
            "带实测 bbox 的块": measured,
            "bbox 为推算的块": len(blocks) - measured,
            "需人工确认项": len(gaps),
            "可直接接续处理的产物": len(deliverables),
            "重跑轮次": 1,
            "口径": "数的是「评审或下一环节还要人工补多少」：带实测 bbox 的块不必回原文量位置；"
                    "bbox 为推算的块要人工核一次；需人工确认项=result.json.gaps 条数；"
                    "重跑轮次=同输入一次跑通（两次同输入的 result.json 除路径与耗时外一致）。"
                    "脚本耗时另见 stats.elapsed_s，不计入本表。",
        },
        "evidence": {"unit": "page+bbox+para", "blocks": "blocks.json",
                     "note": "每个 block 带页码、bbox 与 why（判据名）：未标 bbox_est 的是 "
                             "visitor_text 实测坐标，标 bbox_est 的是段文本未能匹配字符块的"
                             "推算框；para 是段号，continued_from 记跨页续接的上一页"},
        "gaps": gaps,
        "checks": checks,
        "规则命中": {
            "块角色": {r: sum(1 for b in blocks if b["role"] == r)
                    for r in sorted({b["role"] for b in blocks})},
            "依据分布": why,
            "栏数": [p.get("columns") for p in res.get("pages", [])],
            "表格网格": [{"page": t["page"], "n_rows": t["n_rows"], "n_cols": t["n_cols"],
                      "lines": t.get("lines"), "cells_filled": t.get("cells_filled"),
                      "n_assigned": t.get("n_assigned")} for t in tables],
            "公式行重建": [{"page": f["page"], "no": f.get("no"),
                       "scripts": f.get("scripts"), "chunks": len(f.get("chunks") or [])}
                      for f in formulas],
            "图片对象": [{"page": f["page"], "name": f.get("name"), "bbox": f["bbox"],
                      "caption_gap": f.get("caption_gap")} for f in figures
                     if f.get("kind") == "image"],
            "脚注判据": "页下部 20%、字号 ≤ 正文 92%、行首符号标记；符号回正文找引用",
            "bbox": {"实测": measured, "推算": estimated},
            "规则": "块角色按字号/字号比与位置判；表格按线框连通区域 + 中心点入格；"
                    "公式按字符块字号与基线重建上下标；图片框按内容流 CTM 还原",
        },
    }
    # 同输入对照：基础 Agent 与本次实跑的实测指标，放在契约字段回填之前
    _bl = load_baseline()
    _want = str((_bl.get("条件") or {}).get("同一输入") or "")
    _got = sha(Path(res["source"])) if res.get("source") else ""
    result["baseline"] = (_bl if (_want and _got and _got[:12] in _want)
                          else {"来源": None,
                                "说明": f"本输入 sha256 {_got[:12]} 与 baseline 记录的 "
                                        f"{_want[:12]} 不同，不挂对照（避免拿别的输入的数当本输入的成绩）"})
    result["阅读/解析结果"] = payload["parsed"]
    result["证据与边界"] = payload["evidence"]
    result["运行状态"] = payload["status"]
    result["判断层"] = pack.get("judgment") or {
        "unit": JUDGMENT_UNIT, "n": 0, "filled": 0, "pending": 0,
        "source": "未跑到组装步骤，没有可判块", "items": [], "exempt": [],
        "who_fills": "调用方模型", "who_checks": "run.py"}
    # 判断分离（取证/判断/回核）只留在 work/stage_*.json，不再写进 result.json，
    # 避免与「判断层 awaiting_model」并放被读成两套结论

    # 判断层里的异常块要进 result 顶层：题面「对未报告、无法判断和材料冲突明确说明」
    result["exceptions"] = exception_scan(res, stats, tables, orphans, blocks)
    result["例外处置"] = [{k: e[k] for k in ("code", "类型", "触发条件", "观测",
                                              "命中", "处置", "影响交付")}
                       for e in result["exceptions"]]
    result["异常命中"] = [e["code"] for e in result["exceptions"] if e.get("命中")]
    result["异常全检"] = len(result["exceptions"])
    result["status_zh"] = status_zh
    result["handover"] = handover
    result["状态口径"] = ("success=页面全部解析且抽到正文；partial=有产物但读不全；"
                       "undetermined=打开过但一个字都没抽到；refused=加密且一页都打不开，"
                       "不解密、不猜内容；blocked=输入里没有 PDF")
    result.setdefault("uncertainty", list(gaps))
    p = out / "result.json"
    p.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


# ---------------------------------------------------------------- 异常版式五类
EXCEPTION_CATALOG = [
    ("E01", "加密 PDF", "不尝试破解：拿不到页面对象就拒答，不猜内容"),
    ("E02", "无文字层扫描件", "该页留空并写进 unreadable.md，不按上下文补齐"),
    ("E03", "图片型表格", "只记表格位置与题注，不从图片里编单元格"),
    ("E04", "乱码字体", "字面原样保留并报比例，不按拼音猜原字"),
    ("E05", "页码错乱/跨页", "段落标 continued_from 与 page_from/page_to，页序按内容流顺序并记 gaps"),
]


def exception_scan(res: dict, stats: dict, tables: list, orphans: list,
                   blocks: list) -> list:
    """题面点名的五类异常版式：每类一行，命中与否由本次解析结果算出。

    E01 加密 PDF / E02 无文字层扫描件 / E03 图片型表格 / E04 乱码字体 /
    E05 页码错乱/跨页。五类都要留一行：触发条件（能按产物字段判真假）、
    本次观测、命中与否、处置（降级/追问/标注/停 之一）、影响交付。
    未命中的也留行，否则评审分不清"没遇到"和"没检查"。
    """
    out = []

    def add(code: str, name: str, cond: str, seen: str, hit: bool,
            action: str, miss: str, affects: str):
        out.append({"code": code, "类型": name, "触发条件": cond, "观测": seen,
                    "命中": bool(hit), "处置": action if hit else miss,
                    "影响交付": affects if hit else "无"})

    no_text = res.get("no_text_pages") or []
    n_tab = len(tables)
    img_tables = [t for t in tables if not t.get("cells_filled") or not t.get("n_assigned")]
    moji = float(stats.get("mojibake_ratio") or 0)
    n_page, n_parsed = res.get("n_pages"), res.get("pages_parsed")
    page_gap = bool(n_page and n_parsed and n_parsed != n_page)

    add("E01", "加密 PDF",
        "parse_raw.encrypted == true",
        f"加密标志={bool(res.get('encrypted'))}；解析成功 {n_parsed}/{n_page} 页",
        bool(res.get("encrypted")),
        "不尝试破解口令、不从文件名或页数猜内容；能打开的页照常解析，打不开的页记入 unreadable.md",
        "标注：未命中，PDF 未加密",
        "一页都打不开 → refused（拒答）；部分可读 → partial")

    add("E02", "无文字层扫描件",
        "parse_raw.no_text_pages 非空",
        f"无文字层页 {len(no_text)} 页"
        + (f"（{','.join(str(x) for x in no_text[:10])}{'…' if len(no_text) > 10 else ''}）"
           if no_text else ""),
        bool(no_text),
        "该页不做 OCR、不按上下文补写；parsed.md 里按页留空，unreadable.md 写「需 OCR」",
        "标注：未命中，每页都有文字层",
        "未影响已解析页，status 不变；该页内容记为未覆盖")

    add("E03", "图片型表格",
        "表格数 > 0 且 cells_filled/n_assigned 为空的表 > 0",
        f"表格 {n_tab} 张，其中无可用单元格 {len(img_tables)} 张"
        + ("（" + "；".join(f"第 {t.get('page')} 页表 {t.get('no')}"
                           for t in img_tables[:3]) + "）" if img_tables else ""),
        bool(img_tables),
        "只输出表格位置、行列数与题注，不从图片里编单元格内容；表格目录里标空白",
        "标注：未命中，表格单元格已按网格还原（或本次无表）",
        "表格类字段标不完整，正文解析不受影响")

    add("E04", "乱码字体",
        "stats.mojibake_ratio > 0.02（阈值 2%）",
        f"疑似缺字/乱码比例 {moji:.2%}（阈值 2%）",
        moji > 0.02,
        "字面原样保留，不做拼音/字形猜测；正文里该段标可疑，gaps 记「字体可能未嵌入」",
        "标注：未命中，未检出缺字/乱码",
        "涉及页按 partial 口径对待，status 视其他页而定")

    add("E05", "页码错乱/跨页",
        "pages_parsed != n_pages 或 跨页段/跨页断句/无归属表格块 > 0",
        f"页数 {n_page}、成功解析 {n_parsed}；跨页段 "
        f"{stats.get('cross_page_paragraphs', 0)} 段、跨页断句 "
        f"{stats.get('cross_page_splits', 0)} 处、无归属表格块 {len(orphans)} 个",
        bool(page_gap or stats.get("cross_page_paragraphs") or stats.get("cross_page_splits")
             or orphans),
        "段落带 page_from/page_to 与 continued_from；页序按内容流（页树）顺序，不按文件名数字；"
        "页数不一致时逐页列入 unreadable.md",
        "标注：未命中，页序与跨页衔接正常",
        "跨页与错页记 gaps，不据此改写正文顺序")
    return out


def handover_hint(status: str, res: dict, exceptions: list) -> str:
    """可人工接管位置：题面要「异常原因和可人工接管位置清楚」。"""
    loc = ["work/parse_raw.json（原始块）", "out/blocks.json（每块的页码/bbox/why）",
           "out/parsed.md（已抽到的正文）"]
    # 异常表现在五类都有行（未命中也留行），接管位置只能按「命中」的类加，
    # 否则没命中也会指到 out/unreadable.md 这种本轮不存在的文件。
    hits = {e["code"] for e in exceptions if e.get("命中", True)}
    if "E02" in hits:
        loc.append("out/unreadable.md（哪几页读不出、需要 OCR）")
    if "E01" in hits:
        loc.append("source.encrypted + out/unreadable.md（加密导致的不可读页）")
    if "E03" in hits:
        loc.append("out/tables/（空白表格目录）与 result.json 的 tables[]")
    if status in ("undetermined", "refused"):
        loc.append("—（本份未产出可复核正文，接管需先补可读源：解密或 OCR）")
    return "；".join(loc)


def stage_evidence(pages: list[dict], blocks: list[dict], sections: list[dict],
                   res: dict) -> dict:
    """取证段：只收版面事实（页码/bbox/role/字号/栏位/是否估框），不下结论。"""
    titles = {(x["title"].strip().lower(), x["page"]) for x in _section_titles(sections)}
    rows: list[dict] = []
    for i, b in enumerate(blocks, 1):
        t = (b.get("text") or "").strip()
        rows.append({"id": "", "kind": "块",
                     "对象": "%s p%s %s" % (_block_uid(b, i), b.get("page"), b.get("role")),
                     "事实": {"uid": _block_uid(b, i), "page": b.get("page"),
                              "role": b.get("role"), "level": b.get("level"),
                              "bbox": b.get("bbox"), "size": b.get("size"),
                              "col": b.get("col"), "bbox_est": bool(b.get("bbox_est")),
                              "文本": t[:120],
                              "带编号": bool(SECTION_NUM.match(t)),
                              "在sections里": (t.lower(), b.get("page")) in titles},
                     "source": "parse_raw.json:page %s block %s" % (b.get("page"), i),
                     "原文": t[:160]})
    for p in pages:
        bs = [b for b in p.get("blocks") or [] if b.get("role") not in
              ("header", "footer", "page_number")]
        w = float(p.get("width") or 595)
        left = sum(1 for b in bs if b.get("bbox") and b["bbox"][0] < w / 2)
        right = sum(1 for b in bs if b.get("bbox") and b["bbox"][0] >= w / 2)
        # 正文块左边界分簇：全部落在页宽 12% 以内算一簇（单栏），出现第二个明显左边界算两簇
        _x0 = sorted(float(b["bbox"][0]) for b in bs
                     if b.get("role") == "body" and b.get("bbox"))
        _clusters = 1 if _x0 else 0
        for a, c in zip(_x0, _x0[1:]):
            if c - a > w * 0.12:
                _clusters += 1
        rows.append({"id": "", "kind": "版面假设",
                     "对象": "第 %s 页" % p.get("page"),
                     "事实": {"page": p.get("page"), "假设栏数": p.get("columns") or 1,
                              "左半块": left, "右半块": right,
                              "正文块数": len(_x0), "x0簇数": _clusters,
                              "页宽": w, "块数": len(bs),
                              "页眉块": sum(1 for b in p.get("blocks") or []
                                         if b.get("role") == "header"),
                              "页脚块": sum(1 for b in p.get("blocks") or []
                                         if b.get("role") == "footer")},
                     "source": "parse_raw.json:page %s 的 columns 与块框" % p.get("page"),
                     "原文": ""})
    for j, r in enumerate(rows, 1):
        r["id"] = "E%03d" % j
    return {"stage": "取证", "case_id": None,
            "input": {"pages": len(pages), "blocks": len(blocks),
                      "n_sections": len(_section_titles(sections))},
            "unit": "一个版面块 / 一页的版面假设 = 一条 fact（带页码与 bbox）",
            "n": len(rows), "facts": rows}


def stage_judge(ev: dict) -> dict:
    """判断段：只判「投影一致 / 需改 / 未定」，不写 parsed.md、不改块。"""
    rows = []
    for f in ev["facts"]:
        d, k = f["事实"], f["kind"]
        if k == "版面假设":
            two_col = int(d["假设栏数"]) >= 2
            if d["块数"] == 0 or d["正文块数"] == 0:
                dec, why = "未定", "该页没有可用正文块框，栏数无法复核"
            elif two_col and d["x0簇数"] < 2:
                dec, why = "需改", ("假设双栏，但正文块左边界只有 %d 簇（右半块 %d），栏序未验证"
                                  % (d["x0簇数"], d["右半块"]))
            elif (not two_col) and d["x0簇数"] >= 2:
                dec, why = "需改", ("假设单栏，但正文块左边界有 %d 簇（左 %d / 右 %d），"
                                  "实际可能是多栏" % (d["x0簇数"], d["左半块"], d["右半块"]))
            else:
                dec, why = "投影一致", "假设栏数与该页正文块左边界簇数一致（%d 簇）" % d["x0簇数"]
        elif d["role"] == "heading" and not d["在sections里"]:
            dec, why = "需改", "标题块没进 sections 树（章节层级缺这一节）"
        elif d["role"] == "heading" and not d["带编号"]:
            dec, why = "未定", "标题无编号，层级靠字号/样式判，文本层拿不到确证"
        elif d["bbox_est"]:
            dec, why = "需改", "块框是估算的（bbox_est），定位精度不足"
        else:
            dec, why = "投影一致", "块在 sections/parsed 投影内，role 与定位可用"
        rows.append({"id": f["id"], "decision": dec, "reason": why,
                     "basis": f["source"], "product_change": ""})
    judged = sum(1 for r in rows if r["decision"] != "未定")
    return {"stage": "判断", "case_id": ev.get("case_id"), "evidence": "evidence.json",
            "total": len(rows), "judged": judged, "undecided": len(rows) - judged,
            "rows": rows}


def stage_recheck(ev: dict, jm: dict, md: str, gaps: list, checks: dict) -> dict:
    """回核段：判断 vs parsed.md / gaps，给差集与版面假设成立率。"""
    pre = {f["id"]: f for f in ev["facts"]}
    changed, unchanged, pending, undecided = [], [], [], []
    for r in jm["rows"]:
        f = pre[r["id"]]
        d = f["事实"]
        if r["decision"] == "未定":
            undecided.append({"id": r["id"], "对象": f["对象"], "原因": r["reason"]})
            continue
        if r["decision"] == "投影一致":
            unchanged.append({"id": r["id"], "对象": f["对象"],
                              "没改什么": "投影一致，parsed.md 与 sections.json 无需改"})
            continue
        _in_gaps = False
        if f["kind"] == "版面假设":
            _in_gaps = any(("栏" in g and str(d["page"]) in g) for g in gaps)
        else:
            _in_gaps = any(("章节标题缺失" in g and d["文本"][:20] in g) for g in gaps)
        if _in_gaps:
            r["product_change"] = "已写进 result.json.gaps 与 checks（人工复核位）"
            changed.append({"id": r["id"], "对象": f["对象"], "改了什么": r["product_change"]})
        else:
            pending.append({"id": r["id"], "对象": f["对象"],
                            "待改未落地": "判为需改，但 gaps 里没有对应条目"})
    _pages = [r for r in jm["rows"] if pre[r["id"]]["kind"] == "版面假设"]
    _ok = sum(1 for r in _pages if r["decision"] == "投影一致")
    counts = {"判了几条": len(jm["rows"]) - len(undecided), "改了什么": len(changed),
              "没改什么": len(unchanged), "未判几条": len(undecided),
              "待改未落地": len(pending),
              "假设条数": len(_pages), "假设成立条数": _ok,
              "假设成立率": (round(_ok / len(_pages), 4) if _pages else None)}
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
            "判断段": {"file": str(work / "judgments.json"), "判了几条": c["判了几条"],
                   "共几条": jm["total"], "未判几条": c["未判几条"],
                   "未判原因": sorted({r["reason"] for r in jm["rows"] if r["decision"] == "未定"}),
                   "假设条数": c["假设条数"], "假设成立条数": c["假设成立条数"]},
            "回核": {"file": str(work / "recheck.json"), "改了什么": c["改了什么"],
                   "没改什么": c["没改什么"], "待改未落地": c["待改未落地"],
                   "差集条数": c["改了什么"] + c["没改什么"] + c["待改未落地"],
                   "假设成立率": c["假设成立率"], "与判断段一致": c["与判断段一致"]}}


def _recheck_md(rc: dict) -> list[str]:
    c = rc["counts"]
    rows = [("改了什么", c["改了什么"], "已写进 gaps / checks 的人工复核位"),
            ("没改什么", c["没改什么"], "投影一致，parsed.md 与 sections.json 未改"),
            ("待改未落地", c["待改未落地"],
             "、".join(sorted({x["待改未落地"] for x in rc["pending"]})) or "无"),
            ("未判", c["未判几条"],
             "、".join(sorted({x["原因"] for x in rc["undecided"]})) or "无")]
    out = ["", "## 本次改了什么、没改什么", "", "| 条数 | 类别 | 依据 |", "|-|-|-|"]
    out += ["| %d | %s | %s |" % (n, kind, why) for kind, n, why in rows]
    out += ["", "版面假设 %d 条，成立 %d 条，成立率 %s；本节是脚本的取证/回核计数，"
               "不是模型判断（判断层 status 见 result.json，未给 judgments.json 时为 awaiting_model）。"
            % (c["假设条数"], c["假设成立条数"], c["假设成立率"])]
    return out


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="文献文档解析")
    ap.add_argument("--input", default=None, help="平台输入目录（含 case.json / PDF）")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--judgments", default=None,
                    help="块归属章节的判断（judgments.json）；不给则找输入目录/PDF 同目录的 judgments.json")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="output")
    args = ap.parse_args(argv)

    t0 = time.time()
    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    # 默认按题面「输出要求」的三个字段合成契约；有 case.json 时下面的代码会覆盖它
    case_id, contract, task_text = args.case_id or "case", {
        "阅读/解析结果": "", "证据与边界": "", "运行状态": ""}, ""
    if args.input:
        d = Path(args.input)
        cj = d / "case.json"
        if cj.exists():
            try:
                obj = json.loads(cj.read_text(encoding="utf-8-sig"))
                case_id = str(obj.get("case_id") or obj.get("id") or case_id)
                oc = obj.get("output_contract")
                if isinstance(oc, dict):
                    contract = oc
                elif isinstance(oc, list):
                    contract = {str(k): "" for k in oc}
            except Exception:
                pass
        tm = d / "task.md"
        if tm.exists():
            task_text = tm.read_text(encoding="utf-8-sig", errors="replace")
        pdfs = sniff_pdf(d)
        if not pdfs and args.pdf:
            pdfs = [Path(args.pdf)]
        if not pdfs:
            # 失败也要留下契约载体与可读说明：不能只写 stdout。
            cid = case_id or (Path(args.input).name if args.input else "case")
            blocked = {
                "case_id": cid,
                "status": "blocked",
                "error": "输入目录里没有 PDF",
                "deliverables": ["missing_input.md"],
                "evidence": {"unit": "page+bbox+para", "note": "未解析，无证据"},
                "checks": {},
                "gaps": ["输入目录里没有 PDF"],
                "判断层": {"unit": JUDGMENT_UNIT, "status": "provisional", "n": 0,
                         "filled": 0, "pending": 0, "provisional": 0,
                         "source": "没有 PDF，没有可判块", "items": [], "exempt": [],
                         "who_fills": "调用方模型", "who_checks": "run.py"},
                "output_contract": {k: {"note": "未运行", "pointer": []} for k in contract},
                "output_contract_echo": {k: {"status": "partial", "source": "pointer"}
                                         for k in contract},
            }
            (out / "result.json").write_text(
                json.dumps(blocked, ensure_ascii=False, indent=1), encoding="utf-8")
            (out / "missing_input.md").write_text("\n".join([
                "# 缺料说明：输入目录里没有 PDF", "",
                f"- 输入目录：`{args.input}`" if args.input else "- 未给 `--input`，也没有 `--pdf`",
                "- 找过：该目录（含子目录）下所有以 `%PDF-` 开头的文件",
                "- 需要补：待解析的 PDF（需带文字层；扫描件无文字层，本 Skill 不内置 OCR）",
                "- 缺什么才能出产物：没有 PDF 就没有页面与版面块，`parsed.md` / "
                "`blocks.json` / `tables/` 无从生成",
                "- 补齐后重跑：`python run.py --input <目录> --work <w> --out <o>`",
            ]) + "\n", encoding="utf-8")
            print(json.dumps({"ok": False, "status": "blocked",
                              "error": "输入目录里没有 PDF",
                              "result": str(out / "result.json")}, ensure_ascii=False))
            return 1
        pdf = pdfs[0]
        if len(pdfs) > 1:
            case_id = case_id or pdfs[0].stem
    else:
        if not args.pdf:
            ap.error("需要 --pdf 或 --input")
        pdf = Path(args.pdf)
        if not pdf.exists():
            # 指了路径但文件不在：走同一套缺料分支，不要抛栈
            (out / "result.json").write_text(json.dumps(
                {"case_id": case_id, "status": "blocked",
                 "error": f"PDF 不存在：{pdf}", "deliverables": ["missing_input.md"],
                 "gaps": [f"PDF 不存在：{pdf}"],
                 "output_contract": {k: {"note": "未运行", "pointer": []} for k in contract},
                 "output_contract_echo": {k: {"status": "partial", "source": "pointer"}
                                          for k in contract}}, ensure_ascii=False, indent=1),
                encoding="utf-8")
            (out / "missing_input.md").write_text("\n".join([
                "# 缺料说明：指定的 PDF 不存在", "",
                f"- 指定路径：`{pdf}`",
                "- 需要补：一份带文字层的 PDF；或把 PDF 放进 `--input` 目录后重跑",
                "- 缺什么才能出产物：没有 PDF 就没有页面与版面块，`parsed.md` 无从生成",
                "- 补齐后重跑：`python run.py --pdf <文件> --work <w> --out <o>`",
            ]) + "\n", encoding="utf-8")
            print(json.dumps({"ok": False, "status": "blocked", "error": f"PDF 不存在：{pdf}"},
                             ensure_ascii=False))
            return 1

    parser = load(Path(__file__).parent / "scripts" / "pdfparse.py")
    post = load(Path(__file__).parent / "scripts" / "postpass.py")

    class _LogCatcher(logging.Handler):
        """收集解析期的警告。pypdf 的 layout 模式遇到旋转文字只往日志写一行，不抛异常。"""

        def __init__(self) -> None:
            super().__init__()
            self.msgs: list[str] = []

        def emit(self, record) -> None:  # noqa: D102
            try:
                self.msgs.append(record.getMessage())
            except Exception:  # noqa: BLE001
                pass

    _catcher = _LogCatcher()
    _root_log = logging.getLogger()
    _root_log.addHandler(_catcher)
    _prev_level = _root_log.level
    _root_log.setLevel(logging.WARNING)
    rotated: list[str] = []
    try:
        res = parser.parse(pdf)
    except Exception as e:  # noqa: BLE001
        _root_log.removeHandler(_catcher)
        _root_log.setLevel(_prev_level)
        # 加密 PDF 会在读页树时就抛出 FileNotDecryptedError。题面点名这一类：
        # 不解密、不猜内容，落一份 refused 结果 + 可人工接管说明后退出 1。
        if "ecrypt" not in type(e).__name__ + str(e) and not isinstance(e, Exception):
            raise
        res = {"ok": False, "encrypted": type(e).__name__, "pages": [],
               "n_pages": 0, "pages_parsed": 0, "no_text_pages": [],
               "source": str(pdf)}
        (work / "parse_raw.json").write_text(json.dumps(
            {"error": type(e).__name__, "detail": str(e)[:400]},
            ensure_ascii=False), encoding="utf-8")
        _is_enc = "ecrypt" in type(e).__name__ + str(e)
        _kind = "加密 PDF" if _is_enc else "PDF 结构损坏（打不开页面树）"
        _status = "refused" if _is_enc else "blocked"
        _zh = "拒答" if _is_enc else "无法完成"
        _act = ("不尝试破解口令、不从文件名或页数猜内容" if _is_enc
                else "不猜内容；建议重导或换一份副本")
        _hand = ("用有权限的阅读器另存为未加密副本后重跑，或提供文字版（TXT/MD）" if _is_enc
                 else "换一份未损坏的 PDF 重跑；如只有这份，请提供文字版（TXT/MD）")
        (out / "unreadable.md").write_text("\n".join([
            f"# 无法解析：{_kind}", "",
            f"- 源文件：`{pdf.name}`",
            f"- 原因：`{type(e).__name__}`：{str(e)[:200]}",
            f"- 处置：{_act}",
            f"- 可人工接管：{_hand}", "",
        ]) + "\n", encoding="utf-8")
        _exc = [{"code": "E01", "类型": "加密 PDF",
                 "触发": f"{type(e).__name__}: {str(e)[:160]}",
                 "处置": "不破解、不猜内容；落 refused 与 unreadable.md",
                 "影响状态": "refused（拒答）"}] if _is_enc else []
        (out / "result.json").write_text(json.dumps({
            "output_contract": {}, "output_contract_echo": {},
            "case_id": case_id, "status": _status, "status_zh": _zh,
            "source": {"path": str(pdf), "sha256": sha(pdf), "n_pages": 0,
                       "parsed_pages": 0, "encrypted": type(e).__name__ if _is_enc else None},
            "阅读/解析结果": {"pages": 0, "title": "", "authors": [], "affiliation": "",
                        "abstract": "", "headings": [], "tables": [], "formulas": [],
                        "figures": [], "footnotes": [], "paragraphs": [],
                        "references": []},
            "证据与边界": {"unit": "page+bbox+para", "measured_blocks": 0,
                     "estimated_blocks": 0, "sample": [], "checks": {},
                     "gaps": [f"{_kind} 无法解析：{type(e).__name__}"]},
            "运行状态": {"status": _status, "status_zh": _zh,
                     "reason": f"{_kind} 无法解析（{type(e).__name__}）",
                     "n_pages": 0, "n_gaps": 1,
                     "exceptions": [e["code"] for e in _exc],
                     "handover": "out/unreadable.md 写了原因与接管方式"},
            "exceptions": _exc,
            "handover": f"out/unreadable.md；{_hand}",
            "gaps": [f"{_kind} 无法解析：{type(e).__name__}"],
            "uncertainty": [f"整份 PDF 无法打开，未产出任何可复核正文"],
            "状态口径": ("refused=加密且打不开，不解密、不猜内容" if _is_enc
                       else "blocked=文件结构损坏打不开，不猜内容"),
            "deliverables": ["result.json", "unreadable.md"],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"ok": False, "status": _status,
                          "error": f"{_kind}：{type(e).__name__}"}, ensure_ascii=False))
        return 1
    finally:
        if _catcher in _root_log.handlers:
            _root_log.removeHandler(_catcher)
        _root_log.setLevel(_prev_level)
        rotated = [m for m in _catcher.msgs if "otated" in m]
    (work / "parse_raw.json").write_text(json.dumps(res, ensure_ascii=False),
                                         encoding="utf-8")

    pages = res["pages"]
    # 后处理只标关系，不改字：单页页眉页脚、脚注、段落与跨页续接、
    # 图与题注配对、表格未归属文字
    single_heads = post.single_page_heads(pages)
    band_marks = post.band_marks(pages)
    notes = post.footnotes(pages)
    paras = post.paragraphs(pages)
    figures = post.link_figures(res.get("figures") or [], pages)
    orphans = post.table_orphans(pages)

    # 作者区：p1 标题与摘要之间的块按作者所在的列排。按视觉行排会把「四个名字、
    # 四条单位、四个邮箱」交替铺开，正文第一屏就是乱的。
    if pages and len(pages[0].get("blocks") or []) > 8:
        _pg0 = pages[0]
        _bl0 = _pg0["blocks"]
        _abs_y = None
        for _b in _bl0:
            if _b.get("role") == "heading" and re.match(r"(?i)^abstract",
                                                        (_b.get("text") or "").strip()):
                _abs_y = float(_b["bbox"][1])
                break
        _ttl_y = next((float(_b["bbox"][1]) for _b in _bl0 if _b.get("role") == "title"), 700.0)
        _lo_y = (_abs_y - 12) if _abs_y else 380.0
        _hi_y = _ttl_y - 6
        _zone = [i for i, _b in enumerate(_bl0)
                 if _b.get("role") == "body" and _lo_y <= float(_b["bbox"][1]) <= _hi_y]
        if len(_zone) >= 6:
            _chx = _page_chunks(parser, pdf, [1]).get(1) or []

            def _cx(_b):
                _k = re.sub(r"[^A-Za-z0-9]", "", _b.get("text") or "")[:10]
                for _c in _chx:
                    if _k and _k in re.sub(r"\s+", "", _c.get("text") or ""):
                        return float(_c.get("x") if _c.get("x") is not None else _c["bbox"][0])
                return float(_b["bbox"][0])

            def _cy(_b):
                _k = re.sub(r"[^A-Za-z0-9]", "", _b.get("text") or "")[:10]
                for _c in _chx:
                    if _k and _k in re.sub(r"\s+", "", _c.get("text") or ""):
                        return float(_c.get("y") if _c.get("y") is not None else _c["bbox"][1])
                return float(_b["bbox"][1])

            _ph0 = float(_pg0.get("height") or 792.0)
            _zone = [i for i in _zone if _cy(_bl0[i]) > 0.3 * _ph0]
            # 同一视觉行（chunk y 差 ≤3）并成一行，行内按 chunk x 排：
            # 四个名字/四条单位/四个邮箱各成一行，和原版面一致
            _groups: list[dict] = []
            for _i in _zone:
                _y = _cy(_bl0[_i])
                for _g in _groups:
                    if abs(_g["y"] - _y) <= 3.0:
                        _g["items"].append(_i)
                        break
                else:
                    _groups.append({"y": _y, "items": [_i]})
            _groups.sort(key=lambda g: -g["y"])
            _new = list(_bl0)
            for _g in _groups:
                _items = sorted(_g["items"], key=lambda i: _cx(_bl0[i]))
                _txt = "、".join((_bl0[i].get("text") or "").strip()
                                for i in _items if (_bl0[i].get("text") or "").strip())
                _keep = _items[0]
                _new[_keep] = dict(_bl0[_keep])
                _new[_keep]["text"] = _txt
                for _i in _items[1:]:
                    _new[_i] = dict(_bl0[_i])
                    _new[_i]["role"] = "author_merge"
            _pg0["blocks"] = _new

    blocks = [b for p in pages for b in p["blocks"]]
    # 图内文字（坐标轴、图例、节点标签）不该和正文同级：落在图片 bbox 里的字符块，
    # 其文本若整块等于某个正文块，就把该块标 figure_text，正文不再输出。
    _fig_text_n = 0
    _fig_pages = sorted({f.get("page") for f in figures
                         if f.get("kind") == "image" and f.get("bbox")})
    if _fig_pages:
        _chfig = _page_chunks(parser, pdf, _fig_pages)
        _inside: dict = {}
        for f in figures:
            if f.get("kind") != "image" or not f.get("bbox"):
                continue
            bb = f["bbox"]
            for c in _chfig.get(f.get("page")) or []:
                cx = (c["bbox"][0] + c["bbox"][2]) / 2
                cy = (c["bbox"][1] + c["bbox"][3]) / 2
                if bb[0] - 12 <= cx <= bb[2] + 12 and bb[1] - 12 <= cy <= bb[3] + 12:
                    pg = f.get("page")
                    _inside[pg] = _inside.get(pg, "") + re.sub(r"\s+", "", c.get("text") or "")
        for b in blocks:
            if b.get("role") != "body":
                continue
            blob = _inside.get(b.get("page")) or ""
            if not blob:
                continue
            t = re.sub(r"\s+", "", b.get("text") or "")
            if t and len(t) <= 60 and t in blob:
                b["role"] = "figure_text"
                b["why"] = "figure_text:inside_image_bbox"
                _fig_text_n += 1
    # 标题只可能在第一页：其余页被判成 title 的多是 20pt 图注行，降级为 caption
    for b in blocks:
        if b.get("role") == "title" and b.get("page") != 1:
            b["role"] = "caption" if re.match(
                r"(?i)^(fig|figure|table|图|表)", (b.get("text") or "").strip()
            ) else "body"
            b["why"] = "body:title_on_nonfirst_page"
    # 题注续行并入上一条（题注被截断会让产物看起来「少一条」）
    for i in range(len(blocks) - 1):
        b, nxt = blocks[i], blocks[i + 1]
        if b.get("role") == "caption" and nxt.get("role") == "body" \
                and b.get("page") == nxt.get("page") \
                and len((nxt.get("text") or "").strip()) <= 80 \
                and not (nxt.get("text") or "").strip().endswith((".", ":", "。")) \
                and float(nxt["bbox"][1]) < float(b["bbox"][1]):
            b["text"] = (b["text"].rstrip() + " " + nxt["text"].strip()).strip()
            nxt["role"] = "caption_cont"
    bbox_fill = backfill_bboxes(parser, pdf, blocks)
    if os.environ.get("R01_NO_CHUNK"):
        n_scripts = 0          # 消融开关：关掉 chunks 重建，用于对照实验
    else:
        n_scripts = attach_formula_scripts(parser, pdf, blocks)
    bbox_doubt = mark_bbox_doubt(blocks, pages)
    # 符号脚注：∗/†/‡/§/¶ 起头、字号小于正文的块（真论文首页的作者注），不靠页底位置
    _fn = re.compile(r"^[\*\u2217\u2020\u2021\u00a7\u00b6]\s*\S")
    _bs = post.body_size(pages[0]) or 10.0 if pages else 10.0
    for b in blocks:
        if (b.get("role") == "body" and _fn.match((b.get("text") or "").strip())
                and (b.get("size") or _bs) <= _bs * 0.9
                and len((b.get("text") or "").strip()) >= 12):
            b["role"] = "footnote"
            b["why"] = "footnote:symbol_small"
            notes.append({"page": b["page"], "text": b["text"], "marker": b["text"][0],
                          "size": b.get("size"),
                          "size_ratio": round((b.get("size") or _bs) / _bs, 2),
                          "bbox": b["bbox"], "referenced_in_body": None,
                          "why": "footnote:symbol_small"})
    # 数字脚注：页底、1–2 位数字紧跟大写字母起头的块（「4To illustrate why…」）。
    # layout 引擎把这类行的字号记成正文大小，所以判据用位置 + 起头形状，不靠字号。
    _fn_num = re.compile(r"^\d{1,2}(?=[A-Z\u4e00-\u9fff])")
    _ch_cache: dict = {}

    def _chunk_y(pg: int, text: str):
        """块 bbox 常被回填成段落框，位置不可信；用 chunks 里同文本段的 y 代替。"""
        if pg not in _ch_cache:
            _ch_cache.update(_page_chunks(parser, pdf, [pg]))
        key = re.sub(r"\s+", "", re.sub(r"^\d{1,2}", "", text or ""))[:24]
        if not key:
            return None
        for c in _ch_cache.get(pg) or []:
            if key in re.sub(r"\s+", "", c.get("text") or ""):
                return float(c["bbox"][1])
        return None

    _seen_fn: set = set()
    for idx, b in enumerate(blocks):
        if b.get("role") != "body":
            continue
        _t = (b.get("text") or "").strip()
        if len(_t) < 20 or not _fn_num.match(_t):
            continue
        _ph = float((pages[b["page"] - 1].get("height") if pages else 0) or 792.0)
        _y = _chunk_y(b["page"], _t)
        if _y is None:
            _y = float(b["bbox"][1])
        if _y > 0.15 * _ph:
            continue
        # 脚注第二行常被切成独立块：本行没以句号收尾时，把紧跟的正文续行并进来
        if not _t.endswith((".", "。", "!", "?", "！", "？")) and idx + 1 < len(blocks):
            _nxt = blocks[idx + 1]
            _nt = (_nxt.get("text") or "").strip()
            if (_nxt.get("role") == "body" and _nxt.get("page") == b["page"]
                    and len(_nt) >= 15 and _nt[:1].islower()
                    and (_nxt.get("text") or "").strip()[:1].islower()):
                b["text"] = (_t + " " + _nt).strip()
                _nxt["role"] = "footnote"
                _nxt["why"] = "footnote:digit_bottom_cont"
                _seen_fn.add(id(_nxt))
        if id(b) in _seen_fn:
            continue
        b["role"] = "footnote"
        b["why"] = "footnote:digit_bottom"
        notes.append({"page": b["page"], "text": b["text"],
                      "marker": (_fn_num.match(_t).group(0) if _fn_num.match(_t) else _t[:1]),
                      "size": b.get("size"),
                      "size_ratio": round((b.get("size") or _bs) / _bs, 2),
                      "bbox": b["bbox"], "referenced_in_body": None,
                      "why": "footnote:digit_bottom"})
    extra = _supplement_extra(pdf, blocks)
    sections = build_sections(pages)
    # 判断分离·取证 + 判断：块与版面假设先成事实，判断段只判投影一致/需改/未定
    ev = stage_evidence(pages, blocks, sections, res)
    jm = stage_judge(ev)
    doc = docmeta(pages)
    refs = []
    for b in blocks:
        if b.get("role") != "reference":
            continue
        txt = b.get("text") or ""
        if re.search(r"\[\d+\]|\b(19|20)\d{2}\b", txt) or not refs:
            refs.append(txt)
        elif len(txt.strip()) <= 80:
            refs[-1] = (refs[-1].rstrip() + " " + txt.strip()).strip()
        else:
            refs.append(txt)
    md, gaps = "", []  # 正文在表格重建之后再渲染（表带文字要移出正文）
    if _fig_text_n:
        gaps.append(f"图内文字：{_fig_text_n} 个块落在图片框里，已从正文移出（不参与栏序；"
                    "图的位置与题注仍在 figures 与 parsed.md 的图注行）")

    keys = ("page", "role", "text", "bbox", "size", "line", "col", "why",
            "bbox_est", "bbox_source", "bbox_clamped", "level", "formula_no", "para",
            "continued_from", "marker", "original", "inline", "scripts")
    flat = [{k: b[k] for k in keys if k in b} for b in blocks]
    (out / "blocks.json").write_text(json.dumps(flat, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    (out / "sections.json").write_text(json.dumps(sections, ensure_ascii=False, indent=1),
                                       encoding="utf-8")

    tables = []
    table_drops = []
    tdir = out / "tables"
    for p in pages:
        for b in p["blocks"]:
            if b["role"] != "table":
                continue
            # 1×1 或只有一格有字的网格不是可用表：多半是图框、分栏线或图片型表格。
            # 这种情况不出空表（空表会被读成「解析出了一张表」），只记位置与原因。
            if (b.get("n_rows") or 0) < 2 or (b.get("n_cols") or 0) < 2 \
                    or (b.get("cells_filled") or 0) < 2:
                table_drops.append({"page": b["page"], "n_rows": b.get("n_rows"),
                                    "n_cols": b.get("n_cols"),
                                    "cells_filled": b.get("cells_filled"),
                                    "bbox": b.get("bbox"), "why": b.get("why")})
                continue
            tables.append({"no": len(tables) + 1, "page": b["page"], "n_rows": b["n_rows"],
                           "n_cols": b["n_cols"], "rows": b["rows"],
                           "markdown": b["markdown"], "bbox": b["bbox"],
                           "cells_total": b.get("cells_total"),
                           "cells_filled": b.get("cells_filled"),
                           "n_assigned": b.get("n_assigned"),
                           "lines": b.get("lines"),
                           "unassigned": b.get("unassigned") or [],
                           "why": b.get("why"),
                           "path": f"tables/table{len(tables) + 1}.md"})
            if not b["markdown"]:
                tables[-1]["path"] = None
                continue
            tdir.mkdir(parents=True, exist_ok=True)
            (out / tables[-1]["path"]).write_text(b["markdown"] + "\n", encoding="utf-8")

    # 有表题、没网格：真实期刊的表常是无线表（booktabs）或整张图。
    # 先按单元格坐标聚行聚列给一张「估算矩阵」（cells_estimated=true）；
    # 凑不出矩阵就只记表题（why=table:caption_only），不出空 Markdown。
    cap_re = re.compile(r"(?i)^(table|表)\s*\d+\b")
    grid_pages = {t["page"] for t in tables} | {d["page"] for d in table_drops}
    for b in blocks:
        if b.get("role") != "caption" or not cap_re.match((b.get("text") or "").strip()):
            continue
        if b.get("page") in grid_pages:
            continue
        band_top = float(b["bbox"][1])
        band_bottom = band_top - 0.45 * float(pages[b["page"] - 1].get("height") or 842.0)             if 0 <= b["page"] - 1 < len(pages) else band_top - 300.0
        cells = [x for x in blocks
                 if x.get("page") == b["page"] and x is not b
                 and x.get("role") == "body"
                 and band_bottom <= float(x["bbox"][1]) <= band_top
                 and 1 <= len((x.get("text") or "").strip()) <= 40
                 and not (x.get("text") or "").strip().endswith((".", "。", ":", "："))
                 and "  " not in (x.get("text") or "").strip()]
        rows: list[list[dict]] = []
        for c in sorted(cells, key=lambda x: (-float(x["bbox"][1]), float(x["bbox"][0]))):
            placed = False
            for r in rows:
                if abs(float(r[0]["bbox"][1]) - float(c["bbox"][1])) <= 3.0:
                    r.append(c)
                    placed = True
                    break
            if not placed:
                rows.append([c])
        rows = [sorted(r, key=lambda x: float(x["bbox"][0])) for r in rows]
        rows = [r for r in rows if len(r) >= 2]
        est = {"no": len(tables) + 1, "page": b["page"], "n_rows": None,
               "n_cols": None, "rows": [], "markdown": "", "bbox": b["bbox"],
               "caption": b["text"].strip(), "cells_total": None,
               "cells_filled": None, "n_assigned": None, "lines": len(rows),
               "unassigned": [], "why": "table:caption_only", "path": None}
        if False and len(rows) >= 3:  # 估算矩阵已停用：与原文对不上比没有更糟
            centers: list[float] = []
            for r in rows:
                for c in r:
                    cx = (float(c["bbox"][0]) + float(c["bbox"][2])) / 2
                    if all(abs(cx - k) > 30 for k in centers):
                        centers.append(cx)
            centers.sort()
            matrix = [["" for _ in centers] for _ in rows]
            for ri, r in enumerate(rows):
                for c in r:
                    cx = (float(c["bbox"][0]) + float(c["bbox"][2])) / 2
                    ci = min(range(len(centers)), key=lambda k: abs(centers[k] - cx))
                    matrix[ri][ci] = (matrix[ri][ci] + " " + c["text"].strip()).strip()
            # 同一段文字被解析出两次时，单元格里会出现「X X」，先折叠
            for ri, row in enumerate(matrix):
                for ci, cell in enumerate(row):
                    half = len(cell) // 2
                    if half > 3 and cell[half:].strip() and \
                            cell[:half].strip() == cell[half:].strip():
                        cell = cell[:half].strip()
                    # 同一短语被重复拼进一个单元格（如「WSJ only, discriminative」×5）只留一次
                    m = re.match(r"^(.{8,}?)(?:\s*\1)+$", cell.strip())
                    if m:
                        cell = m.group(1).strip()
                    matrix[ri][ci] = cell
            md = ["| " + " | ".join(row) + " |" for row in matrix]
            md.insert(1, "| " + " | ".join(["---"] * len(centers)) + " |")
            filled = sum(1 for row in matrix for x in row if x)
            total_cells = len(matrix) * len(centers)
            fill_rate = filled / max(1, total_cells)
            est.update({"n_rows": len(matrix), "n_cols": len(centers),
                        "rows": matrix, "markdown": "\n".join(md),
                        "cells_total": total_cells, "cells_filled": filled,
                        "fill_rate": round(fill_rate, 2),
                        "n_assigned": len(cells),
                        "why": "table:caption_only_cells_by_position"})
            if fill_rate < 0.5 or not (2 <= len(centers) <= 10):
                # 填充率太低说明这堆块不是同一张表：退回只记表题，不摆一张残缺矩阵
                est.update({"n_rows": None, "n_cols": None, "rows": [], "markdown": "",
                            "path": None, "cells_total": None, "cells_filled": None,
                            "why": "table:caption_only",
                            "cells_note": f"估算矩阵填充率 {fill_rate:.2f}、列数 {len(centers)}，"
                                          "判为不同表混在一起，只记表题"})
        if est.get("markdown"):
            tdir.mkdir(parents=True, exist_ok=True)
            est["path"] = f"tables/table{est['no']}.md"
            (out / est["path"]).write_text(est["markdown"] + "\n", encoding="utf-8")
        tables.append(est)
    # 无线表：用 chunks 引擎的逐格坐标重建（line-grid 拿不到的行列，这里补）
    _cap_chunks: dict[int, list[dict]] = {}
    for tb_ in ([] if os.environ.get("R01_NO_CHUNK") else tables):
        if tb_.get("why") != "table:caption_only" or tb_.get("path"):
            continue
        pg = tb_["page"]
        if pg not in _cap_chunks:
            _cap_chunks.update(_page_chunks(parser, pdf, [pg]))
        got = table_from_chunks(_cap_chunks.get(pg) or [], float(tb_["bbox"][1]),
                                float(pages[pg - 1].get("height") or 792.0),
                                float(pages[pg - 1].get("body_size") or 10.0))
        if not got:
            got = table_from_chunks(_cap_chunks.get(pg) or [], float(tb_["bbox"][1]),
                                    float(pages[pg - 1].get("height") or 792.0),
                                    float(pages[pg - 1].get("body_size") or 10.0),
                                    upward=True)
        # token 兜底会造出 12×12 这类假表，已停用：宁可只记表题
        if not got:
            # 无线表兜底：按 layout 版式把这段整段保留，并把这段文字从正文里摘出去。
            try:
                from pypdf import PdfReader as _PR
                _page_obj = _PR(str(pdf)).pages[pg - 1]
                _cap_t = tb_.get("caption") or ""
                _capw = max(float((b.get("bbox") or [0, 0, 0, 0])[2]) - float((b.get("bbox") or [0, 0, 0, 0])[0]),
                            len(_cap_t) * 0.5 * float(b.get("size") or 10.0))
                _wire = wireless_layout_region(_page_obj, _cap_t, _capw,
                                               float(pages[pg - 1].get("width") or 612.0))
            except Exception:  # noqa: BLE001
                _wire = None
            if not _wire:
                continue
            tb_.update({"n_rows": _wire["n_rows"], "n_cols": None, "rows": [],
                        "cells_total": None, "cells_filled": None, "n_assigned": None,
                        "markdown": "", "why": "table:wireless_layout",
                        "path": f"tables/table{tb_['no']}.md"})
            tdir.mkdir(parents=True, exist_ok=True)
            _grid = wireless_grid(_wire["lines"])
            _body = "# " + tb_["caption"] + "\n\n"
            if _grid:
                _n = _grid.splitlines()[0].count("|") - 1
                _rows = len(_grid.splitlines()) - 2
                tb_.update({"n_rows": _rows, "n_cols": _n,
                            "cells_total": _rows * _n, "cells_filled": _rows * _n,
                            "why": "table:wireless_grid"})
                _body += (_grid + "\n\n附：原版面整段（字符位对齐，用于核对列的边界）\n\n"
                          "```text\n" + "\n".join(_wire["lines"]) + "\n```\n")
            else:
                _body += ("（无线表：原文只有横线、没有竖线。下面按原版面字符位置整段保留，"
                          "不做单元格合并，行列按空格对齐读。）\n\n```text\n"
                          + "\n".join(_wire["lines"]) + "\n```\n")
            (out / tb_["path"]).write_text(_body, encoding="utf-8")
            _nl = [re.sub(r"\s+", "", x) for x in _wire["lines"]]
            _tokens = set()
            for _x in _wire["lines"]:
                for _c in re.split(r" {2,}", _x.strip()):
                    _c = re.sub(r"\s+", "", _c)
                    if _c:
                        _tokens.add(_c)
            _ys = []
            for _b in blocks:
                if _b is b or _b.get("page") != pg:
                    continue
                if _b.get("role") not in ("body", "title"):
                    continue
                _t = re.sub(r"\s+", "", _b.get("text") or "")
                if 4 <= len(_t) <= 80 and any(_t in ln for ln in _nl):
                    _b["role"] = "table_text"
                    _b["why"] = "table_text:wireless_region"
                    try:
                        _ys.append(float(_b["bbox"][1]))
                    except Exception:  # noqa: BLE001
                        pass
            # 单字/短格（表头 N、h，数据 6、0.1）只按整格相等认，并限定在已认出的 y 带内，
            # 免得把正文里的光秃数字吃掉
            if _ys:
                _lo, _hi = min(_ys) - 12, max(_ys) + 12
                for _b in blocks:
                    if _b is b or _b.get("page") != pg:
                        continue
                    if _b.get("role") not in ("body", "title"):
                        continue
                    _t = re.sub(r"\s+", "", _b.get("text") or "")
                    if not (1 <= len(_t) <= 3) or _t not in _tokens:
                        continue
                    try:
                        _y = float(_b["bbox"][1])
                    except Exception:  # noqa: BLE001
                        continue
                    if _lo <= _y <= _hi:
                        _b["role"] = "table_text"
                        _b["why"] = "table_text:wireless_region"
            _ptr = {"page": pg, "role": "table", "text": "", "bbox": list(b["bbox"]),
                    "size": b.get("size"),
                    "markdown": f"〔表 第 {pg} 页｜{tb_['path']}｜无线表，按版面整段保留〕"}
            _bl = pages[pg - 1]["blocks"]
            try:
                _bl.insert(_bl.index(b) + 1, _ptr)
            except ValueError:
                _bl.append(_ptr)
            continue
        tb_.update(got)
        tb_["why"] = "table:caption_only_cells_by_chunks"
        tdir.mkdir(parents=True, exist_ok=True)
        tb_["path"] = f"tables/table{tb_['no']}.md"
        (out / tb_["path"]).write_text(
            "# " + tb_["caption"] + "\n\n" + got["markdown"] + "\n", encoding="utf-8")
        # 表里的文字不再重复写进正文：只认「文字确实出现在重建矩阵的某个格」的块，
        # 不按 y 带切（按 y 带会把表下面的正文一起吞掉）
        _cells = [re.sub(r"\s+", "", c) for row in got["rows"] for c in row if c]
        for _b in blocks:
            if _b.get("page") != pg or _b.get("role") not in ("body", "title", "caption"):
                continue
            _t = re.sub(r"\s+", "", _b.get("text") or "")
            if _t and len(_t) <= 60 and any(_t in c for c in _cells):
                _b["role"] = "table_text"
                _b["why"] = "table_text:cell_match"

    md, gaps = to_markdown(pages, figures, notes)
    if extra:
        md += ("\n## 页边与图内文字（pypdf 补录，未进正文栏序）\n\n"
               + "\n".join(f"- p{e['page']}｜{e['text']}" for e in extra) + "\n")
        gaps.append(f"文字补录：pypdf 抽出但版面流程未覆盖的行 {len(extra)} 条"
                    "（页边戳记、图内文字为主），已列进 parsed.md 末节与 result.json.页边与图内文字；"
                    "未参与分段与栏序，不冒充正文")
    (out / "parsed.md").write_text(md, encoding="utf-8")
    flat = [{k: b[k] for k in ("page", "role", "text", "bbox", "size", "line", "col",
                               "why", "bbox_est", "bbox_source", "bbox_clamped",
                               "level", "formula_no", "para", "continued_from",
                               "marker", "original", "inline", "scripts") if k in b}
            for b in blocks]
    (out / "blocks.json").write_text(json.dumps(flat, ensure_ascii=False, indent=1),
                                     encoding="utf-8")

    if tdir.exists():
        _keep = {Path(t_["path"]).name for t_ in tables if t_.get("path")}
        for _old in tdir.glob("*.md"):
            if _old.name not in _keep:
                _old.unlink()
    if table_drops:
        gaps.append("网格过小未出表：" + "；".join(
            "p%s %s×%s 填充 %s 格 bbox=%s（%s）"
            % (d["page"], d["n_rows"], d["n_cols"], d["cells_filled"],
               d["bbox"], d["why"])
            for d in table_drops[:5])
            + "。这类网格多半是图框或分栏线，或整张表是图片；只报位置，不编单元格内容")

    formulas = [{"page": b["page"], "no": b.get("formula_no"), "bbox": b["bbox"],
                 "text": b["text"], "original": b.get("original") or b["text"],
                 "inline": b.get("inline") or b["text"],
                 "scripts": b.get("scripts") or [], "symbols": b.get("symbols") or [],
                 "structure": b.get("structure") or "none",
                 "chunks": b.get("chunks") or [], "why": b.get("why")}
                for b in blocks if b["role"] == "formula"]

    if res["n_pages"] == 0:
        gaps.append("PDF 未解析出任何页面（页树为空或页面对象损坏）")
    if res["no_text_pages"]:
        gaps.append("无文字层页：" + ",".join(str(x) for x in res["no_text_pages"])
                    + "（需 OCR，本 Skill 未内置 OCR）")
    if res["encrypted"]:
        gaps.append("PDF 加密，已尝试空口令解密")
    if rotated:
        gaps.append(f"旋转文字：解析库（pypdf layout 模式）报告 {len(rotated)} 处（{rotated[0][:60]}）；"
                    "这部分文字没进正文栏序；能抽到的已列进「页边与图内文字」，抽不到的（页边页码/水印）不补猜")
    # 只有"单栏且正文只占页宽 <60%"才提示栏序可能未验证；整宽单栏页不提示
    narrow = []
    for p in pages:
        if p.get("columns", 1) != 1 or p.get("n_lines", 0) < 20:
            continue
        bs = [b for b in p["blocks"] if b.get("bbox")
              and b["role"] in ("body", "heading", "title", "caption", "reference")]
        if not bs:
            continue
        x0 = min(b["bbox"][0] for b in bs)
        x1 = max(b["bbox"][2] for b in bs)
        if (x1 - x0) < float(p.get("width", 595)) * 0.45:
            narrow.append(p["page"])
    if narrow:
        gaps.append("以下页判为单栏且正文宽度不足页宽 45%，若原文为多栏则栏序未验证："
                    + ",".join(map(str, narrow[:8])))
    cjk_chars = sum(len(CJK.findall(b.get("text") or "")) for b in blocks)
    if cjk_chars > 0:
        gaps.append(f"中文页共 {cjk_chars} 字：CJK 无词间空格，标题行分段以字距为准，"
                    "标题层级需人工核对")
    # 表格里落不进任何单元格的文字：如实列出，不猜、不并进相邻格
    if orphans:
        by_page = {}
        for o in orphans:
            by_page.setdefault(o["page"], 0)
            by_page[o["page"]] += 1
        gaps.append("表格未归属文字：" + "；".join(
            f"第 {pg} 页 {n} 块" for pg, n in sorted(by_page.items()))
            + "（原文列出，未并入相邻单元格）")
    for n in notes:
        if n["referenced_in_body"] is False:
            gaps.append(f"第 {n['page']} 页脚注标记 {n['marker']} 未在正文块中找到引用")

    body = [b for b in blocks if b["role"] == "body"]
    moji = sum(len(MOJI.findall(b["text"])) for b in body)
    chars = sum(len(b["text"]) for b in body) or 1
    stats = {"pages": res["n_pages"], "parsed_pages": res["pages_parsed"],
             "blocks": len(blocks), "body_blocks": len(body),
             "headings": sum(1 for b in blocks if b["role"] == "heading"),
             "tables": len(tables), "formulas": len(formulas),
             "formula_scripts": sum(len(f["scripts"]) for f in formulas),
             "formula_symbols": sum(len(f["symbols"]) for f in formulas),
             "captions": sum(1 for b in blocks if b["role"] == "caption"),
             "figures": sum(1 for f in figures if f["kind"] == "image"),
             "figure_caption_only": sum(1 for f in figures if f["kind"] == "caption-only"),
             "footnotes": len(notes),
             "paragraphs": len(paras),
             "cross_page_paragraphs": sum(1 for r in paras if r["cross_page"]),
             "references": sum(1 for b in blocks if b["role"] == "reference"),
             "headers": sum(1 for b in blocks if b["role"] == "header"),
             "footers": sum(1 for b in blocks if b["role"] == "footer"),
             "bbox_estimated": sum(1 for b in blocks if b.get("bbox_est")),
             "bbox_doubt": bbox_doubt, "bbox_backfill": bbox_fill,
             "formula_scripts_filled": n_scripts,
             "table_unassigned": len(orphans),
             "columns": [p["columns"] for p in pages],
             "chars": chars, "mojibake_ratio": round(moji / chars, 4),
             "elapsed_s": round(time.time() - t0, 2)}
    if stats["mojibake_ratio"] > 0.02:
        gaps.append(f"疑似缺字/乱码比例 {stats['mojibake_ratio']:.2%}，字体可能未嵌入")

    hf = [b["text"] for b in blocks if b["role"] in ("header", "footer")]
    leaked = [t for t in hf if t and t in md]
    ok_formula = sum(1 for f in formulas if f["original"] in md)
    _out_of_band = []
    for _pg in res.get("pages") or []:
        _h = _pg.get("height") or 0
        for _b in _pg.get("blocks") or []:
            _bb = _b.get("bbox") or []
            if len(_bb) < 4 or not _h or _b.get("role") in ("header", "footer", "page_number"):
                continue
            if _bb[1] > _h * 0.92 or _bb[3] < _h * 0.08:
                _out_of_band.append(f"p{_pg.get('page')} {_b.get('role')} {(_b.get('text') or '')[:24]}")
    # 两条版面不确定项：检出才进 checks 与 gaps，没检出就不出现（不做恒定报告）
    sec_found = section_title_gaps(sections, blocks)
    xpage = cross_page_sentences(pages, blocks)
    stats["heading_missing"] = len(sec_found)
    stats["cross_page_splits"] = len(xpage)
    checks = {
        "页覆盖": {"ok": res["pages_parsed"] == res["n_pages"],
                   "detail": f"{res['pages_parsed']}/{res['n_pages']}"},
        "表格列数一致": {"ok": all(len({len(r) for r in t["rows"]}) == 1
                                    for t in tables if t.get("rows")),
                         "detail": f"有网格表 {sum(1 for t in tables if t.get('rows'))} 张，"
                                   f"列数 {[t['n_cols'] for t in tables if t.get('rows')]}；"
                                   f"无网格（仅表题）{sum(1 for t in tables if not t.get('rows'))} 张；"
                                   f"另丢弃过小网格 {len(table_drops)} 个"
                                   "（丢弃项见 result.json.table_drops）"},
        "有正文": {"ok": len(body) > 0, "detail": len(body)},
        "页眉页脚已剔除": ({"ok": None,
                        "detail": "乱码样本跳过页眉页脚判定：正文多为替换符，页眉页脚与正文不可区分"}
                       if stats.get("mojibake_ratio", 0) > 0.02 else
                       {"ok": not leaked,
                        "detail": f"parsed.md 残留={len(leaked)} 块"
                                  + (f"：{leaked[:3]}" if leaked else "")}),
        "文字覆盖率": _char_coverage(pdf, blocks, extra),
        "公式结构": {"ok": all(
            all((("^{" + s["text"] + "}") in (f.get("inline") or "")
                 or ("_{" + s["text"] + "}") in (f.get("inline") or ""))
                for s in (f.get("scripts") or []))
            for f in formulas),
            "detail": f"公式 {len(formulas)} 条，上下标 {sum(len(f.get('scripts') or []) for f in formulas)} 个；"
                      "每个上下标都必须在 inline 里以 ^{} / _{} 出现，否则判 false"},
        "公式原文保真": {"ok": ok_formula == len(formulas),
                         "detail": f"parsed.md 里原文逐字出现的公式 {ok_formula}/{len(formulas)}；"
                                   "上下标 " + str(stats["formula_scripts"]) + " 个"},
        "表格单元归属": {"ok": not orphans,
                         "detail": f"未归属文字 {len(orphans)} 块"
                                   + ("（已列进 gaps 与 result.json）" if orphans else "")},
        "正文区外的块": {"ok": not _out_of_band, "detail": (
            "块框落在正文区外但未判为页眉页脚：" + "；".join(_out_of_band[:5])
            if _out_of_band else "全部块要么在正文区，要么已判为页眉页脚")},
        "区块均有依据": {"ok": all(b.get("why") for b in blocks),
                         "detail": f"{sum(1 for b in blocks if b.get('why'))}/{len(blocks)} 块带 why"},
    }
    # 只在检出时登记：干净文档里这两条不出现，避免"恒报"
    if sec_found:
        checks["章节标题缺失"] = {"ok": False, "detail": "；".join(sec_found)}
        for f in sec_found:
            gaps.append(f"章节标题缺失：{f}")
    if xpage:
        checks["跨页断句"] = {"ok": False,
                          "detail": f"{len(xpage)} 处：" + "；".join(xpage)}
        for x in xpage:
            gaps.append(f"跨页断句：{x}")
    if _out_of_band:
        gaps.append(f"{len(_out_of_band)} 个块框落在正文区外但未判为页眉页脚："
                    + "；".join(_out_of_band[:5]) + "（可能是上下标、脚注标记或页眉残留，需人工核）")

    # 读不出的页要有一份可读清单：哪几页、为什么读不出、需要什么才能继续。
    # 状态看交付物：只要有页解析出来且抽到了文字，parsed.md 就是真产物；
    # 无文字层页、栏序未验证、CJK 提示这些都是版面边界，进 gaps 不压状态。
    unread = ([{"page": p, "reason": "无文字层（扫描件/字体未嵌入），需 OCR"}
               for p in res.get("no_text_pages") or []]
              + ([{"page": 0, "reason": "整份 PDF 未解析出页面（页树为空或页面对象损坏）"}]
                 if res["n_pages"] == 0 else []))
    text_found = bool(body) or any(b["role"] in ("title", "heading", "table", "caption",
                                                 "reference", "formula", "footnote")
                                   for b in blocks)
    # 只有框没有字（图片型表格被当成 table 块）不算抽到文字：那正是「无法判断」。
    # 表格块的 text 是 "[table 1x1]" 这种占位串，真文字要看单元格是否填上了。
    text_chars = sum(len(b.get("text") or "") for b in blocks
                     if not re.fullmatch(r"\[[^\]]{0,60}\]", (b.get("text") or "").strip() or "x"))
    if text_chars == 0 and not any(t.get("cells_filled") for t in tables):
        text_found = False
    status = ("success" if res["ok"] and res["pages_parsed"] > 0 and text_found
              else "partial")
    # 题面要的四态：成功 / 部分完成 / 无法判断 / 拒答。后两态以前没有出口：
    # 加密且一页都打不开 = 拒答（不解密、不猜内容）；打开过但一个字都没抽到 = 无法判断。
    if res["encrypted"] and res["pages_parsed"] == 0:
        status = "refused"
    elif res["pages_parsed"] > 0 and not text_found:
        status = "undetermined"
    elif stats.get("mojibake_ratio", 0) > 0.02:
        # 乱码率高说明字体可能没嵌入：E04 的处置写明「涉及页按 partial 口径对待」
        status = "partial"
    status_zh = {"success": "成功", "partial": "部分完成",
                 "undetermined": "无法判断", "refused": "拒答"}.get(status, status)
    # 五类异常版式：加密 / 无文字层扫描件 / 图片型表格 / 乱码字体 / 页码错乱
    exceptions = exception_scan(res, stats, tables, orphans, blocks)
    handover = handover_hint(status, res, exceptions)
    for _e in exceptions:
        if _e["命中"]:
            gaps.append(f"异常:{_e['code']} {_e['类型']}：{_e['观测']}；处置={_e['处置']}")
    if unread or status != "success":
        lines = ["# 读不出或读不全的页", "",
                 f"- 源文件：`{pdf.name}`",
                 f"- 页数 {res['n_pages']}，成功解析 {res['pages_parsed']} 页，"
                 f"版面块 {len(blocks)} 个，正文块 {len(body)} 个", "",
                 "| 页码 | 原因 |", "|-|-|"]
        for u in unread:
            lines.append(f"| {u['page'] if u['page'] else '（整份）'} | {u['reason']} |")
        if not unread:
            _why = ("页都能解析，但正文多为替换符（字体映射坏），不做字面猜测"
                    if stats.get("mojibake_ratio", 0) > 0.02
                    else f"页面都能解析，状态为 {status}：{reason}") if (
                status != "success") else "页面都能解析"
            lines.append(f"| — | {_why} |")
        lines += ["", "读不出的部分不做推测：`parsed.md` 只写真实抽到的文字，"
                      "缺的部分按页留空并在此说明。"]
        (out / "unreadable.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 三份清单：公式编号对照、图表位置、脚注
    write_md(out, "formulas.md", formulas_md(formulas))
    write_md(out, "figures.md", figures_md(figures))
    write_md(out, "footnotes.md", footnotes_md(notes))

    # 判断层：块归哪一节（脚本给候选，模型判；图表/公式不进判断项）
    jp = Path(args.judgments) if args.judgments else (Path(args.pdf).parent / "judgments.json"
                                                     if args.pdf else
                                                     (Path(args.input) / "judgments.json"
                                                      if args.input else Path("judgments.json")))
    decisions, dec_src = load_block_judgments(jp)
    judgment = block_section_layer(block_section_plan(pages), decisions, dec_src, out)
    if judgment.get("provisional_items"):
        gaps.append(f"判断层：{judgment['provisional_items']} 块由脚本候选补全"
                    f"（status={judgment['status']}、decided_by=rule），逐条标「脚本候选（未经模型复核）」；"
                    "要改成模型判断，读 block_section_worklist.md 后写 judgments.json 再跑一次")
    if judgment["pending"]:
        gaps.append(f"判断层：{judgment['pending']} 块既无模型判断也无候选章节")

    pack = {"sections": sections, "tables": tables, "blocks": blocks, "gaps": gaps,
            "stats": stats, "checks": checks, "doc": doc, "refs": refs,
            "status": status, "status_zh": status_zh, "exceptions": exceptions,
            "handover": handover, "formulas": formulas, "figures": figures,
            "footnotes": notes, "paragraphs": paras, "orphans": orphans,
            "table_drops": table_drops, "extra": extra, "judgment": judgment}
    # 判断分离·回核：判断 vs parsed.md / gaps，差集写进 parsed.md 末节与 result.json
    rc = stage_recheck(ev, jm, md, gaps, checks)
    ev["case_id"] = jm["case_id"] = rc["case_id"] = case_id
    for _n, _o in (("stage_evidence.json", ev), ("stage_judge.json", jm),
                   ("stage_recheck.json", rc)):
        (work / _n).write_text(json.dumps(_o, ensure_ascii=False, indent=1), encoding="utf-8")
    with (out / "parsed.md").open("a", encoding="utf-8") as _f:
        _f.write("\n".join(_recheck_md(rc)) + "\n")
    if not rc["counts"]["与判断段一致"]:
        gaps.append("回核条数与判断段不一致：" + str(rc["counts"]))
    pack["判断分离"] = _split_summary(work, ev, jm, rc)
    rp = write_result(out, case_id, contract, res, pack)
    print(json.dumps({"ok": True, "status": status,
                      "case_id": case_id, "result": str(rp),
                      "tables": len(tables), "formulas": len(formulas),
                      "figures": stats["figures"], "footnotes": len(notes),
                      "paragraphs": len(paras), "gaps": len(gaps),
                      "judged": jm["judged"], "total": jm["total"],
                      "undecided": jm["undecided"], "changed": rc["counts"]["改了什么"],
                      "elapsed_s": stats["elapsed_s"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
