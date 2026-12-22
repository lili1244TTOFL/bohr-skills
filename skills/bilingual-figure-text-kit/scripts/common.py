#!/usr/bin/env python3
"""Shared helpers for the bilingual figure-text skill.

Only deterministic utilities live here: JSON IO, language normalisation,
JSON-pointer resolution, and font cmap coverage checks. Semantic decisions
(what the correct text is, which language is required) stay with the model.
"""
from __future__ import annotations

import json
import os
import re
import struct
from pathlib import Path

try:  # Python 3.9+
    from typing import Any
except Exception:  # pragma: no cover
    Any = object  # type: ignore


# --------------------------------------------------------------------------
# JSON helpers
# --------------------------------------------------------------------------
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
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def posix_rel(path, base):
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except Exception:
        return Path(path).as_posix()


# --------------------------------------------------------------------------
# JSON pointer
# --------------------------------------------------------------------------
def json_pointer_get(obj, pointer):
    if pointer is None:
        return obj
    ptr = str(pointer).strip()
    if ptr in ("", "/"):
        return obj
    if not ptr.startswith("/"):
        ptr = "/" + ptr.lstrip("/")
    cur = obj
    for raw in ptr.lstrip("/").split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, list):
            cur = cur[int(token)]
        else:
            cur = cur[token]
    return cur


def split_ref(ref):
    """Return the JSON pointer part of a case reference.

    Accepted forms: ``case.json:/labels/0``, ``/labels/0``, ``labels/0``.
    """
    text = str(ref or "").strip()
    if ":" in text:
        text = text.split(":", 1)[1]
    return text


def case_ref_get(case_obj, ref):
    return json_pointer_get(case_obj, split_ref(ref))


def collect_strings(node, out=None):
    if out is None:
        out = []
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        for v in node.values():
            collect_strings(v, out)
    elif isinstance(node, list):
        for v in node:
            collect_strings(v, out)
    return out


def walk_key_candidates(obj, tokens, pointer="", out=None, max_items=200):
    """Collect nodes whose dict key contains any token (case-insensitive)."""
    if out is None:
        out = []
    if len(out) >= max_items:
        return out
    low_tokens = [t.lower() for t in tokens]
    if isinstance(obj, dict):
        for key, value in obj.items():
            child_ptr = f"{pointer}/{str(key).replace('~', '~0').replace('/', '~1')}"
            lk = str(key).lower()
            if any(t in lk for t in low_tokens):
                preview = value
                text = json.dumps(preview, ensure_ascii=False)
                out.append(
                    {
                        "pointer": child_ptr,
                        "key": str(key),
                        "value_preview": text[:600],
                        "value_type": type(value).__name__,
                    }
                )
            walk_key_candidates(value, tokens, child_ptr, out, max_items)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            walk_key_candidates(value, tokens, f"{pointer}/{i}", out, max_items)
    return out


def list_candidates(obj, list_key_tokens, pointer="", out=None, max_items=200):
    """Collect list values found under keys containing any token."""
    if out is None:
        out = []
    if len(out) >= max_items:
        return out
    if isinstance(obj, dict):
        for key, value in obj.items():
            child_ptr = f"{pointer}/{str(key).replace('~', '~0').replace('/', '~1')}"
            lk = str(key).lower()
            if any(t in lk for t in list_key_tokens) and isinstance(value, list):
                item_keys = []
                for item in value:
                    if isinstance(item, dict):
                        for k in item.keys():
                            if k not in item_keys:
                                item_keys.append(k)
                out.append(
                    {
                        "pointer": child_ptr,
                        "key": str(key),
                        "count": len(value),
                        "item_keys": item_keys,
                        "preview": json.dumps(value[:3], ensure_ascii=False)[:800],
                    }
                )
            list_candidates(value, list_key_tokens, child_ptr, out, max_items)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            list_candidates(value, list_key_tokens, f"{pointer}/{i}", out, max_items)
    return out


# --------------------------------------------------------------------------
# Language normalisation
# --------------------------------------------------------------------------
_ZH_TOKENS = re.compile(r"\b(zh|zho|chi|chinese|cn|chs|cht|zh-cn|zh-tw|zh-hans|zh-hant)\b")
_EN_TOKENS = re.compile(r"\b(en|eng|english|en-us|en-gb)\b")


def has_cjk(text):
    for ch in str(text):
        cp = ord(ch)
        if (
            0x4E00 <= cp <= 0x9FFF
            or 0x3400 <= cp <= 0x4DBF
            or 0x3000 <= cp <= 0x303F
            or 0xFF00 <= cp <= 0xFFEF
            or 0x20000 <= cp <= 0x2A6DF
        ):
            return True
    return False


def language_of_text(text):
    s = str(text)
    if has_cjk(s):
        return "zh"
    if re.search(r"[A-Za-z]", s):
        return "en"
    return "neutral"


def _flatten_lang_value(value):
    if isinstance(value, dict):
        parts = []
        for key, val in value.items():
            if val is False or val is None:
                continue
            if isinstance(val, str):
                parts.append(val)
            elif val is True:
                parts.append(str(key))
            elif isinstance(val, (list, dict)):
                parts.append(_flatten_lang_value(val))
            else:
                parts.append(str(val))
        return " ".join(parts)
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten_lang_value(v) for v in value)
    return "" if value is None else str(value)


def norm_language(value):
    """Normalise a language requirement into a canonical description.

    Returns ``{"code", "order", "raw"}`` where code is one of
    ``zh``, ``en``, ``bilingual_zh_en``, ``bilingual_en_zh``, ``unknown``.
    """
    raw = "" if value is None else value
    s = _flatten_lang_value(value).strip().lower()
    if not s:
        return {"code": "unknown", "order": [], "raw": raw}

    zh_pos = []
    for token in ("中文", "汉语", "漢語", "简体", "繁體", "中英", "中"):
        i = s.find(token)
        if i >= 0:
            zh_pos.append(i)
    m = _ZH_TOKENS.search(s)
    if m:
        zh_pos.append(m.start())
    en_pos = []
    for token in ("英文", "英语", "英語", "english", "英"):
        i = s.find(token)
        if i >= 0:
            en_pos.append(i)
    m = _EN_TOKENS.search(s)
    if m:
        en_pos.append(m.start())

    has_zh = bool(zh_pos)
    has_en = bool(en_pos)
    bilingual_marker = any(
        t in s
        for t in (
            "bilingual",
            "双语",
            "雙語",
            "中英",
            "中英文",
            "中英对照",
            "zh-en",
            "zh_en",
            "zh+en",
            "en-zh",
            "en_zh",
            "en+zh",
        )
    )
    if bilingual_marker or (has_zh and has_en and ("/" in s or "+" in s or "和" in s or "与" in s or "及" in s)):
        zh_i = min(zh_pos) if zh_pos else 10 ** 6
        en_i = min(en_pos) if en_pos else 10 ** 6
        if en_i < zh_i:
            return {"code": "bilingual_en_zh", "order": ["en", "zh"], "raw": raw}
        return {"code": "bilingual_zh_en", "order": ["zh", "en"], "raw": raw}
    if has_zh and not has_en:
        return {"code": "zh", "order": ["zh"], "raw": raw}
    if has_en and not has_zh:
        return {"code": "en", "order": ["en"], "raw": raw}
    if has_zh and has_en:
        # both present without an explicit bilingual marker: treat as bilingual
        zh_i = min(zh_pos) if zh_pos else 10 ** 6
        en_i = min(en_pos) if en_pos else 10 ** 6
        order = ["en", "zh"] if en_i < zh_i else ["zh", "en"]
        return {"code": "bilingual_" + "_".join(order), "order": order, "raw": raw}
    return {"code": "unknown", "order": [], "raw": raw}


def is_bilingual(code):
    return str(code).startswith("bilingual")


def order_of(code):
    if code == "zh":
        return ["zh"]
    if code == "en":
        return ["en"]
    if code == "bilingual_en_zh":
        return ["en", "zh"]
    if code == "bilingual_zh_en":
        return ["zh", "en"]
    return []


# --------------------------------------------------------------------------
# Font discovery and cmap coverage
# --------------------------------------------------------------------------
_FONT_DIRS = [
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "/app/fonts",
    "/input/fonts",
    "/opt/fonts",
    "C:/Windows/Fonts",
    "/System/Library/Fonts",
    "/Library/Fonts",
]

_FAMILY_FILES = {
    "arial": ["arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf"],
    "times new roman": ["times.ttf", "LiberationSerif-Regular.ttf"],
    "times": ["times.ttf", "LiberationSerif-Regular.ttf"],
    "calibri": ["calibri.ttf"],
    "helvetica": ["Helvetica.ttc", "LiberationSans-Regular.ttf"],
    "dejavu sans": ["DejaVuSans.ttf"],
    "noto sans": ["NotoSans-Regular.ttf"],
    "simsun": ["simsun.ttc", "Songti.ttc"],
    "宋体": ["simsun.ttc"],
    "simhei": ["simhei.ttf"],
    "黑体": ["simhei.ttf"],
    "microsoft yahei": ["msyh.ttc"],
    "微软雅黑": ["msyh.ttc"],
    "noto sans cjk": ["NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf"],
    "noto sans sc": ["NotoSansCJKsc-Regular.otf", "NotoSansSC-Regular.otf"],
    "source han sans": ["SourceHanSansSC-Regular.otf"],
    "wenquanyi": ["wqy-zenhei.ttc"],
}

_CJK_HINTS = ("noto", "sourcehan", "wqy", "msyh", "simhei", "simsun", "songti", "cjk", "han", "droid")


def _iter_font_files(dirs):
    seen = set()
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for root, _dirs, files in os.walk(d):
            for name in files:
                if name.lower().endswith((".ttf", ".otf", ".ttc")):
                    p = os.path.join(root, name)
                    if p not in seen:
                        seen.add(p)
                        yield p


def font_matches_family(font_path, family):
    """Whether a resolved font file can be treated as the requested family."""
    if not family:
        return True
    name = os.path.basename(str(font_path)).lower()
    key = str(family).strip().lower()
    wanted = _FAMILY_FILES.get(key, [])
    if any(os.path.basename(w).lower() == name for w in wanted):
        return True
    squeezed = key.replace(" ", "")
    return squeezed in name.replace(" ", "") or key in name


def find_font(family=None, need_cjk=False, extra_paths=None):
    """Return an existing font file path, preferring the requested family."""
    extra = [p for p in (extra_paths or []) if p and os.path.isfile(p)]
    for p in extra:
        return p
    dirs = list(_FONT_DIRS)
    if family and os.sep in str(family) and os.path.isfile(str(family)):
        return str(family)
    wanted = []
    if family:
        key = str(family).strip().lower()
        wanted = _FAMILY_FILES.get(key, [])
        if not wanted:
            wanted = [key.replace(" ", "") + ".ttf", key.replace(" ", "") + ".otf"]
    files = list(_iter_font_files(dirs))
    if not files:
        return None
    if wanted:
        for w in wanted:
            wl = w.lower()
            for f in files:
                if os.path.basename(f).lower() == wl:
                    if need_cjk and not _font_covers_cjk(f):
                        continue
                    return f
    if need_cjk:
        cjk = [f for f in files if any(h in os.path.basename(f).lower() for h in _CJK_HINTS)]
        if cjk:
            for f in cjk:
                if _font_covers_cjk(f):
                    return f
            return cjk[0]
    if family:
        key = str(family).strip().lower()
        for f in files:
            if key in os.path.basename(f).lower():
                return f
    return files[0]


_CMAP_CACHE = {}


def _cmap_subtables(font_path):
    data = Path(font_path).read_bytes()
    if data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
        return []
    if data[:4] == b"ttcf":
        # TrueType collection: use the first font offset
        num_fonts = struct.unpack(">I", data[8:12])[0]
        if num_fonts < 1:
            return []
        base = struct.unpack(">I", data[12:16])[0]
    else:
        base = 0
    num_tables = struct.unpack(">H", data[base + 4 : base + 6])[0]
    cmap_off = None
    for i in range(num_tables):
        rec = base + 12 + i * 16
        tag = data[rec : rec + 4]
        off = struct.unpack(">I", data[rec + 8 : rec + 12])[0]
        if tag == b"cmap":
            cmap_off = off
            break
    if cmap_off is None:
        return []
    version, count = struct.unpack(">HH", data[cmap_off : cmap_off + 4])
    records = []
    for i in range(count):
        p = cmap_off + 4 + i * 8
        platform, enc, sub_off = struct.unpack(">HHI", data[p : p + 8])
        records.append((platform, enc, cmap_off + sub_off))
    tables = []
    for platform, enc, sub in records:
        fmt = struct.unpack(">H", data[sub : sub + 2])[0]
        if fmt == 4:
            seg_x2 = struct.unpack(">H", data[sub + 6 : sub + 8])[0]
            seg = seg_x2 // 2
            end_base = sub + 14
            start_base = end_base + 2 * seg + 2
            delta_base = start_base + 2 * seg
            range_base = delta_base + 2 * seg
            ends = struct.unpack(">" + "H" * seg, data[end_base : end_base + 2 * seg])
            starts = struct.unpack(">" + "H" * seg, data[start_base : start_base + 2 * seg])
            deltas = struct.unpack(">" + "H" * seg, data[delta_base : delta_base + 2 * seg])
            ranges = struct.unpack(">" + "H" * seg, data[range_base : range_base + 2 * seg])
            tables.append(
                ("4", platform, enc, {"seg": seg, "starts": starts, "ends": ends, "deltas": deltas, "ranges": ranges, "range_base": range_base})
            )
        elif fmt == 12:
            n_groups = struct.unpack(">I", data[sub + 12 : sub + 16])[0]
            groups = []
            gbase = sub + 16
            for g in range(n_groups):
                s, e, glyph = struct.unpack(">III", data[gbase + g * 12 : gbase + g * 12 + 12])
                groups.append((s, e, glyph))
            tables.append(("12", platform, enc, {"groups": groups}))
    return tables


def _cmap_has_codepoint(tables, cp):
    for fmt, platform, enc, info in tables:
        if fmt == "4":
            if cp > 0xFFFF:
                continue
            for i in range(info["seg"]):
                start = info["starts"][i]
                end = info["ends"][i]
                if start <= cp <= end:
                    if start == 0xFFFF:
                        break
                    if info["ranges"][i] == 0:
                        glyph = (cp + info["deltas"][i]) & 0xFFFF
                    else:
                        idx_off = info["range_base"] + 2 * i + info["ranges"][i] + 2 * (cp - start)
                        glyph = struct.unpack(">H", _current_data[idx_off : idx_off + 2])[0]
                        if glyph != 0:
                            glyph = (glyph + info["deltas"][i]) & 0xFFFF
                    if glyph != 0:
                        return True
                    break
        elif fmt == "12":
            for s, e, glyph in info["groups"]:
                if s <= cp <= e:
                    if glyph + (cp - s) != 0:
                        return True
                    break
    return False


# The format-4 glyphIdArray needs the raw table bytes; keep the last loaded bytes
# around while checking codepoints of one font.
_current_data = b""


def _font_cmap_tables(font_path):
    key = str(font_path)
    if key in _CMAP_CACHE:
        return _CMAP_CACHE[key]
    try:
        tables = _cmap_subtables(font_path)
    except Exception:
        tables = []
    _CMAP_CACHE[key] = tables
    return tables


def font_supports_codepoint(font_path, cp, _data_holder=None):
    """Best-effort check that a font maps a Unicode codepoint to a glyph."""
    global _current_data
    try:
        _current_data = Path(font_path).read_bytes()
        tables = _font_cmap_tables(font_path)
        return _cmap_has_codepoint(tables, cp)
    except Exception:
        return False


def font_covers_text(font_path, text):
    missing = []
    for ch in sorted(set(str(text))):
        if ch in ("\n", "\r", "\t", " "):
            continue
        if not font_supports_codepoint(font_path, ord(ch)):
            missing.append(ch)
    return missing


def _font_covers_cjk(font_path):
    return font_supports_codepoint(font_path, 0x4E2D)  # 中


# --------------------------------------------------------------------------
# Text / wrap helpers shared by layout and checks
# --------------------------------------------------------------------------
# Tokens that must stay together while wrapping: numbers with units and
# scientific symbols.  This is a heuristic splitter, not a semantic parser.
_CJK_RANGES = (
    (0x4E00, 0x9FFF),
    (0x3400, 0x4DBF),
    (0x3000, 0x303F),
    (0xFF00, 0xFFEF),
    (0x20000, 0x2A6DF),
)


def is_cjk(ch):
    cp = ord(ch)
    for lo, hi in _CJK_RANGES:
        if lo <= cp <= hi:
            return True
    return False


def wrap_atoms(text):
    """Split a text line into breakable atoms.

    CJK characters become individual atoms. A run of non-space, non-CJK
    characters stays one atom so numbers and units such as ``25°C`` or
    ``CO2`` are not split. Hyphens are their own atom (a break after a hyphen
    is an acceptable English line break when needed).
    """
    atoms = []
    run = ""
    for ch in text:
        if is_cjk(ch):
            if run:
                atoms.append(run)
                run = ""
            atoms.append(ch)
        elif ch == "-":
            if run:
                atoms.append(run)
                run = ""
            atoms.append(ch)
        else:
            run += ch
    if run:
        atoms.append(run)
    return atoms


def text_width_approx(text, font_size):
    """Fallback width estimate when Pillow/font metrics are unavailable."""
    w = 0.0
    for ch in text:
        if is_cjk(ch):
            w += font_size * 1.0
        elif ch == " ":
            w += font_size * 0.3
        else:
            w += font_size * 0.58
    return w
