#!/usr/bin/env python3
"""Assemble result.json from the case contract and real check reports."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import pptx_inspect  # noqa: E402

INTERNAL_KEYS = {
    "status",
    "deliverables",
    "gaps",
    "limits",
    "uncertainty",
    "checks",
    "evidence",
    "evidence_unit",
    "change_log",
    "template",
    "versions",
    "meta",
    "output_contract",
}
CRITICAL = {"case_id"}


def _contract_fields(case_obj):
    oc = case_obj.get("output_contract") if isinstance(case_obj, dict) else None
    names = []
    if isinstance(oc, dict):
        names = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id", "字段"):
                    if key in item:
                        names.append(str(item[key]))
                        break
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def _load(path):
    if path and Path(path).is_file():
        return common.load_json(path)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--plan", default=None)
    ap.add_argument("--deck", default=None, help="final .pptx (default: plan.output under out-dir)")
    ap.add_argument("--export-dir", default=None)
    ap.add_argument("--evidence", default=None)
    ap.add_argument("--change-log", default=None)
    ap.add_argument("--contract-map", default=None)
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    case_obj = common.load_json(case_path)
    case_root = Path(args.case_root)
    out_dir = Path(args.out_dir)
    work_dir = Path(args.work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    plan = _load(args.plan) or {}
    deck_rel = args.deck or plan.get("output")
    deck_path = Path(deck_rel) if deck_rel and Path(deck_rel).is_absolute() else (out_dir / str(deck_rel) if deck_rel else None)
    export_dir = Path(args.export_dir) if args.export_dir else out_dir

    gaps, errors = [], []

    def gap(code, message):
        gaps.append({"code": code, "message": message})

    plan_validation = _load(work_dir / "plan_validation.json")
    layout_lint = _load(work_dir / "layout_lint.json")
    export_check = _load(work_dir / "export_check.json")
    build_report = _load(work_dir / "build_report.json") or _load(work_dir / "render_report.json")
    evidence = _load(args.evidence) if args.evidence else _load(work_dir / "evidence.json")
    change_log = _load(args.change_log) if args.change_log else _load(work_dir / "change_log.json")
    contract_map = _load(args.contract_map) if args.contract_map else _load(work_dir / "contract_map.json")

    if plan_validation and not plan_validation.get("ok", True):
        for e in plan_validation.get("errors", []):
            gap("plan_" + str(e.get("code")), str(e.get("message")))
    if layout_lint:
        for e in layout_lint.get("errors", []):
            gap("layout_" + str(e.get("code")), str(e.get("message")))
    else:
        gap("layout_lint_missing", "work/layout_lint.json is missing; layout was not checked")
    if export_check:
        for e in export_check.get("errors", []):
            gap("export_" + str(e.get("code")), str(e.get("message")))
    else:
        gap("export_check_missing", "work/export_check.json is missing; exported PDF/PNG was not checked")
    if build_report and build_report.get("error"):
        gap("build_error", str(build_report.get("error")))
    if build_report:
        for page in build_report.get("slides", []):
            for loss in page.get("dropped", []):
                gap("object_dropped", f"slide {page.get('index')}: {loss}")
            for note in page.get("warnings", []):
                gap("slide_warning", f"slide {page.get('index')}: {note}")
        for w in build_report.get("warnings", []):
            gap("build_warning", str(w))
    if not evidence or not (evidence.get("items") if isinstance(evidence, dict) else None):
        gap("evidence_missing", "slide-level evidence mapping is missing or empty")
    if not deck_path or not deck_path.is_file():
        gap("deck_missing", f"final deck not found: {deck_path}")
    if not change_log:
        gap("change_log_missing", "change_log.json is missing")

    deck_info = None
    if deck_path and deck_path.is_file():
        try:
            deck_info = pptx_inspect.inspect(deck_path)
        except Exception as exc:
            gap("deck_unreadable", f"final deck could not be inspected: {exc}")

    contract_fields = _contract_fields(case_obj)
    mapped = {}
    if isinstance(contract_map, dict):
        mapped = contract_map.get("fields") or {}
    contract_values = {}
    contract_echo = {}
    missing_contract = []
    for field in contract_fields:
        if field in CRITICAL:
            missing_contract.append(field)
            gap("contract_field_name_collision", f"output_contract field {field!r} collides with a required key")
            contract_echo[field] = {"status": "missing", "note": "collides with required key"}
            continue
        mapping = mapped.get(field)
        if mapping is None:
            missing_contract.append(field)
            gap("contract_field_unmapped", f"output_contract field {field!r} is not mapped in contract_map.json")
            contract_echo[field] = {"status": "missing", "note": "not mapped"}
            continue
        if isinstance(mapping, dict):
            value = mapping.get("value")
            artifact = mapping.get("artifact")
            if value is None and artifact is not None:
                value = artifact
            status = "full"
            if artifact is not None and not common.artifact_exists(artifact, out_dir):
                status = "missing"
                gap("contract_artifact_missing", f"contract field {field!r}: artifact not found: {artifact}")
            if value is None:
                status = "missing"
                gap("contract_value_missing", f"contract field {field!r}: no value")
            contract_values[field] = value
            contract_echo[field] = {"status": status, "value": value, "artifact": artifact, "note": mapping.get("note")}
        else:
            value = mapping
            status = "full"
            if isinstance(value, str) and value.lower().endswith((".pptx", ".pdf", ".png", ".json")) and not common.artifact_exists(value, out_dir):
                status = "missing"
                gap("contract_artifact_missing", f"contract field {field!r}: path not found: {value}")
            contract_values[field] = value
            contract_echo[field] = {"status": status, "value": value}

    status = common.derive_status(errors, contract_missing=len(missing_contract), missing_artifacts=0, hint=plan.get("status"), blocked=(not deck_path or not deck_path.is_file()))
    if gaps and status == "success":
        status = "partial"

    deliverables = []
    if deck_path:
        deliverables.append({"role": "editable_pptx", "path": str(deck_path), "exists": deck_path.is_file()})
    if export_dir and export_dir.is_dir():
        for p in sorted(export_dir.rglob("*.pdf")):
            deliverables.append({"role": "rendered_pdf", "path": str(p), "exists": True})
        for p in sorted(export_dir.rglob("page-*.png"))[:200]:
            deliverables.append({"role": "rendered_png", "path": str(p), "exists": True})
    ev_path = Path(args.evidence) if args.evidence else work_dir / "evidence.json"
    deliverables.append({"role": "slide_evidence", "path": str(ev_path), "exists": ev_path.is_file()})
    cl_path = Path(args.change_log) if args.change_log else work_dir / "change_log.json"
    deliverables.append({"role": "change_log", "path": str(cl_path), "exists": cl_path.is_file()})
    for role, path in (("layout_check", work_dir / "layout_lint.json"), ("export_check", work_dir / "export_check.json"), ("build_report", work_dir / "build_report.json")):
        deliverables.append({"role": role, "path": str(path), "exists": path.is_file()})

    evidence_unit = "slide:<index> layout:<name> | source:<file>#<page/section/figure> | template:<layout>"
    evidence_obj = {
        "unit": (evidence or {}).get("unit") or evidence_unit,
        "items": (evidence or {}).get("items") or [],
    }

    template_info = {}
    if build_report:
        template_info = {
            "template": build_report.get("template"),
            "source_deck": build_report.get("source") or build_report.get("source_deck"),
            "mode": build_report.get("mode"),
            "build_out_sha256": build_report.get("out_sha256"),
        }
    result = {"case_id": plan.get("case_id") or case_obj.get("case_id")}
    collisions = {f for f in contract_fields if f in INTERNAL_KEYS}
    for field in contract_fields:
        if field in contract_values:
            result[field] = contract_values[field]

    internal = {
        "status": status,
        "deliverables": deliverables,
        "gaps": gaps,
        "limits": plan.get("limits") or [],
        "uncertainty": plan.get("uncertainty") or [],
        "checks": {
            "slide_count": deck_info["slide_count"] if deck_info else None,
            "layout_errors": len(layout_lint.get("errors", [])) if layout_lint else None,
            "layout_warnings": len(layout_lint.get("warnings", [])) if layout_lint else None,
            "export_errors": len(export_check.get("errors", [])) if export_check else None,
            "export_warnings": len(export_check.get("warnings", [])) if export_check else None,
            "slides_with_notes": deck_info["summary"]["slides_with_notes"] if deck_info else None,
            "images": deck_info["summary"]["pictures"] if deck_info else None,
            "tables": deck_info["summary"]["tables"] if deck_info else None,
            "charts": deck_info["summary"]["charts"] if deck_info else None,
        },
        "evidence": evidence_obj,
        "evidence_unit": evidence_unit,
        "output_contract": contract_echo,
        "change_log": change_log.get("changes") if isinstance(change_log, dict) else change_log,
        "template": template_info,
        "versions": {
            "skill": "slide-template-fit-kit 1.0.0",
            "inspect_schema": "pptx-inspect/v1",
            "python_pptx": _version("pptx"),
            "lxml": _version("lxml"),
        },
        "meta": {
            "case": str(case_path),
            "case_root": str(case_root),
            "plan": args.plan,
            "out_dir": str(out_dir),
            "work_dir": str(work_dir),
            "deck": str(deck_path) if deck_path else None,
            "generated_at": common.utc_now(),
        },
    }
    for key, value in internal.items():
        if key in collisions:
            target = "internal_" + key
            while target in result or target in internal or target in contract_fields:
                target = "_" + target
            result[target] = value
        else:
            result[key] = value

    common.save_json(out_dir / "result.json", result)
    print(f"result -> {out_dir / 'result.json'}  status={status}  gaps={len(gaps)}  contract={len(contract_fields)}")
    for g in gaps:
        print(f"  GAP {g['code']}: {g['message']}")
    return 0 if status in ("success", "partial") else 1


def _version(module):
    try:
        m = __import__(module)
        return getattr(m, "__version__", None)
    except Exception:
        return None


if __name__ == "__main__":
    raise SystemExit(main())
