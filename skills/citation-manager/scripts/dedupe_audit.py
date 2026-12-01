#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dedupe_audit.py — 文献库内归并：脚本取信号，模型判「是不是同一篇」。

原来是脚本按阈值直接判：D1 相似 ≥0.90、D2 归一化同名、D3 ≥0.92+作者+同年、
D4 中英题名术语覆盖 ≥0.60、D5 预印本 ≥0.85、N1 <0.70、N2 <0.92、N3 ≥0.92 无作者、
N4 <0.50、N5 0.70–0.92。这些阈值只能比字面，判不了「预印本与正式版是不是同一篇」
「中英题名是不是同一篇」「同名作者同年是不是两篇」，全是语义判断。

现在分两层：

  取信号（本脚本）
    doi_same / title 归一化是否相同 / 题名相似度 / 作者姓交集 / 年份差 /
    是否预印本 / 中英题名 / 术语表覆盖 / 类型对
    只在出现候选信号时列一对（gate），逐对写进工作单。

  下结论（调用方模型）
    dedupe_judgments.json：
      {"items":[{"a":"lib001","b":"lib002","verdict":"merge|keep|unsure","reason":"…"}]}
    merge  → 合并，canonical 取正式版/字段更全的一条（这条是确定性规则）
    keep   → 不合并
    unsure → 不合并，进人工确认
    没判的 → 按 suggest() 建议码由规则代行（decided_by=rule，未经模型复核）；
             建议 unsure/conflict 的对不合并（宁可留重复，不误合并）。

输出：
  <out-lib>  归并后的库（只按模型判 merge 的对合并，写 merged_from）
  <audit>    逐对信号、建议码、模型判断与依据
  <md>       人读版：合并 / 不合并 / 待确认
  <worklist> 判断单 dedupe_worklist.md
  <template> 空模板 dedupe_judgments.json

用法：
  python dedupe_audit.py --lib work/library_merged.json --out work/library_deduped.json \
      --audit work/dedupe_audit.json --md output/merge_basis.md \
      --glossary rules/glossary_zh_en.md --orig-map work/orig_map.json \
      --out-map work/orig_map_dedup.json \
      --worklist output/dedupe_worklist.md --template work/dedupe_judgments.json \
      [--judgments dedupe_judgments.json]
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

PREPRINT_RE = re.compile(
    r"arxiv|biorxiv|medrxiv|chemrxiv|ssrn|research\s*square|preprint|预印本|网络首发|首发",
    re.I)
FILL_FIELDS = ("type", "authors", "title", "container", "year", "volume",
               "issue", "pages", "doi", "publisher", "place", "url")
CODE_TITLE = {"D1": "同 DOI 同题名", "D2": "题名归一化相同", "D3": "题名高相似+作者+年",
              "D4": "中英题名（术语表）", "D5": "预印本/正式版",
              "N1": "同作者同年不同篇", "N2": "DOI 不同题名不同",
              "N3": "同题名不同作者", "N4": "跨语言证据不足", "N5": "疑似不同版本",
              "X1": "同 DOI 不同题名"}
VERDICT_MAP = {"merge": "merge", "same": "merge", "keep": "keep", "different": "keep",
               "unsure": "unsure", "unclear": "unsure"}


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


def norm_title(t: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (t or "").lower())


def has_cjk(s: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", s or ""))


def surname(a: str) -> str:
    """姓：带逗号取逗号前；不带逗号时去掉末尾缩写（单字母）再取最后一个词。"""
    a = (a or "").strip().rstrip(".")
    if not a:
        return ""
    if has_cjk(a):
        return a
    if "," in a:
        return a.split(",")[0].strip().lower()
    parts = a.split()
    while len(parts) > 1 and re.fullmatch(r"^[A-Z]\.?$", parts[-1]):
        parts.pop()
    return parts[-1].lower() if parts else ""


def surnames(e: dict) -> set[str]:
    return {s for s in (surname(a) for a in (e.get("authors") or [])) if s}


def completeness(e: dict) -> int:
    return sum(1 for f in FILL_FIELDS if (e.get(f) or ([] if f == "authors" else "")))


def ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b)
    if sm.real_quick_ratio() < 0.55:
        return round(sm.real_quick_ratio(), 3)
    return round(sm.ratio(), 3)


def load_glossary(path: str | None) -> dict[str, list[str]]:
    """复用 match_candidates.load_glossary（同一份术语表，两种落盘形态都认）。"""
    if not path:
        return {}
    try:
        from match_candidates import load_glossary as _lg
        return _lg(path, {})
    except Exception:
        return {}


def glossary_cov(a: dict, b: dict, gloss: dict[str, list[str]]) -> float | None:
    """中文题名里的术语，能在英文题名里找到对应英文词的比例。判断不了返回 None。"""
    if not gloss:
        return None
    ta, tb = a.get("title") or "", b.get("title") or ""
    if has_cjk(ta) == has_cjk(tb):
        return None
    zh, en = (ta, tb) if has_cjk(ta) else (tb, ta)
    if not has_cjk(zh) or has_cjk(en):
        return None
    low = en.lower()
    hit = tot = 0
    for z, ens in gloss.items():
        if not z or z == "中文" or z not in zh:
            continue
        tot += 1
        if any(e and re.search(rf"\b{re.escape(e)}\b", low) for e in ens):
            hit += 1
    if tot < 2:                     # 术语太少，覆盖率没有判别力
        return None
    return round(hit / tot, 2)


def signals(a: dict, b: dict, gloss: dict[str, list[str]]) -> dict | None:
    """只有出现候选信号才留痕，避免把无关的两条也写成一行。

    这里的阈值只决定「要不要把这一对列进工作单」，不决定合不合并。
    """
    ta, tb = norm_title(a.get("title")), norm_title(b.get("title"))
    da = (a.get("doi") or "").strip().lower()
    db = (b.get("doi") or "").strip().lower()
    doi_same = bool(da) and da == db
    doi_pair_diff = bool(da) and bool(db) and da != db
    au = sorted(surnames(a) & surnames(b))
    ya, yb = str(a.get("year") or ""), str(b.get("year") or "")
    year_diff = abs(int(ya) - int(yb)) if ya.isdigit() and yb.isdigit() else None
    r = ratio(ta, tb)
    pre_a = bool(PREPRINT_RE.search(f"{a.get('container','')} {a.get('raw','')}"))
    pre_b = bool(PREPRINT_RE.search(f"{b.get('container','')} {b.get('raw','')}"))
    gl = glossary_cov(a, b, gloss)
    sig = {
        "doi_same": doi_same, "doi_pair_diff": doi_pair_diff,
        "title_same": bool(ta) and ta == tb, "ratio": r,
        "author_overlap": au, "year_diff": year_diff,
        "type_pair": sorted({str(a.get("type") or "?"), str(b.get("type") or "?")}),
        "lang_pair": sorted({"zh" if has_cjk(ta) else "en",
                             "zh" if has_cjk(tb) else "en"}),
        "preprint_pair": pre_a != pre_b, "preprint_a": pre_a, "preprint_b": pre_b,
        "gloss_cov": gl,
    }
    gate = (doi_same or (ta and tb and r >= 0.55) or (bool(au) and year_diff == 0)
            or (bool(au) and gl is not None and gl >= 0.5))
    return sig if gate else None


def suggest(sig: dict) -> tuple[str, str, str, bool]:
    """脚本建议（不是结论）→ (decision, code, basis, need_human)。

    建议只看字面；「是不是同一篇」由模型判。建议码保留，方便逐条核对模型判断。
    """
    if sig["doi_same"]:
        if sig["title_same"] or sig["ratio"] >= 0.90:
            return ("merge", "D1", f"两侧 DOI 相同（题名相似 {sig['ratio']}）", False)
        return ("conflict", "X1",
                f"两侧 DOI 相同但题名相似仅 {sig['ratio']}：疑似元数据错配，先不合并", True)
    if sig["title_same"]:
        return ("merge", "D2", "题名归一化后完全相同", False)
    if sig["ratio"] >= 0.92 and sig["author_overlap"] and sig["year_diff"] == 0:
        return ("merge", "D3",
                f"题名相似 {sig['ratio']}、作者姓交集 {sig['author_overlap']}、同年", False)
    if sig["gloss_cov"] is not None and sig["gloss_cov"] >= 0.60 \
            and sig["author_overlap"] and sig["year_diff"] == 0:
        return ("merge", "D4",
                f"中英题名术语覆盖 {sig['gloss_cov']}、作者姓交集 "
                f"{sig['author_overlap']}、同年", False)
    if sig["preprint_pair"] and sig["ratio"] >= 0.85 and sig["author_overlap"]:
        return ("merge", "D5",
                f"一方为预印本/网络首发、题名相似 {sig['ratio']}、作者姓交集 "
                f"{sig['author_overlap']}", False)
    if sig["author_overlap"] and sig["year_diff"] == 0 and sig["ratio"] < 0.70:
        return ("keep", "N1",
                f"同作者同年但题名相似仅 {sig['ratio']}：疑似不同文献", False)
    if sig["doi_pair_diff"] and sig["ratio"] < 0.92:
        return ("keep", "N2",
                f"两侧 DOI 不同且题名相似 {sig['ratio']} <0.92：疑似不同文献", False)
    if sig["ratio"] >= 0.92 and not sig["author_overlap"]:
        return ("unsure", "N3",
                f"题名相似 {sig['ratio']} 但作者姓无交集：需人工判", True)
    if sig["gloss_cov"] is not None and sig["gloss_cov"] < 0.50:
        return ("keep", "N4",
                f"中英题名但术语覆盖仅 {sig['gloss_cov']}：跨语言证据不足", False)
    return ("unsure", "N5",
            f"题名相似 {sig['ratio']}、作者姓交集 {sig['author_overlap'] or '无'}、"
            f"年份差 {sig['year_diff']}：疑似不同版本，需人工判", True)


def pick_canonical(group: list[dict]) -> dict:
    """正式版优于预印本；字段更全者优先；仍相同取库内靠前的一条。"""
    def key(e: dict):
        pre = bool(PREPRINT_RE.search(f"{e.get('container','')} {e.get('raw','')}"))
        return (pre, -completeness(e), e.get("seq", 0))
    return sorted(group, key=key)[0]


def pair_key(a: str, b: str) -> str:
    return "|".join(sorted([str(a), str(b)]))


def load_judgments(p: str | None) -> tuple[dict, str]:
    if not p:
        return {}, "未提供 dedupe_judgments.json"
    f = Path(p)
    if not f.exists():
        return {}, f"未找到 {p}"
    try:
        obj = json.loads(f.read_text(encoding="utf-8-sig"))
    except Exception as ex:
        return {}, f"{p} 读不动：{type(ex).__name__}"
    rows = obj.get("items") if isinstance(obj, dict) else obj
    out = {}
    for it in rows or []:
        if not isinstance(it, dict):
            continue
        a, b = it.get("a"), it.get("b")
        if not a or not b:
            continue
        raw = str(it.get("verdict") or "").strip().lower()
        out[pair_key(a, b)] = {"verdict": VERDICT_MAP.get(raw), "raw": raw,
                               "reason": str(it.get("reason") or "")}
    return out, f"{p}（{len(out)} 条）"


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="库内去重（脚本取信号，模型判同不同篇）")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--out", required=True, help="归并后的库")
    ap.add_argument("--audit", default=None, help="逐对信号与判断 JSON")
    ap.add_argument("--md", default=None, help="人读版合并依据")
    ap.add_argument("--glossary", default=None, help="中英术语表（跨语言信号用）")
    ap.add_argument("--orig-map", default=None, help="ingest_refs 的原编号映射")
    ap.add_argument("--out-map", default=None, help="改写后的原编号映射")
    ap.add_argument("--worklist", default=None, help="判断单 dedupe_worklist.md")
    ap.add_argument("--template", default=None, help="空判断模板 dedupe_judgments.json")
    ap.add_argument("--judgments", default=None, help="模型判断 dedupe_judgments.json")
    ap.add_argument("--no-apply", action="store_true", help="只出报告，不合并")
    args = ap.parse_args(argv)

    lib = json.loads(Path(args.lib).read_text(encoding="utf-8-sig"))
    entries: list[dict] = [dict(e) for e in lib.get("entries", [])]
    gloss = load_glossary(args.glossary)
    jd, jd_src = load_judgments(args.judgments)

    pairs: list[dict] = []
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i], entries[j]
            sig = signals(a, b, gloss)
            if sig is None:
                continue
            sug, code, basis, need_human = suggest(sig)
            j = jd.get(pair_key(a["id"], b["id"])) or {}
            v = j.get("verdict")
            if v == "merge":
                decision = "merge"
            elif v == "keep":
                decision = "keep"
            elif v == "unsure":
                decision = "keep_confirm"
            else:
                # 无模型判断：按脚本建议码落结论（decided_by=rule）。不误合并仍优先：
                # 建议 unsure/conflict 的对不合并，进人工确认。
                if sug == "merge":
                    decision = "merge"
                elif sug == "keep":
                    decision = "keep"
                else:
                    decision = "keep_confirm"
            pairs.append({"a": a["id"], "b": b["id"], "decision": decision,
                          "code": code, "basis": basis,
                          "need_human": need_human or decision == "keep_confirm",
                          "signals": sig,
                          "suggested": {"decision": sug, "code": code, "basis": basis},
                          "judged_by": (jd_src if v else
                                        "内置规则（suggest() 建议码，未经模型复核）"),
                          "decided_by": "model" if v else "rule",
                          "rule_decided": not bool(v),
                          "verdict": v or sug,
                          "reason": j.get("reason") or ""})

    # 合并连通分量（只按模型判 merge 的对）
    parent = {e["id"]: e["id"] for e in entries}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for p in pairs:
        if p["decision"] == "merge":
            ra, rb = find(p["a"]), find(p["b"])
            if ra != rb:
                parent[rb] = ra

    groups: dict[str, list[dict]] = {}
    for e in entries:
        groups.setdefault(find(e["id"]), []).append(e)

    alias: dict[str, str] = {}
    merged_index: list[dict] = []
    out_entries: list[dict] = []
    for root, group in groups.items():
        canon = pick_canonical(group)
        if len(group) > 1:
            canon = dict(canon)
            canon["merged_from"] = sorted(x["id"] for x in group if x["id"] != canon["id"])
            filled: list[str] = []
            for loser in sorted(group, key=lambda x: x["id"]):
                if loser["id"] == canon["id"]:
                    continue
                for f in FILL_FIELDS:
                    if not canon.get(f) and loser.get(f):
                        canon[f] = loser[f]
                        filled.append(f)
                alias[loser["id"]] = canon["id"]
                hit = next((p for p in pairs if p["decision"] == "merge"
                            and loser["id"] in (p["a"], p["b"])
                            and canon["id"] in (p["a"], p["b"])), None)
                merged_index.append({"id": loser["id"], "canonical": canon["id"],
                                     "code": (hit or {}).get("code", "D2"),
                                     "basis": (hit or {}).get("basis", "题名归一化相同"),
                                     "judged_by": (hit or {}).get("judged_by")})
                canon.setdefault("filled_from", {})[loser["id"]] = list(filled)
        out_entries.append(canon)

    out_entries.sort(key=lambda e: e.get("seq", 0))
    for n, e in enumerate(out_entries, 1):
        e["seq"] = n

    applied = not args.no_apply
    out = {"generated_by": "dedupe_audit.py", "n": len(out_entries),
           "entries": out_entries, "applied": applied,
           "merged_index": merged_index, "alias": alias}
    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    n_merge = sum(1 for x in pairs if x["decision"] == "merge")
    n_keep = sum(1 for x in pairs if x["decision"] == "keep")
    n_conf = sum(1 for x in pairs if x["decision"] == "keep_confirm")
    n_conflict = sum(1 for x in pairs if x["code"] == "X1")
    n_pending = sum(1 for x in pairs if x["decision"] == "pending")
    n_filled = sum(1 for x in pairs if x["verdict"] != "unjudged")
    by_code: dict[str, int] = {}
    for x in pairs:
        by_code[x["code"]] = by_code.get(x["code"], 0) + 1

    _model_n = sum(1 for x in pairs if x.get("decided_by") == "model")
    judge = {"unit": "同一文献合并",
             "status": ("filled" if pairs and n_filled == len(pairs)
                        else ("partial" if n_filled else ("filled" if not pairs else "unjudged"))),
             "decided_by": ("model" if _model_n else ("rule" if pairs else "none")),
             "n_pairs": len(pairs), "n_filled": n_filled,
             "model_filled": _model_n,
             "rule_decided": sum(1 for x in pairs if x.get("decided_by") == "rule"),
             "pending": len(pairs) - n_filled,
             "source": (jd_src if _model_n else
                        ("内置规则（suggest() 建议码，未经模型复核）" if pairs else None)),
             "worklist": str(args.worklist) if args.worklist else None,
             "hint": "有 dedupe_judgments.json 时以模型判断为准；没有时按建议码由规则代行"
                     "（decided_by=rule，未经模型复核），建议 unsure/conflict 的对不合并"}
    audit = {"generated_by": "dedupe_audit.py", "applied": applied,
             "source_lib": str(args.lib), "glossary": bool(gloss),
             "n_in": len(entries), "n_out": len(out_entries),
             "n_pairs_examined": len(pairs), "n_merged_pairs": n_merge,
             "n_kept": n_keep, "n_keep_confirm": n_conf, "n_conflict": n_conflict,
             "n_pending": n_pending, "by_code": by_code, "merged_index": merged_index,
             "pairs": pairs, "judge": judge,
             "rule_file": "rules/codes.md",
             "note": "有 dedupe_judgments.json 时 decision 来自模型判断；没有时按 suggested "
                     "建议码由规则代行（decided_by=rule，未经模型复核）；suggested 仍只是字面建议"}
    apath = Path(args.audit) if args.audit else Path(args.out).with_name("dedupe_audit.json")
    apath.write_text(json.dumps(audit, ensure_ascii=False, indent=1), encoding="utf-8")

    remapped = 0
    if args.orig_map and Path(args.orig_map).exists():
        om = json.loads(Path(args.orig_map).read_text(encoding="utf-8-sig"))
        new_om = {}
        for k, v in om.items():
            nv = alias.get(v, v)
            remapped += int(nv != v)
            new_om[str(k)] = nv
        mp = Path(args.out_map) if args.out_map else Path(args.orig_map).with_name("orig_map_dedup.json")
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(new_om, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---------------------------------------------------------------- 判断单
    if args.worklist:
        L = ["# 判断单：库内去重（这两条是不是同一篇文献）", "",
             "脚本列信号与建议码；没有 `dedupe_judgments.json` 时按建议码由规则代行"
             "（decided_by=rule，未经模型复核）。逐对判：这两条是不是同一篇？", "",
             "填到 `dedupe_judgments.json`：", "```json",
             '{"items":[{"a":"…","b":"…","verdict":"merge|keep|unsure","reason":"…"}]}', "```", "",
             "- `merge`：同一篇（中英题名 / 预印本与正式版 / 多库导出）；脚本按正式版、字段更全的一条留底",
             "- `keep`：不同文献（同作者同年也可能是两篇）",
             "- `unsure`：证据不够，不合并，进人工确认",
             "- 建议 unsure/conflict 的对不合并：宁可留一条重复，也不误合并两条不同文献",
             "",
             "| A | B | 题名 A | 题名 B | 建议码 | 脚本建议 | DOI 同 | 题名相似 | 作者交集 "
             "| 年差 | 预印本 | 术语覆盖 |",
             "|-|-|-|-|-|-|-|-|-|-|-|-|"]
        emap = {e["id"]: e for e in entries}
        for x in pairs:
            sig = x["signals"]
            ea, eb = emap.get(x["a"]) or {}, emap.get(x["b"]) or {}
            L.append(
                f"| `{x['a']}` | `{x['b']}` | {(ea.get('title') or '')[:40]} "
                f"| {(eb.get('title') or '')[:40]} | {x['code']} {CODE_TITLE.get(x['code'], '')} "
                f"| {x['suggested']['decision']}（{x['suggested']['basis']}） "
                f"| {'是' if sig['doi_same'] else ('不同' if sig['doi_pair_diff'] else '—')} "
                f"| {sig['ratio']} | {','.join(sig['author_overlap']) or '—'} "
                f"| {sig['year_diff'] if sig['year_diff'] is not None else '—'} "
                f"| {'是' if sig['preprint_pair'] else '否'} "
                f"| {sig['gloss_cov'] if sig['gloss_cov'] is not None else '—'} |")
        L += ["", f"- 候选对 {len(pairs)}：有模型判断 {n_filled} 对、未判 {len(pairs) - n_filled} 对",
              f"- 只有出现候选信号的对才列出（DOI 同、题名相似、同作者同年、中英术语覆盖）"]
        wlp = Path(args.worklist)
        wlp.parent.mkdir(parents=True, exist_ok=True)
        wlp.write_text("\n".join(L) + "\n", encoding="utf-8")

    if args.template:
        tp = Path(args.template)
        keep = False
        if tp.exists():
            try:
                old = json.loads(tp.read_text(encoding="utf-8-sig"))
                keep = any((it.get("verdict") or "").strip()
                           for it in (old.get("items") or []))
            except Exception:
                keep = False
        if not keep:
            tp.parent.mkdir(parents=True, exist_ok=True)
            tp.write_text(json.dumps(
                {"unit": "同一文献合并",
                 "note": "每对填 verdict（merge/keep/unsure）与 reason，另存后用 --judgments 指过来",
                 "items": [{"a": x["a"], "b": x["b"], "verdict": "", "reason": ""}
                           for x in pairs]},
                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    if args.md:
        def rows(sel: list[dict]) -> str:
            if not sel:
                return "| — | — | — | — | — |\n"
            return "\n".join(
                f"| {x['a']} | {x['b']} | {x['code']} | {x['basis']} | "
                f"{'是' if x['need_human'] else '否'} |" for x in sel)
        head = "| 条目 A | 条目 B | 判据码 | 依据 | 需人工确认 |\n|-|-|-|-|-|\n"
        merge_rows = []
        for m in merged_index:
            hit = next((x for x in pairs if x["decision"] == "merge"
                        and m["id"] in (x["a"], x["b"])
                        and m["canonical"] in (x["a"], x["b"])), {})
            merge_rows.append({"a": m["id"], "b": m["canonical"], "code": m["code"],
                               "basis": m["basis"], "need_human": False})
        md = ["# 文献库去重依据", "",
              f"- 输入 `{args.lib}`：{len(entries)} 条；输出 `{args.out}`：{len(out_entries)} 条"
              f"（合并 {len(merged_index)} 条重复，撤销的编号已改指 canonical）",
              f"- 共比较 {len(pairs)} 对候选：合并 {n_merge} 对、判不同 {n_keep} 对、"
              f"待人工确认 {n_conf} 对、未判 {n_pending} 对",
              f"- 判据码与建议由脚本给；有 `dedupe_judgments.json` 时以模型判断为准，"
              f"没有时按建议码由规则代行（decided_by=rule，未经模型复核）；"
              f"不合并的记录同样保留，用来证明没有把同名作者的不同文献并掉",
              "", "## 1 合并（同一文献只留一条）", "", head + rows(merge_rows),
              "", "## 2 判为不同文献（不合并）", "",
              head + rows([x for x in pairs if x["decision"] == "keep"]),
              "", "## 3 待人工确认（证据不足，未自动合并）", "",
              head + rows([x for x in pairs if x["decision"] == "keep_confirm"]),
              "", f"## 4 未判（没有结论的对，{n_pending} 对）", "",
              head + rows([x for x in pairs if x["decision"] == "pending"]),
              ""]
        mdp = Path(args.md)
        mdp.parent.mkdir(parents=True, exist_ok=True)
        mdp.write_text("\n".join(md), encoding="utf-8")

    print(json.dumps({"ok": True, "n_in": len(entries), "n_out": len(out_entries),
                      "n_pairs": len(pairs), "n_merged_pairs": n_merge,
                      "n_kept": n_keep, "n_keep_confirm": n_conf,
                      "n_conflict": n_conflict, "n_pending": n_pending,
                      "by_code": by_code, "judge": judge,
                      "remapped": remapped, "glossary": bool(gloss),
                      "out": str(p), "audit": str(apath)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
