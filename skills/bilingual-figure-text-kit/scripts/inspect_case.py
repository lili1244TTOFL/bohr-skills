#!/usr/bin/env python3
"""Inventory a case directory and list candidate fields for the model.

This script never decides the correct text or the target language. It only
makes the raw material visible: case.json contents, files, image candidates,
language fields, label-like records, font requirements and output_contract
field names.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".svg", ".gif"}
LABEL_KEY_HINTS = ("old", "new", "correct", "text", "zh", "en", "before", "after", "错误", "正确", "替换", "bilingual", "translation")


def _find_label_dicts(node, pointer="", out=None, max_items=200):
    if out is None:
        out = []
    if len(out) >= max_items:
        return out
    if isinstance(node, dict):
        keys_lower = [str(k).lower() for k in node.keys()]
        hits = [k for k in keys_lower if any(h in k for h in LABEL_KEY_HINTS)]
        if len(hits) >= 2 or ("bbox" in keys_lower and hits):
            out.append(
                {
                    "pointer": pointer,
                    "keys": list(node.keys()),
                    "preview": json.dumps(node, ensure_ascii=False)[:600],
                }
            )
        for k, v in node.items():
            child = f"{pointer}/{str(k).replace('~', '~0').replace('/', '~1')}"
            _find_label_dicts(v, child, out, max_items)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _find_label_dicts(v, f"{pointer}/{i}", out, max_items)
    return out


def _contract_fields(case_obj):
    out = []
    for cand in common.walk_key_candidates(case_obj, ["output_contract"]):
        ptr = cand["pointer"]
        if not ptr.rstrip("/").endswith("output_contract"):
            continue
        try:
            node = common.json_pointer_get(case_obj, ptr)
        except Exception:
            continue
        fields = []
        if isinstance(node, dict):
            for k in node.keys():
                fields.append({"name": str(k), "raw": node[k]})
        elif isinstance(node, list):
            for i, item in enumerate(node):
                name = None
                if isinstance(item, str):
                    name = item
                elif isinstance(item, dict):
                    for key in ("name", "field", "key", "id", "字段"):
                        if key in item:
                            name = str(item[key])
                            break
                fields.append({"name": name, "raw": item, "index": i})
        out.append({"pointer": ptr, "shape": type(node).__name__, "fields": fields})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="case input directory (contains case.json and task.md)")
    ap.add_argument("--case", default=None, help="case json path (default: <input>/case.json)")
    ap.add_argument("--out", default=None, help="summary json output path")
    args = ap.parse_args(argv)

    root = Path(args.input).resolve()
    if not root.is_dir():
        print(f"input directory not found: {root}", file=sys.stderr)
        return 2
    case_path = Path(args.case) if args.case else root / "case.json"
    if not case_path.is_file():
        # fall back to the first case*.json at the input root
        matches = sorted(root.glob("case*.json"))
        if not matches:
            print(f"case.json not found under {root}", file=sys.stderr)
            return 2
        case_path = matches[0]
    case_obj = common.load_json(case_path)

    files = []
    images = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            files.append({"path": rel, "bytes": p.stat().st_size})
            if p.suffix.lower() in IMAGE_EXT:
                images.append(rel)

    summary = {
        "input_root": str(root),
        "case_path": str(case_path),
        "case_id": case_obj.get("case_id") if isinstance(case_obj, dict) else None,
        "case_top_keys": list(case_obj.keys()) if isinstance(case_obj, dict) else [],
        "files": files,
        "image_candidates": images,
        "language_candidates": common.walk_key_candidates(
            case_obj, ["lang", "locale", "语言", "language", "bilingual", "双语", "output_version"]
        ),
        "label_candidates_list": common.list_candidates(
            case_obj, ["label", "text", "annotation", "item", "correction", "update", "target", "标签", "文字"]
        ),
        "label_candidates_dict": _find_label_dicts(case_obj),
        "font_candidates": common.walk_key_candidates(case_obj, ["font", "字体"]),
        "output_contract": _contract_fields(case_obj),
        "task_md_present": (root / "task.md").is_file(),
    }
    out = Path(args.out) if args.out else root / "case_summary.json"
    common.save_json(out, summary)

    print(f"case: {summary['case_id']}  ({case_path})")
    print(f"files: {len(files)}  images: {len(images)}  -> {', '.join(images[:8])}")
    for i, lc in enumerate(summary["language_candidates"][:6]):
        print(f"lang[{i}] {lc['pointer']} = {lc['value_preview'][:120]}")
    for i, lc in enumerate(summary["label_candidates_list"][:6]):
        print(f"labels[{i}] {lc['pointer']} count={lc['count']} keys={lc['item_keys']}")
    for i, oc in enumerate(summary["output_contract"]):
        names = [f["name"] for f in oc["fields"]]
        print(f"output_contract[{i}] {oc['pointer']} shape={oc['shape']} fields={names}")
    print(f"summary -> {out}")
    print("The summary is an index only. Read the full case.json and task.md before deciding.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
