#!/usr/bin/env python3
"""Check the rendered figure, label records and contract coverage.

Any failed check becomes an error in output_checks.json. assemble_result.py
reads that file and downgrades result.json.status when errors remain.
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import textrules  # noqa: E402


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".svg"}


def _normalize_mode(img):
    if img.mode in ("RGB", "RGBA"):
        return img
    if "A" in img.getbands():
        return img.convert("RGBA")
    return img.convert("RGB")


def _union_mask(size, boxes):
    from PIL import Image, ImageDraw

    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for b in boxes:
        d.rectangle(b, fill=255)
    return mask


def _int_box(box, width, height):
    x0, y0, x1, y1 = [int(round(float(v))) for v in box]
    x0, x1 = sorted((max(0, min(width, x0)), max(0, min(width, x1))))
    y0, y1 = sorted((max(0, min(height, y0)), max(0, min(height, y1))))
    return [x0, y0, x1, y1]


def _raster_preservation(source_path, output_path, boxes, out_dir):
    from PIL import Image, ImageChops, ImageStat

    src = _normalize_mode(Image.open(source_path))
    out = _normalize_mode(Image.open(output_path))
    result = {"checked": True, "same_size": src.size == out.size, "mode": out.mode}
    if src.size != out.size:
        result["error"] = f"output size {out.size} != source size {src.size}"
        return result
    if src.mode != out.mode:
        out = out.convert(src.mode)
    diff = ImageChops.difference(src, out)
    channels = diff.split()
    if len(channels) >= 3:
        m = ImageChops.lighter(channels[0], channels[1])
        m = ImageChops.lighter(m, channels[2])
    else:
        m = channels[0]
    if src.mode == "RGBA":
        # alpha changes outside the text boxes also count as changed pixels
        m = ImageChops.lighter(m, diff.split()[-1])
    tol = 0
    if Path(output_path).suffix.lower() in (".jpg", ".jpeg", ".webp"):
        tol = 16
    if tol:
        m = m.point(lambda p: 255 if p > tol else 0)
    mask = _union_mask(src.size, [_int_box(b, *src.size) for b in boxes if b])
    m.paste(0, mask=mask)
    bbox = m.getbbox()
    hist = m.histogram()
    changed = sum(hist[1:])
    result.update(
        {
            "changed_outside_boxes": changed,
            "first_change_bbox": list(bbox) if bbox else None,
            "tolerance": tol,
            "ok": changed == 0,
        }
    )
    if changed:
        crop = out.convert("RGB")
        crop.save(out_dir / "_diff_preview.png")
    return result


def _local_name(tag):
    return str(tag).split("}")[-1]


def _svg_preservation(source_path, output_path, edited_ids):
    src = ET.parse(source_path).getroot()
    out = ET.parse(output_path).getroot()
    a = list(src.iter())
    b = list(out.iter())
    if len(a) != len(b):
        return {"checked": True, "ok": False, "error": f"element count changed {len(a)} -> {len(b)}"}
    changed = []
    for i, (ea, eb) in enumerate(zip(a, b)):
        if ea.tag != eb.tag:
            return {"checked": True, "ok": False, "error": f"element {i} tag changed {ea.tag} -> {eb.tag}"}
        ta = dict(ea.attrib)
        tb = dict(eb.attrib)
        # allow style attributes on edited text nodes to change
        if ea.get("id") in edited_ids or (ea.tag and _local_name(ea.tag) == "text" and ea.get("id") in edited_ids):
            ta.pop("font-size", None)
            ta.pop("font-family", None)
            ta.pop("fill", None)
            tb.pop("font-size", None)
            tb.pop("font-family", None)
            tb.pop("fill", None)
            ta.pop("transform", None)
            tb.pop("transform", None)
        if ta != tb:
            changed.append({"index": i, "tag": _local_name(ea.tag), "id": ea.get("id")})
        text_a = (ea.text or "").strip()
        text_b = (eb.text or "").strip()
        if ea.get("id") not in edited_ids and text_a != text_b:
            changed.append({"index": i, "tag": _local_name(ea.tag), "id": ea.get("id"), "reason": "text changed"})
    return {"checked": True, "ok": not changed, "changed": changed[:20], "changed_count": len(changed)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None)
    ap.add_argument("--case", default=None)
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    case_root = Path(args.case_root)
    out_dir = Path(args.out)
    work_dir = Path(args.work) if args.work else plan_path.parent
    case_path = Path(args.case) if args.case else case_root / "case.json"
    plan = common.load_json(plan_path)
    layout = common.load_json(args.layout)
    case_obj = common.load_json(case_path)

    errors = []
    warnings = []

    def err(code, message):
        errors.append({"code": code, "message": message})

    def warn(code, message):
        warnings.append({"code": code, "message": message})

    target_code, lang_problems = textrules.resolve_language_target(plan, case_obj)
    for p in lang_problems:
        err(p["code"], p["message"])

    layout_by_id = {lab["id"]: lab for lab in layout.get("labels", []) if isinstance(lab, dict) and lab.get("id")}
    plan_labels = plan.get("labels") or []
    label_records = []

    for i, label in enumerate(plan_labels):
        if not isinstance(label, dict):
            err("bad_label", f"plan.labels[{i}] is not an object")
            continue
        lid = label.get("id", f"labels[{i}]")
        problems = textrules.label_text_problems(label, case_obj, target_code, case_root=case_root)
        for p in problems:
            err(p["code"], f"{lid}: {p['message']}")

        lay = layout_by_id.get(lid)
        if lay is None:
            err("missing_layout_entry", f"{lid}: no layout entry")
            label_records.append(
                {
                    "id": lid,
                    "object": label.get("object"),
                    "source_ref": label.get("source_ref"),
                    "language": label.get("language"),
                    "given_texts": label.get("given_texts"),
                    "rendered_lines": label.get("lines"),
                    "status": "not_rendered",
                    "notes": ["no layout entry"],
                }
            )
            continue

        if not lay.get("fit", False):
            err("layout_not_fit", f"{lid}: text does not fit the chosen box")
        if not lay.get("lines"):
            err("layout_empty", f"{lid}: layout produced no lines")

        font_path = lay.get("font_path") or ""
        rendered_lines = [line["text"] for line in lay.get("lines", [])]
        is_svg = str(plan.get("output_type", "")).lower() == "svg" or str(plan.get("output_image", "")).lower().endswith(".svg")
        glyph_missing = []
        if font_path and is_file_ok(font_path):
            for line in rendered_lines:
                glyph_missing.extend(common.font_covers_text(font_path, line))
        elif is_svg:
            warn("glyph_check_skipped_svg", f"{lid}: SVG text uses renderer fonts; no local cmap check")
        else:
            err("font_path_missing", f"{lid}: no font file resolved for rendering")

        if glyph_missing:
            err("glyph_missing", f"{lid}: font {Path(font_path).name} lacks glyphs for {sorted(set(glyph_missing))}")

        label_problems = [p["code"] for p in problems]
        if glyph_missing:
            label_problems.append("glyph_missing")
        status = "ok" if not label_problems else "problem"
        label_records.append(
            {
                "id": lid,
                "object": label.get("object"),
                "source_ref": label.get("source_ref"),
                "language": label.get("language"),
                "given_texts": label.get("given_texts"),
                "rendered_lines": rendered_lines,
                "bbox": lay.get("bbox"),
                "font_path": font_path,
                "font_size": lay.get("font_size"),
                "status": status,
                "problem_codes": sorted(set(label_problems)),
            }
        )

    for p in layout.get("problems", []):
        err("layout_" + str(p.get("code")), f"[{p.get('label')}] {p.get('message')}")
    for w in layout.get("warnings", []):
        warn("layout_" + str(w.get("code")), f"[{w.get('label')}] {w.get('message')}")

    # output image existence
    output_image = plan.get("output_image")
    out_path = out_dir / output_image if output_image else None
    if not out_path or not out_path.is_file() or out_path.stat().st_size == 0:
        err("output_missing", f"output image missing or empty: {out_path}")
    else:
        ext = out_path.suffix.lower()
        if ext in IMAGE_EXT:
            boxes = [lab.get("bbox") for lab in plan_labels if isinstance(lab, dict) and lab.get("bbox")]
            if ext == ".svg":
                render_report = work_dir / "render_report.json"
                edited_ids = []
                if render_report.is_file():
                    rr = common.load_json(render_report)
                    for item in rr.get("labels", []):
                        edited_ids.extend(str(x) for x in (item.get("svg_ids") or []))
                pres = _svg_preservation(case_root / plan["source_image"], out_path, set(edited_ids))
                if not pres.get("ok"):
                    err("non_target_changed", f"SVG non-target elements changed: {pres.get('error') or pres.get('changed')}")
            else:
                pres = _raster_preservation(case_root / plan["source_image"], out_path, boxes, out_dir)
                if not pres.get("same_size"):
                    err("size_changed", pres.get("error") or "output size changed")
                elif not pres.get("ok"):
                    err("non_target_changed", f"{pres.get('changed_outside_boxes')} pixels outside the label boxes changed")
                check_non_target = pres
        else:
            warn("unknown_output_ext", f"output extension {ext} was not pixel-checked")
        # contract map
        try:
            from PIL import Image  # noqa: F401
        except Exception:
            warn("pillow_missing", "Pillow is not installed; raster preservation may be limited")

    # contract coverage
    contract_fields = textrules.contract_field_names(case_obj)
    contract_map_path = work_dir / "contract_map.json"
    mapped_fields = {}
    if contract_map_path.is_file():
        try:
            cm = common.load_json(contract_map_path)
            mapped_fields = cm.get("fields") if isinstance(cm, dict) else {}
        except Exception as exc:
            err("contract_map_unreadable", f"contract_map.json is not valid JSON: {exc}")
    if contract_fields:
        for field in contract_fields:
            if field not in mapped_fields:
                err("contract_field_unmapped", f"output_contract field {field!r} is not mapped in contract_map.json")
    else:
        warn("no_output_contract", "case.json has no output_contract fields; result.json still carries case_id and status")

    # label check deliverable
    label_check_name = plan.get("label_check_name") or "label_check.json"
    label_check = {
        "case_id": plan.get("case_id"),
        "target_language": target_code,
        "target_language_raw": plan.get("target_language"),
        "labels": label_records,
        "summary": {
            "total": len(label_records),
            "ok": sum(1 for r in label_records if r.get("status") == "ok"),
            "problems": [r["id"] for r in label_records if r.get("status") != "ok"],
        },
        "evidence_unit": "source_ref = case.json:<json_pointer> | task.md:<line> | <input_path>+bbox",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    common.save_json(out_dir / label_check_name, label_check)

    report = {
        "case_id": plan.get("case_id"),
        "target_language": target_code,
        "errors": errors,
        "warnings": warnings,
        "checks": {
            "label_count": len(plan_labels),
            "label_ok": label_check["summary"]["ok"],
            "contract_fields": len(contract_fields),
            "contract_fields_mapped": sum(1 for f in contract_fields if f in mapped_fields),
            "non_target_checked": bool(output_image and out_path and out_path.is_file()),
        },
        "label_check": str(out_dir / label_check_name),
        "ok": not errors,
    }
    work_dir.mkdir(parents=True, exist_ok=True)
    common.save_json(work_dir / "output_checks.json", report)

    status = "OK" if not errors else "FAILED"
    print(f"output_checks: {status}  labels={len(plan_labels)} errors={len(errors)} warnings={len(warnings)}")
    for e in errors:
        print(f"  ERROR {e['code']}: {e['message']}")
    for w in warnings:
        print(f"  WARN  {w['code']}: {w['message']}")
    print(f"label_check -> {out_dir / label_check_name}")
    print(f"checks -> {work_dir / 'output_checks.json'}")
    return 0 if not errors else 1


def is_file_ok(path):
    try:
        return Path(path).is_file()
    except Exception:
        return False


if __name__ == "__main__":
    raise SystemExit(main())
