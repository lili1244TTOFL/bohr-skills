#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""render_audit.py — 成品内部的逐项对照（只报事实，不改任何文件）。

比「都输出同一类文件」更实的三组对照：

  A 文献表 ↔ 文献库：每条渲染出来的条目能不能回溯到库里某条；年份、刊名、卷、期、页、DOI、
    出版地/出版社逐项比；缺字段与不一致分开报。
  B 正文 ↔ docx：写回后的 docx 段落（去掉上标 run）与 work/manuscript.md 去掉 [n] 后的文本逐段比；
    上标 run 的顺序与正文标记顺序逐项比。
  C 编号 ↔ 首现：文献表编号顺序与正文首次出现顺序比。

用法：
  python render_audit.py --refs out/refs_rendered.txt --lib work/library_merged.json \
      --manuscript work/manuscript.md --pids work/manuscript_pids.json \
      --docx out/x_cited.docx --out work/render_audit.json
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docx_io  # noqa: E402

MARK = re.compile(r"\[(\d+(?:\s*[–—\-,，]\s*\d+)*)\]")
DOI = re.compile(r"10\.\d{4,9}/[^\s,;，。]+")
PID = re.compile(r"^\[(P\d{3,4})\]\s?(.*)$")
CJK = re.compile(r"[\u4e00-\u9fff]")


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


def strip_marks(text: str) -> str:
    return re.sub(MARK, "", text)


def expand(spec: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"[,，]", spec):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*[–—-]\s*(\d+)", part)
        if m and int(m.group(1)) <= int(m.group(2)):
            out.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(out))


def parse_refs(path: Path) -> list[tuple[int, str]]:
    rows: list[tuple[int, str]] = []
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s*\[(\d+)\]\s*(.+)$", ln)
        if m:
            rows.append((int(m.group(1)), m.group(2).strip()))
    return rows


def norm_title(t: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (t or "").lower())[:80]


def author_segment(entry_text: str) -> str:
    """条目开头到第一个「. 」之前的作者串。"""
    m = re.match(r"^(.+?)\.\s", entry_text)
    return m.group(1) if m else ""


def match_lib(entry_text: str, lib: list[dict]) -> tuple[dict | None, str]:
    doi = DOI.search(entry_text)
    if doi:
        d = doi.group(0).rstrip(".").lower()
        for e in lib:
            if (e.get("doi") or "").strip().lower() == d:
                return e, "doi"
    nt = norm_title(entry_text)
    best, score = None, 0.0
    for e in lib:
        s = difflib.SequenceMatcher(None, nt, norm_title(e.get("title"))).ratio()
        if s > score:
            best, score = e, s
    if best is not None and score >= 0.55:
        return best, f"title:{score:.2f}"
    return None, "no-match"


def _surname(a: str) -> str:
    a = (a or "").strip().rstrip(".")
    if not a:
        return ""
    if CJK.search(a):
        return a
    if "," in a:
        return a.split(",")[0].strip()
    parts = a.split()
    while len(parts) > 1 and re.fullmatch(r"^[A-Z]\.?$", parts[-1]):
        parts.pop()
    return parts[-1] if parts else ""


def audit(refs_path: Path, lib_path: Path, ms_path: Path, pids_path: Path,
          docx_path: Path | None) -> dict:
    refs = parse_refs(refs_path)
    lib = (json.loads(lib_path.read_text(encoding="utf-8-sig")) or {}).get("entries") or []
    ms_lines = [ln for ln in ms_path.read_text(encoding="utf-8").splitlines() if ln.startswith("[P")]
    pids = json.loads(pids_path.read_text(encoding="utf-8")) if pids_path.is_file() else {}

    errors: list[dict] = []
    warnings: list[dict] = []
    rows: list[dict] = []

    # A 文献表 ↔ 文献库
    author_styles: list[str] = []
    for n, text in refs:
        ent, how = match_lib(text, lib)
        if ent is None:
            errors.append({"check": "A", "n": n, "code": "R01",
                           "detail": f"[{n}] 回溯不到库内条目（无 DOI 命中、题名相似度 <0.55）"})
            rows.append({"n": n, "matched": False, "how": how})
            continue
        miss: list[str] = []
        mism: list[str] = []
        for field, label in (("year", "年份"), ("container", "刊名/出处"), ("volume", "卷"),
                             ("pages", "页码")):
            want = str(ent.get(field) or "").strip()
            if not want:
                continue
            if want not in text:
                (mism if field in ("year",) else miss).append(label)
        if ent.get("doi"):
            if DOI.search(text) is None:
                miss.append("DOI")
        if ent.get("etal") and not re.search(r"et al\.?|等", text, re.I):
            errors.append({"check": "A", "n": n, "code": "R11", "id": ent.get("id"),
                           "detail": f"[{n}] 库内标了 et al./等，渲染里没有"})
        iss = str(ent.get("issue") or "").strip()
        if iss and f"({iss})" not in text and f"（{iss}）" not in text:
            errors.append({"check": "A", "n": n, "code": "R13", "id": ent.get("id"),
                           "detail": f"[{n}] 缺期号（库内 {iss}）"})
        for a in (ent.get("authors") or [])[:3]:
            sn = _surname(a)
            if sn and sn.lower() not in text.lower():
                warnings.append({"check": "A", "n": n, "code": "R12",
                                 "detail": f"[{n}] 渲染里找不到作者姓：{sn}"})
        if (ent.get("type") or "J") == "M":
            for field, label in (("place", "出版地"), ("publisher", "出版社")):
                want = str(ent.get(field) or "").strip()
                if want and want not in text:
                    miss.append(label)
        if miss:
            errors.append({"check": "A", "n": n, "code": "R02", "id": ent.get("id"),
                           "detail": f"[{n}] 缺 {'/'.join(miss)}"})
        if mism:
            errors.append({"check": "A", "n": n, "code": "R03", "id": ent.get("id"),
                           "detail": f"[{n}] 与库不一致：{'/'.join(mism)}"})
        seg = author_segment(text)
        if re.search(r"\.\.|,,\s*\.|。\.", text):
            errors.append({"check": "A", "n": n, "code": "R04",
                           "detail": f"[{n}] 标点重复（.. 或 ,,）"})
        if seg:
            if re.search(r"[a-z]", seg) and not re.search(r"[A-Z]{2,}", seg):
                author_styles.append("titlecase")
            else:
                author_styles.append("upper")
            if CJK.search(seg) and re.search(r"[A-Za-z]{2,}", seg):
                warnings.append({"check": "A", "n": n, "code": "R05",
                                 "detail": f"[{n}] 作者串中英混排：{seg[:40]}"})
        rows.append({"n": n, "matched": True, "how": how, "id": ent.get("id"),
                     "missing": miss, "mismatch": mism})
    if author_styles:
        major = max(set(author_styles), key=author_styles.count)
        bad = [n for n, t in zip([x[0] for x in refs], author_styles) if t != major]
        if bad and len(set(author_styles)) > 1:
            warnings.append({"check": "A", "code": "R06",
                             "detail": f"作者体例不统一：多数是 {major}，这几条不同：{bad}"})

    # B 正文 ↔ docx
    docx_texts: list[str] = []
    if docx_path and Path(docx_path).is_file():
        doc = docx_io.open_doc(str(docx_path))
        sups = []
        for p in doc.paragraphs:
            keep = []
            for r in p.runs:
                if r.font.superscript:
                    t = (r.text or "").strip()
                    if t:
                        sups.append(t)
                    continue
                keep.append(r.text or "")
            docx_texts.append("".join(keep))
        ms_seq: list[str] = []
        for ln in ms_lines:
            content = re.sub(r"^\[P\d{3,4}\]\s?", "", ln)
            for m in MARK.finditer(content):
                ms_seq.append(m.group(0))
        if [s for s in sups if MARK.fullmatch(s)] != ms_seq:
            n_diff = sum(1 for a, b in zip(sups, ms_seq) if a != b) + abs(len(sups) - len(ms_seq))
            errors.append({"check": "B", "code": "R07",
                           "detail": f"docx 上标序列与正文标记不一致（差异 {n_diff} 处；"
                                     f"上标 {len(sups)} / 标记 {len(ms_seq)}）"})
        n_bad = 0
        for ln in ms_lines:
            m = PID.match(ln)
            if not m:
                continue
            pid, content = m.group(1), m.group(2)
            idx = pids.get(pid)
            if idx is None or idx >= len(docx_texts):
                errors.append({"check": "B", "code": "R08", "detail": f"{pid} 在 docx 里找不到对应段落"})
                continue
            want = re.sub(r"\s+", "", strip_marks(content))
            got = re.sub(r"\s+", "", docx_texts[idx])
            if want != got:
                n_bad += 1
                k = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
                errors.append({"check": "B", "code": "R09",
                               "detail": f"{pid} 写回文本与 manuscript 不一致（首个差异在第 {k} 字）"})
        if n_bad == 0:
            rows.append({"check": "B", "paragraphs": len(ms_lines), "text_equal": True})
        # docx 文献节与 refs_rendered.txt 逐条比（字体样式不在文本里，这里只比内容与条数）
        idx_ref = next((i for i, t in enumerate(docx_texts) if t.strip().startswith("参考文献")), None)
        if idx_ref is not None:
            doc_refs = [t.strip() for t in docx_texts[idx_ref + 1:] if t.strip()]
            want_refs = [f"[{n}] {t}" for n, t in refs]
            if doc_refs != want_refs:
                errors.append({"check": "B", "code": "R14",
                               "detail": f"docx 文献节 {len(doc_refs)} 条与 refs_rendered {len(want_refs)} 条不一致"})

    # C 编号 ↔ 首现
    first: list[int] = []
    for ln in ms_lines:
        for m in MARK.finditer(ln):
            for x in expand(m.group(1)):
                if x not in first:
                    first.append(x)
    order = [n for n, _ in refs]
    if order and first != order:
        errors.append({"check": "C", "code": "R10",
                       "detail": f"文献表顺序 {order[:12]} 与正文首现 {first[:12]} 不一致"})

    return {"ok": not errors, "entries": len(refs), "rows": rows,
            "errors": errors, "warnings": warnings,
            "checks": {"A 文献表↔库": not any(e["check"] == "A" for e in errors),
                       "B 正文↔docx": not any(e["check"] == "B" for e in errors),
                       "C 编号↔首现": not any(e["check"] == "C" for e in errors)}}


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="成品内部逐项对照")
    ap.add_argument("--refs", required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--manuscript", required=True)
    ap.add_argument("--pids", required=True)
    ap.add_argument("--docx", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = audit(Path(a.refs), Path(a.lib), Path(a.manuscript), Path(a.pids),
                Path(a.docx) if a.docx else None)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": res["ok"], "entries": res["entries"],
                      "errors": len(res["errors"]), "warnings": len(res["warnings"]),
                      "checks": res["checks"]}, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
