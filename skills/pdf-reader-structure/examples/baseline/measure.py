#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同输入对照测量：基础 Agent（白模）产物 vs 本 Skill 输出，逐项算数，不判好坏。

用法：
    python examples/baseline/measure.py --base <白模产物目录> --skill <本包 out 目录>

两侧读同一份 PDF。任何一项在该侧没有对应字段就记 null，不补 0。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _depth(nodes: list[dict], base: int = 0) -> int:
    best = base
    for n in nodes or []:
        best = max(best, _depth(n.get("children") or [], base + int(n.get("level") or 1)))
    return best


def base_side(d: Path) -> dict:
    r = _load(d / "result.json")
    blocks = r.get("blocks") or []
    secs = r.get("章节") or []
    tabs = r.get("表格") or []
    return {
        "块数": len(blocks) or None,
        "块带字符位置": sum(1 for b in blocks if b.get("bbox") or b.get("bbox_pt")),
        "块带判据": sum(1 for b in blocks if b.get("note") or b.get("why")),
        "章节数": len(secs),
        "章节最大层级": max([int(s.get("level") or 1) for s in secs], default=None),
        "表格数": len(tabs),
        "有网格的表格数": sum(1 for t in tabs if t.get("grid")),
        "公式数": len(r.get("公式") or []),
        "图数": len(r.get("图表") or []),
        "脚注数": len((r.get("页眉页脚脚注") or {}).get("footnotes") or []),
        "参考文献数": len(r.get("参考文献") or []),
        "缺口条数": len(r.get("uncertainty") or []),
        "需人工定位的块": sum(1 for b in blocks if not (b.get("bbox") or b.get("bbox_pt"))),
        "结构文件数": 0,
    }


def skill_side(d: Path) -> dict:
    r = _load(d / "result.json")
    blocks = _load(d / "blocks.json")
    secs = r.get("sections") or []
    tabs = r.get("tables") or []
    return {
        "块数": len(blocks) or None,
        "块带字符位置": sum(1 for b in blocks if b.get("bbox")),
        "块带判据": sum(1 for b in blocks if b.get("why")),
        "章节数": sum(1 for _ in _walk(secs)),
        "章节最大层级": max([int(s.get("level") or 1) for s in _walk(secs)], default=None),
        "表格数": len(tabs),
        "有网格的表格数": sum(1 for t in tabs if t.get("n_rows")),
        "公式数": len(r.get("formulas") or []),
        "图数": len(r.get("figures") or []),
        "脚注数": len(r.get("footnotes") or []),
        "参考文献数": len(r.get("references") or []),
        "缺口条数": len(r.get("gaps") or []),
        "需人工定位的块": sum(1 for b in blocks if not b.get("bbox")),
        "结构文件数": sum(1 for f in ("blocks.json", "sections.json", "formulas.md",
                                     "figures.md", "footnotes.md")
                          if (d / f).is_file()),
    }


def _walk(nodes: list[dict]):
    for n in nodes or []:
        yield n
        yield from _walk(n.get("children") or [])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="白模产物目录（含 result.json）")
    ap.add_argument("--skill", required=True, help="本包 out 目录（含 result.json）")
    ap.add_argument("--out", default=None, help="写到文件；不给就打印")
    a = ap.parse_args()
    b, s = base_side(Path(a.base)), skill_side(Path(a.skill))
    order = ["结构文件数", "块数", "块带字符位置", "块带判据", "需人工定位的块",
             "章节数", "章节最大层级", "表格数", "有网格的表格数", "公式数", "图数",
             "脚注数", "参考文献数", "缺口条数"]
    rows = []
    for k in order:
        bv, sv = b.get(k), s.get(k)
        if bv is None or sv is None:
            verdict = "不可比"
        elif isinstance(bv, (int, float)) and isinstance(sv, (int, float)):
            verdict = "持平" if bv == sv else ("更高" if sv > bv else "更低")
        else:
            verdict = "持平" if bv == sv else "不同"
        rows.append({"指标": k, "基础": bv, "本 Skill": sv, "方向": verdict})
    data = {"指标": rows,
            "口径": "两侧同输入；null 表示该侧没有这个字段，不作 0 处理。"
                    "块数取 result.json.blocks（基础侧）与 out/blocks.json（本侧）；"
                    "章节最大层级取章节树最深一层；有网格的表格数只数带行列的，"
                    "只认表题、无网格的表计在「表格数」里不在这里。"}
    txt = json.dumps(data, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(txt + "\n", encoding="utf-8")
        print("wrote", a.out)
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
