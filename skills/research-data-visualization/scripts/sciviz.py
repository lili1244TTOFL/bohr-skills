#!/usr/bin/env python3
"""Publication-oriented matplotlib helpers for research figures.

Mechanical helpers only: style, colour-blind-safe palette, panel labels and
figure export.  The choice of chart type, statistics and the interpretation of
the data remain with the executing model.
"""
from __future__ import annotations

import argparse
import importlib
import json
import platform
import sys
import tempfile
import warnings
from datetime import datetime
from pathlib import Path

# Okabe-Ito palette: colour-blind safe for the common forms of CVD.
PALETTE = [
    "#0072B2",  # blue
    "#D55E00",  # vermillion
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#E69F00",  # orange
    "#56B4E9",  # sky blue
    "#F0E442",  # yellow
    "#000000",  # black
]
PALETTE_NAMES = [
    "blue", "vermillion", "bluish green", "reddish purple",
    "orange", "sky blue", "yellow", "black",
]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
LINESTYLES = ["-", "--", "-.", ":"]

# Fonts that usually exist on Linux, Windows and macOS.  The first installed
# one becomes the primary sans-serif font so Chinese text does not render as
# missing-glyph boxes.
CJK_FONT_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK TC",
    "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN",
    "Microsoft YaHei", "SimHei", "PingFang SC", "Heiti SC",
    "STHeiti", "WenQuanYi Zen Hei", "WenQuanYi Micro Hei",
    "Arial Unicode MS", "Droid Sans Fallback",
]


def _mpl():
    """Import matplotlib in a headless-safe way and return (matplotlib, pyplot)."""
    import matplotlib

    try:
        matplotlib.use("Agg")
    except Exception:
        pass
    import matplotlib.pyplot as plt

    return matplotlib, plt


def available_cjk_font():
    """Return the first installed candidate CJK font name, or None."""
    try:
        from matplotlib import font_manager

        names = {f.name for f in font_manager.fontManager.ttflist}
    except Exception:
        return None
    for name in CJK_FONT_CANDIDATES:
        if name in names:
            return name
    return None


def environment_versions() -> dict:
    """Return Python and installed plotting-library versions for provenance."""
    versions = {"python": platform.python_version()}
    for module in ("numpy", "matplotlib", "pandas", "scipy", "PIL", "openpyxl"):
        try:
            versions[module] = getattr(importlib.import_module(module), "__version__", "unknown")
        except Exception:
            pass
    return versions


def apply_style(base_size: float = 8.0, font: str | None = None) -> dict:
    """Reset matplotlib rcParams and apply the publication style.

    Parameters
    ----------
    base_size:
        Reference font size in points.  Axis labels use this size, ticks and
        legends one point smaller, titles one point larger.
    font:
        Primary sans-serif family.  If None, an installed CJK-capable font is
        used when available, falling back to DejaVu Sans.
    """
    from cycler import cycler

    matplotlib, _ = _mpl()
    cjk = font or available_cjk_font()
    families = [cjk] if cjk else []
    if "DejaVu Sans" not in families:
        families.append("DejaVu Sans")

    matplotlib.rcdefaults()
    rc = matplotlib.rcParams
    rc.update({
        "figure.dpi": 120,
        "savefig.dpi": 300,
        "font.family": "sans-serif",
        "font.sans-serif": families,
        "font.size": base_size,
        "axes.titlesize": base_size + 1,
        "axes.labelsize": base_size,
        "xtick.labelsize": base_size - 1,
        "ytick.labelsize": base_size - 1,
        "legend.fontsize": base_size - 1,
        "legend.title_fontsize": base_size - 1,
        "figure.titlesize": base_size + 2,
        "figure.labelsize": base_size,
        "axes.linewidth": 0.8,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.minor.width": 0.6,
        "ytick.minor.width": 0.6,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "axes.grid": False,
        "axes.unicode_minus": False,
        "lines.linewidth": 1.5,
        "lines.markersize": 4.5,
        "errorbar.capsize": 2.5,
        "patch.linewidth": 0.6,
        "hatch.linewidth": 0.5,
        "legend.frameon": False,
        "legend.handlelength": 1.6,
        "savefig.bbox": None,
        "savefig.pad_inches": 0.0,
        "savefig.facecolor": "white",
        "savefig.transparent": False,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "figure.autolayout": False,
    })
    rc["axes.prop_cycle"] = cycler("color", PALETTE)
    return {"cjk_font": cjk, "families": families, "base_size": base_size}


def new_figure(width_mm: float = 85.0, height_mm: float = 60.0, **kwargs):
    """Create a figure with a physical size in millimetres.

    Defaults to 85 mm (single-column) width.  Callers should use the width
    requested by the case when one is given.
    """
    _, plt = _mpl()
    kwargs.setdefault("constrained_layout", True)
    return plt.figure(
        figsize=(width_mm / 25.4, height_mm / 25.4),
        **kwargs,
    )


def panel_label(ax, label: str, x: float = -0.12, y: float = 1.04, **kwargs):
    """Place a bold panel label such as A, B, C in axes coordinates."""
    kwargs.setdefault("ha", "right")
    kwargs.setdefault("va", "bottom")
    kwargs.setdefault("fontweight", "bold")
    kwargs.setdefault("fontsize", 10)
    return ax.text(x, y, label, transform=ax.transAxes, **kwargs)


def color(index: int) -> str:
    """Return a categorical colour from the colour-blind-safe palette."""
    return PALETTE[index % len(PALETTE)]


def marker(index: int) -> str:
    """Return a marker symbol that can carry a second visual channel."""
    return MARKERS[index % len(MARKERS)]


def linestyle(index: int) -> str:
    """Return a line style that can carry a second visual channel."""
    return LINESTYLES[index % len(LINESTYLES)]


def save_figure(
    fig,
    out_dir: str | Path,
    stem: str = "figure",
    formats: tuple[str, ...] = ("pdf", "png"),
    dpi: int = 300,
    bbox_inches: str | None = None,
    pad_inches: float = 0.0,
    transparent: bool = False,
) -> dict:
    """Save a figure as reproducible vector/raster files.

    PDF keeps text as embedded TrueType text (pdf.fonttype 42).  SVG is written
    with text converted to paths so missing fonts cannot silently change the
    layout; keep PDF as the primary editable vector output when possible.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    matplotlib, _ = _mpl()
    files = []
    glyph_warnings = []
    for fmt in formats:
        fmt = fmt.lower().lstrip(".")
        path = out / f"{stem}.{fmt}"
        save_kwargs = dict(
            format=fmt,
            dpi=dpi,
            bbox_inches=bbox_inches,
            pad_inches=pad_inches,
            facecolor="white",
            transparent=transparent,
        )
        if fmt == "pdf":
            # Fixed dates keep identical inputs byte-for-byte reproducible.
            save_kwargs["metadata"] = {
                "Title": stem,
                "Creator": "sciviz.py",
                "Producer": "matplotlib",
                "CreationDate": datetime(2000, 1, 1, 0, 0, 0),
                "ModDate": datetime(2000, 1, 1, 0, 0, 0),
            }
        rc_context = {"svg.fonttype": "path"}
        if bbox_inches is None:
            rc_context["savefig.bbox"] = None
        with matplotlib.rc_context(rc_context):
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                fig.savefig(path, **save_kwargs)
            for caught_warning in caught:
                message = str(caught_warning.message)
                if "glyph" in message.lower() or "missing from font" in message.lower():
                    if message not in glyph_warnings:
                        glyph_warnings.append(message)
        files.append({
            "path": str(path),
            "format": fmt,
            "bytes": path.stat().st_size,
        })
    return {
        "stem": stem,
        "out_dir": str(out),
        "files": files,
        "dpi": dpi,
        "bbox_inches": bbox_inches,
        "cjk_font": available_cjk_font(),
        "glyph_warnings": glyph_warnings,
        "versions": environment_versions(),
    }


def self_test() -> dict:
    """Render a tiny synthetic figure in a temporary directory to test tools."""
    import numpy as np

    apply_style()
    _, plt = _mpl()
    fig = new_figure(85, 60)
    ax = fig.add_subplot(111)
    x = np.arange(3)
    means = np.array([2.1, 2.8, 3.0])
    errs = np.array([0.2, 0.25, 0.3])
    ax.bar(x, means, yerr=errs, capsize=2.5, width=0.6,
           color=[color(i) for i in range(3)], edgecolor="black", linewidth=0.5)
    ax.set_xticks(x, ["Group A", "Group B", "Group C"])
    ax.set_ylabel("Synthetic response (unit)")
    ax.set_xlabel("Synthetic group")
    ax.set_ylim(0, 3.6)
    ax.set_title("Synthetic self-test (example, not a result)")
    panel_label(ax, "A")
    with tempfile.TemporaryDirectory() as tmp:
        info = save_figure(fig, tmp, "selftest", formats=("pdf", "png"), dpi=300)
        ok = all(
            Path(f["path"]).exists() and Path(f["path"]).stat().st_size > 0
            for f in info["files"]
        )
        names = [Path(f["path"]).name for f in info["files"]]
        sizes = [f["bytes"] for f in info["files"]]
    plt.close(fig)
    return {
        "ok": ok,
        "cjk_font": info["cjk_font"],
        "files_example_names": names,
        "bytes": sizes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="render a small synthetic figure")
    parser.add_argument("--font", action="store_true", help="report the selected CJK font")
    parser.add_argument("--palette", action="store_true", help="print the palette")
    args = parser.parse_args(argv)
    if args.self_test:
        print(json.dumps(self_test(), ensure_ascii=False, indent=2))
        return 0
    if args.font:
        print(json.dumps({"cjk_font": available_cjk_font()}, ensure_ascii=False, indent=2))
        return 0
    if args.palette:
        print(json.dumps({
            "palette": [{"name": n, "hex": h} for n, h in zip(PALETTE_NAMES, PALETTE)],
            "markers": MARKERS,
            "linestyles": LINESTYLES,
        }, ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
