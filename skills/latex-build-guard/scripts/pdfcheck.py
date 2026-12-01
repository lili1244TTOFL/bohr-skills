#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdfcheck.py — 从编译出来的 PDF 里量事实，不判好坏。

量什么（全部可复核，不做像素比对）：
  P01 未定义标记：正文里出现 `??` / `[?]`（引用或文献没解析）
  P02 文本出界：文字块起点或估算右端超出页面版心（x 超出右边、y 超出上下边）
  P03 空白页：既无文字又无图
  P04 图数：PDF 内嵌图对象总数（与源码 \\includegraphics 数对照）
  P05 页数

用法：
  python scripts/pdfcheck.py --pdf out/fixed.pdf --out work/pdfcheck.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _pages(pdf: Path) -> list[dict]:
    from pypdf import PdfReader  # 运行期依赖，缺失时由调用方降级
    r = PdfReader(str(pdf))
    out = []
    for i, page in enumerate(r.pages, 1):
        box = page.mediabox
        w, h = float(box.width), float(box.height)
        chunks: list[dict] = []

        def visitor(text, cm, tm, font_dict, font_size, _out=chunks):
            t = (text or "").strip()
            if not t:
                return
            _out.append({"text": t[:120], "x": round(float(tm[4]), 2),
                         "y": round(float(tm[5]), 2),
                         "size": round(float(font_size or 0), 2)})

        try:
            txt = page.extract_text(visitor_text=visitor) or ""
        except Exception:
            txt = page.extract_text() or ""
        try:
            n_img = len(page.images)
        except Exception:
            n_img = 0
        out.append({"page": i, "width": w, "height": h, "chars": len(txt),
                    "text": txt, "chunks": chunks, "images": n_img})
    return out


def check(pdf: Path, right_margin: float = 72.0, top_margin: float = 72.0) -> dict:
    pages = _pages(pdf)
    undefined = []
    outside = []
    blank = []
    for p in pages:
        body = p["text"]
        for m in re.finditer(r"\[\?\]|\?\?", body):
            undefined.append({"page": p["page"], "at": m.group(0),
                              "context": body[max(0, m.start() - 30):m.start() + 10]})
        if not body.strip() and p["images"] == 0:
            blank.append(p["page"])
        for c in p["chunks"]:
            est_w = len(c["text"]) * max(c["size"], 1.0) * 0.5
            over_right = (c["x"] + est_w) > (p["width"] - 2)
            over_left = c["x"] < -1
            over_top = c["y"] > p["height"] - 2
            under_bottom = c["y"] < -1
            if over_right or over_left or over_top or under_bottom:
                outside.append({"page": p["page"], "text": c["text"][:60],
                                "x": c["x"], "y": c["y"], "size": c["size"],
                                "page_width": p["width"], "page_height": p["height"],
                                "why": "右" if over_right else ("左" if over_left else
                                                               ("上" if over_top else "下"))})

    # 浮动体位置：caption 落在 References 之后，或离首次正文引用过远
    floats, mentions = [], []
    ref_pos = None
    for p in pages:
        for c in p["chunks"]:
            t = c["text"].strip()
            m = re.match(r"^(Table|Figure)\s+(\d+)\s*[:.]", t)
            if m:
                floats.append({"kind": m.group(1), "n": int(m.group(2)),
                               "page": p["page"], "y": c["y"], "text": t[:60]})
            m2 = re.search(r"\b(Table|Figure)\s+(\d+)\b", t)
            if m2 and not m:
                mentions.append({"kind": m2.group(1), "n": int(m2.group(2)),
                                 "page": p["page"], "y": c["y"], "text": t[:60]})
            if re.match(r"^(References|参考文献)\b", t, re.I) and ref_pos is None:
                ref_pos = {"page": p["page"], "y": c["y"]}
    pos_issues = []
    for f in floats:
        if ref_pos and f["page"] == ref_pos["page"] and f["y"] < ref_pos["y"]:
            pos_issues.append({"浮动体": f"{f['kind']} {f['n']}",
                               "问题": "排在 References 之后",
                               "caption_y": f["y"], "references_y": ref_pos["y"]})
        near = [m for m in mentions
                if m["kind"] == f["kind"] and m["n"] == f["n"] and m["page"] == f["page"]]
        if near:
            gap = abs(f["y"] - near[0]["y"])
            if gap > 300:
                pos_issues.append({"浮动体": f"{f['kind']} {f['n']}",
                                   "问题": f"离首次正文引用 {round(gap)}pt（>300pt）",
                                   "caption_y": f["y"], "引用_y": near[0]["y"]})

    return {
        "pdf": str(pdf),
        "页数": len(pages),
        "字符数": sum(p["chars"] for p in pages),
        "图对象数": sum(p["images"] for p in pages),
        "空白页": blank,
        "未定义标记数": len(undefined),
        "未定义标记样例": undefined[:8],
        "出界文本数": len(outside),
        "出界文本样例": outside[:8],
        "浮动体数": len(floats),
        "浮动体位置问题": pos_issues,
        "口径": "文字块坐标取自 PDF 文本矩阵；右端宽度按字号×0.5×字符数估算，"
                "因此出界判定是下界，宁可少报不误报；浮动体位置按 caption 与 References、"
                "与首次正文引用的纵向距离判；不做渲染像素比对",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = check(Path(a.pdf))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("页数", "未定义标记数", "出界文本数", "空白页")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
