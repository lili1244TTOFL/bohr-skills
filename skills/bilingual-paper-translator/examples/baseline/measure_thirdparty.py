#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第三方机翻对照：把同一段原文交给现成 MT，与包内译文并排比较术语与限定词。

用法：
    python examples/baseline/measure_thirdparty.py --engine google --text <原文文件> --out <结果 json>
    python examples/baseline/measure_thirdparty.py --engine deepl --key <KEY> --text <原文文件>

本机实测：到 translate.googleapis.com 的连接超时（WinError 10060），所以默认引擎取不到数据时
脚本写 `状态: blocked` 与错误原文，不编造译文。接入任何可用的 MT API 后同一条命令可跑。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def google(text: str) -> str:
    url = ("https://translate.googleapis.com/translate_a/single"
           "?client=gtx&sl=en&tl=zh-CN&dt=t&q=" + urllib.parse.quote(text))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    return "".join(seg[0] for seg in data[0] if seg and seg[0])


def deepl(text: str, key: str) -> str:
    req = urllib.request.Request(
        "https://api-free.deepl.com/v2/translate",
        data=urllib.parse.urlencode({"text": text, "target_lang": "ZH"}).encode(),
        headers={"Authorization": "DeepL-Auth-Key " + key,
                 "Content-Type": "application/x-www-form-urlencoded"})
    data = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    return data["translations"][0]["text"]


LIMIT = re.compile(r"可能|或许|似乎|大概|推测|暗示|提示|may|might|could|possibly|likely|"
                   r"probably|suggests?|appears?|seems?|tends? to", re.I)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=("google", "deepl"), default="google")
    ap.add_argument("--key", default="")
    ap.add_argument("--text", required=True, help="原文文件（UTF-8）")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    text = Path(a.text).read_text(encoding="utf-8").strip()
    try:
        mt = google(text) if a.engine == "google" else deepl(text, a.key)
        state, err = "ok", None
    except Exception as e:  # noqa: BLE001
        mt, state, err = None, "blocked", f"{type(e).__name__}: {e}"
    data = {
        "状态": state,
        "引擎": a.engine,
        "错误": err,
        "原文": text,
        "第三方译文": mt,
        "原文限定词数": len(LIMIT.findall(text)),
        "第三方译文限定词数": (len(LIMIT.findall(mt)) if mt else None),
        "口径": "只比限定/模糊词的个数与术语是否按表落地；不给译文打分。"
                "取不到数据时写 blocked 与错误原文，不编造译文。",
    }
    txt = json.dumps(data, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(txt + "\n", encoding="utf-8")
        print("wrote", a.out)
    else:
        print(txt)
    return 0 if state == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
