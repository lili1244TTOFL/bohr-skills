#!/usr/bin/env python3
"""Validate a series-figure plan, style profile, and asset map.

This script checks structure and references. It does not decide whether a
scientific choice is correct; that is the executing model's job.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import sys
sys.dont_write_bytecode = True

from common import ensure_dir, load_json, resolve, save_json
from style_tools import load_style, validate_style

ALLOWED_MODES = {"normalize", "compose", "image_assisted"}
ALLOWED_ELEMENT_TYPES = {
    "rect",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "path",
    "text",
    "image",
    "group",
    "node",
    "edge",
    "arrow",
    "axis",
    "panel",
    "legend_item",
}


def norm_texts(value: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                out.append({"text": item})
            elif isinstance(item, dict):
                out.append(item)
    return out


def norm_counts(value: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, (int, float)):
                out.append({"key": str(k), "expected": int(v)})
            elif isinstance(v, dict):
                item = dict(v)
                item.setdefault("key", str(k))
                out.append(item)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                out.append(item)
    return out


def require_number(item: Dict[str, Any], key: str, errors: List[str], where: str) -> None:
    if key not in item:
        errors.append(f"{where}: missing numeric field {key}")
        return
    try:
        float(item[key])
    except Exception:
        errors.append(f"{where}: field {key} must be numeric")


def validate_elements(elements: Any, style: Dict[str, Any], asset_ids: set, errors: List[str], warnings: List[str], where: str) -> None:
    if not isinstance(elements, list):
        errors.append(f"{where}: elements must be a list")
        return
    classes = style.get("classes", {}) if isinstance(style.get("classes"), dict) else {}
    for i, el in enumerate(elements):
        w = f"{where}[{i}]"
        if not isinstance(el, dict):
            errors.append(f"{w}: element must be an object")
            continue
        typ = el.get("type")
        if typ not in ALLOWED_ELEMENT_TYPES:
            errors.append(f"{w}: unknown type {typ!r}")
            continue
        cls = el.get("class")
        if cls and cls not in classes:
            warnings.append(f"{w}: class {cls!r} is not defined in style.classes")
        aid = el.get("asset_id")
        if aid and aid not in asset_ids:
            errors.append(f"{w}: asset_id {aid!r} not found in asset map")
        if typ in ("rect", "panel"):
            for k in ("x", "y", "width", "height"):
                require_number(el, k, errors, w)
        elif typ == "circle":
            for k in ("cx", "cy", "r"):
                require_number(el, k, errors, w)
        elif typ == "ellipse":
            for k in ("cx", "cy", "rx", "ry"):
                require_number(el, k, errors, w)
        elif typ in ("line", "arrow", "edge"):
            for k in ("x1", "y1", "x2", "y2"):
                require_number(el, k, errors, w)
        elif typ in ("polyline", "polygon"):
            if "points" not in el:
                errors.append(f"{w}: missing points")
        elif typ == "path":
            if not el.get("d"):
                errors.append(f"{w}: missing d")
        elif typ == "text":
            if "text" not in el and "lines" not in el:
                errors.append(f"{w}: text element needs text or lines")
            require_number(el, "x", errors, w)
            require_number(el, "y", errors, w)
        elif typ == "image":
            if not el.get("asset_id") and not el.get("href"):
                errors.append(f"{w}: image needs asset_id or href")
            for k in ("x", "y", "width", "height"):
                require_number(el, k, errors, w)
        elif typ == "group":
            if "children" not in el:
                errors.append(f"{w}: group needs children")
            else:
                validate_elements(el.get("children"), style, asset_ids, errors, warnings, w + ".children")
        elif typ == "node":
            if "x" not in el or "y" not in el:
                errors.append(f"{w}: node needs x and y")
            if not el.get("label") and not el.get("text"):
                warnings.append(f"{w}: node has no label text")
        elif typ == "axis":
            require_number(el, "x", errors, w)
            require_number(el, "y", errors, w)
            require_number(el, "length", errors, w)
        elif typ == "legend_item":
            require_number(el, "x", errors, w)
            require_number(el, "y", errors, w)
            require_number(el, "width", errors, w)
            require_number(el, "height", errors, w)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default="/app/work/plan.json")
    ap.add_argument("--case-root", default="/input")
    ap.add_argument("--style", default=None)
    ap.add_argument("--asset-map", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    plan_dir = plan_path.parent
    case_root = Path(args.case_root).resolve()
    errors: List[str] = []
    warnings: List[str] = []

    if not plan_path.exists():
        print(f"ERROR: plan not found: {plan_path}")
        return 1
    plan = load_json(plan_path)
    if not isinstance(plan, dict):
        print("ERROR: plan must be a JSON object")
        return 1

    style_path = Path(args.style).resolve() if args.style else resolve(plan_dir, plan.get("style_path") or "style.json")
    asset_map_path = Path(args.asset_map).resolve() if args.asset_map else resolve(plan_dir, plan.get("asset_map_path") or "asset_map.json")

    style_errors: List[str] = []
    style_warnings: List[str] = []
    if not style_path.exists():
        errors.append(f"style file not found: {style_path}")
        style = load_style(None)
    else:
        try:
            style = load_style(str(style_path))
            style_errors, style_warnings = validate_style(style)
        except Exception as e:
            errors.append(f"style file unreadable: {e}")
            style = load_style(None)
    errors.extend(style_errors)
    warnings.extend(style_warnings)

    asset_map: Dict[str, Any] = {"assets": []}
    if not asset_map_path.exists():
        errors.append(f"asset map not found: {asset_map_path}")
    else:
        try:
            asset_map = load_json(asset_map_path)
            if not isinstance(asset_map, dict):
                errors.append("asset map must be a JSON object")
                asset_map = {"assets": []}
        except Exception as e:
            errors.append(f"asset map unreadable: {e}")
    assets = asset_map.get("assets", []) if isinstance(asset_map, dict) else []
    asset_ids: set = set()
    if not isinstance(assets, list):
        errors.append("asset map.assets must be a list")
        assets = []
    for i, a in enumerate(assets):
        w = f"asset_map.assets[{i}]"
        if not isinstance(a, dict):
            errors.append(f"{w}: asset must be an object")
            continue
        aid = a.get("id")
        if not aid:
            errors.append(f"{w}: missing id")
            continue
        if aid in asset_ids:
            errors.append(f"{w}: duplicate asset id {aid!r}")
        asset_ids.add(aid)
        src = a.get("source")
        if not src:
            errors.append(f"{w}: missing source")
        else:
            p = resolve(case_root, src)
            if not p.exists():
                errors.append(f"{w}: source not found: {src}")
        if a.get("kind") not in ("svg", "raster", "image", "generated"):
            warnings.append(f"{w}: kind should be svg, raster, image, or generated")
        if not a.get("semantic") and not a.get("name"):
            warnings.append(f"{w}: asset has no semantic name")
        used = a.get("used_in")
        if used is not None and not isinstance(used, list):
            errors.append(f"{w}: used_in must be a list")
        for j, u in enumerate(used or []):
            if not isinstance(u, dict):
                errors.append(f"{w}.used_in[{j}]: must be an object")
                continue
            if "figure" not in u:
                errors.append(f"{w}.used_in[{j}]: missing figure")
            if "count" in u:
                try:
                    if int(u["count"]) < 0:
                        raise ValueError
                except Exception:
                    errors.append(f"{w}.used_in[{j}]: count must be a non-negative integer")

    figures = plan.get("figures")
    if not isinstance(figures, list) or not figures:
        errors.append("plan.figures must be a non-empty list")
        figures = []

    used_assets: set = set()
    seen_ids: set = set()
    seen_svg: set = set()
    for i, fig in enumerate(figures):
        w = f"figures[{i}]"
        if not isinstance(fig, dict):
            errors.append(f"{w}: must be an object")
            continue
        fid = fig.get("id")
        if not fid:
            errors.append(f"{w}: missing id")
        elif fid in seen_ids:
            errors.append(f"{w}: duplicate id {fid!r}")
        else:
            seen_ids.add(fid)
        mode = fig.get("mode")
        if mode not in ALLOWED_MODES:
            errors.append(f"{w}: mode must be one of {sorted(ALLOWED_MODES)}")
        if mode == "normalize":
            src = fig.get("source")
            if not src:
                errors.append(f"{w}: normalize mode needs source")
            else:
                p = resolve(case_root, src)
                if not p.exists():
                    errors.append(f"{w}: source not found: {src}")
        out_svg = fig.get("output_svg")
        if not out_svg:
            errors.append(f"{w}: missing output_svg")
        else:
            if out_svg in seen_svg:
                errors.append(f"{w}: duplicate output_svg {out_svg!r}")
            seen_svg.add(out_svg)
            if not str(out_svg).lower().endswith(".svg"):
                warnings.append(f"{w}: output_svg does not end with .svg: {out_svg}")
            if Path(out_svg).is_absolute() or ".." in Path(out_svg).parts:
                warnings.append(f"{w}: output_svg should stay inside the output directory: {out_svg}")
        if fig.get("output_png") is not None and not fig.get("output_png"):
            errors.append(f"{w}: output_png must be a path or null")

        manifest = fig.get("content_manifest")
        if not isinstance(manifest, dict):
            errors.append(f"{w}: content_manifest must be an object")
            manifest = {}
        texts = norm_texts(manifest.get("required_texts", []))
        if not texts:
            warnings.append(f"{w}: required_texts is empty; confirm the figure truly has no text")
        for j, t in enumerate(texts):
            if not t.get("text"):
                errors.append(f"{w}.content_manifest.required_texts[{j}]: missing text")
            if not t.get("source_ref"):
                warnings.append(f"{w}.content_manifest.required_texts[{j}]: missing source_ref")
        counts = norm_counts(manifest.get("required_counts", {}))
        for j, c in enumerate(counts):
            if "expected" not in c:
                errors.append(f"{w}.content_manifest.required_counts[{j}]: missing expected")
            if "selector" not in c and "tag" not in c:
                warnings.append(f"{w}.content_manifest.required_counts[{j}]: no selector/tag; count cannot be machine-checked")

        if mode in ("normalize",):
            norm = fig.get("normalize") or {}
            if not isinstance(norm, dict):
                errors.append(f"{w}: normalize must be an object")
                norm = {}
            for key in ("color_map", "font_family_map", "font_size_map", "stroke_width_map", "class_map", "element_class_map"):
                if key in norm and not isinstance(norm[key], dict):
                    errors.append(f"{w}.normalize.{key}: must be an object")
            reps = norm.get("asset_replacements") or []
            if not isinstance(reps, list):
                errors.append(f"{w}.normalize.asset_replacements: must be a list")
            else:
                for j, rep in enumerate(reps):
                    rw = f"{w}.normalize.asset_replacements[{j}]"
                    if not isinstance(rep, dict):
                        errors.append(f"{rw}: must be an object")
                        continue
                    if not rep.get("match"):
                        errors.append(f"{rw}: missing match")
                    aid = rep.get("asset_id")
                    if not aid:
                        errors.append(f"{rw}: missing asset_id")
                    else:
                        used_assets.add(aid)
                        if aid not in asset_ids:
                            errors.append(f"{rw}: asset_id {aid!r} not found")
                    for k in ("width", "height"):
                        if k in rep:
                            require_number(rep, k, errors, rw)
            if "source" in fig and fig.get("source") and not str(fig["source"]).lower().endswith(".svg"):
                warnings.append(f"{w}: normalize source is not .svg")
        else:
            compose = fig.get("compose") or {}
            if not isinstance(compose, dict):
                errors.append(f"{w}: compose must be an object")
                compose = {}
            canvas = compose.get("canvas") or {}
            if not isinstance(canvas, dict):
                errors.append(f"{w}: compose.canvas must be an object")
            else:
                for k in ("width", "height"):
                    if k not in canvas:
                        errors.append(f"{w}: compose.canvas missing {k}")
                    else:
                        try:
                            if float(canvas[k]) <= 0:
                                raise ValueError
                        except Exception:
                            errors.append(f"{w}: compose.canvas.{k} must be positive")
            if "elements" not in compose:
                errors.append(f"{w}: compose.elements is required")
            else:
                validate_elements(compose.get("elements"), style, asset_ids, errors, warnings, f"{w}.compose.elements")
        # Collect asset ids in compose elements recursively.
        if mode != "normalize":
            def collect(aid: Any) -> None:
                if isinstance(aid, dict):
                    if aid.get("asset_id"):
                        used_assets.add(str(aid["asset_id"]))
                    for v in aid.values():
                        collect(v)
                elif isinstance(aid, list):
                    for v in aid:
                        collect(v)
            collect(fig.get("compose"))

    # Asset map usage references.
    for a in assets:
        if not isinstance(a, dict):
            continue
        if a.get("id") in used_assets:
            used = a.get("used_in") or []
            if not used:
                warnings.append(f"asset {a.get('id')!r} is used by the plan but has no used_in entry")
    missing = used_assets - asset_ids
    for aid in sorted(missing):
        errors.append(f"plan references missing asset id: {aid}")

    # Optional contract map checks.
    contract_fields_path = plan_dir / "contract_fields.json"
    contract_map_path = plan_dir / "contract_map.json"
    contract_summary: Dict[str, Any] = {}
    if contract_fields_path.exists():
        try:
            fields = load_json(contract_fields_path)
            if isinstance(fields, dict):
                fields = list(fields.keys())
            if not isinstance(fields, list):
                errors.append("contract_fields.json must be a list or object")
                fields = []
            contract_summary["fields"] = fields
            if contract_map_path.exists():
                cm = load_json(contract_map_path)
                cm_fields = cm.get("fields", cm) if isinstance(cm, dict) else {}
                if not isinstance(cm_fields, dict):
                    errors.append("contract_map.json fields must be an object")
                else:
                    missing_fields = [f for f in fields if str(f) not in cm_fields]
                    if missing_fields:
                        errors.append("contract_map missing fields: " + ", ".join(missing_fields))
                    contract_summary["mapped"] = sorted(cm_fields.keys())
            else:
                warnings.append("contract_fields.json exists but contract_map.json is missing")
        except Exception as e:
            errors.append(f"contract files unreadable: {e}")

    validation = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "plan": str(plan_path),
        "style": str(style_path),
        "asset_map": str(asset_map_path),
        "figures": len(figures),
        "assets": len(assets),
        "used_assets": sorted(used_assets),
        "contract": contract_summary,
    }
    out_path = Path(args.out) if args.out else plan_dir / "plan_validation.json"
    save_json(out_path, validation)
    print(f"plan_validation: {'OK' if not errors else 'FAILED'}")
    print(f"errors: {len(errors)}  warnings: {len(warnings)}")
    for e in errors:
        print("  ERROR:", e)
    for w in warnings[:40]:
        print("  WARN:", w)
    if len(warnings) > 40:
        print(f"  ... {len(warnings) - 40} more warnings")
    print(f"report: {out_path}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
