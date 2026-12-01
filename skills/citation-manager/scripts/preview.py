#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preview.py — 把成品 docx 渲染成 PDF/PNG 预览；渲染不了就如实报 unavailable。

顺序：LibreOffice(soffice) → Windows Word COM → 都没有就 unavailable。
PNG 只在有 pdftoppm/pdftocairo 时出，Pure PDF 也够评审翻一页。
只写 out/preview/，不改 docx。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PS = r"""
param([string]$in,[string]$out)
$ErrorActionPreference = "Stop"
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0
try {
  $d = $w.Documents.Open($in, $false, $true)
  $d.SaveAs([ref]$out, [ref]17)
  $d.Close($false)
} finally {
  $w.Quit()
}
Write-Output "OK"
"""


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


def _run(cmd: list[str], timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()[-400:]
    except Exception as e:
        return 127, f"{type(e).__name__}: {e}"


def render(docx: Path, outdir: Path, timeout: int = 120) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    stem = docx.stem
    pdf = outdir / f"{stem}.pdf"

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        rc, msg = _run([soffice, "--headless", "--convert-to", "pdf",
                        "--outdir", str(outdir), str(docx)], timeout)
        if pdf.is_file():
            return _finish(pdf, outdir, stem, "libreoffice", rc, msg)
        pad = f"LibreOffice rc={rc} {msg[:120]}"

    if os.name == "nt":
        pwsh = shutil.which("powershell") or shutil.which("pwsh")
        if pwsh:
            with tempfile.TemporaryDirectory() as td:
                script = Path(td) / "word2pdf.ps1"
                script.write_text(PS, encoding="utf-8")
                rc, msg = _run([pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-File", str(script), "-in", str(docx), "-out", str(pdf)], timeout)
            if pdf.is_file():
                return _finish(pdf, outdir, stem, "word-com", rc, msg)
            pad = f"Word COM rc={rc} {msg[:120]}"

    return {"ok": False, "status": "unavailable", "docx": str(docx),
            "reason": "本机没有 LibreOffice/Word，无法渲染 docx 预览；评审可用 Word 打开 docx 查看",
            "detail": locals().get("pad", "")}


def _finish(pdf: Path, outdir: Path, stem: str, method: str, rc: int, msg: str) -> dict:
    pngs: list[str] = []
    for tool, args in (("pdftoppm", ["-r", "110", "-png", str(pdf), str(outdir / f"{stem}-page")]),
                       ("pdftocairo", ["-png", "-r", "110", str(pdf), str(outdir / f"{stem}-page")])):
        exe = shutil.which(tool)
        if exe:
            _run([exe, *args], 120)
            pngs = sorted(str(p) for p in outdir.glob(f"{stem}-page*.png"))
            break
    return {"ok": True, "status": "full",
            "method": method, "pdf": str(pdf), "png": pngs,
            "bytes": pdf.stat().st_size, "rc": rc, "detail": msg[:200],
            "note": "" if pngs else "PDF 预览已生成；PNG 只在有 pdftoppm/pdftocairo 时出"}


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="docx → PDF/PNG 预览")
    ap.add_argument("--docx", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--timeout", type=int, default=120)
    a = ap.parse_args(argv)
    res = render(Path(a.docx), Path(a.outdir), a.timeout)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
