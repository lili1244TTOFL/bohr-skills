#!/usr/bin/env python3
"""Package-level checks for the text-only Skill submission.

Checks file count, per-file and total size, UTF-8 text, extensions, symlinks,
bytecode leftovers and obvious credential material. It does not prove the
scientific correctness of any output.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ALLOWED_EXT = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".csv",
    ".tex",
    ".py",
    ".sh",
    ".js",
    ".html",
    ".css",
    ".svg",
}
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024

CRED_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"hht_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)(PLAYGROUND_TOKEN|API_KEY|SECRET|PASSWORD)\s*[:=]\s*[\"']?[A-Za-z0-9_\-+/=]{12,}"),
    re.compile(r"(?i)Authorization\s*:\s*Bearer\s+[A-Za-z0-9_\-.]{12,}"),
]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    errors = []
    warnings = []
    files = []
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for d in list(dirnames):
            p = Path(dirpath) / d
            if p.is_symlink():
                errors.append(f"symlink directory: {p.relative_to(root)}")
            if d == "__pycache__":
                errors.append(f"bytecode cache directory: {p.relative_to(root)}")
        for name in filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                errors.append(f"symlink: {rel}")
                continue
            stat = p.stat()
            total += stat.st_size
            files.append((rel, stat.st_size))
            if stat.st_size > MAX_FILE_BYTES:
                errors.append(f"oversize file ({stat.st_size} bytes): {rel}")
            suffix = p.suffix.lower()
            if suffix not in ALLOWED_EXT and not (name == "LICENSE" and not suffix):
                errors.append(f"disallowed extension: {rel}")
            if suffix == ".pyc":
                errors.append(f"bytecode file: {rel}")
            try:
                raw = p.read_bytes()
            except Exception as exc:
                errors.append(f"unreadable: {rel}: {exc}")
                continue
            if b"\x00" in raw:
                errors.append(f"binary content (NUL bytes): {rel}")
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                errors.append(f"not UTF-8 text: {rel}")
                continue
            for pat in CRED_PATTERNS:
                if pat.search(text):
                    errors.append(f"possible credential material in {rel}")
                    break

    if len(files) > MAX_FILES:
        errors.append(f"too many files: {len(files)} > {MAX_FILES}")
    if total > MAX_TOTAL_BYTES:
        errors.append(f"total bytes too large: {total} > {MAX_TOTAL_BYTES}")
    if not (root / "SKILL.md").is_file():
        errors.append("SKILL.md missing at package root")
    github = root / "GITHUB_URL.txt"
    if not github.is_file():
        warnings.append("GITHUB_URL.txt missing (the 5-point public-link item would be 0)")
    else:
        first = github.read_text(encoding="utf-8-sig").splitlines()[0].strip() if github.read_text(encoding="utf-8-sig").strip() else ""
        if not first:
            warnings.append("GITHUB_URL.txt has no first line")
        elif any(t in first.lower() for t in ("todo", "replace", "example.com", "your-org")):
            warnings.append("GITHUB_URL.txt still looks like a placeholder; replace it with a public GitHub link")

    print(f"root: {root}")
    print(f"files: {len(files)}/{MAX_FILES}  total: {total}/{MAX_TOTAL_BYTES} bytes")
    print(f"errors: {len(errors)}  warnings: {len(warnings)}")
    for e in errors:
        print("  ERROR " + e)
    for w in warnings:
        print("  WARN  " + w)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
