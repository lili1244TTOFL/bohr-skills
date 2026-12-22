#!/usr/bin/env python3
"""Model-specified, deterministic builder for common scientific figures.

The executing model chooses the panels, data roles, chart type, summary
statistic and statistical test in a JSON specification.  This module compiles
that specification into a publication-oriented figure, caption, figure data,
and a draft result.  It is deliberately limited to:
  * group_summary: one continuous response by a categorical group
  * scatter: two continuous variables by a categorical group
Other designs must use the manual matplotlib flow in the Skill.
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
import warnings
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np
import pandas as pd
from scipy import stats

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import sciviz

HERE = Path(__file__).resolve().parent


# ----------------------------- formatting ---------------------------------

def fmt_p(p) -> str:
    if p is None or not math.isfinite(float(p)):
        return "n/a"
    p = float(p)
    if p < 0.001:
        return f"{p:.2e}"
    return f"{p:.3g}"


def fmt_num(x, digits: int = 3) -> str:
    # Kept separate from fmt_p so caption/display strings use one convention.
    if x is None or not math.isfinite(float(x)):
        return "n/a"
    return f"{float(x):.{digits}f}"


def p_display(p) -> str:
    return f"p = {fmt_p(p)}"


# ----------------------------- data loading --------------------------------

def _resolve(path_str: str, base: Path) -> Path:
    p = Path(path_str)
    if not p.is_absolute():
        p = (base / p).resolve()
    return p


def load_table(spec: dict, base: Path) -> pd.DataFrame:
    path = _resolve(spec["data"], base)
    if not path.exists():
        raise FileNotFoundError(f"input data not found: {path}")
    suffix = path.suffix.lower()
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        sql = spec.get("sql")
        table = spec.get("table")
        con = sqlite3.connect(str(path))
        try:
            if sql:
                return pd.read_sql_query(sql, con)
            if table:
                return pd.read_sql_query(f'SELECT * FROM "{table.replace(chr(34), chr(34)+chr(34))}"', con)
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()]
            if not tables:
                raise ValueError(f"no tables in {path}")
            return pd.read_sql_query(f'SELECT * FROM "{tables[0].replace(chr(34), chr(34)+chr(34))}"', con)
        finally:
            con.close()
    if suffix in {".xlsx", ".xlsm"}:
        sheet = spec.get("sheet", 0)
        return pd.read_excel(path, sheet_name=sheet)
    sep = spec.get("sep")
    if sep is None:
        sep = "\t" if suffix == ".tsv" else ","
    last = None
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return pd.read_csv(path, sep=sep, encoding=enc, na_values=spec.get("na_values", None))
        except UnicodeDecodeError as exc:
            last = exc
    raise last


def _numeric(series: pd.Series) -> tuple[pd.Series, int]:
    vals = pd.to_numeric(series, errors="coerce")
    invalid = int((series.notna() & vals.isna()).sum())
    return vals, invalid


def _expand_group(frame: pd.DataFrame, panel: dict) -> tuple[pd.DataFrame, dict]:
    """Allow a model to define group bins without mutating the input file."""
    spec = panel.get("group")
    if not isinstance(spec, dict):
        return frame, panel
    source = spec.get("column") or spec.get("source")
    if not source:
        raise ValueError("group mapping needs 'column'")
    mapping = spec.get("map")
    bins = spec.get("bins")
    labels = spec.get("labels")
    col = spec.get("name", "__group_derived__")
    out = frame.copy()
    if mapping:
        normalized_map = {str(k): v for k, v in mapping.items()}
        out[col] = out[source].astype(str).map(normalized_map)
    elif bins and labels:
        if len(labels) != len(bins) - 1:
            raise ValueError("group labels must have len(bins)-1 entries")
        out[col] = pd.cut(
            pd.to_numeric(out[source], errors="coerce"), bins=bins, labels=labels,
            right=bool(spec.get("right", True)), include_lowest=bool(spec.get("include_lowest", True)),
            ordered=True,
        ).astype("object")
    else:
        raise ValueError("group mapping needs map or bins+labels")
    panel2 = dict(panel)
    panel2["group"] = col
    panel2["group_original"] = spec
    return out, panel2


def _unique_order(frame: pd.DataFrame, col: str, requested=None) -> list[str]:
    present = [str(x) for x in frame[col].dropna().astype(str).unique()]
    if requested:
        wanted = [str(x) for x in requested]
        return [x for x in wanted if x in present] + [x for x in present if x not in wanted]
    return present


# ----------------------------- descriptive stats ---------------------------

def summarize_values(vals: np.ndarray, alpha: float = 0.05) -> dict:
    n = int(len(vals))
    if n == 0:
        return {"n": 0}
    mean = float(np.mean(vals))
    sd = float(np.std(vals, ddof=1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n else 0.0
    tcrit = float(stats.t.ppf(1.0 - alpha / 2.0, n - 1)) if n > 1 else 0.0
    q1, med, q3 = (float(v) for v in np.percentile(vals, [25, 50, 75]))
    return {
        "n": n,
        "mean": mean,
        "sd": sd,
        "se": se,
        "ci95_low": mean - tcrit * se,
        "ci95_high": mean + tcrit * se,
        "median": med,
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "min": float(np.min(vals)),
        "max": float(np.max(vals)),
    }


def _shapiro(vals: np.ndarray):
    if len(vals) < 3 or np.ptp(vals) == 0:
        return None
    try:
        r = stats.shapiro(vals)
        return {"W": float(r.statistic), "p": float(r.pvalue)}
    except Exception:
        return None


def holm_adjust(pvals: list[float]) -> list[float]:
    m = len(pvals)
    out = [1.0] * m
    ordered = sorted(range(m), key=lambda i: pvals[i])
    running = 0.0
    for rank, idx in enumerate(ordered):
        adjusted = min(1.0, pvals[idx] * (m - rank))
        running = max(running, adjusted)
        out[idx] = running
    return out


def _ewma_df(groups: list[np.ndarray]) -> float:
    # Welch-Satterthwaite degrees of freedom for a Welch ANOVA-like contrast.
    terms = []
    for a in groups:
        n = len(a)
        if n < 2:
            return float("nan")
        terms.append((float(np.var(a, ddof=1)) / n, n))
    num = sum(x for x, _ in terms) ** 2
    den = sum((x * x) / (n - 1) for x, n in terms)
    return num / den if den > 0 else float("nan")


def global_test(arrays: list[np.ndarray], names: list[str], method: str) -> dict | None:
    if method in (None, "none") or len(arrays) < 2:
        return None
    k = len(arrays)
    n = sum(len(a) for a in arrays)
    if method == "anova":
        r = stats.f_oneway(*arrays)
        allv = np.concatenate(arrays)
        ss_between = sum(len(a) * (a.mean() - allv.mean()) ** 2 for a in arrays)
        ss_total = float(np.sum((allv - allv.mean()) ** 2))
        return {
            "method": "One-way ANOVA",
            "statistic": "F",
            "stat": float(r.statistic),
            "p": float(r.pvalue),
            "df": [k - 1, n - k],
            "effect": {"name": "eta_squared", "value": float(ss_between / ss_total) if ss_total > 0 else None},
        }
    if method == "welch":
        r = stats.f_oneway(*arrays, equal_var=False)
        df2 = _ewma_df(arrays)
        return {
            "method": "Welch one-way ANOVA",
            "statistic": "F",
            "stat": float(r.statistic),
            "p": float(r.pvalue),
            "df": [k - 1, df2],
            "effect": {"name": "omega_squared", "value": None},
        }
    if method == "kruskal":
        r = stats.kruskal(*arrays)
        H = float(r.statistic)
        eps = (H - k + 1) / (n - k) if n > k else None
        return {
            "method": "Kruskal-Wallis",
            "statistic": "H",
            "stat": H,
            "p": float(r.pvalue),
            "df": [k - 1],
            "effect": {"name": "epsilon_squared", "value": None if eps is None else float(max(0.0, eps))},
        }
    raise ValueError(f"unsupported global test: {method}")


def pairwise_test(arrays: list[np.ndarray], names: list[str], method: str, alpha: float) -> list[dict]:
    if method in (None, "none") or len(arrays) < 2:
        return []
    out = []
    if method == "tukey":
        r = stats.tukey_hsd(*arrays)
        ci = r.confidence_interval(1.0 - alpha)
        for i in range(len(arrays)):
            for j in range(i + 1, len(arrays)):
                out.append({
                    "index": f"{i}_{j}",
                    "group_a": names[i],
                    "group_b": names[j],
                    "statistic": "Tukey HSD",
                    "p_raw": None,
                    "p_adjusted": float(r.pvalue[i, j]),
                    "mean_diff": float(r.statistic[i, j]),
                    "ci95_low": float(ci.low[i, j]),
                    "ci95_high": float(ci.high[i, j]),
                    "significant": bool(r.pvalue[i, j] < alpha),
                })
        return out
    if method == "games_howell":
        k = len(arrays)
        for i in range(k):
            for j in range(i + 1, k):
                a, b = arrays[i], arrays[j]
                ni, nj = len(a), len(b)
                if ni < 2 or nj < 2:
                    continue
                vi, vj = float(np.var(a, ddof=1)) / ni, float(np.var(b, ddof=1)) / nj
                se = math.sqrt(vi + vj)
                diff = float(np.mean(a) - np.mean(b))
                den = (vi * vi) / (ni - 1) + (vj * vj) / (nj - 1)
                df = ((vi + vj) ** 2) / den if den > 0 else float("nan")
                q = abs(diff) / math.sqrt(0.5 * (vi + vj)) if (vi + vj) > 0 else 0.0
                p = float(stats.studentized_range.sf(q, k, df)) if math.isfinite(df) else float("nan")
                qcrit = float(stats.studentized_range.ppf(1.0 - alpha, k, df)) if math.isfinite(df) else float("nan")
                half = qcrit * math.sqrt(0.5 * (vi + vj)) if math.isfinite(qcrit) else float("nan")
                out.append({
                    "index": f"{i}_{j}",
                    "group_a": names[i],
                    "group_b": names[j],
                    "statistic": "Games-Howell",
                    "p_raw": None,
                    "p_adjusted": p,
                    "mean_diff": diff,
                    "ci95_low": diff - half,
                    "ci95_high": diff + half,
                    "df": df,
                    "significant": bool(p < alpha),
                })
        return out
    if method == "mannwhitney_holm":
        raw = []
        for i in range(len(arrays)):
            for j in range(i + 1, len(arrays)):
                r = stats.mannwhitneyu(arrays[i], arrays[j], alternative="two-sided")
                raw.append((i, j, float(r.statistic), float(r.pvalue)))
        adjusted = holm_adjust([x[3] for x in raw])
        for (i, j, u, p), pa in zip(raw, adjusted):
            n1, n2 = len(arrays[i]), len(arrays[j])
            rb = 1.0 - 2.0 * u / (n1 * n2) if n1 and n2 else None
            out.append({
                "index": f"{i}_{j}",
                "group_a": names[i],
                "group_b": names[j],
                "statistic": "Mann-Whitney U",
                "U": u,
                "p_raw": p,
                "p_adjusted": pa,
                "rank_biserial": rb,
                "significant": bool(pa < alpha),
            })
        return out
    raise ValueError(f"unsupported pairwise test: {method}")


def test_displays(test: dict | None) -> tuple[str, str, str]:
    """Return (stat_display, p_display, full_display)."""
    if not test:
        return "", "", ""
    meth = test["method"]
    sym = test["statistic"]
    df = test.get("df", [])
    df_text = f"({', '.join(str(int(x)) for x in df)})" if df else ""
    stat_text = f"{sym}{df_text} = {test['stat']:.2f}"
    p_text = p_display(test["p"])
    full = f"{meth}: {stat_text}; {p_text}"
    return stat_text, p_text, full


# ----------------------------- drawing -------------------------------------

def _jitter(n: int, half: float, seed: int) -> np.ndarray:
    if n <= 1:
        return np.zeros(n)
    return np.random.default_rng(seed).uniform(-half, half, n)


def _panel_title(ax, title: str, full_test: str):
    t = title.strip()
    if full_test:
        ax.set_title((t + "\n" + full_test) if t else full_test, fontsize=8)
    elif t:
        ax.set_title(t, fontsize=8)


def _draw_group_panel(ax, frame: pd.DataFrame, panel: dict, pid: str, alpha: float, seed: int) -> dict:
    ycol = panel["y"]
    gcol = panel["group"]
    names = _unique_order(frame, gcol, panel.get("order"))
    arrays = [frame.loc[frame[gcol].astype(str) == g, ycol].to_numpy(dtype=float) for g in names]
    if not any(len(a) for a in arrays):
        raise ValueError(f"panel {pid}: no observations after missing-value handling")
    summary_kind = panel.get("summary", "mean_ci")
    chart = panel.get("chart", "violin")
    diag = {}
    if panel.get("diagnostics", True):
        diag["shapiro"] = {g: _shapiro(a) for g, a in zip(names, arrays)}
        try:
            lv = stats.levene(*arrays, center="median")
            diag["levene"] = {"statistic": float(lv.statistic), "p": float(lv.pvalue)}
        except Exception:
            diag["levene"] = None
    gt = global_test(arrays, names, panel.get("global", "none"))
    pairs = pairwise_test(arrays, names, panel.get("posthoc", "none"), alpha)
    for pair in pairs:
        pair["index"] = pair["index"] if "index" in pair else f"{names.index(pair['group_a'])}_{names.index(pair['group_b'])}"
    pair_by_key = {p["index"]: p for p in pairs}
    # summaries are computed for every group, including the display fields.
    group_summaries = {}
    for g, a in zip(names, arrays):
        s = summarize_values(a, alpha)
        s["display_group"] = g
        if summary_kind == "mean_ci":
            s["summary_label"] = "mean"
            s["summary_value"] = s.get("mean")
            s["summary_display"] = f"{g} mean = {fmt_num(s.get('mean'))}"
        else:
            s["summary_label"] = "median"
            s["summary_value"] = s.get("median")
            s["summary_display"] = f"{g} median = {fmt_num(s.get('median'))}"
        group_summaries[g] = s
    positions = np.arange(len(names), dtype=float)
    colors = [sciviz.color(i) for i in range(len(names))]
    markers = [sciviz.marker(i) for i in range(len(names))]
    if chart == "box":
        bp = ax.boxplot(
            arrays, positions=positions, widths=0.62, patch_artist=True, showfliers=False,
            medianprops={"color": "black", "linewidth": 1.1},
            whiskerprops={"color": "black", "linewidth": 0.6},
            capprops={"color": "black", "linewidth": 0.6},
            boxprops={"linewidth": 0.7},
        )
        for patch, color in zip(bp["boxes"], colors):
            patch.set_facecolor(color)
            patch.set_alpha(0.22)
            patch.set_edgecolor(color)
    else:
        parts = ax.violinplot(arrays, positions=positions, widths=0.62, showmeans=False,
                              showmedians=False, showextrema=False, points=200)
        for body, color in zip(parts["bodies"], colors):
            body.set_facecolor(color)
            body.set_edgecolor(color)
            body.set_alpha(0.22)
            body.set_linewidth(0.6)
    seed = int(panel.get("jitter_seed", seed))
    for i, (g, a) in enumerate(zip(names, arrays)):
        off = _jitter(len(a), float(panel.get("jitter", 0.16)), seed + i)
        ax.scatter(i + off, a, s=float(panel.get("point_size", 9)), marker=markers[i],
                   facecolors=colors[i], edgecolors="none", alpha=0.62, zorder=3)
    if summary_kind == "mean_ci":
        for i, g in enumerate(names):
            s = group_summaries[g]
            if s.get("n", 0) < 2:
                continue
            ax.errorbar(i, s["mean"], yerr=[[s["mean"] - s["ci95_low"]], [s["ci95_high"] - s["mean"]]],
                        fmt="D", color="black", ecolor="black", elinewidth=1.1, capsize=2.5,
                        markersize=4.5, markerfacecolor="black", markeredgecolor="white",
                        markeredgewidth=0.5, zorder=6)
    else:
        for i, g in enumerate(names):
            s = group_summaries[g]
            if s.get("n", 0) < 2:
                continue
            ax.errorbar(i, s["median"], yerr=[[s["median"] - s["q1"]], [s["q3"] - s["median"]]],
                        fmt="o", color="black", ecolor="black", elinewidth=1.0, capsize=2.2,
                        markersize=3.2, markerfacecolor="black", zorder=6)
    if panel.get("show_summary_labels", True):
        ticklabels = []
        for g in names:
            s = group_summaries[g]
            if summary_kind == "mean_ci":
                lab = f"{s['mean']:.2f} [{s['ci95_low']:.2f}, {s['ci95_high']:.2f}]"
            else:
                lab = f"{s['median']:.2f} [{s['q1']:.2f}, {s['q3']:.2f}]"
            ticklabels.append(f"{g}\n(n = {s.get('n', 0)})\n{lab}")
    else:
        ticklabels = [f"{g}\n(n = {group_summaries[g].get('n', 0)})" for g in names]
    ax.set_xticks(positions, ticklabels, fontsize=6.2)
    ax.set_xlim(-0.55, len(names) - 0.45)
    ax.set_xlabel(panel.get("x_label", gcol), fontsize=8)
    ax.set_ylabel(panel.get("y_label", ycol), fontsize=8)
    if panel.get("legend", True):
        handles = [Line2D([0], [0], linestyle="none", marker=markers[i], color="none",
                          markerfacecolor=colors[i], markeredgecolor="none",
                          markersize=4.5, label=names[i]) for i in range(len(names))]
        if summary_kind == "mean_ci":
            handles.append(Line2D([0], [0], linestyle="none", marker="D", color="none",
                                  markerfacecolor="black", markeredgecolor="white",
                                  markersize=4.5, label="group mean ± 95% CI"))
        else:
            handles.append(Line2D([0], [0], linestyle="none", marker="o", color="none",
                                  markerfacecolor="black", markeredgecolor="white",
                                  markersize=4, label="group median ± IQR"))
        ax.figure.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.0),
                         ncol=len(handles), frameon=False, fontsize=6.0,
                         handlelength=0.9, columnspacing=0.6, handletextpad=0.25)
        engine = ax.figure.get_layout_engine()
        if engine is not None:
            engine.set(rect=(0.0, 0.14, 1.0, 0.86))
    # Choose which pairwise brackets to display.
    show_pairs = panel.get("show_pairs", "all")
    displayed = pairs if show_pairs == "all" else [p for p in pairs if p["significant"]] if show_pairs == "significant" else []
    displayed = sorted(displayed, key=lambda p: (-(names.index(p["group_b"]) - names.index(p["group_a"])),
                                                 names.index(p["group_a"])))
    spans = sorted({names.index(p["group_b"]) - names.index(p["group_a"]) for p in displayed}, reverse=True)
    max_y = max((float(np.max(a)) for a in arrays if len(a)), default=1.0)
    min_y = min((float(np.min(a)) for a in arrays if len(a)), default=0.0)
    span = max(max_y - min_y, 1e-6)
    base = max_y + 0.08 * span
    step = 0.10 * span
    bracket_levels = {}
    if displayed:
        for idx, sp in enumerate(spans):
            bracket_levels[sp] = base + (len(spans) - 1 - idx) * step
        top = base + (len(spans) - 1) * step + 0.8 * step
    else:
        top = max_y + 0.08 * span
    ax.set_ylim(min_y - 0.06 * span, top)
    for pair in displayed:
        i = names.index(pair["group_a"])
        j = names.index(pair["group_b"])
        y = bracket_levels[j - i]
        h = 0.18 * step
        ax.plot([i, i, j, j], [y - h, y, y, y - h], color="black", linewidth=0.7, clip_on=False, zorder=7)
        ax.text((i + j) / 2.0, y + 0.12 * step, p_display(pair["p_adjusted"]),
                ha="center", va="bottom", fontsize=6.4, zorder=8)
    _panel_title(ax, panel.get("title", ""), test_displays(gt)[2])
    if panel.get("panel_label", len(names) > 0):
        # Only labelled when the caller asks for it; multi-panel figures usually do.
        pass
    return {
        "kind": "group_summary",
        "names": names,
        "arrays": [a.tolist() for a in arrays],
        "statistics": {
            "groups": group_summaries,
            "diagnostics": diag,
            "global": gt,
            "pairwise": pairs,
            "pairwise_by_key": pair_by_key,
            "alpha": alpha,
            "summary": summary_kind,
            "chart": chart,
        },
        "displayed_pair_pairs": [p["index"] for p in displayed],
        "colors": dict(zip(names, colors)),
        "markers": dict(zip(names, markers)),
    }


def _draw_scatter_panel(ax, frame: pd.DataFrame, panel: dict, pid: str) -> dict:
    xcol, ycol, gcol = panel["x"], panel["y"], panel.get("group")
    names = _unique_order(frame, gcol, panel.get("order")) if gcol else [panel.get("series_name", "all")]
    corr_method = panel.get("correlation", "pearson")
    rows = []
    corr = {}
    for i, g in enumerate(names):
        sub = frame if not gcol else frame.loc[frame[gcol].astype(str) == g]
        x = sub[xcol].to_numpy(dtype=float)
        y = sub[ycol].to_numpy(dtype=float)
        if len(x) < 2:
            r = p = None
        else:
            try:
                rr = stats.pearsonr(x, y) if corr_method == "pearson" else stats.spearmanr(x, y)
                r, p = float(rr.statistic), float(rr.pvalue)
            except Exception:
                r = p = None
        corr[g] = {"n": int(len(x)), "r": r, "p": p, "method": corr_method,
                   "display": f"{g} r = {fmt_num(r) if r is not None else 'n/a'} (n = {len(x)})"}
        ax.scatter(x, y, s=float(panel.get("point_size", 12)), marker=sciviz.marker(i),
                   facecolors=sciviz.color(i), edgecolors="none", alpha=0.72,
                   label=f"{g} (n={len(x)}, r={fmt_num(r) if r is not None else 'n/a'})", zorder=3)
        rows.extend(zip([pid] * len(x), [g] * len(x), x.tolist(), y.tolist()))
    if panel.get("legend", True):
        ax.legend(fontsize=6.2, frameon=False, loc=panel.get("legend_loc", "best"),
                  handletextpad=0.4, borderaxespad=0.2)
    ax.set_xlabel(panel.get("x_label", xcol), fontsize=8)
    ax.set_ylabel(panel.get("y_label", ycol), fontsize=8)
    _panel_title(ax, panel.get("title", ""), "")
    return {
        "kind": "scatter",
        "names": names,
        "correlations": corr,
        "colors": {g: sciviz.color(i) for i, g in enumerate(names)},
        "markers": {g: sciviz.marker(i) for i, g in enumerate(names)},
        "rows": rows,
    }


# ----------------------------- caption and result --------------------------

def _case_contract(spec: dict, base: Path) -> tuple[str | None, dict]:
    case_path = spec.get("case")
    if not case_path:
        return None, {}
    p = _resolve(case_path, base)
    if not p.exists():
        return None, {}
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    return data.get("case_id") or data.get("id"), data.get("output_contract") or {}


def _display_summary(panel_result: dict) -> str:
    st = panel_result["statistics"]
    parts = []
    for g in panel_result["names"]:
        d = st["groups"][g]
        parts.append(d["summary_display"])
        if st["summary"] == "median_iqr":
            parts.append(f"{g} n = {d['n']}")
        else:
            parts.append(f"{g} n = {d['n']}")
    return "；".join(parts)


def build_spec(spec: dict, spec_path: Path) -> dict:
    base = spec_path.resolve().parent
    df = load_table(spec, base)
    # Basic data audit before panels: don't mutate source.
    data_info = {
        "source": str(_resolve(spec["data"], base)),
        "source_label": spec.get("source_label", Path(spec["data"]).name),
        "rows_total": int(len(df)),
        "columns": [str(c) for c in df.columns],
        "missing_by_column": {str(c): int(df[c].isna().sum()) for c in df.columns},
        "duplicate_full_rows": int(df.duplicated().sum()),
    }
    alpha = float(spec.get("alpha", 0.05))
    fig_cfg = spec.get("figure", {})
    width = float(fig_cfg.get("width_mm", 85))
    height = float(fig_cfg.get("height_mm", 100))
    dpi = int(fig_cfg.get("dpi", 300))
    sciviz.apply_style(base_size=float(fig_cfg.get("base_size", 8)))
    fig = sciviz.new_figure(width, height)
    panels = spec.get("panels") or []
    if not panels:
        raise ValueError("spec.panels is empty")
    ncols = max(1, int(fig_cfg.get("ncols", 1)))
    nrows = int(math.ceil(len(panels) / ncols))
    panel_results = []
    raw_rows = []
    for k, panel in enumerate(panels):
        ax = fig.add_subplot(nrows, ncols, k + 1)
        pid = str(panel.get("id", chr(ord("A") + k)))
        kind = panel.get("kind", "group_summary")
        if len(panels) > 1 and "legend" not in panel:
            panel = dict(panel)
            panel["legend"] = False
        frame_panel, panel = _expand_group(df, panel)
        group_col = panel.get("group")
        all_groups = _unique_order(frame_panel, group_col, panel.get("order")) if group_col else []
        # Drop missing values in the columns this panel needs; report counts.
        needed = [panel.get("y"), panel.get("group")] if kind == "group_summary" else [panel["x"], panel["y"]]
        if panel.get("group"):
            needed.append(panel["group"])
        needed = [c for c in needed if c]
        local = frame_panel.dropna(subset=needed).copy()
        if kind == "group_summary":
            local[panel["y"]] = pd.to_numeric(local[panel["y"]], errors="coerce")
            local = local.dropna(subset=[panel["y"]])
            res = _draw_group_panel(ax, local, panel, pid, alpha, int(fig_cfg.get("seed", 20261215)) + k)
            res["rows"] = int(len(local))
            res["missing_rows"] = int(len(frame_panel) - len(local))
            raw_rows.extend(_group_rows(local, panel, pid, res))
            # Sensitivity to complete duplicate rows: never alter the primary
            # analysis; recompute the global and pairwise tests on a de-duplicated
            # copy and report whether the conclusion changes.
            if panel.get("sensitivity_duplicates", True):
                dup_extra = int(frame_panel.duplicated().sum())
                if dup_extra > 0:
                    dedup = frame_panel.drop_duplicates(keep="first")
                    dedup = dedup.dropna(subset=needed).copy()
                    dedup[panel["y"]] = pd.to_numeric(dedup[panel["y"]], errors="coerce")
                    dedup = dedup.dropna(subset=[panel["y"]])
                    dnames = res["names"]
                    darrays = [dedup.loc[dedup[panel["group"]].astype(str) == g, panel["y"]].to_numpy(dtype=float)
                               for g in dnames]
                    sens = {
                        "excluded_extra_duplicate_rows": dup_extra,
                        "rows_used": int(len(dedup)),
                        "group_n": {g: int(len(a)) for g, a in zip(dnames, darrays)},
                    }
                    if panel.get("global") not in (None, "none") and all(len(a) > 0 for a in darrays):
                        sens["global"] = global_test(darrays, dnames, panel.get("global"))
                    if panel.get("posthoc") not in (None, "none") and all(len(a) > 0 for a in darrays):
                        sens["pairwise"] = pairwise_test(darrays, dnames, panel.get("posthoc"), alpha)
                        sens["pairwise_by_key"] = {p["index"]: p for p in sens["pairwise"]}
                    res["statistics"]["sensitivity"] = sens
        elif kind == "scatter":
            local[panel["x"]] = pd.to_numeric(local[panel["x"]], errors="coerce")
            local[panel["y"]] = pd.to_numeric(local[panel["y"]], errors="coerce")
            local = local.dropna(subset=[panel["x"], panel["y"]])
            res = _draw_scatter_panel(ax, local, panel, pid)
            res["rows"] = int(len(local))
            res["missing_rows"] = int(len(frame_panel) - len(local))
            raw_rows.extend(_scatter_rows(local, panel, pid, res))
        else:
            raise ValueError(f"unsupported panel kind: {kind}")
        present_groups = set()
        if group_col:
            present_groups = {str(x) for x in local[group_col].dropna().astype(str).unique()}
        res["dropped_groups"] = [g for g in all_groups if str(g) not in present_groups]
        res["id"] = pid
        res["title"] = panel.get("title", "")
        res["panel_spec"] = panel
        res["missing_rows"] = res.get("missing_rows", 0)
        panel_results.append(res)
        # Panel labels for multi-panel figures.
        if len(panels) > 1:
            ax.text(-0.13, 1.05, pid, transform=ax.transAxes, ha="right", va="bottom",
                    fontsize=10, fontweight="bold")
    # Save the figure first so glyph warnings and size are available.
    out = _resolve(spec.get("out", "figure_out"), base)
    out.mkdir(parents=True, exist_ok=True)
    stem = fig_cfg.get("stem", "figure")
    info = sciviz.save_figure(fig, out, stem, formats=("pdf", "png"), dpi=dpi)
    plt.close(fig)
    # Caption is built from the exact display strings used for reported_numbers.
    caption_lines = []
    claims = []
    for res in panel_results:
        pid = res["id"]
        title = res.get("title") or pid
        if res["kind"] == "group_summary":
            st = res["statistics"]
            names = res["names"]
            summary_kind = st["summary"]
            group_parts = []
            for g in names:
                d = st["groups"][g]
                group_parts.append(d["summary_display"])
                if st["summary"] == "mean_ci":
                    group_parts.append(f"{g} 95% CI [{fmt_num(d['ci95_low'])}, {fmt_num(d['ci95_high'])}]")
                else:
                    group_parts.append(f"{g} IQR [{fmt_num(d['q1'])}, {fmt_num(d['q3'])}]")
                group_parts.append(f"{g} n = {d['n']}")
                claims.append({
                    "label": f"{pid} {g} n", "display": f"{g} n = {d['n']}", "value": str(d["n"]),
                    "stats_path": f"statistics.panels.{pid}.groups.{g}.n", "where": ["caption"],
                })
                field = "mean" if summary_kind == "mean_ci" else "median"
                claims.append({
                    "label": f"{pid} {g} {field}", "display": d["summary_display"],
                    "value": fmt_num(d[field]), "stats_path": f"statistics.panels.{pid}.groups.{g}.{field}",
                    "where": ["caption"],
                })
            chart = st["chart"]
            if chart == "box":
                chart_text = ("箱体为四分位距（Q1–Q3），中线为中位数，须线延伸到 1.5×IQR 内的最远观测；全部原始点叠加显示。"
                              if summary_kind == "median_iqr" else
                              "箱体为四分位距（Q1–Q3），中线为中位数，全部原始点叠加显示。")
            else:
                chart_text = "小提琴为各组的核密度估计；全部原始点叠加显示。"
            if summary_kind == "mean_ci":
                summary_text = "黑色菱形为组均值，误差线为组均值的 95% t 置信区间（mean ± t(0.975, n−1)×SD/√n）。"
            else:
                summary_text = "黑色符号与竖线标出组中位数和四分位距（IQR），不是均值或标准差。"
            main = f"{pid}. {title}。" + "；".join(group_parts) + "。"
            main += f" {chart_text} 每个点表示一行观测，水平抖动仅用于减少重叠。{summary_text}"
            if st.get("global"):
                stat_disp, p_disp, full_disp = test_displays(st["global"])
                g = st["global"]
                main += f" 整体检验：{g['method']}，{stat_disp}，{p_disp}。"
                claims.append({"label": f"{pid} global p", "display": p_disp, "value": fmt_p(g["p"]),
                               "stats_path": f"statistics.panels.{pid}.global.p", "where": ["caption", "pdf"]})
                claims.append({"label": f"{pid} global statistic", "display": stat_disp, "value": f"{g['stat']:.2f}",
                               "stats_path": f"statistics.panels.{pid}.global.stat", "where": ["caption", "pdf"]})
                eff = g.get("effect")
                if eff and eff.get("value") is not None:
                    eff_disp = f"{eff['name']} = {fmt_num(eff['value'])}"
                    main += f" 效应量：{eff_disp}。"
                    claims.append({"label": f"{pid} effect size", "display": eff_disp,
                                   "value": fmt_num(eff["value"]),
                                   "stats_path": f"statistics.panels.{pid}.global.effect.value",
                                   "where": ["caption"]})
            for pair in st["pairwise"]:
                p_disp = p_display(pair["p_adjusted"])
                ci_text = ""
                if pair.get("mean_diff") is not None and pair.get("ci95_low") is not None:
                    ci_text = (f"；均值差 {fmt_num(pair['mean_diff'])}，"
                               f"95% CI [{fmt_num(pair['ci95_low'])}, {fmt_num(pair['ci95_high'])}]")
                main += f" {pair['group_a']} vs {pair['group_b']}：{p_disp}{ci_text}（{pair['statistic']}）。"
                where = ["caption"] + (["pdf"] if pair["index"] in res.get("displayed_pair_pairs", []) else [])
                claims.append({"label": f"{pid} {pair['index']} p", "display": p_disp,
                               "value": fmt_p(pair["p_adjusted"]),
                               "stats_path": f"statistics.panels.{pid}.pairwise_by_key.{pair['index']}.p_adjusted",
                               "where": where})
            if st.get("diagnostics"):
                d = st["diagnostics"]
                if d.get("shapiro"):
                    sp = [f"{g} p = {fmt_p(v['p'])}" for g, v in d["shapiro"].items() if v]
                    if sp:
                        main += " Shapiro-Wilk：" + "；".join(sp) + "。"
                if d.get("levene"):
                    main += f" Levene p = {fmt_p(d['levene']['p'])}。"
            sens = st.get("sensitivity")
            if sens:
                sn = "；".join(f"{g} n = {v}" for g, v in sens.get("group_n", {}).items())
                main += f" 敏感性分析：去除 {sens.get('excluded_extra_duplicate_rows', 0)} 条完整重复行后，{sn}。"
                if sens.get("global"):
                    sstat, sp, _ = test_displays(sens["global"])
                    main += f" {sens['global']['method']}，{sstat}，{sp}。"
                    claims.append({"label": f"{pid} sensitivity p", "display": sp,
                                   "value": fmt_p(sens["global"]["p"]),
                                   "stats_path": f"statistics.panels.{pid}.sensitivity.global.p",
                                   "where": ["caption"]})
                if sens.get("pairwise"):
                    parts = []
                    for pair in sens["pairwise"]:
                        sp = p_display(pair["p_adjusted"])
                        parts.append(f"{pair['group_a']} vs {pair['group_b']} {sp}")
                        claims.append({"label": f"{pid} sensitivity {pair['index']} p",
                                       "display": sp, "value": fmt_p(pair["p_adjusted"]),
                                       "stats_path": f"statistics.panels.{pid}.sensitivity.pairwise_by_key.{pair['index']}.p_adjusted",
                                       "where": ["caption"]})
                    main += " 校正后两两：" + "；".join(parts) + "。"
        elif res["kind"] == "scatter":
            names = res["names"]
            parts = []
            for g in names:
                d = res["correlations"][g]
                parts.append(d["display"])
                claims.append({"label": f"{pid} {g} r", "display": d["display"],
                               "value": fmt_num(d["r"]) if d["r"] is not None else "n/a",
                               "stats_path": f"statistics.panels.{pid}.correlations.{g}.r",
                               "where": ["caption"]})
            main = f"{pid}. {title}。" + "；".join(parts) + "。"
            main += f" 每个点为一行观测；颜色和形状对应组别；相关系数为 {res['correlations'][names[0]]['method']} 相关系数（按组计算）。"
        else:
            main = f"{pid}. {title}。"
        caption_lines.append(main)
    # Data-quality sentence.
    if caption_lines:
        missing_total = int(sum(data_info["missing_by_column"].values()))
        used_parts = []
        for res in panel_results:
            used_parts.append(f"{res['id']} {res.get('rows', 0)} 行")
        caption_lines.append(
            f"数据：{data_info.get('source_label', Path(spec['data']).name)}，共 {data_info['rows_total']} 行；"
            f"缺失单元格 {missing_total}；完整行重复 {data_info['duplicate_full_rows']} 条；"
            f"{'；'.join(used_parts)}用于绘图；各列缺失数见 result.json 的 data_quality。"
        )
        dropped_notes = []
        for res in panel_results:
            if res.get("dropped_groups"):
                dropped_notes.append(f"面板 {res['id']} 在缺失处理后没有观测的组：" + "、".join(res["dropped_groups"]))
        if dropped_notes:
            caption_lines.append("；".join(dropped_notes) + "；这些组未进入绘图与统计，需由模型判断是补数据、改规则还是回退人工流程。")
    case_note = spec.get("case_note")
    if case_note:
        caption_lines.append(str(case_note))
    caption = "\n\n".join(caption_lines) + "\n"
    (out / "caption.md").write_text(caption, encoding="utf-8")
    # Figure data CSV: raw rows from each panel plus summary fields.
    figdf = pd.DataFrame(raw_rows)
    if figdf.empty:
        figdf = pd.DataFrame(columns=["panel", "series", "x", "y", "n", "statistic", "source"])
    figdf.to_csv(out / "figure_data.csv", index=False, encoding="utf-8")
    # Normalize statistics into a common structure.
    stats_block = {"panels": {r["id"]: r["statistics"] for r in panel_results if "statistics" in r}}
    # Normalize scatter statistics as well.
    for r in panel_results:
        if r["kind"] == "scatter":
            stats_block["panels"][r["id"]] = {"correlations": r["correlations"]}
    data_quality = {
        "source": data_info["source"],
        "rows_total": data_info["rows_total"],
        "columns": data_info["columns"],
        "missing_by_column": data_info["missing_by_column"],
        "duplicate_full_rows": data_info["duplicate_full_rows"],
        "panels": {r["id"]: {"rows_used": r.get("rows", r.get("rows", 0)),
                              "missing_rows": r.get("missing_rows", 0),
                              "dropped_groups": r.get("dropped_groups", [])} for r in panel_results},
    }
    # Result draft.
    case_id, contract = _case_contract(spec, base)
    if not case_id:
        case_id = spec.get("case_id")
    result_cfg = spec.get("result") or {}
    status = result_cfg.get("status", "partial")
    summary = result_cfg.get("summary", "")
    uncertainty = list(result_cfg.get("uncertainty", []))
    for r in panel_results:
        if r.get("dropped_groups"):
            uncertainty.append(
                f"面板 {r['id']} 在缺失处理后没有观测的组："
                + "、".join(r["dropped_groups"])
                + "；这些组未进入绘图与统计，需要模型判断是补数据、改规则还是回退人工流程。"
            )
    artifacts = [f"{stem}.pdf", f"{stem}.png", "plot.py", "caption.md",
                 "figure_data.csv", "figure_spec.json"]
    result = {
        "case_id": case_id,
        "status": status,
        "summary": summary,
        "output_contract": contract,
        "artifacts": artifacts,
        "evidence": [],
        "reported_numbers": claims,
        "uncertainty": list(uncertainty),
        "checks": {
            "factory": {
                "panels": len(panel_results),
                "rows_used": data_quality["panels"],
                "glyph_warnings": info.get("glyph_warnings", []),
                "figure_bytes": info.get("files", []),
            },
            "visual": "模型须在最终交付前按最终文件目视检查；factory 不替代语义判断。",
        },
        "changes": ["由 figure_factory 按 model 提供的 spec 生成；模型负责选择、复核和承担语义判断。"],
        "data_quality": data_quality,
        "statistics": stats_block,
        "figure": {
            "width_mm": width, "height_mm": height, "dpi": dpi,
            "files": info.get("files", []), "bbox_inches": info.get("bbox_inches"),
        },
        "style": {"cjk_font": info.get("cjk_font"), "versions": info.get("versions")},
    }
    for key, value in contract.items():
        if isinstance(value, str):
            result[key] = value
    for p in panel_results:
        if p["kind"] == "group_summary":
            st = p["statistics"]
            for g in p["names"]:
                d = st["groups"][g]
                result["evidence"].append({
                    "claim": f"{g} 的原始点、n 与 {d['summary_label']} 由 {p['kind']} 计算",
                    "figure_element": f"{g} 的原始点、n 标签和中心统计",
                    "source": f"figure_data.csv / statistics.panels.{p['id']}.groups.{g}",
                })
            if st.get("global"):
                g = st["global"]
                result["evidence"].append({
                    "claim": f"{g['method']} 结果 {fmt_num(g['stat'], 2)}，p = {fmt_p(g['p'])}",
                    "figure_element": "图标题中的整体检验",
                    "source": f"scipy；statistics.panels.{p['id']}.global",
                })
            for pair in st["pairwise"]:
                result["evidence"].append({
                    "claim": f"{pair['group_a']} vs {pair['group_b']} 调整后 p = {fmt_p(pair['p_adjusted'])}",
                    "figure_element": "图面括号" if pair["index"] in p.get("displayed_pair_pairs", []) else "图注",
                    "source": f"scipy；statistics.panels.{p['id']}.pairwise_by_key.{pair['index']}",
                })
        else:
            for g in p["names"]:
                d = p["correlations"][g]
                result["evidence"].append({
                    "claim": f"{g} 的散点与 {d['method']} r = {fmt_num(d['r'])}",
                    "figure_element": "散点图与图例",
                    "source": f"statistics.panels.{p['id']}.correlations.{g}",
                })
    result["figure_data_columns"] = list(figdf.columns)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    # Save the normalized spec for reproduction.  Keep data/out paths that
    # were actually used; this is a runtime artifact.
    normalized = dict(spec)
    normalized["data"] = str(_resolve(spec["data"], base))
    normalized["out"] = str(out)
    (out / "figure_spec.json").write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    # A small reproducible driver; the evaluator has the Skill installed.
    driver = '''#!/usr/bin/env python3
import os
import sys
from pathlib import Path

roots = []
env = os.environ.get("FIGURE_FACTORY_SCRIPTS")
if env:
    roots.append(Path(env))
roots.append(Path("/skills/weekly-skill/scripts"))
for root in roots:
    if (root / "figure_factory.py").is_file():
        sys.path.insert(0, str(root))
        break
else:
    raise SystemExit("figure_factory.py not found")
from figure_factory import main

if __name__ == "__main__":
    raise SystemExit(main(["--spec", str(Path(__file__).with_name("figure_spec.json"))]))
'''
    (out / "plot.py").write_text(driver, encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "files": info.get("files", []),
                      "panels": [p["id"] for p in panel_results]}, ensure_ascii=False, indent=2))
    return {"out": str(out), "result": result, "panel_results": panel_results}


def _group_rows(local: pd.DataFrame, panel: dict, pid: str, res: dict) -> list[dict]:
    rows = []
    ycol, gcol = panel["y"], panel["group"]
    for g in res["names"]:
        sub = local.loc[local[gcol].astype(str) == g]
        d = res["statistics"]["groups"][g]
        for _, r in sub.iterrows():
            rows.append({
                "panel": pid, "series": g, "x": g, "y": float(r[ycol]),
                "n": d["n"], "statistic": "raw observation",
                "group_mean": d["mean"], "group_sd": d["sd"],
                "group_median": d["median"], "group_q1": d["q1"], "group_q3": d["q3"],
                "error_bar": "mean 95% t-CI" if res["statistics"]["summary"] == "mean_ci" else "median + IQR",
                "unit": panel.get("y_unit", ""), "source": panel.get("source", "input data"),
            })
    return rows


def _scatter_rows(local: pd.DataFrame, panel: dict, pid: str, res: dict) -> list[dict]:
    rows = []
    xcol, ycol, gcol = panel["x"], panel["y"], panel.get("group")
    for g in res["names"]:
        sub = local if not gcol else local.loc[local[gcol].astype(str) == g]
        d = res["correlations"][g]
        for _, r in sub.iterrows():
            rows.append({
                "panel": pid, "series": g, "x": float(r[xcol]), "y": float(r[ycol]),
                "n": d["n"], "correlation": d["r"], "correlation_method": d["method"],
                "statistic": "raw observation", "unit_x": panel.get("x_unit", ""),
                "unit_y": panel.get("y_unit", ""), "source": panel.get("source", "input data"),
            })
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, help="JSON figure specification")
    args = parser.parse_args(argv)
    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    outcome = build_spec(spec, spec_path)
    return 0 if outcome.get("result", {}).get("status") == "ok" else 0


if __name__ == "__main__":
    raise SystemExit(main())
