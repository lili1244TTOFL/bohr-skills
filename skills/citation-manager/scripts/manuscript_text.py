#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""manuscript_text.py — docx 与「可改的稿件文本」互转，只做机械活，不下判断。

两个方向：

  --emit   由 work/prep.json 写 work/manuscript.md：每段一行，行首 `[Pnnn]` 是锚点，
           只在行内加 `[n]`，不要改行首、不要改原文。
  --apply  读 DS 改后的 manuscript.md，把行内 `[n]` 写回 docx 对应段落（上标），
           再按 references.md 重写文末文献表；返回差异与错误清单。

硬规则：apply 逐段比对「去掉 [n] 之后」与原文；不一致就报 error，拒绝写该段。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docx_io  # noqa: E402

MARK = re.compile(r"\[(\d+(?:\s*[–—\-,，]\s*\d+)*)\]")
PID = re.compile(r"^\[(P\d{3,4})\]\s?(.*)$")


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


def expand(spec: str) -> list[int]:
    """'1-3' / '1,2' / '2' → [1,2,3]。"""
    out: list[int] = []
    for part in re.split(r"[,，]", spec):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*[–—-]\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b:
                out.extend(range(a, b + 1))
            continue
        if part.isdigit():
            out.append(int(part))
    return sorted(set(out))


def strip_markers(content: str) -> tuple[str, list[tuple[int, int, str, list[int]]]]:
    """去掉 [n]，返回（纯文本, [(纯文本位置, 原文位置, 标记原文, 编号列表)]）。

    两个位置都要：删原稿里的字面 [n] 用「原文位置」，插上标用「纯文本位置」。
    """
    out_chars: list[str] = []
    marks: list[tuple[int, int, str, list[int]]] = []
    i = 0
    while i < len(content):
        m = MARK.match(content, i)
        if m:
            marks.append((len(out_chars), i, m.group(0), expand(m.group(1))))
            i = m.end()
            continue
        out_chars.append(content[i])
        i += 1
    return "".join(out_chars), marks


def parse_md(text: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    for ln in text.splitlines():
        m = PID.match(ln.rstrip("\n"))
        if not m:
            continue
        pid, content = m.group(1), m.group(2)
        if pid in seen:
            raise ValueError(f"manuscript.md 里重复的段落号 {pid}")
        seen.add(pid)
        rows.append((pid, content))
    return rows


def emit(prep_path: Path, out_path: Path) -> dict:
    prep = json.loads(prep_path.read_text(encoding="utf-8"))
    paras = prep.get("paragraphs") or []
    lines = ["# 稿件（只在这个文件里改：在该挂的位置写 [n]，行首 [Pnnn] 与原文都不要改）", ""]
    n_para = 0
    n_sent = 0
    skipped = []
    for p in paras:
        pid = p.get("pid")
        text = (p.get("text") or "").strip()
        if not pid or not text:
            skipped.append({"pid": pid, "why": "无段落号（标题行）", "text": text[:30]})
            continue
        if p.get("section") == "refs":
            skipped.append({"pid": pid, "why": "原文献表段落（finalize 会按 references.md 重写）",
                            "text": text[:30]})
            continue
        lines.append(f"[{pid}] {text}")
        n_para += 1
        n_sent += len(p.get("sentences") or [])
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pid_map = {p["pid"]: p.get("para_index")
               for p in paras if p.get("pid") and p.get("section") != "refs"}
    map_path = out_path.with_name("manuscript_pids.json")
    map_path.write_text(json.dumps(pid_map, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "paragraphs": n_para, "sentences": n_sent,
            "skipped": len(skipped), "manuscript": str(out_path),
            "pid_map": str(map_path), "n_pid": len(pid_map)}


def parse_references(path: Path | None) -> tuple[dict[int, str], list[str]]:
    """references.md：一行一条 `[n] 文献表文本`。返回（n → 文本, 错误）。"""
    entries: dict[int, str] = {}
    errs: list[str] = []
    if path is None or not path.is_file():
        return entries, ["没有 references.md"]
    for i, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        m = re.match(r"^\[(\d+)\]\s*(.+)$", ln)
        if not m:
            errs.append(f"references.md 第 {i} 行不是 `[n] 文本`：{ln[:40]}")
            continue
        n = int(m.group(1))
        if n in entries:
            errs.append(f"references.md 编号重复：[{n}]")
            continue
        entries[n] = m.group(2).strip()
    return entries, errs


def apply(docx_path: Path, manuscript_md: Path, references_md: Path | None,
          out_docx: Path, pid_map_path: Path) -> dict:
    """按 DS 改后的 manuscript.md 重写每段标记：

    1. 去掉 [n] 后与原文逐段比对，不一致就报 error 并跳过该段；
    2. 删掉原稿正文里的字面 [n]（原稿把编号写成普通文本）；
    3. 按 DS 给的位置插上标 [n]（同段从右往左插，偏移不互相影响）；
    4. references.md 有内容就重写文末文献表。

    段落号 → docx 段序号用 emit 时写下的 manuscript_pids.json，不靠推断。
    """
    doc = docx_io.open_doc(str(docx_path))
    originals = [p.text or "" for p in doc.paragraphs]
    pid_map = json.loads(pid_map_path.read_text(encoding="utf-8"))
    rows = parse_md(manuscript_md.read_text(encoding="utf-8"))
    errors: list[str] = []
    changed: list[dict] = []
    no_marker: list[str] = []

    for pid, content in rows:
        idx = pid_map.get(pid)
        if idx is None:
            errors.append(f"{pid} 不在 manuscript_pids.json 里（可能是自己加的段落号）")
            continue
        if not (0 <= idx < len(originals)):
            errors.append(f"{pid} 在 docx 里没有对应段落（共 {len(originals)} 段）")
            continue
        para = doc.paragraphs[idx]
        orig_text = para.text or ""
        orig_stripped, orig_marks = strip_markers(orig_text)
        edited_stripped, edited_marks = strip_markers(content)
        if edited_stripped != orig_stripped:
            errors.append(f"{pid} 原文被改过（去掉 [n] 后与 docx 不一致）")
            continue
        for _out_pos, orig_pos, marker, _nums in sorted(orig_marks, key=lambda x: -x[1]):
            docx_io.delete_range(para, orig_pos, orig_pos + len(marker))
        if not edited_marks:
            no_marker.append(pid)
            continue
        for out_pos, _orig_pos, marker, nums in sorted(edited_marks, key=lambda x: -x[0]):
            docx_io.insert_superscript(para, out_pos, marker)
            changed.append({"pid": pid, "para_index": idx, "marker": marker,
                            "offset": out_pos, "nums": nums,
                            "context": edited_stripped[max(0, out_pos - 12):out_pos + 12]})

    entries, ref_errs = parse_references(references_md)
    errors.extend(ref_errs)
    wrote = 0
    if entries:
        ordered = [entries[n] for n in sorted(entries)]
        _removed, wrote = docx_io.replace_reference_section(doc, ordered)

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))
    sup = docx_io.superscript_markers(doc)
    return {"ok": not errors, "docx": str(out_docx), "paragraphs": len(rows),
            "markers": len(changed), "entries": len(entries),
            "reference_section_written": wrote, "errors": errors,
            "no_marker_paragraphs": no_marker,
            "changes": changed,
            "superscript_runs": len(sup)}


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="docx ↔ 可改稿件文本")
    ap.add_argument("--emit", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--prep", help="--emit：work/prep.json")
    ap.add_argument("--manuscript", help="--emit：输出路径；--apply：输入路径")
    ap.add_argument("--docx", help="--apply：原 docx")
    ap.add_argument("--references", help="--apply：references.md（可选）")
    ap.add_argument("--map", help="--apply：manuscript_pids.json（emit 时生成）")
    ap.add_argument("--out", help="--emit：manuscript.md 路径；--apply：输出 docx")
    a = ap.parse_args(argv)

    if a.emit:
        if not (a.prep and (a.out or a.manuscript)):
            ap.error("--emit 需要 --prep 与 --out/--manuscript")
        res = emit(Path(a.prep), Path(a.out or a.manuscript))
    elif a.apply:
        if not (a.docx and a.manuscript and a.out and a.map):
            ap.error("--apply 需要 --docx、--manuscript、--map、--out")
        res = apply(Path(a.docx), Path(a.manuscript),
                    Path(a.references) if a.references else None,
                    Path(a.out), Path(a.map))
    else:
        ap.error("要么 --emit，要么 --apply")
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
