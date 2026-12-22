#!/usr/bin/env python3
"""Check exported PDF/PNG files against the actual .pptx."""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import pptx_inspect  # noqa: E402


def _pdf_pages(path):
    try:
        info = shutil.which("pdfinfo")
        if info:
            out = subprocess.run([info, str(path)], capture_output=True, encoding="utf-8", errors="replace", timeout=30).stdout
            m = re.search(r"^Pages:\s+(\d+)", out, re.M)
            if m:
                return int(m.group(1)), "pdfinfo"
    except Exception:
        pass
    data = Path(path).read_bytes()
    return len(re.findall(rb"/Type\s*/Page\b", data)), "regex"


def _pdf_fonts(path):
    try:
        tool = shutil.which("pdffonts")
        if tool:
            out = subprocess.run([tool, str(path)], capture_output=True, encoding="utf-8", errors="replace", timeout=30).stdout
            fonts = []
            for line in out.splitlines()[2:]:
                parts = line.split()
                if parts:
                    fonts.append(parts[0])
            return fonts, "pdffonts"
    except Exception:
        pass
    data = Path(path).read_bytes()
    fonts = sorted(set(m.decode("latin-1", "ignore") for m in re.findall(rb"/BaseFont\s*/([A-Za-z0-9+\-,._]+)", data)))
    return fonts, "regex"


def _png_info(path):
    try:
        from PIL import Image

        with Image.open(path) as im:
            if im.format != "PNG":
                return None
            im.load()
            rgba = im.convert("RGBA")
            white = Image.new("RGBA", im.size, "white")
            white.alpha_composite(rgba)
            return im.size, all(lo == hi for lo, hi in white.getextrema()), hashlib.sha256(white.tobytes()).digest()
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--export-dir", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--expect-slides", type=int, default=None)
    ap.add_argument("--require-pdf", action="store_true")
    args = ap.parse_args(argv)
    pptx_path = Path(args.pptx)
    export_dir = Path(args.export_dir)
    errors, warnings = [], []

    def err(code, message):
        errors.append({"code": code, "message": message})

    def warn(code, message):
        warnings.append({"code": code, "message": message})

    data = pptx_inspect.inspect(pptx_path)
    slide_count = data["slide_count"]
    expect = args.expect_slides if args.expect_slides is not None else slide_count
    if expect != slide_count:
        err("slide_count_mismatch", f"expected {expect} slides but pptx has {slide_count}")

    if not export_dir.is_dir():
        err("export_dir_missing", f"export dir not found: {export_dir}")
        report = {"pptx": str(pptx_path), "export_dir": str(export_dir), "errors": errors, "warnings": warnings, "ok": False}
        out = Path(args.out) if args.out else export_dir / "export_check.json"
        common.save_json(out, report)
        print(f"export_check: FAILED  {errors[0]['message']}")
        return 1

    pdfs = sorted(export_dir.rglob("*.pdf"))
    pngs = sorted(export_dir.rglob("*.png"))
    numbered = [(int(m[1]), p) for p in pngs
                if (m := re.fullmatch(r"page-(\d+)", p.stem, re.I))]
    if numbered:
        found = sorted(n for n, _ in numbered)
        if found != list(range(1, slide_count + 1)):
            err("png_sequence", f"Expected page-1 to page-{slide_count}, found {found}")
        if len(numbered) == len(pngs):
            pngs = [p for _, p in sorted(numbered)]
    pdf_info = None
    fonts_info = {"fonts": [], "method": None}
    if not pdfs:
        (err if args.require_pdf else warn)("no_pdf", "no exported PDF found under export dir")
    else:
        pdf = pdfs[0]
        try:
            pages, method = _pdf_pages(pdf)
            pdf_info = {"path": str(pdf), "pages": pages, "page_count_method": method, "bytes": pdf.stat().st_size}
            if pages != slide_count:
                err("pdf_page_count", f"PDF has {pages} pages but pptx has {slide_count} slides")
        except Exception as exc:
            err("pdf_unreadable", f"could not count PDF pages: {exc}")
        try:
            fonts, method = _pdf_fonts(pdf)
            fonts_info = {"fonts": fonts, "method": method}
        except Exception as exc:
            warn("pdf_fonts_unreadable", f"could not read PDF fonts: {exc}")

    png_info = []
    sizes = set()
    seen_pages = {}
    for p in pngs:
        decoded = _png_info(p)
        sz = decoded[0] if decoded else None
        if decoded:
            _, blank, digest = decoded
            if blank:
                err("png_blank", f"{p.name} has no visible detail")
            key = (sz, digest)
            if key in seen_pages:
                warn("png_duplicate", f"{p.name} matches {seen_pages[key]}; confirm intentional repetition")
            seen_pages[key] = p.name
        if not sz:
            err("png_decode", f"Cannot decode {p.name} as PNG. Check Pillow and re-export.")
        png_info.append({"path": str(p), "size": sz, "bytes": p.stat().st_size})
        if sz:
            sizes.add(sz)
    if not pngs:
        warn("no_png", "no exported PNG found under export dir")
    else:
        if len(pngs) != slide_count:
            err("png_count", f"PNG count {len(pngs)} != slide count {slide_count}")
        if len(sizes) > 1:
            warn("png_size_inconsistent", f"PNG page sizes differ: {sorted(sizes)}")

    # theme/used font comparison (best effort, with common localized aliases)
    used_fonts = set()
    for name in (data.get("summary", {}).get("fonts_used") or {}):
        if not name.endswith("pt"):
            used_fonts.add(name)
    theme = data.get("theme") or {}
    for kind in ("major", "minor"):
        for k in ("latin", "ea", "cs"):
            v = (theme.get(kind) or {}).get(k)
            if v:
                used_fonts.add(v)
    aliases = {
        "等线": "DengXian",
        "等线 light": "DengXian Light",
        "等线light": "DengXian Light",
        "微软雅黑": "Microsoft YaHei",
        "宋体": "SimSun",
        "黑体": "SimHei",
        "思源黑体": "Source Han Sans",
        "宋体-简": "Songti SC",
    }

    def _norm_font(name):
        s = re.sub(r"^[A-Z]{6}\+", "", str(name)).strip().lower()
        s = aliases.get(s, aliases.get(s.replace(" ", ""), s))
        return re.sub(r"[\s\-_]+", "", s.lower())

    pdf_norm = {_norm_font(f) for f in fonts_info.get("fonts", [])}
    missing = []
    for f in sorted(used_fonts):
        if not f:
            continue
        nf = _norm_font(f)
        if nf and not any(nf in pf or pf in nf for pf in pdf_norm):
            missing.append(f)
    if fonts_info.get("fonts"):
        if missing:
            warn("font_not_in_pdf", f"fonts used/theme not found in PDF font list: {missing[:10]}")
    else:
        warn("pdf_fonts_unchecked", "no PDF font list available; font substitution not verified")

    # stale export
    try:
        mt = pptx_path.stat().st_mtime
        for item in [i["path"] for i in ([pdf_info] if pdf_info else []) + png_info]:
            if Path(item).stat().st_mtime + 1.0 < mt:
                warn("export_stale", f"export older than pptx: {item}")
                break
    except Exception:
        pass

    report = {
        "pptx": str(pptx_path),
        "pptx_slides": slide_count,
        "export_dir": str(export_dir),
        "pdf": pdf_info,
        "fonts": fonts_info,
        "used_or_theme_fonts": sorted(used_fonts),
        "pngs": png_info,
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
        "counts": {"errors": len(errors), "warnings": len(warnings)},
    }
    out = Path(args.out) if args.out else export_dir / "export_check.json"
    common.save_json(out, report)
    print(f"export_check: {'OK' if not errors else 'FAILED'}  slides={slide_count} pdf={pdf_info['pages'] if pdf_info else None} pngs={len(pngs)} errors={len(errors)} warnings={len(warnings)}")
    for e in errors:
        print(f"  ERROR {e['code']}: {e['message']}")
    for w in warnings:
        print(f"  WARN  {w['code']}: {w['message']}")
    print(f"report -> {out}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
