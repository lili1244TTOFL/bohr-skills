#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recheck.py — 结构语义层的复核检查（S01–S05）。

这一层只报「源码里查到了什么」，不判断该不该修、怎么修：
它补的是 texcheck（T 码）看不到、但编译或题面会卡住的事实。

  S01  用了 \\includegraphics 但工程里没有加载提供该命令的宏包（graphicx / graphics）
  S02  工程里有 \\cite 但没有文献表挂接（\\bibliography / \\addbibresource /
       \\begin{thebibliography} / \\printbibliography）
  S03  \\input / \\include 的目标文件不存在
  S04  fig: / tab: 前缀的 label 不在 figure / table 环境里（label 会算到所在章节）
  S05  任一 \\documentclass 文件里 \\title 存在但 \\maketitle 缺失（不只主文件）

用法（单独跑）：
  python scripts/recheck.py --input <工程目录> [--main main.tex] --out out.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from texcheck import mask, line_of  # 同一套注释/verbatim 屏蔽与行号口径
except Exception:  # 单独拷出去跑时退化为不做屏蔽
    def mask(t: str) -> str:
        return t

    def line_of(t: str, pos: int) -> int:
        return t.count("\n", 0, pos) + 1

CODES: dict[str, tuple[str, str]] = {
    "S01": ("\\includegraphics 用了但没加载图形宏包", "error"),
    "S02": ("有 \\cite 但没有文献表挂接", "error"),
    "S03": ("\\input / \\include 的目标文件不存在", "error"),
    "S04": ("fig:/tab: label 不在浮动体里", "warn"),
    "S05": ("\\title 存在但 \\maketitle 缺失（按每个 documentclass 文件）", "warn"),
}

INCLUDE_RE = re.compile(r"\\(?:input|include)\s*\{([^}]*)\}")
CITE_RE = re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^}]*\}")
BIB_HOOK_RES = (
    re.compile(r"\\bibliography\s*(?:\[[^\]]*\])?\s*\{"),
    re.compile(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{"),
    re.compile(r"\\begin\s*\{thebibliography\}", re.S),
    re.compile(r"\\printbibliography"),
)
GRAPHIC_RE = re.compile(r"\\includegraphics\*?(?:\[[^\]]*\])?\{")
USEPKG_RE = re.compile(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
DOCUMENTCLASS_RE = re.compile(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
TITLE_RE = re.compile(r"\\title\s*(?:\[[^\]]*\])?\s*\{")
MAKETITLE_RE = re.compile(r"\\maketitle\b")
FLOAT_ENVS = ("figure", "figure*", "table", "table*")
GRAPHIC_PROVIDERS = ("graphicx", "graphics", "graphicx-psmin", "graphicxbox")
FLOAT_IMPLICIT_GRAPHIC = ("beamer", "standalone")


def _resolve(root: Path, base: Path, name: str) -> Path | None:
    """按 LaTeX 的查找顺序找 \\input 目标：先相对当前文件目录，再相对工程根。"""
    name = name.strip()
    if not name or "\\" in name or "#" in name:
        return None
    p = Path(name)
    cands = [p] if p.is_absolute() else [base / name, root / name]
    for c in cands:
        for cand in (c, c.with_suffix(".tex")):
            if cand.is_file():
                return cand
    return None


def check(files: list[tuple[str, str]], root: Path | str = ".",
          main: str | None = None) -> list[dict]:
    """返回 S01–S05 的问题列表，形状与 texcheck 的 problems 一致。

    files = [(相对路径, 文本)]；root 用于解析 \\input 与图片的相对路径。
    """
    root = Path(root)
    masked = {rel: mask(txt) for rel, txt in files}
    problems: list[dict] = []
    if not files:
        return problems

    # 全局事实：加载了哪些宏包、有哪些文档类
    pkgs: set[str] = set()
    classes: list[str] = []
    for _rel, t in masked.items():
        for m in USEPKG_RE.finditer(t):
            pkgs |= {x.strip() for x in m.group(1).split(",") if x.strip()}
        for m in DOCUMENTCLASS_RE.finditer(t):
            classes.append(m.group(1).strip())

    # S01：有 \includegraphics 但没有图形宏包
    has_graphic = (bool(pkgs & set(GRAPHIC_PROVIDERS))
                   or bool(set(classes) & set(FLOAT_IMPLICIT_GRAPHIC)))
    if not has_graphic:
        for rel, t in masked.items():
            m = GRAPHIC_RE.search(t)
            if m:
                problems.append({"code": "S01", "severity": "error", "file": rel,
                                 "line": line_of(t, m.start()),
                                 "detail": "工程导言区没有加载 graphicx / graphics，"
                                           "也没有用自带该命令的文档类"})
                break

    # S02：有 \cite 但没有文献表挂接
    hooked = any(p.search(t) for t in masked.values() for p in BIB_HOOK_RES)
    if not hooked:
        for rel, t in masked.items():
            m = CITE_RE.search(t)
            if m:
                problems.append({"code": "S02", "severity": "error", "file": rel,
                                 "line": line_of(t, m.start()),
                                 "detail": "全文没有 \\bibliography / \\addbibresource / "
                                           "thebibliography / \\printbibliography"})
                break

    # S03：\input / \include 目标不存在
    for rel, t in masked.items():
        base = (root / rel).parent
        for m in INCLUDE_RE.finditer(t):
            arg = m.group(1)
            if _resolve(root, base, arg) is None:
                problems.append({"code": "S03", "severity": "error", "file": rel,
                                 "line": line_of(t, m.start()),
                                 "detail": f"目标不存在：{arg}（查过 {rel} 所在目录与工程根）"})

    # S04 / S05：逐文件
    for rel, t in masked.items():
        stack: list[str] = []
        for m in re.finditer(r"\\(begin|end)\{([^}]+)\}|\\(label)\s*\{([^}]*)\}", t):
            if m.group(3):  # \label
                key = (m.group(4) or "").strip()
                envs = [e for e in stack if e in FLOAT_ENVS]
                low = key.lower()
                if not envs and (low.startswith("fig:") or low.startswith("tab:")):
                    problems.append({"code": "S04", "severity": "warn", "file": rel,
                                     "line": line_of(t, m.start()),
                                     "detail": f"label {key} 不在 figure/table 环境里，"
                                               f"引用会落到它所在的章节编号"})
                continue
            env = (m.group(2) or "").strip()
            if m.group(1) == "begin":
                stack.append(env)
            else:
                for i in range(len(stack) - 1, -1, -1):
                    if stack[i] == env:
                        del stack[i:]
                        break
        dc = DOCUMENTCLASS_RE.search(t)
        if dc:
            tm = TITLE_RE.search(t)
            if tm and not MAKETITLE_RE.search(t):
                problems.append({"code": "S05", "severity": "warn", "file": rel,
                                 "line": line_of(t, tm.start()),
                                 "detail": "标题与作者不会落到版面上（本文件有 \\documentclass，"
                                           "按文件核，不只主文件）"})
    return problems


def summarize(problems: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for p in problems:
        counts[p["code"]] = counts.get(p["code"], 0) + 1
    return {"n_problems": len(problems), "counts": counts,
            "n_error": sum(1 for p in problems if p.get("severity") == "error"),
            "n_warn": sum(1 for p in problems if p.get("severity") == "warn")}


def _load(inp: Path, main: str | None) -> tuple[list, Path, str | None]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import project as pj
    info = pj.discover(inp, main)
    root = Path(info["root"])
    files = [(f["rel"], (root / f["rel"]).read_text(encoding="utf-8-sig", errors="replace"))
             for f in info.get("files") or []]
    return files, root, info.get("main")


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="结构语义层复核（S01–S05）")
    ap.add_argument("--input", required=True)
    ap.add_argument("--main", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    files, root, main = _load(Path(a.input), a.main)
    problems = check(files, root, main)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"main": main, "problems": problems, **summarize(problems)},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": True, "main": main, **summarize(problems)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
