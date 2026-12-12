#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe.py — 算草稿对材料事实的覆盖率，并把漏掉的挑回来。

覆盖判定只有两条，客观、不分类：
  1. 数值项：该数值出现在草稿或参数表里即算覆盖；
  2. 键值项：值（前 40 字符）出现，或键名出现，即算覆盖；
  3. 步骤项：该行前 12 个非空白字符出现即算覆盖。

用法：python probe.py --inventory work/inventory.tsv --draft draft.md [--params params.tsv]
"""
import argparse
import re
import sys
from pathlib import Path


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def read_rows(path: Path) -> list[dict]:
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) >= 6:
            rows.append({"id": parts[0], "kind": parts[1], "key": parts[2],
                         "value": parts[3], "src": parts[4], "ctx": parts[5]})
    return rows


def covered(item: dict, text: str) -> bool:
    t = norm(text)
    if item["kind"] == "数值":
        val = (item["value"] or "").strip()
        if not val:
            return False
        # 词边界：前后不能再是数字或小数点，防 21127 被 211269 顺带命中
        pat = r"(?<![\d.])" + re.escape(val) + r"(?![\d])"
        return re.search(pat, text) is not None
    if item["kind"] == "键值":
        val = norm(item["value"])[:40]
        return (val and val in t) or (item["key"] and norm(item["key"]) in t)
    head = norm(item["value"])[:12]
    return bool(head) and head in t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--draft", nargs="+", required=True, help="正文，可多份")
    ap.add_argument("--params", default=None, help="参数表（也可直接放进 --draft）")
    ap.add_argument("--sections", type=int, default=0, help="至少几节（0=不查）")
    ap.add_argument("--check-params", action="store_true", help="校验参数表的类型与推导列")
    a = ap.parse_args(argv)
    items = read_rows(Path(a.inventory))
    files = list(a.draft) + ([a.params] if a.params else [])
    text = "\n".join(Path(p).read_text(encoding="utf-8") for p in files if Path(p).exists())
    miss = [it for it in items if not covered(it, text)]
    kinds: dict[str, int] = {}
    for it in miss:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    bad_sections = []
    if a.sections:
        heads = [(m.start(), m.group(1).strip()) for m in
                 re.finditer(r"^#{1,3}\s*(.+)$", text, flags=re.M)]
        bodies = []
        for i, (pos, name) in enumerate(heads):
            end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
            bodies.append((name, len(norm(text[pos:end]))))
        empty = [n for n, ln in bodies if ln < 80]
        if len(heads) < a.sections:
            bad_sections.append("章节 %d 个，少于要求的 %d 个" % (len(heads), a.sections))
        if empty:
            bad_sections.append("空节或过短（<80 字）：" + "、".join(empty))
    print("清单 %d 项，覆盖 %d 项（%.1f%%），缺 %d 项"
          % (len(items), len(items) - len(miss),
             100.0 * (len(items) - len(miss)) / len(items) if items else 0.0, len(miss)))
    if miss:
        print("缺项按类：", kinds)
        for it in miss[:20]:
            print("  MISS %s %s %s | %s" % (it["id"], it["kind"], it["src"], it["value"][:60]))
    for b in bad_sections:
        print("SECT " + b)
    param_bad = []
    if a.check_params and a.params:
        pp = Path(a.params)
        if pp.exists():
            for i, line in enumerate(pp.read_text(encoding="utf-8").splitlines()[1:], 2):
                cells = line.split("\t")
                if len(cells) < 8:
                    param_bad.append("第 %d 行只有 %d 列（要 8 列）" % (i, len(cells)))
                    continue
                kind, deriv, src = cells[6].strip(), cells[7].strip(), cells[4]
                if kind == "推导":
                    if not deriv:
                        param_bad.append("第 %d 行标了推导但「推导」列空" % i)
                    if len(re.findall(r"[\w.\-/]+:\d+", src)) < 2:
                        param_bad.append("第 %d 行推导只给了 %d 个来源行（要 ≥2）"
                                         % (i, len(re.findall(r"[\w.\-/]+:\d+", src))))
                elif kind not in ("条件", "结果"):
                    param_bad.append("第 %d 行类型是「%s」，只许 条件/结果/推导" % (i, kind))
    for b in param_bad:
        print("PARAM " + b)
    return 0 if (not miss and not bad_sections and not param_bad) else 1


if __name__ == "__main__":
    sys.exit(main())
