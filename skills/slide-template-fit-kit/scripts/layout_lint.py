#!/usr/bin/env python3
"""Heuristic layout/fit/consistency checks for a built deck.

Text capacity is estimated from font metrics when available and from a simple
character-width table otherwise. Treat the result as a risk report, then confirm
on the real rendered pages.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import pptx_inspect  # noqa: E402

DEFAULTS = {
    "aspect_tol": 0.02,
    "min_body_pt": 12.0,
    "min_title_pt": 18.0,
    "min_caption_pt": 9.0,
    "hard_min_pt": 8.0,
    "title_size_tol_pt": 1.0,
    "title_top_tol_in": 0.25,
    "title_left_tol_in": 0.25,
    "overflow_tol": 1.02,
    "line_height_ratio": 1.2,
    "default_body_pt": 16.0,
    "default_title_pt": 28.0,
    "edge_margin_in": 0.1,
}
EMU_PER_PT = 12700.0
CAPTION_HINTS = ("reference", "footer", "folio", "source", "citation", "caption", "note", "出处", "页脚", "页码", "注释")


def _inset_pt(body, key, default_emu):
    val = (body or {}).get(key)
    try:
        return float(val) / EMU_PER_PT if val is not None else default_emu / EMU_PER_PT
    except Exception:
        return default_emu / EMU_PER_PT


def _size_scale(shape):
    body = shape.get("body") or {}
    na = body.get("normAutofit") or {}
    scale = 1.0
    vals = na.get("fontScale") if isinstance(na, dict) else None
    if vals:
        try:
            scale = int(vals[0]) / 100000.0
        except Exception:
            scale = 1.0
    return scale


def _is_caption(shape):
    ph = shape.get("ph") or {}
    if ph.get("type") in ("ftr", "sldNum", "dt"):
        return True
    name = str(shape.get("name") or "").lower()
    return any(h in name for h in CAPTION_HINTS)


def _page_number_like(text):
    t = str(text or "").strip()
    if not t:
        return False
    import re

    return bool(re.match(r"^\d+\s*/\s*\d+$", t) or re.match(r"^第\s*\d+\s*页", t) or re.match(r"^\d+$", t))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pptx", default=None)
    ap.add_argument("--inspect", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--min-body-pt", type=float, default=None)
    ap.add_argument("--min-title-pt", type=float, default=None)
    ap.add_argument("--aspect-tol", type=float, default=None)
    args = ap.parse_args(argv)
    if not args.pptx and not args.inspect:
        ap.error("give --pptx or --inspect")
    thresholds = dict(DEFAULTS)
    if args.config:
        thresholds.update(common.load_json(args.config))
    if args.min_body_pt is not None:
        thresholds["min_body_pt"] = args.min_body_pt
    if args.min_title_pt is not None:
        thresholds["min_title_pt"] = args.min_title_pt
    if args.aspect_tol is not None:
        thresholds["aspect_tol"] = args.aspect_tol

    if args.inspect:
        data = common.load_json(args.inspect)
    else:
        data = pptx_inspect.inspect(args.pptx)
    theme = data.get("theme") or {}
    major = theme.get("major") or {}
    minor = theme.get("minor") or {}
    slide_w_in = (data.get("slide_size") or {}).get("inches", [None, None])[0]
    slide_h_in = (data.get("slide_size") or {}).get("inches", [None, None])[1]

    errors = []
    warnings = []

    def err(code, message):
        errors.append({"code": code, "message": message})

    def warn(code, message):
        warnings.append({"code": code, "message": message})

    slides_out = []
    title_sizes, title_tops, title_lefts = [], [], []
    title_groups = {}
    footer_flags = []
    for slide in data.get("slides", []):
        idx = slide.get("index")
        srep = {"index": idx, "layout": slide.get("layout"), "title": None, "text_boxes": [], "images": [], "tables": [], "notes": bool((slide.get("notes") or {}).get("text")), "warnings": []}
        for sh in slide.get("shapes", []):
            kind = sh.get("kind")
            box = sh.get("box_in")
            if sh.get("off_slide"):
                err("off_slide_shape", f"slide {idx}: shape {sh.get('name')!r} extends outside the slide")
            if kind == "text":
                if not str(sh.get("text") or "").strip():
                    continue
                if not box:
                    warn("unknown_geometry", f"slide {idx}: text shape {sh.get('name')!r} has no geometry")
                    continue
                body = sh.get("body") or {}
                phase = _size_scale(sh)
                left_pad = _inset_pt(body, "lIns", 91440)
                top_pad = _inset_pt(body, "tIns", 45720)
                right_pad = _inset_pt(body, "rIns", 91440)
                bottom_pad = _inset_pt(body, "bIns", 45720)
                avail_w = max(1.0, box[2] * 72.0 - left_pad - right_pad)
                avail_h = max(1.0, box[3] * 72.0 - top_pad - bottom_pad)
                is_title = bool(sh.get("is_title"))
                inherited = sh.get("inherited_size_pt")
                text_all = str(sh.get("text") or "")
                theme_family = (major if is_title else minor).get("ea") or (major if is_title else minor).get("latin")
                if common.has_cjk(text_all):
                    family = (major if is_title else minor).get("ea") or theme_family
                    need_cjk = True
                else:
                    family = (major if is_title else minor).get("latin") or theme_family
                    need_cjk = False
                run_families = []
                for p in sh.get("paragraphs") or []:
                    for r in p.get("runs") or []:
                        f = r.get("font") or {}
                        if f.get("ea") or f.get("latin"):
                            run_families.append(f.get("ea") if common.has_cjk(r.get("text", "")) else f.get("latin"))
                if run_families:
                    family = run_families[0]
                font_path = common.find_font(family, need_cjk=need_cjk)
                req_h = 0.0
                line_count = 0
                sizes = []
                paras_out = []
                warned_default = False
                for p in sh.get("paragraphs") or []:
                    sizes_p = [r.get("font", {}).get("size_pt") for r in p.get("runs") or [] if r.get("font", {}).get("size_pt")]
                    if sizes_p:
                        size = max(sizes_p)
                        size_src = "run"
                    elif inherited:
                        size = float(inherited)
                        size_src = "inherited"
                    else:
                        size = float(thresholds["default_title_pt"] if is_title else thresholds["default_body_pt"])
                        size_src = "default"
                    effective = size * phase
                    lines = common.wrap_lines(p.get("text", ""), effective, avail_w, font_path)
                    line_h = effective * float(thresholds["line_height_ratio"])
                    req_h += len(lines) * line_h
                    line_count += len(lines)
                    sizes.append({"size_pt": round(effective, 2), "source": size_src})
                    paras_out.append({"text": p.get("text", "")[:80], "size_pt": round(effective, 2), "lines": len(lines)})
                    if p.get("text", "").strip() and size_src == "default" and not warned_default:
                        warn("inherited_size_unknown", f"slide {idx}: {sh.get('name')!r} has no explicit/inherited font size; used default {effective:.0f}pt for estimation")
                        warned_default = True
                ratio = req_h / avail_h if avail_h else 0.0
                min_eff = min((s["size_pt"] for s in sizes), default=None)
                auto_grow = bool(body.get("spAutoFit"))
                if ratio > float(thresholds["overflow_tol"]) and not auto_grow:
                    err("text_overflow_risk", f"slide {idx}: {sh.get('name')!r} estimated required height {req_h:.0f}pt > box {avail_h:.0f}pt (ratio {ratio:.2f})")
                caption = _is_caption(sh)
                if min_eff is not None:
                    if min_eff < float(thresholds["hard_min_pt"]):
                        err("font_too_small", f"slide {idx}: {sh.get('name')!r} effective font {min_eff:.1f}pt < {thresholds['hard_min_pt']}pt")
                    elif is_title and min_eff < float(thresholds["min_title_pt"]):
                        warn("title_font_small", f"slide {idx}: title font {min_eff:.1f}pt < {thresholds['min_title_pt']}pt")
                    elif caption and min_eff < float(thresholds["min_caption_pt"]):
                        warn("caption_font_small", f"slide {idx}: caption font {min_eff:.1f}pt < {thresholds['min_caption_pt']}pt")
                    elif not is_title and not caption and min_eff < float(thresholds["min_body_pt"]):
                        warn("body_font_small", f"slide {idx}: body font {min_eff:.1f}pt < {thresholds['min_body_pt']}pt")
                if box and slide_w_in and slide_h_in and float(thresholds["edge_margin_in"]) > 0:
                    m = float(thresholds["edge_margin_in"])
                    if box[0] < m - 0.001 or box[1] < m - 0.001 or box[0] + box[2] > slide_w_in - m + 0.001 or box[1] + box[3] > slide_h_in - m + 0.001:
                        warn("edge_margin", f"slide {idx}: {sh.get('name')!r} sits within {m}in of the slide edge")
                entry = {
                    "name": sh.get("name"),
                    "ph": sh.get("ph"),
                    "box_in": box,
                    "required_height_pt": round(req_h, 1),
                    "available_height_pt": round(avail_h, 1),
                    "overflow_ratio": round(ratio, 3),
                    "lines": line_count,
                    "min_font_pt": min_eff,
                    "font_family": family,
                    "metric_font": font_path,
                    "auto_grow": auto_grow,
                    "autofit_scale": phase,
                    "paragraphs": paras_out,
                }
                srep["text_boxes"].append(entry)
                if is_title:
                    srep["title"] = {"text": text_all[:120], "size_pt": min_eff, "top_in": box[1], "left_in": box[0], "name": sh.get("name")}
                    if min_eff:
                        title_sizes.append(min_eff)
                    title_tops.append(round(box[1], 3))
                    title_lefts.append(round(box[0], 3))
                    grp = title_groups.setdefault(str(slide.get("layout") or ""), {"sizes": [], "tops": [], "lefts": []})
                    if min_eff:
                        grp["sizes"].append(min_eff)
                    grp["tops"].append(round(box[1], 3))
                    grp["lefts"].append(round(box[0], 3))
            elif kind == "picture":
                pic = sh.get("picture") or {}
                delta = pic.get("aspect_delta")
                srep["images"].append({"name": sh.get("name"), "box_in": box, "media": pic.get("media"), "image_px": pic.get("image_px"), "aspect_delta": delta, "crop": pic.get("crop"), "vector": pic.get("vector")})
                if delta is not None and not pic.get("vector") and delta > float(thresholds["aspect_tol"]):
                    err("image_stretched", f"slide {idx}: picture {sh.get('name')!r} aspect differs by {delta:.1%} from its visible image")
            elif kind == "table":
                table = sh.get("table") or {}
                cell_sizes = []
                for row in table.get("rows") or []:
                    for cell in row.get("cells") or []:
                        if cell.get("min_size_pt"):
                            cell_sizes.append(cell["min_size_pt"])
                min_cell = min(cell_sizes) if cell_sizes else None
                rows = table.get("row_count") or len(table.get("rows") or [])
                cols = table.get("cols")
                srep["tables"].append({"name": sh.get("name"), "rows": rows, "cols": cols, "box_in": box, "min_cell_font_pt": min_cell})
                if min_cell is not None:
                    if min_cell < float(thresholds["hard_min_pt"]):
                        err("table_font_too_small", f"slide {idx}: table {sh.get('name')!r} cell font {min_cell}pt < {thresholds['hard_min_pt']}pt")
                    elif min_cell < float(thresholds["min_caption_pt"]):
                        warn("table_font_small", f"slide {idx}: table {sh.get('name')!r} cell font {min_cell}pt < {thresholds['min_caption_pt']}pt")
                if box and rows:
                    total_row_h = 0
                    for row in table.get("rows") or []:
                        try:
                            total_row_h += int(row.get("height") or 0)
                        except Exception:
                            pass
                    if total_row_h and total_row_h > box[3] * 914400 * 1.02:
                        warn("table_row_height", f"slide {idx}: table {sh.get('name')!r} declared row heights exceed its frame")
            elif kind == "chart":
                srep["tables"].append({"name": sh.get("name"), "kind": "chart"})
        # footer/page-number presence
        footer = False
        for sh in slide.get("shapes", []):
            ph = sh.get("ph") or {}
            if ph.get("type") in ("ftr", "sldNum") or _is_caption(sh) and _page_number_like(sh.get("text")):
                footer = True
                break
            if sh.get("kind") == "text" and _page_number_like(sh.get("text")):
                footer = True
                break
        srep["footer_or_page_number"] = footer
        footer_flags.append(footer)
        slides_out.append(srep)

    consistency = {
        "title_sizes": title_sizes,
        "title_top_in": title_tops,
        "title_left_in": title_lefts,
        "title_groups": title_groups,
        "footer_presence": footer_flags,
    }
    for layout_name, grp in title_groups.items():
        sizes = grp["sizes"]
        if len(sizes) >= 2 and max(sizes) - min(sizes) > float(thresholds["title_size_tol_pt"]):
            warn("title_size_inconsistent", f"layout {layout_name!r}: title font sizes vary {min(sizes)}..{max(sizes)}pt")
        tops = grp["tops"]
        if len(tops) >= 2 and max(tops) - min(tops) > float(thresholds["title_top_tol_in"]):
            warn("title_position_inconsistent", f"layout {layout_name!r}: title top varies {min(tops)}..{max(tops)}in")
        lefts = grp["lefts"]
        if len(lefts) >= 2 and max(lefts) - min(lefts) > float(thresholds["title_left_tol_in"]):
            warn("title_left_inconsistent", f"layout {layout_name!r}: title left varies {min(lefts)}..{max(lefts)}in")
    if any(footer_flags) and not all(footer_flags):
        warn("footer_inconsistent", "page numbers/footers appear on some slides only")

    report = {
        "pptx": args.pptx,
        "inspect": args.inspect,
        "thresholds": thresholds,
        "slides": slides_out,
        "consistency": consistency,
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
        "counts": {"slides": len(slides_out), "errors": len(errors), "warnings": len(warnings)},
    }
    out = Path(args.out) if args.out else (Path(args.pptx).with_suffix(".layout_lint.json") if args.pptx else Path(args.inspect).with_suffix(".layout_lint.json"))
    common.save_json(out, report)
    print(f"layout_lint: {'OK' if not errors else 'FAILED'}  slides={len(slides_out)} errors={len(errors)} warnings={len(warnings)}")
    for e in errors:
        print(f"  ERROR {e['code']}: {e['message']}")
    for w in warnings:
        print(f"  WARN  {w['code']}: {w['message']}")
    print(f"report -> {out}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
