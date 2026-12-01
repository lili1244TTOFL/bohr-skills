#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同输入对照测量：白模产物目录 vs 本 Skill 输出目录，逐项算数，不判好坏。

用法：
    python examples/baseline/measure.py --base <白模产物目录> --skill <本包 out 目录>

两侧读同一份输入（段号、术语表、译文都相同）时的产物。任何一项在该侧没有
对应字段就记 `null`，不补 0。输出的 JSON 就是 `baseline_阅读03.json` 的 `指标` 段。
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


def base_side(d: Path) -> dict:
    r = _load(d / "result.json")
    segs = r.get("segments") or []
    checks = r.get("checks") or {}
    tr = r.get("translation") or {}
    pairs = tr.get("sentence_pairs")
    n_sent = len(pairs) if isinstance(pairs, list) else None
    return {
        "段数": len(segs),
        "段带页码": sum(1 for s in segs if s.get("page") not in (None, "")),
        "段带字符区间": sum(1 for s in segs if s.get("start") is not None
                          and s.get("end") is not None),
        "句数": n_sent,
        "术语命中率": checks.get("term_rate"),
        "检出问题数": len(checks.get("problems") or []),
        "待确认标注条数": len(r.get("gaps") or [])
                        + len([x for x in (r.get("uncertainty") or []) if x]),
        "bilingual 字节": (d / "bilingual.md").stat().st_size
                          if (d / "bilingual.md").is_file() else None,
    }


def skill_side(d: Path) -> dict:
    r = _load(d / "result.json")
    anchors = ((r.get("证据与边界") or {}).get("anchors") or [])
    res = r.get("阅读/解析结果") or {}
    checks = r.get("checks") or {}
    return {
        "段数": res.get("segments"),
        "段带页码": sum(1 for a in anchors if a.get("page")),
        "段带字符区间": sum(1 for a in anchors
                          if a.get("char_start") is not None
                          and a.get("char_end") is not None),
        "句数": res.get("sentences"),
        "术语命中率": (checks.get("term_consistency") or {}).get("译名命中率"),
        "检出问题数": checks.get("n_problems"),
        "待确认标注条数": (checks.get("n_manual_check") or 0),
        "bilingual 字节": (d / "bilingual.md").stat().st_size
                          if (d / "bilingual.md").is_file() else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="白模产物目录（含 result.json）")
    ap.add_argument("--skill", required=True, help="本包 out 目录（含 result.json）")
    ap.add_argument("--out", default=None, help="写到文件；不给就打印")
    a = ap.parse_args()
    b, s = base_side(Path(a.base)), skill_side(Path(a.skill))
    order = ["段数", "段带页码", "段带字符区间", "句数", "术语命中率",
             "检出问题数", "待确认标注条数", "bilingual 字节"]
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
                    "段数/页码/区间来自 result.json 的 segments（基础侧）与"
                    " 证据与边界.anchors（本侧）；术语率取 checks.term_rate 与"
                    " checks.term_consistency.译名命中率；检出问题数取"
                    " checks.problems 长度与 checks.n_problems。"}
    txt = json.dumps(data, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(txt + "\n", encoding="utf-8")
        print("wrote", a.out)
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
