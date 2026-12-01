#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""两段式回归：evidence →（夹具模拟 DS 改稿）→ finalize，逐案断言。

用法（在包根）：
    python tests/run_cases.py            # 四个案子
    python tests/run_cases.py --keep     # 保留临时目录

四个案子：
  no_model       只跑 evidence，不改 manuscript → finalize 应报 awaiting_model_output，且不产 docx
  success        manuscript 加 [1][2]、references/evidence/review 齐全 → status=success，未过项空
  overclaim      same，但 review 写 success 而 references 少一条 → mismatch=true 且 status 不被改
  original_changed  改原文措辞再加 [1] → 报「原文被改过」，按 review 的 partial 记

退出码 0 = 全过。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
PY = sys.executable


def run(argv: list[str]) -> tuple[int, dict]:
    proc = subprocess.run([PY, "-B", str(PKG / "run.py"), *argv], cwd=str(PKG),
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        payload = json.loads((proc.stdout or "").strip().splitlines()[-1])
    except Exception:
        payload = {"raw": (proc.stdout or "").strip()[-500:], "stderr": (proc.stderr or "").strip()[-300:]}
    return proc.returncode, payload


def load_lib(work: Path) -> list[dict]:
    p = work / "library_merged.json"
    if not p.is_file():
        p = work / "library.json"
    return (json.loads(p.read_text(encoding="utf-8-sig")) or {}).get("entries") or []


def render_entry(e: dict) -> str:
    au = ", ".join((a or "").rstrip(" .") for a in (e.get("authors") or [])) or "佚名"
    tag = {"J": "[J]", "M": "[M]", "C": "[C]", "D": "[D]"}.get(e.get("type") or "J", "[J]")
    s = f"{au}. {e.get('title') or ''}{tag}. {e.get('container') or ''}, {e.get('year') or ''}"
    if e.get("volume"):
        s += f", {e['volume']}" + (f"({e['issue']})" if e.get("issue") else "")
    if e.get("pages"):
        s += f": {e['pages']}"
    s += "."
    if e.get("doi"):
        s += f" DOI:{e['doi']}."
    return s


def first_body_paras(text: str, n: int = 2) -> list[str]:
    out = []
    for ln in text.splitlines():
        if not ln.startswith("[P"):
            continue
        body = ln.split("] ", 1)[-1]
        if len(body) >= 30:
            out.append(ln)
        if len(out) >= n:
            break
    return out


def add_marker(line: str, marker: str) -> str:
    """在段落第一个句末标点前插标记。"""
    m = re.search(r"[。.！？!?]", line)
    if not m:
        return line + marker
    i = m.start()
    return line[:i] + marker + line[i:]


def write_files(work: Path, entries: list[dict], refs_n: int, ev_n: int, status: str,
                reason: str = "回归夹具", snippets: list[str] | None = None) -> None:
    lines = [f"[{i}] {render_entry(e)}" for i, e in enumerate(entries[:refs_n], 1)]
    (work / "references.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    snips = list(snippets or [])
    ev = ["| 句子片段（20 字内，逐字） | 编号 | 依据（库里的 key、题名、DOI、命中词） |", "|-|-|-|"]
    for i in range(1, ev_n + 1):
        frag = snips[i - 1] if i - 1 < len(snips) else f"夹具句子 {i}"
        ev.append(f"| {frag} | [{i}] | 夹具依据 |")
    (work / "evidence.md").write_text("\n".join(ev) + "\n", encoding="utf-8", newline="\n")
    rest = [str(e.get("id") or "") for e in entries[refs_n:]]
    explain = ("库内未进文献表的条目：" + ", ".join(rest) + "（夹具：本夹具只让这两条进表，其余不引）") if rest else "库内条目全部进表"
    (work / "review.md").write_text(
        f"## 自报状态\n状态：{status}\n理由：{reason}\n\n"
        "## 表外情形\n| 位置 | 情形 | 我怎么判的 | 依据 |\n|-|-|-|-|\n| — | — | — | 夹具 |\n\n"
        "## 交作者项\n| 位置 | 缺什么 | 为什么不能替你补 |\n|-|-|-|\n"
        f"| 全库 | {explain} | 夹具口径 |\n",
        encoding="utf-8", newline="\n")


def run_case(name: str, keep: bool) -> list[str]:
    fails: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS  " if cond else "FAIL  ") + f"[{name}] " + msg)
        if not cond:
            fails.append(f"[{name}] {msg}")

    tmp = Path(tempfile.mkdtemp(prefix=f"cite-{name}-", dir=None))
    work, out = tmp / "work", tmp / "out"
    rc, ev = run(["--stage", "evidence", "--input", str(PKG / "examples"),
                  "--work", str(work), "--out", str(out)])
    check(rc == 0, f"evidence 退出码 {rc}")
    check((work / "manuscript.md").is_file(), "manuscript.md 生成")
    entries = load_lib(work)
    check(len(entries) >= 2, f"文献库条目 {len(entries)} >= 2")
    ms = work / "manuscript.md"
    text = ms.read_text(encoding="utf-8")

    if name != "no_model":
        # 夹具把原稿自带的 [n] 全去掉，再自己插 [1][2]：这样引用的编号只有这两条
        base_text = re.sub(r"\[\d+(?:\s*[–—\-,，]\s*\d+)*\]", "", text)
        paras = first_body_paras(base_text, 2)
        check(len(paras) == 2, "找到两段正文")
        if len(paras) == 2:
            new0 = add_marker(paras[0], "[1]")
            if name == "original_changed":
                new0 = new0.replace("的", "之", 1)
            edited = base_text.replace(paras[0], new0, 1)
            edited = edited.replace(paras[1], add_marker(paras[1], "[2]"), 1)
            ms.write_text(edited, encoding="utf-8", newline="\n")
            snips = []
            for ln in (new0, add_marker(paras[1], "[2]")):
                body = re.sub(r"^\[P\d{3,4}\]\s?", "", ln)
                body = re.sub(r"\[\d[\d,，\-–—]*\]", "", body)
                snips.append(body[:15])
        else:
            snips = []
        if name == "success":
            write_files(work, entries, refs_n=2, ev_n=2, status="success", snippets=snips)
        elif name == "overclaim":
            write_files(work, entries, refs_n=1, ev_n=2, status="success", snippets=snips)
        elif name == "original_changed":
            write_files(work, entries, refs_n=1, ev_n=1, status="partial",
                        snippets=snips[:1])

    rc2, fin = run(["--stage", "finalize", "--input", str(PKG / "examples"),
                    "--work", str(work), "--out", str(out)])
    rj = out / "result.json"
    check(rj.is_file(), "result.json 生成")
    r = json.loads(rj.read_text(encoding="utf-8")) if rj.is_file() else {}
    probs = (r.get("体检") or {}).get("未过项") or []
    cited = out / f"{(PKG / 'examples' / 'sample').stem}_cited.docx"

    if name == "no_model":
        check(r.get("status") == "awaiting_model_output", f"status={r.get('status')} 应为 awaiting_model_output")
        check(not cited.exists(), "没有模型产物时不产 *_cited.docx")
    elif name == "success":
        check(r.get("status") == "success", f"status={r.get('status')} 应为 success")
        check(probs == [], f"未过项应为空，实得 {probs}")
        check(bool(list(out.glob("*_cited.docx"))), "产出了 *_cited.docx")
        checks = (r.get("体检") or {}).get("检查") or {}
        check(checks.get("编号连续") is True and checks.get("首现递增") is True, "编号连续且首现递增")
        check((r.get("体检") or {}).get("与模型状态不符") is False, "与模型状态相符")
    elif name == "overclaim":
        check((r.get("体检") or {}).get("与模型状态不符") is True, "虚报被检出（与模型状态不符=true）")
        check(r.get("status") == "success", f"status 仍应是模型写的 success，实得 {r.get('status')}")
        check(any("文献表没有" in p for p in probs), f"应报缺条目，实得 {probs}")
    elif name == "original_changed":
        check(r.get("status") == "partial", f"status={r.get('status')} 应为 partial")
        check(any("原文被改过" in p for p in probs), f"应报原文被改过，实得 {probs}")

    if not keep:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"  临时目录：{tmp}")
    return fails


def _make_input(tmp: Path, english: bool, with_lib: bool) -> Path:
    """造一个最小输入目录：md 稿 → docx（用包内 examples/make_docx.py），可选 .bib 库。"""
    d = tmp / "in"
    (d / "lib").mkdir(parents=True, exist_ok=True)
    if english:
        md = d / "paper.md"
        md.write_text(
            "# Sleep restriction and working memory\n\n"
            "## Abstract\n\nWe tested 24 adults. Sleep restriction impaired accuracy.\n\n"
            "## Introduction\n\nPrior work shows that sleep restriction impairs vigilance "
            "and working memory.\n\nMost studies used cross-sectional designs.\n",
            encoding="utf-8")
    else:
        md = d / "paper.md"
        md.write_text(
            "# 睡眠限制与工作记忆\n\n## 摘要\n\n本研究考察睡眠限制对工作记忆的影响。\n\n"
            "## 引言\n\n已有研究表明，睡眠限制会损害警觉性与工作记忆。\n\n"
            "多数研究采用横断面设计，难以排除个体差异。\n",
            encoding="utf-8")
    subprocess.run([PY, "-B", str(PKG / "examples" / "make_docx.py"), str(md), str(d / "manuscript.docx")],
                   cwd=str(PKG), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if with_lib:
        (d / "lib" / "refs.bib").write_text(
            "@article{smith2020,\n"
            "  author = {Smith, John and Brown, Lisa},\n"
            "  title = {Sleep restriction and vigilance},\n"
            "  journal = {Sleep},\n  year = {2020},\n  volume = {43},\n  number = {2},\n"
            "  pages = {1-10},\n  doi = {10.1093/sleep/zsaa001}\n}\n",
            encoding="utf-8")
    return d


def run_stability_case(name: str, keep: bool) -> list[str]:
    """english：英文稿 + 英文 bib；no_lib：只有 docx、没有文献库。"""
    fails: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS  " if cond else "FAIL  ") + f"[{name}] " + msg)
        if not cond:
            fails.append(f"[{name}] {msg}")

    tmp = Path(tempfile.mkdtemp(prefix=f"cite-{name}-"))
    indir = _make_input(tmp, english=(name == "english"), with_lib=(name == "english"))
    work, out = tmp / "work", tmp / "out"
    rc, ev = run(["--stage", "evidence", "--input", str(indir), "--work", str(work), "--out", str(out)])
    check(rc == 0, f"evidence 退出码 {rc}")
    ms = work / "manuscript.md"
    check(ms.is_file(), "manuscript.md 生成")
    entries = load_lib(work) if (work / "library_merged.json").is_file() or (work / "library.json").is_file() else []

    if name == "no_lib":
        check(len(entries) == 0, f"没有文献库时条目应为 0，实得 {len(entries)}")
        gaps = " ".join(ev.get("gaps") or [])
        check("没有文献库" in gaps or "既没有文献库" in gaps, f"gaps 应说明缺库，实得 {gaps[:80]}")
        rc2, fin = run(["--stage", "finalize", "--input", str(indir), "--work", str(work), "--out", str(out)])
        rj = out / "result.json"
        r = json.loads(rj.read_text(encoding="utf-8")) if rj.is_file() else {}
        check(r.get("status") == "awaiting_model_output", f"未改稿时 finalize 应 awaiting，实得 {r.get('status')}")
    else:
        check(len(entries) >= 1, f"英文 bib 条目 {len(entries)} >= 1")
        text = ms.read_text(encoding="utf-8")
        base_text = re.sub(r"\[\d+(?:\s*[–—\-,，]\s*\d+)*\]", "", text)
        paras = first_body_paras(base_text, 1)
        check(bool(paras), "英文稿找到正文段")
        if paras:
            newp = add_marker(paras[0], "[1]")
            ms.write_text(base_text.replace(paras[0], newp, 1), encoding="utf-8", newline="\n")
            body = re.sub(r"^\[P\d{3,4}\]\s?", "", newp)
            snippet = re.sub(r"\[\d[\d,，\-–—]*\]", "", body)[:15]
            write_files(work, entries, refs_n=1, ev_n=1, status="success", snippets=[snippet])
            rc2, fin = run(["--stage", "finalize", "--input", str(indir),
                            "--work", str(work), "--out", str(out)])
            rj = out / "result.json"
            r = json.loads(rj.read_text(encoding="utf-8")) if rj.is_file() else {}
            check(r.get("status") == "success", f"status={r.get('status')} 应为 success")
            check(not ((r.get("体检") or {}).get("未过项") or []),
                  f"未过项应为空，实得 {(r.get('体检') or {}).get('未过项')}")
            check((r.get("版本与边界") or {}).get("预览", {}).get("ok") in (True, None),
                  "预览步骤有结果（渲染器可用时出 PDF）")

    if not keep:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"  临时目录：{tmp}")
    return fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    fails: list[str] = []
    for name in ("no_model", "success", "overclaim", "original_changed"):
        fails += run_case(name, a.keep)
    for name in ("english", "no_lib"):
        fails += run_stability_case(name, a.keep)
    print(f"\n合计失败断言：{len(fails)}")
    for f in fails:
        print("  - " + f)
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
