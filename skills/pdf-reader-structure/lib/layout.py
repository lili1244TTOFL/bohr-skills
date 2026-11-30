"""版面层：把 textract 的文字片段变成行、块、栏、表、图、公式、脚注，并出工作单。

确定性部分全部在这里：簇栏、定序、矢量网格重建表、字号+基线偏移找上下标、重复行剔除页眉页脚。
判断部分不在这里：块的语义角色、段落归属、公式怎么渲染、章节层级、符号映射的对错，交调用方模型（见 prompts/）。
"""

import re

TERMINAL = ".!?:;\"')]}\u2026\u3002\uff01\uff1f\uff1b\uff1a\u300d\u300f\uff09"
HEADING_WORDS = ("abstract", "references", "acknowledg", "appendix", "keywords", "introduction",
                 "method", "results", "discussion", "conclusion", "related work")


def est_width(text, size):
    return len(text) * size * 0.5


def build_lines(page):
    """同一基线上的片段并成一行；横向大间距断开（多栏同基线不能并成一行）。"""
    rough = []
    for r in sorted(page["runs"], key=lambda r: (-r["y"], r["x"])):
        for ln in rough:
            if abs(ln["y"] - r["y"]) <= 2.6:
                ln["runs"].append(r)
                break
        else:
            rough.append({"page": page["number"], "y": r["y"], "runs": [r]})
    lines = []
    for ln in rough:
        ln["runs"].sort(key=lambda r: r["x"])
        size = max(r["size"] for r in ln["runs"])
        chunk = [ln["runs"][0]]
        prev_end = ln["runs"][0]["x"] + est_width(ln["runs"][0]["text"], ln["runs"][0]["size"])
        for r in ln["runs"][1:]:
            if r["x"] - prev_end > 2.2 * size:      # 跨栏
                lines.append({"page": ln["page"], "y": ln["y"], "runs": chunk})
                chunk = [r]
            else:
                chunk.append(r)
            prev_end = r["x"] + est_width(r["text"], r["size"])
        lines.append({"page": ln["page"], "y": ln["y"], "runs": chunk})

    for ln in lines:
        ln["runs"].sort(key=lambda r: r["x"])
        parts = []
        prev_end = None
        size = max(r["size"] for r in ln["runs"])
        for r in ln["runs"]:
            if prev_end is not None:
                gap = r["x"] - prev_end
                if parts and not parts[-1].endswith(" "):
                    parts.append(_join_runs(parts, r["text"], size, gap))
                else:
                    parts.append(r["text"])
            else:
                parts.append(r["text"])
            prev_end = r["x"] + est_width(r["text"], r["size"])
        ln["text"] = "".join(parts).strip()
        ln["size"] = size
        ln["font"] = max(ln["runs"], key=lambda r: r["size"])["font"]
        ln["x0"] = min(r["x"] for r in ln["runs"])
        ln["x1"] = prev_end if prev_end is not None else ln["x0"]
        ln["bbox"] = [round(ln["x0"], 2), round(ln["y"] - 0.25 * size, 2),
                      round(ln["x1"], 2), round(ln["y"] + 0.78 * size, 2)]
    return sorted(lines, key=lambda ln: -ln["y"])


def _union_find(n):
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    return find, union


def _is_cjk(ch):
    if not ch:
        return False
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF
            or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF
            or 0x3040 <= o <= 0x30FF)


def _join_runs(parts, text, size, gap):
    """同行的片段拼接：中日韩字符之间不补空格。"""
    if gap <= 0.30 * size or not parts or parts[-1].endswith(" "):
        return text
    if _is_cjk(parts[-1][-1:]) or _is_cjk(text[:1]):
        return text
    return " " + text


def _join_lines(texts):
    """跨行的块拼接：中日韩之间不补空格。"""
    out = texts[0]
    for t in texts[1:]:
        if _is_cjk(out[-1:]) or _is_cjk(t[:1]):
            out += t
        else:
            out += " " + t
    return out


def _ends(s):
    return bool(s) and s.rstrip()[-1] in TERMINAL


def _point_on(seg, px, py):
    """点是否落在线段上（容差 2）。"""
    x0, y0, x1, y1 = seg["x1"], seg["y1"], seg["x2"], seg["y2"]
    if abs(x0 - x1) <= 0.6:
        return abs(px - x0) <= 2.0 and min(y0, y1) - 2.0 <= py <= max(y0, y1) + 2.0
    if abs(y0 - y1) <= 0.6:
        return abs(py - y0) <= 2.0 and min(x0, x1) - 2.0 <= px <= max(x0, x1) + 2.0
    return False


def _starts_lower(s):
    s = s.lstrip()
    return bool(s) and s[0].islower()


def build_tables(pages):
    tables = []
    for page in pages:
        hs, vs = [], []
        for seg in page["segments"]:
            if abs(seg["y1"] - seg["y2"]) < 0.6 and abs(seg["x2"] - seg["x1"]) > 15:
                hs.append(seg)
            elif abs(seg["x1"] - seg["x2"]) < 0.6 and abs(seg["y2"] - seg["y1"]) > 8:
                vs.append(seg)
        segs = hs + vs
        if not segs:
            continue

        def touches(a, b):
            # 端点落在对方线段上（含中段），才算同一张网格
            for px, py in ((a["x1"], a["y1"]), (a["x2"], a["y2"])):
                if _point_on(b, px, py):
                    return True
            for px, py in ((b["x1"], b["y1"]), (b["x2"], b["y2"])):
                if _point_on(a, px, py):
                    return True
            return False

        find, union = _union_find(len(segs))
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                if touches(segs[i], segs[j]):
                    union(i, j)
        groups = {}
        for i in range(len(segs)):
            groups.setdefault(find(i), []).append(segs[i])
        for idx, group in enumerate(groups.values()):
            gh = [s for s in group if abs(s["y1"] - s["y2"]) < 0.6]
            gv = [s for s in group if abs(s["x1"] - s["x2"]) < 0.6]
            rows = sorted({round(s["y1"], 1) for s in gh}, reverse=True)
            cols = sorted({round(s["x1"], 1) for s in gv})
            if len(rows) < 2 or len(cols) < 2:
                continue
            bbox = [min(cols), min(rows), max(cols), max(rows)]
            tables.append({
                "page": page["number"],
                "bbox": [round(v, 2) for v in bbox],
                "rows": len(rows),
                "cols": len(cols),
                "row_ys": rows,
                "col_xs": cols,
                "grid": [["" for _ in range(len(cols) - 1)] for _ in range(len(rows) - 1)],
                "cells": [],
            })
    for t in tables:
        t["id"] = "T%d" % (tables.index(t) + 1)
    return tables


def _cell_of(t, x, y):
    rows, cols = t["row_ys"], t["col_xs"]
    for r in range(len(rows) - 1):
        if rows[r + 1] - 2 <= y <= rows[r] - 0.5:
            for c in range(len(cols) - 1):
                if cols[c] - 1 <= x <= cols[c + 1]:
                    return r, c
    return None


def fill_tables(tables, lines):
    used = []
    for t in tables:
        x0, y0, x1, y1 = t["bbox"]
        for ln in lines:
            if ln["page"] != t["page"]:
                continue
            if x0 - 2 <= ln["x0"] and ln["x1"] <= x1 + 2 and y0 - 2 <= ln["y"] <= y1 + 2:
                hit = _cell_of(t, ln["x0"], ln["y"])
                if hit is None:
                    continue
                r, c = hit
                t["grid"][r][c] = (t["grid"][r][c] + " " + ln["text"]).strip()
                t["cells"].append({
                    "row": r, "col": c, "text": ln["text"],
                    "bbox": ln["bbox"], "line_y": ln["y"],
                })
                used.append(id(ln))
    return used


def build_equations(pages, lines, used_lines):
    """公式块：编号行定基线，同基线为主干，字号变小且基线偏移的是上下标。"""
    eqs = []
    for page in pages:
        width = page["mediabox"][2]
        for ln in list(lines):
            if ln["page"] != page["number"] or id(ln) in used_lines:
                continue
            num_run = None
            for r in ln["runs"]:
                if not re.fullmatch(r"\(\d+[a-z]?\)", r["text"].strip()):
                    continue
                # 编号要在同一基线上最右（右边 40pt 内没有别的片段），且左边有主干文字。
                # 注意：编号常常被横向间距切成单独一行，所以按 page.runs 的基线比对，不按行。
                siblings = [o for o in page["runs"]
                            if o is not r and abs(o["y"] - r["y"]) <= 2.0]
                right = [o for o in siblings if 0 < o["x"] - r["x"] < 40]
                left = [o for o in siblings if 40 <= r["x"] - o["x"] <= 460]
                if not right and left:
                    num_run = r
            if num_run is None:
                continue
            main_size = max((r["size"] for r in ln["runs"] if r is not num_run), default=ln["size"])
            pieces = []
            touched = {id(num_run)}
            for r in page["runs"]:
                if r is num_run:
                    continue
                dy = r["y"] - num_run["y"]
                if abs(dy) <= 2.0:
                    role = "main"
                elif 2.0 < abs(dy) <= 9.5 and r["size"] <= main_size * 0.9:
                    role = "sup" if dy > 0 else "sub"
                else:
                    continue
                if not (num_run["x"] - 420 <= r["x"] <= num_run["x"] - 12):
                    continue
                pieces.append({
                    "text": r["text"], "x": r["x"], "y": r["y"], "size": r["size"],
                    "font": r["font"], "role": role,
                    "dy": round(dy, 2),
                })
                touched.add(id(r))
            pieces.sort(key=lambda p: (p["x"], -p["y"]))
            if not pieces:
                continue
            xs0 = min(p["x"] for p in pieces)
            xs1 = max(p["x"] + est_width(p["text"], p["size"]) for p in pieces)
            eqs.append({
                "page": page["number"],
                "number": num_run["text"].strip(),
                "number_x": num_run["x"],
                "y": num_run["y"],
                "bbox": [round(xs0, 2), round(num_run["y"] - 8, 2), round(xs1, 2), round(num_run["y"] + 10, 2)],
                "main_size": main_size,
                "pieces": pieces,
                "text_flat": "".join(p["text"] for p in pieces),
            })
            for l2 in lines:
                if l2["page"] == page["number"] and any(id(r) in touched for r in l2["runs"]):
                    used_lines.add(id(l2))
    for i, eq in enumerate(eqs):
        eq["id"] = "EQ%d" % (i + 1)
    return eqs


def build_figures(pages, lines, used_lines):
    figs = []
    for page in pages:
        for im in page["images"]:
            x0, y0, x1, y1 = im["bbox"]
            caption = None
            for ln in lines:
                if ln["page"] != page["number"] or id(ln) in used_lines:
                    continue
                if ln["y"] <= y0 + 4 and y0 - ln["y"] <= 48 and re.match(r"(?i)^figure\s+\d+", ln["text"]):
                    if caption is None or ln["y"] > caption["line_y"]:
                        caption = {"text": ln["text"], "line_y": ln["y"], "bbox": ln["bbox"], "line": ln}
            if caption:
                used_lines.add(id(caption["line"]))
            figs.append({
                "page": page["number"], "bbox": im["bbox"], "pixel": im.get("pixel"),
                "caption": caption["text"] if caption else None,
                "caption_bbox": caption["bbox"] if caption else None,
                "caption_y": caption["line_y"] if caption else None,
                "name": im.get("name"),
            })
    for i, f in enumerate(figs):
        f["id"] = "FIG%d" % (i + 1)
    return figs


def build_footnotes(pages, lines, used_lines):
    notes = []
    for page in pages:
        width = page["mediabox"][2]
        height = page["mediabox"][3]
        rules = [s for s in page["segments"]
                 if abs(s["y1"] - s["y2"]) < 0.6 and abs(s["x2"] - s["x1"]) >= 0.45 * width
                 and s["y1"] < height * 0.5]
        for rule in rules:
            ry = rule["y1"]
            body = [ln for ln in lines
                    if ln["page"] == page["number"] and id(ln) not in used_lines
                    and ry - 60 <= ln["y"] < ry - 2]
            if not body:
                continue
            marker = None
            for ln in sorted(body, key=lambda l: -l["y"]):
                m = re.match(r"^([*\u2020\u2021\u00a7\uff0a]|\d+)\s", ln["text"])
                if m:
                    marker = m.group(1)
                    break
            notes.append({
                "page": page["number"], "rule": [rule["x1"], ry, rule["x2"], ry],
                "lines": [{"text": ln["text"], "y": ln["y"], "bbox": ln["bbox"]} for ln in sorted(body, key=lambda l: -l["y"])],
                "marker": marker,
                "bbox": [min(ln["x0"] for ln in body), min(ln["y"] for ln in body) - 4,
                         max(ln["x1"] for ln in body), max(ln["y"] for ln in body) + 8],
            })
            for ln in body:
                used_lines.add(id(ln))
    for i, n in enumerate(notes):
        n["id"] = "FN%d" % (i + 1)
    return notes


def classify_excluded(pages, lines):
    """页眉、页脚、页码、跨页重复行。"""
    height = pages[0]["mediabox"][3]
    texts = {}
    for ln in lines:
        norm = re.sub(r"\s+", " ", ln["text"]).strip()
        texts.setdefault(norm, set()).add(ln["page"])
    excluded = []
    for ln in lines:
        norm = re.sub(r"\s+", " ", ln["text"]).strip()
        reason = None
        if ln["y"] >= height - 62:
            reason = "页眉带"
        elif ln["y"] <= 58:
            reason = "页脚带"
            if re.fullmatch(r"[-\u2013\u2014]?\s*\d+\s*[-\u2013\u2014]?", norm):
                reason = "页码"
        if reason is None and len(texts.get(norm, ())) >= 2 and (ln["y"] >= height - 62 or ln["y"] <= 62):
            reason = "跨页重复行"
        if reason:
            excluded.append({
                "page": ln["page"], "reason": reason, "text": ln["text"], "bbox": ln["bbox"],
            })
    return excluded


def build_columns(pages, lines, used_lines):
    cols = {}
    for page in pages:
        pn = page["number"]
        width = page["mediabox"][2]
        xs = sorted(ln["x0"] for ln in lines
                    if ln["page"] == pn and id(ln) not in used_lines
                    and not re.match(r"(?i)^(figure|table)\s+\d+", ln["text"]))
        starts = []
        for x in xs:
            if not starts or x - starts[-1] > 12:
                starts.append(x)
        if not starts:
            starts = [50.0]
        cols[pn] = []
        for i, s in enumerate(starts):
            end = starts[i + 1] - 1 if i + 1 < len(starts) else width - 40
            cols[pn].append({"index": i, "x0": round(s, 2), "x1": round(end, 2)})
    return cols


def column_of(cols, page, x):
    best = 0
    for c in cols.get(page, []):
        if x + 13 >= c["x0"]:
            best = c["index"]
    return best


def build_bands(pages, lines, used_lines, cols):
    bands = []
    for page in pages:
        pn = page["number"]
        body = [ln for ln in lines if ln["page"] == pn and id(ln) not in used_lines]
        for c in cols.get(pn, []):
            col_lines = [ln for ln in body if column_of(cols, pn, ln["x0"]) == c["index"]]
            col_lines.sort(key=lambda ln: -ln["y"])
            cur = []
            for ln in col_lines:
                if not cur:
                    cur = [ln]
                    continue
                prev = cur[-1]
                gap = prev["y"] - ln["y"]
                new_band = (
                    gap > 1.75 * max(prev["size"], ln["size"])
                    or abs(prev["x0"] - ln["x0"]) > 3.0
                    or abs(prev["size"] - ln["size"]) > 0.5
                    or _ends(prev["text"])
                )
                if new_band:
                    bands.append(cur)
                    cur = [ln]
                else:
                    cur.append(ln)
            if cur:
                bands.append(cur)
    out = []
    per_page_seq = {}
    for group in bands:
        first = group[0]
        pn = first["page"]
        per_page_seq[pn] = per_page_seq.get(pn, 0) + 1
        text = _join_lines([ln["text"] for ln in group])
        bbox = [min(ln["bbox"][0] for ln in group), min(ln["bbox"][1] for ln in group),
                max(ln["bbox"][2] for ln in group), max(ln["bbox"][3] for ln in group)]
        out.append({
            "id": "P%d-B%02d" % (pn, per_page_seq[pn]),
            "page": pn,
            "column": column_of(cols, first["page"], first["x0"]),
            "x0": round(first["x0"], 2),
            "y_top": round(max(ln["y"] for ln in group), 2),
            "y_bottom": round(min(ln["y"] for ln in group), 2),
            "bbox": [round(v, 2) for v in bbox],
            "size": first["size"],
            "font": first["font"],
            "lines": [{"y": ln["y"], "text": ln["text"], "bbox": ln["bbox"]} for ln in group],
            "text": text,
            "ends_terminal": _ends(group[-1]["text"]),
            "starts_lower": _starts_lower(first["text"]),
        })
    return out


def _bold(fonts, page, font_name):
    for p in fonts:
        if p["number"] == page and font_name in p["fonts"]:
            return "bold" in (p["fonts"][font_name].get("basefont") or "").lower()
    return False


def role_candidates(pages, bands, body_size):
    """规则给的候选角色。模型可改；不改也要逐条确认（见 prompts/judgment.md）。"""
    first_page = pages[0]["number"]
    max_size = max(b["size"] for b in bands if b["page"] == first_page)
    heading_ids = []
    for b in bands:
        t = b["text"].strip()
        lower = t.lower()
        cand = "body"
        if b["size"] >= body_size * 1.18 or (re.match(r"^\d+(\.\d+)*\s+\S", t) and b["size"] >= body_size):
            cand = "section_heading"
        if lower in ("abstract", "references", "keywords", "introduction", "appendix"):
            cand = "section_heading"
        if lower.startswith("keywords:") or lower.startswith("key words"):
            cand = "keywords"
        if re.match(r"(?i)^figure\s+\d+", t):
            cand = "figure_caption"
        if re.match(r"(?i)^table\s+\d+", t):
            cand = "table_caption"
        if re.match(r"^\[\d+\]", t):
            cand = "reference"
        if (b["page"] == first_page and b["size"] == max_size and not heading_ids
                and b["column"] == 0 and not re.match(r"^\d+([\.\s]|$)", t)
                and not re.match(r"(?i)^(abstract|references|acknowledg|appendix)\b", t)):
            cand = "title"
            heading_ids.append(b["id"])
        b["role_candidate"] = cand
        if cand == "section_heading":
            heading_ids.append(b["id"])
    # 首页标题与第一个标题之间：作者、单位
    on_first = [b for b in bands if b["page"] == first_page]
    title_idx = next((i for i, b in enumerate(on_first) if b["role_candidate"] == "title"), None)
    if title_idx is not None:
        first_head = next((i for i, b in enumerate(on_first)
                           if i > title_idx and b["role_candidate"] == "section_heading"), len(on_first))
        gap_bands = on_first[title_idx + 1:first_head]
        for k, b in enumerate(gap_bands):
            if re.search(r"(university|institute|department|laborator|college|academy)", b["text"], re.I):
                b["role_candidate"] = "affiliation"
            elif k == 0 and ("," in b["text"] or len(b["text"]) < 120):
                b["role_candidate"] = "authors"
    return bands


def continuation_candidates(pages, bands, tables):
    """跨页、跨栏、无终止标点的续接候选。只给候选，判不判由模型。"""
    cands = []
    order = {}
    for b in bands:
        order.setdefault(b["page"], []).append(b)
    for pn, bs in order.items():
        bs.sort(key=lambda b: (b["column"], -b["y_top"]))
    page_nums = sorted(order)
    for pn in page_nums:
        bs = order[pn]
        for i in range(len(bs) - 1):
            a, b = bs[i], bs[i + 1]
            if a["column"] != b["column"]:
                cands.append({"from": a["id"], "to": b["id"], "page": pn,
                              "why": "跨栏相邻，需判是否同一段"})
            elif not a["ends_terminal"] and b["starts_lower"]:
                cands.append({"from": a["id"], "to": b["id"], "page": pn,
                              "why": "前块无终止标点、后块小写起"})
    for i in range(len(page_nums) - 1):
        p1, p2 = page_nums[i], page_nums[i + 1]
        last = order[p1][-1]
        if last["ends_terminal"]:
            continue
        for b in order[p2]:
            if b["starts_lower"]:
                via = [x["id"] for x in order[p2][:order[p2].index(b)]]
                cands.append({"from": last["id"], "to": b["id"], "page": p2,
                              "why": "跨页续接：前页末块无终止标点", "via": via})
                break
    return cands


def build_hypotheses(pages, bands, tables, excluded, columns):
    """四条版面假设 + 取证线索。判成立与否由模型做（prompts/judgment.md 第 5 节）。"""
    ncols = max((len(columns.get(p["number"], [])) for p in pages), default=1)
    starts = {}
    for p in pages:
        cols = columns.get(p["number"], [])
        if cols:
            starts[str(p["number"])] = [c["x0"] for c in cols]
    heads = [e for e in excluded if e["reason"] == "页眉带"]
    foots = [e for e in excluded if e["reason"] == "页脚带"]
    head_texts = sorted({e["text"] for e in heads})
    same_width = []
    for i in range(len(tables)):
        for j in range(i + 1, len(tables)):
            a, b = tables[i], tables[j]
            if len(a["grid"][0]) == len(b["grid"][0]) and a["bbox"][0] == b["bbox"][0] \
                    and a["bbox"][2] == b["bbox"][2]:
                same_width.append("%s 与 %s 列边界相同（%s），纵向区间 %s 与 %s 不相交"
                                  % (a["id"], b["id"], a["bbox"][0],
                                     [a["bbox"][1], a["bbox"][3]], [b["bbox"][1], b["bbox"][3]]))
    numbered = []
    for b in bands:
        if re.match(r"^\d+(\.\d+)*[\.\s]\s*\S", b["text"].strip()):
            numbered.append(b["id"])
    headings = [b["id"] for b in bands
                if re.match(r"(?i)^(abstract|references|acknowledg|appendix)", b["text"].strip())
                or re.match(r"^\d+(\.\d+)*[\.\s]\s*\S", b["text"].strip())]
    return [
        {"id": "H1",
         "假设": "各页栏数一致（当前每页栏数：%s）"
                 % [len(columns.get(p["number"], [])) for p in pages],
         "线索": "每页栏起点：%s" % starts},
        {"id": "H2",
         "假设": "页眉/页脚是页边带内跨页重复的行，已剔除，不进正文",
         "线索": "页眉 %d 条（%s），页脚 %d 条" % (len(heads), head_texts[:2], len(foots))},
        {"id": "H3",
         "假设": "左右边界相同的两块网格应合并为一张跨页/续表",
         "线索": same_width or ["同宽同边界的表格对：无"]},
        {"id": "H4",
         "假设": "标题层级可只靠编号前缀识别（有编号即层级）",
         "线索": "编号标题 %d 条（%s）；标题候选共 %d 条（%s）"
                 % (len(numbered), numbered[:4], len(headings), headings[:6])},
    ]


def build_symbols(pages):
    seen = {}
    for page in pages:
        for r in page["runs"]:
            for ch, code, glyph in r.get("glyphs", []):
                key = (ch, r["font"])
                if key not in seen:
                    seen[key] = {
                        "char": ch, "codepoint": "U+%04X" % ord(ch), "font": r["font"],
                        "glyph": glyph, "code": code, "pages": [], "count": 0,
                    }
                seen[key]["count"] += 1
                if page["number"] not in seen[key]["pages"]:
                    seen[key]["pages"].append(page["number"])
    return sorted(seen.values(), key=lambda s: (s["codepoint"], s["font"]))


def build(case_id, doc):
    """出证：把 doc 变成 evidence 字典。"""
    pages = doc["pages"]
    if not pages:
        return {"case_id": case_id, "status": "no_pages", "pages": [], "bands": [],
                "excluded": [], "tables": [], "equations": [], "figures": [],
                "footnotes": [], "symbols": [], "continuations": [],
                "counts": {"pages": 0, "bands": 0, "excluded": 0, "tables": 0,
                           "equations": 0, "figures": 0, "footnotes": 0, "symbols": 0}}
    all_lines = []
    for page in pages:
        all_lines.extend(build_lines(page))

    excluded = classify_excluded(pages, all_lines)
    excluded_ids = {(e["page"], e["bbox"][1], e["text"]) for e in excluded}
    lines = [ln for ln in all_lines
             if (ln["page"], ln["bbox"][1], ln["text"]) not in excluded_ids]

    used = set()
    tables = build_tables(pages)
    used |= set(fill_tables(tables, lines))

    equations = build_equations(pages, lines, used)
    figures = build_figures(pages, lines, used)
    footnotes = build_footnotes(pages, lines, used)

    # 表题注
    for t in tables:
        best = None
        for ln in lines:
            if ln["page"] != t["page"] or id(ln) in used:
                continue
            dy = ln["y"] - t["bbox"][3]
            if 0 <= dy <= 72 and re.match(r"(?i)^table\s+\d+", ln["text"]):
                if best is None or dy < best[0]:
                    best = (dy, ln)
        if best:
            t["caption"] = best[1]["text"]
            t["caption_bbox"] = best[1]["bbox"]
            t["caption_y"] = best[1]["y"]
            used.add(id(best[1]))
        else:
            t["caption"] = None

    cols = build_columns(pages, lines, used)
    bands = build_bands(pages, lines, used, cols)

    sizes = [b["size"] for b in bands]
    body_size = 8.0
    if sizes:
        freq = {}
        for s in sizes:
            freq[s] = freq.get(s, 0) + 1
        body_size = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    role_candidates(pages, bands, body_size)

    # 公式块与图块补角色
    eq_pages = {}
    for eq in equations:
        eq_pages.setdefault(eq["page"], []).append(eq)
    for b in bands:
        for eq in eq_pages.get(b["page"], []):
            if eq["y"] - 2 <= b["y_top"] <= eq["y"] + 12 and abs(b["x0"] - eq["bbox"][0]) < 90:
                b["role_candidate"] = "equation"
                b["equation"] = eq["id"]

    conts = continuation_candidates(pages, bands, tables)
    symbols = build_symbols(pages)
    hypotheses = build_hypotheses(pages, bands, tables, excluded, cols)

    # 续表：同页两表分开（不被并成一格）
    for t in tables:
        t["grid"] = [[c.strip() for c in row] for row in t["grid"]]
        t.pop("cells", None)
        t.pop("row_ys", None)
        t.pop("col_xs", None)

    evidence = {
        "case_id": case_id,
        "pdf": {
            "path": doc.get("path"), "bytes": doc["pdf_bytes"], "backend": doc["backend"],
            "pages": len(pages), "warnings": doc["warnings"],
        },
        "pages": [{
            "number": p["number"], "mediabox": p["mediabox"], "text_chars": p["text_chars"],
            "runs": len(p["runs"]), "undecodable": p["undecodable"],
            "images": p["images"],
            "declared_images": [k for k, v in (p.get("declared") or {}).items() if v.get("image")],
            "fonts": p["fonts"],
            "columns": cols.get(p["number"], []),
        } for p in pages],
        "bands": bands,
        "excluded": excluded,
        "tables": tables,
        "equations": equations,
        "figures": figures,
        "footnotes": footnotes,
        "continuations": conts,
        "symbols": symbols,
        "hypotheses": hypotheses,
        "body_size": body_size,
        "counts": {
            "pages": len(pages), "bands": len(bands), "excluded": len(excluded),
            "tables": len(tables), "equations": len(equations), "figures": len(figures),
            "footnotes": len(footnotes), "symbols": len(symbols),
            "continuations": len(conts),
        },
    }
    return evidence
