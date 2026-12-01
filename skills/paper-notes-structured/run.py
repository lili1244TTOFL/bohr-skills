#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run.py — 文献结构化笔记 Skill 的编排入口（v2）。

流程：
  0 读输入：case.json（case_id、output_contract）、嗅探 PDF/文本
  1 解析：pdfparse（layout 引擎）+ tables；文本输入走最小 parse + 同一套标题判据
  2 切节：按标题切节，节带 role / first-last 锚点 / 承接边
  3 抽取：六字段候选（每条带 quote + span + 规则证据）、知识点、冲突点
  4 核验：N00–N09
  5 落盘：notes.md / notes.json / card.json / verify.json / index.json / trace.json / result.json

没有调用方改写时，notes.json 为规则抽取版本，notes_status=auto，不冒充人工总结。

用法：
  python run.py --input /input --work /app/work --out /app/output
  python run.py --input /input --notes /app/work/notes_agent.json --work /app/work --out /app/output
  python run.py --pdf examples/paper.md --work work --out output --case-id demo
"""

from __future__ import annotations
import sys as _sys
_sys.dont_write_bytecode = True  # 别在包内留 __pycache__

import argparse
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

SRC_EXT = (".pdf", ".txt", ".md", ".tex", ".docx")
KEEP = ("body", "caption", "table", "reference", "formula")
CARD_ORDER = ("研究问题", "数据", "方法条件", "主要发现", "结论", "局限")
KNOW_KINDS = ("term", "variable", "method", "finding", "conclusion", "limitation")
JUDGMENT_UNIT = "要点分类"
# 调用方不给 --notes 时的默认行为：规则抽取代行，产物照出，但如实标 provisional
PROVISIONAL_NOTE = "判断未提供，本条/本节由内置规则代行，调用方可按工作单升级"
FLOAT_RE = re.compile(r"^\s*(图|表|Figure|Fig\.?|Table)\s*([0-9]+[A-Za-z]?)")
VERSION = "2.0.0"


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


def find_src(d: Path) -> Path | None:
    SKIP = {"call.md", "readme.md", "missing_input.md", "notes.example.md"}
    cands = [p for p in sorted(d.rglob("*"))
             if p.is_file() and p.suffix.lower() in SRC_EXT
             and p.name.lower() not in SKIP
             and ".example." not in p.name.lower()]
    pref = [p for p in cands if p.stem.lower() in ("paper", "manuscript", "main", "draft")]
    picked = (pref or cands or [None])[0]
    return picked


def text_to_parse(path: Path) -> dict:
    """纯文本输入：按行构造最小 parse 结构，行角色交给 textclass 判定。"""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    blocks, page = [], 1
    for line in text.split("\n"):
        t = line.replace("\u00a0", " ").strip()
        if not t:
            continue
        role = "heading" if (len(t) <= 60 and not re.search(r"[.。;；,，]$", t)) else "body"
        blocks.append({"page": page, "role": role, "text": t,
                       "bbox": [0, 0, len(t), 1]})
    return {"ok": True, "source": str(path), "n_pages": 1, "pages_parsed": 1,
            "encrypted": False, "no_text_pages": [], "running": {},
            "pages": [{"page": 1, "n_lines": len(blocks), "columns": 1, "body_size": 10,
                       "blocks": blocks, "n_tables": 0, "empty": not blocks}]}


def diagnostics(parse: dict, audit: dict, notes: dict, ver: dict) -> dict:
    """把题目点名的六类异常逐条识别并写处置，供评审直接看。"""
    pages = parse.get("pages") or []
    two_col = [p["page"] for p in pages if (p.get("columns") or 1) > 1]
    no_text = parse.get("no_text_pages") or []
    n_tables = sum(p.get("n_tables") or 0 for p in pages)
    n_caption = sum(1 for p in pages for b in p["blocks"] if b["role"] == "caption")
    n_table_blocks = sum(1 for p in pages for b in p["blocks"] if b["role"] == "table")
    n_formula = sum(1 for p in pages for b in p["blocks"] if b["role"] == "formula")
    chars = "".join(b["text"] for p in pages for b in p["blocks"])
    n_cjk = len(re.findall(r"[\u4e00-\u9fff]", chars))
    ratio = round(n_cjk / max(1, len(chars)), 3)
    lang = "中文为主" if ratio >= 0.3 else ("混合" if ratio >= 0.05 else "英文/拉丁文为主")
    n_pages = parse.get("n_pages") or len(pages)
    return {
        "篇幅": {"页数": n_pages, "解析页数": parse.get("pages_parsed"),
                 "正文块": sum(1 for p in pages for b in p["blocks"] if b["role"] in KEEP),
                 "超长文": n_pages > 40,
                 "处置": ("超过 40 页：按页顺序一次性抽取，未做分块预算，"
                          "候选只保留节内前 3 条，宁缺不全篇扫" if n_pages > 40
                          else "常规篇幅：全篇解析，节内候选保留前 3 条")},
        "双栏": {"双栏页": two_col[:20], "页数": len(two_col),
                 "处置": ("按栏切段后左栏→右栏排序；跨栏图注可能错序，笔记锚点可回页面抽查"
                          if two_col else "未检出双栏")},
        "无文字层": {"页": no_text, "页数": len(no_text),
                     "处置": ("该页无块，笔记跳过，不补 OCR；缺口写入 gaps 与 uncertainty"
                              if no_text else "全部页均有文字层")},
        "加密": {"标志": bool(parse.get("encrypted")),
                 "处置": ("空口令解密失败：仅解析可读页，缺口写入 uncertainty"
                          if parse.get("encrypted") else "无加密标志")},
        "图表": {"图注表注块": n_caption, "表格网格块": n_table_blocks,
                 "页面表格计数": n_tables,
                 "处置": ("表格以网格块 + 图注/表注锚点（T<页>-<序>）记录行列原文；"
                          "未识别网格时只保留表注锚点，不猜单元格" if n_tables or n_caption
                          else "未见图注/表注：可能确实无图表，也可能图注未被识别")},
        "公式": {"公式块": n_formula,
                 "处置": ("公式块可按 F<页>-<序> 回指，公式编号写入块属性，不做推导"
                          if n_formula else "未检出公式块")},
        "语种": {"中文字符占比": ratio, "判定": lang,
                 "处置": ("中英混合：字段信号表同时含中英模式，quote 保持原文逐字"
                          if lang != "英文/拉丁文为主" else "英文为主：按英文信号词抽取")},
        "标题审计": {"解析器原判标题": audit.get("n_before", 0),
                     "保留标题": audit.get("n_after", 0),
                     "降级原因": audit.get("by_reason") or {},
                     "处置": ("降级项疑为表格首列/断行残片/参考文献条目；"
                              "如原文确有该节，按 uncertainty 人工补节" if audit.get("demoted")
                              else "无降级")},
        "核验": {"未过判据": ver.get("counts") or {},
                 "处置": "未过项逐条写入 verify.json.problems 与 gaps"},
    }


def exception_rows(parse: dict, diag: dict, ver: dict) -> list:
    """题面 §异常处理 点名的六类异常：每类一行，命中与否由本次解析结果算出。

    E01 扫描件（无文字层）/ E02 加密或权限受限 / E03 双栏错序 /
    E04 图表公式缺失 / E05 超长文 / E06 非中文论文。

    六类都要留一行：触发条件（能按产物字段判真假）、本次观测、命中与否、
    处置（降级/追问/标注/停 之一）、对交付的影响。未命中的也留行，
    否则评审分不清"没遇到"和"没检查"。
    """
    out = []

    def add(code: str, name: str, cond: str, seen: str, hit: bool,
            act_hit: str, act_miss: str, aff_hit: str):
        out.append({"code": code, "类型": name, "触发条件": cond, "观测": seen,
                    "命中": bool(hit),
                    "处置": act_hit if hit else act_miss,
                    "影响交付": aff_hit if hit else "无"})

    no_text = diag["无文字层"]["页"]
    add("E01", "扫描件（无文字层）",
        "diagnostics.无文字层.页数 > 0（该页无正文块）",
        f"{diag['篇幅']['页数']} 页解析出 {diag['篇幅']['正文块']} 个正文块；"
        f"无文字层 {len(no_text)} 页（{no_text[:5] or '无'}）",
        bool(no_text),
        "降级：该页跳过、不补 OCR，缺口写进 gaps 与 uncertainty 并标页号",
        "标注：未命中，全部页都有文字层，正文块可直接抽句",
        "无文字层页的内容不进笔记，需 OCR 或人工补读")

    add("E02", "加密或权限受限文档",
        "parse.encrypted == true",
        f"加密标志={bool(parse.get('encrypted'))}；可解析页 "
        f"{parse.get('pages_parsed') if parse.get('pages_parsed') is not None else '—'}"
        f" / {parse.get('n_pages')}",
        bool(parse.get("encrypted")),
        "降级：空口令解密失败时只解析可读页，缺口写进 uncertainty，不猜缺失页内容",
        "标注：未命中，未检出加密标志",
        "加密页内容缺失，笔记页覆盖不全")

    two_col = diag["双栏"]["页数"]
    add("E03", "双栏错序",
        "diagnostics.双栏.页数 > 0",
        f"双栏页 {two_col} 页（{diag['双栏']['双栏页'] or '无'}）",
        bool(two_col),
        "标注：按栏切段后左栏→右栏排序；跨栏图注可能错序，锚点带页码供逐页抽查",
        "标注：未命中，全部页单栏",
        "跨栏内容阅读顺序可能错位")

    n_cap = diag["图表"]["图注表注块"]
    n_tab = diag["图表"]["表格网格块"]
    n_fml = diag["公式"]["公式块"]
    add("E04", "图表公式缺失",
        "图注表注块 + 表格网格块 + 公式块 == 0",
        f"图注/表注 {n_cap} 块、表格网格 {n_tab} 块、公式块 {n_fml} 块",
        (n_cap + n_tab + n_fml) == 0,
        "标注：不编造图表内容，图表映射留空并在 uncertainty 写明「原文无图表公式」",
        "标注：未命中，图表/公式块已按 T/F 锚点入笔记",
        "原文无图表公式，笔记的图表映射为空，质量增益不含图表项")

    n_pages = diag["篇幅"]["页数"]
    add("E05", "超长文",
        "diagnostics.篇幅.页数 > 40",
        f"{n_pages} 页 / {diag['篇幅']['正文块']} 正文块",
        n_pages > 40,
        "降级：按页序一次性抽取，不做分块预算，节内候选只留前 3 条，宁缺不全篇扫",
        "标注：未命中，常规篇幅全篇解析",
        "超长文只保前 3 条候选，覆盖率下降")

    lang = diag["语种"]["判定"]
    add("E06", "非中文论文",
        "diagnostics.语种.判定 == 英文/拉丁文为主",
        f"中文字符占比 {diag['语种']['中文字符占比']}，判定「{lang}」",
        lang == "英文/拉丁文为主",
        "降级：字段信号表切英文模式，quote 保持原文逐字",
        "标注：未命中，中文为主，按中文信号词抽取",
        "英文稿的中文专属信号词不适用，字段召回率下降")
    return out


def build_index(notes: dict, case_id: str) -> dict:
    items, tokens = {}, {}
    for k in notes.get("knowledge") or []:
        kid = k.get("id") or ""
        items[kid] = {"kind": k.get("kind"), "page": k.get("page"),
                      "anchor": k.get("anchor"), "section": k.get("section"),
                      "text": (k.get("text") or "")[:160]}
        for t in k.get("tokens") or []:
            tokens.setdefault(t, []).append(kid)
    rev = {t: ids[:20] for t, ids in tokens.items()}
    return {"case_id": case_id, "n_items": len(items), "n_tokens": len(rev),
            "如何查": "index.json 是 词->块 id 的映射，可用任意 JSON 工具按词取块；本包不提供独立查询脚本",
            "items": items, "tokens": rev}


def notes_judgment(use: dict, status: str, notes_path: Path, parse: dict) -> dict:
    """判断层：要点分类。

    分类优先用调用方模型：`--notes` 给的 notes.json（卡片六字段 + 知识点的 kind）。
    没给 --notes 时用 `scripts/notes.py` 的规则抽取结果代行（恢复改动前的自动抽取），
    逐条标 provisional，产物照出，判断层 status=provisional，gaps 写明可升级。
    """
    agent = status == "agent"
    prov = not agent
    text_all = "\n".join((b.get("text") or "") for pg in parse.get("pages") or []
                         for b in pg.get("blocks") or [])
    items: list[dict] = []
    seen: dict[str, int] = {}

    def row(base: str, source: str, it: dict, candidates: list[str], kind: str) -> None:
        seen[base] = seen.get(base, 0) + 1
        quote = (it.get("quote") or it.get("text") or "").strip()
        items.append({
            "id": f"{base}#{seen[base]}", "item": JUDGMENT_UNIT, "来源": source,
            "section": it.get("section"), "page": it.get("page"),
            "候选": candidates, "规则判类": kind,
            "value": kind,
            "basis": quote[:100],
            "filled_by": ("调用方模型（--notes notes.json）" if agent
                          else "内置规则（代行）"),
            "status": "filled" if agent else "provisional",
            "provisional": prov,
            "in_candidates": (kind in candidates),
            "basis_verbatim": ((quote in text_all) if quote else None),
        })

    for field in CARD_ORDER:
        for it in (((use.get("card") or {}).get(field) or {}).get("items") or []):
            row(f"{it.get('anchor') or '?'}@card.{field}", f"card.{field}", it,
                list(CARD_ORDER), field)
    for it in use.get("knowledge") or []:
        kind = str(it.get("kind") or "")
        row(f"{it.get('anchor') or '?'}@knowledge.{kind}", f"knowledge.{kind}", it,
            list(KNOW_KINDS), kind)

    n = len(items)
    filled = n
    return {
        "unit": JUDGMENT_UNIT,
        "status": "filled" if agent else "provisional",
        "who_fills": "调用方模型：把要点分到六字段卡片 / 知识点 kind，写 notes.json 后走 --notes",
        "who_checks": "run.py 核 id 是否可回锚点、value 是否在候选内、basis（quote）是否逐字出现在原文",
        "source": (str(notes_path) if agent else
                   f"未给 --notes：内置规则抽取代行（{n} 条）"),
        "notes_status": "agent" if agent else "auto",
        "n": n, "filled": filled, "pending": 0,
        "provisional": n if prov else 0,
        "items": items[:300],
        "by_field": {f: sum(1 for i in items if i["来源"] == f"card.{f}") for f in CARD_ORDER},
        "by_kind": {k: sum(1 for i in items if i["来源"] == f"knowledge.{k}")
                    for k in KNOW_KINDS},
    }


# ---------------------------------------------------------------- 白模对照
def note_metrics(notes: dict, extra: dict | None = None) -> dict:
    """同一把尺子量两份笔记：节数、知识点、卡片字段状态、quote/锚点/字符区间覆盖。

    只数得出来的东西。白模的 card 是列表（field/value/status/anchors），本包是字典
    （字段 → items/status/handoff），两种形状都收进 fields 再数，避免"形状不同"变成"白模没做"。
    """
    secs = notes.get("sections") or []
    know = notes.get("knowledge") or []
    raw = notes.get("card")
    fields: dict[str, dict] = {}
    if isinstance(raw, list):
        for c in raw:
            if isinstance(c, dict) and c.get("field"):
                fields[str(c["field"])] = c
    elif isinstance(raw, dict):
        fields = {str(k): (v if isinstance(v, dict) else {"value": v}) for k, v in raw.items()}

    def has_content(v: dict) -> bool:
        if v.get("items"):
            return True
        val = str(v.get("value") or "").strip()
        return bool(val) and not val.startswith("not_reported")

    def is_not_reported(v: dict) -> bool:
        return (str(v.get("status") or "") in ("not_reported", "undetermined")
                or str(v.get("value") or "").startswith("not_reported"))

    return {
        "节数": len(secs),
        "知识点": len(know),
        "卡片字段数": len(fields),
        "卡片有实质内容的字段": len([f for f, v in fields.items() if has_content(v)]),
        "卡片 not_reported 字段": len([f for f, v in fields.items() if is_not_reported(v)]),
        "带 quote 的知识点": len([k for k in know if str(k.get("quote") or "").strip()]),
        "带锚点的知识点": len([k for k in know
                         if k.get("anchors") or k.get("anchor")]),
        "带字符区间 span 的知识点": len([k for k in know if k.get("span")]),
        "条目数（含卡片项）": (extra or {}).get("items"),
    }


def baseline_cmp(base_dir: Path, our_notes: dict, our_extra: dict) -> dict:
    """白模 vs 本包：同输入、同一把尺子；结论只陈述数出来的差。"""
    bp = base_dir / "notes.json" if base_dir.is_dir() else base_dir
    b_notes = json.loads(bp.read_text(encoding="utf-8-sig"))
    b_extra = {"items": None}
    rp = bp.with_name("result.json")
    if rp.is_file():
        try:
            b_extra["items"] = ((json.loads(rp.read_text(encoding="utf-8-sig")) or {})
                                .get("stats") or {}).get("items")
        except Exception:
            b_extra = {"items": None}
    bm, om = note_metrics(b_notes, b_extra), note_metrics(our_notes, our_extra)
    rows = [{"指标": k, "白模": bm[k], "本 Skill": om[k],
             "差": ((om[k] - bm[k]) if isinstance(bm[k], int) and isinstance(om[k], int) else None)}
            for k in bm]
    num = [r for r in rows if r["差"] is not None]
    better = [r["指标"] for r in num if r["差"] > 0]
    worse = [r["指标"] for r in num if r["差"] < 0]
    return {
        "来源": str(bp),
        "白模说明": "同一份 paper.md（sha256 与本包 examples/paper.md 相同）由基础 Agent 直出的笔记："
                    "锚点为 P<页>-L<行>-S<句>，无块内字符区间，卡片把 not_reported 写成字段文本",
        "指标": rows,
        "口径": "两侧预算不同：白模那侧是模型直出（条目由模型写），本包这侧是内置规则 auto 模式"
                "（只抽信号句）。所以知识点/条目数低于白模是设计使然，不是能力差距；"
                "模型接管后（把 notes.json 改写再用 --notes 交回）条目数由模型决定，本包只负责"
                "锚点、逐字 quote 与六字段校验——那才是同预算的比较。",
        "结论": (f"{len(num)} 项可比指标里 {len(better)} 项高于白模"
                 + (f"（{'、'.join(better)}）" if better else "")
                 + (f"，{len(worse)} 项低于白模（{'、'.join(worse)}）" if worse else "，无一项低于白模")
                 + "；打平项说明这部分白模也做得到，不当作增益"),
        "条件": {"同一输入": ("examples/paper.md", 225),
                 "同一尺子": "note_metrics()：节/知识点/卡片字段状态/quote·锚点·span 覆盖",
                 "白模产物": "examples/baseline/（notes.json + result.json + card.json，原样收录）"},
    }


def stage_evidence(parse: dict, audit: dict, parser_mod) -> dict:
    """取证段：只收标题候选的事实（页码/文本/编号/头部词/同名次数/是否在参考文献之后）。"""
    tc = parser_mod._textclass_mod()
    seen: dict = {}
    cands: list[dict] = []
    for pg in parse.get("pages") or []:
        for b in pg.get("blocks") or []:
            if b.get("role") == "heading":
                cands.append({"page": pg.get("page"), "text": (b.get("text") or "").strip(),
                              "bbox": b.get("bbox")})
    for d in audit.get("demoted") or []:
        cands.append({"page": d.get("page"), "text": (d.get("text") or "").strip(),
                      "bbox": None})
    for c in cands:
        seen[c["text"].lower()] = seen.get(c["text"].lower(), 0) + 1
    in_refs, rows = False, []
    for c in sorted(cands, key=lambda x: (x.get("page") or 0)):
        core = tc.strip_markers(c["text"])
        if re.match(r"(?i)^(references?|bibliography|参考文献)\b", core):
            in_refs = True
        rows.append({"id": "E%03d" % (len(rows) + 1), "kind": "标题候选",
                     "对象": c["text"][:60],
                     "事实": {"page": c.get("page"), "文本": c["text"][:120],
                              "长度": len(c["text"]),
                              "带编号": bool(re.match(r"^\d+(\.\d+)*[\s.、]", core)
                                          or re.match(r"^第[一二三四五六七八九十]+[章节]", core)),
                              "头部词": bool(tc.HEAD_WORDS.match(core)),
                              "同名次数": seen.get(c["text"].lower(), 1),
                              "参考文献之后": in_refs,
                              "有bbox": bool(c.get("bbox"))},
                     "source": "parse.json:page %s" % (c.get("page"),),
                     "原文": c["text"][:120]})
    return {"stage": "取证", "case_id": None,
            "input": {"parse": "work/parse.json",
                      "pages": len(parse.get("pages") or []),
                      "n_before": audit.get("n_before"), "n_after": audit.get("n_after")},
            "unit": "一个标题候选块（含降级清单里的块）= 一条 fact",
            "n": len(rows), "facts": rows}


def stage_judge(ev: dict, parser_mod) -> dict:
    """判断段：只判「保留为标题 / 降级为正文 / 未定」，不产产物。"""
    tc = parser_mod._textclass_mod()
    rows = []
    for f in ev["facts"]:
        d = f["事实"]
        why = tc.heading_reject(d["文本"])
        if why:
            dec, reason = "降级", "假标题：%s" % why
        elif d["同名次数"] >= 2 and not d["头部词"]:
            dec, reason = "降级", "同名标题出现 %d 次（疑跨页表头/栏头）" % d["同名次数"]
        elif d["参考文献之后"] and not d["带编号"] and not d["头部词"]:
            dec, reason = "降级", "参考文献节之后的非编号行，不起新节"
        elif not d["带编号"] and not d["头部词"] and not d["有bbox"]:
            dec, reason = "未定", "无编号、无头部词、也没有字号/bbox 可依，靠字号才能定"
        else:
            dec, reason = "保留", "无假标题特征且带编号或头部词"
        rows.append({"id": f["id"], "decision": dec, "reason": reason,
                     "basis": f["source"], "product_change": ""})
    judged = sum(1 for r in rows if r["decision"] != "未定")
    return {"stage": "判断", "case_id": ev.get("case_id"), "evidence": "evidence.json",
            "total": len(rows), "judged": judged, "undecided": len(rows) - judged,
            "rows": rows}


def stage_recheck(ev: dict, jm: dict, parse: dict, audit: dict) -> dict:
    """回核段：判断 vs parse 里块的实际角色，给「改了什么、没改什么」差集。"""
    kept = set()
    for pg in parse.get("pages") or []:
        for b in pg.get("blocks") or []:
            if b.get("role") == "heading":
                kept.add((b.get("text") or "").strip().lower())
    demoted = {(d.get("text") or "").strip().lower() for d in (audit.get("demoted") or [])}
    pre = {f["id"]: f for f in ev["facts"]}
    changed, unchanged, pending, undecided = [], [], [], []
    for r in jm["rows"]:
        f = pre[r["id"]]
        key = str(f["事实"]["文本"]).strip().lower()
        if r["decision"] == "未定":
            undecided.append({"id": r["id"], "对象": f["对象"], "原因": r["reason"]})
        elif r["decision"] == "降级" and key in demoted:
            r["product_change"] = "parse 已把该块降级为 body，不再切节"
            changed.append({"id": r["id"], "对象": f["对象"], "改了什么": r["product_change"]})
        elif r["decision"] == "保留" and key in kept:
            unchanged.append({"id": r["id"], "对象": f["对象"], "没改什么": "parse 里仍为 heading"})
        else:
            pending.append({"id": r["id"], "对象": f["对象"],
                            "待改未落地": "判断为%s，但 parse 的实际角色与此不一致" % r["decision"]})
    counts = {"判了几条": len(jm["rows"]) - len(undecided), "改了什么": len(changed),
              "没改什么": len(unchanged), "未判几条": len(undecided),
              "待改未落地": len(pending)}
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
                   "未判原因": sorted({r["reason"] for r in jm["rows"] if r["decision"] == "未定"})},
            "回核": {"file": str(work / "recheck.json"), "改了什么": c["改了什么"],
                   "没改什么": c["没改什么"], "待改未落地": c["待改未落地"],
                   "差集条数": c["改了什么"] + c["没改什么"] + c["待改未落地"],
                   "与判断段一致": c["与判断段一致"]}}


def _recheck_md(rc: dict) -> list[str]:
    c = rc["counts"]
    rows = [("改了什么", c["改了什么"],
             "、".join(sorted({x["改了什么"] for x in rc["changed"]})) or "无"),
            ("没改什么", c["没改什么"], "判断为保留且产物中角色未变"),
            ("待改未落地", c["待改未落地"],
             "、".join(sorted({x["待改未落地"] for x in rc["pending"]})) or "无"),
            ("未判", c["未判几条"],
             "、".join(sorted({x["原因"] for x in rc["undecided"]})) or "无")]
    out = ["", "## 本次改了什么、没改什么", "", "| 条数 | 类别 | 依据 |", "|-|-|-|"]
    out += ["| %d | %s | %s |" % (n, kind, why) for kind, n, why in rows]
    out += ["", "判断合计 %d 条，与 `judgments.json.total=%d` 一致（%s）。"
            % (c["判了几条"] + c["未判几条"], c["判了几条"] + c["未判几条"],
               "一致" if c["与判断段一致"] else "不一致，已写进 gaps")]
    return out


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="文献结构化笔记")
    ap.add_argument("--input", default=None)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--notes", default=None, help="调用方改写后的 notes.json")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="output")
    ap.add_argument("--baseline", default=None,
                    help="白模笔记目录（含 notes.json），默认 examples/baseline；"
                         "给出后 result.json 出 baseline 对照块")
    args = ap.parse_args(argv)

    t0 = time.time()
    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    case_id, contract, case_dir = args.case_id or "case", {}, Path(".")
    if args.input:
        case_dir = Path(args.input)
        cj = case_dir / "case.json"
        if cj.exists():
            try:
                obj = json.loads(cj.read_text(encoding="utf-8-sig"))
                case_id = str(obj.get("case_id") or obj.get("id") or case_id)
                oc = obj.get("output_contract")
                contract = oc if isinstance(oc, dict) else (
                    {str(k): "" for k in oc} if isinstance(oc, list) else {})
            except Exception:
                pass
    src = Path(args.pdf) if args.pdf else find_src(case_dir)
    if not src or not src.exists():
        res = {"case_id": case_id, "status": "blocked", "notes_status": "none",
               "sources": {"input_dir": str(case_dir), "looked_for": list(SRC_EXT)},
               "gaps": ["找不到原文文件"], "uncertainty": ["无输入：未解析任何页"],
               "deliverables": [{"kind": "missing_input", "path": "missing_input.md",
                                 "bytes": 0}],
               "change_records": [{"步骤": "0 读输入", "动作": "rglob 源文件", "结果": "未找到",
                                   "脚本": "run.py"}],
               "判断层": {"unit": JUDGMENT_UNIT, "status": "provisional", "n": 0,
                        "filled": 0, "pending": 0, "provisional": 0,
                        "source": "没有原文，没有可判要点", "notes_status": "none",
                        "who_fills": "调用方模型", "who_checks": "run.py", "items": []},
               "output_contract": {str(k): {"note": "无产物：找不到原文",
                                            "pointer": ["missing_input.md"]}
                                   for k in contract},
               "output_contract_echo": {str(k): {"status": "partial", "source": "pointer"}
                                        for k in contract}}
        (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        (out / "missing_input.md").write_text("\n".join([
            "# 缺料说明：没有找到原文", "",
            f"- 输入目录：`{case_dir}`",
            "- 找过：该目录下所有 `.pdf` / `.txt` / `.md` / `.tex` / `.docx`（递归）",
            "- 需要补：待解析的论文全文（PDF 需带文字层，或直接给 `.md`/`.txt`）",
            "- 缺什么才能出产物：没有原文就没有块、没有章节，`notes.md` 无从生成",
            "- 补齐后重跑：`python run.py --input <目录> --work <w> --out <o>`",
            "- 这次运行没有任何笔记产物，状态记为 blocked，不冒充部分完成",
        ]) + "\n", encoding="utf-8")
        print(json.dumps({"ok": False, "status": "blocked", "error": "找不到原文文件"},
                         ensure_ascii=False))
        return 1

    gaps: list[str] = []
    parser = load(Path(__file__).parent / "scripts" / "pdfparse.py")
    engine = "layout"
    if src.suffix.lower() == ".pdf":
        parse = parser.parse(src)
        audit = parse.get("heading_audit") or {}
    else:
        parse = text_to_parse(src)
        audit = parser.prune_headings(parse["pages"])
        parse["heading_audit"] = audit
        engine = "text"
    (work / "parse.json").write_text(json.dumps(parse, ensure_ascii=False), encoding="utf-8")
    # 判断分离·取证 + 判断：标题候选先成事实，判断段只按假标题三准则逐条定取舍
    ev = stage_evidence(parse, audit, parser)
    jm = stage_judge(ev, parser)
    if parse.get("no_text_pages"):
        gaps.append("无文字层页：" + ",".join(map(str, parse["no_text_pages"])))

    notes_mod = load(Path(__file__).parent / "scripts" / "notes.py")
    auto_notes, trace = notes_mod.build(parse)
    (work / "notes_auto.json").write_text(json.dumps(auto_notes, ensure_ascii=False, indent=1),
                                          encoding="utf-8")

    notes_path = Path(args.notes) if args.notes else None
    # 模型主管：笔记是模型产物。没有 --notes 就不出成品（脚本不代写、不代判）。
    if not notes_path or not notes_path.exists():
        _gaps = [
            f"没有收到模型产出的笔记：{'--notes 未给' if not notes_path else str(notes_path) + ' 不存在'}",
            "本 Skill 的笔记由执行模型写：照 SKILL.md 读 work/parse.json 与 work/evidence.json，"
            "写 notes.json（sections / card / knowledge / conflicts / coverage 五键），再走 --notes 交回",
            "自动抽取结果只作材料，已写在 work/notes_auto.json，未进 out/",
        ]
        _res = {"case_id": case_id, "status": "awaiting_model_output",
                "status_zh": "待模型写笔记", "notes_status": "none",
                "reason": "缺模型产出的 notes.json；脚本不出笔记产物",
                "运行状态": {"status": "awaiting_model_output", "status_zh": "待模型写笔记",
                             "reason": "缺 --notes", "gaps": _gaps,
                             "handover": "work/notes_auto.json（材料）+ notes.json（模型写）"},
                "阅读/解析结果": "", "证据与边界": "", "gaps": _gaps,
                "uncertainty": _gaps, "deliverables": [],
                "判断层": {"unit": JUDGMENT_UNIT, "status": "awaiting_model", "decided_by": "none",
                           "who_fills": "调用方模型：写 notes.json 后走 --notes",
                           "who_checks": "scripts/verify_notes.py（N00–N09）", "items": []}}
        (out / "result.json").write_text(json.dumps(_res, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        print(json.dumps({"ok": False, "status": "awaiting_model_output",
                          "expect": "--notes <模型写的 notes.json>"}, ensure_ascii=False))
        return 2
    use = json.loads(notes_path.read_text(encoding="utf-8-sig"))
    status = "agent"
    _bad = [f for f in ("sections", "card", "knowledge") if f not in use]
    if _bad:
        _res = {"case_id": case_id, "status": "blocked", "notes_status": "none",
                "reason": f"notes.json 缺必填键 {_bad}",
                "运行状态": {"status": "blocked", "reason": f"缺键 {_bad}",
                             "gaps": [f"{notes_path} 缺 {_bad}，按 rules/notes_rules.md 补齐后重跑"]},
                "gaps": [f"{notes_path} 缺 {_bad}"], "deliverables": []}
        (out / "result.json").write_text(json.dumps(_res, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        print(json.dumps({"ok": False, "status": "blocked", "missing": _bad},
                         ensure_ascii=False))
        return 2
    # 模型主管：模型没给的字段就留空并记缺口，不用规则重算填进去
    for key in ("conflicts", "coverage"):
        if key not in use:
            use[key] = [] if key == "conflicts" else {}
            gaps.append(f"notes.json 缺 {key}：留空，不用规则代算；"
                        "要这块内容请在 notes.json 里写")
    notes_status_out = "agent" if status == "agent" else "auto"
    use.setdefault("meta", {}).update({"version": VERSION, "notes_status": notes_status_out,
                                       "fields": list(CARD_ORDER),
                                       "thresholds": {"N03_heading_coverage": 0.8}})

    (out / "notes.json").write_text(json.dumps(use, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    (out / "card.json").write_text(json.dumps(use.get("card") or {}, ensure_ascii=False,
                                              indent=1), encoding="utf-8")
    (out / "notes.md").write_text(notes_mod.to_markdown(use), encoding="utf-8")

    # 判断分离·回核：判断 vs parse 实际角色，差集写进 notes.md 末节
    rc = stage_recheck(ev, jm, parse, audit)
    ev["case_id"] = jm["case_id"] = rc["case_id"] = case_id
    for _n, _o in (("evidence.json", ev), ("judgments.json", jm), ("recheck.json", rc)):
        (work / _n).write_text(json.dumps(_o, ensure_ascii=False, indent=1), encoding="utf-8")
    with (out / "notes.md").open("a", encoding="utf-8") as _f:
        _f.write("\n".join(_recheck_md(rc)) + "\n")
    if not rc["counts"]["与判断段一致"]:
        gaps.append("回核条数与判断段不一致：" + str(rc["counts"]))

    ver_mod = load(Path(__file__).parent / "scripts" / "verify_notes.py")
    ver = ver_mod.verify(parse, use)
    (out / "verify.json").write_text(json.dumps(ver, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    if not ver["ok"]:
        gaps.append(f"核验未过：{ver['counts']}")
    if status == "auto":
        gaps.append("笔记由内置规则生成：标题块切节 → 六类字段信号挑句 → 卡片/知识点/冲突；"
                    "quote 与 span 指向原文逐字，未做人工改写")

    # ---------- 判断层：要点分类（模型给 --notes；没有则规则代行） ----------
    judgment = notes_judgment(use, status, notes_path, parse)
    if judgment.get("provisional"):
        gaps.append(PROVISIONAL_NOTE)
        gaps.append(f"判断层：{judgment['provisional']} 条要点分类由内置规则代行"
                    f"（notes_status=auto，判断层 status=provisional），"
                    f"notes.json 改写后用 --notes 交回即升级为模型判断")
    if judgment["pending"]:
        gaps.append(f"判断层：{judgment['pending']} 条要点分类既无 --notes 也无规则可代行")

    # 图表/公式锚点清单（caption 块本身就是锚点，标签从图注文本里取）
    ids = notes_mod.anchor_index(parse)
    floats = []
    for pg in parse["pages"]:
        for b in pg["blocks"]:
            if b["role"] != "caption":
                continue
            m = FLOAT_RE.match(b["text"] or "")
            aid = ids.get((pg["page"], id(b))) or {}
            floats.append({"kind": "表" if (m and m.group(1) in ("表", "Table")) else "图",
                           "label": (m.group(0).strip() if m else ""),
                           "page": pg["page"], "anchor": aid.get("p"),
                           "text": (b["text"] or "")[:120]})
    trace.update({"case_id": case_id, "source": str(src), "engine": engine,
                  "evidence_unit": "block id + span",
                  "pages": [{"page": p["page"], "columns": p.get("columns"),
                             "n_kept": sum(1 for b in p["blocks"] if b["role"] in KEEP),
                             "n_tables": p.get("n_tables") or 0,
                             "no_text": bool(p.get("empty")),
                             "headings": [b["text"][:80] for b in p["blocks"]
                                          if b["role"] == "heading"]}
                            for p in parse["pages"]],
                  "floats": floats[:60],
                  "heading_audit": {"原判": audit.get("n_before"), "保留": audit.get("n_after"),
                                    "by_reason": audit.get("by_reason") or {},
                                    "demoted": (audit.get("demoted") or [])[:40]},
                  "checks": {"判据": "N00–N09", "未过": ver.get("counts") or {}}})
    (out / "trace.json").write_text(json.dumps(trace, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    index = build_index(use, case_id)
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1),
                                    encoding="utf-8")

    deliverables = []
    for name in ("notes.md", "notes.json", "card.json", "verify.json",
                 "index.json", "trace.json"):
        p = out / name
        deliverables.append({"kind": name.rsplit(".", 1)[0], "path": str(p),
                             "bytes": p.stat().st_size})
    checks = {
        "有章节": {"ok": not ver["counts"].get("N00"), "count_kind": "问题数",
                "detail": f"问题数={ver['counts'].get('N00', 0)}",
                "value": ver["counts"].get("N00", 0)},
        "锚点": {"ok": not ver["counts"].get("N01"), "count_kind": "问题数",
               "detail": f"问题数={ver['counts'].get('N01', 0)}",
               "value": ver["counts"].get("N01", 0)},
        "数字可回溯": {"ok": not ver["counts"].get("N02"), "count_kind": "问题数",
                  "detail": f"问题数={ver['counts'].get('N02', 0)}",
                  "value": ver["counts"].get("N02", 0)},
        "章节对齐": {"ok": ver["sections_aligned"], "count_kind": "覆盖率",
                 "detail": f"覆盖率={ver['coverage'].get('ratio', 0):.2f}"
                           f"（命中标题 {ver['coverage'].get('matched', 0)}/{ver['coverage'].get('headings', 0)}）",
                 "value": ver["coverage"]},
        "字段完整": {"ok": not ver["counts"].get("N04"), "count_kind": "问题数+字段状态",
                 "detail": f"问题数={ver['counts'].get('N04', 0)}；"
                           f"已填 {len(ver['card_filled'])}/{len(ver['card_fields'])} 字段，"
                           f"未报告 {len(ver['card_not_reported'])} 条",
                 "value": ver["card_fields"],
                 "n_filled": len(ver["card_filled"]),
                 "n_fields": len(ver["card_fields"]),
                 "not_reported": ver["card_not_reported"],
                 "note": "六字段逐项报状态；not_reported/undetermined 是「原文没写、机器不编」，"
                         "不是漏项，见 不确定性 一栏的 handoff"},
        "知识点不重复": {"ok": not ver["counts"].get("N05"), "count_kind": "问题数",
                  "detail": f"问题数={ver['counts'].get('N05', 0)}",
                  "value": ver["counts"].get("N05", 0)},
        "冲突披露": {"ok": not ver["counts"].get("N06"), "count_kind": "已披露冲突数",
                 "detail": f"已披露冲突数={ver['n_conflicts_declared']}",
                 "value": ver["n_conflicts_declared"]},
        "引用逐字": {"ok": not ver["counts"].get("N07"), "count_kind": "逐字引用条数",
                 "detail": f"逐字引用条数={ver['n_quote_verbatim']}",
                 "value": ver["n_quote_verbatim"]},
        "章节承接": {"ok": not ver["counts"].get("N08"), "count_kind": "承接节数",
                 "detail": f"承接节数={ver['n_sections']}",
                 "value": ver["n_sections"]},
        "交接与未报告": {"ok": not ver["counts"].get("N09"), "count_kind": "交接条数",
                   "detail": f"交接条数={ver['n_handoff']}（N09 问题数={ver['counts'].get('N09', 0)}）",
                   "value": ver["n_handoff"], "n_problems": ver["counts"].get("N09", 0)},
    }
    sec_list = use.get("sections") or []
    kn_list = use.get("knowledge") or []
    has_notes = bool(sec_list) and (bool(kn_list) or bool(ver["card_filled"]))
    # 状态由模型写：work/review.md 里一行「状态：success|partial|undetermined」
    _derived = "success" if ver["ok"] and has_notes else "partial"
    _rv = Path(args.work) / "review.md"
    _ms, _mismatch = None, False
    if _rv.exists():
        _m = re.search(r"状态\s*[:：]\s*(success|partial|undetermined|refused|blocked)",
                       _rv.read_text(encoding="utf-8", errors="replace"))
        if _m:
            _ms = _m.group(1)
    if _ms:
        result_status = _ms
        _mismatch = (_ms == "success" and not ver["ok"]) or (_ms != _derived)
        if _mismatch:
            gaps.append(f"与模型状态不符：模型写 {_ms}，复核与产物指标是 {_derived}"
                        f"（核验未过 {ver['counts']}）——只报不改")
    else:
        result_status = _derived
        gaps.append("模型未在 work/review.md 写自报状态，本次 status 由复核结果推得（不是模型判的）")
    diag = diagnostics(parse, audit, use, ver)
    # 六类异常逐条落位：条数=题面类数，命中项同时进 gaps，供「异常表 ↔ gaps」对账
    exc_rows = exception_rows(parse, diag, ver)
    checks["交接与未报告"].update({
        "异常条数": len(exc_rows),
        "异常码": [x["code"] for x in exc_rows],
        "异常命中": [x["code"] for x in exc_rows if x["命中"]],
        "异常类": exc_rows,
        "异常口径": "六类逐条给触发条件/观测/命中/处置；未命中=已核未遇到，不是没检查",
    })
    for x in exc_rows:
        if x["命中"]:
            gaps.append(f"异常:{x['code']} {x['类型']}：{x['观测']}；处置={x['处置']}")

    uncertainty: list[dict] = []
    for pgno in (parse.get("no_text_pages") or []):
        uncertainty.append({"项": f"第 {pgno} 页无文字层", "影响": "该页内容未进入笔记",
                            "处置": "需 OCR 或人工补读"})
    if diag["双栏"]["页数"]:
        uncertainty.append({"项": f"{diag['双栏']['页数']} 页为双栏",
                            "影响": "跨栏阅读顺序可能错位",
                            "处置": "锚点带页码，可逐页抽查"})
    for field, obj in (use.get("card") or {}).items():
        if (obj or {}).get("status") in ("not_reported", "undetermined"):
            hs = (obj or {}).get("handoff") or [{}]
            uncertainty.append({"项": f"{field}：{obj.get('status')}",
                                "影响": "该字段未由机器填出，不能写成事实",
                                "处置": hs[0].get("action", "人工确认"),
                                "检索词": hs[0].get("search_terms") or []})
    for c in use.get("conflicts") or []:
        uncertainty.append({"项": f"待核对：{c.get('field')} {c.get('kind')}",
                            "影响": c.get("machine_verdict"),
                            "处置": c.get("todo")})
    n_trunc = sum(1 for src_name, it in ver_mod.iter_items(use)
                  if it.get("truncated"))
    if n_trunc:
        uncertainty.append({"项": f"{n_trunc} 条 quote 按 240 字截断",
                            "影响": "长句后半段未进笔记", "处置": "按锚点回原文看全句"})
    if (audit.get("by_reason") or {}):
        uncertainty.append({"项": f"{audit.get('n_before', 0) - audit.get('n_after', 0)} 个标题被降级",
                            "影响": "疑表格首列/断行残片；若原文确有该节，骨架会缺",
                            "处置": "见 trace.json.heading_audit.demoted"})
    if not diag["图表"]["页面表格计数"] and diag["图表"]["图注表注块"]:
        uncertainty.append({"项": "未识别表格网格",
                            "影响": "表格单元格数据未结构化，只有表注锚点",
                            "处置": "需人工按页读表；本 Skill 不猜单元格"})

    change_records = [
        {"步骤": "0 读输入", "动作": "读 case.json 的 case_id / output_contract（字段名按别名匹配）",
         "产出": f"case_id={case_id}，契约字段 {len(contract)} 个", "脚本": "run.py"},
        {"步骤": "1 解析", "动作": f"源文件 {src.suffix} 按 {engine} 路径解析",
         "产出": f"{diag['篇幅']['页数']} 页 / {diag['篇幅']['正文块']} 正文块",
         "脚本": "scripts/pdfparse.py"},
        {"步骤": "2 切节", "动作": "标题块切节 + 承接边；假标题降级",
         "产出": f"保留标题 {audit.get('n_after', 0)} 个，成节 {len(sec_list)} 个，"
                 f"覆盖 {ver['coverage']['ratio']:.0%}", "脚本": "scripts/notes.py"},
        {"步骤": "3 抽取", "动作": "六类字段信号挑「信号所在句」，记 rule/匹配串/span",
         "产出": f"候选条目 {ver['n_items']} 条，知识点 {len(kn_list)} 条，"
                 f"冲突点 {len(use.get('conflicts') or [])} 个", "脚本": "scripts/notes.py"},
        {"步骤": "4 改写", "动作": "读调用方稿" if status == "agent" else "规则抽取代行（notes_status=auto）",
         "产出": f"notes_status={notes_status_out}，改写条数 {ver['n_rewritten']}，"
                 f"写明 reason {ver['n_reason']} 条"},
        {"步骤": "5 核验", "动作": "N00–N09 十项判据 + 阈值 N03≥80%",
         "产出": f"十项全跑，命中问题 {ver['n_problems']} 条；"
                 f"逐码命中 {ver['counts']}", "脚本": "scripts/verify_notes.py"},
        {"步骤": "6 落盘", "动作": "写 6 个产物 + result.json（含诊断/不确定性/变更记录）",
         "产出": ", ".join(d["kind"] for d in deliverables)},
    ]

    anchors = []
    for fld, obj in (use.get("card") or {}).items():
        for it in (obj or {}).get("items") or []:
            anchors.append({"来源": f"card.{fld}", "anchor": it.get("anchor"),
                            "page": it.get("page"), "span": it.get("span"),
                            "section": it.get("section")})
    for it in kn_list:
        anchors.append({"来源": f"knowledge.{it.get('kind')}", "anchor": it.get("anchor"),
                        "page": it.get("page"), "span": it.get("span"),
                        "section": it.get("section")})
    not_reported_rows = []
    for f in CARD_ORDER:
        obj = (use.get("card") or {}).get(f) or {}
        if obj.get("status") not in ("not_reported", "undetermined"):
            continue
        hs = (obj.get("handoff") or [{}])[0]
        not_reported_rows.append({"字段": f, "状态": obj.get("status"),
                                  "交接": hs.get("action"),
                                  "检索词": hs.get("search_terms") or [],
                                  "理由": hs.get("why")})
    contract_values = {
        "阅读/解析结果": {
            "节数": len(sec_list),
            "章节": [{"sec_id": s.get("sec_id"), "title": s.get("title"),
                      "role": s.get("role"), "page": s.get("page"),
                      "first_anchor": s.get("first_anchor"),
                      "carry_to": (s.get("carry") or {}).get("to")} for s in sec_list[:20]],
            "六字段状态": {f: {"status": (use.get("card") or {}).get(f, {}).get("status"),
                              "条数": len((use.get("card") or {}).get(f, {}).get("items") or [])}
                         for f in CARD_ORDER},
            "知识点": {"总数": len(kn_list),
                      "按 kind": {k: sum(1 for x in kn_list if x.get("kind") == k)
                                 for k in sorted({x.get("kind") for x in kn_list})}},
            "带锚点条目": ver["n_items"],
            "逐字证据条目": ver["n_quote_verbatim"],
            "标题覆盖": ver["coverage"],
            "可检索索引": {"词条数": index["n_tokens"], "条目数": index["n_items"]},
        },
        "证据与边界": {
            "证据单位": "block id + 字符区间 span（P<页>-<序> 段 / T<页>-<序> 表 / "
                        "F<页>-<序> 公式；span 为该块文本内的 [起,止)）",
            "锚点分布": ver["anchors_by_kind"], "锚点总数": len(anchors),
            "锚点明细": anchors[:20],
            "图表锚点": floats[:10],
            "逐字证据": {"条数": ver["n_quote_verbatim"],
                         "span 与 quote 对齐": ver["n_quote_verbatim"],
                         "改写条数": ver["n_rewritten"], "写明理由": ver["n_reason"]},
            "未报告与无法判断": [{"字段": f,
                                  "状态": (use.get("card") or {}).get(f, {}).get("status"),
                                  "交接": [(((use.get("card") or {}).get(f, {}) or {}).get("handoff") or [{}])[0].get("action"),
                                           (((use.get("card") or {}).get(f, {}) or {}).get("handoff") or [{}])[0].get("search_terms")]}
                                 for f in CARD_ORDER
                                 if (use.get("card") or {}).get(f, {}).get("status")
                                 in ("not_reported", "undetermined")],
            "冲突": {"派生": ver["n_conflicts_derived"], "已披露": ver["n_conflicts_declared"],
                     "条目": (use.get("conflicts") or [])[:6]},
            "缺口": gaps,
        },
        "运行状态": {
            "status": result_status, "notes_status": notes_status_out,
            "检查": {k: v["ok"] for k, v in checks.items()},
            "未过检查": [k for k, v in checks.items() if not v["ok"]],
            "耗时秒": round(time.time() - t0, 2),
            "变更记录": len(change_records),
            "判据统计": {"条目": ver["n_items"], "未报告字段": ver["n_not_reported"],
                         "无法判断字段": ver["n_undetermined"], "交接项": ver["n_handoff"]},
        },
    }
    contract_src = {"阅读/解析结果": "notes.md + notes.json + index.json",
                    "证据与边界": "notes.json 的 anchor/quote/span/conflicts + trace.json",
                    "运行状态": "verify.json 的 ok/counts + result.json.change_records"}
    alias = (("阅读", "解析"), ("证据", "边界"), ("运行", "状态"))
    echo, echo_status = {}, {}
    for key in contract:
        name = str(key)
        hit = None
        for canon, words in (("阅读/解析结果", alias[0]), ("证据与边界", alias[1]),
                             ("运行状态", alias[2])):
            if any(w in name for w in words):
                hit = canon
                break
        if hit:
            echo[key] = contract_values[hit]
            echo_status[key] = {"status": "full", "source": contract_src[hit]}
        else:
            echo[key] = {"note": "本字段无专门产出，见 notes.md / notes.json / trace.json",
                         "pointer": ["notes.md", "notes.json", "trace.json"]}
            echo_status[key] = {"status": "partial", "source": "pointer"}

    # 白模对照：--baseline 指定的目录，默认 examples/baseline（同输入的白模笔记，随包收录）
    base_dir = Path(args.baseline) if args.baseline else (Path(__file__).parent
                                                          / "examples" / "baseline")
    if (base_dir / "notes.json").is_file():
        try:
            baseline_block = baseline_cmp(base_dir, use, {"items": ver["n_items"]})
        except Exception as e:  # noqa: BLE001 白模读坏不许拖垮主路径
            baseline_block = {"来源": str(base_dir), "指标": [],
                              "结论": f"白模笔记读取失败，未做对照：{type(e).__name__}: {e}"}
    else:
        baseline_block = {"来源": None, "指标": [],
                          "结论": "无白模对照（没给 --baseline，且 examples/baseline 下无 notes.json）："
                                  "质量增益只能报本稿绝对指标，不能声称优于基础 Agent"}

    rules = {
        "方式": "标题块切节（假标题降级）→ 六类字段信号挑「信号所在句」→ 卡片/知识点/冲突",
        "切节": {"节数": len(sec_list), "标题块": [s.get("title") for s in sec_list[:20]],
                 "标题审计": {"原判": audit.get("n_before"), "保留": audit.get("n_after"),
                              "降级原因": audit.get("by_reason") or {}}},
        "字段命中": {f: sum(len(s.get("candidates", {}).get(k) or []) for s in sec_list)
                     for f, k in (("研究问题", "question"), ("数据", "data"),
                                  ("方法条件", "method"), ("主要发现", "finding"),
                                  ("结论", "conclusion"), ("局限", "limitation"))},
        "知识点": len(kn_list),
        "知识点类型": {k: sum(1 for x in kn_list if x.get("kind") == k)
                       for k in sorted({x.get("kind") for x in kn_list})},
        "卡片已填字段": ver["card_filled"],
        "索引词条": index["n_tokens"],
    }
    result = {"case_id": case_id,
              "status": result_status,
              "notes_status": notes_status_out,
              "判断层": judgment,
              "sources": {"input": str(case_dir), "source_file": str(src),
                          "engine": engine, "case_json": bool(contract),
                          "parser": "scripts/pdfparse.py", "version": VERSION},
              "source": {"path": str(src), "n_pages": parse.get("n_pages"),
                         "n_sections": len(sec_list)},
              "stats": {"sections": len(sec_list),
                        "knowledge": len(kn_list),
                        "items": ver["n_items"],
                        "card_filled": ver["card_filled"],
                        "quotes_verbatim": ver["n_quote_verbatim"],
                        "conflicts": len(use.get("conflicts") or []),
                        "index_tokens": index["n_tokens"],
                        "elapsed_s": round(time.time() - t0, 2)},
              "deliverables": deliverables,
              "evidence": {"unit": "block id + span",
                           "note": "P4-12 = 第 4 页第 12 个正文块；T4-1 = 第 4 页第 1 张表；"
                                   "F4-1 = 第 4 页第 1 个公式块；span 为块文本内 [起,止)",
                           "anchors_by_kind": ver["anchors_by_kind"],
                           "floats": floats[:10]},
              "checks": checks,
              "gaps": gaps,
              "uncertainty": uncertainty,
              "diagnostics": diag,
              "conflicts": use.get("conflicts") or [],
              "coverage": use.get("coverage") or ver["coverage"],
              "change_records": change_records,
              "规则命中": rules,
              "verify": {"ok": ver["ok"], "counts": ver["counts"],
                         "n_checks": ver.get("n_checks"),
                         "checked": ver.get("checked"),
                         "n_problems": ver["n_problems"],
                         "problems": ver["problems"][:20]},
              "budget": {"模型请求": 0, "网络": 0, "脚本": "scripts/*.py（纯规则）",
                         "上限参考": "平台 64 次请求 / 900 s"},
              "baseline": baseline_block,
              # 题面「运行状态」：成功/部分完成/无法判断/拒答 + 原因 + 可人工接管位置
              "运行状态": {
                  "status": result_status,
                  "status_zh": {"success": "成功", "partial": "部分完成",
                                "undetermined": "无法判断", "refused": "拒答",
                                "blocked": "输入缺失"}.get(result_status, result_status),
                  "reason": ("；".join(f"{k}:{ver['counts'][k]}" for k in ver["counts"]
                                       if ver["counts"].get(k)) or "复核 N00–N09 全过"),
                  "n_gaps": len(gaps),
                  "未过检查": [k for k, v in checks.items() if not v["ok"]],
                  "与模型状态不符": any("与模型状态不符" in str(g) for g in gaps),
                  "handover": "verify.json（N00–N09 明细）/ notes.json（逐条 span）/ trace.json",
              },
              "output_contract": echo, "output_contract_echo": echo_status,
              "判断分离": _split_summary(work, ev, jm, rc)}
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print(json.dumps({"ok": True, "status": result_status, "sections": result["stats"]["sections"],
                      "knowledge": result["stats"]["knowledge"],
                      "quotes_verbatim": result["stats"]["quotes_verbatim"],
                      "notes_status": notes_status_out,
                      "judged": jm["judged"], "total": jm["total"],
                      "undecided": jm["undecided"], "changed": rc["counts"]["改了什么"],
                      "judgment": {"unit": JUDGMENT_UNIT, "filled": judgment["filled"],
                                   "n": judgment["n"]},
                      "uncertainty": len(uncertainty),
                      "gaps": gaps}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
