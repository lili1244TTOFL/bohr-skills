#!/usr/bin/env python3
"""Assemble result.json from the case contract and the real check results.

The status is derived from the checks; a plan's own status hint can only make
it more cautious (partial/blocked), never override a failed check to success.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import textrules  # noqa: E402

RANK = {"success": 0, "partial": 1, "undetermined": 2, "blocked": 3, "refused": 4}
CRITICAL = {"case_id", "status"}
INTERNAL_KEYS = {
    "deliverables",
    "gaps",
    "limits",
    "label_check_path",
    "output_contract",
    "checks",
    "evidence",
    "evidence_unit",
    "source_refs",
    "meta",
}


def _artifact_exists(out_dir, value):
    if value is None:
        return False
    try:
        p = Path(str(value))
        if not p.is_absolute():
            p = out_dir / p
        return p.is_file()
    except Exception:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None)
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    layout_path = Path(args.layout)
    case_path = Path(args.case)
    out_dir = Path(args.out)
    work_dir = Path(args.work) if args.work else plan_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    plan = common.load_json(plan_path)
    layout = common.load_json(layout_path)
    case_obj = common.load_json(case_path)

    checks_path = work_dir / "output_checks.json"
    checks = common.load_json(checks_path) if checks_path.is_file() else None
    contract_path = work_dir / "contract_map.json"
    contract_map = common.load_json(contract_path) if contract_path.is_file() else None
    render_path = work_dir / "render_report.json"
    render_report = common.load_json(render_path) if render_path.is_file() else None
    image_log_path = work_dir / "image_model_log.json"
    image_log = common.load_json(image_log_path) if image_log_path.is_file() else None

    gaps = []

    def gap(code, message):
        gaps.append({"code": code, "message": message})

    if checks is None:
        gap("missing_output_checks", "work/output_checks.json is missing; the output was not checked")
    else:
        for e in checks.get("errors", []):
            gap("check_" + str(e.get("code")), str(e.get("message")))

    contract_fields = textrules.contract_field_names(case_obj)
    mapped = {}
    if isinstance(contract_map, dict):
        mapped = contract_map.get("fields") or {}
    elif contract_map is not None:
        gap("bad_contract_map", "contract_map.json must be an object with a 'fields' object")

    result = {
        "case_id": plan.get("case_id") or case_obj.get("case_id"),
    }
    contract_echo = {}
    missing_contract = []
    internal = {}  # internal keys not yet written; renamed if a contract field collides
    collisions = set()

    for field in contract_fields:
        if field in CRITICAL:
            gap("contract_field_name_collision", f"output_contract field {field!r} collides with a required result key")
            missing_contract.append(field)
            contract_echo[field] = {"status": "missing", "note": "collides with a required key"}
            continue
        if field in INTERNAL_KEYS:
            collisions.add(field)
        mapping = mapped.get(field)
        if mapping is None:
            missing_contract.append(field)
            gap("contract_field_unmapped", f"output_contract field {field!r} is not mapped in contract_map.json")
            contract_echo[field] = {"status": "missing", "note": "not mapped"}
            continue
        if isinstance(mapping, dict):
            value = mapping.get("value")
            artifact = mapping.get("artifact")
            note = mapping.get("note")
            status = "full"
            if value is None and artifact is not None:
                value = artifact
            if artifact is not None and not _artifact_exists(out_dir, artifact):
                status = "missing"
                gap("contract_artifact_missing", f"contract field {field!r}: artifact not found: {artifact}")
            if value is None:
                status = "missing"
                gap("contract_value_missing", f"contract field {field!r}: no value")
        else:
            value = mapping
            artifact = None
            note = None
            status = "full"
            if isinstance(value, str) and value.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".json")) and not _artifact_exists(out_dir, value):
                status = "missing"
                gap("contract_artifact_missing", f"contract field {field!r}: value path not found: {value}")
        result[field] = value
        contract_echo[field] = {"status": status, "value": value, "artifact": artifact, "note": note}

    status = "success"
    if checks is None or checks.get("errors") or missing_contract:
        status = "partial"
    if not plan.get("source_image") or not (Path(args.case_root) / str(plan.get("source_image"))).is_file():
        status = "blocked"
        gap("source_image_missing", f"source image missing: {plan.get('source_image')}")

    hint = plan.get("status")
    if hint in RANK and RANK[hint] > RANK[status]:
        status = hint

    deliverables = []
    output_image = plan.get("output_image")
    if output_image:
        p = out_dir / output_image
        deliverables.append({"role": "updated_image", "path": str(p), "exists": p.is_file()})
    lc_name = plan.get("label_check_name") or "label_check.json"
    lc_path = out_dir / lc_name
    deliverables.append({"role": "label_check", "path": str(lc_path), "exists": lc_path.is_file()})
    if not lc_path.is_file():
        gap("label_check_missing", f"label check file missing: {lc_path}")
        if status == "success":
            status = "partial"

    limits = []
    if isinstance(plan.get("limits"), list):
        limits.extend(str(x) for x in plan["limits"])
    if render_report:
        for p in render_report.get("problems", []):
            limits.append("render: " + str(p))
    if image_log is None:
        limits.append("no image-model call was recorded (work/image_model_log.json missing)")
    else:
        if not image_log.get("used"):
            limits.append("image model was not called for this case")
        else:
            limits.append(f"image model tool: {image_log.get('tool')} (calls={image_log.get('calls')})")

    layout_by_id = {lab.get("id"): lab for lab in layout.get("labels", []) if isinstance(lab, dict)}
    evidence_items = []
    for lab in plan.get("labels") or []:
        if not isinstance(lab, dict):
            continue
        lay = layout_by_id.get(lab.get("id"), {})
        evidence_items.append(
            {
                "id": lab.get("id"),
                "source_ref": lab.get("source_ref"),
                "given_texts": lab.get("given_texts"),
                "rendered_lines": lab.get("lines"),
                "bbox": lay.get("bbox") or lab.get("bbox"),
                "status": lay.get("fit", None),
            }
        )
    internal = {
        "status": status,
        "deliverables": deliverables,
        "gaps": gaps,
        "limits": limits,
        "label_check_path": str(lc_path),
        "output_contract": contract_echo,
        "checks": checks.get("checks", {}) if checks else {},
        "evidence": {
            "unit": "source_ref = case.json:<json_pointer> | task.md:<line> | <input_path>+bbox",
            "items": evidence_items,
        },
        "evidence_unit": "source_ref = case.json:<json_pointer> | task.md:<line> | <input_path>+bbox",
        "source_refs": [lab.get("source_ref") for lab in (plan.get("labels") or []) if isinstance(lab, dict) and lab.get("source_ref")],
        "meta": {
            "plan": str(plan_path),
            "layout": str(layout_path),
            "case": str(case_path),
            "work": str(work_dir),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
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

    out_path = out_dir / "result.json"
    common.save_json(out_path, result)
    print(f"result: {out_path}  status={status}  gaps={len(gaps)}  contract={len(contract_fields)}")
    for g in gaps:
        print(f"  GAP {g['code']}: {g['message']}")
    return 0 if status in ("success", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
