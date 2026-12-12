#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inventory.py — 把材料摊成「事实清单」，不分类、不判断。

只做三件客观事：
  1. 键值行：`key: value` / `key=value` / TSV 两列，记 key 与 value；
  2. 数值：任何数字带上下文（前后各 20 字符），记数值与它所在的短句；
  3. 步骤：行首编号或「第 N 步」，记整行。

每条都带 `文件:行号`。同一数值在同一行出现多次只登记一次。
这不是结论，是索引：哪些算事实、怎么组织，由写的人判。

用法：python inventory.py --input <材料目录> --out work/inventory.tsv
"""
import argparse
import json
import re
import sys
from pathlib import Path

TEXT_EXT = {".md", ".txt", ".yaml", ".yml", ".json", ".ini", ".cfg", ".conf", ".tsv", ".csv", ".log"}
KV = re.compile(r"^\s*([A-Za-z_][\w.\-]{0,40})\s*[:=]\s*(.+?)\s*$")
KV_ANY = re.compile(r"\b([A-Za-z_][A-Za-z0-9_.\-]{0,40})=([^\s,;]+)")
KV_TSV = re.compile(r"^\s*([A-Za-z_][\w.\- ]{0,40})\t+(.+?)\s*$")
STEP = re.compile(r"^\s*(?:(\d{1,2})[.、)]|第\s*[一二三四五六七八九十\d]+\s*步)")
NUM = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[%‰]?")
TIME = re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")


def read_files(root: Path) -> list[dict]:
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in TEXT_EXT:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        out.append({"rel": p.relative_to(root).as_posix(), "lines": text.splitlines()})
    return out


def build(files: list[dict]) -> list[dict]:
    items = []
    seen = set()
    for f in files:
        for i, line in enumerate(f["lines"], 1):
            src = "%s:%d" % (f["rel"], i)
            raw = line.strip()
            if not raw:
                continue
            m = KV.match(raw) or KV_TSV.match(raw)
            for mm in KV_ANY.finditer(raw):
                key, val = mm.group(1), mm.group(2)
                k = ("kv", key.lower(), src)
                if k not in seen:
                    seen.add(k)
                    items.append({"kind": "键值", "key": key, "value": val[:120], "src": src,
                                  "ctx": raw[:160]})
            if m:
                key, val = m.group(1).strip(), m.group(2).strip()
                if val and len(key) <= 40:
                    k = ("kv", key.lower(), src)
                    if k not in seen:
                        seen.add(k)
                        items.append({"kind": "键值", "key": key, "value": val[:120], "src": src,
                                      "ctx": raw[:160]})
            if STEP.match(raw):
                k = ("step", src)
                if k not in seen:
                    seen.add(k)
                    items.append({"kind": "步骤", "key": "", "value": raw[:120], "src": src,
                                  "ctx": raw[:160]})
            if m:
                continue
            masked = re.sub(r"\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?", " ", raw)
            for mm in NUM.finditer(masked):
                val = mm.group(0).strip()
                if not re.search(r"\d", val):
                    continue
                k = ("num", val, src)
                if k in seen:
                    continue
                seen.add(k)
                lo, hi = max(0, mm.start() - 20), min(len(masked), mm.end() + 20)
                items.append({"kind": "数值", "key": "", "value": val, "src": src,
                              "ctx": masked[lo:hi]})
    return items


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="work/inventory.tsv")
    a = ap.parse_args(argv)
    root = Path(a.input)
    items = build(read_files(root))
    dst = Path(a.out)
    dst.parent.mkdir(parents=True, exist_ok=True)
    rows = ["id\t类别\t键\t取值\t来源\t上下文"]
    for n, it in enumerate(items, 1):
        rows.append("\t".join(["I%03d" % n, it["kind"], it["key"].replace("\t", " "),
                               it["value"].replace("\t", " "), it["src"],
                               it["ctx"].replace("\t", " ")]))
    dst.write_text("\n".join(rows) + "\n", encoding="utf-8")
    kinds: dict[str, int] = {}
    for it in items:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    print(json.dumps({"items": len(items), "by_kind": kinds, "out": str(dst)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
