#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最小回归：造一份 3 页合成版式，跑一遍，核对关键字段没退化。

用法：
    python tests/smoke.py [--pdf 你自己的 PDF]

不依赖外部文件：用 examples/make_hard.py 现场造样本。断言失败退出码 1。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable] + args, cwd=str(cwd),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", default=None, help="额外跑一份你自己的 PDF")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="r01-smoke-"))
    print("临时目录:", tmp)
    r = run(["examples/make_hard.py", str(tmp)], PKG)
    if r.returncode != 0:
        print("make_hard 失败:\n", r.stdout[-800:], r.stderr[-800:])
        return 1
    pdf = tmp / "paper.pdf"
    if not pdf.exists():
        cands = list(tmp.rglob("paper.pdf"))
        if not cands:
            print("没生成 paper.pdf:", list(tmp.rglob('*'))[:10])
            return 1
        pdf = cands[0]
    out = tmp / "out"
    work = tmp / "work"
    r = run(["run.py", "--pdf", str(pdf), "--work", str(work), "--out", str(out),
             "--case-id", "smoke"], PKG)
    if r.returncode != 0:
        print("run.py 失败:\n", r.stdout[-800:], r.stderr[-800:])
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    checks: list[tuple[str, bool, str]] = []
    checks.append(("status=success", res.get("status") == "success", res.get("status")))
    checks.append(("表 2 张", len(res.get("tables") or []) == 2, len(res.get("tables") or [])))
    checks.append(("公式 2 条", len(res.get("formulas") or []) == 2, len(res.get("formulas") or [])))
    checks.append(("脚注 1 条", len(res.get("footnotes") or []) == 1, len(res.get("footnotes") or [])))
    lj = res.get("判断层") or {}
    checks.append(("判断层给满映射", lj.get("filled") == lj.get("n") and lj.get("n"),
                   f"{lj.get('filled')}/{lj.get('n')} {lj.get('status')}"))
    need = ("status", "docmeta", "sections", "tables", "formulas", "figures",
            "footnotes", "paragraphs", "references", "gaps", "checks",
            "判断层", "效率度量", "baseline", "页边与图内文字")
    miss = [k for k in need if k not in res]
    checks.append(("顶层字段齐", not miss, ",".join(miss) or "ok"))
    for c in ("页眉页脚已剔除", "表格列数一致", "有正文", "文字覆盖率"):
        checks.append((f"checks.{c}", c in (res.get("checks") or {}),
                       "ok" if c in (res.get("checks") or {}) else "缺"))
    bad = [c for c in checks if not c[1]]
    for name, ok, val in checks:
        print(("PASS " if ok else "FAIL ") + name + f"  ({val})")
    if a.pdf:
        out2, work2 = tmp / "out2", tmp / "work2"
        r2 = run(["run.py", "--pdf", a.pdf, "--work", str(work2), "--out", str(out2),
                  "--case-id", "smoke2"], PKG)
        ok = r2.returncode == 0 and (out2 / "result.json").exists()
        print(("PASS " if ok else "FAIL ") + f"额外 PDF: {a.pdf}")
        if not ok:
            bad.append(name)
    print(f"\n{len(checks) - len(bad)}/{len(checks)} 通过")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
