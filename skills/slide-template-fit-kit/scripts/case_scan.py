#!/usr/bin/env python3
"""Inventory a case directory and list candidate requirement fields.

The summary is an index only. The model must still read case.json, task.md and
the actual material files before deciding anything.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

DECK_EXT = {".pptx", ".ppt"}
DOC_EXT = {".pdf", ".docx", ".md", ".txt", ".csv", ".xlsx", ".tex", ".bib"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".svg", ".tif", ".tiff", ".webp"}

TOKEN_GROUPS = {
    "slide_count": ["slide_count", "slides_count", "num_slides", "max_slides", "slide_limit", "pages", "页数", "总页"],
    "time": ["time", "duration", "minutes", "seconds", "时长", "分钟", "秒"],
    "audience": ["audience", "presenter", "listener", "听众", "受众"],
    "language": ["language", "locale", "lang", "语言"],
    "notes": ["notes", "speaker", "讲稿", "备注", "讲解"],
    "template": ["template", "master", "layout", "模板", "版式"],
    "start_deck": ["start_deck", "starting_deck", "source_deck", "deck", "initial", "起始", "原稿", "旧稿"],
    "output_contract": ["output_contract", "契约", "输出字段"],
}


def _walk(node, pointer="", out=None, max_items=300):
    if out is None:
        out = []
    if len(out) >= max_items:
        return out
    if isinstance(node, dict):
        for k, v in node.items():
            cur = f"{pointer}/{str(k).replace('~', '~0').replace('/', '~1')}"
            lk = str(k).lower()
            for group, tokens in TOKEN_GROUPS.items():
                if any(t in lk for t in tokens):
                    out.append({"group": group, "pointer": cur, "key": str(k), "value": json.dumps(v, ensure_ascii=False)[:500]})
                    break
            _walk(v, cur, out, max_items)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk(v, f"{pointer}/{i}", out, max_items)
    return out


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
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    root = Path(args.input).resolve()
    if not root.is_dir():
        print(f"input directory not found: {root}", file=sys.stderr)
        return 2
    files = common.scan_files(root)
    decks = [f["path"] for f in files if Path(f["path"]).suffix.lower() in DECK_EXT]
    docs = [f["path"] for f in files if Path(f["path"]).suffix.lower() in DOC_EXT]
    images = [f["path"] for f in files if Path(f["path"]).suffix.lower() in IMG_EXT]
    case_path = root / "case.json"
    case_obj = common.load_json(case_path) if case_path.is_file() else {}
    summary = {
        "input_root": str(root),
        "case_id": case_obj.get("case_id") if isinstance(case_obj, dict) else None,
        "case_top_keys": list(case_obj.keys()) if isinstance(case_obj, dict) else [],
        "files": files,
        "decks": decks,
        "documents": docs,
        "images": images,
        "candidate_fields": _walk(case_obj),
        "output_contract_fields": _contract_fields(case_obj),
        "task_md_present": (root / "task.md").is_file(),
        "resources_yaml_present": any(str(f["path"]).endswith("environment/resources.yaml") for f in files),
    }
    out = Path(args.out) if args.out else root / "case_summary.json"
    common.save_json(out, summary)
    print(f"case: {summary['case_id']}  files={len(files)} decks={len(decks)} docs={len(docs)} images={len(images)}")
    print(f"decks: {decks}")
    print(f"output_contract fields: {summary['output_contract_fields']}")
    for item in summary["candidate_fields"][:30]:
        print(f"  [{item['group']}] {item['pointer']} = {item['value'][:120]}")
    print(f"summary -> {out}")
    print("Index only: read the actual case.json, task.md and material files before planning.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
