#!/usr/bin/env python3
"""Style profile handling, SVG style normalization, and style inspection."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET

from common import (
    color_hex,
    color_lookup,
    get_style_prop,
    join_style_attr,
    local,
    parse_color,
    parse_style_attr,
    q,
    text_content,
    walk_svg,
)


DEFAULT_STYLE: Dict[str, Any] = {
    "schema": "series-style/v1",
    "case_id": "",
    "palette": {
        "background": "#FFFFFF",
        "text": "#1F2937",
        "muted": "#6B7280",
        "grid": "#D9DEE5",
        "axis": "#374151",
        "primary": "#1F4E79",
        "secondary": "#E07B39",
        "tertiary": "#2E8B57",
        "accent": "#C0392B",
        "node_fill": "#E8F0F8",
        "node_stroke": "#1F4E79",
        "panel_fill": "#FFFFFF",
        "panel_stroke": "#CBD5E1",
    },
    "typography": {
        "family": "Arial",
        "fallbacks": ["Helvetica", "sans-serif"],
        "font_file": "",
        "sizes": {
            "title": 18,
            "label": 13,
            "tick": 11,
            "caption": 11,
            "body": 13,
            "legend": 12,
        },
        "weights": {"normal": 400, "medium": 500, "bold": 700},
    },
    "stroke": {
        "widths": {
            "axis": 1.2,
            "grid": 0.8,
            "outline": 1.5,
            "data": 2.0,
            "edge": 1.4,
            "thin": 0.8,
            "thick": 2.4,
        },
        "dash": {"grid": "2 4", "reference": "5 4", "none": ""},
        "linecap": "round",
        "linejoin": "round",
    },
    "icons": {
        "style": "flat-outline",
        "corner_radius": 4,
        "stroke_width": 1.5,
        "size": 32,
    },
    "layout": {
        "margin": 24,
        "gutter": 24,
        "panel_padding": 12,
        "panel_radius": 0,
        "background": "background",
    },
    "classes": {
        "title": {"font": "title", "weight": "bold", "fill": "text", "anchor": "middle"},
        "label": {"font": "label", "weight": "normal", "fill": "text", "anchor": "middle"},
        "tick": {"font": "tick", "weight": "normal", "fill": "muted", "anchor": "middle"},
        "axis": {"stroke": "axis", "stroke_width": "axis", "fill": "none"},
        "grid": {"stroke": "grid", "stroke_width": "grid", "fill": "none", "dash": "grid"},
        "panel": {"fill": "panel_fill", "stroke": "panel_stroke", "stroke_width": "outline"},
        "node": {
            "fill": "node_fill",
            "stroke": "node_stroke",
            "stroke_width": "outline",
            "font": "label",
            "text_fill": "text",
        },
        "edge": {"stroke": "axis", "stroke_width": "edge", "fill": "none"},
        "arrow": {"stroke": "axis", "stroke_width": "edge", "fill": "axis"},
        "axis_text": {"font": "tick", "fill": "muted"},
        "unit": {"font": "tick", "weight": "normal", "fill": "muted", "anchor": "end"},
        "legend_text": {"font": "legend", "fill": "text"},
        "legend_swatch": {"stroke": "outline", "stroke_width": "thin"},
    },
    "labels": {"legend": "inside", "units": "brackets", "case": "sentence"},
    "assets": {
        "prefer_vector": True,
        "recolor": "preserve",
        "embed": True,
        "allowed_recolor": ["preserve", "monochrome", "palette"],
    },
    "allowed_extra_colors": [],
    "preserve_font_families": [],
}


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_style(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return copy.deepcopy(DEFAULT_STYLE)
    from common import load_json

    raw = load_json(path)
    return deep_merge(DEFAULT_STYLE, raw if isinstance(raw, dict) else {})


def validate_style(style: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    if not isinstance(style, dict):
        return ["style must be a JSON object"], warnings
    for key in ("schema", "palette", "typography", "stroke", "classes"):
        if key not in style:
            errors.append(f"style missing required key: {key}")
    palette = style.get("palette") if isinstance(style.get("palette"), dict) else {}
    for role in ("background", "text", "primary"):
        if role not in palette:
            errors.append(f"palette missing required role: {role}")
    if "secondary" not in palette:
        warnings.append("palette has no secondary role; add one if the series uses a second data color")
    for role, value in palette.items():
        if not isinstance(value, str):
            errors.append(f"palette[{role}] must be a color string")
        elif parse_color(value) is None and value.lower() not in ("none", "transparent"):
            warnings.append(f"palette[{role}] is not a parseable color: {value}")
    typ = style.get("typography") if isinstance(style.get("typography"), dict) else {}
    if not typ.get("family"):
        errors.append("typography.family is required")
    sizes = typ.get("sizes") if isinstance(typ.get("sizes"), dict) else {}
    for role in ("title", "label", "tick", "caption"):
        if role not in sizes:
            warnings.append(f"typography.sizes missing role: {role}")
    stroke = style.get("stroke") if isinstance(style.get("stroke"), dict) else {}
    widths = stroke.get("widths") if isinstance(stroke.get("widths"), dict) else {}
    for role in ("axis", "grid", "outline", "data"):
        if role not in widths:
            warnings.append(f"stroke.widths missing role: {role}")
    classes = style.get("classes") if isinstance(style.get("classes"), dict) else {}
    if not classes:
        warnings.append("style.classes is empty; compose elements must specify explicit roles")
    return errors, warnings


class StyleResolver:
    def __init__(self, style: Dict[str, Any]):
        self.style = style
        self.palette: Dict[str, str] = style.get("palette", {}) or {}
        self.typography: Dict[str, Any] = style.get("typography", {}) or {}
        self.sizes: Dict[str, Any] = self.typography.get("sizes", {}) or {}
        self.weights: Dict[str, Any] = self.typography.get("weights", {}) or {}
        self.stroke: Dict[str, Any] = style.get("stroke", {}) or {}
        self.widths: Dict[str, Any] = self.stroke.get("widths", {}) or {}
        self.dashes: Dict[str, Any] = self.stroke.get("dash", {}) or {}
        self.classes: Dict[str, Any] = style.get("classes", {}) or {}

    def color(self, value: Any, default: Optional[str] = None) -> str:
        if value is None:
            return default or "none"
        s = str(value).strip()
        if not s:
            return default or "none"
        low = s.lower()
        if low in ("none", "transparent", "currentcolor", "inherit"):
            return low if low != "inherit" else "inherit"
        if s in self.palette:
            return str(self.palette[s])
        if low in self.palette:
            return str(self.palette[low])
        hx = color_hex(s)
        if hx:
            return hx
        return s

    def family_string(self) -> str:
        family = str(self.typography.get("family") or "").strip()
        fallbacks = self.typography.get("fallbacks") or []
        parts = [family] + [str(x) for x in fallbacks if x]
        seen: List[str] = []
        for part in parts:
            if part and part not in seen:
                seen.append(part)
        return ", ".join(seen) if seen else "sans-serif"

    def font_size(self, value: Any, default: Optional[float] = None) -> float:
        if value is None:
            return float(default if default is not None else self.sizes.get("body", 13))
        if isinstance(value, (int, float)):
            return float(value)
        s = str(value).strip()
        if s in self.sizes:
            return float(self.sizes[s])
        m = re.match(r"\s*([0-9.]+)", s)
        if m:
            return float(m.group(1))
        return float(default if default is not None else self.sizes.get("body", 13))

    def weight(self, value: Any, default: int = 400) -> int:
        if value is None:
            return int(default)
        if isinstance(value, (int, float)):
            return int(value)
        s = str(value).strip()
        if s in self.weights:
            return int(self.weights[s])
        if s.isdigit():
            return int(s)
        return int(default)

    def stroke_width(self, value: Any, default: float = 1.0) -> float:
        if value is None:
            return float(default)
        if isinstance(value, (int, float)):
            return float(value)
        s = str(value).strip()
        if s in self.widths:
            return float(self.widths[s])
        m = re.match(r"\s*([0-9.]+)", s)
        if m:
            return float(m.group(1))
        return float(default)

    def stroke_dash(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        s = str(value).strip()
        if s in self.dashes:
            s = str(self.dashes[s])
        return s if s else None

    def class_props(self, name: Optional[str]) -> Dict[str, Any]:
        if not name:
            return {}
        got = self.classes.get(str(name))
        if isinstance(got, dict):
            return copy.deepcopy(got)
        return {}

    def resolve_class_attrs(self, name: Optional[str]) -> Dict[str, str]:
        """Resolve a style class into SVG presentation attributes."""
        props = self.class_props(name)
        out: Dict[str, str] = {}

        def put(attr: str, value: Any) -> None:
            if value is not None:
                out[attr] = str(value)

        if "fill" in props:
            put("fill", self.color(props["fill"]))
        if "stroke" in props:
            put("stroke", self.color(props["stroke"]))
        if "stroke_width" in props:
            put("stroke-width", self.stroke_width(props["stroke_width"]))
        if "dash" in props:
            dash = self.stroke_dash(props["dash"])
            if dash:
                out["stroke-dasharray"] = dash
        if "font" in props:
            put("font-size", self.font_size(props["font"]))
        if "weight" in props:
            put("font-weight", self.weight(props["weight"]))
        if "anchor" in props:
            put("text-anchor", str(props["anchor"]))
        if "opacity" in props:
            put("opacity", str(props["opacity"]))
        if "font_family" in props:
            put("font-family", str(props["font_family"]))
        return out

    def resolve_fill(self, class_name: Optional[str], explicit: Any = None) -> str:
        if explicit is not None:
            return self.color(explicit)
        props = self.class_props(class_name)
        if "fill" in props:
            return self.color(props["fill"])
        return "none"

    def resolve_stroke(self, class_name: Optional[str], explicit: Any = None) -> str:
        if explicit is not None:
            return self.color(explicit)
        props = self.class_props(class_name)
        if "stroke" in props:
            return self.color(props["stroke"])
        return "none"

    def resolve_stroke_width(self, class_name: Optional[str], explicit: Any = None) -> float:
        if explicit is not None:
            return self.stroke_width(explicit)
        props = self.class_props(class_name)
        if "stroke_width" in props:
            return self.stroke_width(props["stroke_width"])
        return float(self.widths.get("outline", 1.0))

    def resolve_dash(self, class_name: Optional[str], explicit: Any = None) -> Optional[str]:
        if explicit is not None:
            return self.stroke_dash(explicit)
        props = self.class_props(class_name)
        if "dash" in props:
            return self.stroke_dash(props["dash"])
        return None

    def resolve_font(self, class_name: Optional[str], explicit: Any = None) -> Dict[str, Any]:
        props = self.class_props(class_name)
        size = self.font_size(explicit if explicit is not None else props.get("font"))
        weight = self.weight(props.get("weight"))
        fill = self.color(props.get("text_fill") or props.get("fill") or "text")
        anchor = str(props.get("anchor") or "start")
        return {
            "font-family": self.family_string(),
            "font-size": size,
            "font-weight": weight,
            "fill": fill,
            "text-anchor": anchor,
        }


def _set_presentation(el: ET.Element, prop: str, value: Optional[str]) -> None:
    if value is None:
        return
    if prop in el.attrib:
        del el.attrib[prop]
    smap = parse_style_attr(el.attrib.get("style"))
    if prop in smap:
        del smap[prop]
    if smap:
        el.attrib["style"] = join_style_attr(smap)
    else:
        el.attrib.pop("style", None)
    el.attrib[prop] = value


def _get_any(el: ET.Element, prop: str) -> Optional[str]:
    if prop in el.attrib:
        return el.attrib[prop]
    smap = parse_style_attr(el.attrib.get("style"))
    return smap.get(prop)


def _scale_numeric(value: str, factor: float) -> str:
    m = re.match(r"\s*([-+]?[0-9]*\.?[0-9]+)(.*)$", value or "")
    if not m:
        return value
    try:
        num = float(m.group(1)) * factor
        suffix = m.group(2)
        return (f"{num:.6g}" + suffix).strip()
    except ValueError:
        return value


def apply_svg_style(
    root: ET.Element,
    style: Dict[str, Any],
    options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Normalize style-bearing attributes in an SVG tree in place.

    Geometry is not modified. Supported mappings:
      color_map: original CSS color -> palette role or target CSS color
      font_family_map: original family -> target family
      font_size_map: original CSS size -> target CSS size
      font_size_scale: multiply all numeric font sizes
      stroke_width_map: original CSS width -> target CSS width
      stroke_scale: multiply all numeric stroke widths
      class_map: original class token -> style class name
      element_class_map: element id -> style class name
    """
    opts = options or {}
    resolver = StyleResolver(style)
    report: Dict[str, Any] = {
        "colors_changed": 0,
        "fonts_changed": 0,
        "font_sizes_changed": 0,
        "stroke_widths_changed": 0,
        "classes_changed": 0,
        "unmapped_colors": [],
        "unmapped_fonts": [],
        "removed_style_elements": 0,
        "warnings": [],
    }
    color_map = opts.get("color_map") or {}
    font_family_map = opts.get("font_family_map") or {}
    font_size_map = opts.get("font_size_map") or {}
    font_size_scale = float(opts.get("font_size_scale", 1.0) or 1.0)
    stroke_width_map = opts.get("stroke_width_map") or {}
    stroke_scale = float(opts.get("stroke_scale", 1.0) or 1.0)
    class_map = opts.get("class_map") or {}
    element_class_map = opts.get("element_class_map") or {}
    preserve_fonts = set(str(x) for x in (style.get("preserve_font_families") or []))
    force_font = bool(opts.get("force_font_family", True))
    remove_styles = bool(opts.get("remove_style_elements", True))

    # Remove embedded CSS so presentation attributes actually take effect.
    if remove_styles:
        for parent in list(root.iter()):
            for child in list(parent):
                if local(child.tag) == "style":
                    parent.remove(child)
                    report["removed_style_elements"] += 1

    unmapped_colors: List[str] = []
    unmapped_fonts: List[str] = []
    palette_hex = {color_hex(v) for v in resolver.palette.values() if color_hex(v)}

    for el in walk_svg(root):
        if local(el.tag) in ("defs", "symbol", "clipPath", "mask", "pattern", "marker"):
            # The children still get processed; the container itself carries no paint.
            pass
        # 1) Class mapping and style class application.
        target_cls: Optional[str] = None
        el_id = el.attrib.get("id") or el.attrib.get("data-id") or el.attrib.get("data-name")
        if el_id and str(el_id) in element_class_map:
            target_cls = str(element_class_map[str(el_id)])
        elif el.attrib.get("data-style-class"):
            target_cls = el.attrib["data-style-class"]
        else:
            for token in (el.attrib.get("class") or "").split():
                if token in class_map:
                    target_cls = str(class_map[token])
                    break
                if token in resolver.classes:
                    target_cls = token
                    break
        if target_cls:
            el.attrib["data-style-class"] = target_cls
            attrs = resolver.resolve_class_attrs(target_cls)
            for k, v in attrs.items():
                _set_presentation(el, k, v)
            report["classes_changed"] += 1

        # 2) Color mapping for paint attributes.
        for attr in ("fill", "stroke", "stop-color", "flood-color", "color"):
            raw = _get_any(el, attr)
            if raw is None:
                continue
            raw_s = str(raw).strip()
            if raw_s.lower() in ("none", "transparent", "currentcolor", "inherit", "initial", "unset") or raw_s.startswith("url("):
                continue
            mapped = color_lookup(raw_s, color_map)
            if mapped is None:
                # If the value is already one of our palette roles, resolve it.
                if raw_s in resolver.palette:
                    new_value = resolver.color(raw_s)
                else:
                    hx = color_hex(raw_s)
                    if hx is not None and hx not in palette_hex:
                        unmapped_colors.append(raw_s)
                    continue
            else:
                if str(mapped).lower() == "none":
                    new_value = "none"
                else:
                    new_value = resolver.color(mapped)
            if new_value != raw_s:
                _set_presentation(el, attr, new_value)
                report["colors_changed"] += 1

        # 3) Font family.
        raw_family = _get_any(el, "font-family")
        if raw_family:
            raw_family_s = str(raw_family).strip()
            first = raw_family_s.split(",")[0].strip().strip("'\"")
            if first not in preserve_fonts and raw_family_s not in preserve_fonts:
                target_family = font_family_map.get(raw_family_s) or font_family_map.get(first)
                if target_family is None:
                    if force_font:
                        target_family = resolver.family_string()
                    else:
                        unmapped_fonts.append(raw_family_s)
                        target_family = None
                if target_family and target_family != raw_family_s:
                    _set_presentation(el, "font-family", str(target_family))
                    report["fonts_changed"] += 1

        # 4) Font size.
        raw_size = _get_any(el, "font-size")
        if raw_size is not None:
            raw_size_s = str(raw_size).strip()
            new_size: Optional[str] = None
            if raw_size_s in font_size_map:
                new_size = str(font_size_map[raw_size_s])
            else:
                # try numeric match in map
                nums = re.findall(r"[0-9]*\.?[0-9]+", raw_size_s)
                if nums and nums[0] in font_size_map:
                    new_size = str(font_size_map[nums[0]])
                elif font_size_scale != 1.0:
                    scaled = _scale_numeric(raw_size_s, font_size_scale)
                    if scaled != raw_size_s:
                        new_size = scaled
            if new_size is not None and new_size != raw_size_s:
                _set_presentation(el, "font-size", new_size)
                report["font_sizes_changed"] += 1

        # 5) Stroke width.
        raw_width = _get_any(el, "stroke-width")
        if raw_width is not None:
            raw_width_s = str(raw_width).strip()
            new_width: Optional[str] = None
            if raw_width_s in stroke_width_map:
                new_width = str(stroke_width_map[raw_width_s])
            else:
                nums = re.findall(r"[0-9]*\.?[0-9]+", raw_width_s)
                if nums and nums[0] in stroke_width_map:
                    new_width = str(stroke_width_map[nums[0]])
                elif stroke_scale != 1.0:
                    scaled = _scale_numeric(raw_width_s, stroke_scale)
                    if scaled != raw_width_s:
                        new_width = scaled
            if new_width is not None and new_width != raw_width_s:
                _set_presentation(el, "stroke-width", new_width)
                report["stroke_widths_changed"] += 1

        # 6) Stroke caps and joins for any stroked element.
        stroke_val = _get_any(el, "stroke")
        if stroke_val and str(stroke_val).strip().lower() not in ("none", "transparent"):
            if style.get("stroke", {}).get("linecap"):
                _set_presentation(el, "stroke-linecap", str(style["stroke"]["linecap"]))
            if style.get("stroke", {}).get("linejoin"):
                _set_presentation(el, "stroke-linejoin", str(style["stroke"]["linejoin"]))

    report["unmapped_colors"] = sorted(set(unmapped_colors))
    report["unmapped_fonts"] = sorted(set(unmapped_fonts))
    return report


def extract_svg_facts(root: ET.Element) -> Dict[str, Any]:
    colors: set[str] = set()
    fonts: set[str] = set()
    font_sizes: set[str] = set()
    stroke_widths: set[str] = set()
    texts: List[str] = []
    counts: Dict[str, int] = {}
    ids: List[str] = []
    classes: set[str] = set()
    for el in walk_svg(root):
        name = local(el.tag)
        counts[name] = counts.get(name, 0) + 1
        if el.attrib.get("id"):
            ids.append(str(el.attrib["id"]))
        for c in (el.attrib.get("class") or "").split():
            classes.add(c)
        if name == "text":
            t = text_content(el)
            if t:
                texts.append(t)
        for attr in ("fill", "stroke", "stop-color", "flood-color", "color"):
            raw = _get_any(el, attr)
            if raw is None:
                continue
            s = str(raw).strip()
            if s.lower() in ("none", "transparent", "currentcolor", "inherit", "initial", "unset") or s.startswith("url("):
                continue
            hx = color_hex(s)
            colors.add(hx or s)
        fam = _get_any(el, "font-family")
        if fam:
            fonts.add(str(fam).strip())
        fs = _get_any(el, "font-size")
        if fs:
            font_sizes.add(str(fs).strip())
        sw = _get_any(el, "stroke-width")
        if sw:
            stroke_widths.add(str(sw).strip())
    return {
        "colors": sorted(colors),
        "fonts": sorted(fonts),
        "font_sizes": sorted(font_sizes),
        "stroke_widths": sorted(stroke_widths),
        "texts": texts,
        "element_counts": counts,
        "ids": ids,
        "classes": sorted(classes),
    }
