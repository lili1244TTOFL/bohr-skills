#!/usr/bin/env python3
"""Inventory a series-figure case without making semantic judgments.

The output is a factual summary: case keys, contract fields, file tree, and
per-image facts (text, colors, fonts, ids, element counts). The executing
model still reads case.json and task.md itself before deciding anything.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import sys
sys.dont_write_bytecode = True

from common import (
    IMAGE_EXTS,
    collect_files,
    find_case_json,
    load_json,
    parse_svg,
    rel_to,
    save_json,
    svg_dimensions,
    svg_viewbox,
    local,
)
from style_tools import extract_svg_facts


def summarize_contract(case: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    candidates = ["output_contract", "outputContract", "contract", "outputs"]
    for key in candidates:
        if key in case:
            val = case[key]
            info: Dict[str, Any] = {"source_key": key, "type": type(val).__name__}
            if isinstance(val, dict):
                if isinstance(val.get("properties"), dict):
                    info["fields"] = list(val["properties"].keys())
                    info["schema_properties"] = val["properties"]
                    info["additional_properties"] = val.get("additionalProperties")
                    info["required"] = val.get("required", [])
                else:
                    info["fields"] = list(val.keys())
                    info["raw"] = val
            elif isinstance(val, list):
                info["fields"] = [str(x) for x in val]
            elif isinstance(val, str):
                info["value"] = val
            out[key] = info
    return out


def summarize_image(path: Path, root: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "path": rel_to(path, root),
        "ext": path.suffix.lower(),
        "bytes": path.stat().st_size,
    }
    if path.suffix.lower() == ".svg":
        try:
            svg = parse_svg(path)
            w, h = svg_dimensions(svg)
            info["width"] = w
            info["height"] = h
            info["viewBox"] = list(svg_viewbox(svg))
            info["root_attributes"] = dict(svg.attrib)
            facts = extract_svg_facts(svg)
            info["element_counts"] = facts["element_counts"]
            info["texts"] = facts["texts"]
            info["colors"] = facts["colors"]
            info["fonts"] = facts["fonts"]
            info["font_sizes"] = facts["font_sizes"]
            info["stroke_widths"] = facts["stroke_widths"]
            info["ids"] = facts["ids"]
            info["classes"] = facts["classes"]
            # Text elements with a few attributes useful for mapping.
            text_nodes: List[Dict[str, Any]] = []
            for el in svg.iter():
                if local(el.tag) == "text":
                    text_nodes.append(
                        {
                            "text": "".join(el.itertext()).strip(),
                            "id": el.attrib.get("id"),
                            "class": el.attrib.get("class"),
                            "x": el.attrib.get("x"),
                            "y": el.attrib.get("y"),
                            "font-size": el.attrib.get("font-size") or (el.attrib.get("style") or ""),
                        }
                    )
            info["text_nodes"] = text_nodes
        except Exception as e:
            info["error"] = f"SVG parse failed: {e}"
    else:
        try:
            from PIL import Image  # type: ignore

            with Image.open(path) as im:
                info["width"], info["height"] = im.size
                info["mode"] = im.mode
        except Exception as e:
            info["error"] = f"raster inspection unavailable: {e}"
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input", help="directory containing case.json and task.md")
    ap.add_argument("--out", default="/app/work/case_summary.json")
    ap.add_argument("--max-texts", type=int, default=300)
    args = ap.parse_args()

    root = Path(args.input).resolve()
    case_path = find_case_json(root)
    case_root = case_path.parent
    case = load_json(case_path)
    summary: Dict[str, Any] = {
        "input_root": str(root),
        "case_json": rel_to(case_path, root),
        "case_id": case.get("case_id") or case.get("id"),
        "top_level_keys": {k: type(v).__name__ for k, v in case.items()} if isinstance(case, dict) else {},
        "contract": summarize_contract(case if isinstance(case, dict) else {}),
        "files": [],
        "images": [],
        "json_files": [],
        "notes": [
            "This summary is a factual index, not a substitute for reading case.json and task.md.",
            "Do not drop or rewrite scientific text, counts, orientation, units, or labels.",
        ],
    }

    for p in collect_files(root):
        item = {"path": rel_to(p, root), "bytes": p.stat().st_size, "ext": p.suffix.lower()}
        summary["files"].append(item)
        if p.suffix.lower() in IMAGE_EXTS:
            summary["images"].append(summarize_image(p, root))
        elif p.suffix.lower() == ".json" and p != case_path:
            try:
                data = load_json(p)
                summary["json_files"].append(
                    {
                        "path": rel_to(p, root),
                        "top_level_keys": list(data.keys()) if isinstance(data, dict) else type(data).__name__,
                    }
                )
            except Exception as e:
                summary["json_files"].append({"path": rel_to(p, root), "error": str(e)})

    # Keep the full case available in the work directory for exact contract names.
    save_json(Path(args.out).parent / "case_full.json", case)
    save_json(args.out, summary)

    print(f"case_json: {summary['case_json']}")
    print(f"case_id: {summary['case_id']}")
    print(f"top_level_keys: {', '.join(summary['top_level_keys'].keys())}")
    if summary["contract"]:
        for key, info in summary["contract"].items():
            print(f"contract[{key}].fields: {', '.join(info.get('fields', [])) or '(see case_full.json)'}")
    print(f"files: {len(summary['files'])}  images: {len(summary['images'])}")
    for img in summary["images"]:
        dims = f"{img.get('width')}x{img.get('height')}"
        print(f"  {img['path']}  {dims}  texts={len(img.get('texts', []))}  colors={len(img.get('colors', []))}")
    print(f"summary: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
