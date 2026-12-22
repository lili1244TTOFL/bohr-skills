#!/usr/bin/env python3
"""Shared deterministic helpers for the academic-deck template adaptation skill."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

EMU_PER_INCH = 914400.0
EMU_PER_PT = 12700.0

STATUS_RANK = {"success": 0, "partial": 1, "undetermined": 2, "blocked": 3, "refused": 4}


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_posix(path, base):
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except Exception:
        return Path(path).as_posix()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def emu_to_in(value):
    try:
        return round(float(value) / EMU_PER_INCH, 3)
    except Exception:
        return None


def emu_to_pt(value):
    try:
        return round(float(value) / EMU_PER_PT, 2)
    except Exception:
        return None


def scan_files(root, exts=None):
    out = []
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if exts and p.suffix.lower() not in exts:
                continue
            out.append({"path": p.relative_to(root).as_posix(), "bytes": p.stat().st_size})
    return out


def find_first(root, exts):
    root = Path(root)
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() in exts:
            return p
    return None


def derive_status(errors, contract_missing=0, missing_artifacts=0, hint=None, blocked=False):
    """Derive a cautious status. A plan hint may only make it more cautious."""
    if blocked:
        status = "blocked"
    elif errors or contract_missing or missing_artifacts:
        status = "partial"
    else:
        status = "success"
    if hint in STATUS_RANK and STATUS_RANK[hint] > STATUS_RANK[status]:
        status = hint
    return status


def artifact_exists(path, base):
    p = Path(str(path))
    if not p.is_absolute():
        p = Path(base) / p
    return p.is_file()


def normalize_ext(value):
    return str(value or "").lower()


def looks_like_credential(text):
    patterns = [
        re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
        re.compile(r"hht_[A-Za-z0-9_\-]{16,}"),
        re.compile(r"(?i)(PLAYGROUND_TOKEN|API_KEY|SECRET|PASSWORD)\s*[:=]\s*[\"']?[A-Za-z0-9_\-+/=]{12,}"),
        re.compile(r"(?i)Authorization\s*:\s*Bearer\s+[A-Za-z0-9_\-.]{12,}"),
    ]
    return any(p.search(text) for p in patterns)


# --------------------------------------------------------------------------
# Fonts and approximate text metrics (for layout risk checks)
# --------------------------------------------------------------------------
FONT_DIRS = [
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "/app/fonts",
    "/input/fonts",
    "/opt/fonts",
    "C:/Windows/Fonts",
    "/System/Library/Fonts",
    "/Library/Fonts",
]
_FONT_CACHE = {}
_CJK_HINTS = ("noto", "sourcehan", "wqy", "msyh", "simhei", "simsun", "songti", "cjk", "han", "droid", "yahei", "deng")
_FAMILY_FILE_HINTS = {
    "等线": ["deng.ttf", "dengxian.ttf"],
    "等线 light": ["dengl.ttf", "dengxianlight.ttf"],
    "等线 bold": ["dengb.ttf", "dengxianbold.ttf"],
    "dengxian": ["deng.ttf", "dengxian.ttf"],
    "dengxian light": ["dengl.ttf", "dengxianlight.ttf"],
    "微软雅黑": ["msyh.ttc"],
    "microsoft yahei": ["msyh.ttc"],
    "微软雅黑 light": ["msyhl.ttc"],
    "宋体": ["simsun.ttc"],
    "simsun": ["simsun.ttc"],
    "黑体": ["simhei.ttf"],
    "simhei": ["simhei.ttf"],
    "calibri": ["calibri.ttf"],
    "arial": ["arial.ttf", "liberationsans-regular.ttf"],
    "times new roman": ["times.ttf", "liberationserif-regular.ttf"],
    "dejavu sans": ["dejavusans.ttf"],
    "noto sans cjk": ["notosanscjk-regular.ttc", "notosanscjksc-regular.otf"],
    "noto sans sc": ["notosanssc-regular.otf", "notosanssc-vf.ttf"],
}
_FALLBACK_PREFERENCE = [
    "arial.ttf",
    "dejavusans.ttf",
    "notosans-regular.ttf",
    "notosanssc-vf.ttf",
    "notosanscjk-regular.ttc",
    "liberationsans-regular.ttf",
    "msyh.ttc",
    "simhei.ttf",
    "simsun.ttc",
]


def has_cjk(text):
    for ch in str(text):
        cp = ord(ch)
        if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0x3000 <= cp <= 0x303F or 0xFF00 <= cp <= 0xFFEF or 0x20000 <= cp <= 0x2A6DF:
            return True
    return False


def find_font(family=None, need_cjk=False, font_dirs=None):
    key = (str(family or "").lower(), bool(need_cjk))
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    files = []
    for d in font_dirs or FONT_DIRS:
        if not d or not os.path.isdir(d):
            continue
        for root, _dirs, names in os.walk(d):
            for n in names:
                if n.lower().endswith((".ttf", ".otf", ".ttc")):
                    files.append(os.path.join(root, n))
    if not files:
        _FONT_CACHE[key] = None
        return None
    if family:
        key_l = str(family).strip().lower()
        hints = _FAMILY_FILE_HINTS.get(key_l) or _FAMILY_FILE_HINTS.get(key_l.replace(" ", "")) or []
        for hint in hints:
            for f in files:
                if os.path.basename(f).lower() == hint:
                    if not need_cjk or hint.startswith(("deng", "msyh", "sim", "noto", "source", "wqy", "song", "droidsansfallback")):
                        _FONT_CACHE[key] = f
                        return f
        fam = key_l.replace(" ", "")
        for f in files:
            base = os.path.basename(f).lower()
            if fam in base.replace(" ", "").replace("_", ""):
                if need_cjk and not any(h in base or "unicode" in base for h in _CJK_HINTS):
                    continue
                _FONT_CACHE[key] = f
                return f
    if need_cjk:
        for f in files:
            if any(h in os.path.basename(f).lower() for h in _CJK_HINTS):
                _FONT_CACHE[key] = f
                return f
    for pref in _FALLBACK_PREFERENCE:
        for f in files:
            if os.path.basename(f).lower() == pref:
                _FONT_CACHE[key] = f
                return f
    _FONT_CACHE[key] = files[0]
    return files[0]


def text_width_pt(text, size_pt, font_path=None):
    """Width in points; uses PIL when available, otherwise a rough estimate."""
    if font_path:
        try:
            from PIL import ImageFont

            font = ImageFont.truetype(str(font_path), max(1, int(round(size_pt))))
            return float(font.getlength(str(text)))
        except Exception:
            pass
    w = 0.0
    for ch in str(text):
        if ch == " ":
            w += size_pt * 0.3
        elif has_cjk(ch):
            w += size_pt * 1.0
        else:
            w += size_pt * 0.56
    return w


def wrap_lines(text, size_pt, max_width_pt, font_path=None):
    """Greedy character wrap for capacity estimation (not a typographic engine)."""
    if max_width_pt <= 0:
        return [str(text)]
    lines = []
    cur = ""
    for ch in str(text):
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        cand = cur + ch
        if cur and text_width_pt(cand, size_pt, font_path) > max_width_pt:
            lines.append(cur)
            cur = ch
        else:
            cur = cand
    lines.append(cur)
    return lines
