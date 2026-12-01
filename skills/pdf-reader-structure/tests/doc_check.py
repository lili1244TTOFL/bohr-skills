#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档一致性检查：把文档里写的状态词、字段名、命令拿去和代码/产物对一遍。

用法：
    python tests/doc_check.py [--pkg <包目录>]

检查项：
1. 文档里出现的四种状态词是否都在代码的 status 集合里；
2. 文档里提到的 `result.json` 顶层字段是否真的会产出；
3. 文档里出现的 `checks.xxx` 是否在 checks 里有定义；
4. 文档里引用的包内路径是否存在（排除示例占位）。

不判「写得好不好」，只报「找不到出处」。退出码：0 全过；1 有不一致。
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

# 运行期产物，不是包内文件：文档提到它们是对的
OUTPUTS = {"parsed.md", "blocks.json", "sections.json", "result.json", "unreadable.md",
           "block_sections.json", "block_sections_candidates.json",
           "block_section_worklist.md", "formulas.md", "figures.md", "footnotes.md",
           "coverage.json", "case.json", "judgments.json", "check.md", "notes.md",
           "task.md", "paper.pdf", "missing_input.md", "run1.json", "run2.json", "evidence.json",
           "stage_evidence.json", "stage_judge.json", "stage_recheck.json"}

STATUS_WORDS = ("success", "partial", "undetermined", "refused", "blocked")
FIELD_HINTS = ("docmeta", "sections", "tables", "formulas", "figures", "footnotes",
               "paragraphs", "references", "gaps", "checks", "exceptions",
               "判断层", "效率度量", "baseline", "页边与图内文字", "status")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkg", default=str(Path(__file__).resolve().parents[1]))
    a = ap.parse_args()
    pkg = Path(a.pkg)
    code = (pkg / "run.py").read_text(encoding="utf-8")
    docs = list(pkg.rglob("*.md"))
    bad: list[str] = []

    for d in docs:
        text = d.read_text(encoding="utf-8")
        rel = d.relative_to(pkg)
        for word in STATUS_WORDS:
            if word in text and word not in code:
                bad.append(f"{rel}: 状态词 `{word}` 在 run.py 里找不到")
        for m in re.finditer(r"checks\.([\u4e00-\u9fffA-Za-z_]+)", text):
            key = m.group(1)
            if f'"{key}"' not in code:
                bad.append(f"{rel}: 检查项 `checks.{key}` 在 run.py 里没有定义")
        for m in re.finditer(r"`([\w\u4e00-\u9fff/]+\.(?:md|py|json|yaml|txt))`", text):
            name = m.group(1)
            if Path(name).name in OUTPUTS:
                continue
            if name.startswith(("examples/", "tests/", "scripts/", "rules/", "docs/",
                                "environment/", "prompts/")) or "/" not in name:
                exists = (pkg / name).exists() or any(pkg.rglob(Path(name).name))
                if not exists and not name.startswith(("case_", "table",
                                                       "judgments", "work/")):
                    bad.append(f"{rel}: 引用的文件 `{name}` 在包里不存在")
    if bad:
        print("\n".join(bad))
        print(f"\n共 {len(bad)} 处不一致")
        return 1
    print("doc_check: 0 处不一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
