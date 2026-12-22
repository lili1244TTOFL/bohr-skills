#!/usr/bin/env python3
"""A small, dependency-light SVG rasterizer used for PNG previews.

It intentionally supports the subset of SVG that this Skill produces and the
common editable figure subset (shapes, paths, text, groups, images, transforms,
solid colors, simple gradients, and arrow markers). It is a preview fallback,
not a replacement for the editable SVG deliverable. If CairoSVG, rsvg-convert,
Inkscape, or resvg is available, render.py prefers those first.
"""
from __future__ import annotations

import base64
import io
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

import sys
sys.dont_write_bytecode = True

from common import (
    XLINK_NS,
    local,
    parse_color,
    parse_svg,
    svg_dimensions,
    svg_viewbox,
    text_content,
)


Matrix = Tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1: Matrix, m2: Matrix) -> Matrix:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def mat_apply(m: Matrix, x: float, y: float) -> Tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def mat_scale(m: Matrix) -> float:
    a, b, c, d, _, _ = m
    return math.sqrt(abs(a * d - b * c)) or 1.0


def parse_transform(value: Optional[str]) -> Matrix:
    if not value:
        return IDENTITY
    m = IDENTITY
    for name, args in re.findall(r"([A-Za-z]+)\s*\(([^)]*)\)", value):
        nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", args)]
        name = name.lower()
        if name == "translate":
            tx = nums[0] if nums else 0.0
            ty = nums[1] if len(nums) > 1 else 0.0
            t = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif name == "scale":
            sx = nums[0] if nums else 1.0
            sy = nums[1] if len(nums) > 1 else sx
            t = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate":
            ang = math.radians(nums[0] if nums else 0.0)
            ca, sa = math.cos(ang), math.sin(ang)
            r = (ca, sa, -sa, ca, 0.0, 0.0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                t = mat_mul(mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), r), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            else:
                t = r
        elif name == "matrix" and len(nums) >= 6:
            t = tuple(nums[:6])  # type: ignore
        elif name == "skewx":
            t = (1.0, 0.0, math.tan(math.radians(nums[0] if nums else 0.0)), 1.0, 0.0, 0.0)
        elif name == "skewy":
            t = (1.0, math.tan(math.radians(nums[0] if nums else 0.0)), 0.0, 1.0, 0.0, 0.0)
        else:
            continue
        m = mat_mul(m, t)
    return m


def parse_num(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    m = re.match(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", str(value))
    return float(m.group(1)) if m else default


def parse_font_size(value: Any, default: float = 12.0) -> float:
    if value is None:
        return default
    s = str(value).strip()
    if s.endswith("%"):
        return default * parse_num(s) / 100.0
    if s.endswith("em"):
        return default * parse_num(s)
    return parse_num(s, default)


def parse_style(value: Optional[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not value:
        return out
    for part in value.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip()] = v.strip()
    return out


# ---------------------------------------------------------------------------
# Path parsing
# ---------------------------------------------------------------------------


def _arc_to_points(
    x1: float, y1: float, rx: float, ry: float, phi: float, large: int, sweep: int, x2: float, y2: float, n: int = 24
) -> List[Tuple[float, float]]:
    if rx == 0 or ry == 0:
        return [(x2, y2)]
    phi = math.radians(phi)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cp * dx + sp * dy
    y1p = -sp * dx + cp * dy
    rx2, ry2 = rx * rx, ry * ry
    x1p2, y1p2 = x1p * x1p, y1p * y1p
    lam = x1p2 / rx2 + y1p2 / ry2
    if lam > 1:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
        rx2, ry2 = rx * rx, ry * ry
    num = max(0.0, rx2 * ry2 - rx2 * y1p2 - ry2 * x1p2)
    den = rx2 * y1p2 + ry2 * x1p2
    coef = math.sqrt(num / den) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2.0
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2.0

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        n = math.hypot(ux, uy) * math.hypot(vx, vy)
        if n == 0:
            return 0.0
        a = math.acos(max(-1.0, min(1.0, dot / n)))
        if ux * vy - uy * vx < 0:
            a = -a
        return a

    theta1 = angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dtheta = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi
    pts: List[Tuple[float, float]] = []
    for i in range(1, n + 1):
        t = theta1 + dtheta * i / n
        xt = rx * math.cos(t)
        yt = ry * math.sin(t)
        x = cp * xt - sp * yt + cx
        y = sp * xt + cp * yt + cy
        pts.append((x, y))
    return pts


def parse_path(d: str) -> List[List[Tuple[float, float]]]:
    """Return subpaths as lists of points. Curves and arcs are sampled."""
    tokens = re.findall(r"[A-Za-z]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d or "")
    i = 0
    cmd = ""
    x = y = sx = sy = 0.0
    prev_ctrl: Optional[Tuple[float, float]] = None
    subpaths: List[List[Tuple[float, float]]] = []
    cur: List[Tuple[float, float]] = []
    while i < len(tokens):
        if re.match(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]
            i += 1
        if not cmd:
            break
        rel = cmd.islower()
        c = cmd.upper()
        if c == "Z":
            if cur:
                cur.append((sx, sy))
                subpaths.append(cur)
                cur = []
            x, y = sx, sy
            prev_ctrl = None
            cmd = ""
            continue
        def take(n: int) -> List[float]:
            nonlocal i
            vals = [float(tokens[i + j]) for j in range(n)]
            i += n
            return vals
        try:
            if c == "M":
                vals = take(2)
                if rel:
                    x += vals[0]
                    y += vals[1]
                else:
                    x, y = vals[0], vals[1]
                if cur:
                    subpaths.append(cur)
                cur = [(x, y)]
                sx, sy = x, y
                prev_ctrl = None
                cmd = "l" if rel else "L"
            elif c == "L":
                vals = take(2)
                nx, ny = vals
                if rel:
                    nx, ny = x + nx, y + ny
                x, y = nx, ny
                cur.append((x, y))
                prev_ctrl = None
            elif c == "H":
                nx = take(1)[0]
                if rel:
                    nx += x
                x = nx
                cur.append((x, y))
                prev_ctrl = None
            elif c == "V":
                ny = take(1)[0]
                if rel:
                    ny += y
                y = ny
                cur.append((x, y))
                prev_ctrl = None
            elif c in ("C", "S"):
                if c == "C":
                    vals = take(6)
                    x1, y1, x2, y2, nx, ny = vals
                    if rel:
                        x1, y1, x2, y2, nx, ny = x + x1, y + y1, x + x2, y + y2, x + nx, y + ny
                else:
                    vals = take(4)
                    x2, y2, nx, ny = vals
                    if rel:
                        x2, y2, nx, ny = x + x2, y + y2, x + nx, y + ny
                    if prev_ctrl:
                        x1, y1 = 2 * x - prev_ctrl[0], 2 * y - prev_ctrl[1]
                    else:
                        x1, y1 = x, y
                for k in range(1, 25):
                    t = k / 24.0
                    mt = 1 - t
                    px = mt**3 * x + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * nx
                    py = mt**3 * y + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * ny
                    cur.append((px, py))
                prev_ctrl = (x2, y2)
                x, y = nx, ny
            elif c in ("Q", "T"):
                if c == "Q":
                    vals = take(4)
                    qx, qy, nx, ny = vals
                    if rel:
                        qx, qy, nx, ny = x + qx, y + qy, x + nx, y + ny
                else:
                    vals = take(2)
                    nx, ny = vals
                    if rel:
                        nx, ny = x + nx, y + ny
                    if prev_ctrl:
                        qx, qy = 2 * x - prev_ctrl[0], 2 * y - prev_ctrl[1]
                    else:
                        qx, qy = x, y
                for k in range(1, 25):
                    t = k / 24.0
                    mt = 1 - t
                    px = mt * mt * x + 2 * mt * t * qx + t * t * nx
                    py = mt * mt * y + 2 * mt * t * qy + t * t * ny
                    cur.append((px, py))
                prev_ctrl = (qx, qy)
                x, y = nx, ny
            elif c == "A":
                rx, ry, phi, large, sweep, nx, ny = take(7)
                if rel:
                    nx, ny = x + nx, y + ny
                pts = _arc_to_points(x, y, abs(rx), abs(ry), phi, int(large), int(sweep), nx, ny)
                cur.extend(pts)
                x, y = nx, ny
                prev_ctrl = None
            else:
                # Unknown command: stop to avoid an infinite loop.
                break
        except (IndexError, ValueError):
            break
    if cur:
        subpaths.append(cur)
    return subpaths


# ---------------------------------------------------------------------------
# Rasterizer
# ---------------------------------------------------------------------------


class SvgRasterizer:
    def __init__(
        self,
        style: Optional[Dict[str, Any]] = None,
        base_dir: Optional[Path] = None,
        font_file: Optional[str] = None,
        supersample: int = 2,
    ):
        self.style = style or {}
        self.base_dir = base_dir
        self.font_file = font_file or (self.style.get("typography", {}) or {}).get("font_file")
        self.ss = max(1, int(supersample))
        self._font_cache: Dict[Tuple[str, int], Any] = {}
        self.id_map: Dict[str, ET.Element] = {}
        self.gradients: Dict[str, Tuple[int, int, int, float]] = {}
        self.warnings: List[str] = []
        self._use_depth = 0

    # -- font handling ------------------------------------------------------
    def _find_font(self, family: str, bold: bool, text: str) -> Optional[str]:
        if self.font_file and Path(self.font_file).exists():
            return self.font_file
        cjk = bool(re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", text or ""))
        fam = (family or "").lower()
        windows = Path(r"C:\Windows\Fonts")
        candidates: List[Path] = []
        if cjk:
            candidates += [
                windows / "msyh.ttc",
                windows / "msyhbd.ttc",
                windows / "simhei.ttf",
                Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
                Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
                Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
            ]
        if "mono" in fam or "courier" in fam:
            candidates += [windows / ("courbd.ttf" if bold else "cour.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")]
        elif ("serif" in fam or "times" in fam) and "sans" not in fam:
            candidates += [windows / ("timesbd.ttf" if bold else "times.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")]
        else:
            candidates += [
                windows / ("arialbd.ttf" if bold else "arial.ttf"),
                windows / ("segoeuib.ttf" if bold else "segoeui.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            ]
        for p in candidates:
            if p.exists():
                return str(p)
        return None

    def _font(self, family: str, size: float, weight: Any, text: str):
        from PIL import ImageFont  # type: ignore

        try:
            bold = int(float(str(weight))) >= 600 if str(weight).isdigit() or re.match(r"^[0-9.]+$", str(weight)) else str(weight).lower() in ("bold", "bolder")
        except Exception:
            bold = str(weight).lower() in ("bold", "bolder")
        path = self._find_font(family, bold, text)
        px = max(1, int(round(size)))
        key = (path or "default", px)
        if key not in self._font_cache:
            if path:
                try:
                    self._font_cache[key] = ImageFont.truetype(path, px)
                except Exception:
                    self._font_cache[key] = ImageFont.load_default()
            else:
                self._font_cache[key] = ImageFont.load_default()
        return self._font_cache[key]

    # -- setup --------------------------------------------------------------
    def _index(self, root: ET.Element) -> None:
        for el in root.iter():
            eid = el.attrib.get("id")
            if eid:
                self.id_map[str(eid)] = el
            if local(el.tag) in ("linearGradient", "radialGradient"):
                eid = el.attrib.get("id")
                if eid:
                    stops = [c for c in el if local(c.tag) == "stop"]
                    if stops:
                        stop = stops[0]
                        sc = stop.attrib.get("stop-color") or parse_style(stop.attrib.get("style")).get("stop-color") or "#000000"
                        so = stop.attrib.get("stop-opacity") or parse_style(stop.attrib.get("style")).get("stop-opacity") or "1"
                        col = parse_color(sc)
                        if col:
                            self.gradients[str(eid)] = (col[0], col[1], col[2], col[3] * parse_num(so, 1.0))

    def _resolve_paint(self, value: Optional[str], current_color: Optional[str] = None) -> Optional[Tuple[int, int, int, float]]:
        if value is None:
            return None
        s = str(value).strip()
        if not s or s.lower() in ("none", "transparent"):
            return None
        if s.lower() == "currentcolor":
            s = current_color or "#000000"
        m = re.match(r"url\(#([^)]+)\)", s)
        if m:
            if m.group(1) in self.gradients:
                return self.gradients[m.group(1)]
            return (0, 0, 0, 1.0)
        c = parse_color(s)
        if c is None:
            return None
        return c

    # -- main render --------------------------------------------------------
    def render_file(self, svg_path: str | Path, out_png: str | Path, width: Optional[int] = None, height: Optional[int] = None, background: str = "#FFFFFF") -> Path:
        root = parse_svg(svg_path)
        self.base_dir = Path(svg_path).parent
        im = self.render_root(root, width=width, height=height, background=background)
        out = Path(out_png)
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, format="PNG")
        return out

    def render_root(self, root: ET.Element, width: Optional[int] = None, height: Optional[int] = None, background: Optional[str] = "#FFFFFF"):
        from PIL import Image, ImageDraw  # type: ignore

        self.id_map = {}
        self.gradients = {}
        self._index(root)
        vb_x, vb_y, vb_w, vb_h = svg_viewbox(root)
        if vb_w <= 0 or vb_h <= 0:
            vb_x, vb_y, vb_w, vb_h = 0.0, 0.0, 800.0, 600.0
        out_w = int(round(width if width else vb_w))
        out_h = int(round(height if height else vb_h))
        dev_w, dev_h = out_w * self.ss, out_h * self.ss
        scale = min(dev_w / vb_w, dev_h / vb_h)
        ox = (dev_w - vb_w * scale) / 2.0 - vb_x * scale
        oy = (dev_h - vb_h * scale) / 2.0 - vb_y * scale
        base_m = (scale, 0.0, 0.0, scale, ox, oy)
        bg = parse_color(background) if background and str(background).lower() != "none" else None
        if bg:
            im = Image.new("RGBA", (dev_w, dev_h), (int(bg[0]), int(bg[1]), int(bg[2]), int(255 * bg[3])))
        else:
            im = Image.new("RGBA", (dev_w, dev_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(im, "RGBA")  # type: ignore
        self._render_children(root, im, draw, base_m, self._default_style(), 1.0)
        # Downsample for anti-aliasing.
        if self.ss > 1:
            im = im.resize((out_w, out_h), Image.LANCZOS)
        return im

    def _default_style(self) -> Dict[str, Any]:
        return {
            "fill": "#000000",
            "stroke": "none",
            "stroke-width": 1.0,
            "stroke-linecap": "butt",
            "stroke-linejoin": "miter",
            "stroke-dasharray": None,
            "font-family": "sans-serif",
            "font-size": 12.0,
            "font-weight": 400,
            "text-anchor": "start",
            "dominant-baseline": "alphabetic",
            "fill-opacity": 1.0,
            "stroke-opacity": 1.0,
            "color": "#000000",
        }

    def _element_style(self, el: ET.Element, parent: Dict[str, Any]) -> Dict[str, Any]:
        st = dict(parent)
        for k in ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "font-family", "font-size", "font-weight", "text-anchor", "dominant-baseline", "fill-opacity", "stroke-opacity", "color", "display", "visibility"):
            if k in el.attrib:
                st[k] = el.attrib[k]
        inline = parse_style(el.attrib.get("style"))
        st.update(inline)
        for k in ("font-size", "stroke-width", "fill-opacity", "stroke-opacity"):
            if k in st:
                st[k] = parse_num(st[k], 1.0 if "opacity" in k else (12.0 if k == "font-size" else 1.0))
        return st

    def _render_children(self, parent_el: ET.Element, im, draw, matrix: Matrix, style: Dict[str, Any], group_opacity: float) -> None:
        for el in list(parent_el):
            self._render_element(el, im, draw, matrix, style, group_opacity)

    def _render_element(self, el: ET.Element, im, draw, matrix: Matrix, parent_style: Dict[str, Any], group_opacity: float) -> None:
        from PIL import Image, ImageDraw  # type: ignore

        tag = local(el.tag)
        if tag in ("defs", "style", "title", "desc", "metadata", "marker", "linearGradient", "radialGradient", "clipPath", "mask", "pattern", "filter", "symbol"):
            return
        st = self._element_style(el, parent_style)
        if str(st.get("display", "")).lower() == "none" or str(st.get("visibility", "")).lower() == "hidden":
            return
        opacity = float(parse_num(el.attrib.get("opacity"), 1.0)) * group_opacity
        transform = parse_transform(el.attrib.get("transform"))
        m = mat_mul(matrix, transform)
        if tag == "g":
            self._render_children(el, im, draw, m, st, opacity)
            return
        if tag == "svg":
            # Nested svg: approximate by applying its x/y and viewBox transform.
            x = parse_num(el.attrib.get("x"), 0.0)
            y = parse_num(el.attrib.get("y"), 0.0)
            w = parse_num(el.attrib.get("width"), 0.0)
            h = parse_num(el.attrib.get("height"), 0.0)
            vb = el.attrib.get("viewBox") or el.attrib.get("viewbox")
            nm = m
            if w > 0 and h > 0 and vb:
                parts = [parse_num(p) for p in re.split(r"[\s,]+", vb.strip()) if p]
                if len(parts) == 4:
                    nm = mat_mul(nm, (w / parts[2], 0.0, 0.0, h / parts[3], x - parts[0] * w / parts[2], y - parts[1] * h / parts[3]))
            elif x or y:
                nm = mat_mul(nm, (1.0, 0.0, 0.0, 1.0, x, y))
            self._render_children(el, im, draw, nm, st, opacity)
            return
        if tag == "use":
            href = el.attrib.get("href") or el.attrib.get(f"{{{XLINK_NS}}}href") or el.attrib.get("xlink:href")
            if href and href.startswith("#") and self._use_depth < 8:
                ref = self.id_map.get(href[1:])
                if ref is not None:
                    x, y = parse_num(el.attrib.get("x"), 0.0), parse_num(el.attrib.get("y"), 0.0)
                    nm = mat_mul(m, (1.0, 0.0, 0.0, 1.0, x, y))
                    self._use_depth += 1
                    ref_style = self._element_style(ref, st) if local(ref.tag) != "symbol" else st
                    if local(ref.tag) == "symbol":
                        for child in list(ref):
                            self._render_element(child, im, draw, nm, ref_style, opacity)
                    else:
                        self._render_element(ref, im, draw, nm, st, opacity)
                    self._use_depth -= 1
            return

        draw = ImageDraw.Draw(im, "RGBA")
        current_color = st.get("color")
        fill = self._resolve_paint(st.get("fill"), current_color)
        stroke = self._resolve_paint(st.get("stroke"), current_color)
        fill_opacity = float(parse_num(st.get("fill-opacity"), 1.0)) * opacity
        stroke_opacity = float(parse_num(st.get("stroke-opacity"), 1.0)) * opacity
        if fill:
            fill = (fill[0], fill[1], fill[2], int(max(0, min(255, fill[3] * fill_opacity * 255))))
        if stroke:
            stroke = (stroke[0], stroke[1], stroke[2], int(max(0, min(255, stroke[3] * stroke_opacity * 255))))
        sw = float(parse_num(st.get("stroke-width"), 1.0)) * mat_scale(m)
        dash = st.get("stroke-dasharray")
        if dash in (None, "", "none"):
            dash_vals = None
        else:
            dash_vals = [float(x) * mat_scale(m) for x in re.findall(r"[-+]?\d*\.?\d+", str(dash))]
        cap = str(st.get("stroke-linecap") or "butt").lower()
        join = str(st.get("stroke-linejoin") or "miter").lower()

        def stroke_line(pts: List[Tuple[float, float]]) -> None:
            if not stroke or len(pts) < 2:
                return
            w = max(1, int(round(sw)))
            if dash_vals:
                self._draw_dashed(draw, pts, stroke, w, dash_vals)
            else:
                draw.line(pts, fill=stroke, width=w, joint="curve" if join == "round" else None)
                if cap == "round" and w > 2:
                    for p in (pts[0], pts[-1]):
                        r = w / 2.0
                        draw.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=stroke)

        def fill_poly(pts: List[Tuple[float, float]]) -> None:
            if fill and len(pts) >= 3:
                draw.polygon(pts, fill=fill)

        def arrowhead(pts: List[Tuple[float, float]], at_end: bool = True) -> None:
            if not stroke or len(pts) < 2:
                return
            if at_end:
                p1, p2 = pts[-2], pts[-1]
            else:
                p1, p2 = pts[1], pts[0]
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            n = math.hypot(dx, dy)
            if n <= 0:
                return
            ux, uy = dx / n, dy / n
            px, py = -uy, ux
            size = 9.0 * mat_scale(m)
            base = (p2[0] - ux * size, p2[1] - uy * size)
            left = (base[0] + px * size * 0.45, base[1] + py * size * 0.45)
            right = (base[0] - px * size * 0.45, base[1] - py * size * 0.45)
            draw.polygon([p2, left, right], fill=stroke)

        if tag == "rect":
            x, y = parse_num(el.attrib.get("x")), parse_num(el.attrib.get("y"))
            w, h = parse_num(el.attrib.get("width")), parse_num(el.attrib.get("height"))
            rx, ry = parse_num(el.attrib.get("rx")), parse_num(el.attrib.get("ry"))
            if w <= 0 or h <= 0:
                return
            corners = [mat_apply(m, x, y), mat_apply(m, x + w, y), mat_apply(m, x + w, y + h), mat_apply(m, x, y + h)]
            if rx or ry:
                # Rounded rect under transform: draw a polygon approximation.
                r = max(rx or ry, ry or rx)
                r = min(r, w / 2, h / 2)
                pts: List[Tuple[float, float]] = []
                for cx, cy, a0 in ((x + r, y + r, 180), (x + w - r, y + r, 270), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90)):
                    for k in range(9):
                        a = math.radians(a0 + 90 * k / 8)
                        pts.append(mat_apply(m, cx + r * math.cos(a), cy + r * math.sin(a)))
                fill_poly(pts)
                stroke_line(pts + [pts[0]])
            else:
                fill_poly(corners)
                stroke_line(corners + [corners[0]])
        elif tag in ("circle", "ellipse"):
            cx, cy = parse_num(el.attrib.get("cx")), parse_num(el.attrib.get("cy"))
            rx = parse_num(el.attrib.get("rx") or el.attrib.get("r"))
            ry = parse_num(el.attrib.get("ry") or el.attrib.get("r"))
            pts = [mat_apply(m, cx + rx * math.cos(2 * math.pi * k / 64), cy + ry * math.sin(2 * math.pi * k / 64)) for k in range(64)]
            fill_poly(pts)
            stroke_line(pts + [pts[0]])
        elif tag == "line":
            x1, y1 = parse_num(el.attrib.get("x1")), parse_num(el.attrib.get("y1"))
            x2, y2 = parse_num(el.attrib.get("x2")), parse_num(el.attrib.get("y2"))
            pts = [mat_apply(m, x1, y1), mat_apply(m, x2, y2)]
            stroke_line(pts)
            if el.attrib.get("marker-end") and str(el.attrib.get("marker-end")).strip() not in ("", "none"):
                arrowhead(pts, True)
            if el.attrib.get("marker-start") and str(el.attrib.get("marker-start")).strip() not in ("", "none"):
                arrowhead(pts, False)
        elif tag in ("polyline", "polygon"):
            raw = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", el.attrib.get("points", ""))]
            pts = [mat_apply(m, raw[i], raw[i + 1]) for i in range(0, len(raw) - 1, 2)]
            if tag == "polygon":
                fill_poly(pts)
                stroke_line(pts + [pts[0]] if pts else pts)
            else:
                stroke_line(pts)
            if el.attrib.get("marker-end") and str(el.attrib.get("marker-end")).strip() not in ("", "none"):
                arrowhead(pts, True)
            if el.attrib.get("marker-start") and str(el.attrib.get("marker-start")).strip() not in ("", "none"):
                arrowhead(pts, False)
        elif tag == "path":
            subs = parse_path(el.attrib.get("d", ""))
            for sp in subs:
                pts = [mat_apply(m, x, y) for x, y in sp]
                fill_poly(pts)
                stroke_line(pts)
            if el.attrib.get("marker-end") and str(el.attrib.get("marker-end")).strip() not in ("", "none"):
                flat = [mat_apply(m, x, y) for sp in subs for x, y in sp]
                if len(flat) >= 2:
                    arrowhead(flat, True)
            if el.attrib.get("marker-start") and str(el.attrib.get("marker-start")).strip() not in ("", "none"):
                flat = [mat_apply(m, x, y) for sp in subs for x, y in sp]
                if len(flat) >= 2:
                    arrowhead(flat, False)
        elif tag == "text":
            self._render_text(el, im, draw, m, st, opacity)
        elif tag == "image":
            self._render_image(el, im, m, opacity)
        # Unknown tags are ignored; the editable SVG remains the source of truth.

    def _draw_dashed(self, draw, pts: List[Tuple[float, float]], fill, width: int, pattern: List[float]) -> None:
        if not pattern or len(pattern) < 1:
            draw.line(pts, fill=fill, width=width)
            return
        pat = [max(0.1, x) for x in pattern]
        if len(pat) % 2 == 1:
            pat = pat + pat
        idx = 0
        remaining = pat[0]
        drawing = True
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dx, dy = x2 - x1, y2 - y1
            seg_len = math.hypot(dx, dy)
            if seg_len <= 0:
                continue
            pos = 0.0
            while pos < seg_len:
                step = min(remaining, seg_len - pos)
                a = (x1 + dx * pos / seg_len, y1 + dy * pos / seg_len)
                b = (x1 + dx * (pos + step) / seg_len, y1 + dy * (pos + step) / seg_len)
                if drawing:
                    draw.line([a, b], fill=fill, width=width)
                pos += step
                remaining -= step
                if remaining <= 1e-9:
                    idx = (idx + 1) % len(pat)
                    remaining = pat[idx]
                    drawing = not drawing

    def _render_text(self, el: ET.Element, im, draw, matrix: Matrix, st: Dict[str, Any], opacity: float) -> None:
        from PIL import ImageDraw  # type: ignore

        base_font = float(parse_num(st.get("font-size"), 12.0))
        family = str(st.get("font-family") or "sans-serif")
        weight = st.get("font-weight", 400)
        fill = self._resolve_paint(st.get("fill"), st.get("color"))
        if fill:
            fill = (fill[0], fill[1], fill[2], int(max(0, min(255, fill[3] * opacity * float(parse_num(st.get("fill-opacity"), 1.0)) * 255))))
        if fill is None:
            return
        scale = mat_scale(matrix)
        anchor = str(st.get("text-anchor") or "start").lower()
        h_anchor = {"start": "l", "begin": "l", "middle": "m", "end": "r"}.get(anchor, "l")
        baseline = str(st.get("dominant-baseline") or "alphabetic").lower()
        v_anchor = {"middle": "m", "central": "m", "hanging": "a", "text-before-edge": "a", "top": "t", "bottom": "b", "ideographic": "d", "mathematical": "s"}.get(baseline, "s")
        x = parse_num(el.attrib.get("x"), 0.0)
        y = parse_num(el.attrib.get("y"), 0.0)
        dy_parent = parse_num(el.attrib.get("dy"), 0.0)
        y += dy_parent
        tspans = [c for c in list(el) if local(c.tag) == "tspan"]
        if tspans:
            cur_x, cur_y = x, y
            for ts in tspans:
                tx = parse_num(ts.attrib.get("x"), cur_x)
                ty = cur_y + parse_num(ts.attrib.get("dy"), 0.0)
                content = "".join(ts.itertext()).strip()
                if content:
                    self._draw_text_line(draw, content, tx, ty, matrix, base_font, family, weight, fill, h_anchor, v_anchor)
                cur_x, cur_y = tx, ty
        else:
            content = "".join(el.itertext()).strip()
            if content:
                self._draw_text_line(draw, content, x, y, matrix, base_font, family, weight, fill, h_anchor, v_anchor)

    def _draw_text_line(self, draw, content: str, x: float, y: float, matrix: Matrix, font_size: float, family: str, weight: Any, fill, h_anchor: str, v_anchor: str) -> None:
        px, py = mat_apply(matrix, x, y)
        size = font_size * mat_scale(matrix)
        font = self._font(family, size, weight, content)
        anchor = h_anchor + v_anchor
        try:
            draw.text((px, py), content, fill=fill, font=font, anchor=anchor)
        except Exception:
            draw.text((px, py), content, fill=fill, font=font)

    def _render_image(self, el: ET.Element, im, matrix: Matrix, opacity: float) -> None:
        from PIL import Image, ImageDraw  # type: ignore

        href = el.attrib.get("href") or el.attrib.get(f"{{{XLINK_NS}}}href") or el.attrib.get("xlink:href")
        if not href:
            return
        x, y = parse_num(el.attrib.get("x"), 0.0), parse_num(el.attrib.get("y"), 0.0)
        w, h = parse_num(el.attrib.get("width"), 0.0), parse_num(el.attrib.get("height"), 0.0)
        if w <= 0 or h <= 0:
            return
        data: Optional[bytes] = None
        if str(href).startswith("data:"):
            try:
                header, b64 = str(href).split(",", 1)
                data = base64.b64decode(b64)
            except Exception:
                return
        else:
            p = Path(href)
            if not p.is_absolute() and self.base_dir:
                p = (self.base_dir / p).resolve()
            if p.exists():
                try:
                    data = p.read_bytes()
                except Exception:
                    return
        if data is None:
            return
        try:
            src = Image.open(io.BytesIO(data)).convert("RGBA")
        except Exception:
            # Perhaps an SVG image. Render it recursively if possible.
            try:
                svg_root = ET.fromstring(data.decode("utf-8"))
                sub = SvgRasterizer(self.style, base_dir=self.base_dir, font_file=self.font_file, supersample=1)
                src = sub.render_root(svg_root, width=max(1, int(round(w * mat_scale(matrix)))), height=max(1, int(round(h * mat_scale(matrix)))), background=None)
            except Exception as e:
                self.warnings.append(f"image could not be decoded: {e}")
                return
        corners = [mat_apply(matrix, x, y), mat_apply(matrix, x + w, y), mat_apply(matrix, x + w, y + h), mat_apply(matrix, x, y + h)]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        box_w, box_h = max(1, int(round(max_x - min_x))), max(1, int(round(max_y - min_y)))
        preserve = el.attrib.get("preserveAspectRatio", "xMidYMid meet")
        if preserve != "none":
            sw, sh = src.size
            scale = min(box_w / sw, box_h / sh) if sw and sh else 1.0
            nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
            src2 = src.resize((nw, nh), Image.LANCZOS)
            px = int(round(min_x + (box_w - nw) / 2))
            py = int(round(min_y + (box_h - nh) / 2))
        else:
            src2 = src.resize((box_w, box_h), Image.LANCZOS)
            px, py = int(round(min_x)), int(round(min_y))
        if abs(opacity - 1.0) > 1e-6:
            r, g, b, a = src2.split()
            a = a.point(lambda v: int(v * opacity))
            src2 = Image.merge("RGBA", (r, g, b, a))
        im.alpha_composite(src2, (px, py))
        return


def render_svg_to_png(svg_path: str | Path, png_path: str | Path, style: Optional[Dict[str, Any]] = None, width: Optional[int] = None, height: Optional[int] = None, background: str = "#FFFFFF") -> Path:
    r = SvgRasterizer(style or {}, base_dir=Path(svg_path).parent)
    return r.render_file(svg_path, png_path, width=width, height=height, background=background)
