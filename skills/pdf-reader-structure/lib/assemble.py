"""组装层：把 evidence + 模型判断变成可编辑产物与主结果。

脚本只做「按判断落字」和「按位置排序」，不替模型决定角色、段落、公式渲染。
判断缺失时用规则候选顶上，并标 decided_by=rule（进 gaps，不算判过）。
"""

import json
import re

from lib import judgments as jm

ROLES = jm.ROLES
BODY_ROLES = jm.BODY_ROLES


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def resolve_judgments(evidence, raw, case_id=None):
    """把模型的判断贴回 evidence。返回 (roles, normalized)。

    roles[band_id] = {role, para, by, note}；未判的块 by=rule，`para` 用 UNJUDGED 前缀，
    便于回核区分「模型判的段落」与「脚本兜底的段落」。
    """
    if raw and case_id:
        raw = dict(raw)
        raw.setdefault("case_id", case_id)
    normalized = jm.normalize(raw, evidence)
    para_of = jm.apply_paragraphs(evidence, normalized)
    roles = {}
    for b in evidence["bands"]:
        bid = b["id"]
        judged = normalized["roles"].get(bid)
        roles[bid] = {
            "role": judged["role"] if judged else b["role_candidate"],
            "para": para_of.get(bid) or ("%s-P?%02d" % (b["page"], 0)),
            "by": "model" if judged else "rule",
            "note": (judged["reason"] if judged else "模型未判，用规则候选"),
            "basis": (judged["basis"] if judged else "规则候选"),
        }
    return roles, normalized


def flow_items(evidence, roles):
    """按页、按栏、按纵坐标排阅读顺序。"""
    items = []
    for b in evidence["bands"]:
        items.append({
            "kind": "band", "id": b["id"], "page": b["page"], "column": b["column"],
            "flow_y": b["y_top"], "role": roles[b["id"]]["role"], "para": roles[b["id"]]["para"],
            "band": b,
        })
    for t in evidence["tables"]:
        items.append({
            "kind": "table", "id": t["id"], "page": t["page"],
            "column": _col_of(evidence, t["page"], t["bbox"][0]),
            "flow_y": (t.get("caption_y") if t.get("caption_y") is not None else t["bbox"][3]),
            "table": t,
        })
    for f in evidence["figures"]:
        items.append({
            "kind": "figure", "id": f["id"], "page": f["page"],
            "column": _col_of(evidence, f["page"], f["bbox"][0]),
            "flow_y": f["bbox"][3], "figure": f,
        })
    for e in evidence["equations"]:
        items.append({
            "kind": "equation", "id": e["id"], "page": e["page"],
            "column": _col_of(evidence, e["page"], e["bbox"][0]),
            "flow_y": e["y"], "equation": e,
        })
    for n in evidence["footnotes"]:
        items.append({
            "kind": "footnote", "id": n["id"], "page": n["page"],
            "column": _col_of(evidence, n["page"], n["bbox"][0]),
            "flow_y": n["rule"][1], "footnote": n,
        })
    items.sort(key=lambda it: (it["page"], it["column"], -it["flow_y"]))
    return items


def _col_of(evidence, page, x):
    cols = []
    for p in evidence["pages"]:
        if p["number"] == page:
            cols = p["columns"]
    best = 0
    for c in cols:
        if x + 13 >= c["x0"]:
            best = c["index"]
    return best


def _table_md(t):
    rows = t["grid"]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "|".join(["-"] * width) + "|"]
    for r in rows[1:]:
        out.append("| " + " | ".join(r) + " |")
    return "\n".join(out)


def build(evidence, raw, case_id):
    roles, normalized = resolve_judgments(evidence, raw, case_id)
    items = flow_items(evidence, roles)

    # ---- 段落：同一 para 的块（可跨页跨栏）并成一段，按 flow 先后拼
    band_text = {}
    band_meta = {}
    for it in items:
        if it["kind"] != "band":
            continue
        band_text[it["id"]] = _norm(it["band"]["text"])
        band_meta[it["id"]] = it
    para_order = []
    para_groups = {}
    for it in items:
        if it["kind"] != "band" or it["role"] not in BODY_ROLES:
            continue
        pid = it["para"]
        para_groups.setdefault(pid, []).append(it["id"])
        if pid not in para_order:
            para_order.append(pid)
    paras = []
    for pid in para_order:
        ids = para_groups[pid]
        first = band_meta[ids[0]]
        paras.append({
            "para": pid, "page": first["page"], "column": first["column"],
            "text": " ".join(band_text[i] for i in ids), "bands": ids,
        })
    para_map = {p["para"]: p for p in paras}

    eq_judg = normalized["eqs"]
    tbl_judg = normalized["tables"]
    sym_judg = normalized["syms"]
    cont_judg = normalized["conts"]

    # ---- 章节树（sec: 判断给层级，标题与位置回 evidence）
    sections = []
    for b in evidence["bands"]:
        sec = normalized["secs"].get(b["id"])
        if not sec or jm.SEC_LEVELS.get(sec["decision"]) is None:
            continue
        m = re.match(r"^(\d+(?:\.\d+)*)[\.\s]\s*", _norm(b["text"]))
        sections.append({
            "title": _norm(b["text"]),
            "level": jm.SEC_LEVELS[sec["decision"]],
            "编号": m.group(1) if m else None,
            "page": b["page"], "bbox": b["bbox"], "band": b["id"],
            "by": "model", "依据": sec["basis"] or sec["reason"],
        })
    if not sections:
        for b in evidence["bands"]:
            if roles[b["id"]]["role"] in ("section_heading", "abstract_heading"):
                m = re.match(r"^(\d+(?:\.\d+)*)[\.\s]\s*", _norm(b["text"]))
                sections.append({
                    "title": _norm(b["text"]), "level": 1,
                    "编号": m.group(1) if m else None,
                    "page": b["page"], "bbox": b["bbox"], "band": b["id"],
                    "by": "rule", "依据": "规则候选（未判层级）",
                })

    # ---- 公式
    formulas = []
    for e in evidence["equations"]:
        j = eq_judg.get(e["id"]) or {}
        sup = [p for p in e["pieces"] if p["role"] == "sup"]
        sub = [p for p in e["pieces"] if p["role"] == "sub"]
        formulas.append({
            "id": e["number"], "eq": e["id"], "page": e["page"], "bbox": e["bbox"],
            "渲染": j.get("渲染") or e["text_flat"],
            "by": "model" if j.get("渲染") else "rule",
            "上标": [{"chars": p["text"], "字号": p["size"], "基线偏移": p["dy"]} for p in sup],
            "下标": [{"chars": p["text"], "字号": p["size"], "基线偏移": p["dy"]} for p in sub],
            "依据": j.get("basis") or j.get("reason") or "字号与基线偏移由取证段给出",
            "部件": e["pieces"],
        })

    # ---- 表
    tables = []
    for t in evidence["tables"]:
        j = tbl_judg.get(t["id"]) or {}
        tables.append({
            "id": t["id"], "page": t["page"], "bbox": t["bbox"],
            "caption": t.get("caption"), "grid": t["grid"],
            "行": len(t["grid"]), "列": len(t["grid"][0]) if t["grid"] else 0,
            "表头行": j.get("表头行", 1), "合并单元格": [],
            "by": "model" if j else "rule",
            "依据": j.get("basis") or j.get("reason") or "",
            "md": _table_md(t),
        })

    # ---- 图
    figures = []
    for f in evidence["figures"]:
        figures.append({
            "id": f["id"], "page": f["page"], "bbox": f["bbox"], "pixel": f.get("pixel"),
            "caption": f.get("caption"), "caption_bbox": f.get("caption_bbox"),
        })

    # ---- 脚注
    footnotes = []
    for n in evidence["footnotes"]:
        footnotes.append({
            "id": n["id"], "page": n["page"], "marker": n["marker"], "rule_y": n["rule"][1],
            "bbox": n["bbox"], "text": " ".join(x["text"] for x in n["lines"]),
        })

    # ---- 符号
    symbols = []
    for s in evidence["symbols"]:
        j = sym_judg.get(s["char"]) or {}
        symbols.append({
            "char": s["char"], "codepoint": s["codepoint"], "font": s["font"],
            "glyph": s["glyph"], "code": s["code"], "pages": s["pages"], "count": s["count"],
            "核对": ("pass" if j.get("decision") == s["codepoint"]
                     else ("改" if j else "rule")),
            "judged": j.get("decision"),
            "依据": j.get("basis") or j.get("reason") or "",
        })

    # ---- 块
    blocks = []
    for it in items:
        if it["kind"] != "band":
            continue
        b = it["band"]
        blocks.append({
            "id": b["id"], "page": b["page"],
            "role": roles[b["id"]]["role"], "role_by": roles[b["id"]]["by"],
            "para": roles[b["id"]]["para"],
            "text": _norm(b["text"]), "bbox": b["bbox"],
            "size": b["size"], "font": b["font"], "column": b["column"],
            "lines": len(b["lines"]),
            "source": {"unit": "bbox", "page": b["page"], "bbox": b["bbox"],
                       "line_ys": [round(ln["y"], 2) for ln in b["lines"]]},
        })

    # ---- parsed.md
    title_block = next((b for b in evidence["bands"]
                        if roles[b["id"]]["role"] == "title"), None)
    para_ids = {b["id"]: roles[b["id"]]["para"] for b in evidence["bands"]}
    para_text = {p["para"]: p["text"] for p in paras}
    para_done = set()
    out = []
    out.append("# 解析结果：%s" % case_id)
    if title_block:
        out.append("")
        out.append("> 文档标题（从角色 `title` 的块取）：%s" % _norm(title_block["text"]))
    out.append("")
    out.append("> 块锚点 `<!--块id-->` 可在 `blocks.json`、`work/evidence.json` 里回查页码与 bbox；"
               "同段多块只写一次正文，后出现的锚点标「已并入上段」。")
    out.append("")
    cur_page = None
    for it in items:
        if it["page"] != cur_page:
            cur_page = it["page"]
            out.append("")
            out.append("<!--page %d-->" % cur_page)
            out.append("")
        if it["kind"] == "band":
            b = it["band"]
            role = it["role"]
            text = _norm(b["text"])
            pid = para_ids.get(b["id"])
            out.append("<!--%s-->" % b["id"])
            if role in BODY_ROLES and pid and pid in para_text:
                if pid in para_done:
                    out.append("*（已并入上段 `%s`）*" % pid)
                else:
                    para_done.add(pid)
                    out.append(para_text[pid])
            elif role == "title":
                out.append("# " + text)
            elif role in ("section_heading", "abstract_heading"):
                out.append("## " + text)
            elif role in ("authors", "affiliation", "keywords", "reference"):
                out.append(text)
            elif role == "figure_caption":
                out.append("*" + text + "*")
            else:
                out.append(text)
            out.append("")
        elif it["kind"] == "table":
            t = it["table"]
            out.append("<!--%s-->" % t["id"])
            out.append("**%s**" % (t.get("caption") or t["id"]))
            out.append("")
            out.append(_table_md(t))
            out.append("")
        elif it["kind"] == "figure":
            f = it["figure"]
            out.append("<!--%s-->" % f["id"])
            out.append("[图 %s] page=%d bbox=(%s, %s)-(%s, %s) 像素=%s" % (
                f["id"], f["page"], f["bbox"][0], f["bbox"][1], f["bbox"][2], f["bbox"][3],
                "×".join(str(x) for x in (f.get("pixel") or []))))
            out.append("")
            if f.get("caption"):
                out.append("*%s*" % f["caption"])
                out.append("")
        elif it["kind"] == "equation":
            e = it["equation"]
            j = eq_judg.get(e["id"]) or {}
            out.append("<!--%s-->" % e["id"])
            out.append("**公式 %s**（page %d，bbox=%s）" % (e["number"], e["page"], e["bbox"]))
            out.append("")
            out.append("$$ %s $$" % (j.get("渲染") or e["text_flat"]))
            out.append("")
            sup = [p for p in e["pieces"] if p["role"] == "sup"]
            sub = [p for p in e["pieces"] if p["role"] == "sub"]
            basis = []
            for p in sup:
                basis.append("上标 `%s` 字号 %.1f、基线 %+.0f" % (p["text"], p["size"], p["dy"]))
            for p in sub:
                basis.append("下标 `%s` 字号 %.1f、基线 %+.0f" % (p["text"], p["size"], p["dy"]))
            if basis:
                out.append("依据：" + "；".join(basis))
                out.append("")
        elif it["kind"] == "footnote":
            n = it["footnote"]
            out.append("<!--%s-->" % n["id"])
            out.append("> 脚注 %s（page %d，分隔线 y=%.0f）" % (n["id"], n["page"], n["rule"][1]))
            for ln in n["lines"]:
                out.append("> " + ln["text"])
            out.append("")

    # ---- 剔除项
    if evidence["excluded"]:
        out.append("")
        out.append("<!--excluded-->")
        out.append("## 已剔除（不进正文）")
        out.append("")
        out.append("| 页 | 内容 | 理由 | bbox |")
        out.append("|-|-|-|-|")
        for e in evidence["excluded"]:
            out.append("| %d | %s | %s | %s |" % (e["page"], e["text"], e["reason"], e["bbox"]))
        out.append("")

    # ---- 续接判定
    if evidence["continuations"] or cont_judg:
        out.append("")
        out.append("<!--continuations-->")
        out.append("## 续接判定")
        out.append("")
        out.append("| 从 | 到 | 候选理由 | 判定 |")
        out.append("|-|-|-|-|")
        for c in evidence["continuations"]:
            key = c["from"] + "->" + c["to"]
            j = cont_judg.get(key) or {}
            out.append("| %s | %s | %s | %s |" % (c["from"], c["to"], c["why"], j.get("判", "未判")))

    # ---- 版面假设
    hypotheses = []
    for h in evidence.get("hypotheses", []):
        j = normalized["hyps"].get(h["id"]) or {}
        hypotheses.append({
            "id": h["id"], "假设": h["假设"], "取证线索": h.get("线索"),
            "判定": j.get("判定") or "未判", "依据": j.get("basis") or j.get("reason") or "",
            "成立": j.get("判定") == "成立",
        })
    if hypotheses:
        done = [h for h in hypotheses if h["判定"] in jm.HYP_DECISIONS]
        rate = ("%d/%d" % (sum(1 for h in done if h["成立"]), len(hypotheses))) if hypotheses else "0/0"
        out.append("")
        out.append("<!--hypotheses-->")
        out.append("## 版面假设回填（成立 %s）" % rate)
        out.append("")
        out.append("| 假设 | 取证线索 | 判定 | 依据 |")
        out.append("|-|-|-|-|")
        for h in hypotheses:
            out.append("| %s | %s | %s | %s |" % (h["假设"], h["取证线索"], h["判定"], h["依据"]))

    parsed = "\n".join(out).rstrip() + "\n"

    hyp_done = [h for h in hypotheses if h["判定"] in jm.HYP_DECISIONS]
    hyp_rate = (round(sum(1 for h in hyp_done if h["成立"]) / float(len(hypotheses)), 3)
                if hypotheses else None)
    js = jm.summary(normalized, evidence)
    products = {
        "case_id": case_id,
        "parsed_md": parsed,
        "blocks": blocks,
        "sections": sections,
        "tables": tables,
        "formulas": formulas,
        "figures": figures,
        "footnotes": footnotes,
        "symbols": symbols,
        "paras": paras,
        "hypotheses": hypotheses,
        "版面假设成立率": hyp_rate,
        "items": [{"kind": it["kind"], "id": it["id"], "page": it["page"],
                   "column": it["column"], "flow_y": it["flow_y"]} for it in items],
        "judgment_state": {
            "bands_total": len(evidence["bands"]),
            "bands_judged": sum(1 for v in roles.values() if v["by"] == "model"),
            "missing": normalized["missing"], "unknown": normalized["unknown"],
            "dup": normalized["dup"], "bad": normalized["bad"],
            "roles_by_model": sum(1 for v in roles.values() if v["by"] == "model"),
            "roles_by_rule": sum(1 for v in roles.values() if v["by"] == "rule"),
            "应判": js["应判"], "已判": js["已判"], "非法": js["非法"],
            "确认读过工作单": normalized["确认读过工作单"],
        },
        "段落": [{"段": p["para"], "块": p["bands"]} for p in paras],
        "编号缺口": (normalized["num"].get("reason") or normalized["num"].get("basis")
                     if normalized["num"].get("decision") == "有缺口" else None),
        "续接": [{"from": k.split("->")[0], "to": k.split("->")[1], "判": v["判"],
                  "说明": v["reason"] or v["basis"]} for k, v in cont_judg.items()],
        "judgments_raw": raw,
        "judgments_normalized": {
            "roles": len(normalized["roles"]), "paras": len(normalized["paras"]),
            "conts": len(normalized["conts"]), "secs": len(normalized["secs"]),
            "tables": len(normalized["tables"]), "eqs": len(normalized["eqs"]),
            "syms": len(normalized["syms"]), "hyps": len(normalized["hyps"]),
            "missing": normalized["missing"], "bad": normalized["bad"],
        },
    }
    return products
