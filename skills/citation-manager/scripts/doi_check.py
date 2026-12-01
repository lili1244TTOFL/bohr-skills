#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doi_check.py —— DOI 核验：脚本取证据，模型下结论。

设计原则：
1. 脚本只回答「能不能取到证据」，不回答「这条引用可不可信」。
   题名词面重合只作为证据写进工作单，不再用来判 match/weak——那是语义判断。
2. 判断由调用方模型做，落在 doi_judgments.json，脚本只按它落 verdict。
3. 没有判断文件时不得假装验过：逐条 provisional，工作单与模板一起产出。

用法：

  # 取证据（run.py 用这个），顺带产出工作单与模板
  python doi_check.py --lib work/library_deduped.json --out work/doi_status.json --online

  # 按模型判断落 verdict
  python doi_check.py --lib lib.json --out doi_status.json \
      --judgments work/doi_judgments.json --verdicts work/doi_verdicts.json

doi_status.json 每条的字段：
  status          registered / not_found / error / offline / missing / malformed / not_checked_online
  http            doi.org 响应码
  crossref_title  Crossref 返回题名（联网且成功时）
  title_sim       库内题名与 Crossref 题名的词面重合（只作证据，不作结论）
  evidence        none / doi_only / title_compared

doi_judgments.json（模型填）：
  {"items":[{"id":"smith2018","verdict":"ok|suspect|unverifiable","reason":"…","action":"…"}]}

doi_verdicts.json（脚本产出）：
  {"smith2018":{"verdict":"suspect","reason":"…","action":"…","decided_by":"model"}}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
UA = {"User-Agent": "citation-manager/2.0 (mailto:none@example.com)"}


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


def normalize(doi: str) -> str:
    d = (doi or "").strip()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.I)
    return d.strip().rstrip(".")


def _norm_words(s: str) -> set:
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", " ", (s or "").lower())
    return {w for w in s.split() if len(w) > 2}


def title_sim(a: str, b: str) -> float:
    wa, wb = _norm_words(a), _norm_words(b)
    if not wa or not wb:
        return 0.0
    return round(len(wa & wb) / len(wa), 3)


def _crossref(doi: str, timeout: float) -> tuple:
    """按 DOI 取 Crossref 题名。返回 (题名, 失败原因)。"""
    try:
        req = urllib.request.Request("https://api.crossref.org/works/" + doi, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            obj = json.loads(r.read().decode("utf-8", "replace"))
        msg = obj.get("message") or {}
        t = msg.get("title")
        if isinstance(t, list):
            t = t[0] if t else ""
        return (str(t or ""), "")
    except urllib.error.HTTPError as e:
        return ("", f"crossref_http_{e.code}")
    except Exception as ex:
        return ("", type(ex).__name__)


def check(doi: str, title: str = "", online: bool = False, timeout: float = 6.0) -> dict:
    d = normalize(doi)
    if not d:
        return {"doi": "", "status": "missing", "evidence": "none"}
    if not DOI_RE.match(d):
        return {"doi": d, "status": "malformed", "evidence": "none"}
    if not online:
        return {"doi": d, "status": "not_checked_online", "evidence": "none"}

    req = urllib.request.Request("https://doi.org/" + d, method="HEAD", headers=UA)
    base: dict
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            base = {"doi": d, "status": "registered", "http": r.status}
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"doi": d, "status": "not_found", "http": 404, "evidence": "doi_only"}
        if 300 <= e.code < 400:
            base = {"doi": d, "status": "registered", "http": e.code}
        elif e.code >= 500 or e.code == 429:
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r2:
                    base = {"doi": d, "status": "registered", "http": r2.status}
            except Exception:
                return {"doi": d, "status": "error", "http": e.code, "evidence": "doi_only"}
        else:
            return {"doi": d, "status": "error", "http": e.code, "evidence": "doi_only"}
    except Exception as ex:
        return {"doi": d, "status": "offline", "error": type(ex).__name__, "evidence": "none"}

    cx, why = _crossref(d, timeout)
    if cx:
        base["crossref_title"] = cx[:300]
        base["title_sim"] = title_sim(title, cx)
        base["evidence"] = "title_compared"
    else:
        if why:
            base["title_lookup"] = why
        base["evidence"] = "doi_only"
    return base


def _judgments_path(near: Path, explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit)
    for name in ("doi_judgments.json", "*_doi_judgments.json"):
        hit = sorted(near.glob(name))
        if hit:
            return hit[0]
    return None


def build_worklist(lib: dict, ds: dict, out_md: Path, out_tpl: Path) -> dict:
    rows = ["# 判断单：DOI 核验", "",
            "脚本已把证据取好。请逐条判：这条 DOI 指向的文章，能否支撑引用它的那句论断。",
            "题名词面重合只是证据之一，不要当结论：库内题名被截断、中英文题名、",
            "副标题差异都会让重合偏低。", "",
            "填到 `doi_judgments.json`：", "```json",
            '{"items":[{"id":"…","verdict":"ok|suspect|unverifiable","reason":"…","action":"…"}]}',
            "```", "",
            "- `ok`：DOI 与该条一致；或该条本来没有 DOI（专著、报告），不因 DOI 降级",
            "- `suspect`：DOI 指向别文或查不到，引用它的句子要降为弱匹配",
            "- `unverifiable`：证据取不到（断网、服务错），不改结论但记人工确认",
            "- 没填的条目脚本不替你判，标 provisional", "",
            "| id | 库内题名 | DOI | doi.org | Crossref 题名 | 词面重合 | 证据强度 |",
            "|-|-|-|-|-|-|-|"]
    tpl = []
    for e in (lib.get("entries") or []):
        eid = e.get("id")
        d = ds.get(eid) or {}
        rows.append(
            f"| `{eid}` | {(e.get('title') or '')[:56] or '—'} | {e.get('doi') or '—'} "
            f"| {d.get('status') or '未查'} | {(d.get('crossref_title') or d.get('title_lookup') or '—')[:60]} "
            f"| {d.get('title_sim') if d.get('title_sim') is not None else '—'} "
            f"| {d.get('evidence') or 'none'} |")
        tpl.append({"id": eid, "verdict": "", "reason": "", "action": ""})
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(rows) + "\n", encoding="utf-8")
    wrote = False
    if out_tpl.exists():
        try:
            old = json.loads(out_tpl.read_text(encoding="utf-8-sig"))
            if any(str(i.get("verdict") or "").strip() in ("ok", "suspect", "unverifiable")
                   for i in (old.get("items") or [])):
                return {"worklist": str(out_md), "template": str(out_tpl),
                        "n": len(tpl), "template_kept_filled": True}
        except Exception:
            pass
    out_tpl.write_text(json.dumps({"unit": "DOI 核验", "items": tpl},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    wrote = True
    return {"worklist": str(out_md), "template": str(out_tpl), "n": len(tpl),
            "template_written": wrote}


def make_verdicts(ds: dict, jd: dict) -> dict:
    items = {str(i.get("id")): i for i in (jd.get("items") or []) if i.get("id")}
    out = {}
    for eid in ds:
        j = items.get(eid) or {}
        v = (j.get("verdict") or "").strip()
        if v in ("ok", "suspect", "unverifiable"):
            out[eid] = {"verdict": v, "reason": j.get("reason") or "",
                        "action": j.get("action") or "", "decided_by": "model"}
        else:
            out[eid] = {"verdict": "provisional", "reason": "模型未填",
                        "action": "补 doi_judgments.json 后再判", "decided_by": "none"}
    return out


def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="DOI 核验（证据由脚本取，结论由模型下）")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--online", action="store_true", help="联网取 doi.org 与 Crossref 证据")
    ap.add_argument("--no-worklist", action="store_true")
    ap.add_argument("--worklist", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--judgments", default=None)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--timeout", type=float, default=6.0)
    args = ap.parse_args(argv)

    lib = json.loads(Path(args.lib).read_text(encoding="utf-8-sig"))
    out = Path(args.out)
    result = {}
    for e in lib.get("entries", []):
        result[e["id"]] = check(e.get("doi") or "", e.get("title") or "",
                                online=args.online, timeout=args.timeout)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    summary = {"ok": True, "n": len(result), "online": bool(args.online), "out": str(out),
               "counts": {}}
    for v in result.values():
        summary["counts"][v["status"]] = summary["counts"].get(v["status"], 0) + 1

    if not args.no_worklist:
        wl = Path(args.worklist) if args.worklist else out.with_name("doi_worklist.md")
        tpl = Path(args.template) if args.template else out.with_name("doi_judgments.json")
        summary["worklist"] = build_worklist(lib, result, wl, tpl)

    jp = _judgments_path(out.parent, args.judgments)
    if jp and jp.exists():
        jd = json.loads(jp.read_text(encoding="utf-8-sig"))
        vd = make_verdicts(result, jd)
        vp = Path(args.verdicts) if args.verdicts else out.with_name("doi_verdicts.json")
        vp.write_text(json.dumps(vd, ensure_ascii=False, indent=1), encoding="utf-8")
        summary["judgments"] = str(jp)
        summary["verdicts"] = str(vp)
        summary["verdict_counts"] = {}
        for v in vd.values():
            k = v["verdict"]
            summary["verdict_counts"][k] = summary["verdict_counts"].get(k, 0) + 1

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
