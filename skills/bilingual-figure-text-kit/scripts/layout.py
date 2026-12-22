#!/usr/bin/env python3
"""Compute wrapping, font size and line positions for each label.

The layout is a deterministic helper. The model still decides which text is
correct and where a label may live; this script only fits that text into the
allowed box, reports conflicts and never invents text.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

DEFAULT_LINE_HEIGHT_RATIO = 1.25


def _measure_factory(font_path):
    try:
        from PIL import ImageFont  # type: ignore
    except Exception:
        ImageFont = None

    cache = {}

    def measure(text, size):
        if ImageFont is not None and font_path:
            try:
                if size not in cache:
                    cache[size] = ImageFont.truetype(str(font_path), int(size))
                font = cache[size]
                try:
                    return float(font.getlength(text))
                except Exception:
                    bbox = font.getbbox(text)
                    return float(bbox[2] - bbox[0])
            except Exception:
                pass
        return common.text_width_approx(text, size)

    return measure


def _tokens(text):
    """Split into space/CJK character/other-run tokens with break flags."""
    tokens = []
    run = ""
    for ch in text:
        if ch.isspace():
            if run:
                tokens.append((run, False))
                run = ""
            tokens.append((" ", True))
        elif common.is_cjk(ch):
            if run:
                tokens.append((run, False))
                run = ""
            tokens.append((ch, True))
        elif ch == "-":
            if run:
                tokens.append((run, False))
                run = ""
            tokens.append((ch, True))
        else:
            run += ch
    if run:
        tokens.append((run, False))
    return tokens


def wrap_line(text, max_width, size, measure):
    """Greedy wrap that keeps numeric/unit runs together when possible."""
    tokens = _tokens(text)
    lines = []
    current = ""
    hard_split = False

    def fits(cand):
        return measure(cand, size) <= max_width

    for tok, breakable in tokens:
        cand = current + tok
        if fits(cand):
            current = cand
            continue
        if tok == " ":
            # start a new line without a leading space
            if current.strip():
                lines.append(current.rstrip())
                current = ""
            continue
        if current.strip():
            lines.append(current.rstrip())
            current = ""
        if fits(tok):
            current = tok
            continue
        # a single token wider than the line: split by character as a last resort
        hard_split = True
        piece = ""
        for ch in tok:
            if piece and not fits(piece + ch):
                lines.append(piece)
                piece = ch
            else:
                piece += ch
        current = piece
    if current.strip() or not lines:
        lines.append(current.rstrip())
    return lines, hard_split


def _resolve_font(family, custom_path, case_root, need_cjk, find_cache):
    candidates = []
    if custom_path:
        p = Path(custom_path)
        if not p.is_absolute():
            p = case_root / p
        if p.is_file():
            candidates.append(str(p))
    if family:
        fam = str(family)
        if Path(fam).is_file():
            candidates.append(fam)
    key = (family, need_cjk)
    if key not in find_cache:
        find_cache[key] = common.find_font(family=family, need_cjk=need_cjk, extra_paths=candidates)
    found = find_cache[key]
    if found is None and candidates:
        return candidates[0]
    return found


def _box_valid(box):
    return (
        isinstance(box, (list, tuple))
        and len(box) == 4
        and all(isinstance(v, (int, float)) for v in box)
        and box[0] < box[2]
        and box[1] < box[3]
    )


def _overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    case_root = Path(args.case_root)
    plan = common.load_json(plan_path)
    canvas = plan.get("canvas") or {}
    global_font = plan.get("fonts") or plan.get("font") or {}
    if isinstance(global_font, str):
        global_font = {"family": global_font}

    problems = []
    warnings = []
    labels_out = []
    find_cache = {}

    def prob(code, lid, message):
        problems.append({"code": code, "label": lid, "message": message})

    def warn(code, lid, message):
        warnings.append({"code": code, "label": lid, "message": message})

    for i, label in enumerate(plan.get("labels") or []):
        if not isinstance(label, dict):
            prob("bad_label", f"labels[{i}]", "label is not an object")
            continue
        lid = label.get("id", f"labels[{i}]")
        font = {}
        font.update(global_font if isinstance(global_font, dict) else {})
        if isinstance(label.get("font"), dict):
            font.update(label["font"])
        elif isinstance(label.get("font"), str):
            font["family"] = label["font"]

        semantic = [str(x) for x in (label.get("lines") or [])]
        if not semantic:
            prob("missing_lines", lid, "label has no lines")
            continue

        bbox = label.get("bbox")
        if not _box_valid(bbox):
            prob("missing_bbox", lid, "label has no valid bbox; cannot place text precisely")
            continue
        box = [float(v) for v in bbox]
        box_w = box[2] - box[0]
        box_h = box[3] - box[1]

        need_cjk = any(common.has_cjk(line) for line in semantic)
        family = font.get("family")
        custom_path = font.get("path")
        font_path = _resolve_font(family, custom_path, case_root, need_cjk, find_cache)
        if font_path is None:
            prob("font_not_found", lid, f"no usable font found for family={family!r} need_cjk={need_cjk}")
            font_path = ""
        elif family and not common.font_matches_family(font_path, family):
            warn("font_fallback", lid, f"requested family {family!r} resolved to {Path(font_path).name}")

        measure = _measure_factory(font_path)
        ratio = float(font.get("line_height_ratio") or label.get("line_height_ratio") or DEFAULT_LINE_HEIGHT_RATIO)
        align = str(label.get("align") or label.get("h_align") or "center").lower()
        valign = str(label.get("valign") or label.get("v_align") or "middle").lower()

        explicit_size = font.get("size")
        if explicit_size:
            start = float(explicit_size)
            min_size = float(font.get("min_size") or max(6, round(start * 0.6)))
            max_size = float(font.get("max_size") or start)
        else:
            max_size = float(font.get("max_size") or 200)
            min_size = float(font.get("min_size") or 8)
            start = min(max_size, max(min_size, box_h))

        size_int_min = max(1, int(round(min_size)))
        size_int_start = max(size_int_min, int(round(start)))

        best = None
        for size in range(size_int_start, size_int_min - 1, -1):
            wrapped_all = []
            hard = False
            for line in semantic:
                wlines, hs = wrap_line(line, box_w, size, measure)
                wrapped_all.extend(wlines)
                hard = hard or hs
            line_h = size * ratio
            total_h = len(wrapped_all) * line_h
            max_w = max((measure(l, size) for l in wrapped_all), default=0.0)
            if max_w <= box_w + 0.01 and total_h <= box_h + 0.01:
                best = (size, wrapped_all, hard, total_h, max_w)
                break
        if best is None:
            size = size_int_min
            wrapped_all = []
            hard = False
            for line in semantic:
                wlines, hs = wrap_line(line, box_w, size, measure)
                wrapped_all.extend(wlines)
                hard = hard or hs
            line_h = size * ratio
            total_h = len(wrapped_all) * line_h
            max_w = max((measure(l, size) for l in wrapped_all), default=0.0)
            best = (size, wrapped_all, hard, total_h, max_w)
            prob(
                "text_does_not_fit",
                lid,
                f"text does not fit box {int(box_w)}x{int(box_h)} even at {size}px "
                f"(needs {max_w:.0f}x{total_h:.0f})",
            )
        size, wrapped_all, hard, total_h, max_w = best
        if hard:
            warn("hard_split", lid, "a single token was wider than the box and was split by characters")
        if explicit_size and size < int(round(float(explicit_size))):
            warn("font_shrunk", lid, f"font shrunk from {int(round(float(explicit_size)))} to {size}px to fit")

        line_h = size * ratio
        if valign == "top":
            top = box[1]
        elif valign == "bottom":
            top = box[3] - total_h
        else:
            top = box[1] + (box_h - total_h) / 2.0

        lines_out = []
        for idx, line in enumerate(wrapped_all):
            w = measure(line, size)
            if align == "left":
                x = box[0]
            elif align == "right":
                x = box[2] - w
            else:
                x = box[0] + (box_w - w) / 2.0
            y = top + idx * line_h
            lines_out.append(
                {
                    "text": line,
                    "x": round(x, 2),
                    "y": round(y, 2),
                    "width": round(w, 2),
                }
            )

        labels_out.append(
            {
                "id": lid,
                "label_index": i,
                "bbox": [round(v, 2) for v in box],
                "font_path": font_path,
                "font_family_requested": family,
                "font_size": size,
                "line_height": round(line_h, 2),
                "line_height_ratio": ratio,
                "align": align,
                "valign": valign,
                "lines": lines_out,
                "semantic_line_count": len(semantic),
                "wrapped_line_count": len(wrapped_all),
                "fit": "text_does_not_fit" not in [p["code"] for p in problems if p["label"] == lid],
                "rotation": float(label.get("rotation") or 0),
                "color": label.get("color") or font.get("color") or "#000000",
                "erase": label.get("erase") or font.get("erase") or {"mode": "fill"},
            }
        )

    # overlaps
    label_label = []
    for i in range(len(labels_out)):
        for j in range(i + 1, len(labels_out)):
            a = labels_out[i]["bbox"]
            b = labels_out[j]["bbox"]
            if _overlap(a, b):
                label_label.append({"a": labels_out[i]["id"], "b": labels_out[j]["id"]})
    for item in label_label:
        prob("label_overlap", f"{item['a']}|{item['b']}", "label boxes overlap")

    label_protected = []
    for region in plan.get("protected_regions") or []:
        if not isinstance(region, dict) or not _box_valid(region.get("bbox")):
            continue
        rb = [float(v) for v in region["bbox"]]
        for item in labels_out:
            if _overlap(rb, item["bbox"]):
                label_protected.append({"label": item["id"], "region": region.get("id") or region.get("name") or "protected"})
                prob(
                    "label_overlaps_protected",
                    item["id"],
                    f"label box overlaps protected region {region.get('id') or region.get('name') or 'protected'}",
                )

    layout = {
        "case_id": plan.get("case_id"),
        "target_language": plan.get("target_language"),
        "canvas": canvas,
        "labels": labels_out,
        "overlaps": {"label_label": label_label, "label_protected": label_protected},
        "problems": problems,
        "warnings": warnings,
        "counts": {"labels": len(labels_out), "problems": len(problems), "warnings": len(warnings)},
    }
    out = Path(args.out) if args.out else plan_path.parent / "layout.json"
    common.save_json(out, layout)

    status = "OK" if not problems else "FAILED"
    print(f"layout: {status}  labels={len(labels_out)} problems={len(problems)} warnings={len(warnings)}")
    for p in problems:
        print(f"  PROBLEM {p['code']} [{p['label']}]: {p['message']}")
    for w in warnings:
        print(f"  WARN    {w['code']} [{w['label']}]: {w['message']}")
    print(f"layout -> {out}")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
