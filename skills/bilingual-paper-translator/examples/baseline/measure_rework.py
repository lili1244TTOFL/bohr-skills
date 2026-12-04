#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""返工对照测量：同一份输入与同一份投喂译文，A=不执行体检返工（一遍过），B=按体检改掉后重跑。

两次都用本包跑，所以两侧产物同格式；差别只有「模型有没有按 checks 改译文」。
用来回答「检查+返工本身值多少」这一问。

用法：
    python examples/baseline/measure_rework.py --base <A 的 out> --skill <B 的 out>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def side(d: Path) -> dict:
    r = _load(d / "result.json")
    checks = r.get("checks") or {}
    probs = [p for p in (checks.get("problems") or []) if isinstance(p, dict)]
    hedge = [p for p in probs if p.get("code") == "Q03"]
    six = checks.get("六项是否全过")
    return {
        "缺陷条数（Q 码，越少越好）": len(probs),
        "限定/模糊漂移条数（Q03，越少越好）": len(hedge),
        "六项守恒全过": bool(six) if six is not None else None,
        "自报状态": r.get("status"),
        "体检.与模型状态不符": (r.get("体检") or {}).get("与模型状态不符"),
        "模型请求数": ((r.get("stats") or {}).get("efficiency") or {}).get("model_requests"),
        "返工轮次": ((r.get("stats") or {}).get("efficiency") or {}).get("rework_rounds"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="A：一遍过的 out 目录")
    ap.add_argument("--skill", required=True, help="B：按体检返工后的 out 目录")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    A, B = side(Path(a.base)), side(Path(a.skill))
    order = ["缺陷条数（Q 码，越少越好）", "限定/模糊漂移条数（Q03，越少越好）",
             "六项守恒全过", "自报状态", "体检.与模型状态不符", "模型请求数", "返工轮次"]
    rows = []
    for k in order:
        av, bv = A.get(k), B.get(k)
        if isinstance(av, bool) or isinstance(bv, bool) or av is None or bv is None:
            verdict = "不可比" if (av is None or bv is None) else ("更高" if bv and not av else ("更低" if av and not bv else "持平"))
        elif isinstance(av, (int, float)) and isinstance(bv, (int, float)):
            if "越少越好" in k:
                verdict = "持平" if av == bv else ("更低" if bv < av else "更高")
            else:
                verdict = "持平" if av == bv else ("更高" if bv > av else "更低")
        else:
            verdict = "持平" if av == bv else "不同"
        rows.append({"指标": k, "基础": av, "本 Skill": bv, "方向": verdict})
    data = {"指标": rows,
            "条件": {"同一输入": "examples/full（19 段 / 39 句）",
                     "同一投喂译文": "examples/full/targets.txt",
                     "A 侧": str(a.base) + "（不执行体检返工）",
                     "B 侧": str(a.skill) + "（按体检删掉 S003 多出的「似乎」后重跑）"},
            "口径": "两侧都跑本包，唯一差别是模型是否按 checks 返工；"
                    "缺陷条数与 Q03 取自 result.json.checks.problems；"
                    "模型请求数与返工轮次取自 stats.efficiency（模型自报，缺记 null）"}
    txt = json.dumps(data, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(txt + "\n", encoding="utf-8")
        print("wrote", a.out)
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
