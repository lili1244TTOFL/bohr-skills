#!/usr/bin/env python3
"""Shared utilities for series-figure-style-kit.

Only the Python standard library is required here. Pillow is optional and is
used by raster.py when a PNG preview must be rendered locally.
"""
from __future__ import annotations

import base64
import json
import math
import mimetypes
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
TEXT_EXTS = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".py", ".r", ".tex", ".html", ".css", ".js"}


def q(tag: str) -> str:
    """Return an SVG qualified tag name."""
    return f"{{{SVG_NS}}}{tag}"


def local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def load_json(path: str | Path) -> Any:
    p = Path(path)
    with p.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path: str | Path, data: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def resolve(base: str | Path, value: str | Path) -> Path:
    p = Path(value)
    if p.is_absolute():
        return p
    return (Path(base) / p).resolve()


def rel_to(path: str | Path, root: str | Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve()))
    except Exception:
        return str(path)


def collect_files(root: str | Path, exts: Optional[Iterable[str]] = None) -> List[Path]:
    root = Path(root)
    if not root.exists():
        return []
    allowed = None
    if exts is not None:
        allowed = {e.lower() if e.startswith(".") else "." + e.lower() for e in exts}
    out: List[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if p.is_symlink():
            continue
        if allowed is None or p.suffix.lower() in allowed:
            out.append(p)
    return out


def parse_color(value: Any) -> Optional[Tuple[int, int, int, float]]:
    """Parse a CSS color into (r, g, b, alpha). Return None for none/invalid."""
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s or s in {"none", "transparent", "inherit", "currentcolor", "initial", "unset"}:
        return None
    if s.startswith("url("):
        return None
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        elif len(h) == 4:
            h = "".join(ch * 2 for ch in h)
        if len(h) in (6, 8) and re.fullmatch(r"[0-9a-f]+", h):
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
            return r, g, b, a
    m = re.match(r"rgba?\(([^)]+)\)", s)
    if m:
        parts = [x for x in re.split(r"[,\s/]+", m.group(1).strip()) if x]
        if len(parts) >= 3:
            vals: List[int] = []
            for x in parts[:3]:
                if x.endswith("%"):
                    vals.append(max(0, min(255, int(round(float(x[:-1]) * 2.55)))))
                else:
                    vals.append(max(0, min(255, int(round(float(x))))))
            a = 1.0
            if len(parts) >= 4:
                x = parts[3]
                a = float(x[:-1]) / 100.0 if x.endswith("%") else float(x)
            return vals[0], vals[1], vals[2], max(0.0, min(1.0, a))
    named = {
        "white": (255, 255, 255, 1.0),
        "black": (0, 0, 0, 1.0),
        "red": (255, 0, 0, 1.0),
        "green": (0, 128, 0, 1.0),
        "blue": (0, 0, 255, 1.0),
        "gray": (128, 128, 128, 1.0),
        "grey": (128, 128, 128, 1.0),
        "orange": (255, 165, 0, 1.0),
        "yellow": (255, 255, 0, 1.0),
        "purple": (128, 0, 128, 1.0),
        "cyan": (0, 255, 255, 1.0),
        "magenta": (255, 0, 255, 1.0),
        "silver": (192, 192, 192, 1.0),
        "maroon": (128, 0, 0, 1.0),
        "navy": (0, 0, 128, 1.0),
        "teal": (0, 128, 128, 1.0),
        "lime": (0, 255, 0, 1.0),
        "aqua": (0, 255, 255, 1.0),
        "fuchsia": (255, 0, 255, 1.0),
        "olive": (128, 128, 0, 1.0),
    }
    return named.get(s)


def color_hex(value: Any) -> Optional[str]:
    """Return a canonical lowercase #rrggbb or #rrggbbaa, or None."""
    c = parse_color(value)
    if c is None:
        return None
    r, g, b, a = c
    if abs(a - 1.0) < 1e-6:
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"#{r:02x}{g:02x}{b:02x}{max(0,min(255,int(round(a*255)))):02x}"


def color_lookup(value: Any, mapping: Dict[str, Any]) -> Optional[Any]:
    """Look up a color in a map. Keys may be raw CSS, hex, or lowercase hex."""
    if value is None:
        return None
    s = str(value).strip()
    for key in (s, s.lower(), color_hex(s) or "", (color_hex(s) or "").upper()):
        if key and key in mapping:
            return mapping[key]
    return None


def parse_style_attr(value: Optional[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not value:
        return out
    for part in value.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            k = k.strip()
            if k:
                out[k] = v.strip()
    return out


def join_style_attr(mapping: Dict[str, str]) -> str:
    return "; ".join(f"{k}:{v}" for k, v in mapping.items() if v is not None)


def get_style_prop(el: ET.Element, prop: str) -> Optional[str]:
    if prop in el.attrib:
        return el.attrib[prop]
    return parse_style_attr(el.attrib.get("style")).get(prop)


def set_style_prop(el: ET.Element, prop: str, value: str) -> None:
    """Set a property in the inline style, removing a conflicting attribute."""
    if prop in el.attrib:
        del el.attrib[prop]
    smap = parse_style_attr(el.attrib.get("style"))
    smap[prop] = value
    el.attrib["style"] = join_style_attr(smap)


def remove_style_prop(el: ET.Element, prop: str) -> None:
    if prop in el.attrib:
        del el.attrib[prop]
    smap = parse_style_attr(el.attrib.get("style"))
    if prop in smap:
        del smap[prop]
        if smap:
            el.attrib["style"] = join_style_attr(smap)
        else:
            el.attrib.pop("style", None)


def parse_svg(path: str | Path) -> ET.Element:
    tree = ET.parse(str(path))
    return tree.getroot()


def write_svg(root: ET.Element, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="  ")
    tree = ET.ElementTree(root)
    tree.write(str(p), encoding="utf-8", xml_declaration=True)


def svg_dimensions(root: ET.Element) -> Tuple[float, float]:
    def num(v: Any) -> float:
        if v is None:
            return 0.0
        m = re.match(r"\s*([0-9.]+)", str(v))
        return float(m.group(1)) if m else 0.0

    vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if vb:
        parts = [x for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(parts) == 4:
            try:
                return float(parts[2]), float(parts[3])
            except ValueError:
                pass
    w = num(root.attrib.get("width"))
    h = num(root.attrib.get("height"))
    return w, h


def svg_viewbox(root: ET.Element) -> Tuple[float, float, float, float]:
    vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if vb:
        parts = [x for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(parts) == 4:
            try:
                return tuple(float(x) for x in parts)  # type: ignore
            except ValueError:
                pass
    w, h = svg_dimensions(root)
    return 0.0, 0.0, w or 100.0, h or 100.0


def text_content(el: ET.Element) -> str:
    return "".join(el.itertext()).strip()


def walk_svg(root: ET.Element) -> Iterable[ET.Element]:
    for el in root.iter():
        yield el


def parse_numbers(value: str) -> List[float]:
    return [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", value or "")]


def file_to_data_uri(path: str | Path) -> str:
    p = Path(path)
    mime = mimetypes.guess_type(str(p))[0]
    if not mime:
        ext = p.suffix.lower()
        mime = {
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".bmp": "image/bmp",
            ".tif": "image/tiff",
            ".tiff": "image/tiff",
        }.get(ext, "application/octet-stream")
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def slugify(value: Any) -> str:
    s = str(value).strip()
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s or "item"


def write_text(path: str | Path, content: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8", newline="\n")


def find_case_json(input_root: str | Path) -> Path:
    root = Path(input_root)
    candidates = [root / "case.json", root / "input" / "case.json"]
    for c in candidates:
        if c.exists():
            return c
    found = sorted(root.rglob("case.json")) if root.exists() else []
    if found:
        return found[0]
    raise FileNotFoundError(f"case.json not found under {root}")
