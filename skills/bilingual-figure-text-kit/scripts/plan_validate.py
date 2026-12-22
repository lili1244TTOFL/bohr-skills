#!/usr/bin/env python3
"""Validate a correction plan against the case contract and text provenance."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import textrules  # noqa: E402


def _is_box(value):
    return (
        isinstance(value, (list, tuple))
        and len(value) == 4
        and all(isinstance(v, (int, float)) for v in value)
        and value[0] < value[2]
        and value[1] < value[3]
    )


def _safe_relative(path_text):
    if not path_text or not isinstance(path_text, str):
        return False
    p = Path(path_text)
    if p.is_absolute():
        return False
    return ".." not in p.parts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    case_root = Path(args.case_root)
    case_path = Path(args.case) if args.case else case_root / "case.json"
    plan = common.load_json(plan_path)
    case_obj = common.load_json(case_path)

    errors = []
    warnings = []

    def err(code, message):
        errors.append({"code": code, "message": message})

    def warn(code, message):
        warnings.append({"code": code, "message": message})

    case_id = case_obj.get("case_id")
    if plan.get("case_id") != case_id:
        err("case_id_mismatch", f"plan.case_id={plan.get('case_id')!r} != case.json case_id={case_id!r}")

    target_code, lang_problems = textrules.resolve_language_target(plan, case_obj)
    for p in lang_problems:
        err(p["code"], p["message"])

    source_image = plan.get("source_image")
    if not source_image:
        err("missing_source_image", "plan.source_image is required")
    elif not _safe_relative(source_image):
        err("unsafe_source_image", f"source_image must be a relative path inside the case root: {source_image!r}")
    elif not (case_root / source_image).is_file():
        err("source_image_missing", f"source_image not found under case root: {source_image}")

    output_image = plan.get("output_image")
    if not output_image:
        err("missing_output_image", "plan.output_image is required (path relative to the output directory)")
    elif not _safe_relative(output_image):
        err("unsafe_output_image", f"output_image must be a relative path without '..': {output_image!r}")

    lc_name = plan.get("label_check_name")
    if lc_name and not _safe_relative(lc_name):
        err("unsafe_label_check_name", f"label_check_name must be a relative path without '..': {lc_name!r}")

    canvas = plan.get("canvas")
    if canvas is not None:
        if not (isinstance(canvas, dict) and isinstance(canvas.get("width"), (int, float)) and isinstance(canvas.get("height"), (int, float))):
            err("bad_canvas", "plan.canvas must be {width, height}")
            canvas = None
        elif canvas["width"] <= 0 or canvas["height"] <= 0:
            err("bad_canvas", "plan.canvas width/height must be positive")

    labels = plan.get("labels")
    if not isinstance(labels, list) or not labels:
        err("missing_labels", "plan.labels must be a non-empty list")
        labels = []

    seen_ids = set()
    for i, label in enumerate(labels):
        if not isinstance(label, dict):
            err("bad_label", f"labels[{i}] is not an object")
            continue
        lid = label.get("id")
        if lid in seen_ids:
            err("duplicate_label_id", f"duplicate label id: {lid}")
        seen_ids.add(lid)
        for p in textrules.label_text_problems(label, case_obj, target_code, case_root=case_root):
            msg = f"labels[{i}] ({lid}): {p['message']}"
            if p["code"] in ("missing_label_id",):
                err(p["code"], msg)
            else:
                err(p["code"], msg)

        bbox = label.get("bbox")
        if bbox is not None:
            if not _is_box(bbox):
                err("bad_bbox", f"labels[{i}] ({lid}): bbox must be [x0, y0, x1, y1] with x0<x1, y0<y1")
            elif canvas is not None:
                if bbox[0] < 0 or bbox[1] < 0 or bbox[2] > canvas["width"] or bbox[3] > canvas["height"]:
                    err("bbox_out_of_canvas", f"labels[{i}] ({lid}): bbox {bbox} exceeds canvas {canvas['width']}x{canvas['height']}")
                else:
                    canvas_area = canvas["width"] * canvas["height"]
                    box_area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                    if box_area >= canvas_area:
                        err("bbox_covers_canvas", f"labels[{i}] ({lid}): bbox covers the whole canvas; that would destroy non-target graphics")
                    elif box_area >= 0.8 * canvas_area:
                        warn("bbox_large", f"labels[{i}] ({lid}): bbox covers {box_area / canvas_area:.0%} of the canvas; check it only contains the label")
        else:
            err("missing_bbox", f"labels[{i}] ({lid}): no bbox; without it the old text cannot be erased without risking non-target pixels")

        font = label.get("font") or {}
        if font and not isinstance(font, dict):
            err("bad_font", f"labels[{i}] ({lid}): font must be an object")
        elif font:
            for key in ("size", "min_size", "max_size"):
                if key in font and (not isinstance(font[key], (int, float)) or font[key] <= 0):
                    err("bad_font_size", f"labels[{i}] ({lid}): font.{key} must be a positive number")

    protected = plan.get("protected_regions") or []
    for j, region in enumerate(protected):
        if not isinstance(region, dict) or not _is_box(region.get("bbox")):
            err("bad_protected_region", f"protected_regions[{j}] must carry a valid bbox")
        elif canvas is not None:
            b = region["bbox"]
            if b[0] < 0 or b[1] < 0 or b[2] > canvas["width"] or b[3] > canvas["height"]:
                err("protected_out_of_canvas", f"protected_regions[{j}] bbox {b} exceeds canvas")

    report = {
        "plan": str(plan_path),
        "case_root": str(case_root),
        "case_id": case_id,
        "target_language": target_code,
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
        "counts": {"labels": len(labels), "errors": len(errors), "warnings": len(warnings)},
    }
    out = Path(args.report) if args.report else plan_path.parent / "plan_validation.json"
    common.save_json(out, report)

    status = "OK" if not errors else "FAILED"
    print(f"plan_validation: {status}  labels={len(labels)} errors={len(errors)} warnings={len(warnings)}")
    for e in errors:
        print(f"  ERROR {e['code']}: {e['message']}")
    for w in warnings:
        print(f"  WARN  {w['code']}: {w['message']}")
    print(f"report -> {out}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
