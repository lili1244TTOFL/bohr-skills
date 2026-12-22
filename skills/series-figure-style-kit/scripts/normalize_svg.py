#!/usr/bin/env python3
"""Normalize an existing SVG and optionally replace object groups with assets."""
from __future__ import annotations

import argparse
import base64
import copy
import io
import json
import re
import warnings
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET

import sys
sys.dont_write_bytecode = True

from common import (
    SVG_NS,
    XLINK_NS,
    color_hex,
    file_to_data_uri,
    local,
    parse_svg,
    q,
    rel_to,
    resolve,
    svg_dimensions,
    svg_viewbox,
    text_content,
    write_svg,
)
from style_tools import StyleResolver, apply_svg_style, extract_svg_facts


PRESENTATION_ATTRS = (
    "fill",
    "stroke",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-dasharray",
    "stroke-opacity",
    "fill-opacity",
    "font-family",
    "font-size",
    "font-weight",
    "font-style",
    "text-anchor",
    "opacity",
)


def asset_index(asset_map: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for a in (asset_map.get("assets") or []):
        if isinstance(a, dict) and a.get("id"):
            out[str(a["id"])] = a
    return out


def _get_href(el: ET.Element) -> Optional[str]:
    return (
        el.attrib.get("href")
        or el.attrib.get(f"{{{XLINK_NS}}}href")
        or el.attrib.get("xlink:href")
    )


def _set_href(el: ET.Element, value: str) -> None:
    for key in ("href", f"{{{XLINK_NS}}}href", "xlink:href"):
        el.attrib.pop(key, None)
    el.attrib["href"] = value


def _raster_data_uri(path: Path, style: Dict[str, Any], entry: Optional[Dict[str, Any]], report: Dict[str, Any]) -> str:
    entry = entry or {}
    recolor = str(entry.get("recolor") or style.get("assets", {}).get("recolor") or "preserve").lower()
    if recolor in ("preserve", "none", ""):
        return file_to_data_uri(path)
    if recolor not in ("monochrome", "mono", "silhouette", "luminance"):
        report.setdefault("warnings", []).append(
            f"raster recolor mode {recolor!r} is not applied locally for {path}; original colors are preserved"
        )
        return file_to_data_uri(path)
    try:
        from PIL import Image  # type: ignore

        tint_value = entry.get("tint") or entry.get("color") or style.get("palette", {}).get("primary") or "#1F4E79"
        parsed = None
        try:
            from common import parse_color

            parsed = parse_color(tint_value)
        except Exception:
            parsed = None
        if parsed is None:
            parsed = (31, 78, 121, 1.0)
        tint = (int(parsed[0]), int(parsed[1]), int(parsed[2]))
        with Image.open(path) as im:
            im = im.convert("RGBA")
            alpha = im.getchannel("A")
            if recolor == "luminance":
                gray = im.convert("L")
                # Keep some internal contrast while tinting the whole object.
                a = gray.point(lambda v: int(v))
                alpha = Image.eval(alpha, lambda v: v)
                # multiply alpha by luminance/255 with a floor so thin luminance details survive
                alpha = Image.eval(a, lambda v: int(0.22 * 255 + 0.78 * v))
                # combine original shape alpha and luminance-derived alpha
                try:
                    from PIL import ImageChops

                    alpha = ImageChops.multiply(im.getchannel("A"), alpha)
                except Exception:
                    pass
            solid = Image.new("RGBA", im.size, tint + (0,))
            solid.putalpha(alpha)
            buf = io.BytesIO()
            solid.save(buf, format="PNG")
            data = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/png;base64,{data}"
    except Exception as e:
        report.setdefault("warnings", []).append(f"raster recolor failed for {path}: {e}")
        return file_to_data_uri(path)


def _svg_asset_data_uri(path: Path, style: Dict[str, Any], entry: Optional[Dict[str, Any]], report: Dict[str, Any]) -> str:
    """Return an SVG data URI for an asset, applying the style and asset-specific recolor."""
    entry = entry or {}
    root = parse_svg(path)
    opts = _asset_style_options(style, entry, report)
    apply_svg_style(root, style, opts)
    embed_local_images(root, path.parent, path.parent, {}, report)
    # Re-serialize
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def _asset_style_options(style: Dict[str, Any], entry: Dict[str, Any], report: Dict[str, Any]) -> Dict[str, Any]:
    opts: Dict[str, Any] = {}
    for key in ("color_map", "font_family_map", "font_size_map", "stroke_width_map", "class_map", "element_class_map"):
        if isinstance(entry.get(key), dict):
            opts[key] = entry[key]
    if "stroke_scale" in entry:
        opts["stroke_scale"] = entry["stroke_scale"]
    if "font_size_scale" in entry:
        opts["font_size_scale"] = entry["font_size_scale"]
    recolor = str(entry.get("recolor") or "").lower()
    tint = entry.get("tint") or entry.get("color")
    if recolor in ("monochrome", "mono", "silhouette") and tint:
        # Map every detected color to the tint. This makes vector icons match the series palette.
        try:
            facts = extract_svg_facts(parse_svg(resolve(entry["_case_root"], entry["source"]))) if entry.get("source") else None
        except Exception:
            facts = None
        cmap = dict(opts.get("color_map") or {})
        if facts:
            for c in facts.get("colors", []):
                cmap[c] = tint
        # also map common named colors
        for c in ("black", "white", "gray", "grey", "red", "green", "blue", "orange"):
            cmap.setdefault(c, tint)
        opts["color_map"] = cmap
        opts["force_font_family"] = True
    return opts


def _asset_geometry(path: Path, entry: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """Return (vb_x, vb_y, vb_w, vb_h) for an asset."""
    entry = entry or {}
    if str(path.suffix.lower()) == ".svg":
        try:
            root = parse_svg(path)
            vb = svg_viewbox(root)
            if vb[2] > 0 and vb[3] > 0:
                return vb
            w, h = svg_dimensions(root)
            if w > 0 and h > 0:
                return 0.0, 0.0, w, h
        except Exception:
            pass
    for key in ("view_box", "viewBox"):
        vb = entry.get(key)
        if isinstance(vb, (list, tuple)) and len(vb) == 4:
            try:
                return tuple(float(x) for x in vb)  # type: ignore
            except Exception:
                pass
    try:
        w = float(entry.get("width")) if entry.get("width") is not None else 0.0
        h = float(entry.get("height")) if entry.get("height") is not None else 0.0
        if w > 0 and h > 0:
            return 0.0, 0.0, w, h
    except Exception:
        pass
    if str(path.suffix.lower()) != ".svg":
        try:
            from PIL import Image  # type: ignore

            with Image.open(path) as im:
                w, h = im.size
                return 0.0, 0.0, float(w), float(h)
        except Exception:
            pass
    return 0.0, 0.0, 64.0, 64.0


def _asset_group(
    asset_entry: Dict[str, Any],
    case_root: Path,
    style: Dict[str, Any],
    report: Dict[str, Any],
    x: float,
    y: float,
    width: Optional[float],
    height: Optional[float],
    keep_aspect: bool = True,
) -> Optional[ET.Element]:
    src = asset_entry.get("source")
    if not src:
        report.setdefault("warnings", []).append(f"asset {asset_entry.get('id')!r} has no source")
        return None
    path = resolve(case_root, src)
    if not path.exists():
        report.setdefault("warnings", []).append(f"asset source missing: {src}")
        return None
    vb_x, vb_y, vb_w, vb_h = _asset_geometry(path, asset_entry)
    if width is None or width <= 0:
        width = float(asset_entry.get("width") or vb_w or 64.0)
    if height is None or height <= 0:
        height = float(asset_entry.get("height") or vb_h or 64.0)
    group = ET.Element(q("g"))
    group.attrib["data-asset-id"] = str(asset_entry.get("id") or path.stem)
    group.attrib["data-asset-source"] = str(src)

    if path.suffix.lower() == ".svg":
        try:
            root = parse_svg(path)
            entry2 = dict(asset_entry)
            entry2["_case_root"] = case_root
            opts = _asset_style_options(style, entry2, report)
            apply_svg_style(root, style, opts)
            embed_local_images(root, path.parent, case_root, {}, report)
            # Copy inheritable root attributes onto the group.
            for attr in PRESENTATION_ATTRS:
                if attr in root.attrib:
                    group.attrib[attr] = root.attrib[attr]
            # Fit viewBox into the target box.
            if keep_aspect and vb_w > 0 and vb_h > 0 and width > 0 and height > 0:
                scale = min(width / vb_w, height / vb_h)
                scaled_w, scaled_h = vb_w * scale, vb_h * scale
                ox = x + (width - scaled_w) / 2.0
                oy = y + (height - scaled_h) / 2.0
                tx = ox - vb_x * scale
                ty = oy - vb_y * scale
                group.attrib["transform"] = f"translate({tx:.6g} {ty:.6g}) scale({scale:.6g})"
            else:
                sx = width / vb_w if vb_w else 1.0
                sy = height / vb_h if vb_h else 1.0
                tx = x - vb_x * sx
                ty = y - vb_y * sy
                group.attrib["transform"] = f"translate({tx:.6g} {ty:.6g}) scale({sx:.6g} {sy:.6g})"
            for child in list(root):
                group.append(copy.deepcopy(child))
            return group
        except Exception as e:
            report.setdefault("warnings", []).append(f"SVG asset failed: {src}: {e}")
            return None
    else:
        uri = _raster_data_uri(path, style, asset_entry, report)
        img = ET.Element(q("image"))
        img.attrib["x"] = f"{x:.6g}"
        img.attrib["y"] = f"{y:.6g}"
        img.attrib["width"] = f"{width:.6g}"
        img.attrib["height"] = f"{height:.6g}"
        img.attrib["preserveAspectRatio"] = "xMidYMid meet" if keep_aspect else "none"
        _set_href(img, uri)
        group.append(img)
        return group


def embed_local_images(
    root: ET.Element,
    base_dir: Path,
    case_root: Path,
    assets_by_href: Dict[str, Dict[str, Any]],
    report: Dict[str, Any],
    style: Optional[Dict[str, Any]] = None,
) -> None:
    """Embed local image files referenced by <image> as data URIs.

    Existing SVG image references are embedded byte-for-byte so their internal
    text and geometry are not silently restyled. Raster assets may use an
    explicit monochrome recolor from the asset map.
    """
    count = 0
    for el in root.iter():
        if local(el.tag) != "image":
            continue
        href = _get_href(el)
        if not href:
            continue
        href_s = str(href).strip()
        if href_s.startswith("data:"):
            continue
        if re.match(r"^(https?:)?//", href_s, re.I):
            report.setdefault("warnings", []).append(f"remote image left as-is: {href_s}")
            continue
        entry = assets_by_href.get(href_s)
        candidates: List[Path] = []
        if entry and entry.get("source"):
            candidates.append(resolve(case_root, entry["source"]))
        candidates.append((base_dir / href_s).resolve())
        candidates.append(resolve(case_root, href_s))
        found = next((p for p in candidates if p.exists() and p.is_file()), None)
        if not found:
            report.setdefault("warnings", []).append(f"local image not found: {href_s}")
            continue
        if found.suffix.lower() == ".svg":
            _set_href(el, file_to_data_uri(found))
        else:
            _set_href(el, _raster_data_uri(found, style or {"palette": {}}, entry, report))
        count += 1
    report["embedded_images"] = report.get("embedded_images", 0) + count


def _match_element(el: ET.Element, match: Dict[str, Any]) -> bool:
    for key, value in match.items():
        if key in ("text", "text_contains"):
            txt = text_content(el)
            if key == "text" and txt != str(value):
                return False
            if key == "text_contains" and str(value) not in txt:
                return False
        elif key == "tag":
            if local(el.tag) != str(value):
                return False
        elif key == "class":
            if str(value) not in (el.attrib.get("class") or "").split():
                return False
        elif key == "xpath":
            # Not supported; use explicit attributes instead.
            return False
        else:
            if el.attrib.get(key) != str(value):
                return False
    return True


def _target_geometry(el: ET.Element, fallback_w: float, fallback_h: float) -> Tuple[float, float, float, float, List[str]]:
    warns: List[str] = []
    tag = local(el.tag)
    def num(k: str, default: float = 0.0) -> float:
        try:
            return float(str(el.attrib.get(k, default)))
        except Exception:
            return default
    if all(k in el.attrib for k in ("x", "y", "width", "height")):
        return num("x"), num("y"), num("width", fallback_w), num("height", fallback_h), warns
    if tag == "circle":
        r = num("r")
        return num("cx") - r, num("cy") - r, 2 * r, 2 * r, warns
    if tag == "ellipse":
        rx, ry = num("rx"), num("ry")
        return num("cx") - rx, num("cy") - ry, 2 * rx, 2 * ry, warns
    if tag == "image":
        return num("x"), num("y"), num("width", fallback_w), num("height", fallback_h), warns
    # Optional explicit data box.
    for k in ("data-x", "data-y", "data-width", "data-height"):
        if k in el.attrib:
            pass
    if all(k in el.attrib for k in ("data-x", "data-y", "data-width", "data-height")):
        return num("data-x"), num("data-y"), num("data-width", fallback_w), num("data-height", fallback_h), warns
    if "transform" in el.attrib:
        warns.append(f"target {el.attrib.get('id')!r} has transform; geometry was not derived from it")
    return 0.0, 0.0, fallback_w, fallback_h, warns


def apply_asset_replacements(
    root: ET.Element,
    replacements: List[Dict[str, Any]],
    assets: Dict[str, Dict[str, Any]],
    case_root: Path,
    style: Dict[str, Any],
    report: Dict[str, Any],
) -> None:
    if not replacements:
        return
    parents: Dict[ET.Element, ET.Element] = {}
    for parent in root.iter():
        for child in list(parent):
            parents[child] = parent
    replaced_ids: set = set()
    for i, rep in enumerate(replacements):
        if not isinstance(rep, dict):
            continue
        match = rep.get("match") or {}
        aid = rep.get("asset_id")
        if not aid or aid not in assets:
            report.setdefault("warnings", []).append(f"asset replacement {i}: unknown asset {aid!r}")
            continue
        entry = assets[aid]
        src = entry.get("source")
        if not src:
            report.setdefault("warnings", []).append(f"asset replacement {i}: asset {aid!r} has no source")
            continue
        src_path = resolve(case_root, src)
        vb_x, vb_y, vb_w, vb_h = _asset_geometry(src_path, entry)
        matches = [el for el in root.iter() if _match_element(el, match)]
        if not matches:
            report.setdefault("warnings", []).append(f"asset replacement {i}: no match for {match}")
            continue
        if "index" in rep:
            try:
                matches = [matches[int(rep["index"])]]
            except Exception:
                report.setdefault("warnings", []).append(f"asset replacement {i}: bad index")
                continue
        if "limit" in rep:
            try:
                matches = matches[: int(rep["limit"])]
            except Exception:
                pass
        if len(matches) > 1 and any(k in rep for k in ("x", "y", "width", "height")):
            report.setdefault("warnings", []).append(
                f"asset replacement {i}: explicit geometry used for {len(matches)} matches; use index/limit or per-id matches"
            )
        for j, el in enumerate(matches):
            if id(el) in replaced_ids:
                continue
            parent = parents.get(el)
            if parent is None:
                continue
            try:
                index = list(parent).index(el)
            except ValueError:
                # An ancestor was replaced earlier; this node is no longer in the tree.
                continue
            if "x" in rep and "y" in rep:
                x = float(rep.get("x", 0))
                y = float(rep.get("y", 0))
                w = float(rep.get("width", vb_w))
                h = float(rep.get("height", vb_h))
            else:
                x, y, w, h, warns = _target_geometry(el, vb_w, vb_h)
                report.setdefault("warnings", []).extend(warns)
                if "width" in rep:
                    w = float(rep["width"])
                if "height" in rep:
                    h = float(rep["height"])
            group = _asset_group(entry, case_root, style, report, x, y, w, h, bool(rep.get("keep_aspect", True)))
            if group is None:
                continue
            group.attrib["data-replaces"] = str(el.attrib.get("id") or el.attrib.get("class") or local(el.tag))
            for carry in ("data-count-key", "data-node-id", "data-edge-id", "data-source-ref", "data-role"):
                if carry in el.attrib:
                    group.attrib[carry] = el.attrib[carry]
            if rep.get("count_key"):
                group.attrib["data-count-key"] = str(rep["count_key"])
            parent.remove(el)
            parent.insert(index, group)
            replaced_ids.add(id(el))
            report.setdefault("replaced", []).append(
                {"asset_id": aid, "match": match, "replaced_tag": local(el.tag), "x": x, "y": y, "width": w, "height": h}
            )


def normalize_svg(
    src: Path,
    dst: Path,
    style: Dict[str, Any],
    asset_map: Dict[str, Any],
    case_root: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    opts = options or {}
    root = parse_svg(src)
    report: Dict[str, Any] = {"src": str(src), "dst": str(dst)}
    # Keep the original text list for a before/after comparison.
    before_facts = extract_svg_facts(root)
    report["texts_before"] = before_facts["texts"]
    report["colors_before"] = before_facts["colors"]
    report["fonts_before"] = before_facts["fonts"]
    report["style"] = apply_svg_style(root, style, opts)
    assets = asset_index(asset_map)
    # Map original hrefs / sources to asset entries for embedding.
    by_href: Dict[str, Dict[str, Any]] = {}
    for a in assets.values():
        for key in ("source", "original_href", "href"):
            if a.get(key):
                by_href[str(a[key])] = a
    embed_report: Dict[str, Any] = {}
    embed_local_images(root, src.parent, case_root, by_href, embed_report, style)
    report["embedded"] = embed_report
    apply_asset_replacements(
        root,
        opts.get("asset_replacements") or [],
        assets,
        case_root,
        style,
        report,
    )
    if opts.get("canvas"):
        canvas = opts["canvas"]
        if isinstance(canvas, dict):
            if canvas.get("width"):
                root.attrib["width"] = str(canvas["width"])
            if canvas.get("height"):
                root.attrib["height"] = str(canvas["height"])
    after_facts = extract_svg_facts(root)
    report["texts_after"] = after_facts["texts"]
    report["colors_after"] = after_facts["colors"]
    report["fonts_after"] = after_facts["fonts"]
    report["lost_texts"] = [t for t in report["texts_before"] if t not in report["texts_after"]]
    write_svg(root, dst)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--style", default="/app/work/style.json")
    ap.add_argument("--asset-map", default="/app/work/asset_map.json")
    ap.add_argument("--case-root", default="/input")
    ap.add_argument("--options", default=None, help="JSON file with normalize options")
    ap.add_argument("--out-report", default=None)
    args = ap.parse_args()

    from common import load_json, save_json
    from style_tools import load_style

    style = load_style(args.style)
    asset_map = load_json(args.asset_map) if Path(args.asset_map).exists() else {"assets": []}
    opts = load_json(args.options) if args.options else {}
    report = normalize_svg(Path(args.src), Path(args.dst), style, asset_map, Path(args.case_root), opts)
    report_path = Path(args.out_report) if args.out_report else Path(args.dst).with_suffix(".normalize_report.json")
    save_json(report_path, report)
    print(f"wrote: {args.dst}")
    print(f"style changes: {report['style'].get('colors_changed', 0)} colors, {report['style'].get('fonts_changed', 0)} fonts")
    if report.get("warnings"):
        print(f"warnings: {len(report['warnings'])}")
        for w in report["warnings"][:20]:
            print("  WARN:", w)
    if report.get("lost_texts"):
        print(f"WARNING: {len(report['lost_texts'])} input text values disappeared; inspect before delivery")
        for t in report["lost_texts"][:20]:
            print("  LOST:", t)
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
