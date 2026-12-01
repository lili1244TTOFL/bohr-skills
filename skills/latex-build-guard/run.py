#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run.py — LaTeX 编译与改稿 Skill 的编排入口（v3，模型主管）。

两段式，脚本只做取材料与复核，判断与改动都归调用方模型：

  --stage evidence  取材料：工程结构 + 每条缺陷的事实（码、文件:行、原行）+ 原稿编译日志。
                    写 work/project.md、work/defects.md、work/defects.json，并把工程源码拷到
                    work/seed/ 供模型就地改。不判、不改、不给候选根因。
  --stage finalize  复核模型改过的稿：读 work/seed/ 与 work/review.md，编译改后稿、复检残留、
                    对账「每条缺陷有没有落脚」「改后片段能不能在稿里找到」，写 out/ 与 result.json。
                    状态取模型自报，脚本只报「与模型状态不符」，不改 status。

用法：
  python run.py --stage evidence --input /input --work /app/work --out /app/output
  # 模型读 work/project.md、work/defects.md、task.md、prompts/case_table.md，
  #     改 work/seed/ 下的文件，写 work/review.md
  python run.py --stage finalize --input /input --work /app/work --out /app/output
"""

from __future__ import annotations
import sys as _sys
_sys.dont_write_bytecode = True  # 别在包内留 __pycache__

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PKG_ROOT / "scripts"))

import build as buildmod  # noqa: E402
import project as projectmod  # noqa: E402
import texcheck  # noqa: E402

VERSION = "3.1.0"
JUNK = (".aux", ".log", ".out", ".toc", ".lof", ".lot", ".bbl", ".blg", ".fls",
        ".fdb_latexmk", ".synctex.gz", ".nav", ".snm", ".vrb", ".bcf", ".run.xml",
        ".idx", ".ind", ".ilg", ".glo", ".gls", ".xdv")
SRC_SUFFIX = (".tex", ".bib", ".cls", ".sty", ".bst", ".eps", ".png", ".jpg",
              ".jpeg", ".pdf", ".tikz", ".pgf", ".csv", ".dat")
BASELINE_FILE = PKG_ROOT / "examples" / "baseline" / "benchmark_两案.json"

# 码 → 一句事实说明（只说「查到了什么」，不说该怎么改；怎么改在 prompts/case_table.md）
CODE_ZH = {
    "T01": "同一 label 键被定义多次",
    "T02": "ref 指向的 label 不存在",
    "T03": "label 定义后没有任何 ref 引用",
    "T04": "cite 键在 .bib 里找不到",
    "T05": ".bib 条目未被正文引用",
    "T06": "figure/table 环境里没有 caption",
    "T07": "环境 begin/end 不配对",
    "T08": "花括号不配对",
    "T09": "includegraphics 指向的文件不存在",
    "T10": "subsection 出现在首个 section 之前",
    "T11": "表格列数与列格式声明不一致",
    "T12": "数学定界符不闭合",
    "T13": "浮动体内的 label 写在 caption 之前（或星号数学环境里带 label）",
    "T14": "bib 条目缺必填字段",
    "T15": "bib 键重复",
    "T16": "模板必填项缺失",
    "T17": "参考文献资源缺失（\\bibliography 指向的文件找不到）",
    "T18": "主文件结构缺项（documentclass/document 环境）",
    "T19": "编译日志报未定义引用（undefined citation）",
    "T20": "保留码（当前版本无产出点）",
}
DECISIONS = ("已改", "需作者决定", "环境缺失", "仅提示")


def _utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8-sig", errors="replace")


def sha16(data: str | bytes) -> str:
    b = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(b).hexdigest()[:16]


def is_junk(rel: str) -> bool:
    low = rel.lower()
    return low.endswith(JUNK) or "__pycache__" in low


def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def copy_sources(src: Path, dst: Path) -> list[str]:
    """把工程源码拷到 dst（跳过编译中间产物与工作目录）。返回拷了哪些文件。"""
    wrote: list[str] = []
    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in SRC_SUFFIX:
            continue
        rel = p.relative_to(src).as_posix()
        if is_junk(rel):
            continue
        try:
            if p.stat().st_size > 20 * 1024 * 1024:
                continue
        except OSError:
            continue
        q = dst / rel
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, q)
        wrote.append(rel)
    return wrote


def snapshot(src: Path, dst: Path, excludes: list[Path] | None = None) -> list[str]:
    """把目录原样拷一份（跳过编译中间产物）。"""
    excl = [e.resolve() for e in (excludes or [])]
    wrote: list[str] = []
    for p in sorted(src.rglob("*")):
        if not p.is_file():
            continue
        rp = p.resolve()
        if any(str(rp).startswith(str(e)) for e in excl):
            continue
        rel = p.relative_to(src).as_posix()
        if is_junk(rel):
            continue
        try:
            if p.stat().st_size > 20 * 1024 * 1024:
                continue
        except OSError:
            continue
        q = dst / rel
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, q)
        wrote.append(rel)
    return sorted(wrote)


def unified_diff(orig: dict[str, str], new: dict[str, str]) -> str:
    chunks = []
    for rel in sorted(set(orig) | set(new)):
        a, b = orig.get(rel, ""), new.get(rel, "")
        if a == b:
            continue
        chunks.append("".join(difflib.unified_diff(
            a.splitlines(keepends=True), b.splitlines(keepends=True),
            fromfile=f"a/{rel}", tofile=f"b/{rel}", n=2)))
    return "".join(chunks) or "（无差异：改后稿与原稿一致）\n"


def load_baseline() -> dict:
    """同输入对照：读 examples/baseline/benchmark_两案.json 的 single 案（白模 vs 本 Skill）。"""
    try:
        data = json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"来源": None, "说明": f"未加载（{type(exc).__name__}）"}
    case = (data.get("逐案") or {}).get("single") or {}
    if not case:
        return {"来源": None, "说明": "未加载（benchmark 里没有 single 案）"}
    return {"来源": "examples/baseline/benchmark_两案.json（同输入单文件案，2026-12-01 实测）",
            "白模": case.get("白模"), "本Skill": case.get("Skill"),
            "口径": data.get("口径")}


# ---------------------------------------------------------------- 工程与事实
def load_project(root: Path, main_hint: str | None = None) -> dict:
    """识别工程并把每个文件读成文本。返回 info + files/bibs（list of (rel, text)）。"""
    info = projectmod.discover(root, main_hint)
    files = [(f["rel"], read(root / f["rel"])) for f in info.get("files") or []]
    bibs = [(b["rel"], read(root / b["rel"])) for b in info.get("bibs") or []]
    return {"info": info, "files": files, "bibs": bibs}


FIG_RE = re.compile(r"\\begin\{(figure|table)\*?\}")
IMG_EXTS = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps")


def _img_exists(name: str, root: Path, rel_dir: Path, gp: list[str]) -> bool:
    p = Path(name)
    bases = [p] if p.is_absolute() else [root / rel_dir / name, root / name] + \
        [root / g / name for g in gp]
    for b in bases:
        for ext in IMG_EXTS:
            cand = b if (not ext or b.suffix.lower() == ext) else b.with_suffix(ext)
            if cand.is_file():
                return True
    return False


def _mask_comments(txt: str) -> str:
    """把 % 注释抹成空格（保换行与行号），避免把注释里的旧命令当事实。"""
    out = []
    for ln in txt.split("\n"):
        i, cut = 0, len(ln)
        while True:
            i = ln.find("%", i)
            if i < 0:
                break
            k, nb = i - 1, 0
            while k >= 0 and ln[k] == "\\":
                nb += 1
                k -= 1
            if nb % 2 == 0:
                cut = i
                break
            i += 1
        out.append(ln[:cut] + " " * (len(ln) - cut))
    return "\n".join(out)


def figure_inventory(files: list[tuple[str, str]], root: Path, gp: list[str]) -> list[dict]:
    """图表清单：只记事实（类型、文件:行、label、有无 caption、图文件在不在）。不判好坏。"""
    rows: list[dict] = []
    for rel, raw in files:
        txt = _mask_comments(raw)
        for m in FIG_RE.finditer(txt):
            env = m.group(1)
            line = txt.count("\n", 0, m.start()) + 1
            end = txt.find("\\end{" + env, m.end())
            body = txt[m.end(): end if end > 0 else m.end() + 600]
            lab = re.search(r"\\label\{([^}]*)\}", body)
            cap = re.search(r"\\caption\s*[\{\[]", body)
            img = re.search(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", body)
            rows.append({"类型": env, "位置": f"{rel}:{line}",
                         "label": lab.group(1) if lab else None,
                         "有caption": bool(cap),
                         "图文件": img.group(1) if img else None,
                         "图文件存在": (None if not img else
                                     _img_exists(img.group(1), root, Path(rel).parent, gp))})
    return rows


def run_check(proj: dict, root: Path) -> dict:
    info = proj["info"]
    main_rel = info.get("main") or (proj["files"][0][0] if proj["files"] else None)
    return texcheck.check_project(proj["files"], proj["bibs"], root, main_rel,
                                  PKG_ROOT, info.get("graphicspath") or [])


def md_figures(inv: list[dict]) -> str:
    L = ["", "## 图表清单（事实，不判好坏）", ""]
    if not inv:
        L.append("原稿里没有 figure/table 环境。")
        return "\n".join(L) + "\n"
    L += ["| 类型 | 位置 | label | 有 caption | 图文件 | 图文件存在 |", "|-|-|-|-|-|-|"]
    for r in inv:
        L.append(f"| {r['类型']} | `{r['位置']}` | {r['label'] or '—'} | "
                 f"{'是' if r['有caption'] else '否'} | {r['图文件'] or '—'} | "
                 f"{'—' if r['图文件存在'] is None else ('是' if r['图文件存在'] else '否')} |")
    L += ["", "图/表缺 caption、缺图文件这两类，静态检查会分别报 `T06` / `T09`；"
              "本表只是把位置列出来，处置照 `prompts/case_table.md` 案例05、案例06。", ""]
    return "\n".join(L)


def md_project(info: dict, files: dict[str, str]) -> str:
    L = ["# 工程结构（work/project.md）", "",
         "本文件由 `run.py --stage evidence` 生成，只放事实，不含结论与改法。", "",
         "| 项 | 值 |", "|-|-|",
         f"| 主文件 | `{info.get('main')}` |",
         f"| 文档类 | `{(info.get('documentclass') or {}).get('name')}` "
         f"（选项 `{(info.get('documentclass') or {}).get('options') or '无'}`，"
         f"第 {(info.get('documentclass') or {}).get('line')} 行） |",
         f"| 引擎 | `{info.get('engine')}`（{info.get('engine_reason')}） |",
         f"| 文献库 | {', '.join('`' + b['rel'] + '`' for b in info.get('bibs') or []) or '（无）'} |",
         f"| graphicspath | {info.get('graphicspath') or '（无）'} |",
         f"| 规模 | {info['stats']['n_in_tree']} 个 .tex、{info['stats']['n_lines']} 行、"
         f"{info['stats']['bytes']} B；{info['stats']['n_bibs']} 个 .bib |", "",
         "## 文件树（按主文件展开）", "",
         "| 文件 | 角色 | 行数 | 字节 |", "|-|-|-|-|"]
    for f in info.get("files") or []:
        L.append(f"| `{f['rel']}` | {f['role']} | {f['lines']} | {f['bytes']} |")
    if info.get("skipped_tex"):
        L += ["", "未被主文件引入的 .tex（不在检查范围）："
              + "、".join(f"`{s}`" for s in info["skipped_tex"])]
    L += ["", "## 导言区宏包", ""]
    pk = info.get("packages") or []
    L.append("、".join(f"`{p['name']}`" for p in pk) if pk else "（无 usepackage）")
    L += ["", "## 每份源码的行数与哈希", "", "| 文件 | 行 | 字节 | sha256 前 16 |", "|-|-|-|-|"]
    for rel, txt in files.items():
        L.append(f"| `{rel}` | {len(txt.splitlines())} | "
                 f"{len(txt.encode('utf-8'))} | `{sha16(txt)}` |")
    L += ["", "## 怎么用这份材料", "",
          "1. 逐条读 `work/defects.md` 的缺陷，到上表对应的文件里看原行。",
          "2. 每条的改法照 `prompts/case_table.md`；表里没有的情形按题面与原文自己判。",
          "3. 改文件只改 `work/seed/` 下的副本，不改 `/input`。", ""]
    return "\n".join(L)


def md_defects(check: dict, build: dict | None, info: dict,
               files: dict[str, str] | None = None) -> str:
    files = files or {}
    probs = check.get("problems") or []
    L = ["# 缺陷清单（work/defects.md）", "",
         "本文件由 `run.py --stage evidence` 生成：每条只写「查到了什么」，"
         "不写哪条该修、怎么修——那是你的事。", "",
         f"- 原稿共 **{len(probs)}** 条：error {check.get('n_error', 0)} / "
         f"warn {check.get('n_warn', 0)} / info {check.get('n_info', 0)}",
         f"- 位置格式统一为 `文件:行`，与 `work/seed/` 里的行号一致", "",
         "## 静态检查逐条", "",
         "| # | 码 | 严重度 | 位置 | 事实 | 原行 |", "|-|-|-|-|-|-|"]
    for i, p in enumerate(probs, 1):
        ln = p.get("line")
        src = files.get(str(p.get("file"))) or ""
        raw = (src.splitlines()[ln - 1].strip() if (src and isinstance(ln, int)
                                                    and 0 < ln <= len(src.splitlines())) else "")
        L.append(f"| {i} | {p.get('code')} | {p.get('severity')} | "
                 f"`{p.get('file')}:{ln}` | {CODE_ZH.get(p.get('code'), '')}："
                 f"{p.get('detail')} | `{raw[:120]}` |")
    if not probs:
        L.append("| — | — | — | — | 静态检查没有报出问题 | — |")
    L += ["", "## 原稿编译结果（事实）", ""]
    if not build:
        L.append("- 未编译（`--no-compile` 或调用方跳过）。")
    elif build.get("skipped") == "no_tex_distribution":
        L.append(f"- 本机没有 TeX 发行版（`{build.get('engine')}` 与 latexmk 都找不到），未编译。")
    elif build.get("skipped") == "compile_failed":
        L.append(f"- 编译跑过但失败：引擎 `{build.get('engine')}`、returncode={build.get('returncode')}、"
                 f"解析到 error {build.get('n_errors')} 条、warning {build.get('n_warnings')} 条。")
    elif build.get("skipped") == "no_compile":
        L.append("- 调用方给了 `--no-compile`，本次未编译。")
    else:
        L.append(f"- 引擎 `{build.get('engine')}`，returncode={build.get('returncode')}，"
                 f"error {build.get('n_errors')} 条、warning {build.get('n_warnings')} 条")
    errs = (build or {}).get("errors") or []
    if errs:
        L += ["", "| # | 文件:行 | 类型 | 消息 |", "|-|-|-|-|"]
        for i, e in enumerate(errs[:20], 1):
            L.append(f"| {i} | `{e.get('file')}:{e.get('line')}` | "
                     f"{e.get('kind')} | `{(e.get('message') or '')[:110]}` |")
    L += ["", "## 要交的东西", "",
          "1. 改 `work/seed/` 里的 `.tex`（不要改 `/input`）。",
          "2. 写 `work/review.md`：自报状态 + 逐条处置 + 表外情形（格式见 SKILL.md 第 4 步）。",
          "3. 回跑 `python run.py --stage finalize ...`，看 `体检` 里的未处置与残留。", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- review 解析
def _section(text: str, name: str) -> str:
    m = re.search(r"^##\s*" + re.escape(name) + r"\s*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    n = re.search(r"^##\s", rest, re.M)
    return rest[:n.start()] if n else rest


def _md_rows(body: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for ln in body.splitlines():
        s = ln.strip()
        if not s.startswith("|") or s.startswith("|-") or re.match(r"^\|[\s\-:|]+\|?$", s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r"[\s:\-]*", c) for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows and _looks_header(rows[0]) else rows


def _looks_header(cells: list[str]) -> bool:
    joined = "".join(cells)
    return any(k in joined for k in ("位置", "段号", "码", "决定", "情形", "依据")) and not re.search(r"\.tex:\d", joined)


def _clean(s: str) -> str:
    return (s or "").strip().strip("`").strip()


def parse_review(text: str) -> dict:
    st = _section(text, "自报状态")
    m = re.search(r"状态\s*[：:]\s*([A-Za-z_]+)", st)
    status = (m.group(1).lower() if m else None)
    m = re.search(r"理由\s*[：:]\s*(.+)", st)
    reason = (m.group(1).strip() if m else "")
    disp = []
    for cells in _md_rows(_section(text, "逐条处置")):
        if len(cells) < 3:
            continue
        pos = _clean(cells[0])
        mm = re.search(r"([\w./\\\-]+\.(?:tex|bib|cls|sty))\s*[:：]\s*(\d+)", pos)
        if not mm:
            continue
        disp.append({
            "pos": pos, "file": mm.group(1), "line": int(mm.group(2)),
            "code": _clean(cells[1]) if len(cells) > 1 else "",
            "decision": _clean(cells[2]) if len(cells) > 2 else "",
            "after": _clean(cells[3]) if len(cells) > 3 else "",
            "basis": _clean(cells[4]) if len(cells) > 4 else "",
        })
    outside = []
    for cells in _md_rows(_section(text, "表外情形")):
        if len(cells) >= 3:
            outside.append({"pos": _clean(cells[0]), "case": _clean(cells[1]),
                            "how": _clean(cells[2]),
                            "basis": _clean(cells[3]) if len(cells) > 3 else ""})
    return {"found": bool(st or disp), "status": status, "reason": reason,
            "dispositions": disp, "outside": outside}


def _box_warnings(build: dict | None) -> dict:
    """从编译日志数版式溢出警告（不是视觉比对，只是日志里的客观计数）。"""
    p = (build or {}).get("log_path")
    txt = read(Path(p)) if (p and Path(p).is_file()) else ""
    return {"Overfull_hbox": len(re.findall(r"Overfull \\hbox", txt)),
            "Underfull_hbox": len(re.findall(r"Underfull \\hbox", txt)),
            "Overfull_vbox": len(re.findall(r"Overfull \\vbox", txt)),
            "口径": "从编译日志数出来的版式溢出警告；不做像素级视觉比对"}


def pdf_facts(pdf_path: Path | None) -> dict | None:
    """从编译产物 PDF 里量事实（未定义标记、出界文本、空白页、图对象、页数）。"""
    if not pdf_path or not Path(pdf_path).is_file():
        return None
    try:
        if str(PKG_ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(PKG_ROOT / "scripts"))
        import pdfcheck  # 同包脚本
        return pdfcheck.check(Path(pdf_path))
    except Exception as e:  # pypdf 缺失或 PDF 读不动：降级并写清原因
        return {"未做": f"{type(e).__name__}: {e}",
                "口径": "缺 pypdf 或 PDF 不可读，未量"}


def _flesch(words: list[str], sents: list[str]) -> float | None:
    """Flesch 可读性（英文）：206.835 - 1.015·W/S - 84.6·Syl/W。只作受众参考。"""
    if not words or not sents:
        return None
    syl = 0
    for w in words:
        w = w.lower()
        n = len(re.findall(r"[aeiouy]+", w))
        if w.endswith("e") and n > 1:
            n -= 1
        syl += max(n, 1)
    return round(206.835 - 1.015 * (len(words) / len(sents)) - 84.6 * (syl / len(words)), 1)


def genre_facts(files: list[tuple[str, str]], info: dict, pdff: dict | None) -> dict:
    """体裁与格式的事实清单：只数，不判。摘要/关键词/章节/文献/语言/篇幅。"""
    body = "\n".join(t for _, t in files)
    plain = re.sub(r"(?<!\\)%.*", "", body)
    plain = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", plain)
    words = re.findall(r"[A-Za-z][A-Za-z\-']+", plain)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", plain))
    sents = [s for s in re.split(r"[.!?。！？]\s*", plain) if s.strip()]
    abs_m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", body, re.S)
    secs = re.findall(r"\\(section|chapter|subsection)\*?\{", body)
    cites = re.findall(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])?\{([^}]*)\}", body)
    return {
        "文档类": (info.get("documentclass") or {}).get("name"),
        "摘要": {"存在": bool(abs_m),
                 "字符数": (len(abs_m.group(1).strip()) if abs_m else 0),
                 "句数": (len([s for s in re.split(r"[.!?。！？]", abs_m.group(1)) if s.strip()])
                          if abs_m else 0)},
        "关键词": {"存在": bool(re.search(r"\\keywords?\s*\{|\\begin\{keyword", body))},
        "章节标记数": {"section": secs.count("section"), "chapter": secs.count("chapter"),
                       "subsection": secs.count("subsection")},
        "引用": {"cite 处数": len(cites),
                 "去重引用键数": len({k.strip() for c in cites for k in c.split(",")})},
        "正文": {"英文词数": len(words), "中文字符数": cjk, "句数": len(sents),
                 "平均句长(词)": (round(len(words) / len(sents), 1) if sents else None),
                 "第一人称次数": len(re.findall(r"\b(we|our|us|i|my)\b", plain, re.I)),
                 "可读性(Flesch)": _flesch(words, sents),
                 "被动语态估计": len(re.findall(r"\b(?:was|were|is|are|be|been|being)\s+\w+ed\b",
                                          plain, re.I))},
        "篇幅": {"页数": (pdff or {}).get("页数"), "字符数(PDF)": (pdff or {}).get("字符数")},
        "口径": "只数事实（正则去命令后统计），不判体裁与受众是否合适；判断归调用方模型",
    }


def xdistro_check(root: Path, main_rel: str) -> dict | None:
    """第二发行版核对：找到 tectonic 就编一次改后稿，只报结果，不影响 status。"""
    exe = shutil.which("tectonic") or os.environ.get("TECTONIC")
    if not exe or not Path(exe).is_file():
        return None
    import subprocess
    tmp = Path(os.environ.get("TEMP") or ".") / f"xdistro-{os.getpid()}"
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.update({"TMP": str(tmp), "TEMP": str(tmp),
                    "TECTONIC_CACHE_DIR": str(tmp / "cache"),
                    "XDG_CACHE_HOME": str(tmp / "xdg")})
        (tmp / "cache").mkdir(exist_ok=True)
        (tmp / "xdg").mkdir(exist_ok=True)
        r = subprocess.run([exe, "-X", "compile", main_rel, "--outdir", str(tmp),
                            "--keep-logs"], cwd=str(root), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=900,
                           env=env)
        log = (r.stdout or "") + (r.stderr or "")
        return {"发行版": "tectonic", "returncode": r.returncode,
                "pdf_produced": bool(list(tmp.glob("*.pdf"))),
                "log_tail": log.strip().splitlines()[-6:],
                "口径": "第二发行版只做一次编译，验证同一份源码在另一发行版下也能产出 PDF"}
    except Exception as e:
        return {"发行版": "tectonic", "returncode": None, "pdf_produced": False,
                "error": f"{type(e).__name__}: {e}"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _readable(rel: str, root: Path) -> bool:
    try:
        with open(root / rel, "rb") as f:
            f.read(1)
        return True
    except PermissionError:
        return False
    except OSError:
        return True


# ---------------------------------------------------------------- evidence 段
def stage_evidence(args, t0: float) -> int:
    src = Path(args.input).resolve() if args.input else (Path(args.tex).resolve().parent if args.tex else Path(".").resolve())
    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    case = {}
    cj = src / "case.json"
    if cj.is_file():
        try:
            case = json.loads(cj.read_text(encoding="utf-8-sig"))
        except ValueError:
            case = {}
    case_id = case.get("case_id") or case.get("id") or args.case_id or src.name

    # 先扫可读性：有 .tex 读不到就拒答，不让它把识别过程打断
    tex_all = sorted(p for p in src.rglob("*.tex") if p.is_file())
    unreadable = [p.relative_to(src).as_posix() for p in tex_all
                  if not _readable(p.relative_to(src).as_posix(), src)]
    if tex_all and unreadable:
        write_json(out / "result.json", {
            "case_id": case_id, "status": "refused",
            "status_reason": f"输入里 {len(unreadable)} 个 .tex 读不到（PermissionError），拒答",
            "gaps": ["权限不足：以下工程文件读不到：" + "、".join(unreadable[:6])],
            "uncertainty": ["没有可读源码，未做任何判断"],
            "异常处置": [{"code": "E05", "类型": "权限不足",
                          "触发条件": "读取工程文件抛 PermissionError",
                          "观测": "、".join(unreadable[:10]), "命中": True,
                          "处置": "拒答并列出不可读路径"}],
            "运行状态": {"status": "refused", "reason": "输入不可读",
                         "handover": {"不可读": unreadable[:20], "看哪": ["missing_input.md"]},
                         "归谁写": "脚本按事实判拒答（没有可判断的材料时）"},
            "deliverables": [], "stats": {"elapsed_s": round(time.time() - t0, 2)}})
        (out / "missing_input.md").write_text(
            "# 拒答：输入不可读\n\n- 不可读文件：" + "、".join(unreadable) +
            "\n- 需要：把这些文件的读权限打开后重跑\n", encoding="utf-8")
        print(json.dumps({"ok": False, "stage": "evidence", "status": "refused",
                          "error": "工程文件读不到（权限不足）", "files": len(unreadable)},
                         ensure_ascii=False))
        return 1

    proj = load_project(src, args.main)
    info = proj["info"]
    if not info.get("main"):
        write_json(out / "result.json", {
            "case_id": case_id, "status": "blocked",
            "gaps": ["输入目录里没有可识别的 .tex 主文件"],
            "uncertainty": ["没有源码，后续两段都无从执行"],
            "deliverables": [], "stats": {"elapsed_s": round(time.time() - t0, 2)}})
        (out / "missing_input.md").write_text(
            "# 缺输入\n\n需要含 `.tex` 的工程目录（可带 `.bib` 与图片）。\n", encoding="utf-8")
        print(json.dumps({"ok": False, "stage": "evidence", "status": "blocked",
                          "error": "没有 .tex 主文件"}, ensure_ascii=False))
        return 1

    check = run_check(proj, src)

    build = None
    if not args.no_compile:
        build = buildmod.run_build(src, info["main"], work / "build_original",
                                   info.get("engine") or "pdflatex")
        write_json(work / "build_original.json", build)

    # 模型就地在 work/seed/ 改
    seed = work / "seed"
    if seed.exists():
        shutil.rmtree(seed)
    wrote = copy_sources(src, seed)

    files_dict = dict(proj["files"])
    inv0 = figure_inventory(proj["files"], src, info.get("graphicspath") or [])
    write_json(work / "figures.json", inv0)
    (work / "project.md").write_text(md_project(info, files_dict) + md_figures(inv0),
                                     encoding="utf-8")
    (work / "defects.md").write_text(md_defects(check, build, info, dict(proj["files"])),
                                     encoding="utf-8")
    write_json(work / "project.json", info)
    write_json(work / "defects.json", {"case_id": case_id,
                                       "problems": check.get("problems") or [],
                                       "counts": check.get("counts") or {},
                                       "n_problems": check.get("n_problems"),
                                       "n_error": check.get("n_error"),
                                       "n_warn": check.get("n_warn"),
                                       "n_info": check.get("n_info")})
    print(json.dumps({"ok": True, "stage": "evidence", "status": "awaiting_model_output",
                      "case_id": case_id, "main": info["main"],
                      "defects": len(check.get("problems") or []),
                      "files_in_seed": len(wrote),
                      "figures": len(inv0),
                      "compile_baseline": (None if not build else
                                           {"skipped": build.get("skipped"),
                                            "n_errors": build.get("n_errors"),
                                            "n_warnings": build.get("n_warnings")}),
                      "materials": [str(work / "project.md"), str(work / "defects.md")],
                      "seed": str(seed)}, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- finalize 段
def _status_mismatch(status: str | None, n_residue_error: int, n_uncovered: int,
                     n_unverifiable: int, compile_ok: bool | None) -> bool:
    if status != "success":
        return False
    return bool(n_residue_error or n_uncovered or n_unverifiable or compile_ok is False)


EXC_RULES = (
    ("E01", "缺宏包", r"File [`'\"]([^'\"]+?)\.sty['\"] not found|LaTeX Error: File [`'\"]([^'\"]+?)\.sty"),
    ("E02", "缺字体", r"Font .{0,80}?not found|fontspec error|font .{0,60}?cannot be found"),
    ("E03", "模板类缺失", r"File [`'\"]([^'\"]+?)\.cls['\"] not found|LaTeX Error: File [`'\"]([^'\"]+?)\.cls"),
)


def exception_scan(build: dict | None, files: list[tuple[str, str]], root: Path) -> list[dict]:
    """题面点名的五类异常，按事实记命中/未命中 + 观测。处置由模型的处置表给，脚本不写。"""
    text = ""
    if build:
        text = "\n".join([str(build.get("log_tail") or "")] +
                         [str(e.get("message") or "") for e in (build.get("errors") or [])])
    rows: list[dict] = []
    for code, name, pat in EXC_RULES:
        m = re.search(pat, text) if text else None
        rows.append({"code": code, "类型": name,
                     "触发条件": "修复稿编译日志出现对应原句",
                     "观测": (m.group(0)[:120] if m else
                              (f"未出现（日志 {len(text)} 字符）" if text else "未编译，无日志")),
                     "命中": bool(m),
                     "处置": "见 work/review.md 处置表" if m else "未命中"})
    n_casc = (build or {}).get("n_cascades")
    rows.append({"code": "E04", "类型": "报错级联",
                 "触发条件": "build.n_cascades > 0",
                 "观测": f"n_cascades={n_casc}",
                 "命中": bool(n_casc),
                 "处置": "先修首条再重编" if n_casc else "未命中"})
    denied: list[str] = []
    for rel, _ in files:
        try:
            with open(root / rel, "rb") as f:
                f.read(1)
        except PermissionError:
            denied.append(rel)
        except OSError:
            pass
    rows.append({"code": "E05", "类型": "权限不足",
                 "触发条件": "读取工程文件抛 PermissionError",
                 "观测": ("；".join(denied) if denied else f"读入 {len(files)} 个文件，无不可读"),
                 "命中": bool(denied),
                 "处置": "记路径，不猜内容" if denied else "未命中"})
    return rows


def _compile_summary(b: dict | None) -> dict | None:
    """把 build.py 的产物翻成三态：pass / fail / skip。只看事实，不判好坏。"""
    if not b:
        return None
    skipped = b.get("skipped")
    if skipped in ("no_tex_distribution", "no_compile"):
        state = "skip"
    elif (b.get("n_errors") or 0) > 0 or not b.get("pdf_produced"):
        state = "fail"
    else:
        state = "pass"
    return {"state": state, "ok": state == "pass", "skipped": skipped,
            "engine": b.get("engine"), "returncode": b.get("returncode"),
            "n_errors": b.get("n_errors"), "n_warnings": b.get("n_warnings"),
            "pages": b.get("pages"), "pdf_produced": b.get("pdf_produced"),
            "rounds": len(b.get("rounds") or []),
            "rule": "pass = n_errors=0 且日志报出 PDF；fail = 有 error 或没产出 PDF；"
                    "skip = 本机没有 TeX 或调用方给了 --no-compile"}


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


ENGINES = ("pdflatex", "xelatex", "lualatex")


def compile_matrix(root: Path, main_rel: str, work: Path, preferred: str | None) -> tuple[list[dict], dict | None]:
    """按「先试识别出的引擎，再试其余」顺序编一遍，返回矩阵与第一份 0 error 且有 PDF 的结果。

    引擎相关的错（fontspec 要 XeTeX/LuaTeX、CJK 要 XeLaTeX）只有换引擎才暴露；
    矩阵把每条路的 rc/error/页数记下来，谁成功用谁，失败的写进 gaps。
    """
    order: list[str] = []
    if preferred in ENGINES:
        order.append(preferred)
    order += [e for e in ENGINES if e not in order]
    rows: list[dict] = []
    for e in order:
        b = buildmod.run_build(root, main_rel, work / f"build_{e}", e)
        rows.append({"engine": e, "returncode": b.get("returncode"),
                     "n_errors": b.get("n_errors"), "n_warnings": b.get("n_warnings"),
                     "pdf_produced": bool(b.get("pdf")), "pages": b.get("pages"),
                     "skipped": b.get("skipped"),
                     "seconds": (b.get("rounds") or [{}])[0].get("seconds")})
        if b.get("pdf") and (b.get("n_errors") or 0) == 0:
            return rows, b
    return rows, None


def stage_finalize(args, t0: float) -> int:
    src = Path(args.input).resolve() if args.input else (Path(args.tex).resolve().parent if args.tex else Path(".").resolve())
    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    case, case_id = {}, args.case_id or src.name
    cj = src / "case.json"
    if cj.is_file():
        try:
            case = json.loads(cj.read_text(encoding="utf-8-sig"))
            case_id = case.get("case_id") or case.get("id") or case_id
        except ValueError:
            pass

    proj = load_project(src, args.main)
    info = proj["info"]
    if not info.get("main"):
        print(json.dumps({"ok": False, "stage": "finalize", "status": "blocked",
                          "error": "没有 .tex 主文件"}, ensure_ascii=False))
        return 1

    seed = work / "seed"
    review_path = work / "review.md"
    review_txt = read(review_path) if review_path.is_file() else ""
    review = parse_review(review_txt)
    defects0 = json.loads(read(work / "defects.json")) if (work / "defects.json").is_file() else {}
    problems0 = defects0.get("problems") or []
    inv0 = (json.loads(read(work / "figures.json"))
            if (work / "figures.json").is_file() else [])
    fixed_root = seed if seed.is_dir() and any(seed.rglob("*.tex")) else None

    base = {"case_id": case_id, "skill_version": VERSION,
            "output_contract": {}, "deliverables": []}

    if not fixed_root:
        base.update({"status": "blocked",
                     "status_reason": "没有 work/seed/ 下的改后稿：先跑 --stage evidence，再由模型改 work/seed/",
                     "gaps": ["没有改后稿：脚本不代改"], "uncertainty": ["未收到模型改动"],
                     "stats": {"elapsed_s": round(time.time() - t0, 2)}})
        _echo_contract(case, base, {})
        write_json(out / "result.json", base)
        print(json.dumps({"ok": True, "stage": "finalize",
                          "status": "awaiting_model_output", "defects": len(problems0)},
                         ensure_ascii=False))
        return 0

    fixed_proj = load_project(fixed_root, None)
    finfo = fixed_proj["info"]
    if not finfo.get("main"):
        finfo["main"] = info["main"]
        fixed_proj["files"] = [(rel, read(fixed_root / rel)) for rel, _ in proj["files"]]
        fixed_proj["bibs"] = [(rel, read(fixed_root / rel)) for rel, _ in proj["bibs"]]
    check2 = run_check(fixed_proj, fixed_root)
    fixed_build = None
    matrix: list[dict] = []
    if not args.no_compile:
        matrix, fixed_build = compile_matrix(
            fixed_root, finfo.get("main") or info["main"], work,
            finfo.get("engine") or info.get("engine"))
        write_json(work / "build_matrix.json", matrix)
        if fixed_build:
            write_json(work / "build_fixed.json", fixed_build)

    orig_build = None
    if (work / "build_original.json").is_file():
        orig_build = json.loads(read(work / "build_original.json"))

    fixed_texts = dict(fixed_proj["files"])
    fixed_all = "\n".join(fixed_texts.values())
    fixed_norm = _normalize(fixed_all)

    # 对账 1：原稿每条缺陷有没有落脚
    rows = review["dispositions"]
    covered = {(r["file"].split("/")[-1], r["line"]) for r in rows}
    uncovered = [p for p in problems0
                 if (str(p.get("file", "")).split("/")[-1], p.get("line")) not in covered]
    # 对账 2：写「已改」的行，改后片段能不能在改后稿里找到
    changed_rows = [r for r in rows if r["decision"].startswith("已改")]
    unverifiable = [r for r in changed_rows
                    if r["after"] and _normalize(r["after"]) not in fixed_norm]

    resid = check2.get("problems") or []
    resid_err = [p for p in resid if p.get("severity") == "error"]
    comp_orig = _compile_summary(orig_build)
    comp_fixed = _compile_summary(fixed_build)
    if matrix and not fixed_build:
        comp_fixed = {"state": "fail", "ok": False, "skipped": None,
                      "n_errors": min((r.get("n_errors") or 0) for r in matrix),
                      "rule": "三个引擎都没产出 0 error 的 PDF，见 编译矩阵"}
    compile_ok = (None if not comp_fixed or comp_fixed["state"] == "skip"
                  else comp_fixed["state"] == "pass")
    mismatch = _status_mismatch(review["status"], len(resid_err), len(uncovered),
                               len(unverifiable), compile_ok)

    # 落盘
    out_fixed_dir = out / "fixed"
    if out_fixed_dir.exists():
        shutil.rmtree(out_fixed_dir)
    wrote = snapshot(fixed_root, out_fixed_dir)
    main_rel = finfo.get("main") or info["main"]
    out_main = out / "fixed.tex"
    if (fixed_root / main_rel).is_file():
        shutil.copyfile(fixed_root / main_rel, out_main)
    pdf = None
    gaps_pdf = ""
    if (fixed_build and fixed_build.get("pdf") and Path(fixed_build["pdf"]).is_file()
            and (fixed_build.get("n_errors") or 0) == 0 and fixed_build.get("pdf_produced")):
        pdf = out / "fixed.pdf"
        shutil.copyfile(fixed_build["pdf"], pdf)
    elif fixed_build and fixed_build.get("pdf"):
        gaps_pdf = (f"编译有 {fixed_build.get('n_errors')} 条 error，按口径不落 fixed.pdf"
                    f"（日志里的 PDF 留在 {fixed_build.get('pdf')}）")
    else:
        gaps_pdf = ""
    (out / "changes.md").write_text(_changes_md(review, uncovered, unverifiable, problems0),
                                    encoding="utf-8")
    (out / "fixed.diff").write_text(
        unified_diff({rel: read(src / rel) for rel, _ in proj["files"] if (src / rel).is_file()},
                     {rel: txt for rel, txt in fixed_proj["files"]}),
        encoding="utf-8")
    write_json(out / "checks.json", {"original": problems0, "fixed": resid,
                                     "counts_original": defects0.get("counts"),
                                     "counts_fixed": check2.get("counts"),
                                     "ok": check2.get("ok")})
    if fixed_build is not None:
        write_json(out / "build.json", fixed_build)
        (out / "toolchain.json").write_text(
            json.dumps(fixed_build.get("toolchain") or {}, ensure_ascii=False, indent=1),
            encoding="utf-8")

    bytes_before = len((src / main_rel).read_text(encoding="utf-8", errors="replace").encode("utf-8")) \
        if (src / main_rel).is_file() else 0
    bytes_after = len((fixed_root / main_rel).read_text(encoding="utf-8", errors="replace").encode("utf-8")) \
        if (fixed_root / main_rel).is_file() else 0
    gaps: list[str] = []
    if gaps_pdf:
        gaps.append(gaps_pdf)
    if uncovered:
        gaps.append(f"未处置：{len(uncovered)} 条原稿缺陷在 work/review.md 里没有对应行"
                    "（" + "、".join(f"{p.get('file')}:{p.get('line')}" for p in uncovered[:6]) + "）")
    if unverifiable:
        gaps.append(f"改后片段找不到：{len(unverifiable)} 条「已改」的片段在改后稿里逐字找不到"
                    "（" + "、".join(f"{r['file']}:{r['line']}" for r in unverifiable[:6]) + "）")
    for p in resid_err[:6]:
        gaps.append(f"残留：`{p.get('file')}:{p.get('line')}` {p.get('code')} {p.get('detail')}")
    if not review["found"]:
        gaps.append("没有 work/review.md：状态无法取自模型，按 blocked 处理")
    if args.no_compile:
        gaps.append("未编译（`--no-compile`）：编译得通这一项目前无证据")
    if fixed_build and fixed_build.get("skipped"):
        gaps.append(f"未编译：{fixed_build.get('skipped')}；编译得通这一项目前无证据")
    if review["status"] is None and review["found"]:
        gaps.append("work/review.md 里没有「状态：success|partial|blocked」一行")

    # 题面点名的五类异常：只按事实记「命中/未命中 + 观测」，处置由模型的处置表给
    exc_rows = exception_scan(fixed_build, fixed_proj["files"], fixed_root)
    for _e in exc_rows:
        if _e["命中"]:
            gaps.append(f"异常:{_e['code']} {_e['类型']}：{_e['观测']}；处置=见 work/review.md 处置表")
    exception_hits = [e for e in exc_rows if e["命中"]]

    status = review["status"] or "blocked"
    reason = review["reason"] or ("未在 work/review.md 写自报状态；状态不归脚本判"
                                  if review["found"] else "没有 work/review.md；状态不归脚本判")

    # 编译产物核对：PDF 里量事实（版式出界、未定义标记、空白页、图对象）
    fixed_pdf = Path(fixed_build["pdf"]) if (fixed_build and fixed_build.get("pdf")) else None
    pdff = pdf_facts(fixed_pdf)
    gen = genre_facts(fixed_proj["files"], finfo, pdff)
    xd = xdistro_check(fixed_root, finfo.get("main") or info["main"]) \
        if not args.no_compile else None
    if pdff and pdff.get("未定义标记数"):
        gaps.append(f"PDF 核对：{pdff['未定义标记数']} 处未定义标记（?? / [?]），引用或文献没解析"
                    "；样例见 result.json.PDF核对.未定义标记样例")
    if pdff and pdff.get("出界文本数"):
        gaps.append(f"PDF 核对：{pdff['出界文本数']} 处文本出界（版心外），照样例改表格列宽或断词")
    if pdff and pdff.get("空白页"):
        gaps.append(f"PDF 核对：空白页 {pdff['空白页']}")
    for _p in (pdff or {}).get("浮动体位置问题") or []:
        gaps.append(f"浮动体位置：{_p['浮动体']} 排错位置（{_p['问题']}）；"
                    "改浮动参数把 caption 放回首次引用之后、References 之前")
    if xd and xd.get("returncode") not in (0, None):
        gaps.append(f"跨发行版：tectonic 编译失败 rc={xd.get('returncode')}，"
                    f"{''.join(xd.get('log_tail') or [])[:160]}")
    if matrix:
        failed = [r for r in matrix if not (r.get("pdf_produced") and (r.get("n_errors") or 0) == 0)]
        if failed and fixed_build:
            gaps.append("编译矩阵：" + "、".join(
                f"{r['engine']} 未通过（rc={r.get('returncode')}, error={r.get('n_errors')}）"
                for r in failed) + f"；已用 {matrix[-1]['engine']} 产出 PDF")
        if not fixed_build:
            gaps.append("编译矩阵：三个引擎都没有 0 error 的 PDF，见 result.json.编译矩阵")

    # 效率度量：这几个数脚本本来就有，写出来是为了让「省了多少」可核对
    runs_file = work / "finalize_runs.json"
    prev_runs = 0
    if runs_file.is_file():
        try:
            prev_runs = int(json.loads(read(runs_file)).get("runs") or 0)
        except (ValueError, TypeError):
            prev_runs = 0
    write_json(runs_file, {"runs": prev_runs + 1})
    efficiency = {
        "人工需翻的材料文件数": len(proj["files"]),
        "一次取证给出的缺陷数": len(problems0),
        "本案例 finalize 轮次": prev_runs + 1,
        "返工处数": len(uncovered) + len(unverifiable) + len(resid_err),
        "编译轮次": len((fixed_build or {}).get("rounds") or []),
        "口径": "人工需翻=主文件树里的 .tex 数；一次取证=静态检查一次给出的缺陷条数；"
                "轮次=同一 work 目录跑 finalize 的次数（含本轮）；"
                "返工处数=未处置+改后片段找不到+error 残留之和",
    }
    handover = {
        "交作者": [f"{r['file']}:{r['line']}（{r['code']}）" for r in rows
                if r["decision"] in ("需作者决定", "环境缺失")],
        "未处置": [f"{p.get('file')}:{p.get('line')}" for p in uncovered],
        "error 残留": [f"{p.get('file')}:{p.get('line')}" for p in resid_err],
        "看哪": ["out/changes.md", "out/report.md", "out/result.json 的 gaps"],
    }
    layout = _box_warnings(fixed_build)

    contract_ctx = {
        "status": status, "gaps": gaps,
        "目标产物": {"main": main_rel, "bytes_before": bytes_before, "bytes_after": bytes_after,
                     "n_changes": len(changed_rows), "files": wrote[:8],
                     "compile": {"state": (comp_fixed or {}).get("state"),
                                 "pages": (comp_fixed or {}).get("pages")},
                     "changes": [{"pos": f"{r['file']}:{r['line']}", "after": r["after"]}
                                 for r in changed_rows[:3]]},
        "事实与来源映射": {"unit": "文件:行 + 改后原文片段", "n_changes": len(rows),
                           "n_cites": sum(1 for _ in re.finditer(r"\\cite[a-z]*\{", fixed_all)),
                           "n_labels": sum(1 for _ in re.finditer(r"\\label\{", fixed_all)),
                           "changes": [{"pos": f"{r['file']}:{r['line']}",
                                        "decision": r["decision"], "after": r["after"][:80],
                                        "basis": r["basis"][:60]} for r in rows],
                           "note": f"处置共 {len(rows)} 条，这里全列；完整原文见 out/changes.md",
                           "bib": [b["rel"] for b in info.get("bibs") or []]},
        "版本与边界": {"versions": {"skill": VERSION, "python": sys.version.split()[0],
                                    "engine": (fixed_build or {}).get("engine") or info.get("engine")},
                       "n_rounds": len((fixed_build or {}).get("rounds") or []),
                       "n_residual": len(resid), "n_unapplied": len(uncovered) + len(unverifiable),
                       "gaps": gaps, "uncertainty": gaps},
        "build": fixed_build or {},
        "checks": {"original": {"n_problems": defects0.get("n_problems"),
                                "counts": defects0.get("counts")},
                   "fixed": {"n_problems": check2.get("n_problems"),
                             "counts": check2.get("counts")},
                   "sample": resid[:5]},
    }
    contract_echo, contract_status = {}, {}
    for key in (case.get("output_contract") or {}):
        st, val = resolve_contract(key, contract_ctx)
        contract_echo[key] = val
        contract_status[key] = {"status": st, "artifact": val.get("artifact")}

    checkup = {
        "原稿缺陷数": len(problems0), "处置条数": len(rows),
        "未处置": len(uncovered), "未处置位置": [f"{p.get('file')}:{p.get('line')}" for p in uncovered[:10]],
        "已改可回指": len(changed_rows) - len(unverifiable), "已改不可回指": len(unverifiable),
        "修复稿残留": {"总": len(resid), "error": len(resid_err),
                       "info": len([p for p in resid if p.get("severity") == "info"]),
                       "codes": sorted({p.get("code") for p in resid})},
        "编译": {"原稿": comp_orig, "改后稿": comp_fixed},
        "表外情形条数": len(review["outside"]),
        "异常命中数": len(exception_hits),
        "版式溢出": {"Overfull_hbox": layout["Overfull_hbox"],
                     "Underfull_hbox": layout["Underfull_hbox"],
                     "Overfull_vbox": layout["Overfull_vbox"]},
        "与模型状态不符": mismatch,
        "口径": "只报不拦：这里全是计数与命中项，不改 status、不改模型产出；"
                "与模型状态不符=true 表示模型自报 success 而体检还有 error 级残留、未处置或改后片段找不到",
    }

    result = {
        "case_id": case_id, "skill_version": VERSION, "status": status,
        "status_reason": reason,
        "目标产物": {"path": str(out_main if out_main.exists() else (out / main_rel)),
                     "tree": str(out_fixed_dir), "main": main_rel,
                     "files": wrote, "bytes_before": bytes_before, "bytes_after": bytes_after,
                     "compile": checkup["编译"]["改后稿"]},
        "事实与来源映射": contract_ctx["事实与来源映射"],
        "版本与边界": {**contract_ctx["版本与边界"], "gaps": gaps, "uncertainty": gaps},
        "output_contract": contract_echo,
        "output_contract_status": contract_status,
        "处置": rows, "表外情形": {"条数": len(review["outside"]), "rows": review["outside"],
                                  "来源": str(review_path)},
        "未处置": [{"pos": f"{p.get('file')}:{p.get('line')}", "code": p.get("code"),
                    "detail": p.get("detail")} for p in uncovered],
        "异常处置": exc_rows,
        "异常口径": "五类逐条给触发条件/观测/命中/处置；未命中=本次输入没遇到，不是没检查",
        "图表清单": {"原稿": inv0,
                     "改后": figure_inventory(fixed_proj["files"], fixed_root,
                                           finfo.get("graphicspath") or []),
                     "口径": "只记类型/文件:行/label/有无 caption/图文件在不在，不判好坏"},
        "运行状态": {"status": status, "reason": reason,
                     "handover": handover,
                     "状态校验": ("不符：模型自报 success，体检有 error 残留、未处置或改后片段找不到"
                              if mismatch else "相符：模型状态与体检一致"),
                     "归谁写": "模型写 work/review.md，脚本不代判"},
        "效率度量": efficiency,
        "版式": layout,
        "PDF核对": pdff,
        "体裁与格式": gen,
        "跨发行版": xd,
        "编译矩阵": matrix,
        "体检": checkup,
        "checks": {"原稿": {"n_problems": defects0.get("n_problems"),
                            "counts": defects0.get("counts")},
                   "改后稿": {"n_problems": check2.get("n_problems"),
                              "counts": check2.get("counts"), "problems": resid}},
        "compile": {"原稿": comp_orig, "改后稿": comp_fixed, "affects_status": False},
        "gaps": gaps, "uncertainty": gaps,
        "deliverables": [{"kind": "fixed", "path": str(out_main), "bytes": out_main.stat().st_size}
                         if out_main.exists() else {"kind": "fixed_tree", "path": str(out_fixed_dir)},
                         {"kind": "changes", "path": str(out / "changes.md")},
                         {"kind": "report", "path": str(out / "report.md")}] +
                        ([{"kind": "pdf", "path": str(pdf), "bytes": pdf.stat().st_size,
                           "pages": (fixed_build or {}).get("pdf_pages")}] if pdf else []),
        "baseline": load_baseline(),
        "stats": {"model_requests": "由调用方模型决定（脚本 0 次）",
                  "dispositions": len(rows), "outside": len(review["outside"]),
                  "elapsed_s": round(time.time() - t0, 2)},
    }
    _echo_contract(case, result, contract_echo)
    write_json(out / "result.json", result)
    (out / "report.md").write_text(_report_md(result, info, problems0, resid, review, checkup),
                                   encoding="utf-8")
    (out / "reproduce.md").write_text(_reproduce_md(fixed_build, info, out, src), encoding="utf-8")
    print(json.dumps({"ok": True, "stage": "finalize", "status": status,
                      "defects": len(problems0), "dispositions": len(rows),
                      "uncovered": len(uncovered), "residue": len(resid),
                      "residue_error": len(resid_err), "mismatch": mismatch,
                      "exceptions": len(exception_hits),
                      "compile": checkup["编译"]["改后稿"]}, ensure_ascii=False))
    return 0


def _echo_contract(case: dict, result: dict, echo: dict) -> None:
    """把 case.json 的 output_contract 逐键回显；没有就给默认三键。"""
    keys = list((case.get("output_contract") or {}).keys()) or ["目标产物", "事实与来源映射", "版本与边界"]
    result["output_contract"] = echo or {k: result.get(k) for k in keys if k in result}
    result["output_contract_echo"] = {k: ("full" if k in result.get("output_contract", {}) else
                                         "missing") for k in keys}


def resolve_contract(key: str, ctx: dict) -> tuple[str, dict]:
    k = key.strip()
    if any(t in k for t in ("目标产物", "产物", "成品", "成果", "稿件", "源码", "tex", "artifact",
                            "解析结果", "主结果")):
        return "full", {"artifact": "fixed.tex + fixed/（整棵改后稿树）", **ctx["目标产物"]}
    if any(t in k for t in ("事实", "来源", "映射", "证据", "溯源", "引用", "记录", "source",
                            "依据", "证据与边界")):
        return "full", {"artifact": "changes.md / changes.json / checks.json", **ctx["事实与来源映射"]}
    if any(t in k for t in ("版本", "边界", "不确定", "缺口", "残留", "异常", "限制", "风险",
                            "运行状态")):
        return "full", {"artifact": "reproduce.md / build.json", **ctx["版本与边界"]}
    if any(t in k for t in ("编译", "build", "pdf", "构建", "复现", "toolchain", "发行版")):
        d = ctx["build"]
        return ("full" if d and not d.get("skipped") else "partial",
                {"artifact": "build.json", "ok": d.get("ok"), "engine": d.get("engine"),
                 "returncode": d.get("returncode"), "n_errors": d.get("n_errors"),
                 "pdf": d.get("pdf"), "rounds": d.get("rounds")})
    if any(t in k for t in ("问题", "检查", "清单", "报告", "issue", "review", "状态", "status")):
        return "full", {"artifact": "checks.json / report.md", **ctx["checks"]}
    return "partial", {"artifact": "report.md", "note": "本字段没有专门产出，按最接近的产物回指",
                       "pointer": ["report.md", "result.json"],
                       "status": ctx["status"], "gaps": ctx["gaps"][:3]}


def _changes_md(review: dict, uncovered: list, unverifiable: list, problems0: list) -> str:
    rows = review["dispositions"]
    L = ["# 逐处处置（模型写的，脚本原文搬）", "",
         f"- 原稿缺陷：{len(problems0)} 条；处置记录：{len(rows)} 条；"
         f"未处置：{len(uncovered)} 条；已改但片段找不到：{len(unverifiable)} 条", "",
         "| 位置 | 码 | 决定 | 改后原文片段 | 依据 |", "|-|-|-|-|-|"]
    for r in rows:
        L.append(f"| `{r['file']}:{r['line']}` | {r['code']} | {r['decision']} | "
                 f"`{r['after'][:100]}` | {r['basis'][:80]} |")
    if not rows:
        L.append("| — | — | — | 没有处置记录 | — |")
    if uncovered:
        L += ["", "## 未处置（原稿缺陷里没有对应处置行的）", ""]
        L += [f"- `{p.get('file')}:{p.get('line')}` {p.get('code')} {p.get('detail')}"
              for p in uncovered]
    if unverifiable:
        L += ["", "## 改后片段找不到（写了「已改」但稿里逐字找不到）", ""]
        L += [f"- `{r['file']}:{r['line']}`：`{r['after'][:80]}`" for r in unverifiable]
    return "\n".join(L) + "\n"


def _report_md(result: dict, info: dict, problems0: list, resid: list,
               review: dict, checkup: dict) -> str:
    L = [f"# LaTeX 检查与改稿报告（case_id：{result['case_id']}）", "",
         "这份报告由脚本按事实生成：谁改的在 `changes.md`，改得对不对看 `体检`。", "",
         "## 1 工程", "",
         f"- 主文件：`{info.get('main')}`；文档类：`{(info.get('documentclass') or {}).get('name')}`；"
         f"引擎：`{info.get('engine')}`",
         f"- 文件数：{info['stats']['n_in_tree']}；文献库："
         f"{', '.join(b['rel'] for b in info.get('bibs') or []) or '（无）'}", "",
         "## 2 原稿缺陷（脚本查到的，共 %d 条）" % len(problems0), "",
         "| 码 | 严重度 | 位置 | 事实 |", "|-|-|-|-|"]
    for p in problems0:
        L.append(f"| {p.get('code')} | {p.get('severity')} | `{p.get('file')}:{p.get('line')}` | "
                 f"{p.get('detail')} |")
    if not problems0:
        L.append("| — | — | — | 静态检查没有报出问题 |")
    L += ["", "## 3 模型处置（原文搬自 work/review.md）", "",
          f"- 处置 {len(review['dispositions'])} 条；表外情形 {len(review['outside'])} 条；"
          f"自报状态 `{review['status']}`（{review['reason'] or '无理由'}）", "",
          "| 位置 | 决定 | 改后片段 | 依据 |", "|-|-|-|-|"]
    for r in review["dispositions"]:
        L.append(f"| `{r['file']}:{r['line']}` | {r['decision']} | `{r['after'][:80]}` | "
                 f"{r['basis'][:60]} |")
    if not review["dispositions"]:
        L.append("| — | — | 没有处置记录 | — |")
    L += ["", "## 4 改后稿残留（脚本复检，共 %d 条）" % len(resid), "",
          "| 码 | 严重度 | 位置 | 事实 |", "|-|-|-|-|"]
    for p in resid:
        L.append(f"| {p.get('code')} | {p.get('severity')} | `{p.get('file')}:{p.get('line')}` | "
                 f"{p.get('detail')} |")
    if not resid:
        L.append("| — | — | — | 无残留 |")
    L += ["", "## 5 体检（只报不拦）", "",
          f"- 未处置：{checkup['未处置']} 条 → {checkup['未处置位置'] or '无'}",
          f"- 已改可回指：{checkup['已改可回指']}；已改不可回指：{checkup['已改不可回指']}",
          f"- 改后稿残留：{checkup['修复稿残留']}",
          f"- 编译：{checkup['编译']}",
          f"- 与模型状态不符：**{checkup['与模型状态不符']}**（脚本不改 status）", "",
          "## 6 缺口与待确认", ""]
    L += [f"- {g}" for g in result["gaps"]] or ["- （无）"]
    return "\n".join(L) + "\n"


def _reproduce_md(build: dict | None, info: dict, out: Path, src: Path) -> str:
    b = build or {}
    L = ["# 复现记录", "",
         "## 1 版本", "",
         f"- 引擎：`{b.get('engine') or info.get('engine')}`（依据：{info.get('engine_reason')}）",
         f"- Python：{sys.version.split()[0]}",
         "- 工具链路径：" + ("、".join(f"`{k}`" for k, v in
                                  ((b.get("toolchain") or {}).get("bins") or {}).items() if v)
                            or "（未探测到）")]
    L += ["", "## 2 命令与轮次", ""]
    for i, c in enumerate(b.get("commands") or [], 1):
        L.append(f"{i}. `{' '.join(map(str, c))}`")
    for i, c in enumerate((b.get("rounds") or []), 1):
        L.append(f"- 轮次 {i}：engine=`{c.get('engine')}` rc={c.get('rc')} {c.get('seconds')}s")
    if not b.get("rounds"):
        L.append("（未编译：本机没有 TeX 发行版，或调用方给了 `--no-compile`）")
    L += ["", "## 3 产物与哈希", "",
          f"- PDF：`{b.get('pdf') or '（未生成）'}`"
          + (f"，{b.get('pages')} 页" if b.get("pages") else ""),
          f"- fixed.tex：{(out / 'fixed.tex').stat().st_size if (out / 'fixed.tex').exists() else 0} B"
          + (f"，sha256 前 16：`{sha16((out / 'fixed.tex').read_bytes())}`"
             if (out / "fixed.tex").exists() else ""),
          f"- 输入源码哈希：" + ("、".join(
              f"`{f['rel']}`=`{sha16(read(src / f['rel']))}`" for f in info.get("files") or [])
              or "（无）"),
          "", "## 4 复跑步骤", "", "```bash",
          "python run.py --stage evidence --input /input --work /app/work --out /app/output",
          "# 模型改 work/seed/、写 work/review.md",
          "python run.py --stage finalize --input /input --work /app/work --out /app/output",
          "```", "",
          "脚本不带随机量：同一份输入与同一份改后稿，复检计数与产物哈希应一致。"]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(description="LaTeX 编译与改稿（模型主管，脚本只复核）")
    ap.add_argument("--stage", choices=("evidence", "finalize"), default="finalize")
    ap.add_argument("--input", default=None)
    ap.add_argument("--tex", default=None)
    ap.add_argument("--main", default=None)
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="output")
    ap.add_argument("--no-compile", action="store_true")
    args = ap.parse_args(argv)
    t0 = time.time()
    try:
        if args.stage == "evidence":
            return stage_evidence(args, t0)
        return stage_finalize(args, t0)
    except Exception as e:  # 任何异常都要留一份可读结果
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        tb = traceback.format_exc()
        (out / "error.md").write_text("# 运行失败\n\n```\n" + tb[-4000:] + "\n```\n",
                                      encoding="utf-8")
        write_json(out / "result.json", {
            "case_id": args.case_id or "case", "stage": args.stage,
            "status": "blocked", "error": f"{type(e).__name__}: {e}",
            "gaps": [f"运行异常：{type(e).__name__}: {e}", "详见 error.md"],
            "uncertainty": ["本轮结果不完整：异常发生在产物落盘之前"],
            "deliverables": ["error.md"]})
        print(json.dumps({"ok": False, "stage": args.stage, "status": "blocked",
                          "error": str(e)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
