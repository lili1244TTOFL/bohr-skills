#!/usr/bin/env python3
"""Check generated figures against the plan, style profile, asset map, and contract."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

import sys
sys.dont_write_bytecode = True

from common import color_hex, load_json, local, parse_svg, save_json, text_content, walk_svg
from style_tools import extract_svg_facts, load_style, validate_style


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def count_selector(root: ET.Element, selector: str) -> int:
    sel = (selector or "").strip()
    if not sel:
        return 0
    tag = "*"
    ids: List[str] = []
    classes: List[str] = []
    attrs: List[Tuple[str, Optional[str]]] = []
    m = re.match(r"^([A-Za-z_][\w:-]*|\*)?", sel)
    if m and m.group(1):
        tag = m.group(1)
        rest = sel[m.end():]
    else:
        rest = sel
    for mm in re.finditer(r"#([\w:-]+)", rest):
        ids.append(mm.group(1))
    for mm in re.finditer(r"\.([\w:-]+)", rest):
        classes.append(mm.group(1))
    for mm in re.finditer(r"\[([\w:-]+)(?:=(?:\"([^\"]*)\"|'([^']*)'|([^\]]*)))?\]", rest):
        name = mm.group(1)
        val = mm.group(2) if mm.group(2) is not None else mm.group(3) if mm.group(3) is not None else mm.group(4)
        attrs.append((name, val))
    n = 0
    for el in root.iter():
        if tag != "*" and local(el.tag) != tag:
            continue
        ok = True
        for i in ids:
            if el.attrib.get("id") != i:
                ok = False
                break
        if not ok:
            continue
        tokens = (el.attrib.get("class") or "").split()
        for c in classes:
            if c not in tokens:
                ok = False
                break
        if not ok:
            continue
        for name, val in attrs:
            if name not in el.attrib:
                ok = False
                break
            if val is not None and str(el.attrib.get(name)) != val:
                ok = False
                break
        if ok:
            n += 1
    return n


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default="/app/work/plan.json")
    ap.add_argument("--case-root", default="/input")
    ap.add_argument("--style", default=None)
    ap.add_argument("--asset-map", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--result", default=None)
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    plan_dir = plan_path.parent
    case_root = Path(args.case_root).resolve()
    out_root = Path(args.out).resolve()
    work_dir = Path(args.work).resolve()
    plan = load_json(plan_path)
    style_path = Path(args.style).resolve() if args.style else plan_dir / (plan.get("style_path") or "style.json")
    asset_map_path = Path(args.asset_map).resolve() if args.asset_map else plan_dir / (plan.get("asset_map_path") or "asset_map.json")
    style = load_style(str(style_path) if style_path.exists() else None)
    asset_map = load_json(asset_map_path) if asset_map_path.exists() else {"assets": []}
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {"figures": {}, "contract": {}, "result": {}}

    style_errors, style_warnings = validate_style(style)
    errors.extend("style: " + e for e in style_errors)
    warnings.extend("style: " + w for w in style_warnings)

    palette = style.get("palette", {}) or {}
    palette_hex = {color_hex(v) for v in palette.values() if color_hex(v)}
    extra = {color_hex(v) for v in (style.get("allowed_extra_colors") or []) if color_hex(v)}
    allowed_colors = palette_hex | extra
    allowed_fonts = set()
    fam = style.get("typography", {}).get("family")
    if fam:
        allowed_fonts.add(str(fam).lower())
    for f in style.get("typography", {}).get("fallbacks", []) or []:
        allowed_fonts.add(str(f).lower())
    for f in style.get("preserve_font_families", []) or []:
        allowed_fonts.add(str(f).lower())
    allowed_sizes = {float(v) for v in (style.get("typography", {}).get("sizes", {}) or {}).values() if isinstance(v, (int, float))}
    allowed_widths = {float(v) for v in (style.get("stroke", {}).get("widths", {}) or {}).values() if isinstance(v, (int, float))}

    assets = {str(a.get("id")): a for a in (asset_map.get("assets") or []) if isinstance(a, dict) and a.get("id")}

    for fig in plan.get("figures") or []:
        fid = str(fig.get("id") or "figure")
        out_svg_rel = fig.get("output_svg")
        fr: Dict[str, Any] = {"errors": [], "warnings": []}
        if not out_svg_rel:
            fr["errors"].append("missing output_svg")
            errors.append(f"{fid}: missing output_svg")
            checks["figures"][fid] = fr
            continue
        svg_path = out_root / out_svg_rel if not Path(out_svg_rel).is_absolute() else Path(out_svg_rel)
        if not svg_path.exists():
            fr["errors"].append(f"missing SVG: {svg_path}")
            errors.append(f"{fid}: missing SVG {svg_path}")
            checks["figures"][fid] = fr
            continue
        try:
            root = parse_svg(svg_path)
        except Exception as e:
            fr["errors"].append(f"SVG parse failed: {e}")
            errors.append(f"{fid}: SVG parse failed: {e}")
            checks["figures"][fid] = fr
            continue
        facts = extract_svg_facts(root)
        fr["text_count"] = len(facts["texts"])
        fr["colors"] = facts["colors"]
        fr["fonts"] = facts["fonts"]
        fr["font_sizes"] = facts["font_sizes"]
        fr["stroke_widths"] = facts["stroke_widths"]
        fr["element_counts"] = facts["element_counts"]
        texts = facts["texts"]
        tspans = ["".join(el.itertext()).strip() for el in root.iter() if local(el.tag) == "tspan"]
        tspans = [t for t in tspans if t]
        blobs = ["\n".join(texts), norm_ws(" ".join(texts)), "\n".join(tspans), norm_ws(" ".join(tspans))]
        manifest = fig.get("content_manifest") or {}
        req_texts = norm_texts(manifest.get("required_texts", []))
        text_results: List[Dict[str, Any]] = []
        for t in req_texts:
            needle = str(t.get("text", ""))
            found = needle in texts or any(needle in b for b in blobs)
            if not found:
                nw = norm_ws(needle)
                found = nw in blobs[1] if nw else False
            text_results.append({"text": needle, "found": found, "source_ref": t.get("source_ref")})
            if not found:
                fr["errors"].append(f"required text missing: {needle!r}")
                errors.append(f"{fid}: required text missing: {needle!r}")
        fr["required_texts"] = text_results

        req_counts = norm_counts(manifest.get("required_counts", {}))
        count_results: List[Dict[str, Any]] = []
        for c in req_counts:
            sel = c.get("selector")
            if not sel and c.get("tag"):
                sel = str(c.get("tag"))
                if c.get("class"):
                    sel += "." + str(c.get("class"))
            if not sel:
                count_results.append({"key": c.get("key"), "expected": c.get("expected"), "checked": False})
                fr["warnings"].append(f"count {c.get('key')!r} has no selector")
                warnings.append(f"{fid}: count {c.get('key')!r} has no selector")
                continue
            actual = count_selector(root, str(sel))
            exp = int(c.get("expected"))
            count_results.append({"key": c.get("key"), "selector": sel, "expected": exp, "actual": actual, "ok": actual == exp})
            if actual != exp:
                fr["errors"].append(f"count {c.get('key')!r}: expected {exp}, got {actual} ({sel})")
                errors.append(f"{fid}: count {c.get('key')!r}: expected {exp}, got {actual} ({sel})")
        fr["required_counts"] = count_results

        # Colors and fonts must stay inside the confirmed style profile.
        bad_colors = [c for c in facts["colors"] if color_hex(c) not in allowed_colors]
        if bad_colors:
            fr["errors"].append("colors outside palette: " + ", ".join(bad_colors))
            errors.append(f"{fid}: colors outside palette: {', '.join(bad_colors)}")
        bad_fonts = []
        for f in facts["fonts"]:
            first = f.split(",")[0].strip().strip("'\"").lower()
            if first not in allowed_fonts and f.lower() not in allowed_fonts:
                bad_fonts.append(f)
        if bad_fonts:
            fr["errors"].append("fonts outside typography: " + ", ".join(bad_fonts))
            errors.append(f"{fid}: fonts outside typography: {', '.join(bad_fonts)}")
        bad_sizes = []
        for s in facts["font_sizes"]:
            m = re.search(r"[-+]?\d*\.?\d+", str(s))
            if not m:
                continue
            v = float(m.group(0))
            if allowed_sizes and not any(abs(v - a) <= 0.51 for a in allowed_sizes):
                bad_sizes.append(str(s))
        if bad_sizes:
            fr["errors"].append("font sizes outside typography.sizes: " + ", ".join(bad_sizes))
            errors.append(f"{fid}: font sizes outside typography.sizes: {', '.join(bad_sizes)}")
        bad_widths = []
        for s in facts["stroke_widths"]:
            m = re.search(r"[-+]?\d*\.?\d+", str(s))
            if not m:
                continue
            v = float(m.group(0))
            if allowed_widths and not any(abs(v - a) <= 0.051 for a in allowed_widths) and abs(v - 1.0) > 0.051:
                bad_widths.append(str(s))
        if bad_widths:
            fr["warnings"].append("stroke widths outside stroke.widths: " + ", ".join(bad_widths))
            warnings.append(f"{fid}: stroke widths outside stroke.widths: {', '.join(bad_widths)}")

        # Asset usage counts from data-asset-id.
        actual_asset: Dict[str, int] = {}
        for el in root.iter():
            aid = el.attrib.get("data-asset-id")
            if aid:
                actual_asset[str(aid)] = actual_asset.get(str(aid), 0) + 1
        fr["asset_uses"] = actual_asset
        for aid, a in assets.items():
            used = a.get("used_in") or []
            exp_total = 0
            for u in used:
                if isinstance(u, dict) and str(u.get("figure")) == fid:
                    try:
                        exp_total += int(u.get("count", 0))
                    except Exception:
                        pass
            act = actual_asset.get(aid, 0)
            if exp_total != act:
                fr["errors"].append(f"asset {aid!r}: asset_map says {exp_total}, SVG has {act}")
                errors.append(f"{fid}: asset {aid!r}: asset_map says {exp_total}, SVG has {act}")
        for aid in actual_asset:
            if aid not in assets:
                fr["errors"].append(f"asset {aid!r} used in SVG but absent from asset_map")
                errors.append(f"{fid}: asset {aid!r} used in SVG but absent from asset_map")

        # Check normalize report for lost input text.
        nrep = work_dir / "reports" / f"{fid}.normalize_report.json"
        if nrep.exists():
            try:
                nr = load_json(nrep)
                if nr.get("lost_texts"):
                    fr["errors"].append("input text disappeared during normalization: " + ", ".join(nr["lost_texts"][:10]))
                    errors.append(f"{fid}: input text disappeared: {', '.join(nr['lost_texts'][:10])}")
            except Exception:
                pass

        # PNG existence if requested.
        if fig.get("output_png"):
            png_rel = fig.get("output_png")
            png_path = out_root / png_rel if not Path(png_rel).is_absolute() else Path(png_rel)
            if not png_path.exists() or png_path.stat().st_size == 0:
                fr["errors"].append(f"missing PNG: {png_path}")
                errors.append(f"{fid}: missing PNG {png_path}")
            else:
                try:
                    from PIL import Image  # type: ignore

                    with Image.open(png_path) as im:
                        fr["png_size"] = list(im.size)
                except Exception:
                    pass

        # Remote images are a portability warning.
        for el in root.iter():
            if local(el.tag) == "image":
                href = el.attrib.get("href") or el.attrib.get("{http://www.w3.org/1999/xlink}href") or el.attrib.get("xlink:href")
                if href and re.match(r"^(https?:)?//", str(href)):
                    fr["warnings"].append(f"remote image reference: {href}")
                    warnings.append(f"{fid}: remote image reference: {href}")

        checks["figures"][fid] = fr

    # Contract fields and contract map.
    contract_fields_path = plan_dir / "contract_fields.json"
    contract_map_path = plan_dir / "contract_map.json"
    if contract_fields_path.exists():
        try:
            fields = load_json(contract_fields_path)
            if isinstance(fields, dict):
                fields = list(fields.keys())
            checks["contract"]["fields"] = fields
            if contract_map_path.exists():
                cm = load_json(contract_map_path)
                cm_fields = cm.get("fields", cm) if isinstance(cm, dict) else {}
                if isinstance(cm_fields, dict):
                    missing = [f for f in fields if str(f) not in cm_fields]
                    if missing:
                        errors.append("contract map missing fields: " + ", ".join(missing))
                    checks["contract"]["mapped"] = sorted(cm_fields.keys())
                    # Check artifact paths declared in the map.
                    for f in fields:
                        entry = cm_fields.get(str(f))
                        if not isinstance(entry, dict):
                            continue
                        for art in entry.get("artifacts", []) or []:
                            p = Path(art)
                            if not p.is_absolute():
                                p = out_root / p
                            if not p.exists():
                                errors.append(f"contract field {f!r} references missing artifact: {art}")
                    checks["contract"]["ok"] = not missing
                else:
                    errors.append("contract_map.json fields must be an object")
        except Exception as e:
            errors.append(f"contract files unreadable: {e}")
    else:
        warnings.append("contract_fields.json not found; contract coverage was not checked")

    # result.json checks.
    result_path = Path(args.result) if args.result else out_root / "result.json"
    if result_path.exists():
        try:
            res = load_json(result_path)
            checks["result"]["exists"] = True
            if not isinstance(res, dict):
                errors.append("result.json is not an object")
            else:
                if "case_id" not in res:
                    errors.append("result.json missing case_id")
                if contract_fields_path.exists():
                    try:
                        fields = load_json(contract_fields_path)
                        if isinstance(fields, dict):
                            fields = list(fields.keys())
                        for f in fields:
                            if str(f) not in res:
                                errors.append(f"result.json missing contract field {f!r}")
                    except Exception:
                        pass
                status = res.get("status")
                if status not in ("success", "partial", "blocked", "undetermined", "refused"):
                    warnings.append(f"result.json status is unusual: {status!r}")
                checks["result"]["status"] = status
        except Exception as e:
            errors.append(f"result.json unreadable: {e}")
    else:
        checks["result"]["exists"] = False

    out = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    out_path = work_dir / "output_checks.json"
    save_json(out_path, out)
    print(f"output_checks: {'OK' if not errors else 'FAILED'}")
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
