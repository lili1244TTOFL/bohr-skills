#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/run_cases.py — v5 两段式回归（材料 / 模型产物 / 复核三块）。

对 tests/cases/<名>/ 每个案子：
  1. 把 *.tex.txt / *.bib.txt 还原成 *.tex / *.bib（包内只许五种扩展名，故源码存为 .txt）；
  2. 跑 --stage evidence，比对主文件、初检条数与码集合；
  3. 有 fixture_findings.md 时，把它与 fixture_review.md 当模型产物放进 work/，
     把 fixed/ 或 fixture_fixed.tex.txt 当改后稿，跑 --stage finalize，比对
     status / findings / extra / unmentioned / unlanded / residue_error / mismatch / fixed 是否产出；
     没有夹具的案子（如 no_model）直接跑 finalize，验 blocked 且不出成品。

用法：
  python tests/run_cases.py            # 跑全部（不编译）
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
        scan = json.loads((work / "scan.json").read_text(encoding="utf-8"))
        codes = sorted({p.get("code") for p in scan.get("problems") or []})
        proj = json.loads((work / "project.json").read_text(encoding="utf-8"))
        if exp.get("main"):
            check(proj.get("main") == exp["main"],
                  f"主文件识别 {proj.get('main')} != {exp['main']}", fails)
        if exp.get("scan_defects") is not None:
            check(scan.get("n_problems") == exp["scan_defects"],
                  f"初检条数 {scan.get('n_problems')} != {exp['scan_defects']}", fails)
        if exp.get("scan_codes"):
            missing = [c for c in exp["scan_codes"] if c not in codes]
            check(not missing, f"缺期望码 {missing}（实得 {codes}）", fails)

        fin = exp.get("finalize")
        findings_fix = case_dir / "fixture_findings.md"
        review_fix = case_dir / "fixture_review.md"
        if fin:
            main_rel = proj.get("main") or "paper.tex"
            has_model = findings_fix.is_file() and review_fix.is_file()
            if has_model:
                apply_fixture(case_dir, work / "seed", main_rel)
                shutil.copyfile(findings_fix, work / "findings.md")
                shutil.copyfile(review_fix, work / "review.md")
            fin_args = ["--stage", "finalize", "--input", str(inp),
                        "--work", str(work), "--out", str(out)]
            if not a.compile:
                fin_args.append("--no-compile")
            rc2, so2 = run_stage(fin_args)
            check(rc2 == 0, f"finalize 退出码 {rc2}", fails)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            chk = res.get("复核") or {}
            if "status" in fin:
                check(res.get("status") == fin["status"],
                      f"status {res.get('status')} != {fin['status']}", fails)
            if "fixed_exists" in fin:
                got = (out / "fixed.tex").is_file()
                check(got == fin["fixed_exists"],
                      f"fixed.tex 存在={got} != {fin['fixed_exists']}", fails)
            if "findings" in fin:
                check(chk.get("模型发现") == fin["findings"],
                      f"findings {chk.get('模型发现')} != {fin['findings']}", fails)
            if "extra" in fin:
                check(len(chk.get("模型额外发现") or []) == fin["extra"],
                      f"额外发现 {len(chk.get('模型额外发现') or [])} != {fin['extra']}", fails)
            if "unmentioned" in fin:
                check(len(chk.get("脚本初检未提及") or []) == fin["unmentioned"],
                      f"初检未提及 {len(chk.get('脚本初检未提及') or [])} != {fin['unmentioned']}",
                      fails)
            if "unmentioned_error" in fin:
                check(chk.get("脚本初检未提及_error") == fin["unmentioned_error"],
                      f"初检未提及 error {chk.get('脚本初检未提及_error')} != "
                      f"{fin['unmentioned_error']}", fails)
            if "unlanded" in fin:
                check(len(chk.get("已改未落地") or []) == fin["unlanded"],
                      f"已改未落地 {len(chk.get('已改未落地') or [])} != {fin['unlanded']}", fails)
            if "residue_error" in fin:
                got = (chk.get("复检残留") or {}).get("error")
                check(got == fin["residue_error"],
                      f"error 残留 {got} != {fin['residue_error']}", fails)
            if "mismatch" in fin:
                check(chk.get("与模型状态不符") == fin["mismatch"],
                      f"与模型状态不符 {chk.get('与模型状态不符')} != {fin['mismatch']}", fails)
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
