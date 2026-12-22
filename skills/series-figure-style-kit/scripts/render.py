#!/usr/bin/env python3
"""Render all figures in a series-figure plan to SVG and PNG previews."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

from common import ensure_dir, load_json, parse_svg, resolve, save_json, svg_dimensions
from compose_svg import compose_svg_file
from normalize_svg import normalize_svg
from style_tools import load_style, validate_style


def _background_for(style: Dict[str, Any], compose: Optional[Dict[str, Any]] = None) -> Optional[str]:
    if compose is not None:
        bg = compose.get("background")
        if bg is not None:
            if str(bg).lower() == "none":
                return None
            if str(bg) in (style.get("palette") or {}):
                return str(style["palette"][bg])
            return str(bg)
    bg = (style.get("layout") or {}).get("background")
    if bg is None:
        bg = (style.get("palette") or {}).get("background")
    if bg is None or str(bg).lower() == "none":
        return None
    if str(bg) in (style.get("palette") or {}):
        return str(style["palette"][bg])
    return str(bg)


def _svg_target_size(svg_path: Path, scale: int) -> Tuple[Optional[int], Optional[int]]:
    try:
        root = parse_svg(svg_path)
        w, h = svg_dimensions(root)
        if w <= 0 or h <= 0:
            vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
            if vb:
                parts = [float(x) for x in vb.replace(",", " ").split()]
                if len(parts) == 4:
                    w, h = parts[2], parts[3]
        if w > 0 and h > 0:
            return max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    except Exception:
        pass
    return None, None


def convert_with_external(svg_path: Path, png_path: Path, width: Optional[int], height: Optional[int], background: Optional[str]) -> Tuple[bool, str]:
    # 1) CairoSVG Python package
    try:
        import cairosvg  # type: ignore

        kwargs: Dict[str, Any] = {"url": str(svg_path), "write_to": str(png_path)}
        if width:
            kwargs["output_width"] = width
        if height:
            kwargs["output_height"] = height
        if background:
            kwargs["background_color"] = background
        cairosvg.svg2png(**kwargs)
        if png_path.exists() and png_path.stat().st_size > 0:
            return True, "cairosvg"
    except Exception:
        pass
    # 2) svglib + reportlab
    try:
        from svglib.svglib import svg2rlg  # type: ignore
        from reportlab.graphics import renderPM  # type: ignore

        drawing = svg2rlg(str(svg_path))
        if drawing is not None:
            renderPM.drawToFile(drawing, str(png_path), fmt="PNG")
            if png_path.exists() and png_path.stat().st_size > 0:
                return True, "svglib+reportlab"
    except Exception:
        pass
    # 3) command-line converters
    attempts: List[Tuple[str, List[str]]] = []
    exe = shutil.which("rsvg-convert")
    if exe:
        cmd = [exe, str(svg_path), "-o", str(png_path)]
        if width:
            cmd += ["-w", str(width)]
        if height:
            cmd += ["-h", str(height)]
        attempts.append((exe, cmd))
    exe = shutil.which("inkscape")
    if exe:
        cmd = [exe, str(svg_path), "--export-type=png", f"--export-filename={png_path}"]
        if width:
            cmd += [f"--export-width={width}"]
        if height:
            cmd += [f"--export-height={height}"]
        attempts.append((exe, cmd))
    exe = shutil.which("resvg")
    if exe:
        cmd = [exe, str(svg_path), str(png_path)]
        if width:
            cmd += ["--width", str(width)]
        if height:
            cmd += ["--height", str(height)]
        if background:
            cmd += ["--background", background]
        attempts.append((exe, cmd))
    exe = shutil.which("magick")
    if exe:
        cmd = [exe, str(svg_path)]
        if width and height:
            cmd += ["-resize", f"{width}x{height}"]
        cmd.append(str(png_path))
        attempts.append((exe, cmd))
    for exe, cmd in attempts:
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
            if png_path.exists() and png_path.stat().st_size > 0:
                return True, Path(exe).name
        except Exception:
            continue
    return False, ""


def render_png(svg_path: Path, png_path: Path, style: Dict[str, Any], width: Optional[int], height: Optional[int], background: Optional[str]) -> Tuple[bool, str]:
    ensure_dir(png_path.parent)
    if png_path.exists():
        try:
            png_path.unlink()
        except Exception:
            pass
    ok, tool = convert_with_external(svg_path, png_path, width, height, background)
    if ok:
        return True, tool
    try:
        from svg_raster import SvgRasterizer
    except Exception as e:
        return False, f"no PNG renderer: {e}"
    try:
        raster = SvgRasterizer(style or {})
        raster.render_file(svg_path, png_path, width=width, height=height, background=background)
        if png_path.exists() and png_path.stat().st_size > 0:
            return True, "builtin-svg-raster"
    except Exception as e:
        return False, f"builtin SVG raster failed: {e}"
    return False, "no PNG renderer succeeded"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default="/app/work/plan.json")
    ap.add_argument("--case-root", default="/input")
    ap.add_argument("--style", default=None)
    ap.add_argument("--asset-map", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    plan_dir = plan_path.parent
    case_root = Path(args.case_root).resolve()
    out_root = Path(args.out).resolve()
    work_dir = Path(args.work).resolve()
    ensure_dir(out_root)
    ensure_dir(work_dir)
    plan = load_json(plan_path)
    style_path = Path(args.style).resolve() if args.style else resolve(plan_dir, plan.get("style_path") or "style.json")
    asset_map_path = Path(args.asset_map).resolve() if args.asset_map else resolve(plan_dir, plan.get("asset_map_path") or "asset_map.json")
    style = load_style(str(style_path) if style_path.exists() else None)
    asset_map = load_json(asset_map_path) if asset_map_path.exists() else {"assets": []}
    style_errors, style_warnings = validate_style(style)
    if style_errors:
        print("style errors: " + "; ".join(style_errors))
        return 1
    if not style.get("case_id"):
        style["case_id"] = plan.get("case_id", "")
    if isinstance(asset_map, dict) and not asset_map.get("case_id"):
        asset_map["case_id"] = plan.get("case_id", "")

    outputs_cfg = plan.get("outputs") or {}
    style_out_rel = outputs_cfg.get("style") or "style.json"
    asset_out_rel = outputs_cfg.get("asset_map") or "asset_map.json"
    style_out = out_root / style_out_rel
    asset_out = out_root / asset_out_rel
    save_json(style_out, style)
    save_json(asset_out, asset_map)

    png_scale = int(plan.get("png_scale", 2) or 2)
    report: Dict[str, Any] = {
        "ok": True,
        "plan": str(plan_path),
        "style": str(style_out),
        "asset_map": str(asset_out),
        "figures": [],
        "errors": [],
        "warnings": list(style_warnings),
    }
    reports_dir = work_dir / "reports"
    ensure_dir(reports_dir)
    for fig in plan.get("figures") or []:
        fid = str(fig.get("id") or "figure")
        mode = str(fig.get("mode") or "compose")
        entry: Dict[str, Any] = {"id": fid, "mode": mode, "svg": None, "png": None}
        out_svg_rel = fig.get("output_svg")
        if not out_svg_rel:
            entry["error"] = "missing output_svg"
            report["errors"].append(f"{fid}: missing output_svg")
            report["figures"].append(entry)
            continue
        out_svg = out_root / out_svg_rel if not Path(out_svg_rel).is_absolute() else Path(out_svg_rel)
        ensure_dir(out_svg.parent)
        try:
            if mode == "normalize":
                src = resolve(case_root, fig.get("source") or "")
                opts = dict(fig.get("normalize") or {})
                fig_report = normalize_svg(src, out_svg, style, asset_map, case_root, opts)
                report_name = f"{fid}.normalize_report.json"
            else:
                compose = fig.get("compose") or {}
                fig_report = compose_svg_file(compose, out_svg, style, asset_map, case_root)
                report_name = f"{fid}.compose_report.json"
            entry["svg"] = str(out_svg)
            entry["report"] = str(reports_dir / report_name)
            save_json(reports_dir / report_name, fig_report)
            if fig_report.get("warnings"):
                entry["warnings"] = fig_report["warnings"]
            if fig_report.get("style", {}).get("warnings"):
                entry["warnings"] = entry.get("warnings", []) + fig_report["style"]["warnings"]
        except Exception as e:
            entry["error"] = f"render failed: {e}"
            report["errors"].append(f"{fid}: {e}")
            report["figures"].append(entry)
            continue
        out_png_rel = fig.get("output_png")
        if out_png_rel:
            out_png = out_root / out_png_rel if not Path(out_png_rel).is_absolute() else Path(out_png_rel)
            svg_written = Path(entry.get("svg") or out_svg)
            w, h = _svg_target_size(svg_written, png_scale)
            bg = _background_for(style, fig.get("compose") if mode != "normalize" else None)
            ok, tool = render_png(svg_written, out_png, style, w, h, bg)
            if ok:
                entry["png"] = str(out_png)
                entry["png_tool"] = tool
            else:
                entry["png_error"] = tool
                report["errors"].append(f"{fid}: PNG failed: {tool}")
        report["figures"].append(entry)

    report["ok"] = not report["errors"]
    save_json(work_dir / "render_report.json", report)
    print(f"render: {'OK' if report['ok'] else 'PARTIAL'}")
    for e in report["errors"]:
        print("  ERROR:", e)
    print(f"report: {work_dir / 'render_report.json'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
