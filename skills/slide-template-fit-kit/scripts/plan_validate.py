#!/usr/bin/env python3
"""Validate a build/migrate plan against the case, template and source deck."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import pptx_inspect  # noqa: E402


def _safe_relative(text):
    if not text or not isinstance(text, str):
        return False
    p = Path(text)
    if p.is_absolute():
        return False
    return ".." not in p.parts


def _find_numeric_hint(node, tokens, path=""):
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            key = str(k).lower()
            cur = f"{path}/{k}"
            if any(t in key for t in tokens) and isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append({"path": cur, "value": v})
            out.extend(_find_numeric_hint(v, tokens, cur))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out.extend(_find_numeric_hint(v, tokens, f"{path}/{i}"))
    return out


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
    case_obj = common.load_json(case_path) if case_path.is_file() else {}
    errors = []
    warnings = []

    def err(code, message):
        errors.append({"code": code, "message": message})

    def warn(code, message):
        warnings.append({"code": code, "message": message})

    case_id = case_obj.get("case_id")
    if case_id and plan.get("case_id") != case_id:
        err("case_id_mismatch", f"plan.case_id={plan.get('case_id')!r} != case.json {case_id!r}")

    mode = str(plan.get("mode") or "").lower()
    if mode not in ("build", "migrate", "edit"):
        err("bad_mode", "plan.mode must be build, migrate or edit")
    output = plan.get("output")
    if not output:
        err("missing_output", "plan.output is required (.pptx path relative to output dir)")
    elif not _safe_relative(output):
        err("unsafe_output", f"output must be relative without '..': {output!r}")
    elif not str(output).lower().endswith(".pptx"):
        err("output_not_pptx", "plan.output must end with .pptx")

    layout_names = set()
    layout_placeholders = {}
    template_slides = 0
    if mode in ("build", "migrate"):
        template = plan.get("template")
        if not template:
            err("missing_template", "plan.template is required for build/migrate")
        elif not _safe_relative(template):
            err("unsafe_template", f"template must be relative: {template!r}")
        elif not (case_root / template).is_file():
            err("template_missing", f"template not found: {template}")
        else:
            try:
                tinfo = pptx_inspect.inspect(case_root / template)
                template_slides = tinfo["slide_count"]
                for m in tinfo["masters"]:
                    for l in m["layouts"]:
                        layout_names.add(l["name"])
                        layout_placeholders[l["name"]] = {str(k): v for k, v in (l.get("placeholders") or {}).items()}
            except Exception as exc:
                err("template_unreadable", f"could not inspect template: {exc}")

    source_slides = 0
    if mode in ("migrate", "edit"):
        source_deck = plan.get("source_deck")
        if not source_deck:
            err("missing_source_deck", "plan.source_deck is required for migrate/edit")
        elif not _safe_relative(source_deck):
            err("unsafe_source_deck", f"source_deck must be relative: {source_deck!r}")
        elif not (case_root / source_deck).is_file():
            err("source_deck_missing", f"source deck not found: {source_deck}")
        else:
            try:
                sinfo = pptx_inspect.inspect(case_root / source_deck)
                source_slides = sinfo["slide_count"]
            except Exception as exc:
                err("source_unreadable", f"could not inspect source deck: {exc}")

    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        err("missing_slides", "plan.slides must be a non-empty list")
        slides = []

    constraints = plan.get("case_constraints") or {}
    wanted = constraints.get("slide_count")
    if wanted is None:
        hints = _find_numeric_hint(case_obj, ["slide_count", "slides_count", "num_slides", "max_slides", "页数", "页"])
        wanted = hints[0]["value"] if hints else None
    if wanted is not None and int(wanted) != len(slides):
        err("slide_count_mismatch", f"planned slides={len(slides)} but case requires {wanted}")
    if mode == "migrate" and slides and source_slides and all(s.get("source") is None for s in slides):
        warn("no_source_mapping", "migrate plan has no source slide indices; every slide would be newly created")

    seen_sources = {}
    for i, spec in enumerate(slides):
        if not isinstance(spec, dict):
            err("bad_slide", f"slides[{i}] must be an object")
            continue
        if mode in ("build", "migrate"):
            layout = spec.get("layout")
            if not layout:
                err("missing_layout", f"slides[{i}]: layout is required")
            elif layout not in layout_names:
                err("layout_not_found", f"slides[{i}]: layout {layout!r} is not in the template layouts")
        if mode == "migrate" and source_slides:
            src = spec.get("source")
            if src is None and not spec.get("title") and not spec.get("body") and not spec.get("placeholders") and not spec.get("images") and not spec.get("tables"):
                err("empty_slide", f"slides[{i}]: no source index and no content given")
            elif src is not None:
                try:
                    src_i = int(src)
                except Exception:
                    err("bad_source_index", f"slides[{i}]: source must be an integer")
                    src_i = None
                if src_i is not None:
                    if not (1 <= src_i <= source_slides):
                        err("source_out_of_range", f"slides[{i}]: source {src_i} outside 1..{source_slides}")
                    if src_i in seen_sources:
                        warn("duplicate_source", f"slides[{i}]: source slide {src_i} used again (also slide {seen_sources[src_i]})")
                    seen_sources[src_i] = i
        if mode == "build":
            has_content = bool(spec.get("title") or spec.get("body") or spec.get("placeholders") or spec.get("images") or spec.get("tables"))
            if not has_content:
                warn("empty_slide", f"slides[{i}]: no title/body/placeholders/images/tables")

        layout_name = spec.get("layout")
        allowed_ph = layout_placeholders.get(layout_name, {})
        for key in (spec.get("placeholders") or {}).keys():
            if allowed_ph and str(key) not in allowed_ph:
                err("placeholder_not_in_layout", f"slides[{i}]: placeholder idx {key} not in layout {layout_name!r}")
        for j, img in enumerate(spec.get("images") or []):
            path = img.get("path")
            if not path:
                err("image_path_missing", f"slides[{i}].images[{j}]: path required")
            elif not _safe_relative(path):
                err("unsafe_image_path", f"slides[{i}].images[{j}]: path must be relative: {path!r}")
            elif not (case_root / path).is_file():
                err("image_missing", f"slides[{i}].images[{j}]: not found: {path}")
            if img.get("placeholder") is not None and allowed_ph and str(img["placeholder"]) not in allowed_ph:
                err("image_placeholder_not_in_layout", f"slides[{i}].images[{j}]: placeholder {img['placeholder']} not in layout {layout_name!r}")
            if img.get("fit") not in (None, "contain", "cover"):
                err("bad_fit", f"slides[{i}].images[{j}]: fit must be contain or cover")
        for j, tbl in enumerate(spec.get("tables") or []):
            rows = tbl.get("rows") or []
            if not rows or not isinstance(rows, list):
                err("bad_table", f"slides[{i}].tables[{j}]: rows must be a non-empty list of lists")
            if tbl.get("placeholder") is not None and allowed_ph and str(tbl["placeholder"]) not in allowed_ph:
                err("table_placeholder_not_in_layout", f"slides[{i}].tables[{j}]: placeholder {tbl['placeholder']} not in layout {layout_name!r}")

        if constraints.get("require_notes") and not spec.get("notes"):
            if not (mode == "migrate" and spec.get("source") is not None):
                err("missing_notes", f"slides[{i}]: case requires speaker notes")

    report = {
        "plan": str(plan_path),
        "case_root": str(case_root),
        "mode": mode,
        "case_id": case_id,
        "template_slides": template_slides,
        "source_slides": source_slides,
        "layouts_available": sorted(layout_names),
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
        "counts": {"slides": len(slides), "errors": len(errors), "warnings": len(warnings)},
    }
    out = Path(args.report) if args.report else plan_path.parent / "plan_validation.json"
    common.save_json(out, report)
    print(f"plan_validation: {'OK' if not errors else 'FAILED'}  mode={mode} slides={len(slides)} errors={len(errors)} warnings={len(warnings)}")
    for e in errors:
        print(f"  ERROR {e['code']}: {e['message']}")
    for w in warnings:
        print(f"  WARN  {w['code']}: {w['message']}")
    print(f"report -> {out}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
