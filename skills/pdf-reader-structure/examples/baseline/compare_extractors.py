#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第三方方案对照：同一份 PDF，pypdf 纯文本提取 vs 本 Skill 产物。

用法：
    python examples/baseline/compare_extractors.py --pdf paper.pdf --skill <本包 out 目录>

只算数：字符数、段落数、有没有坐标/角色/章节树/表格网格/公式编号、页眉页脚是否还在。
不判「谁更好」，判据写在 `指标` 的 `说明` 里。
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pypdf_side(pdf: Path) -> dict:
    try:
        from pypdf import PdfReader
    except Exception:  # noqa: BLE001
        return {"字符数": None, "说明": "本机无 pypdf"}
    r = PdfReader(str(pdf))
    texts = [(p.extract_text() or "") for p in r.pages]
    full = "\n".join(texts)
    paras = [x for x in re.split(r"\n\s*\n", full) if x.strip()]
    # 页眉是否剔除：第一页首行若在第二页也出现，说明重复页眉还留在正文里
    first = (texts[0].strip().splitlines() or [""])[0].strip()
    leaked = sum(1 for x in texts[1:] if first and first in x)
    return {"页数": len(texts), "字符数": len(re.sub(r"\s+", "", full)),
            "段落数": len(paras), "块坐标": 0, "块角色": 0, "章节树": 0,
            "表格网格": 0, "公式编号": 0, "页眉页脚残留条数": leaked,
            "说明": "pypdf 只给纯文本；页眉残留=第一页首行在后续页出现的次数"}


def skill_side(d: Path) -> dict:
    r = _load(d / "result.json")
    md = (d / "parsed.md")
    txt = md.read_text(encoding="utf-8") if md.is_file() else ""
    blocks = _load(d / "blocks.json")
    src_chars = sum(len(re.sub(r"\s+", "", b.get("text") or "")) for b in blocks)
    tabs = [t for t in (r.get("tables") or []) if t.get("n_rows")]
    return {"页数": (r.get("stats") or {}).get("pages"),
            "字符数": src_chars,
            "段落数": len(r.get("paragraphs") or []),
            "块坐标": sum(1 for b in blocks if b.get("bbox")),
            "块角色": sum(1 for b in blocks if b.get("role")),
            "章节树": sum(1 for _ in _walk(r.get("sections") or [])),
            "表格网格": len(tabs),
            "公式编号": len([f for f in (r.get("formulas") or []) if f.get("no")]),
            "页眉页脚残留条数": int(re.search(
                r"残留=(\d+)",
                str((r.get("checks") or {}).get("页眉页脚已剔除", {}).get("detail") or "0")
            ).group(1)) if re.search(
                r"残留=(\d+)",
                str((r.get("checks") or {}).get("页眉页脚已剔除", {}).get("detail") or "")
            ) else None,
            "说明": "字符数只数块文本（不含 Markdown 注释与表线）；章节树按全部节点数"}


def _walk(nodes: list[dict]):
    for n in nodes or []:
        yield n
        yield from _walk(n.get("children") or [])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--skill", required=True, help="本包 out 目录")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    b, s = pypdf_side(Path(a.pdf)), skill_side(Path(a.skill))
    keys = ["页数", "字符数", "段落数", "块坐标", "块角色", "章节树", "表格网格",
            "公式编号", "页眉页脚残留条数"]
    rows = []
    for k in keys:
        bv, sv = b.get(k), s.get(k)
        verdict = "持平" if bv == sv else ("本包更高" if (isinstance(bv, (int, float))
                                                       and isinstance(sv, (int, float))
                                                       and sv > bv) else "不同")
        rows.append({"指标": k, "pypdf": bv, "本 Skill": sv, "方向": verdict})
    data = {"指标": rows,
            "口径": "同一份 PDF；pypdf 只做纯文本提取，没有版面、坐标、角色、章节与表格结构。"
                    "「块坐标/块角色/章节树/表格网格/公式编号」四项对 pypdf 记 0，"
                    "不是它做错了，是它不提供这些字段。"}
    txt = json.dumps(data, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(txt + "\n", encoding="utf-8")
        print("wrote", a.out)
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
