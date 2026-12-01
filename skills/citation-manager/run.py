#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引用管理（模型主管版）：两段式。

    --stage evidence   只取材料：稿件拆成可改的 manuscript.md、文献库落成 library.md、
                       候选落成 candidates.tsv、DOI 事实、guide.md。不产出成品。
    --stage finalize   只复核：读 DS 改后的 manuscript.md / references.md / evidence.md / review.md，
                       把 [n] 写成 docx 上标、落文献表、跑机械核验、读 review 的状态、写 result.json。

判断归 DS，脚本只取材料与复核；状态由 DS 写在 review.md，脚本只报「与体检不符」，不改状态。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util as _iu
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# 不在包里留 __pycache__：本文件会 importlib 加载 scripts/ 下的模块，父进程也要挡住
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
VERSION = "4.0.3"
GUIDE = "guide.md"

STYLE_NAME = {"gbt7714": "GB/T 7714-2015 顺序编码制", "apa7": "APA 7", "ieee": "IEEE"}
MARK = re.compile(r"\[(\d+(?:\s*[–—\-,，]\s*\d+)*)\]")


# ---------------------------------------------------------------- 小工具
def sha16(p: Path | str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def sha16_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def docx_content_sig(path) -> str:
    """docx 内容指纹：正文文本 + 上标序列。文件字节含时间戳，跨运行不可复现。"""
    mod = load_mod("docx_io_sig", "docx_io.py")
    doc = mod.open_doc(str(path))
    texts = [p.text or "" for p in doc.paragraphs]
    sups = [m["text"] for m in mod.superscript_markers(doc)]
    return sha16_text("\n".join(texts) + "\u0001" + ",".join(sups))


def dedupe_summary(work: Path) -> dict:
    out: dict = {"说明": "脚本只出信号与建议，不合并；合并决定由模型写在 evidence.md"}
    p = work / "dedupe_audit.json"
    if p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            d = {}
        pairs = d.get("pairs") or []
        out.update({"候选对数": len(pairs),
                    "建议合并": sum(1 for x in pairs if str(x.get("decision")) == "merge")})
    ip = work / "ingest_report.json"
    if ip.is_file():
        try:
            rows = json.loads(ip.read_text(encoding="utf-8"))
        except Exception:
            rows = []
        merged = [{"原编号": r.get("orig_no"), "并入": r.get("canonical"),
                   "依据": r.get("basis")}
                  for r in rows if isinstance(r, dict) and r.get("action") == "merged"]
        out["并库时已合并"] = merged
        out["并库合并说明"] = "同一文献在稿件原文里著录两次时，ingest 按 DOI/题名判重并合并，依据见上"
    if "候选对数" not in out and "并库时已合并" not in out:
        out["候选对数"] = 0
    return out


def load_mod(name: str, rel: str):
    spec = _iu.spec_from_file_location(name, SCRIPTS / rel)
    mod = _iu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def expand(spec: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"[,，]", spec):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*[–—-]\s*(\d+)", part)
        if m and int(m.group(1)) <= int(m.group(2)):
            out.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(out))


def markers_in(text: str) -> list[tuple[int, str, list[int]]]:
    """[(位置, 标记原文, 编号列表)]；位置是去掉其它标记后的纯文本位置。"""
    marks: list[tuple[int, str, list[int]]] = []
    n_chars = 0
    i = 0
    while i < len(text):
        m = MARK.match(text, i)
        if m:
            marks.append((n_chars, m.group(0), expand(m.group(1))))
            i = m.end()
            continue
        n_chars += 1
        i += 1
    return marks


class Ctx:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.work = Path(a.work)
        self.out = Path(a.out)
        self.work.mkdir(parents=True, exist_ok=True)
        self.out.mkdir(parents=True, exist_ok=True)
        self.steps: list[dict] = []
        self.t0 = time.perf_counter()

    def step(self, name: str, script: str, argv: list[str], required: bool = False) -> tuple[bool, dict]:
        t = time.perf_counter()
        cmd = [sys.executable, "-B", str(SCRIPTS / script), *argv]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        dt = round((time.perf_counter() - t) * 1000, 1)
        try:
            payload = json.loads((proc.stdout or "").strip().splitlines()[-1])
        except Exception:
            payload = {"raw": (proc.stdout or "").strip()[-600:]}
        ok = proc.returncode == 0
        self.steps.append({"name": name, "script": script, "ok": ok, "exit": proc.returncode,
                           "ms": dt, "result": payload, "stderr": (proc.stderr or "").strip()[-300:]})
        if required and not ok:
            raise RuntimeError(f"{name} 失败（{script} rc={proc.returncode}）")
        return ok, payload


# ---------------------------------------------------------------- 第一段：取材料
def stage_evidence(ctx: Ctx) -> dict:
    a = ctx.a
    work = ctx.work
    lib = work / "library.json"
    active = None
    gaps: list[str] = []

    if a.lib:
        ok, _ = ctx.step("1 建库", "mklib.py",
                         [*a.lib, "--out", str(lib), "--tsv", str(work / "library.tsv")])
        if ok:
            active = lib
    if a.refs and active:
        ok, _ = ctx.step("2 并库", "ingest_refs.py",
                         ["--refs", a.refs, "--lib", str(active),
                          "--out-lib", str(work / "library_merged.json"),
                          "--out-map", str(work / "orig_map.json")])
        if ok:
            active = work / "library_merged.json"
    if a.refs and not active:
        gaps.append("只给了 refs 没有文献库：文献表条目仍需从 .bib / 导出文件补")
    if not a.refs and not active:
        gaps.append("输入里既没有文献库也没有稿件原文献表：引用只能靠你从正文推断，成品会缺条目")

    if active:
        ctx.step("3 去重候选", "dedupe_audit.py",
                 ["--lib", str(active), "--out", str(work / "library_pairs.json"),
                  "--audit", str(work / "dedupe_audit.json"),
                  "--md", str(work / "dedupe_pairs.md"),
                  "--worklist", str(work / "dedupe_worklist.md"),
                  "--template", str(work / "dedupe_pairs.template.json"),
                  "--glossary", str(HERE / "rules" / "glossary_zh_en.md"),
                  "--no-apply"])
        ctx.step("4 DOI 事实", "doi_check.py",
                 ["--lib", str(active), "--out", str(work / "doi_status.json"), "--no-worklist"]
                 + (["--online"] if a.online_doi else []))

    ok, prep = ctx.step("5 分句", "pass1_prep.py",
                        [a.docx, "--out", str(work / "prep.json"),
                         "--emit", str(work / "pass1_input.txt")], required=True)
    ctx.step("6 稿件文本", "manuscript_text.py",
             ["--emit", "--prep", str(work / "prep.json"),
              "--out", str(work / "manuscript.md")], required=True)
    shutil.copyfile(work / "manuscript.md", work / "manuscript_original.md")

    # 候选：把每句都当 CITE 交给检索，只给候选与词面分，选哪条由 DS 定
    n_cite = 0
    lines = []
    prep_obj = json.loads((work / "prep.json").read_text(encoding="utf-8"))
    for s in prep_obj.get("sentences") or []:
        if s.get("section") in ("title", "refs"):
            continue
        lines.append(f"{s['uid']}|CITE|RC1|{(s.get('text') or '')[:20]}")
        n_cite += 1
    (work / "pass1_all_cite.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if active:
        ctx.step("7 候选", "match_candidates.py",
                 ["--prep", str(work / "prep.json"), "--pass1", str(work / "pass1_all_cite.txt"),
                  "--lib", str(active), "--tsv", str(work / "candidates.tsv"),
                  *(("--refs", a.refs) if a.refs else ()),
                  "--glossary", str(HERE / "rules" / "glossary_zh_en.md")])

    # 文献库落成可读清单
    entries = []
    if active and active.exists():
        libobj = json.loads(active.read_text(encoding="utf-8-sig"))
        entries = libobj.get("entries") or []
    lib_md = ["# 文献库（脚本按 key 排；不要在这里改，改稿与文献表在 manuscript.md / references.md）", ""]
    if active and active.exists():
        lib_md.append(f"库文件：`{active}` sha16 `{sha16(active)}`（快照指纹）")
        lib_md.append("")
    for e in entries:
        aus = list(e.get("authors") or [])
        if e.get("etal"):
            aus = aus + ["et al."]
        au = "; ".join(a for a in aus if a) or "—"
        pub = " ".join(x for x in ((e.get("place") or ""), (e.get("publisher") or "")) if x)
        lib_md.append(f"- `{e.get('id')}` | {e.get('type') or '?'} | {au} | {e.get('title') or ''} | "
                      f"{e.get('container') or ''} | {e.get('year') or ''} | "
                      f"{e.get('volume') or ''}({e.get('issue') or ''}): {e.get('pages') or ''} | "
                      f"出版 {pub or '—'} | DOI {e.get('doi') or '—'} | 来源 {e.get('source_file') or '—'}"
                      + ("（原文用 et al./等，渲染时保留）" if e.get("etal") else ""))
    dd = work / "dedupe_audit.json"
    if dd.is_file():
        try:
            ddj = json.loads(dd.read_text(encoding="utf-8"))
        except Exception:
            ddj = {}
        pairs = ddj.get("pairs") or []
        if pairs:
            lib_md += ["", "## 去重候选（脚本只给信号与建议；合并与否由你决定，并写进 evidence.md）", ""]
            for p in pairs[:30]:
                lib_md.append(f"- `{p.get('a')}` ↔ `{p.get('b')}` | 建议 {p.get('decision')} | "
                              f"码 {p.get('code')} | {p.get('basis')}")
    (work / "library.md").write_text("\n".join(lib_md) + "\n", encoding="utf-8")

    # 材料清单与口径
    write_guide(ctx, entries)
    project = {
        "generated_by": "run.py evidence", "version": VERSION, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "case_id": a.case_id, "style": a.style, "lang": a.lang,
        "inputs": {
            "docx": {"path": str(a.docx), "bytes": Path(a.docx).stat().st_size, "sha16": sha16(a.docx)},
            "refs": {"path": str(a.refs), "sha16": sha16(a.refs)} if a.refs and Path(a.refs).is_file() else None,
            "lib": [{"path": str(p), "sha16": sha16(p)} for p in (a.lib or []) if Path(p).is_file()],
        },
        "counts": {"paragraphs": prep_obj.get("n_paragraphs"), "sentences": prep_obj.get("n_sentences"),
                   "cite_candidates": n_cite, "entries": len(entries)},
        "elapsed_s": round(time.perf_counter() - ctx.t0, 3),
        "artifacts": {"manuscript": str(work / "manuscript.md"), "pid_map": str(work / "manuscript_pids.json"),
                      "manuscript_original": str(work / "manuscript_original.md"),
                      "manuscript_sha16": sha16(work / "manuscript.md"),
                      "library": str(active) if active else None,
                      "library_md": str(work / "library.md"), "candidates_tsv": str(work / "candidates.tsv"),
                      "guide": str(work / GUIDE)},
        "gaps": gaps,
    }
    contract: dict = {}
    for cand in ([Path(a.input) / "case.json"] if a.input else []) + [Path(a.docx).parent / "case.json"]:
        if cand.is_file():
            try:
                contract = (json.loads(cand.read_text(encoding="utf-8-sig")) or {}).get("output_contract") or {}
            except Exception:
                contract = {}
            break
    project["output_contract"] = contract
    (work / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "stage": "evidence", "status": "awaiting_model_output",
            "paragraphs": prep_obj.get("n_paragraphs"), "sentences": prep_obj.get("n_sentences"),
            "paragraphs_in_manuscript": sum(1 for ln in (work / "manuscript.md").read_text(encoding="utf-8").splitlines() if ln.startswith("[P")),
            "entries": len(entries), "cite_candidates": n_cite,
            "materials": [str(work / n) for n in
                          ("manuscript.md", "manuscript_pids.json", "library.md", "candidates.tsv", "project.json", GUIDE)],
            "gaps": gaps}


def write_guide(ctx: Ctx, entries: list) -> None:
    a = ctx.a
    work = ctx.work
    style = STYLE_NAME.get(a.style, a.style)
    rows = [
        "# 这一轮你要做的事（你是执行本 Skill 的模型，判断归你，脚本只复核）",
        "",
        "脚本已经把材料摆好。接下来在 `work/` 下改四个文件；不填表、不写 JSON 判断文件。",
        "",
        "## 1 改 `work/manuscript.md`：把引用插到该挂的位置",
        "",
        "- 每行以 `[Pnnn]` 开头，是段落号，**不要改行首**；行内是原文，**也不要改动原文措辞**。",
        "- 在该挂来源的句子末尾或句中写 `[n]`：一句多引写 `[1,2]`，连续多篇写 `[3-5]`。",
        "- 编号按**正文首次出现顺序**从 1 排；原稿里已有的 `[n]` 可以挪、可以删、可以改号。",
        "- 摘要、关键词、致谢、作者简介不挂引用；自有数据、自有方法的句子不挂。",
        "- 没挂引用的段落、库里没用上的条目、你判断「这句不该引」的句子，都要在 `evidence.md` 或 `review.md` 里写一句理由（finalize 会查：没说明的会进未过项或提示）。",
        "",
        "## 2 写 `work/references.md`：文末文献表（一行一条）",
        "",
        "```text",
        "[1] 作者. 题名[J]. 刊名, 年, 卷(期): 起止页. DOI:…",
        "[2] 作者. 书名[M]. 出版地: 出版社, 年: 页码.",
        "```",
        "",
        f"- 目标样式：**{style}**；字段按文献类型给全（作者/题名/年/出处/卷期页/DOI）。",
        f"- 这里的条目要从 `work/library.md` 的 {len(entries)} 条里取，不要编造没在库里的文献。",
        "- 库里有重复条目时，合并成一条并在 `evidence.md` 写明合并依据；`work/dedupe_audit.json` 只是候选与信号，脚本不合并。",
        "- `work/library.md` 里带「原文用 et al./等」的条目，渲染时必须保留 et al./等；期号、出版地、出版社照库字段写。",
        "",
        "## 3 写 `work/evidence.md`：每条引用为什么挂在这",
        "",
        "```text",
        "| 句子片段（20 字内，逐字） | 编号 | 依据（库里的 key、题名、DOI、命中词） |",
        "|-|-|-|",
        "| 已有研究表明，慢性睡眠限制会 | [1] | zhang2019 元分析，同自变量同类结果 |",
        "```",
        "",
        "## 4 写 `work/review.md`：状态 + 表外情形 + 交作者项",
        "",
        "```text",
        "## 自报状态",
        "状态：success | partial | blocked",
        "体裁/受众：学术论文 / 期刊同行（按输入写；不适用就写「不适用」）",
        "理由：一句话",
        "",
        "## 表外情形",
        "| 位置 | 情形 | 我怎么判的 | 依据 |",
        "",
        "## 交作者项",
        "| 位置 | 缺什么 | 为什么不能替你补 |",
        "```",
        "",
        "## 5 跑第二段",
        "",
        "```bash",
        "python run.py --stage finalize --input <输入目录> --work <work> --out <out>",
        "```",
        "",
        "看 `out/result.json` 的 `体检.未过项`：编号断链、标记没有对应条目、条目字段缺、docx 上标数不对、",
        "库里条目没交代、成品内部对照不过，都会列在那里。未过项不空就回第 3 步改，改完重跑。脚本不改你的 status。",
        "",
        "## 5.1 语义自查（脚本查不了，必须你自己过一遍；每条写进 review.md 或 evidence.md）",
        "",
        "1. 同一篇文献在文中多处被描述时，设计/样本量/年份是否一致？",
        "2. 机制、因果、效果类表述是否强于所引文献的题录/结论？强了就弱化表述或标交作者。",
        "3. 文中提到的测量工具、量表、软件，是否都在方法段交代了用途？",
        "4. 文献库或原文献表里有没有同一篇被著录两次？合并了就在 evidence.md 写依据。",
        "5. 「中等效应」这类分档/阈值判断，材料里有没有来源？没有就标交作者。",
        "6. 每个没挂引用的句子，是否写了「为什么不挂」？",
        "",
        "## 判定口径（脚本只报这些事实，不下结论）",
        "",
        "| 检查 | 口径 |",
        "|-|-|",
        "| 编号连续 | 出现过的编号去重后应为 1..N，且首次出现顺序递增 |",
        "| 标记↔条目 | 正文每个编号在 references.md 里都有条目；条目没被引用记 info |",
        "| 原文未改 | 去掉 `[n]` 后每段与 docx 原文逐字一致 |",
        "| 上标 | 写回 docx 后上标 run 数应等于正文标记数 |",
        "| 条目字段 | 按目标样式检查作者/题名/年/出处等字段 |",
        "| 成品内部对照 | 文献表每条回溯到库、逐项比字段、查标点与作者体例；docx 段落与你的稿逐段比；编号顺序与首现比（`scripts/render_audit.py`） |",
        "| 库覆盖 | 库内条目要么进文献表、要么在 evidence/review 说明为什么不引 |",
        "| 状态对账 | 你写 success 而体检有未过项时，只报 `与模型状态不符=true`，不改 status |",
    ]
    (work / GUIDE).write_text("\n".join(rows) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- 第二段：复核
def _table_rows(section: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for ln in section.splitlines():
        s = ln.strip()
        if not s.startswith("|") or set(s) <= set("|-: "):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and cells[0] in ("位置", "—"):
            continue
        if any(c and c != "—" for c in cells):
            rows.append(cells)
    return rows


def parse_review(path: Path) -> tuple[str | None, str, dict]:
    if not path.is_file():
        return None, "没有 review.md", {}
    text = path.read_text(encoding="utf-8")
    m = re.search(r"状态\s*[:：]\s*(success|partial|blocked|refused)", text)
    status = m.group(1) if m else None
    reason = ""
    mr = re.search(r"理由\s*[:：]\s*(.+)", text)
    if mr:
        reason = mr.group(1).strip()
    genre = ""
    audience = ""
    both = re.search(r"体裁\s*/\s*受众\s*[:：]\s*(.+)", text)
    if both:
        val = both.group(1).strip()
        if "/" in val:
            genre, audience = [x.strip() for x in val.split("/", 1)]
        else:
            genre = val
    else:
        mg = re.search(r"体裁\s*[:：]\s*(.+)", text)
        if mg:
            genre = mg.group(1).strip()
        ma = re.search(r"受众\s*[:：]\s*(.+)", text)
        if ma:
            audience = ma.group(1).strip()
    sections = re.split(r"^##\s+", text, flags=re.M)
    outside: list[list[str]] = []
    author_items: list[list[str]] = []
    for sec in sections:
        head = sec.splitlines()[0] if sec.splitlines() else ""
        if "表外情形" in head:
            outside = _table_rows(sec)
        elif "交作者项" in head:
            author_items = _table_rows(sec)
    return status, reason, {"chars": len(text), "chars_sha16": sha16_text(text),
                            "体裁": genre, "受众": audience,
                            "表外情形": outside, "交作者项": author_items}


def parse_evidence(path: Path) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    errs: list[str] = []
    if not path.is_file():
        return rows, ["没有 evidence.md"]
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln.startswith("|") or set(ln) <= set("|-: "):
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("句子片段（20 字内，逐字）", "句子片段"):
            continue
        nums = expand(re.sub(r"[\[\]]", "", cells[1])) if cells[1] else []
        rows.append({"句子片段": cells[0], "编号": nums, "依据": cells[2]})
    if not rows:
        errs.append("evidence.md 里没解析到表格行（格式见 work/guide.md 第 3 节）")
    return rows, errs


def stage_finalize(ctx: Ctx) -> dict:
    a = ctx.a
    work, out = ctx.work, ctx.out
    stem = Path(a.docx).stem
    out_docx = out / f"{stem}_cited.docx"
    ms = work / "manuscript.md"
    pids = work / "manuscript_pids.json"
    refs_md = work / "references.md"
    ev_md = work / "evidence.md"
    rv_md = work / "review.md"

    problems: list[str] = []
    gaps: list[str] = []
    info: list[str] = []

    if not ms.is_file() or not (work / "prep.json").is_file():
        return write_stage_result(ctx, "blocked", "没有 work/manuscript.md：先跑 --stage evidence",
                                  entries=[], changes=[], ev_rows=[],
                                  problems=[], gaps=["先跑 evidence 段"])
    proj0 = {}
    if (work / "project.json").is_file():
        try:
            proj0 = json.loads((work / "project.json").read_text(encoding="utf-8"))
        except Exception:
            proj0 = {}
    base_sha = (proj0.get("artifacts") or {}).get("manuscript_sha16")
    if base_sha and sha16(ms) == base_sha:
        return write_stage_result(ctx, "awaiting_model_output",
                                  "work/manuscript.md 与取证时逐字节相同：你没有改稿，脚本不代写",
                                  entries=[], changes=[], ev_rows=[],
                                  problems=[], gaps=["改 work/manuscript.md 后再跑 finalize"])
    rows = [ln for ln in ms.read_text(encoding="utf-8").splitlines() if ln.startswith("[P")]
    markers: list[tuple[str, list[int], int]] = []  # (标记原文, 编号列表, 段落序)
    num_seq: list[int] = []                          # 按正文顺序展开的编号
    for i, ln in enumerate(rows):
        content = re.sub(r"^\[P\d{3,4}\]\s?", "", ln)
        for _pos, marker, nums in markers_in(content):
            markers.append((marker, nums, i))
            num_seq.extend(nums)
    if not markers:
        return write_stage_result(ctx, "awaiting_model_output",
                                  "work/manuscript.md 里还没有 [n]：你没有交成品，脚本不代写",
                                  entries=[], changes=[], ev_rows=[],
                                  problems=[], gaps=["在 manuscript.md 里插 [n]"])

    ok, apply_res = ctx.step("1 写回 docx", "manuscript_text.py",
                             ["--apply", "--docx", str(a.docx), "--manuscript", str(ms),
                              "--map", str(pids), "--out", str(out_docx)]
                             + (["--references", str(refs_md)] if refs_md.is_file() else []),
                             required=False)
    if not ok:
        problems.extend(apply_res.get("errors") or [apply_res.get("raw", "写回失败")])
    changes = apply_res.get("changes") or []
    no_marker = apply_res.get("no_marker_paragraphs") or []

    entries: dict[int, str] = {}
    if refs_md.is_file():
        entmod = load_mod("mt_fin", "manuscript_text.py")
        entries, ref_errs = entmod.parse_references(refs_md)
        problems.extend(ref_errs)
    else:
        gaps.append("没有 references.md：文末文献表没交")

    refs_txt = out / "refs_rendered.txt"
    if entries:
        refs_txt.write_text("\n".join(f"[{n}] {entries[n]}" for n in sorted(entries)) + "\n",
                            encoding="utf-8")

    # 机械核验
    cited = sorted(set(num_seq))
    contiguous = cited == list(range(1, len(cited) + 1)) if cited else False
    seen: list[int] = []
    for n in num_seq:
        if n not in seen:
            seen.append(n)
    first_ok = seen == sorted(seen)
    missing_entries = [n for n in cited if n not in entries]
    unused_entries = [n for n in sorted(entries) if n not in cited]
    if not contiguous:
        problems.append(f"编号不连续：出现 {cited[:20]}{'…' if len(cited) > 20 else ''}")
    if not first_ok:
        problems.append(f"编号不是按首次出现递增：{seen[:20]}")
    if missing_entries:
        problems.append(f"正文引了但文献表没有：[{','.join(map(str, missing_entries))}]")
    if unused_entries:
        info.append(f"文献表里有 {len(unused_entries)} 条没被正文引用：[{','.join(map(str, unused_entries))}]")

    sup = apply_res.get("superscript_runs")
    if sup is not None and sup != len(markers):
        problems.append(f"docx 上标 {sup} 个，正文标记 {len(markers)} 个，不一致")

    if entries and refs_txt.is_file() and a.style == "gbt7714":
        gbt_json = work / "gbt_final.json"
        # check_gbt 用退出码表示「有没有不合规条目」，不是「脚本坏没坏」：只要有 json 就以 json 为准
        ctx.step("2 条目字段", "check_gbt.py", ["--refs", str(refs_txt), "--json", str(gbt_json)])
        if not gbt_json.is_file():
            problems.append("条目字段检查没跑通（没产出 work/gbt_final.json）")
        else:
            try:
                gj = json.loads(gbt_json.read_text(encoding="utf-8"))
            except Exception:
                gj = {}
            n_err = int(gj.get("n_error") or 0)
            n_warn = int(gj.get("n_warn") or 0)
            if n_err:
                problems.append(f"条目字段缺：{n_err} 条（见 work/gbt_final.json 的 errors）")
            if n_warn:
                info.append(f"条目字段提示：{n_warn} 条（见 work/gbt_final.json）")

    # 3 成品内部逐项对照：文献表 ↔ 库、正文 ↔ docx、编号 ↔ 首现
    lib_for_audit = None
    for cand in ((proj0.get("artifacts") or {}).get("library"),
                 work / "library_merged.json", work / "library.json"):
        if cand and Path(cand).is_file():
            lib_for_audit = Path(cand)
            break
    quality: dict = {}
    audit_json = work / "render_audit.json"
    lib_entries: list = []
    if lib_for_audit:
        try:
            lib_entries = (json.loads(lib_for_audit.read_text(encoding="utf-8-sig")) or {}).get("entries") or []
        except Exception:
            lib_entries = []
    if refs_txt.is_file() and lib_for_audit and out_docx.is_file():
        ctx.step("3 成品对照", "render_audit.py",
                 ["--refs", str(refs_txt), "--lib", str(lib_for_audit),
                  "--manuscript", str(ms), "--pids", str(pids),
                  "--docx", str(out_docx), "--out", str(audit_json)])
        if audit_json.is_file():
            try:
                au = json.loads(audit_json.read_text(encoding="utf-8"))
            except Exception:
                au = {}
            quality = {"checks": au.get("checks") or {},
                       "warnings": len(au.get("warnings") or [])}
            for e in au.get("errors") or []:
                problems.append("成品对照：" + str(e.get("detail") or e))
            for w in au.get("warnings") or []:
                info.append("成品对照：" + str(w.get("detail") or w))
        else:
            gaps.append("成品内部对照没跑通（没产出 work/render_audit.json）")

    # 4 预览：docx → PDF（有渲染器时），没有就如实报 unavailable
    preview_res: dict = {}
    if out_docx.is_file():
        _ok_pv, pv = ctx.step("4 预览", "preview.py",
                              ["--docx", str(out_docx), "--outdir", str(out / "preview")])
        preview_res = pv if isinstance(pv, dict) else {}
        if not preview_res.get("ok"):
            gaps.append("预览不可用：" + str(preview_res.get("reason") or "渲染失败"))

    ev_rows, ev_errs = parse_evidence(ev_md)
    gaps.extend(ev_errs)
    if ev_rows:
        cited_in_ev = {n for r in ev_rows for n in r["编号"]}
        not_in_ev = [n for n in cited if n not in cited_in_ev]
        if not_in_ev:
            problems.append(f"这些编号在 evidence.md 里没有依据行：[{','.join(map(str, not_in_ev))}]")
        # 引用行的「句子片段」必须是原句逐字片段（去掉标记后）
        ms_corpus = "\n".join(re.sub(r"^\[P\d{3,4}\]\s?", "", ln) for ln in rows)
        bad_frag = []
        for r in ev_rows:
            if not r["编号"]:
                continue
            frag = str(r["句子片段"]).strip().strip("`").rstrip("…").strip()
            if len(frag) >= 6 and frag not in ms_corpus:
                bad_frag.append(frag[:20])
        if bad_frag:
            problems.append("evidence.md 里这些片段不是原句逐字：" + "；".join(bad_frag[:5]))

    # 库里没用上的条目、没挂引用的段落，都要在 evidence.md 或 review.md 里交代
    note_text = ""
    for p in (ev_md, rv_md):
        if p.is_file():
            note_text += p.read_text(encoding="utf-8")
    if unused_entries:
        unexplained = [n for n in unused_entries if f"[{n}]" not in note_text]
        if unexplained:
            problems.append("文献表有条目没被正文引用、也没在 evidence.md/review.md 说明："
                            f"[{','.join(map(str, unexplained))}]")
        else:
            info.append(f"未引用条目已在材料里说明：[{','.join(map(str, unused_entries))}]")
    unexplained_paras = []
    for pid in no_marker:
        if pid not in note_text:
            unexplained_paras.append(pid)
    if unexplained_paras:
        info.append(f"这些段落没挂引用、也没写理由：{', '.join(unexplained_paras)}")

    # 库内条目：要么进了文献表，要么在材料里说明为什么不引
    if lib_entries and refs_md.is_file():
        refs_text = refs_md.read_text(encoding="utf-8").lower()
        not_covered = []
        for e in lib_entries:
            doi = (e.get("doi") or "").strip().lower()
            title = (e.get("title") or "").strip()
            key = (e.get("id") or "").strip()
            hit = bool(doi and doi in refs_text) or bool(title and title[:30].lower() in refs_text)
            if hit:
                continue
            if key and key in note_text:
                continue
            if title and title[:20] in note_text:
                continue
            not_covered.append(key or title[:30])
        if not_covered:
            problems.append("库内这些条目没进文献表、也没在 evidence.md/review.md 说明不引："
                            f"{', '.join(not_covered)}")
        else:
            info.append(f"库内 {len(lib_entries)} 条都有交代（进表或说明不引）")

    status, reason, rv_meta = parse_review(rv_md)
    if status is None:
        gaps.append("review.md 里没有 `状态：success|partial|blocked` 行：状态只能由你写")
        status = "partial"
        reason = reason or "（review.md 缺状态行，脚本按 partial 记，未改你的文件）"
    mismatch = (status == "success" and bool(problems))
    if no_marker:
        info.append(f"没挂引用的段落：{', '.join(no_marker)}（如属自有内容可忽略，写进 review 即可）")

    return write_stage_result(ctx, status, reason, entries=list(entries.items()), changes=changes,
                              ev_rows=ev_rows, problems=problems, info=info, mismatch=mismatch,
                              gaps=gaps, out_docx=out_docx, refs_txt=refs_txt, rv_meta=rv_meta,
                              checks={"编号连续": contiguous, "首现递增": first_ok,
                                      "标记与条目一致": not missing_entries,
                                      "上标数一致": sup == len(markers) if sup is not None else None,
                                      "成品内部对照": quality.get("checks") if quality else None},
                              extra={"cited": cited, "unused": unused_entries},
                              preview=preview_res)


def write_stage_result(ctx: Ctx, status: str, reason: str, entries: list, changes: list,
                       ev_rows: list, problems: list, info=None, mismatch=False,
                       gaps=None, out_docx: Path | None = None, refs_txt: Path | None = None,
                       rv_meta=None, checks=None, extra=None, preview=None) -> dict:
    a, work, out = ctx.a, ctx.work, ctx.out
    gaps = list(gaps or [])
    problems = list(problems or [])
    info = list(info or [])
    entries_d = dict(entries or [])
    project = {}
    pj = work / "project.json"
    if pj.is_file():
        try:
            project = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            project = {}

    deliverables = []
    if out_docx and Path(out_docx).is_file():
        deliverables.append({"kind": "cited_manuscript", "path": str(out_docx), "format": "docx",
                             "bytes": Path(out_docx).stat().st_size,
                             "sha16": docx_content_sig(out_docx),
                             "sha16_note": "docx 正文文本 + 上标序列的指纹（不用文件字节，避免时间戳导致不可复现）",
                             "editable": True})
    if refs_txt and Path(refs_txt).is_file():
        deliverables.append({"kind": "reference_list", "path": str(refs_txt), "format": "txt",
                             "entries": len(entries_d), "style": STYLE_NAME.get(a.style, a.style)})
    for kind, p in (("references_md", work / "references.md"), ("evidence_md", work / "evidence.md"),
                    ("review_md", work / "review.md"), ("guide", work / "guide.md")):
        if Path(p).is_file():
            deliverables.append({"kind": kind, "path": str(p), "bytes": Path(p).stat().st_size})
    pv = preview or {}
    if pv.get("pdf") and Path(str(pv["pdf"])).is_file():
        deliverables.append({"kind": "preview_pdf", "path": str(pv["pdf"]),
                             "bytes": Path(str(pv["pdf"])).stat().st_size,
                             "method": pv.get("method")})
    for png in (pv.get("png") or []):
        if Path(str(png)).is_file():
            deliverables.append({"kind": "preview_png", "path": str(png),
                                 "bytes": Path(str(png)).stat().st_size})

    echo = {
        "目标产物": {"status": "full" if deliverables else "missing",
                    "paths": [d.get("path") for d in deliverables if d.get("kind") == "cited_manuscript"]},
        "事实与来源映射": {"status": "full" if ev_rows else "partial",
                        "n": len(ev_rows), "unit": "句子片段 + 编号 + 依据"},
        "版本与边界": {"status": "full" if (status and gaps is not None) else "partial",
                    "status_value": status, "n_gaps": len(gaps)},
    }
    result = {
        "case_id": a.case_id or Path(a.docx).stem,
        "skill_version": VERSION,
        "status": status,
        "status_reason": reason,
        "目标产物": deliverables,
        "事实与来源映射": ev_rows,
        "版本与边界": {
            "status": status,
            "changes": changes,
            "未过项": problems,
            "提示": info,
            "gaps": gaps,
            "人工确认项": (rv_meta or {}).get("交作者项") or [],
            "表外情形": (rv_meta or {}).get("表外情形") or [],
            "材料缺口": gaps,
            "体裁": (rv_meta or {}).get("体裁") or "",
            "受众": (rv_meta or {}).get("受众") or "",
            "去重": dedupe_summary(work),
            "预览": (preview or {"status": "unavailable",
                                 "reason": "没跑 preview 步骤"}),
            "状态校验": "状态由模型写在 work/review.md；脚本只报与体检是否相符",
            "review": rv_meta or {},
        },
        "体检": {
            "原稿段落": (project.get("counts") or {}).get("paragraphs"),
            "正文标记": len([c for c in changes]),
            "文献条目": len(entries_d),
            "检查": checks or {},
            "未过项": problems,
            "提示": info,
            "与模型状态不符": mismatch,
            "口径": "只报不拦：这些是事实与计数，不改 status，不改你的稿",
        },
        "gaps": gaps,
        "uncertainty": list(gaps) + ["人工确认：" + "｜".join(x for x in row if x)
                                     for row in ((rv_meta or {}).get("交作者项") or [])],
        "deliverables": deliverables,
        "output_contract": project.get("output_contract") or {},
        "output_contract_echo": echo,
        "steps": [{"name": s["name"], "script": s["script"], "ok": s["ok"], "ms": s["ms"]}
                  for s in ctx.steps],
        "效率度量": {"材料文件数": len((project.get("artifacts") or {})),
                     "段数": (project.get("counts") or {}).get("paragraphs"),
                     "句数": (project.get("counts") or {}).get("sentences"),
                     "条目数": (project.get("counts") or {}).get("entries"),
                     "标记数": len([c for c in changes]),
                     "证据段耗时秒": (project.get("elapsed_s")),
                     "finalize 耗时秒": round(time.perf_counter() - ctx.t0, 3),
                     "口径": "两段都是本地脚本耗时，不含你读材料与改稿的时间；请求数由调用方模型决定"},
        "extra": extra or {},
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.md").write_text(
        f"# 结果\n\n- 状态：**{status}**（{reason}）\n- 未过项：{len(problems)}\n- 文献条目：{len(entries_d)}\n"
        + ("\n".join(f"- [未过] {p}" for p in problems) or "- 未过项：无")
        + "\n" + ("\n".join(f"- [提示] {i}" for i in info))
        + "\n" + ("\n".join(f"- [缺口] {g}" for g in gaps)), encoding="utf-8")
    return {"ok": status in ("success", "partial"), "stage": "finalize", "status": status,
            "problems": problems, "gaps": gaps, "entries": len(entries_d),
            "markers": len(changes), "mismatch": mismatch}


# ---------------------------------------------------------------- 入口
def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="引用管理（模型主管版）：evidence / finalize 两段")
    ap.add_argument("--stage", choices=("evidence", "finalize"), default="evidence")
    ap.add_argument("--input", default=None, help="平台输入目录（case.json / task.md / 稿件 / 文献库）")
    ap.add_argument("--docx", default=None)
    ap.add_argument("--refs", default=None)
    ap.add_argument("--lib", nargs="+", default=None)
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--style", default="gbt7714", choices=("gbt7714", "apa7", "ieee"))
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--online-doi", dest="online_doi", action="store_true", default=False)
    a = ap.parse_args(argv)

    if a.input:
        ci = load_mod("caseinput", "caseinput.py")
        plan = ci.load(a.input)
        a.docx = a.docx or plan.get("docx")
        a.refs = a.refs or plan.get("refs")
        a.lib = a.lib or plan.get("libs") or None
        a.case_id = a.case_id or plan.get("case_id")
        if not a.docx:
            # 输入里有 .docx 但都打不开时，说清是「打不开」而不是「没找到」
            broken = [p for p in Path(a.input).rglob("*.docx") if p.is_file()]
            if broken:
                print(json.dumps({"ok": False, "status": "blocked",
                                  "error": f"输入里找到 {len(broken)} 个 .docx，但没有一个能打开（不是有效 docx）："
                                           + ", ".join(str(p.name) for p in broken[:3])},
                                 ensure_ascii=False))
                return 1
        if a.docx and Path(a.docx).suffix.lower() != ".docx":
            conv = Path(a.work) / "_converted" / (Path(a.docx).stem + ".docx")
            a.docx = str(ci.md_to_docx(Path(a.docx), conv))
    if not a.docx:
        print(json.dumps({"ok": False, "status": "blocked",
                          "error": "没有稿件：给 --input 或 --docx"}, ensure_ascii=False))
        return 1
    try:
        load_mod("docx_io_probe", "docx_io.py").open_doc(str(a.docx))
    except Exception as e:
        print(json.dumps({"ok": False, "status": "blocked",
                          "error": f"稿件打不开（不是有效 docx）：{a.docx}（{type(e).__name__}: {e}）"},
                         ensure_ascii=False))
        return 1

    ctx = Ctx(a)
    try:
        res = stage_evidence(ctx) if a.stage == "evidence" else stage_finalize(ctx)
    except RuntimeError as e:
        print(json.dumps({"ok": False, "stage": a.stage, "status": "blocked", "error": str(e)},
                         ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
