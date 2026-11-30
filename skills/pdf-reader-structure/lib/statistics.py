"""统计层：把这次解析的计量写进 result.json.statistics。

全部现算，不写常量。每一项都能在 evidence 或 products 里找到来源。
"""

import re


def _role_count(products):
    out = {}
    for b in products["blocks"]:
        out[b["role"]] = out.get(b["role"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _size_dist(evidence):
    out = {}
    for b in evidence["bands"]:
        key = ("%.1f" % b["size"])
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -float(kv[0])))


def _font_dist(evidence):
    out = {}
    for p in evidence["pages"]:
        for name, meta in (p.get("fonts") or {}).items():
            out[name] = meta.get("basefont") or name
    return out


def _page_type(page, evidence):
    tags = []
    ncol = len(page["columns"])
    tags.append({1: "单栏", 2: "双栏", 3: "三栏"}.get(ncol, "%d栏" % ncol))
    if any(t["page"] == page["number"] for t in evidence["tables"]):
        tags.append("含表")
    if any(f["page"] == page["number"] for f in evidence["figures"]):
        tags.append("含图")
    if any(e["page"] == page["number"] for e in evidence["equations"]):
        tags.append("含式")
    return "＋".join(tags)


def compute(evidence, products, elapsed_s=0.0, pdf_meta=None):
    pages = evidence["pages"]
    blocks = products["blocks"]
    paras = products["paras"]
    sections = products["sections"]
    tables = products["tables"]
    formulas = products["formulas"]

    chars_page = sum(p["text_chars"] for p in pages)
    chars_body = sum(len(b["text"]) for b in blocks)
    undec = sum(len(p.get("undecodable") or []) for p in pages)
    cross_page_paras = 0
    for p in paras:
        pgs = {b["page"] for b in blocks if b["id"] in p["bands"]}
        if len(pgs) > 1:
            cross_page_paras += 1
    nums = [int(s["编号"]) for s in sections if (s.get("编号") or "").isdigit()]
    missing_nums = sorted(set(range(1, max(nums) + 1)) - set(nums)) if nums else []
    cont_yes = sum(1 for c in products.get("续接", []) if c.get("判") == "续接")
    caption_blocks = sum(1 for b in blocks if b["role"] in ("figure_caption", "table_caption"))
    fig_caption_only = 0
    for f in products["figures"]:
        inside = [b for b in blocks
                  if b["page"] == f["page"] and f["bbox"][0] <= b["bbox"][0]
                  and b["bbox"][2] <= f["bbox"][2]
                  and f["bbox"][1] <= b["bbox"][1] and b["bbox"][3] <= f["bbox"][3]]
        if f.get("caption") and not inside:
            fig_caption_only += 1
    empty_cells = sum(1 for t in tables for row in t["grid"] for c in row if not c.strip())
    table_cells = sum(t["行"] * t["列"] for t in tables)
    stats = {
        "pages": len(pages),
        "parsed_pages": sum(1 for p in pages if p["text_chars"] > 0),
        "page_types": {str(p["number"]): _page_type(p, evidence) for p in pages},
        "columns": [len(p["columns"]) for p in pages],
        "column_distribution": {str(n): sum(1 for p in pages if len(p["columns"]) == n)
                                for n in sorted({len(p["columns"]) for p in pages})},
        "blocks": len(blocks),
        "body_blocks": sum(1 for b in blocks if b["role"] in ("body", "abstract_body")),
        "headings": sum(1 for b in blocks if b["role"] in ("section_heading", "abstract_heading")),
        "role_distribution": _role_count(products),
        "paragraphs": len(paras),
        "cross_page_paragraphs": cross_page_paras,
        "sections": len(sections),
        "heading_missing": missing_nums,
        "tables": len(tables),
        "table_cells": table_cells,
        "table_unassigned": empty_cells,
        "formulas": len(formulas),
        "formula_scripts": sum(len(f["上标"]) + len(f["下标"]) for f in formulas),
        "formula_symbols": len({ch for f in formulas for ch in f.get("渲染", "")
                               if ord(ch) > 127}),
        "captions": caption_blocks,
        "figures": len(products["figures"]),
        "figure_caption_only": fig_caption_only,
        "footnotes": len(products["footnotes"]),
        "references": sum(1 for b in blocks if b["role"] == "reference"),
        "headers": sum(1 for e in evidence["excluded"] if e["reason"] == "页眉带"),
        "footers": sum(1 for e in evidence["excluded"] if e["reason"] == "页脚带"),
        "page_numbers": sum(1 for e in evidence["excluded"] if e["reason"] == "页码"),
        "excluded": len(evidence["excluded"]),
        "chars_page": chars_page,
        "chars_body": chars_body,
        "char_coverage": (round(chars_body / float(chars_page), 4) if chars_page else None),
        "undecodable_chars": undec,
        "mojibake_ratio": (round(undec / float(chars_page), 6) if chars_page else 0.0),
        "bbox_from_stream": sum(1 for b in blocks if b["source"].get("bbox")),
        "bbox_estimated": 0,
        "font_sizes": _size_dist(evidence),
        "fonts": _font_dist(evidence),
        "cross_page_splits": cont_yes,
        "equations_with_scripts": sum(1 for f in formulas if f["上标"] or f["下标"]),
        "pdf_bytes": (pdf_meta or {}).get("bytes"),
        "elapsed_s": round(elapsed_s, 3),
    }
    return stats
