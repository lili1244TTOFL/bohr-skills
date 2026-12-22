#!/usr/bin/env python3
"""Check the Skill package against the task's text-file and submission limits."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Tuple

sys.dont_write_bytecode = True

TASK_ALLOWED = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg"}
PREFLIGHT_ALLOWED = {".md", ".txt", ".json", ".yaml", ".yml", ".py"}
SECRET_PATTERNS = [
    re.compile(r"PLAYGROUND_TOKEN\s*=\s*\S+"),
    re.compile(r"BOHR_TOKEN\s*=\s*\S+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bhht_[A-Za-z0-9]{20,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None, help="Skill package root; default is the parent of scripts/")
    ap.add_argument("--max-files", type=int, default=50)
    ap.add_argument("--max-bytes", type=int, default=500 * 1024)
    ap.add_argument("--max-total", type=int, default=2 * 1024 * 1024)
    args = ap.parse_args()
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    errors: List[str] = []
    warnings: List[str] = []
    files: List[Path] = []
    total = 0
    for p in sorted(root.rglob("*")):
        if p.is_dir():
            continue
        files.append(p)
        if p.is_symlink():
            errors.append(f"symlink is not allowed: {p}")
        if "__pycache__" in p.parts or p.suffix.lower() in (".pyc", ".pyo"):
            errors.append(f"bytecode/cache file is not allowed: {p}")
        rel = p.relative_to(root)
        ext = p.suffix.lower()
        if not ext and p.name != "LICENSE":
            errors.append(f"file without extension (only LICENSE is allowed): {rel}")
        elif ext and ext not in TASK_ALLOWED:
            errors.append(f"file type is not allowed by the task: {rel}")
        elif ext and ext not in PREFLIGHT_ALLOWED:
            warnings.append(f"platform preflight may reject this extension: {rel}")
        try:
            data = p.read_bytes()
        except Exception as e:
            errors.append(f"cannot read {rel}: {e}")
            continue
        size = len(data)
        total += size
        if size > args.max_bytes:
            errors.append(f"file over 500 KB: {rel} ({size} bytes)")
        if b"\x00" in data:
            errors.append(f"binary file is not allowed: {rel}")
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"file is not UTF-8: {rel}")
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"credential-like value found in {rel}: {pat.pattern}")
    if len(files) > args.max_files:
        errors.append(f"too many files: {len(files)} > {args.max_files}")
    if total > args.max_total:
        errors.append(f"package is over 2 MB: {total} bytes")
    for req in ("SKILL.md", "SUBMISSION.md"):
        if not (root / req).exists():
            errors.append(f"missing required root file: {req}")
    gurl = root / "GITHUB_URL.txt"
    if not gurl.exists():
        warnings.append("GITHUB_URL.txt is missing; the 5-point GitHub item will be 0 unless it is added before submission")
    else:
        first = ""
        try:
            first = gurl.read_text(encoding="utf-8-sig").splitlines()[0].strip() if gurl.read_text(encoding="utf-8-sig").splitlines() else ""
        except Exception:
            pass
        if not first.startswith("https://github.com/") or "TODO" in first.upper() or "REPLACE" in first.upper():
            warnings.append("GITHUB_URL.txt does not contain a real public GitHub link yet")
    sm = root / "SKILL.md"
    if sm.exists():
        data = sm.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            errors.append("SKILL.md has a UTF-8 BOM")
        text = data.decode("utf-8", errors="replace")
        if not text.startswith("---"):
            errors.append("SKILL.md must start with YAML frontmatter")
        if not re.search(r"^name:\s*[a-z0-9][a-z0-9-]*\s*$", text, re.M):
            errors.append("SKILL.md frontmatter needs a kebab-case name")
        if not re.search(r"^description:\s*\S", text, re.M):
            errors.append("SKILL.md frontmatter needs a description")
    print(f"root: {root}")
    print(f"files: {len(files)}/{args.max_files}  total: {total}/{args.max_total} bytes")
    print(f"errors: {len(errors)}  warnings: {len(warnings)}")
    for e in errors:
        print("  ERROR:", e)
    for w in warnings:
        print("  WARN:", w)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
