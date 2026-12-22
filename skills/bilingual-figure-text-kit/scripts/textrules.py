#!/usr/bin/env python3
"""Deterministic text/language provenance checks shared by validators.

The checks do not know what the correct text is; they verify that the text the
model put into a plan can be found verbatim in the cited part of case.json and
that the language version matches the case's stated requirement.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

SEPARATOR_CHARS = set(" \t\r\n/|·•、，,;；:：-—–_()（）[]【】「」\"'<>")


def _squash(text):
    """Remove all whitespace so a line break at a space is not treated as loss."""
    return re.sub(r"\s+", "", str(text))


def contract_field_names(case_obj):
    """Return the top-level output_contract field names, in case order."""
    names = []
    if not isinstance(case_obj, dict):
        return names
    oc = case_obj.get("output_contract")
    if oc is None:
        # search nested keys named output_contract
        for cand in common.walk_key_candidates(case_obj, ["output_contract"]):
            ptr = cand["pointer"]
            if ptr.rstrip("/").endswith("output_contract"):
                try:
                    oc = common.json_pointer_get(case_obj, ptr)
                    break
                except Exception:
                    continue
    if isinstance(oc, dict):
        names = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id", "字段"):
                    if key in item and str(item[key]).strip():
                        names.append(str(item[key]))
                        break
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def resolve_language_target(plan, case_obj):
    """Return (code, problems) for the plan's target language."""
    problems = []
    raw = plan.get("target_language")
    norm = common.norm_language(raw)
    code = norm["code"]
    if code == "unknown":
        problems.append(
            {
                "code": "target_language_unknown",
                "message": f"target_language is missing or unrecognised: {raw!r}",
            }
        )
        return code, problems
    ref = plan.get("language_source_ref")
    if not ref:
        problems.append(
            {
                "code": "missing_language_source_ref",
                "message": "plan.language_source_ref is required: cite the case.json field that fixes the output language",
            }
        )
        return code, problems
    try:
        source_value = common.case_ref_get(case_obj, ref)
    except Exception as exc:
        problems.append(
            {
                "code": "language_source_ref_unresolved",
                "message": f"language_source_ref {ref!r} does not resolve in case.json: {exc}",
            }
        )
        return code, problems
    source_norm = common.norm_language(source_value)
    if source_norm["code"] != code:
        problems.append(
            {
                "code": "language_version_mismatch",
                "message": (
                    f"plan.target_language={raw!r} ({code}) does not match the case field "
                    f"{ref} = {source_value!r} ({source_norm['code']})"
                ),
            }
        )
    return code, problems


def _key_tokens(key):
    return set(re.findall(r"[a-z]+|[\u4e00-\u9fff]+", str(key).lower()))


def _lang_values(node, lang):
    """Collect strings stored under keys that explicitly name a language."""
    vals = []
    if isinstance(node, dict):
        for key, value in node.items():
            toks = _key_tokens(key)
            ks = str(key).lower()
            is_zh = bool(toks & {"zh", "cn", "chs", "cht", "chinese"}) or "中文" in ks or "汉语" in ks
            is_en = bool(toks & {"en", "eng", "english"}) or "英文" in ks or "英语" in ks
            if lang == "zh" and is_zh and not is_en:
                vals.extend(common.collect_strings(value))
            elif lang == "en" and is_en and not is_zh:
                vals.extend(common.collect_strings(value))
            else:
                vals.extend(_lang_values(value, lang))
    elif isinstance(node, list):
        for value in node:
            vals.extend(_lang_values(value, lang))
    return vals


def _matches_any(given, candidates):
    gs = [_squash(g) for g in given if _squash(g)]
    cs = [_squash(c) for c in candidates if _squash(c)]
    return any(g == c or g in c or c in g for g in gs for c in cs)


def _read_file_ref(ref, case_root):
    """Read a ``task.md:12`` / ``task.md#L12`` style reference from the case root."""
    if case_root is None:
        return None
    m = re.match(
        r"^(?P<file>[^:#]+?)(?::(?P<line>\d+)(?:-(?P<end>\d+))?|#L(?P<line2>\d+)(?:-L?(?P<end2>\d+))?)?$",
        str(ref).strip(),
    )
    if not m:
        return None
    path = Path(case_root) / m.group("file")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except Exception:
        return None
    lines = text.splitlines()
    start = m.group("line") or m.group("line2")
    if not start:
        return text
    start = int(start)
    end = m.group("end") or m.group("end2")
    end = int(end) if end else start
    if start < 1 or start > len(lines):
        return ""
    return "\n".join(lines[start - 1 : end])


def label_text_problems(label, case_obj, target_code, case_root=None):
    """Check one label's text provenance and language version."""
    problems = []
    lid = label.get("id", "<no-id>")
    lines = [str(x) for x in (label.get("lines") or [])]
    given = [str(x) for x in (label.get("given_texts") or [])]

    if not label.get("id"):
        problems.append({"code": "missing_label_id", "label": lid, "message": "label.id is required"})
    if not lines or any(not line.strip() for line in lines):
        problems.append({"code": "missing_lines", "label": lid, "message": "label.lines must be a non-empty list of non-empty strings"})
    if not given:
        problems.append({"code": "missing_given_texts", "label": lid, "message": "label.given_texts must list the exact strings taken from case.json or task.md"})

    node = None
    file_text = None
    ref = label.get("source_ref")
    if not ref:
        problems.append({"code": "missing_source_ref", "label": lid, "message": "label.source_ref is required (case.json JSON pointer or task.md:<line>)"})
    else:
        ref_s = str(ref).strip()
        looks_pointer = ref_s.startswith("case.json") or ref_s.startswith("/") or ref_s.startswith("labels")
        if looks_pointer:
            try:
                node = common.case_ref_get(case_obj, ref_s)
            except Exception as exc:
                problems.append({"code": "source_ref_unresolved", "label": lid, "message": f"source_ref {ref_s!r}: {exc}"})
        else:
            file_text = _read_file_ref(ref_s, case_root)
            if file_text is None:
                problems.append({"code": "source_ref_unresolved", "label": lid, "message": f"source_ref {ref_s!r}: file not found under the case root"})

    if node is not None:
        source_strings = common.collect_strings(node)
        for g in given:
            if not any(g in s for s in source_strings):
                problems.append(
                    {
                        "code": "given_not_in_source",
                        "label": lid,
                        "message": f"given_text {g!r} does not occur in the cited node {ref}",
                    }
                )
    elif file_text is not None:
        text_squashed = _squash(file_text)
        for g in given:
            if g not in file_text and _squash(g) not in text_squashed:
                problems.append(
                    {
                        "code": "given_not_in_source",
                        "label": lid,
                        "message": f"given_text {g!r} does not occur at the cited location {ref}",
                    }
                )

    joined = "".join(lines)
    joined_nl = "\n".join(lines)
    joined_squashed = _squash(joined)
    missing_from_lines = False
    for g in given:
        if g not in joined and g not in joined_nl and _squash(g) not in joined_squashed:
            missing_from_lines = True
            problems.append(
                {
                    "code": "given_missing_from_lines",
                    "label": lid,
                    "message": f"given_text {g!r} cannot be reconstructed from label.lines",
                }
            )

    if not missing_from_lines:
        remainder = joined_squashed
        for g in sorted(given, key=len, reverse=True):
            remainder = remainder.replace(_squash(g), "", 1)
        extra = "".join(ch for ch in remainder if not ch.isspace() and ch not in SEPARATOR_CHARS)
        if extra:
            problems.append(
                {
                    "code": "invented_text",
                    "label": lid,
                    "message": f"label.lines contain characters not present in given_texts: {extra!r}",
                }
            )

    line_langs = label.get("line_languages") or []
    if line_langs:
        if len(line_langs) != len(lines):
            problems.append(
                {
                    "code": "line_languages_length",
                    "label": lid,
                    "message": "line_languages must have one entry per rendered line",
                }
            )
        else:
            for line, declared in zip(lines, line_langs):
                declared = str(declared).lower()
                detected = common.language_of_text(line)
                if detected == "zh" and declared == "en":
                    problems.append(
                        {
                            "code": "line_language_mismatch",
                            "label": lid,
                            "message": f"line {line!r} contains CJK text but is declared {declared!r}",
                        }
                    )

    if target_code in ("zh", "en") and given and node is not None:
        explicit = _lang_values(node, target_code)
        if explicit and not _matches_any(given, explicit):
            problems.append(
                {
                    "code": "wrong_language_version",
                    "label": lid,
                    "message": (
                        f"case requires {target_code} for this label and the cited node has an explicit "
                        f"{target_code} text field, but given_texts does not match it"
                    ),
                }
            )

    if target_code in ("zh", "en") and given:
        if target_code == "zh" and not any(common.has_cjk(g) for g in given):
            if node is not None and any(common.has_cjk(s) for s in common.collect_strings(node)):
                problems.append(
                    {
                        "code": "wrong_language_version",
                        "label": lid,
                        "message": "case requires Chinese for this label, but given_texts carry no Chinese and the cited node contains Chinese",
                    }
                )
        if target_code == "en" and all(common.has_cjk(g) for g in given):
            if node is not None and any(
                (not common.has_cjk(s)) and any(ch.isalpha() for ch in s) for s in common.collect_strings(node)
            ):
                problems.append(
                    {
                        "code": "wrong_language_version",
                        "label": lid,
                        "message": "case requires English for this label, but given_texts are Chinese while the cited node has an English string",
                    }
                )

    if common.is_bilingual(target_code) and given:
        has_zh_given = any(common.has_cjk(g) for g in given)
        has_en_given = any(
            (not common.has_cjk(g)) and any(ch.isalpha() for ch in g) for g in given
        )
        if node is not None:
            zh_explicit = _lang_values(node, "zh")
            en_explicit = _lang_values(node, "en")
            if zh_explicit and not _matches_any(given, zh_explicit):
                problems.append(
                    {
                        "code": "bilingual_incomplete",
                        "label": lid,
                        "message": "bilingual case: the cited node has an explicit Chinese text field but given_texts omits it",
                    }
                )
            if en_explicit and not _matches_any(given, en_explicit):
                problems.append(
                    {
                        "code": "bilingual_incomplete",
                        "label": lid,
                        "message": "bilingual case: the cited node has an explicit English text field but given_texts omits it",
                    }
                )
            source_strings = common.collect_strings(node)
            source_has_zh = any(common.has_cjk(s) for s in source_strings)
            source_has_en = any(
                (not common.has_cjk(s)) and any(ch.isalpha() for ch in s) for s in source_strings
            )
            if source_has_zh and not has_zh_given:
                problems.append(
                    {
                        "code": "bilingual_incomplete",
                        "label": lid,
                        "message": "bilingual case: the cited node has Chinese text but given_texts omits it",
                    }
                )
            if source_has_en and not has_en_given:
                problems.append(
                    {
                        "code": "bilingual_incomplete",
                        "label": lid,
                        "message": "bilingual case: the cited node has English text but given_texts omits it",
                    }
                )
        if has_zh_given and has_en_given:
            present = set(str(x).lower() for x in line_langs) if line_langs else set()
            for line in lines:
                present.add(common.language_of_text(line))
            if not {"zh", "en"} <= present:
                problems.append(
                    {
                        "code": "bilingual_incomplete",
                        "label": lid,
                        "message": "bilingual case: the rendered lines must include both the Chinese and the English text",
                    }
                )

    return problems
