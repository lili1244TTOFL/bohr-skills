#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/run_cases.py — 两段式回归。

对 tests/cases/<名>/ 每个案子：
  1. 把 *.tex.txt / *.bib.txt 还原成 *.tex / *.bib（包内只许五种扩展名，故源码存为 .txt）；
  2. 跑 --stage evidence，比对主文件与缺陷码；
  3. 若案子带 fixture_fixed.tex.txt 与 fixture_review.md，就当模型产物放进 work/seed，
     跑 --stage finalize --no-compile，比对 status / 未处置 / error 残留 / 与模型状态不符。

用法：
  python tests/run_cases.py            # 跑全部
  python tests/run_cases.py --keep     # 保留临时目录
  python tests/run_cases.py --compile  # finalize 段真编译（本机要有 TeX）
"""
from __future__ import annotations

import sys as _sys

_sys.dont_write_bytecode = True

import argparse
import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(PKG))

import run as runmod  # noqa: E402


def materialize(case_dir: Path, dst: Path) -> list[str]:
    wrote: list[str] = []
    for p in sorted(case_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(case_dir).as_posix()
        if rel.startswith("fixed/") or "fixture_" in rel:
            continue
        target = dst / rel
        if rel.endswith(".tex.txt") or rel.endswith(".bib.txt"):
            target = dst / rel[:-4]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, target)
        wrote.append(target.relative_to(dst).as_posix())
    return wrote


def apply_fixture(case_dir: Path, seed: Path, main_rel: str) -> bool:
    """把 fixed/ 下的 *.tex.txt 与 fixture_fixed.tex.txt 放进 work/seed。有夹具返回 True。"""
    used = False
    one = case_dir / "fixture_fixed.tex.txt"
    if one.is_file():
        (seed / main_rel).parent.mkdir(parents=True, exist_ok=True)
        (seed / main_rel).write_text(one.read_text(encoding="utf-8-sig"), encoding="utf-8")
        used = True
    tree = case_dir / "fixed"
    if tree.is_dir():
        for p in sorted(tree.rglob("*.tex.txt")):
            rel = p.relative_to(tree).as_posix()[:-4]
            q = seed / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text(p.read_text(encoding="utf-8-sig"), encoding="utf-8")
            used = True
    return used


def run_stage(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = runmod.main(argv)
    return rc, buf.getvalue().strip()


def check(cond: bool, msg: str, fails: list[str]) -> None:
    if not cond:
        fails.append(msg)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--compile", action="store_true")
    a = ap.parse_args(argv)
    cases_root = HERE / "cases"
    if not cases_root.is_dir():
        print("找不到 tests/cases/")
        return 2
    total_fail = 0
    for case_dir in sorted(p for p in cases_root.iterdir() if p.is_dir()):
        spec = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        exp = spec.get("expect") or {}
        tmp = Path(tempfile.mkdtemp(prefix=f"w13-{case_dir.name}-"))
        inp, work, out = tmp / "in", tmp / "work", tmp / "out"
        inp.mkdir()
        materialize(case_dir, inp)
        fails: list[str] = []
        rc, so = run_stage(["--stage", "evidence", "--input", str(inp),
                            "--work", str(work), "--out", str(out), "--no-compile"])
        check(rc == 0, f"evidence 退出码 {rc}", fails)
        defects = json.loads((work / "defects.json").read_text(encoding="utf-8"))
        codes = sorted({p.get("code") for p in defects.get("problems") or []})
        if exp.get("main"):
            check(defects.get("case_id") is not None, "defects.json 缺 case_id", fails)
        proj = json.loads((work / "project.json").read_text(encoding="utf-8"))
        if exp.get("main"):
            check(proj.get("main") == exp["main"],
                  f"主文件识别 {proj.get('main')} != {exp['main']}", fails)
        if exp.get("defects") is not None:
            check(defects.get("n_problems") == exp["defects"],
                  f"缺陷数 {defects.get('n_problems')} != {exp['defects']}", fails)
        if exp.get("defect_codes"):
            missing = [c for c in exp["defect_codes"] if c not in codes]
            check(not missing, f"缺期望码 {missing}（实得 {codes}）", fails)
        fin_expected = exp.get("finalize")
        review = case_dir / "fixture_review.md"
        if fin_expected and review.is_file():
            main_rel = proj.get("main") or "paper.tex"
            if not apply_fixture(case_dir, work / "seed", main_rel):
                pass
            shutil.copyfile(review, work / "review.md")
            fin_args = ["--stage", "finalize", "--input", str(inp),
                        "--work", str(work), "--out", str(out)]
            if not a.compile:
                fin_args.append("--no-compile")
            rc2, so2 = run_stage(fin_args)
            check(rc2 == 0, f"finalize 退出码 {rc2}", fails)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            chk = res.get("体检") or {}
            if "status" in fin_expected:
                check(res.get("status") == fin_expected["status"],
                      f"status {res.get('status')} != {fin_expected['status']}", fails)
            if "uncovered" in fin_expected:
                check(chk.get("未处置") == fin_expected["uncovered"],
                      f"未处置 {chk.get('未处置')} != {fin_expected['uncovered']}", fails)
            if "residue_error" in fin_expected:
                got = (chk.get("修复稿残留") or {}).get("error")
                check(got == fin_expected["residue_error"],
                      f"error 残留 {got} != {fin_expected['residue_error']}", fails)
            if "mismatch" in fin_expected:
                check(chk.get("与模型状态不符") == fin_expected["mismatch"],
                      f"与模型状态不符 {chk.get('与模型状态不符')} != {fin_expected['mismatch']}",
                      fails)
            print(f"[{case_dir.name}] finalize: {so2[:200]}")
        status = "PASS" if not fails else "FAIL"
        print(f"[{case_dir.name}] evidence: {so[:200]}")
        print(f"[{case_dir.name}] {status}" + ("" if not fails else " -> " + "; ".join(fails)))
        total_fail += len(fails)
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print(f"  临时目录保留：{tmp}")
    print(f"合计失败断言：{total_fail}")
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
