#!/usr/bin/env python3
"""Minimal calling example for the Skill.  All data here are synthetic."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sciviz  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", help="CSV with group,subject,value (synthetic example only)")
    parser.add_argument("out", help="output directory")
    args = parser.parse_args()

    df = pd.read_csv(args.data)
    order = list(dict.fromkeys(df["group"].astype(str)))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    style = sciviz.apply_style(base_size=8)
    fig = sciviz.new_figure(85, 65)
    ax = fig.add_subplot(111)
    summary = []
    for i, group in enumerate(order):
        vals = df.loc[df["group"].astype(str) == group, "value"].astype(float).dropna().to_numpy()
        offsets = np.linspace(-0.08, 0.08, len(vals)) if len(vals) > 1 else np.array([0.0])
        ax.scatter(
            i + offsets, vals, s=20, marker=sciviz.marker(i), zorder=3,
            facecolors="white", edgecolors=sciviz.color(i), linewidths=1.0,
        )
        mean = float(vals.mean())
        sd = float(vals.std(ddof=1)) if len(vals) > 1 else None
        if sd is not None:
            ax.errorbar(i, mean, yerr=sd, fmt=sciviz.marker(i), color="black",
                        capsize=3, markersize=5, zorder=4)
        summary.append({"group": group, "n": int(len(vals)), "mean": round(mean, 4),
                        "sd": None if sd is None else round(sd, 4)})

    ax.set_xticks(range(len(order)), [f"{g} (n={row['n']})" for g, row in zip(order, summary)])
    ax.set_xlabel("Synthetic group")
    ax.set_ylabel("Synthetic response (unit)")
    ax.set_title("Example only: synthetic data, not a case result")
    ax.set_ylim(0, max(df["value"].astype(float).max() * 1.2, 1.0))

    plotted_rows = []
    for group in order:
        sub = df.loc[df["group"].astype(str) == group, ["subject", "value"]].copy()
        sub["value"] = pd.to_numeric(sub["value"], errors="coerce")
        sub = sub.dropna(subset=["value"])
        vals = sub["value"].to_numpy(dtype=float)
        n = int(len(vals))
        mean_val = float(vals.mean()) if n else None
        sd_val = float(vals.std(ddof=1)) if n > 1 else None
        for subject, value in zip(sub["subject"].astype(str), vals):
            plotted_rows.append({
                "panel": "example",
                "series": group,
                "subject": subject,
                "y": round(float(value), 6),
                "n": n,
                "statistic": "raw observation",
                "group_mean": None if mean_val is None else round(mean_val, 6),
                "group_sd": None if sd_val is None else round(sd_val, 6),
                "error_bar": "group SD",
                "unit": "synthetic unit",
                "source": "example_data.csv",
            })
    pd.DataFrame(plotted_rows).to_csv(out / "figure_data.csv", index=False, encoding="utf-8")

    info = sciviz.save_figure(fig, out, "example_figure", formats=("pdf", "png"), dpi=300)
    import matplotlib.pyplot as plt
    plt.close(fig)

    caption_stats = "; ".join(
        f"{row['group']} mean = {row['mean']:.4f}"
        + (f", {row['group']} SD = {row['sd']:.4f}" if row["sd"] is not None else "")
        for row in summary
    )
    caption = (
        "Figure example (synthetic data, not a formal case result). "
        "Dots are individual synthetic observations; center markers and vertical bars show "
        "the group mean and SD (n = 6 per group). "
        f"{caption_stats}. "
        "Data: example_data.csv; synthetic illustration of the Skill interface only."
    )
    (out / "caption.md").write_text(caption + "\n", encoding="utf-8")

    reported_numbers = []
    for row in summary:
        reported_numbers.append({
            "label": f"{row['group']} mean",
            "display": f"{row['group']} mean = {row['mean']:.4f}",
            "value": f"{row['mean']:.4f}",
            "where": ["caption"],
        })
        if row["sd"] is not None:
            reported_numbers.append({
                "label": f"{row['group']} SD",
                "display": f"{row['group']} SD = {row['sd']:.4f}",
                "value": f"{row['sd']:.4f}",
                "where": ["caption"],
            })

    result = {
        "case_id": "example-synthetic",
        "status": "ok",
        "example": True,
        "summary": "Synthetic two-group example; not a formal case result.",
        "artifacts": ["example_figure.pdf", "example_figure.png", "caption.md", "figure_data.csv"],
        "evidence": [
            {"claim": "Each plotted dot is one row of example_data.csv",
             "figure_element": "scatter points", "source": "example_data.csv (synthetic); figure_data.csv rows"},
            {"claim": "Mean and SD are computed per group from the synthetic values",
             "figure_element": "center marker and vertical bar", "source": "figure_data.csv group_mean/group_sd"},
        ],
        "reported_numbers": reported_numbers,
        "uncertainty": ["Synthetic example; no scientific inference is intended."],
        "checks": [
            "Mechanical: exported PDF and PNG exist; PNG DPI checked separately with audit.py.",
            "Visual: inspect the rendered figure at publication width.",
        ],
        "changes": ["Created from the minimal example; no case data were used."],
        "output_contract": {},
        "style": style,
        "export": info,
        "summary_values": summary,
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "files": info["files"],
                      "summary_values": summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
