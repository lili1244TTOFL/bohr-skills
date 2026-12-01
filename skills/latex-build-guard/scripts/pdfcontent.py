#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdfcontent.py — 从 PDF 里核内容是否编译正确，不只看有没有 PDF。

C01 未定义标记：正文出现 ?? / [?]
C02 公式覆盖：源稿 equation/align/\\[...\\]/$...$ 里的符号 token，有多少能在 PDF 文本里找到
C03 表格覆盖：tabular 每个单元格的文字，有多少能在 PDF 文本里找到
C04 图表编号：\\ref 指向的 figure/table，PDF 里有没有对应的 "Figure N"/"Table N"
C05 正文覆盖：源稿正文词，有多少能在 PDF 文本里找到（丢字/吞段的直接指标）
C06 引用编号：去重 cite 键数与 PDF 里出现的 [n] 种类数
C07 缺字：PDF 文本里的替换字符 U+FFFD / 控制字符
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def pdf_text(pdf: Path) -> str:
    from pypdf import PdfReader
    r = PdfReader(str(pdf))
    out = []
    for p in r.pages:
        try:
            out.append(p.extract_text() or "")
        except Exception:
            out.append("")
    t = "\n".join(out)
    # PDF 抽取会带连字与异体空格，先折回 ASCII 再比对
    for a, b in (("\ufb00", "ff"), ("\ufb01", "fi"), ("\ufb02", "fl"), ("\ufb03", "ffi"),
                 ("\ufb04", "ffl"), ("\ufb05", "st"), ("\ufb06", "st"),
                 ("\u00a0", " "), ("\u2009", " "), ("\u202f", " ")):
        t = t.replace(a, b)
    return t


def strip_tex(s: str) -> str:
    s = re.sub(r"(?<!\\)%.*", "", s)
    s = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", s)
    s = s.replace("{", " ").replace("}", " ").replace("\\", " ")
    return s


def words(s: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{2,}|\d+(?:\.\d+)?", s)]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def formulas(tex: str) -> list[str]:
    out = []
    for m in re.finditer(r"\\begin\{(equation|align|displaymath|eqnarray)\*?\}(.*?)"
                         r"\\end\{\1\*?\}", tex, re.S):
        out.append(m.group(2))
    for m in re.finditer(r"\\\[(.*?)\\\]", tex, re.S):
        out.append(m.group(1))
    for m in re.finditer(r"(?<!\\)\$(?!\$)([^$]{2,})\$(?!\$)", tex):
        out.append(m.group(1))
    return out


def tables(tex: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for m in re.finditer(r"\\begin\{tabular\}\{[^}]*\}(.*?)\\end\{tabular\}", tex, re.S):
        body = m.group(1)
        for row in re.split(r"\\\\", body):
            cells = [c for c in row.split("&")]
            cells = [strip_tex(c).strip() for c in cells]
            cells = [c for c in cells if c]
            if cells:
                rows.append(cells)
    return rows


def label_numbers(tex: str) -> dict[str, int]:
    """按 figure/table 环境出现顺序，给每个 label 编号。"""
    out: dict[str, int] = {}
    for kind, pat in (("figure", r"\\begin\{figure\}(.*?)\\end\{figure\}"),
                      ("table", r"\\begin\{table\}(.*?)\\end\{table\}")):
        n = 0
        for m in re.finditer(pat, tex, re.S):
            n += 1
            for lab in re.findall(r"\\label\{([^}]*)\}", m.group(1)):
                out[lab.strip()] = n
    return out


def report(pdf: Path, tex_files: list[Path]) -> dict:
    text = pdf_text(pdf)
    tnorm = norm(text)
    src = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in tex_files)
    # 注释里的旧命令不算证据（例如改稿时保留的「原句为 \ref{...}」说明）
    src = re.sub(r"(?<!\\)%.*", "", src)
    body_src = re.sub(r"\\begin\{(equation|align|displaymath|eqnarray)\*?\}.*?"
                      r"\\end\{\1\*?\}", " ", src, flags=re.S)
    body_src = re.sub(r"\\\[.*?\\\]", " ", body_src, flags=re.S)
    body_src = re.sub(r"(?<!\\)\$(?!\$)[^$]*\$(?!\$)", " ", body_src)
    body = strip_tex(body_src)

    # C02 公式
    fs = formulas(src)
    f_tokens = [w for f in fs for w in words(strip_tex(f))]
    f_hit = [w for w in f_tokens if w in tnorm]
    # C03 表格
    rows = tables(src)
    cells = [c for r in rows for c in r]
    c_hit = [c for c in cells if norm(c) and norm(c) in tnorm]
    # C05 正文
    bw = [w for w in words(body) if len(w) >= 4]
    b_hit = [w for w in bw if w in tnorm]
    # C04 图表编号
    refs = re.findall(r"\\(?:ref|autoref|cref)\{([^}]*)\}", src)
    labels = label_numbers(src)
    ref_hits, ref_miss = [], []
    for k in refs:
        k = k.strip()
        n = labels.get(k)
        if not n:
            ref_miss.append(f"{k}（源稿无此 label）")
            continue
        pat = re.compile(r"(figure|fig\.?|table|tab\.?)\s*" + str(n) + r"\b", re.I)
        (ref_hits if pat.search(text) else ref_miss).append(f"{k}→{n}")
    # C06 引用
    keys = {k.strip() for c in re.findall(r"\\cite[a-z]*\*?(?:\[[^\]]*\])?\{([^}]*)\}", src)
            for k in c.split(",") if k.strip()}
    cites = re.findall(r"\[\d+(?:,\s*\d+)*\]", text)
    # C07 缺字
    bad = len(re.findall(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]", text))

    def pct(h, t):
        return round(100 * h / t, 1) if t else None

    return {
        "pdf": str(pdf),
        "C01 未定义标记": len(re.findall(r"\[\?\]|\?\?", text)),
        "C02 公式token覆盖%": pct(len(f_hit), len(f_tokens)),
        "C02 公式token总数": len(f_tokens),
        "C03 表格单元格覆盖%": pct(len(c_hit), len(cells)),
        "C03 单元格总数": len(cells),
        "C04 图表引用命中": len(ref_hits),
        "C04 图表引用缺失": ref_miss,
        "C05 正文词覆盖%": pct(len(b_hit), len(bw)),
        "C05 源稿词数": len(bw),
        "C06 去重cite键": len(keys),
        "C06 PDF里[n]种类": len({re.sub(r"\s+", "", c) for c in cites}),
        "C06 未解析标记": len(re.findall(r"\[\?\]", text)),
        "C07 缺字/控制字符": bad,
        "口径": "覆盖类指标按「源稿 token 在 PDF 文本里出现」算，PDF 文本用 pypdf 抽取；"
                "公式与表格只核符号/单元格是否落地，不判语义与数值对错",
    }


def main(argv: list[str] | None = None) -> int:
    ap = __import__("argparse").ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--tex", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = report(Path(a.pdf), [Path(t) for t in a.tex])
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False)[:600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
