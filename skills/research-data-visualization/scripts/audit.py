#!/usr/bin/env python3
"""Mechanical audits for the research-data-visualization Skill.

Four subcommands:
  data    Profile a CSV/TSV/XLSX file or a SQLite database/query.
  figure  Check figure files for readability, PNG DPI, physical size and PDF/SVG facts.
  result  Check a result.json for required top-level fields and file existence.
  numbers Cross-check declared reported_numbers against result stats, caption and
          optionally PDF text.

The script reports facts. It does not recompute the statistics from source data
and does not decide whether a chart type, statistic, colour or interpretation is
scientifically right; those are model checks.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import struct
import sys
from pathlib import Path

FIGURE_SUFFIXES = {".png", ".pdf", ".svg", ".tif", ".tiff", ".jpg", ".jpeg"}
KNOWN_ARTIFACT_SUFFIXES = {
    ".pdf", ".png", ".svg", ".tif", ".tiff", ".jpg", ".jpeg",
    ".py", ".md", ".json", ".csv", ".tsv", ".txt", ".sql", ".yaml", ".yml",
}


def _clean(value):
    """Convert numpy/pandas scalars and non-finite numbers to JSON-safe values."""
    if value is None:
        return None
    try:
        if isinstance(value, float):
            return value if math.isfinite(value) else None
    except Exception:
        pass
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (int, str, bool)):
        return value
    try:
        out = float(value)
        return out if math.isfinite(out) else None
    except Exception:
        return str(value)


def _profile_df(df) -> dict:
    import pandas as pd  # pandas is optional for data profiles

    columns = []
    for name in df.columns:
        s = df[name]
        missing = int(s.isna().sum())
        row = {
            "name": str(name),
            "dtype": str(s.dtype),
            "non_null": int(s.notna().sum()),
            "missing": missing,
            "missing_pct": round(100.0 * missing / len(df), 4) if len(df) else None,
            "unique_non_null": int(s.nunique(dropna=True)),
            "sample_values": [str(v) for v in s.dropna().astype(str).unique()[:3]],
        }
        if pd.api.types.is_numeric_dtype(s) and s.notna().any():
            row["min"] = _clean(s.min())
            row["max"] = _clean(s.max())
            row["mean"] = _clean(s.mean())
        columns.append(row)
    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "duplicate_full_rows": int(df.duplicated().sum()) if len(df) else 0,
        "column_details": columns,
    }


def _profile_csv(path: Path, sep: str | None) -> dict:
    import pandas as pd

    if sep is None:
        sep = "\t" if path.suffix.lower() == ".tsv" else ","
    last_error = None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            df = pd.read_csv(path, sep=sep, encoding=encoding)
            info = _profile_df(df)
            info.update({"source": str(path), "kind": "table", "encoding": encoding, "sep": sep})
            return info
        except UnicodeDecodeError as exc:
            last_error = exc
    raise last_error  # type: ignore[misc]


def _profile_xlsx(path: Path) -> dict:
    import pandas as pd

    frames = pd.read_excel(path, sheet_name=None)
    sheets = {}
    for name, df in frames.items():
        sheets[str(name)] = _profile_df(df)
    return {"source": str(path), "kind": "xlsx", "sheets": sheets}


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _profile_sqlite(path: Path, sql: str | None) -> dict:
    import pandas as pd

    con = sqlite3.connect(str(path))
    try:
        tables = [
            r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        schema_rows = {
            t: con.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()[0]
            for t in tables
        }
        if sql:
            df = pd.read_sql_query(sql, con)
            info = _profile_df(df)
            return {
                "source": str(path),
                "kind": "sqlite_query",
                "query": sql,
                "tables": tables,
                "schema": schema_rows,
                **info,
            }
        tables_info = {}
        for t in tables:
            df = pd.read_sql_query(f"SELECT * FROM {_quote(t)}", con)
            tables_info[t] = _profile_df(df)
        return {
            "source": str(path),
            "kind": "sqlite",
            "tables": tables,
            "schema": schema_rows,
            "table_details": tables_info,
        }
    finally:
        con.close()


def cmd_data(args) -> int:
    path = Path(args.path)
    if not path.exists():
        print(json.dumps({"ok": False, "error": f"missing input: {path}"}, ensure_ascii=False, indent=2))
        return 1
    suffix = path.suffix.lower()
    try:
        if suffix in {".sqlite", ".sqlite3", ".db"}:
            info = _profile_sqlite(path, args.sql)
        elif suffix in {".xlsx", ".xlsm"}:
            info = _profile_xlsx(path)
        else:
            info = _profile_csv(path, args.sep)
    except Exception as exc:
        print(json.dumps({
            "ok": False,
            "error": type(exc).__name__ + ": " + str(exc),
            "source": str(path),
        }, ensure_ascii=False, indent=2))
        return 1
    info = {"ok": True, **info, "note": "Mechanical profile only; units, semantics and analysis rules must come from the case/task."}
    print(json.dumps(info, ensure_ascii=False, indent=2, default=str))
    return 0


def _png_info(data: bytes) -> dict:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"error": "not a PNG"}
    pos = 8
    info = {}
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR" and length >= 13:
            width, height, bit_depth, color_type = struct.unpack(">IIBB", chunk[:10])
            info.update({
                "width_px": width,
                "height_px": height,
                "bit_depth": bit_depth,
                "color_type": color_type,
            })
        elif ctype == b"pHYs" and length >= 9:
            x_ppm, y_ppm, unit = struct.unpack(">IIB", chunk[:9])
            if unit == 1:
                info["dpi_x"] = round(x_ppm * 0.0254, 2)
                info["dpi_y"] = round(y_ppm * 0.0254, 2)
            else:
                info["phys_unit"] = unit
        elif ctype == b"IEND":
            break
        pos += 12 + length
    return info


def _pdf_info(data: bytes) -> dict:
    pages = len(re.findall(rb"/Type\s*/Page\b", data))
    fontfiles = len(re.findall(rb"/FontFile(?:2|3)?\b", data))
    media = re.search(
        rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]",
        data,
    )
    info = {
        "header": data[:8].decode("latin-1", "replace"),
        "pages": pages,
        "fontfile_entries": fontfiles,
        "bytes_scanned": len(data),
    }
    if media:
        x0, y0, x1, y1 = (float(v) for v in media.groups())
        info["mediabox_pt"] = [x0, y0, x1, y1]
        info["mediabox_mm"] = [round((x1 - x0) * 25.4 / 72, 1), round((y1 - y0) * 25.4 / 72, 1)]
    return info


def _svg_info(data: bytes) -> dict:
    text = data.decode("utf-8", "replace")
    width = re.search(r'\bwidth\s*=\s*"([^"]+)"', text)
    height = re.search(r'\bheight\s*=\s*"([^"]+)"', text)
    return {
        "width": width.group(1) if width else None,
        "height": height.group(1) if height else None,
        "text_elements": len(re.findall(r"<text\b", text)),
        "has_path": "<path" in text,
    }


def _figure_files(paths: list[str]) -> list[Path]:
    found = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            found.extend(
                x for x in sorted(p.rglob("*"))
                if x.is_file() and x.suffix.lower() in FIGURE_SUFFIXES
            )
        elif p.exists():
            found.append(p)
    return sorted(set(x.resolve() for x in found))


def cmd_figure(args) -> int:
    files = _figure_files(args.paths)
    results = []
    warnings = []
    failures = []
    tolerance = float(args.size_tolerance_mm)
    for path in files:
        try:
            data = path.read_bytes()
        except Exception as exc:
            failures.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
            continue
        suffix = path.suffix.lower()
        info = {"path": str(path), "format": suffix.lstrip("."), "bytes": len(data)}
        checks = []
        if suffix == ".png":
            info.update(_png_info(data))
            if info.get("dpi_x") and info.get("dpi_y") and info.get("width_px"):
                info["physical_width_mm"] = round(info["width_px"] / info["dpi_x"] * 25.4, 2)
                info["physical_height_mm"] = round(info["height_px"] / info["dpi_y"] * 25.4, 2)
            if args.require_dpi is not None:
                dpi = info.get("dpi_y") or info.get("dpi_x")
                if dpi is None:
                    checks.append({"id": "png_dpi", "ok": False, "detail": "pHYs DPI metadata missing"})
                else:
                    checks.append({
                        "id": "png_dpi", "ok": dpi >= args.require_dpi,
                        "detail": f"dpi={dpi}; required>={args.require_dpi}",
                    })
        elif suffix == ".pdf":
            info.update(_pdf_info(data))
            if info.get("mediabox_mm") and len(info["mediabox_mm"]) == 2:
                info["physical_width_mm"] = info["mediabox_mm"][0]
                info["physical_height_mm"] = info["mediabox_mm"][1]
            if info.get("fontfile_entries", 0) == 0:
                warnings.append({
                    "path": str(path),
                    "detail": "No /FontFile stream found; text may be outlined or the PDF object stream is compressed. Inspect the rendered page.",
                })
        elif suffix == ".svg":
            info.update(_svg_info(data))
            width = info.get("width")
            height = info.get("height")
            if isinstance(width, str) and width.strip().endswith("mm"):
                try:
                    info["physical_width_mm"] = round(float(width.strip()[:-2]), 2)
                except ValueError:
                    pass
            if isinstance(height, str) and height.strip().endswith("mm"):
                try:
                    info["physical_height_mm"] = round(float(height.strip()[:-2]), 2)
                except ValueError:
                    pass
        width_mm = info.get("physical_width_mm")
        height_mm = info.get("physical_height_mm")
        for label, required, actual in (
            ("width_mm", args.require_width_mm, width_mm),
            ("height_mm", args.require_height_mm, height_mm),
        ):
            if required is None:
                continue
            if actual is None:
                checks.append({"id": label, "ok": False,
                               "detail": f"physical size unavailable; required={required} mm"})
            else:
                checks.append({
                    "id": label, "ok": abs(float(actual) - float(required)) <= tolerance,
                    "detail": f"actual={actual} mm; required={required} mm; tolerance={tolerance} mm",
                })
        info["checks"] = checks
        results.append(info)
        for c in checks:
            if not c["ok"]:
                failures.append({"path": str(path), "check": c["id"], "detail": c["detail"]})
    if not results and not failures:
        warnings.append({"detail": "No figure files found under the given paths."})
    ok = bool(results) and not failures
    print(json.dumps({
        "ok": ok,
        "files": results,
        "warnings": warnings,
        "failures": failures,
        "note": "Mechanical file checks only; inspect the rendered figure at final size for overlap, labels, legend, units, palette and data-to-element correspondence.",
    }, ensure_ascii=False, indent=2, default=str))
    return 0 if ok else 1


def _get_path(obj, dotted: str):
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None, False
    return cur, True


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _contains_display(text, display):
    """Do not accept fragments of larger, signed or decimal numbers."""
    needle = _norm_text(str(display)).replace("−", "-")
    text = text.replace("−", "-")
    if not needle:
        return False
    left = r"(?<![\d.+-])(?<!\d,)(?<!\d[eE])" if needle[0].isdigit() else ""
    right = r"(?!\d|[.,]\d|[eE][+-]?\d)" if needle[-1].isdigit() else ""
    return bool(re.search(left + re.escape(needle) + right, text))


def _as_float(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except Exception:
        return None


def _close(a: float, b: float, tol: float) -> bool:
    if a == b:
        return True
    scale = max(abs(a), abs(b))
    if scale == 0:
        return abs(a - b) <= 1e-12
    return abs(a - b) / scale <= tol


def cmd_numbers(args) -> int:
    """Cross-check declared numbers against result.stats, caption, and optionally PDF text."""
    result_path = Path(args.result)
    issues, warnings, checked = [], [], []
    if not result_path.exists():
        print(json.dumps({"ok": False, "issues": [f"missing result: {result_path}"]}, ensure_ascii=False, indent=2))
        return 1
    try:
        result = json.loads(result_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print(json.dumps({"ok": False, "issues": [f"invalid JSON: {exc}"]}, ensure_ascii=False, indent=2))
        return 1
    claims = result.get("reported_numbers") if isinstance(result, dict) else None
    if not isinstance(claims, list) or not claims:
        issues.append("reported_numbers is missing or empty")
        claims = []
    caption_text = None
    if args.caption:
        caption_path = Path(args.caption)
        if caption_path.exists():
            caption_text = _norm_text(caption_path.read_text(encoding="utf-8-sig"))
        else:
            issues.append(f"missing caption: {caption_path}")
    pdf_text = None
    if args.pdf:
        pdf_path = Path(args.pdf)
        if not pdf_path.exists():
            issues.append(f"missing pdf: {pdf_path}")
        else:
            try:
                from pypdf import PdfReader  # optional dependency
                pdf_text = _norm_text("\n".join((p.extract_text() or "") for p in PdfReader(str(pdf_path)).pages))
            except Exception as exc:
                message = f"PDF text extraction unavailable or failed: {type(exc).__name__}: {exc}"
                if args.require_pdf_text:
                    issues.append(message)
                else:
                    warnings.append(message)
    for index, claim in enumerate(claims):
        label = claim.get("label", f"#{index + 1}") if isinstance(claim, dict) else f"#{index + 1}"
        if not isinstance(claim, dict):
            issues.append(f"{label}: claim must be an object")
            continue
        display = claim.get("display")
        value = claim.get("value")
        if display is None or not str(display).strip():
            issues.append(f"{label}: missing display")
            continue
        where = claim.get("where")
        if where is None:
            where = ["caption"] + (["pdf"] if args.pdf else [])
        elif isinstance(where, str):
            where = [where]
        elif not isinstance(where, list):
            issues.append(f"{label}: where must be a list or string")
            where = []
        if "caption" in where:
            if caption_text is None:
                warnings.append(f"{label}: caption location requested but no caption provided")
            elif not _contains_display(caption_text, display):
                issues.append(f"{label}: display not found in caption: {display}")
        if "pdf" in where:
            if not args.pdf or pdf_text is None:
                warnings.append(f"{label}: PDF location requested but PDF text unavailable")
            elif not _contains_display(pdf_text, display) and (value is None or not _contains_display(pdf_text, value)):
                message = f"{label}: display/value not found in extracted PDF text"
                if args.require_pdf_text:
                    issues.append(message)
                else:
                    warnings.append(message)
        if value is not None:
            if str(value) not in str(display):
                # allow a rounded numeric representation
                nums = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(display))
                parsed = [_as_float(x) for x in nums]
                want = _as_float(value)
                if want is None or not any(v is not None and _close(v, want, args.tolerance) for v in parsed):
                    issues.append(f"{label}: value not represented in display: value={value} display={display}")
        stats_path = claim.get("stats_path")
        if stats_path and isinstance(result, dict):
            actual, found = _get_path(result, str(stats_path))
            if not found:
                issues.append(f"{label}: stats_path not found: {stats_path}")
            else:
                want = _as_float(actual)
                have = _as_float(value)
                if want is not None and have is not None and not _close(have, want, args.tolerance):
                    issues.append(f"{label}: value does not match {stats_path}: display={value} stats={actual}")
        checked.append({"label": label, "display": display, "value": value, "stats_path": stats_path})
    print(json.dumps({
        "ok": not issues,
        "result": str(result_path),
        "checked": checked,
        "issues": issues,
        "warnings": warnings,
        "note": "Checks declared display strings and values only; it does not replace independent recomputation from the source data.",
    }, ensure_ascii=False, indent=2))
    return 0 if not issues else 1


def _walk_values(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_values(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_values(v)
    elif isinstance(obj, str):
        yield obj


def cmd_result(args) -> int:
    path = Path(args.path)
    issues, warnings = [], []
    if not path.exists():
        print(json.dumps({"ok": False, "issues": [f"missing result: {path}"]}, ensure_ascii=False, indent=2))
        return 1
    try:
        result = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print(json.dumps({"ok": False, "issues": [f"invalid JSON: {exc}"]}, ensure_ascii=False, indent=2))
        return 1
    if not isinstance(result, dict):
        print(json.dumps({"ok": False, "issues": ["result.json must be a JSON object"]}, ensure_ascii=False, indent=2))
        return 1
    if not result.get("case_id"):
        issues.append("missing case_id")
    if "status" not in result:
        issues.append("missing status")
    if args.case:
        case_path = Path(args.case)
        if case_path.exists():
            try:
                case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                warnings.append(f"case.json could not be parsed: {exc}")
            else:
                want = case.get("case_id") or case.get("id")
                if want and result.get("case_id") and want != result.get("case_id"):
                    issues.append(f"case_id mismatch: result={result.get('case_id')} case={want}")
                contract = case.get("output_contract")
                if isinstance(contract, dict):
                    required = list(contract.keys())
                elif isinstance(contract, list):
                    required = [x for x in contract if isinstance(x, str)]
                elif isinstance(contract, str):
                    required = []
                    warnings.append("case.output_contract is a string; inspect it manually")
                else:
                    required = []
                missing = [
                    k for k in required
                    if k not in result and not (
                        isinstance(result.get("output_contract"), dict)
                        and k in result["output_contract"]
                    )
                ]
                if missing:
                    issues.append("missing output_contract fields: " + ", ".join(missing))
        else:
            warnings.append(f"case file not found: {case_path}")
    for key in ("artifacts", "outputs"):
        if key not in result:
            continue
        for raw in _walk_values(result[key]):
            if not (raw.endswith(tuple(KNOWN_ARTIFACT_SUFFIXES)) or "/" in raw or "\\" in raw):
                continue
            candidates = []
            for base in [path.parent, Path(args.out)] if args.out else [path.parent]:
                candidates.append((base / raw).resolve())
            candidates.append(Path(raw).resolve())
            if not any(c.exists() for c in candidates):
                issues.append(f"artifact not found: {raw}")
    if result.get("status") in {"partial", "blocked"}:
        has_gap = bool(result.get("uncertainty")) or bool(result.get("gaps"))
        if not has_gap:
            warnings.append("status is partial/blocked but uncertainty/gaps is empty")
    print(json.dumps({
        "ok": not issues,
        "path": str(path),
        "status": result.get("status"),
        "case_id": result.get("case_id"),
        "issues": issues,
        "warnings": warnings,
    }, ensure_ascii=False, indent=2))
    return 0 if not issues else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_data = sub.add_parser("data", help="profile a data file or SQLite database")
    p_data.add_argument("path")
    p_data.add_argument("--sql", help="SQLite SELECT query to profile instead of all tables")
    p_data.add_argument("--sep", help="CSV separator (default: comma; .tsv uses tab)")

    p_fig = sub.add_parser("figure", help="check figure files")
    p_fig.add_argument("paths", nargs="+")
    p_fig.add_argument("--require-dpi", type=float, default=None,
                       help="flag PNGs whose pHYs DPI is missing or below this value")
    p_fig.add_argument("--require-width-mm", type=float, default=None)
    p_fig.add_argument("--require-height-mm", type=float, default=None)
    p_fig.add_argument("--size-tolerance-mm", type=float, default=0.5)

    p_res = sub.add_parser("result", help="check a result.json")
    p_res.add_argument("path")
    p_res.add_argument("--case", help="case.json to compare case_id/output_contract")
    p_res.add_argument("--out", help="extra directory where relative artifact paths may resolve")

    p_num = sub.add_parser("numbers", help="cross-check reported_numbers against stats, caption and PDF text")
    p_num.add_argument("--result", required=True)
    p_num.add_argument("--caption")
    p_num.add_argument("--pdf")
    p_num.add_argument("--require-pdf-text", action="store_true")
    p_num.add_argument("--tolerance", type=float, default=0.02)

    args = parser.parse_args(argv)
    if args.cmd == "data":
        return cmd_data(args)
    if args.cmd == "figure":
        return cmd_figure(args)
    if args.cmd == "result":
        return cmd_result(args)
    if args.cmd == "numbers":
        return cmd_numbers(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
