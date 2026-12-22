#!/usr/bin/env python3
"""Assemble /app/output/result.json from the plan, checks, and contract map."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import sys
sys.dont_write_bytecode = True

from common import load_json, save_json


SEVERITY = {"success": 0, "partial": 1, "undetermined": 2, "blocked": 3, "refused": 4}
RESERVED = {"case_id", "status", "deliverables", "gaps", "limits", "evidence_unit", "source_refs", "checks", "output_contract", "meta"}


def load_contract_fields(case: Dict[str, Any], work_dir: Path, case_root: Path) -> Tuple[List[str], str]:
    p = work_dir / "contract_fields.json"
    if p.exists():
        try:
            data = load_json(p)
            if isinstance(data, dict):
                return [str(k) for k in data.keys()], "work/contract_fields.json"
            if isinstance(data, list):
                return [str(x) for x in data], "work/contract_fields.json"
        except Exception:
            pass
    for key in ("output_contract", "outputContract", "contract", "outputs"):
        if key not in case:
            continue
        val = case[key]
        if isinstance(val, dict):
            if isinstance(val.get("properties"), dict):
                return [str(k) for k in val["properties"].keys()], f"case.json:{key}.properties"
            # A string value is likely a path to a schema or a description, not a field map.
            if val and all(not isinstance(v, (dict, list)) for v in val.values()):
                return [str(k) for k in val.keys()], f"case.json:{key}"
            return [str(k) for k in val.keys()], f"case.json:{key}"
        if isinstance(val, list):
            return [str(x) for x in val], f"case.json:{key}"
        if isinstance(val, str):
            cand = Path(val)
            if not cand.is_absolute():
                cand = (case_root / val).resolve()
            if cand.exists() and cand.suffix.lower() == ".json":
                try:
                    schema = load_json(cand)
                    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
                        return [str(k) for k in schema["properties"].keys()], f"{key} schema {val}"
                except Exception:
                    pass
    return [], ""


def looks_like_path(s: str) -> bool:
    if not isinstance(s, str):
        return False
    s = s.strip()
    if not s or len(s) > 500:
        return False
    return s.startswith("/") or s.startswith("./") or bool(re.search(r"\.(svg|png|jpg|jpeg|json|md|txt|yaml|yml|csv)$", s, re.I))


def check_artifact(path_str: str, out_root: Path) -> bool:
    p = Path(path_str)
    if not p.is_absolute():
        p = out_root / p
    return p.exists()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--case-root", default="/input")
    ap.add_argument("--plan", default="/app/work/plan.json")
    ap.add_argument("--style", default="/app/work/style.json")
    ap.add_argument("--asset-map", default="/app/work/asset_map.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--result", default=None)
    ap.add_argument("--contract-map", default=None)
    args = ap.parse_args()

    case_root = Path(args.case_root).resolve()
    work_dir = Path(args.work).resolve()
    out_root = Path(args.out).resolve()
    plan_path = Path(args.plan).resolve()
    result_path = Path(args.result) if args.result else out_root / "result.json"
    plan = load_json(plan_path) if plan_path.exists() else {}
    case_path = Path(args.case) if args.case else case_root / "case.json"
    case = load_json(case_path) if case_path.exists() else {}
    case_id = case.get("case_id") or case.get("id") or plan.get("case_id") or ""
    contract_fields, contract_source = load_contract_fields(case, work_dir, case_root)

    contract_map_path = Path(args.contract_map) if args.contract_map else work_dir / "contract_map.json"
    contract_map = load_json(contract_map_path) if contract_map_path.exists() else {}
    cm_fields = contract_map.get("fields", contract_map) if isinstance(contract_map, dict) else {}
    if not isinstance(cm_fields, dict):
        cm_fields = {}

    gaps: List[str] = []
    for g in plan.get("gaps") or []:
        gaps.append(str(g))

    render_report = load_json(work_dir / "render_report.json") if (work_dir / "render_report.json").exists() else {}
    checks = load_json(work_dir / "output_checks.json") if (work_dir / "output_checks.json").exists() else {}
    if render_report.get("errors"):
        gaps.extend(str(e) for e in render_report["errors"])
    if checks.get("errors"):
        gaps.extend(str(e) for e in checks["errors"])

    if not contract_fields:
        gaps.append("case.json did not declare a readable output_contract and work/contract_fields.json is missing")

    echo: Dict[str, Any] = {}
    field_values: Dict[str, Any] = {}
    for field in contract_fields:
        entry = cm_fields.get(field)
        if entry is None:
            gaps.append(f"contract field {field!r} is not mapped in contract_map.json")
            echo[field] = {"status": "missing", "artifacts": [], "note": "not mapped"}
            continue
        if isinstance(entry, dict) and any(k in entry for k in ("value", "artifacts", "status", "note")):
            value = entry.get("value")
            status = str(entry.get("status") or ("full" if value is not None else "missing"))
            artifacts = entry.get("artifacts") or []
            note = entry.get("note") or ""
        else:
            value = entry
            status = "full" if value is not None else "missing"
            artifacts = []
            note = ""
        if not isinstance(artifacts, list):
            artifacts = [artifacts] if artifacts else []
        # Derive artifacts from a simple path value when not explicitly listed.
        if not artifacts:
            if looks_like_path(value):
                artifacts = [value]
            elif isinstance(value, list):
                artifacts = [x for x in value if isinstance(x, str) and looks_like_path(x)]
        missing_art = [a for a in artifacts if isinstance(a, str) and not check_artifact(a, out_root)]
        if missing_art:
            gaps.append(f"contract field {field!r} references missing artifact(s): {', '.join(missing_art)}")
            if status == "full":
                status = "partial"
        if value is None and status == "full":
            status = "missing"
        if status == "missing":
            gaps.append(f"contract field {field!r} has no value")
        field_values[field] = value
        echo[field] = {"status": status, "artifacts": artifacts, "note": note}

    # Determine status from real checks, then allow the model to only make it worse.
    render_figs = render_report.get("figures") or []
    produced = [f for f in render_figs if f.get("svg")]
    if not produced:
        computed = "blocked"
    elif checks.get("ok") is False or render_report.get("ok") is False or render_report.get("errors"):
        computed = "partial"
    elif gaps:
        computed = "partial"
    else:
        computed = "success"
    override = None
    if isinstance(contract_map, dict):
        override = contract_map.get("status_override")
    if override is None and isinstance(plan, dict):
        override = plan.get("status_override")
    if override:
        override = str(override)
        if override not in SEVERITY:
            gaps.append(f"status_override {override!r} is not a recognized status; ignored")
        elif SEVERITY[override] >= SEVERITY[computed]:
            computed = override
        else:
            gaps.append(f"status_override {override!r} is better than the computed status {computed!r}; kept computed status")

    # Collect deliverables and source refs.
    deliverables: List[Dict[str, Any]] = []
    def add_deliv(rel: Any, role: str) -> None:
        if not rel:
            return
        p = Path(str(rel))
        if not p.is_absolute():
            p = out_root / p
        deliverables.append({"path": str(rel), "role": role, "present": p.exists()})
    for fig in plan.get("figures") or []:
        fid = fig.get("id")
        add_deliv(fig.get("output_svg"), f"figure_svg:{fid}")
        if fig.get("output_png"):
            add_deliv(fig.get("output_png"), f"figure_png:{fid}")
    add_deliv(str(Path(args.style).name if Path(args.style).is_absolute() else args.style), "style_config")
    add_deliv(str(Path(args.asset_map).name if Path(args.asset_map).is_absolute() else args.asset_map), "asset_map")
    # Use the actual plan outputs config names if present.
    outputs_cfg = plan.get("outputs") or {}
    if outputs_cfg.get("style"):
        add_deliv(outputs_cfg["style"], "style_config")
    if outputs_cfg.get("asset_map"):
        add_deliv(outputs_cfg["asset_map"], "asset_map")
    # De-duplicate by path+role.
    seen = set()
    uniq = []
    for d in deliverables:
        key = (d["path"], d["role"])
        if key not in seen:
            seen.add(key)
            uniq.append(d)
    deliverables = uniq

    source_refs: List[str] = []
    for fig in plan.get("figures") or []:
        manifest = fig.get("content_manifest") or {}
        for t in manifest.get("required_texts", []) or []:
            if isinstance(t, dict) and t.get("source_ref"):
                source_refs.append(str(t["source_ref"]))
        rc = manifest.get("required_counts", {}) or {}
        if isinstance(rc, dict):
            for v in rc.values():
                if isinstance(v, dict) and v.get("source_ref"):
                    source_refs.append(str(v["source_ref"]))
        elif isinstance(rc, list):
            for v in rc:
                if isinstance(v, dict) and v.get("source_ref"):
                    source_refs.append(str(v["source_ref"]))
    source_refs = sorted(set(source_refs))

    limits: List[str] = []
    for lim in plan.get("limits") or []:
        limits.append(str(lim))
    if render_report.get("warnings"):
        limits.extend(str(w) for w in render_report["warnings"])
    if checks.get("warnings"):
        limits.extend(str(w) for w in checks["warnings"])
    limits.append("PNG previews use CairoSVG, rsvg-convert, Inkscape, or the built-in SVG rasterizer in that order.")
    limits.append("Scientific text and node/edge counts are checked against the plan; visual judgment remains with the evaluator.")

    result: Dict[str, Any] = {}
    # Contract fields at top level.
    for f, v in field_values.items():
        result[f] = v
    # Metadata that should not overwrite a contract field.
    meta: Dict[str, Any] = {
        "case_id": case_id,
        "status": computed,
        "contract_source": contract_source,
        "contract_map": str(contract_map_path) if contract_map_path.exists() else "",
        "style": outputs_cfg.get("style") or "style.json",
        "asset_map": outputs_cfg.get("asset_map") or "asset_map.json",
        "plan": str(plan_path),
        "render_report": str(work_dir / "render_report.json") if (work_dir / "render_report.json").exists() else "",
        "output_checks": str(work_dir / "output_checks.json") if (work_dir / "output_checks.json").exists() else "",
    }
    result["case_id"] = case_id
    if "status" not in result:
        result["status"] = computed
    else:
        # A contract field named status collides with our status. Keep the contract value at top
        # level and preserve the computed status under meta.
        meta["computed_status"] = computed
    if "deliverables" not in result:
        result["deliverables"] = deliverables
    else:
        meta["deliverables"] = deliverables
    if "gaps" not in result:
        result["gaps"] = gaps
    else:
        meta["gaps"] = gaps
    if "limits" not in result:
        result["limits"] = limits
    else:
        meta["limits"] = limits
    if "evidence_unit" not in result:
        result["evidence_unit"] = "source_ref = <input_path>#<element_id> | <input_path>:<json_pointer> | <input_path>+bbox"
    else:
        meta["evidence_unit"] = "source_ref = <input_path>#<element_id> | <input_path>:<json_pointer> | <input_path>+bbox"
    if "source_refs" not in result:
        result["source_refs"] = source_refs
    else:
        meta["source_refs"] = source_refs
    if "checks" not in result:
        result["checks"] = {
            "ok": checks.get("ok"),
            "error_count": len(checks.get("errors") or []),
            "warning_count": len(checks.get("warnings") or []),
        }
    else:
        meta["checks"] = {"ok": checks.get("ok"), "error_count": len(checks.get("errors") or [])}
    if "output_contract" not in result:
        result["output_contract"] = echo
    else:
        meta["output_contract"] = echo
    if "meta" not in result:
        result["meta"] = meta
    else:
        result["_meta"] = meta
    save_json(result_path, result)
    save_json(work_dir / "result_build_report.json", {
        "result": str(result_path),
        "case_id": case_id,
        "contract_source": contract_source,
        "contract_fields": contract_fields,
        "computed_status": computed,
        "gaps": gaps,
        "deliverables": deliverables,
    })
    print(f"result: {result_path}")
    print(f"case_id: {case_id}")
    print(f"status: {computed}")
    print(f"contract fields: {len(contract_fields)}  mapped: {sum(1 for f in contract_fields if f in field_values)}")
    if gaps:
        print(f"gaps: {len(gaps)}")
        for g in gaps[:20]:
            print("  -", g)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
