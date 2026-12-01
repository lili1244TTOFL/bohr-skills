#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复核层：只查「对不对得上」，不下「写得好不好」的结论。

六组检查（A–F 在这里，G 合同一致性在 run.py 装配结果后）：
    A 证据锚点   每条来源能不能回到真实文件行；原文行是不是那行的子串；正文片段在不在稿里
    B 数值来源   稿子里每个数字有没有对应的证据行
    C 参数一致   参数表的取值是否真在那条来源行里、写没写进正文、同名是否自相矛盾
    D 六要素     六节在不在、是不是空节、模型声明的覆盖与产物是否一致
    E 公式渲染   稿子里的公式与 preview.html 的渲染结果逐条比：上下标、分式有没有丢
    F 改稿追溯   原稿节标题是否保留；改过的值是否记录；原稿断言是否处置

任何一条的结论都是「对不上」，不是「写得不好」。

自测：
    python scripts/audit.py --self-test    # 造坏样本，验 12 类检出；退出码 0 = 全检出
"""

import sys

sys.dont_write_bytecode = True

import argparse
import html
import re
from html.parser import HTMLParser
from pathlib import Path

NUM = re.compile(r"(?<![\w.:/\-§#])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?%?(?![\w])")
REF = re.compile(r"(?:[\w./\\-]*[A-Za-z_.][\w./\\-]*):\d+(?:-\d+)?")
ASSERT_WORDS = ("表现稳定", "稳定提升", "更好", "显著", "明显优于", "优于基线",
                "大幅提升", "效果最好", "state-of-the-art")
DERIVE_CUE = ("派生", "计数", "本稿统计", "章节数", "条目数")

SIX = ["步骤", "实验设置", "参数", "数据集与划分", "对照实验", "复现与限制"]
SIX_HEADINGS = {
    "步骤": ["步骤", "方法步骤", "实验步骤", "实验流程", "流程"],
    "实验设置": ["实验设置", "实验环境", "训练与评测设置"],
    "参数": ["参数", "超参数", "参数与来源"],
    "数据集与划分": ["数据集", "数据与划分", "数据集与划分"],
    "对照实验": ["对照", "对照实验", "基线对比", "对比实验"],
    "复现与限制": ["复现", "限制", "复现与限制", "可复现性"],
}


def norm(s: str) -> str:
    s = re.sub(r"\s+", "", s or "")
    for ch in ("**", "`", "　", "|", "〔", "〕"):
        s = s.replace(ch, "")
    return s


def tokens(s: str) -> list[str]:
    return [m.group(0) for m in NUM.finditer(s or "")]


def parse_src(src: str) -> tuple[str, int] | None:
    m = re.match(r"^(.+?):(\d+)(?:-\d+)?$", (src or "").strip())
    if not m:
        return None
    return m.group(1).strip(), int(m.group(2))


def row_tokens(row: dict) -> set[str]:
    got = set()
    for k in ("片段", "论断"):
        got |= set(tokens(row.get(k, "")))
    return got


def clean_for_numbers(text: str) -> list[str]:
    """返回逐块纯文本；去掉标题行、file:line、§节号、Q01 类编号、列表序号、URL。"""
    blocks: list[str] = []
    cur: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or re.match(r"^\|[\s:\-|]+\|?$", line.strip()):
            if cur:
                blocks.append(" ".join(cur))
                cur = []
            continue
        if re.match(r"^#{1,6}\s", line):
            if cur:
                blocks.append(" ".join(cur))
                cur = []
            continue
        if line.strip().startswith("|"):
            # 表格里整格只写节号（如 `| 3.1 |` 或 `| 3.1、3.6 |`）的，是引用不是数值
            cells = line.strip().strip("|").split("|")
            cells = [" " if re.match(r"^\s*[1-9](?:\.\d+)+(?:\s*[、,，/]\s*[1-9](?:\.\d+)+)*\s*$", c)
                     else c for c in cells]
            line = "|" + "|".join(cells) + "|"
        line = re.sub(r"\$\$[^$]+\$\$|\$[^$\n]+\$", " ", line)   # 公式数字归 E 检查
        line = re.sub(r"\d{4}-\d{2}-\d{2}|(?<!\d)\d{1,2}:\d{2}(?!\d)", " ", line)  # 日期与时刻不算实验数值
        line = REF.sub(" ", line)
        line = re.sub(r"(?:§|第|图|表|式|节)\s*\d+(?:\.\d+)*\s*[章节步类组图表]?", " ", line)
        line = re.sub(r"(?:在|见|参见|如|与|和|及)\s*[1-9](?:\.\d+)+\s*[节小]?", " ", line)
        line = re.sub(r"\b[QEPFL]\d{2,3}\b", " ", line)
        line = re.sub(r"^[\s>*\-]*\d+[.)、]\s+", " ", line)
        line = re.sub(r"第\s*[0-9一二三四五六七八九十]+\s*[章节步类组]", " ", line)
        line = line.replace("`", "")
        line = re.sub(r"https?://\S+", " ", line)
        if line.strip():
            cur.append(line)
    if cur:
        blocks.append(" ".join(cur))
    return blocks


# ---------------------------------------------------------------------------
# A 证据锚点
# ---------------------------------------------------------------------------
def check_evidence(ctx: dict) -> dict:
    rows = ctx["evidence"]
    mats = ctx["materials"]
    files = {f["rel"] for f in ctx["files"]}
    text_n = norm(ctx["text"])
    bad: list[dict] = []
    used = 0
    for r in rows:
        rid = r["id"]
        src = parse_src(r["来源"])
        if not src:
            bad.append({"code": "A01", "msg": f"{rid} 来源不是 `文件:行号`：`{r['来源']}`"})
            continue
        f, ln = src
        if f not in files:
            bad.append({"code": "A02", "msg": f"{rid} 来源文件不在输入里：`{f}`"})
            continue
        raw = mats.get((f, ln))
        if raw is None:
            bad.append({"code": "A03", "msg": f"{rid} 来源行不存在：`{f}:{ln}`"})
            continue
        used += 1
        if r["原文行"] and norm(r["原文行"]) not in norm(raw):
            bad.append({"code": "A04", "msg": f"{rid} 原文行不是 `{f}:{ln}` 的子串："
                                              f"`{r['原文行'][:40]}`"})
        if r["片段"] and norm(r["片段"]) not in text_n:
            bad.append({"code": "A05", "msg": f"{rid} 正文片段在稿子里找不到：`{r['片段'][:40]}`"})
        for t in tokens(r["论断"]):
            if t not in r["片段"] and t not in raw:
                bad.append({"code": "A06", "msg": f"{rid} 论断 `{t}` 既不在正文片段也不在来源行"})
    return {"ok": not bad, "note": f"{len(rows)} 行证据，{used} 行回到真实行", "bad": bad}


# ---------------------------------------------------------------------------
# B 数值来源
# ---------------------------------------------------------------------------
def check_numbers(ctx: dict) -> dict:
    rows = ctx["evidence"]
    derived: set[str] = set()
    for r in ctx["review"]["sections"].get("表外情形", []):
        blob = " ".join(str(v) for v in r.values())
        if any(c in blob for c in DERIVE_CUE):
            derived |= set(tokens(blob))
    param_toks = {t for p in ctx["params"] for t in tokens(p.get("取值", ""))}
    bad: list[dict] = []
    total = covered = 0
    for block in clean_for_numbers(ctx["text"]):
        for t in tokens(block):
            total += 1
            if t in derived or t in param_toks:
                covered += 1
                continue
            hit = any(
                t in row_tokens(r) and norm(r["片段"]) and norm(r["片段"]) in norm(block)
                for r in rows)
            if hit:
                covered += 1
            else:
                bad.append({"code": "B01", "msg": f"正文数字 `{t}` 没有对应证据行：…{block[:48]}…"})
    uniq, seen = [], set()
    for x in bad:
        if x["msg"] not in seen:
            seen.add(x["msg"])
            uniq.append(x)
    return {"ok": not uniq, "note": f"正文数字 {total} 个，有证据行 {covered} 个",
            "bad": uniq[:30], "total": total, "covered": covered}


# ---------------------------------------------------------------------------
# C 参数一致
# ---------------------------------------------------------------------------
COVER = {"环境版本": ("torch", "python", "cuda", "transformers", "版本", "环境"),
         "数据集": ("dataset", "数据集"),
         "划分": ("split", "划分"),
         "指标": ("metric", "指标"),
         "基线": ("baseline", "基线"),
         "命令": ("命令", "command", "train.py")}


def _cover_issue(ctx: dict) -> list[dict]:
    """参数收录面：材料里有、正文也提到，却既没进参数表也没进缺口的要素。"""
    body = ctx["text"].lower()
    mat = " ".join((ln or "").lower() for ln in ctx["materials"].values())
    names = " ".join(str(p.get("名称", "")) + " " + str(p.get("取值", ""))
                     for p in ctx["params"]).lower()
    gaps = " ".join(str(v) for r in ctx["review"]["sections"].get("材料缺口", [])
                    for v in r.values()).lower()
    bad = []
    for cat, keys in COVER.items():
        if not any(k in mat for k in keys):
            continue
        if not any(k in body for k in keys):
            continue
        if any(k in names for k in keys) or any(k in gaps for k in keys):
            continue
        bad.append({"code": "C07", "msg": f"材料与正文都有「{cat}」，但参数表与材料缺口都没收："
                                          f"补一行参数或写进缺口"})
    return bad


def check_params(ctx: dict) -> dict:
    rows, mats = ctx["params"], ctx["materials"]
    text_n = norm(ctx["text"])
    bad: list[dict] = []
    warns: list[str] = []
    seen: dict[str, str] = {}
    for i, r in enumerate(rows, 1):
        name = (r.get("名称") or r.get("参数") or "").strip()
        value = (r.get("取值") or r.get("值") or "").strip()
        src = (r.get("来源") or r.get("source") or "").strip()
        written = (r.get("写入正文") or r.get("正文位置") or r.get("是否写入正文") or "").strip()
        if not name or not value:
            bad.append({"code": "C01", "msg": f"参数表第 {i} 行缺名称或取值"})
            continue
        p = parse_src(src)
        if not p:
            bad.append({"code": "C02", "msg": f"{name} 的来源不是 `文件:行号`：`{src}`"})
            continue
        raw = mats.get(p)
        if raw is None:
            bad.append({"code": "C03", "msg": f"{name} 的来源行不存在：`{src}`"})
            continue
        if norm(value) not in norm(raw):
            vt = tokens(value)
            if not (vt and all(t in tokens(raw) for t in vt)):
                bad.append({"code": "C03", "msg": f"{name}={value} 在来源行 `{src}` 里找不到"})
        if written.startswith("未写入"):
            parts = re.split(r"[：:]", written, maxsplit=1)
            if len(parts) < 2 or not parts[1].strip():
                bad.append({"code": "C04", "msg": f"{name} 写「未写入正文」但没写理由"})
            else:
                warns.append(f"{name} 未写入正文：{parts[1].strip()}")
        elif norm(value) not in text_n:
            bad.append({"code": "C05", "msg": f"{name}={value} 标了写入正文，但稿子里找不到该取值"})
        if name in seen and seen[name] != value:
            bad.append({"code": "C06", "msg": f"参数 `{name}` 在表里有两个取值："
                                              f"{seen[name]} / {value}"})
        seen[name] = value
    bad += _cover_issue(ctx)
    return {"ok": not bad, "note": f"{len(rows)} 行参数", "bad": bad, "warns": warns}


# ---------------------------------------------------------------------------
# D 六要素
# ---------------------------------------------------------------------------
def check_six(ctx: dict) -> tuple[dict, dict]:
    text = ctx["text"]
    lines = text.splitlines()
    heads = [(i, re.match(r"^(#{1,6})\s+(.+)$", ln).group(2).strip())
             for i, ln in enumerate(lines) if re.match(r"^#{1,6}\s", ln)]
    found: dict[str, tuple[int, str]] = {}
    for k, aliases in SIX_HEADINGS.items():
        for i, h in heads:
            if any(a in h for a in aliases):
                found[k] = (i, h)
                break
    bodies: dict[str, str] = {}
    for k, (start, _h) in found.items():
        body = []
        for ln in lines[start + 1:]:
            if re.match(r"^#{1,6}\s", ln):
                break
            body.append(ln)
        bodies[k] = "\n".join(body)
    declared: dict[str, str] = {}
    for r in ctx["review"]["sections"].get("六要素覆盖", []):
        el = (r.get("要素") or r.get("六要素") or r.get("名称") or "").strip()
        if el:
            declared[el] = " ".join(str(v) for k, v in r.items()
                                    if k not in ("要素", "六要素", "名称")).strip()
    bad: list[dict] = []
    warns: list[str] = []
    for k in SIX:
        declared_yes = k in declared and any(x in declared[k] for x in
                                            ("✔", "✅", "已覆盖"))
        if k not in found:
            # 改稿态保留原稿节结构：声明 ✘ 的只进 gaps；没声明但正文里有该类词的给提示
            if ctx["mode"] == "rev" and k in declared and not declared_yes:
                continue
            if ctx["mode"] == "rev" and k not in declared and any(
                    a in ctx["text"] for a in SIX_HEADINGS[k]):
                warns.append(f"「{k}」没有独立小节，但正文里出现了该类的词：请确认内容是否齐")
                continue
            bad.append({"code": "D01", "msg": f"缺「{k}」这一节"})
        elif len(norm(bodies[k])) < 30:
            bad.append({"code": "D02", "msg": f"「{k}」只有 {len(norm(bodies[k]))} 字，算空节"})
        elif len(norm(bodies[k])) < 80:
            warns.append(f"「{k}」只有 {len(norm(bodies[k]))} 字，偏短：材料少时要有缺口说明")
    for el, cov in declared.items():
        hit = next((k for k in SIX if el in k or k in el), None)
        if hit is None:
            continue
        yes = any(x in cov for x in ("✔", "✅", "已覆盖", "是"))
        if not yes:
            why = re.sub(r"[✘❌覆盖缺未]", "", cov).strip(" |")
            if len(why) < 6:
                bad.append({"code": "D05", "msg": f"review 声明「{hit}」未覆盖，但没写原因与影响节"})
        if yes and hit not in found:
            bad.append({"code": "D03", "msg": f"review 声明「{hit}」已覆盖，但稿子里没有这一节"})
        if (not yes) and any(x in cov for x in ("✘", "❌", "未覆盖", "缺")) and hit in found:
            warns.append(f"review 说「{hit}」没覆盖，但稿子里有这一节：以稿子为准，请核对声明")
    GAP_TOPICS = {"批大小口径": ("单卡", "梯度累积"),
                  "调度/优化器细节": ("warmup", "betas", "eps"),
                  "模型结构": ("分类头", "隐藏维", "层数"),
                  "显存与并行": ("显存", "混合精度", "fp16", "bf16"),
                  "日志时区": ("时区", "utc")}
    gap_text = " ".join(str(v) for r in ctx["review"]["sections"].get("材料缺口", [])
                        for v in r.values()).lower()
    body_text = ctx["text"].lower()
    mat_text = " ".join(str(v) for v in ctx["materials"].values()).lower()
    par_text = " ".join(str(p.get("名称", "")) + str(p.get("取值", ""))
                        for p in ctx["params"]).lower()
    for topic, keys in GAP_TOPICS.items():
        hit = [k for k in keys if k in body_text]
        if not hit:
            continue
        if any(k in mat_text for k in hit) or any(k in gap_text for k in hit) or any(k in par_text for k in hit):
            continue
        bad.append({"code": "D06", "msg": f"正文提到「{topic}」（{'/'.join(hit)}），材料与缺口都没有它："
                                          f"要么给来源，要么列为待确认"})
    body_chars = 0
    for ln in ctx["text"].splitlines():
        if re.match(r"^#{1,6}\s", ln) or ln.strip().startswith("|"):
            continue
        body_chars += len(norm(ln))
    min_chars = int(ctx.get("total_min", 1500))
    if body_chars < min_chars:
        bad.append({"code": "D04", "msg": f"六节正文合计只有 {body_chars} 字（去标题与表格），"
                                          f"低于 {min_chars} 字下限：写全，不是列条目"})
    per = {k: len([r for r in ctx["evidence"]
                   if any(a in r["位置"] for a in SIX_HEADINGS[k])]) for k in SIX}
    declared_missing = [k for k in SIX if k in declared and not any(
        x in declared[k] for x in ("✔", "✅", "已覆盖"))]
    coverage = {"覆盖": [k for k in SIX if k in found and k not in declared_missing],
                "缺失": [k for k in SIX if k not in found or k in declared_missing],
                "声明": declared, "证据数": per,
                "位置": {k: (found[k][1] if k in found else "") for k in SIX}}
    return {"ok": not bad, "note": f"六节找到 {len(found)} 节", "bad": bad, "warns": warns}, coverage


# ---------------------------------------------------------------------------
# E 公式渲染
# ---------------------------------------------------------------------------
class MathSpans(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.spans: list[dict] = []
        self._depth = 0
        self._cur: dict | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "span" and self._cur is None:
            a = dict(attrs)
            if "math" in (a.get("class") or ""):
                self._cur = {"src": a.get("data-src", ""), "text": "", "html": "",
                             "sub": 0, "sup": 0}
                self._depth = 1
        elif self._cur is not None:
            self._cur["html"] += "<%s%s>" % (tag, "".join(
                ' %s="%s"' % (k, v) for k, v in attrs if v is not None))
            if tag == "span":
                self._depth += 1
            elif tag == "sub":
                self._cur["sub"] += 1
            elif tag == "sup":
                self._cur["sup"] += 1

    def handle_endtag(self, tag):
        if self._cur is not None:
            self._cur["html"] += "</%s>" % tag
            if tag == "span":
                self._depth -= 1
                if self._depth == 0:
                    self.spans.append(self._cur)
                    self._cur = None

    def handle_data(self, data):
        if self._cur is not None:
            self._cur["text"] += data
            self._cur["html"] += data


def find_formulas(text: str) -> list[str]:
    out = [m.group(1).strip() for m in re.finditer(r"\$\$(.+?)\$\$", text, re.S)]
    rest = re.sub(r"\$\$.+?\$\$", " ", text, flags=re.S)
    out += [m.group(1).strip()
            for m in re.finditer(r"(?<!\$)\$(?!\$)([^$\n]+?)\$(?!\$)", rest)]
    return out


def check_formulas(ctx: dict) -> dict:
    formulas = find_formulas(ctx["text"])
    if not formulas:
        return {"ok": True, "note": "稿子里没有公式，本项跳过（材料没给公式，不硬写）",
                "bad": [], "skipped": True}
    spans = MathSpans()
    spans.feed(ctx.get("preview_html", ""))
    rendered = {s["src"]: s for s in spans.spans}
    bad: list[dict] = []
    for i, f in enumerate(formulas, 1):
        if f.count("{") != f.count("}"):
            bad.append({"code": "E01", "msg": f"公式 {i} 花括号不配对：`{f[:50]}`"})
        n_sub = len(re.findall(r"_\{[^{}]*\}|_[A-Za-z0-9]", f))
        n_sup = len(re.findall(r"\^\{[^{}]*\}|\^[A-Za-z0-9]", f))
        got = rendered.get(html.escape(f, quote=True))
        if got is None:
            bad.append({"code": "E03", "msg": f"公式 {i} 在 preview.html 里没渲染出来：`{f[:50]}`"})
            continue
        if got["sub"] < n_sub:
            bad.append({"code": "E04", "msg": f"公式 {i} 下标丢了：源 {n_sub} 个，"
                                              f"渲染 {got['sub']} 个：`{f[:50]}`"})
        if got["sup"] < n_sup:
            bad.append({"code": "E05", "msg": f"公式 {i} 上标丢了：源 {n_sup} 个，"
                                              f"渲染 {got['sup']} 个：`{f[:50]}`"})
        for num, den in re.findall(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", f):
            if norm(num) and norm(num) not in norm(got["text"]):
                bad.append({"code": "E06", "msg": f"公式 {i} 分式分子 `{num}` 渲染后不见了"})
            if norm(den) and norm(den) not in norm(got["text"]):
                bad.append({"code": "E07", "msg": f"公式 {i} 分式分母 `{den}` 渲染后不见了"})
        n_frac = len(re.findall(r"\\frac\b", f))
        n_frac_html = len(re.findall(r'class="frac"', got["html"]))
        if n_frac_html < n_frac:
            bad.append({"code": "E09", "msg": f"公式 {i} 有 {n_frac} 个 \\frac，只渲染出 "
                                              f"{n_frac_html} 个分式结构：`{f[:50]}`"})
        residue = re.search(r"\b(frac|dfrac|tfrac|mathrm|mathbb|operatorname|text|sqrt|hat|bar|"
                            r"tilde|mathcal|mathbf|left|right)\b", got["text"])
        if residue:
            bad.append({"code": "E10", "msg": f"公式 {i} 渲染后残留命令名 `{residue.group(1)}`："
                                              f"`{got['text'][:40]}`"})
        if re.search(r"[\\{}$]", got["text"]):
            bad.append({"code": "E11", "msg": f"公式 {i} 渲染后残留转义符或花括号："
                                              f"`{got['text'][:40]}`"})
        for t in tokens(f):
            if t not in got["text"]:
                bad.append({"code": "E08", "msg": f"公式 {i} 数字 `{t}` 渲染后不见了"})
    return {"ok": not bad, "note": f"{len(formulas)} 条公式逐条比渲染", "bad": bad}


# ---------------------------------------------------------------------------
# F 改稿追溯
# ---------------------------------------------------------------------------
def check_revision(ctx: dict) -> dict:
    if ctx["mode"] != "rev":
        return {"ok": True, "note": "生成态，本项跳过", "bad": [], "skipped": True}
    text, original = ctx["text"], ctx["original"]
    text_n = norm(text)
    bad: list[dict] = []
    warns: list[str] = []
    heads = re.findall(r"^(?:\[P\d+\]\s*)?(#{2,6})\s+(.+)$", original, re.M)
    for _h, title in heads:
        if norm(title) not in text_n:
            bad.append({"code": "F01", "msg": f"原稿节标题丢了：`{title}`"})
    for r in ctx["review"]["sections"].get("修改差异", []):
        before = (r.get("原文") or r.get("原文片段") or "").strip()
        after = (r.get("改为") or r.get("改成") or "").strip()
        src = (r.get("依据") or r.get("来源") or "").strip()
        if before and after and before != after and norm(before) in text_n:
            bad.append({"code": "F02", "msg": f"修改差异说 `{before[:30]}` 改了，改后稿里还在"})
        deleted = after in ("删除", "删去") or after.startswith("（删除") or after.startswith("(删除")
        if after and not deleted and norm(after) not in text_n:
            bad.append({"code": "F03", "msg": f"修改差异里的新值 `{after[:30]}` 在改后稿里找不到"})
        if src:
            p = parse_src(src)
            if not p or p not in ctx["materials"]:
                bad.append({"code": "F04", "msg": f"修改差异的依据行不存在：`{src}`"})
    for block in re.split(r"\n\s*\n", original):
        core = re.sub(r"^\[P\d+\]\s*", "", block.strip())
        if not core or core.startswith("#"):
            continue
        if any(w in core for w in ASSERT_WORDS) and norm(core) in text_n:
            warns.append(f"原稿断言原样保留，未见处置：`{core[:40]}`")
    return {"ok": not bad, "note": f"原稿 {len(heads)} 个节标题", "bad": bad, "warns": warns}


# ---------------------------------------------------------------------------
# I 语义核对：判断由模型写在 review.md 的「语义核对」表里，脚本只核覆盖与格式
# ---------------------------------------------------------------------------
def check_semantics(ctx: dict) -> dict:
    rows = ctx["review"]["sections"].get("语义核对", [])
    if not rows:
        return {"ok": False, "note": "没有「语义核对」表",
                "bad": [{"code": "I01", "msg": "review.md 缺「语义核对」表：论断与材料主题是否相符、"
                                                "公式是否忠实，必须由你逐条判断后写下来"}]}
    bad: list[dict] = []
    gap_text = " ".join(str(v) for r in ctx["review"]["sections"].get("材料缺口", [])
                        for v in r.values())
    for n, r in enumerate(rows, 1):
        claim = (r.get("论断或公式") or r.get("论断") or "").strip()
        verdict = (r.get("主题是否相符") or r.get("相符") or r.get("判定") or "").strip()
        basis = (r.get("判断依据") or r.get("依据") or "").strip()
        if not claim:
            bad.append({"code": "I02", "msg": f"语义核对第 {n} 行缺「论断或公式」"})
            continue
        if verdict not in ("相符", "不符", "不确定"):
            bad.append({"code": "I02", "msg": f"语义核对第 {n} 行判定必须是 相符/不符/不确定：`{verdict}`"})
        if len(basis) < 4:
            bad.append({"code": "I02", "msg": f"语义核对第 {n} 行没写判断依据"})
        if verdict in ("不符", "不确定") and claim[:12] not in gap_text:
            bad.append({"code": "I03", "msg": f"语义核对判「{verdict}」的条目没进材料缺口：`{claim[:30]}`"})
    if len(rows) < 3:
        bad.append({"code": "I04", "msg": f"语义核对只有 {len(rows)} 条，至少 3 条（步骤/参数/对照各一）"})
    return {"ok": not bad, "note": f"{len(rows)} 条语义判断（模型写，脚本只核覆盖与格式）", "bad": bad}


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
def check_all(ctx: dict) -> dict:
    checks: dict[str, dict] = {}
    issues: list[dict] = []
    warns: list[str] = []
    for name, fn in (("A 证据锚点", check_evidence), ("B 数值来源", check_numbers),
                     ("C 参数一致", check_params)):
        r = fn(ctx)
        checks[name] = {"ok": r["ok"], "note": r["note"]}
        issues += r["bad"]
        warns += r.get("warns", [])
    d, coverage = check_six(ctx)
    checks["D 六要素"] = {"ok": d["ok"], "note": d["note"]}
    issues += d["bad"]
    warns += d["warns"]
    for name, fn in (("E 公式渲染", check_formulas), ("F 改稿追溯", check_revision),
                     ("I 语义核对", check_semantics)):
        r = fn(ctx)
        checks[name] = {"ok": r["ok"], "note": r["note"]}
        issues += r["bad"]
        warns += r.get("warns", [])
    b = check_numbers(ctx)
    gaps = [f"六要素缺「{k}」" for k in coverage["缺失"]]
    stats = {
        "材料文件": len(ctx["files"]),
        "材料行": sum(f["n_lines"] for f in ctx["files"]),
        "稿子字符": len(ctx["text"]),
        "稿子行": len(ctx["text"].splitlines()),
        "证据行": len(ctx["evidence"]),
        "参数行": len(ctx["params"]),
        "正文数字": b["total"],
        "有来源数字": b["covered"],
        "公式": len(find_formulas(ctx["text"])),
        "六要素证据数": coverage["证据数"],
    }
    return {"检查": checks, "未过项": issues, "提示": warns, "覆盖": coverage,
            "统计": stats, "gaps": gaps,
            "uncertainty": [r["来源"] for r in ctx["evidence"]
                            if r["来源"] and not parse_src(r["来源"])],
            "异常": [] if not issues else [{"类": "机检未过", "条数": len(issues)}]}


def unused_facts(ctx: dict, cap: int = 40) -> list[dict]:
    """材料里有、但既没进正文也没进参数表也没进缺口清单的事实（清单，不是结论）。"""
    text_n = norm(ctx["text"])
    low = ctx["text"].lower()
    pvals = {norm(p.get("取值", "")) for p in ctx["params"]}
    gap_text = " ".join(str(v) for r in ctx["review"]["sections"].get("材料缺口", [])
                        for v in r.values())
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for f in ctx.get("facts", []):
        value = (f.get("value") or "").strip()
        key = (f.get("key") or "").strip()
        if not value or len(value) > 60 or f.get("kind") == "数值行":
            continue
        if norm(value) in pvals or norm(value) in text_n:
            continue
        toks = tokens(value)
        key_hit = bool(key) and key.lower() in low and (
            not toks or any(t in ctx["text"] for t in toks))
        words = [w for w in re.findall(r"[A-Za-z]{4,}", value)]
        word_hit = bool(words) and all(w.lower() in low for w in words) and (
            not toks or any(t in ctx["text"] for t in toks))
        if key_hit or word_hit:
            continue
        if key and (key in gap_text or norm(value) in norm(gap_text)):
            continue
        ident = (f.get("file:line", ""), value)
        if ident in seen:
            continue
        seen.add(ident)
        out.append({"file:line": f.get("file:line", ""), "key": key,
                    "value": value, "raw": (f.get("raw") or "")[:100]})
        if len(out) >= cap:
            break
    return out


# ---------------------------------------------------------------------------
# 自测：造坏样本，验 12 类检出
# ---------------------------------------------------------------------------
def _base_ctx() -> dict:
    mats = {
        ("config.yaml", 1): "lr: 3e-4",
        ("config.yaml", 2): "batch_size: 64",
        ("materials.md", 3): "数据集为 PubMedQA v2.1，共 211269 条样本。",
        ("materials.md", 5): "对照基线为 BERT-base v1.2，同预算训练。",
        ("config.yaml", 10): "dataset: PubMedQA",
        ("materials.md", 7): "2026-01-01 18:22 epoch 12 done, val_acc=0.872",
    }
    text = ("# 方法与实验\n\n"
            "## 1 步骤\n\n读取 PubMedQA v2.1 的原始标注，先按划分文件拆出 train、val、test "
            "三个子集，再对训练集做 lowercase 与 SentencePiece 分词，词表大小见 config.yaml:13；"
            "最后把预处理结果缓存到本地，避免每个 epoch 重算。整个流程共 211269 条样本，"
            "每一步的输入、操作与输出都由材料里的编号步骤给出。\n\n"
            "## 2 实验设置\n\n训练与评测在同一台多卡机器上完成，软件版本见依赖清单；随机种子固定，"
            "训练轮数与早停条件按配置文件执行，验证集只用于早停与模型选择，测试集只用于最终评测。"
            "学习率 $h_{t}=3\\times10^{-4}$，批大小 64；指标定义为 "
            "$\\mathrm{acc}=\\frac{N_{\\mathrm{correct}}}{N_{\\mathrm{total}}}$。\n\n"
            "## 3 参数\n\n参数取值与来源如下表，单位与作用对象逐行给出；正文数值与表格一致。\n\n"
            "| 参数 | 取值 | 单位 | 作用对象 | 来源 |\n|-|-|-|-|-|\n"
            "| 学习率 | 3e-4 | 无量纲 | 优化器 | config.yaml:1 |\n"
            "| 批大小 | 64 | 样本/步 | 数据加载 | config.yaml:2 |\n\n"
            "## 4 数据集与划分\n\nPubMedQA v2.1 共 211269 条样本，划分比例与随机方式见 config.yaml；"
            "验证集与测试集按同一比例抽取，各子集的用途在材料中已声明，未给的字段不补。\n\n"
            "## 5 对照实验\n\n基线为 BERT-base v1.2，同预算训练，评价指标为 accuracy，"
            "验证集 accuracy 为 0.872；统计方式为三次重复取平均，材料未给标准差。\n\n"
            "## 6 复现与限制\n\n代码版本 9f3c1a2，训练命令与数据地址见 README；材料未给评测命令、"
            "未给随机种子的重复次数，属缺口，需作者补；限制条件只适用于同预算下的单数据集比较。\n")
    return {
        "text": text, "mode": "gen", "original": "", "contract": [],
        "files": [{"rel": "config.yaml", "n_lines": 2}, {"rel": "materials.md", "n_lines": 7}],
        "materials": mats,
        "evidence": [
            {"id": "E01", "位置": "4 数据集与划分", "片段": "共 211269 条样本", "论断": "211269",
             "来源": "materials.md:3", "原文行": "共 211269 条样本"},
            {"id": "E02", "位置": "3 参数", "片段": "学习率 | 3e-4", "论断": "3e-4",
             "来源": "config.yaml:1", "原文行": "lr: 3e-4"},
            {"id": "E03", "位置": "3 参数", "片段": "批大小 | 64", "论断": "64",
             "来源": "config.yaml:2", "原文行": "batch_size: 64"},
            {"id": "E04", "位置": "5 对照实验", "片段": "accuracy 为 0.872", "论断": "0.872",
             "来源": "materials.md:7", "原文行": "val_acc=0.872"},
            {"id": "E05", "位置": "1 步骤", "片段": "PubMedQA v2.1", "论断": "v2.1",
             "来源": "materials.md:3", "原文行": "PubMedQA v2.1"},
            {"id": "E06", "位置": "5 对照实验", "片段": "BERT-base v1.2", "论断": "v1.2",
             "来源": "materials.md:5", "原文行": "BERT-base v1.2"},
        ],
        "params": [
            {"名称": "学习率", "取值": "3e-4", "单位": "-", "作用对象": "优化器",
             "来源": "config.yaml:1", "写入正文": "3 参数"},
            {"名称": "批大小", "取值": "64", "单位": "样本/步", "作用对象": "数据加载",
             "来源": "config.yaml:2", "写入正文": "3 参数"},
            {"名称": "数据集", "取值": "PubMedQA", "单位": "-", "作用对象": "数据",
             "来源": "config.yaml:10", "写入正文": "3 参数"},
            {"名称": "基线", "取值": "BERT-base v1.2", "单位": "-", "作用对象": "对照",
             "来源": "materials.md:5", "写入正文": "3 参数"},
        ],
        "review": {"status": "success", "reason": "", "sections": {
            "六要素覆盖": [{"要素": k, "覆盖": "✔", "说明": ""} for k in SIX],
            "语义核对": [{"论断或公式": "参数取值与配置一致", "材料依据": "config.yaml:1",
                       "主题是否相符": "相符", "判断依据": "正文取自配置行"},
                      {"论断或公式": "数据集名称一致", "材料依据": "materials.md:3",
                       "主题是否相符": "相符", "判断依据": "名称同源"},
                      {"论断或公式": "早停表述不强化", "材料依据": "materials.md:7",
                       "主题是否相符": "相符", "判断依据": "沿用材料原话"}],
            "修改差异": [], "材料缺口": [], "冲突裁定": [], "表外情形": []}},
        "facts": [], "preview_html": "", "output_contract": [], "total_min": 300,
    }


def self_test() -> int:
    import run as engine  # noqa
    fails: list[str] = []
    ctx = _base_ctx()
    ctx["preview_html"] = engine.md_to_html(ctx["text"], "t")
    r = check_all(ctx)
    if r["未过项"]:
        fails.append("好样本有未过项：" + "；".join(x["msg"] for x in r["未过项"]))

    def mutate(fn, code: str, label: str):
        c = _base_ctx()
        c["preview_html"] = engine.md_to_html(c["text"], "t")
        fn(c)
        got = check_all(c)
        codes = {x["code"] for x in got["未过项"]}
        if code not in codes:
            fails.append(f"{label}：期望 {code}，实际 {sorted(codes)}")

    mutate(lambda c: c["evidence"].__setitem__(1, dict(c["evidence"][1], 来源="config.yaml:99")),
           "A03", "来源行不存在")
    mutate(lambda c: c["evidence"].__setitem__(1, dict(c["evidence"][1], 原文行="lr: 9e-9")),
           "A04", "原文行不是子串")
    mutate(lambda c: c.__setitem__("text", c["text"] + "\n\n在 test 集上达到 0.931 的准确率。\n"),
           "B01", "无来源数值")
    mutate(lambda c: c["params"].append({"名称": "训练轮数", "取值": "12", "单位": "轮",
                                        "作用对象": "训练", "来源": "config.yaml:1",
                                        "写入正文": "3 参数"}), "C03", "参数取值不在来源行")
    mutate(lambda c: c.__setitem__("text", c["text"].replace("## 6 复现与限制", "## 6 其他")),
           "D01", "缺节")
    mutate(lambda c: c.__setitem__("total_min", 5000), "D04", "正文总字数不足")
    mutate(lambda c: c["review"]["sections"]["语义核对"].append({"论断或公式": "模型优于基线", "材料依据": "materials.md:7", "主题是否相符": "不符", "判断依据": "材料没有基线指标"}), "I03", "语义不符未进缺口")
    mutate(lambda c: c.__setitem__("preview_html", c["preview_html"].replace("<sub>", "<i>")),
           "E04", "下标渲染丢失")
    mutate(lambda c: c.__setitem__("text", c["text"].replace("$h_{t}=3\\times10^{-4}$",
                                                             "$h_{t}=3\\times10^{-4$")),
           "E01", "公式花括号不配对")
    mutate(lambda c: c.__setitem__("preview_html",
                                   c["preview_html"].replace('class="frac"', 'class="xfrac"')),
           "E09", "嵌套分式没渲染成分式")
    mutate(lambda c: c.__setitem__("preview_html",
                                   c["preview_html"].replace('<span class="num">',
                                                             'frac <span class="num">')),
           "E10", "渲染后残留命令名")
    mutate(lambda c: c.__setitem__("preview_html",
                                   c["preview_html"].replace("<sub>", "{<i>")),
           "E11", "渲染后残留花括号")

    def rev_mut(c):
        c["mode"] = "rev"
        c["original"] = "# 3 方法与实验\n\n[P01] ## 3.1 实验设置\n\n我们在多卡上训练。\n"
        c["text"] = c["text"].replace("## 2 实验设置", "## 2 X")
        c["review"]["sections"]["修改差异"] = [
            {"原文": "学习率设为 0.01", "改为": "学习率 3e-4", "依据": "config.yaml:1"}]
    mutate(rev_mut, "F01", "原稿节标题丢失")

    if fails:
        print("自测 FAIL：")
        for f in fails:
            print(" -", f)
        return 1
    print("自测通过：好样本 0 未过项；坏样本 13 类全部检出"
          "（A03 / A04 / B01 / C03 / D01 / D04 / E01 / E04 / E09 / E10 / E11 / F01 / I03）")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="复核层自测")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    sys.exit(main())
