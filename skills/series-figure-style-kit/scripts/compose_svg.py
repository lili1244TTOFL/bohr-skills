#!/usr/bin/env python3
"""Compose a new, editable SVG from a declarative figure plan.

The renderer resolves colors, fonts, stroke widths, and classes through the
style profile, so a new figure inherits the confirmed series style.
"""
from __future__ import annotations

import argparse
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

import sys
sys.dont_write_bytecode = True

from common import (
    load_json,
    local,
    parse_svg,
    q,
    resolve,
    save_json,
    slugify,
    svg_dimensions,
    svg_viewbox,
    text_content,
    write_svg,
)
from normalize_svg import _asset_group, asset_index
from style_tools import StyleResolver, load_style, validate_style

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


class ComposeContext:
    def __init__(
        self,
        root: ET.Element,
        defs: ET.Element,
        style: Dict[str, Any],
        assets: Dict[str, Dict[str, Any]],
        case_root: Path,
    ):
        self.root = root
        self.defs = defs
        self.style = style
        self.resolver = StyleResolver(style)
        self.assets = assets
        self.case_root = case_root
        self.markers: Dict[str, str] = {}
        self.report: Dict[str, Any] = {
            "warnings": [],
            "texts": [],
            "asset_uses": {},
            "element_counts": {},
            "marker_ids": [],
        }

    def marker_for(self, color: Any) -> str:
        hex_color = self.resolver.color(color)
        key = "arrow-" + re.sub(r"[^0-9A-Za-z]+", "", hex_color)
        if not key:
            key = "arrow-default"
        if key not in self.markers:
            marker = ET.SubElement(
                self.defs,
                q("marker"),
                {
                    "id": key,
                    "viewBox": "0 0 10 10",
                    "refX": "9",
                    "refY": "5",
                    "markerWidth": "10",
                    "markerHeight": "10",
                    "orient": "auto",
                    "markerUnits": "userSpaceOnUse",
                },
            )
            ET.SubElement(marker, q("path"), {"d": "M 0 0 L 10 5 L 0 10 z", "fill": hex_color})
            self.markers[key] = key
            self.report["marker_ids"].append(key)
        return key


def _set(el: ET.Element, attrs: Dict[str, Any]) -> None:
    for k, v in attrs.items():
        if v is None:
            continue
        if isinstance(v, float):
            if math.isfinite(v):
                el.attrib[k] = f"{v:.6g}"
        else:
            el.attrib[k] = str(v)


def _paint(ctx: ComposeContext, el_data: Dict[str, Any], default_class: Optional[str] = None) -> Dict[str, Any]:
    resolver = ctx.resolver
    cls = el_data.get("class") or default_class
    fill = resolver.resolve_fill(cls, el_data.get("fill"))
    stroke = resolver.resolve_stroke(cls, el_data.get("stroke"))
    sw = resolver.resolve_stroke_width(cls, el_data.get("stroke_width") or el_data.get("stroke-width"))
    dash = resolver.resolve_dash(cls, el_data.get("dash") or el_data.get("stroke_dasharray"))
    out: Dict[str, Any] = {"fill": fill, "stroke": stroke}
    if stroke and stroke.lower() != "none":
        out["stroke-width"] = sw
        out["stroke-linecap"] = ctx.style.get("stroke", {}).get("linecap", "round")
        out["stroke-linejoin"] = ctx.style.get("stroke", {}).get("linejoin", "round")
        if dash:
            out["stroke-dasharray"] = dash
    opacity = el_data.get("opacity")
    if opacity is None:
        opacity = resolver.class_props(cls).get("opacity")
    if opacity is not None:
        out["opacity"] = opacity
    for key in ("fill-opacity", "stroke-opacity"):
        if key in el_data:
            out[key] = el_data[key]
    if cls:
        out["class"] = str(cls)
    return out


def _text_attrs(ctx: ComposeContext, el_data: Dict[str, Any], default_class: str = "label") -> Dict[str, Any]:
    resolver = ctx.resolver
    cls = el_data.get("class") or default_class
    font_role = el_data.get("font") or el_data.get("font_class")
    font = resolver.resolve_font(cls, font_role)
    if el_data.get("font_size") is not None:
        font["font-size"] = resolver.font_size(el_data.get("font_size"))
    if el_data.get("font_weight") is not None:
        font["font-weight"] = resolver.weight(el_data.get("font_weight"))
    if el_data.get("fill") is not None:
        font["fill"] = resolver.color(el_data.get("fill"))
    if el_data.get("anchor") is not None:
        font["text-anchor"] = str(el_data.get("anchor"))
    if el_data.get("baseline") is not None:
        font["dominant-baseline"] = str(el_data.get("baseline"))
    font["font-family"] = resolver.family_string()
    out = {
        "font-family": font["font-family"],
        "font-size": font["font-size"],
        "font-weight": font["font-weight"],
        "fill": font["fill"],
        "text-anchor": font["text-anchor"],
    }
    if "dominant-baseline" in font:
        out["dominant-baseline"] = font["dominant-baseline"]
    if cls:
        out["class"] = str(cls)
    return out


def _add_text(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any], default_class: str = "label") -> ET.Element:
    attrs = _text_attrs(ctx, data, default_class)
    x = data.get("x", 0)
    y = data.get("y", 0)
    attrs["x"] = x
    attrs["y"] = y
    attrs[XML_SPACE] = "preserve"
    if data.get("source_ref"):
        attrs["data-source-ref"] = str(data["source_ref"])
    if data.get("role"):
        attrs["data-role"] = str(data["role"])
    el = ET.SubElement(parent, q("text"), {k: str(v) for k, v in attrs.items() if v is not None})
    if "lines" in data and isinstance(data["lines"], list):
        font_size = ctx.resolver.font_size(attrs.get("font-size"))
        line_height = float(data.get("line_height", 1.25))
        for i, line in enumerate(data["lines"]):
            tspan = ET.SubElement(el, q("tspan"), {"x": str(x)})
            if i == 0:
                tspan.attrib["dy"] = "0"
            else:
                tspan.attrib["dy"] = f"{font_size * line_height:.6g}"
            tspan.text = str(line)
    else:
        el.text = str(data.get("text", ""))
    ctx.report["texts"].append(text_content(el))
    return el


def _add_text_at(
    ctx: ComposeContext,
    parent: ET.Element,
    text: Any,
    x: float,
    y: float,
    cls: str = "label",
    anchor: Optional[str] = None,
    baseline: Optional[str] = None,
    source_ref: Optional[str] = None,
) -> ET.Element:
    data: Dict[str, Any] = {"x": x, "y": y, "text": text, "class": cls}
    if anchor:
        data["anchor"] = anchor
    if baseline:
        data["baseline"] = baseline
    if source_ref:
        data["source_ref"] = source_ref
    return _add_text(ctx, parent, data, cls)


def render_element(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any]) -> Optional[ET.Element]:
    typ = data.get("type")
    ctx.report["element_counts"][str(typ)] = ctx.report["element_counts"].get(str(typ), 0) + 1
    if typ in ("rect", "panel"):
        attrs = _paint(ctx, data, "panel" if typ == "panel" else None)
        attrs.update(
            {
                "x": data.get("x", 0),
                "y": data.get("y", 0),
                "width": data.get("width", 0),
                "height": data.get("height", 0),
            }
        )
        if data.get("rx") is not None:
            attrs["rx"] = data["rx"]
        if data.get("ry") is not None:
            attrs["ry"] = data["ry"]
        if data.get("id"):
            attrs["id"] = str(data["id"])
        el = ET.SubElement(parent, q("rect"), {k: str(v) for k, v in attrs.items() if v is not None})
        return el

    if typ == "circle":
        attrs = _paint(ctx, data, None)
        attrs.update({"cx": data.get("cx", data.get("x", 0)), "cy": data.get("cy", data.get("y", 0)), "r": data.get("r", 0)})
        return ET.SubElement(parent, q("circle"), {k: str(v) for k, v in attrs.items() if v is not None})

    if typ == "ellipse":
        attrs = _paint(ctx, data, None)
        attrs.update(
            {
                "cx": data.get("cx", data.get("x", 0)),
                "cy": data.get("cy", data.get("y", 0)),
                "rx": data.get("rx", 0),
                "ry": data.get("ry", 0),
            }
        )
        return ET.SubElement(parent, q("ellipse"), {k: str(v) for k, v in attrs.items() if v is not None})

    if typ in ("line", "arrow", "edge"):
        return render_line_like(ctx, parent, data, typ)

    if typ in ("polyline", "polygon"):
        attrs = _paint(ctx, data, None)
        pts = data.get("points", [])
        if isinstance(pts, list):
            pt_str = " ".join(
                (f"{p[0]},{p[1]}" if isinstance(p, (list, tuple)) and len(p) >= 2 else str(p)) for p in pts
            )
        else:
            pt_str = str(pts)
        attrs["points"] = pt_str
        return ET.SubElement(parent, q(typ), {k: str(v) for k, v in attrs.items() if v is not None})

    if typ == "path":
        attrs = _paint(ctx, data, None)
        attrs["d"] = data.get("d", "")
        if data.get("id"):
            attrs["id"] = data["id"]
        return ET.SubElement(parent, q("path"), {k: str(v) for k, v in attrs.items() if v is not None})

    if typ == "text":
        return _add_text(ctx, parent, data, "label")

    if typ == "image":
        return render_image(ctx, parent, data)

    if typ == "group":
        attrs: Dict[str, Any] = {}
        if data.get("transform"):
            attrs["transform"] = data["transform"]
        if data.get("id"):
            attrs["id"] = data["id"]
        cls = data.get("class")
        if cls:
            attrs["class"] = cls
        g = ET.SubElement(parent, q("g"), {k: str(v) for k, v in attrs.items() if v is not None})
        for child in data.get("children") or []:
            if isinstance(child, dict):
                render_element(ctx, g, child)
        return g

    if typ == "node":
        return render_node(ctx, parent, data)

    if typ == "axis":
        return render_axis(ctx, parent, data)

    if typ == "legend_item":
        return render_legend_item(ctx, parent, data)

    ctx.report["warnings"].append(f"unknown element type: {typ!r}")
    return None


def render_line_like(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any], typ: str) -> ET.Element:
    x1, y1 = float(data.get("x1", 0)), float(data.get("y1", 0))
    x2, y2 = float(data.get("x2", 0)), float(data.get("y2", 0))
    cls = data.get("class") or ("edge" if typ == "edge" else "arrow" if typ == "arrow" else "axis")
    attrs = _paint(ctx, data, cls)
    stroke = attrs.get("stroke")
    marker_end = None
    marker_start = None
    if typ in ("arrow", "edge") and data.get("arrow", typ == "arrow"):
        if stroke and str(stroke).lower() != "none":
            marker_end = ctx.marker_for(stroke)
    if data.get("bidirectional"):
        if stroke and str(stroke).lower() != "none":
            marker_start = ctx.marker_for(stroke)
    if typ == "edge" and data.get("bend"):
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        px, py = -dy / length, dx / length
        bend = float(data.get("bend", 0))
        cx, cy = (x1 + x2) / 2 + px * bend, (y1 + y2) / 2 + py * bend
        attrs["d"] = f"M {x1:.6g} {y1:.6g} Q {cx:.6g} {cy:.6g} {x2:.6g} {y2:.6g}"
        attrs["fill"] = "none"
        if marker_end:
            attrs["marker-end"] = f"url(#{marker_end})"
        if marker_start:
            attrs["marker-start"] = f"url(#{marker_start})"
        attrs["data-count-key"] = str(data.get("count_key") or "edge")
        if data.get("id"):
            attrs["data-edge-id"] = str(data["id"])
        el = ET.SubElement(parent, q("path"), {k: str(v) for k, v in attrs.items() if v is not None})
    else:
        attrs.update({"x1": x1, "y1": y1, "x2": x2, "y2": y2})
        if marker_end:
            attrs["marker-end"] = f"url(#{marker_end})"
        if marker_start:
            attrs["marker-start"] = f"url(#{marker_start})"
        if typ == "edge":
            attrs["data-count-key"] = str(data.get("count_key") or "edge")
            if data.get("id"):
                attrs["data-edge-id"] = str(data["id"])
        el = ET.SubElement(parent, q("line"), {k: str(v) for k, v in attrs.items() if v is not None})
    if data.get("label"):
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        _add_text_at(ctx, parent, data["label"], mx, my - 4, "label", "middle", "auto")
    ctx.report["asset_uses"].setdefault("lines", 0)
    return el


def render_image(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any]) -> Optional[ET.Element]:
    aid = data.get("asset_id")
    entry: Optional[Dict[str, Any]] = None
    if aid:
        entry = ctx.assets.get(str(aid))
        if entry is None:
            ctx.report["warnings"].append(f"image references unknown asset: {aid}")
            return None
    else:
        href = data.get("href")
        if not href:
            ctx.report["warnings"].append("image has no asset_id or href")
            return None
        entry = {"id": data.get("id") or "inline_image", "source": href, "kind": "svg" if str(href).lower().endswith(".svg") else "raster"}
    x = float(data.get("x", 0))
    y = float(data.get("y", 0))
    w = data.get("width")
    h = data.get("height")
    w = float(w) if w is not None else None
    h = float(h) if h is not None else None
    group = _asset_group(entry, ctx.case_root, ctx.style, ctx.report, x, y, w, h, bool(data.get("keep_aspect", True)))
    if group is None:
        return None
    if data.get("source_ref"):
        group.attrib["data-source-ref"] = str(data["source_ref"])
    if data.get("count_key"):
        group.attrib["data-count-key"] = str(data["count_key"])
    parent.append(group)
    ctx.report["asset_uses"][str(entry.get("id"))] = ctx.report["asset_uses"].get(str(entry.get("id")), 0) + 1
    return group


def render_node(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any]) -> ET.Element:
    x, y = float(data.get("x", 0)), float(data.get("y", 0))
    w = data.get("width")
    h = data.get("height")
    r = data.get("r")
    if r is not None:
        w = h = float(r) * 2.0
    w = float(w) if w is not None else 64.0
    h = float(h) if h is not None else 48.0
    cls = data.get("class") or "node"
    count_key = str(data.get("count_key") or "node")
    g = ET.SubElement(parent, q("g"), {"data-count-key": count_key})
    if data.get("id"):
        g.attrib["data-node-id"] = str(data["id"])
    aid = data.get("asset_id")
    if aid:
        entry = ctx.assets.get(str(aid))
        if entry is None:
            ctx.report["warnings"].append(f"node references unknown asset: {aid}")
        else:
            asset = _asset_group(entry, ctx.case_root, ctx.style, ctx.report, x - w / 2, y - h / 2, w, h, True)
            if asset is not None:
                g.append(asset)
                ctx.report["asset_uses"][str(aid)] = ctx.report["asset_uses"].get(str(aid), 0) + 1
    if not aid or data.get("draw_shape"):
        shape = data.get("shape") or ("circle" if abs(w - h) < 1e-6 and data.get("shape") == "circle" else "rect")
        attrs = _paint(ctx, data, cls)
        attrs["class"] = str(cls)
        if shape == "circle":
            attrs.update({"cx": x, "cy": y, "r": min(w, h) / 2.0})
            ET.SubElement(g, q("circle"), {k: str(v) for k, v in attrs.items() if v is not None})
        elif shape == "ellipse":
            attrs.update({"cx": x, "cy": y, "rx": w / 2.0, "ry": h / 2.0})
            ET.SubElement(g, q("ellipse"), {k: str(v) for k, v in attrs.items() if v is not None})
        else:
            attrs.update({"x": x - w / 2.0, "y": y - h / 2.0, "width": w, "height": h})
            if data.get("rx") is not None:
                attrs["rx"] = data["rx"]
            elif shape in ("rounded", "roundrect"):
                attrs["rx"] = ctx.style.get("icons", {}).get("corner_radius", 4)
            ET.SubElement(g, q("rect"), {k: str(v) for k, v in attrs.items() if v is not None})
    label = data.get("label") or data.get("text")
    if label is not None and str(label) != "":
        label_cls = data.get("label_class")
        if not label_cls:
            label_cls = cls
        font = _text_attrs(ctx, {"font": ctx.resolver.class_props(label_cls).get("font"), "fill": ctx.resolver.class_props(label_cls).get("text_fill") or ctx.resolver.class_props(label_cls).get("fill") or "text"}, label_cls)
        font["x"] = x
        if aid and data.get("label_position") != "center":
            font["y"] = y + h / 2.0 + ctx.resolver.font_size(font.get("font-size")) + 2
        else:
            font["y"] = y
            font["dominant-baseline"] = "middle"
        font["text-anchor"] = "middle"
        font[XML_SPACE] = "preserve"
        if data.get("source_ref"):
            font["data-source-ref"] = str(data["source_ref"])
        t = ET.SubElement(g, q("text"), {k: str(v) for k, v in font.items() if v is not None})
        t.text = str(label)
        ctx.report["texts"].append(str(label))
    return g


def render_legend_item(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any]) -> ET.Element:
    x, y = float(data.get("x", 0)), float(data.get("y", 0))
    w, h = float(data.get("width", 18)), float(data.get("height", 12))
    g = ET.SubElement(parent, q("g"), {"data-count-key": "legend_item"})
    swatch = _paint(ctx, data, "legend_swatch")
    swatch.update({"x": x, "y": y, "width": w, "height": h})
    ET.SubElement(g, q("rect"), {k: str(v) for k, v in swatch.items() if v is not None})
    if data.get("label"):
        _add_text_at(
            ctx,
            g,
            data["label"],
            x + w + 6,
            y + h / 2.0,
            "legend_text",
            "start",
            "middle",
            data.get("source_ref"),
        )
    return g


def render_axis(ctx: ComposeContext, parent: ET.Element, data: Dict[str, Any]) -> ET.Element:
    x, y, length = float(data.get("x", 0)), float(data.get("y", 0)), float(data.get("length", 0))
    orientation = str(data.get("orientation") or "horizontal").lower()
    horizontal = orientation in ("horizontal", "h", "x")
    g = ET.SubElement(parent, q("g"), {"data-count-key": "axis"})
    line_cls = data.get("class") or "axis"
    line_attrs = _paint(ctx, data, line_cls)
    if horizontal:
        line_attrs.update({"x1": x, "y1": y, "x2": x + length, "y2": y})
    else:
        line_attrs.update({"x1": x, "y1": y, "x2": x, "y2": y + length})
    ET.SubElement(g, q("line"), {k: str(v) for k, v in line_attrs.items() if v is not None})
    tick_len = float(data.get("tick_length", 5))
    side = str(data.get("tick_side") or ("down" if horizontal else "left")).lower()
    tick_cls = data.get("tick_class") or "axis"
    tick_attrs = _paint(ctx, {"class": tick_cls}, tick_cls)
    tick_attrs["stroke-width"] = ctx.resolver.stroke_width("thin")
    label_cls = data.get("tick_label_class") or "tick"
    for tick in data.get("ticks") or []:
        if not isinstance(tick, dict):
            continue
        pos = float(tick.get("pos", 0))
        if horizontal:
            px = x + pos
            if side == "up":
                ET.SubElement(g, q("line"), {**{k: str(v) for k, v in tick_attrs.items() if v is not None}, "x1": f"{px:.6g}", "y1": f"{y:.6g}", "x2": f"{px:.6g}", "y2": f"{y - tick_len:.6g}"})
                ly, anchor = y - tick_len - 4, "middle"
            else:
                ET.SubElement(g, q("line"), {**{k: str(v) for k, v in tick_attrs.items() if v is not None}, "x1": f"{px:.6g}", "y1": f"{y:.6g}", "x2": f"{px:.6g}", "y2": f"{y + tick_len:.6g}"})
                ly, anchor = y + tick_len + 4, "middle"
            if tick.get("label") is not None:
                _add_text_at(ctx, g, tick["label"], px, ly, label_cls, anchor, "auto")
        else:
            py = y + pos
            if side == "right":
                ET.SubElement(g, q("line"), {**{k: str(v) for k, v in tick_attrs.items() if v is not None}, "x1": f"{x:.6g}", "y1": f"{py:.6g}", "x2": f"{x + tick_len:.6g}", "y2": f"{py:.6g}"})
                lx, anchor = x + tick_len + 4, "start"
            else:
                ET.SubElement(g, q("line"), {**{k: str(v) for k, v in tick_attrs.items() if v is not None}, "x1": f"{x:.6g}", "y1": f"{py:.6g}", "x2": f"{x - tick_len:.6g}", "y2": f"{py:.6g}"})
                lx, anchor = x - tick_len - 4, "end"
            if tick.get("label") is not None:
                _add_text_at(ctx, g, tick["label"], lx, py, label_cls, anchor, "middle")
    if data.get("label"):
        if horizontal:
            _add_text_at(ctx, g, data["label"], x + length / 2, y + 34, "label", "middle", "auto")
        else:
            _add_text_at(ctx, g, data["label"], x - 42, y + length / 2, "label", "middle", "middle")
    return g


def build_svg(
    compose: Dict[str, Any],
    style: Dict[str, Any],
    asset_map: Dict[str, Any],
    case_root: Path,
) -> Tuple[ET.Element, Dict[str, Any]]:
    canvas = compose.get("canvas") or {}
    width = float(canvas.get("width", 800))
    height = float(canvas.get("height", 600))
    root = ET.Element(
        q("svg"),
        {
            "width": f"{width:.6g}",
            "height": f"{height:.6g}",
            "viewBox": f"0 0 {width:.6g} {height:.6g}",
            "version": "1.1",
        },
    )
    defs = ET.SubElement(root, q("defs"))
    ctx = ComposeContext(root, defs, style, asset_index(asset_map), case_root)
    bg = compose.get("background")
    if bg is None:
        bg = style.get("layout", {}).get("background") or style.get("palette", {}).get("background")
    if bg is not None and str(bg).strip().lower() != "none":
        bg_color = ctx.resolver.color(bg)
        ET.SubElement(root, q("rect"), {"x": "0", "y": "0", "width": f"{width:.6g}", "height": f"{height:.6g}", "fill": bg_color})
    for el in compose.get("elements") or []:
        if isinstance(el, dict):
            render_element(ctx, root, el)
    return root, ctx.report


def compose_svg_file(
    compose: Dict[str, Any],
    out_path: Path,
    style: Dict[str, Any],
    asset_map: Dict[str, Any],
    case_root: Path,
) -> Dict[str, Any]:
    root, report = build_svg(compose, style, asset_map, case_root)
    write_svg(root, out_path)
    report["output"] = str(out_path)
    report["width"] = root.attrib.get("width")
    report["height"] = root.attrib.get("height")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, help="JSON with a single compose object or a figure plan")
    ap.add_argument("--figure-id", default=None)
    ap.add_argument("--style", default="/app/work/style.json")
    ap.add_argument("--asset-map", default="/app/work/asset_map.json")
    ap.add_argument("--case-root", default="/input")
    ap.add_argument("--out", required=True)
    ap.add_argument("--out-report", default=None)
    args = ap.parse_args()
    plan = load_json(args.plan)
    if "figures" in plan:
        fig = None
        for f in plan.get("figures", []):
            if f.get("id") == args.figure_id:
                fig = f
                break
        if fig is None and args.figure_id is None and plan.get("figures"):
            fig = plan["figures"][0]
        if fig is None:
            print("ERROR: figure not found")
            return 1
        compose = fig.get("compose") or {}
    else:
        compose = plan.get("compose") or plan
    style = load_style(args.style)
    asset_map = load_json(args.asset_map) if Path(args.asset_map).exists() else {"assets": []}
    report = compose_svg_file(compose, Path(args.out), style, asset_map, Path(args.case_root))
    report_path = Path(args.out_report) if args.out_report else Path(args.out).with_suffix(".compose_report.json")
    save_json(report_path, report)
    print(f"wrote: {args.out}")
    if report.get("warnings"):
        for w in report["warnings"][:20]:
            print("WARN:", w)
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
