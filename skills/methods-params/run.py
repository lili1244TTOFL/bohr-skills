#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方法与实验章节写作：两段式 Skill（模型写稿，脚本只摊材料与复核）。

用法
    python run.py --stage evidence --input /input --work /app/work --out /app/output
    （中间由调用方模型写 work/ 下四份文件）
    python run.py --stage finalize --input /input --work /app/work --out /app/output

两段各做什么
    evidence  只摊材料：materials.md（逐行 file:line）、facts.tsv（候选事实，不是结论）、
              manuscript.md（原稿分段号）、guide.md（本轮任务单）、input_sha.json。
    finalize  只复核：读模型写的稿子/证据表/参数表/review.md，跑七组机检，
              产出 out/result.json、out/体检.md、out/preview.html。
              不写稿、不改稿、不替模型下结论；状态取模型写在 review.md 里的值。

退出码
    0  正常（status 可能是 success / partial / awaiting_model_output）
    1  材料缺失或输入不可读（status=blocked，仍写 result.json）
    2  参数错误（例如 finalize 前没跑 evidence）
"""

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import html
import json
import re
import shutil
import time
from pathlib import Path

VERSION = "3.2.0"

# 白模（不带 Skill 的基础 Agent）在同一任务、同一输入下的正文字符数。
# 取值来自 docs/对比与边界.md 第二节「白模·生成」列 5968；它是对照分母，不是本包实测值。
# tests/run_cases.py 会核这两个数字一致，改文档就要同步改这里。
WHITE_BASELINE_CHARS = 5968
WHITE_BASELINE_DOC = "docs/对比与边界.md 第二节「白模·生成」正文字符"

SIX = ["步骤", "实验设置", "参数", "数据集与划分", "对照实验", "复现与限制"]
SKIP_NAMES = {"task.md", "case.json", "judgments.json", "element_worksheet.md",
              "schema.json", "missing_input.md"}
SKIP_DIRS = {"work", "out", ".git", "__pycache__", "node_modules", ".venv",
             "output", "outputs", "_work", "_out"}
UNREADABLE_SUFFIX = {".pdf", ".docx", ".doc", ".xlsx", ".pptx", ".zip", ".png",
                     ".jpg", ".jpeg", ".gif", ".bmp", ".bin"}

MATERIAL_NOTE = "候选事实，不是结论；每条都要你回原文核过再写进稿子"


class MaterialError(Exception):
    """材料层错误：找不到、读不了、形状不对。"""


# ---------------------------------------------------------------------------
# 读文件与发现材料
# ---------------------------------------------------------------------------
def read_text(path: Path) -> tuple[str, str]:
    """按 utf-8-sig → utf-8 → gb18030 顺序试，返回 (文本, 编码)。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=enc), enc
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace"), "utf-8(replace)"


def classify(name: str) -> str:
    low = name.lower()
    if low.startswith("requirements") or low.startswith("environment."):
        return "依赖"
    if re.match(r"(manuscript|draft|paper|原稿|正文)", low):
        return "正文"
    suffix = Path(low).suffix
    if suffix in (".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".json"):
        return "配置"
    if suffix == ".log":
        return "日志"
    if suffix in (".py", ".js", ".ts", ".r", ".java", ".sh", ".ipynb", ".m", ".cpp", ".c"):
        return "代码"
    if low in ("readme.md", "readme.txt", "materials.md", "notes.md", "说明.md"):
        return "说明"
    if suffix in (".md", ".txt", ".tex", ".rst", ".csv", ".tsv"):
        return "说明"
    return "其他"


def discover(root: Path) -> tuple[list[dict], list[dict]]:
    """返回 (可读文本文件, 不可解析文件)。不读 task.md / case.json / 工作目录。"""
    files: list[dict] = []
    skipped: list[dict] = []
    if root.is_file():
        cand = [root]
        root = root.parent
    else:
        cand = sorted(p for p in root.rglob("*") if p.is_file())
    for p in cand:
        rel = p.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in Path(rel).parts[:-1]):
            continue
        if p.name in SKIP_NAMES:
            continue
        try:
            size = p.stat().st_size
        except OSError:
            skipped.append({"rel": rel, "原因": "取不到文件大小"})
            continue
        if p.suffix.lower() in UNREADABLE_SUFFIX:
            skipped.append({"rel": rel, "原因": f"{p.suffix} 是二进制，本 Skill 只处理 UTF-8 文本；"
                                               "需先转成文本再跑"})
            continue
        try:
            text, enc = read_text(p)
        except PermissionError:
            skipped.append({"rel": rel, "原因": "无读权限（权限不足）"})
            continue
        except OSError as exc:
            skipped.append({"rel": rel, "原因": f"读不了：{exc}"})
            continue
        lines = text.splitlines()
        files.append({"path": p, "rel": rel, "type": classify(p.name),
                      "lines": lines, "n_lines": len(lines), "bytes": size,
                      "encoding": enc, "sha16": hashlib.sha256(
                          text.encode("utf-8")).hexdigest()[:16]})
    return files, skipped


def write_materials(work: Path, files: list[dict], skipped: list[dict]) -> None:
    out = ["# 材料全文（逐行编号）", "",
           "> 由 `run.py --stage evidence` 生成。每行前缀 `文件:行号 | ` 就是证据单位，",
           "> 写 `evidence.md` 的「来源」「材料原文行」两列时直接取用。", ""]
    if not files:
        out += ["（没有可读文本材料。）", ""]
    for f in files:
        out.append(f"## {f['rel']}（{f['type']}，{f['n_lines']} 行，{f['bytes']} 字节，"
                   f"编码 {f['encoding']}）")
        out.append("")
        out.append("```text")
        for i, line in enumerate(f["lines"], 1):
            out.append(f"{f['rel']}:{i} | {line}")
        out.append("```")
        out.append("")
    if skipped:
        out += ["## 没进材料的文件", "", "| 文件 | 原因 |", "|-|-|"]
        out += [f"| {s['rel']} | {s['原因']} |" for s in skipped]
        out.append("")
    (work / "materials.md").write_text("\n".join(out), encoding="utf-8")


# ---------------------------------------------------------------------------
# 候选事实（只做索引，不下结论）
# ---------------------------------------------------------------------------
RE_KV = re.compile(r"^\s*(?:[-*]\s*)?([A-Za-z_][\w.\-/]{0,40})\s*[:=]\s*(\S.*?)\s*$")
RE_CN_KV = re.compile(
    r"([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z0-9_/]{1,12})"
    r"(?:为|是|设为|取|：|:)?\s*"
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?(?:\s*[xA-Za-z\u4e00-\u9fa5/]+)?)")
RE_STEP = re.compile(r"^\s*(\d+)[.)、]\s*(.+?)\s*$")
RE_LOG = re.compile(r"^\s*\[?\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}[^\s]*\]?\s+(.+)$")
RE_CMD = re.compile(r"\b(python3?|bash|sh|pip|conda|docker|make|torchrun|nohup)\s+([^\n]{3,120})")
RE_URL = re.compile(r"https?://[^\s)）]+")
RE_VER = re.compile(r"[A-Za-z_][\w.\-]*\s*(?:==|>=|<=|~=)\s*[\w.\-+]+")
RE_HASH = re.compile(r"\b[0-9a-f]{7,40}\b")
RE_NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?(?![\w.])")


def candidate_facts(files: list[dict], limit: int = 600) -> list[dict]:
    rows: list[dict] = []
    for f in files:
        for i, line in enumerate(f["lines"], 1):
            if not line.strip():
                continue
            hits: list[tuple[str, str, str]] = []
            m = RE_KV.match(line)
            if m:
                hits.append(("键值", m.group(1), m.group(2)[:120]))
            for m in RE_CN_KV.finditer(line):
                hits.append(("中文键值", m.group(1).strip(), m.group(2).strip()[:40]))
            m = RE_STEP.match(line)
            if m:
                hits.append(("编号步骤", m.group(1), m.group(2)[:120]))
            m = RE_LOG.match(line)
            if m:
                hits.append(("带时间日志", "", m.group(1)[:120]))
            for m in RE_CMD.finditer(line):
                hits.append(("命令", m.group(1), m.group(2)[:120]))
            for m in RE_URL.finditer(line):
                hits.append(("地址", "", m.group(0)[:120]))
            for m in RE_VER.finditer(line):
                hits.append(("依赖版本", "", m.group(0)[:120]))
            for m in RE_HASH.finditer(line):
                hits.append(("提交号/校验和", "", m.group(0)))
            if not hits:
                nums = RE_NUM.findall(line)
                if nums:
                    hits.append(("数值行", "", line.strip()[:120]))
            for kind, key, value in hits:
                rows.append({"file": f["rel"], "line": i, "kind": kind,
                             "key": key, "value": value,
                             "raw": line.strip()[:160]})
            if len(rows) >= limit:
                return rows
    return rows


def write_facts(work: Path, rows: list[dict]) -> None:
    head = ["id", "file:line", "kind", "key", "value", "raw"]
    out = ["\t".join(head)]
    for n, r in enumerate(rows, 1):
        out.append("\t".join(["F%03d" % n, f"{r['file']}:{r['line']}", r["kind"],
                              r["key"].replace("\t", " "), r["value"].replace("\t", " "),
                              r["raw"].replace("\t", " ")]))
    (work / "facts.tsv").write_text("\n".join(out) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 原稿与任务单
# ---------------------------------------------------------------------------
def write_manuscript(work: Path, ms_files: list[dict]) -> bool:
    if not ms_files:
        (work / "manuscript.md").write_text(
            "# 原稿\n\n（本次输入没有原稿：这是生成态，直接写 `methods_section.md`。）\n",
            encoding="utf-8")
        return False
    out = ["# 原稿（带段号）", "",
           "> 改稿态：原稿的每一段都带 `[Pnn]`。改完的 `manuscript_revised.md` 要保留原有节标题，",
           "> 修改逐条写进 `review.md` 的「修改差异」。", ""]
    n = 0
    for f in ms_files:
        out.append(f"**来自 {f['rel']}**")
        out.append("")
        for block in re.split(r"\n\s*\n", "\n".join(f["lines"])):
            block = block.strip("\n")
            if not block.strip():
                continue
            n += 1
            out.append(f"[P{n:02d}] {block}")
            out.append("")
    (work / "manuscript.md").write_text("\n".join(out), encoding="utf-8")
    return True


def output_contract(root: Path) -> tuple[str, list, dict]:
    """读 case.json：返回 (case_id, 合同字段列表, 原始对象)。"""
    cj = root / "case.json"
    if not cj.exists():
        return root.name or "case", [], {}
    try:
        obj = json.loads(read_text(cj)[0])
    except (OSError, json.JSONDecodeError):
        return root.name or "case", [], {}
    cid = str(obj.get("case_id") or obj.get("id") or root.name or "case")
    oc = obj.get("output_contract")
    fields: list = []
    if isinstance(oc, list):
        fields = [str(x) for x in oc]
    elif isinstance(oc, dict):
        fields = [str(k) for k in oc]
    return cid, fields, obj


def write_guide(work: Path, root: Path, files: list[dict], skipped: list[dict],
                case_id: str, contract: list, revision: bool) -> None:
    lines: list[str] = []
    add = lines.append
    add("# 本轮任务单（run.py --stage evidence 生成）")
    add("")
    add(f"- case_id：`{case_id}`")
    add(f"- 输入目录：`{root}`")
    add(f"- 形态：**{'改稿态' if revision else '生成态'}**"
        + ("（输入有原稿，要交改好的完整稿件）" if revision else "（输入无原稿，要交新写的章节）"))
    add(f"- 合同字段（case.json 的 output_contract）："
        + ("、".join(f"`{x}`" for x in contract) if contract else "（未给，按题面三项）"))
    add("")
    add("## 一、输入清单")
    add("")
    add("| 文件 | 类型 | 行数 | 字节 | 可作证据 |")
    add("|-|-|-|-|-|")
    for f in files:
        add(f"| {f['rel']} | {f['type']} | {f['n_lines']} | {f['bytes']} | 是 |")
    for s in skipped:
        add(f"| {s['rel']} | 跳过 | - | - | 否：{s['原因']} |")
    add("")
    add("## 二、你要产出什么（写进 work/，文件名不要改）")
    add("")
    add("| 文件 | 写什么 | 复核会查什么 |")
    add("|-|-|-|")
    if revision:
        add("| `manuscript_revised.md` | 改好的**完整稿件**：保留原稿节标题，改值/补写/标待确认 | 原节标题是否还在；改过的值是否有来源；原稿断言是否处置 |")
    else:
        add("| `methods_section.md` | 方法与实验章节成稿（六节，正文不是条目罗列） | 六节是否齐、有无空节；每个数字有没有来源行 |")
    add("| `evidence.md` | 事实与来源映射：一行一条「正文片段 → 来源 file:line → 材料原文行」 | 来源行是否存在、原文行是否是那行的子串、正文片段是否真在稿里 |")
    add("| `params.md` | 参数表：名称/取值/单位/作用对象/来源/写入正文 | 取值是否在那条来源行里、写没写进正文 |")
    add("| `review.md` | 状态、六要素覆盖、修改差异、材料缺口、冲突裁定、表外情形 | 状态与体检不一致时会报 `与模型状态不符`（只报不改） |")
    add("")
    add("篇幅：六节正文合计不少于 1500 字（中文，不含表格与公式）；每节 2–5 段，一段一句事实，"
        "不要把四要素压成一句。改稿态按总正文计，六要素可以挂在原稿各节的三级标题下，"
        "不要求六个二级标题。同一缺口只说一次，不要用「待作者确认」句式凑字数。"
        "少于 30 字才算空节（D02），30–80 字只给提示。")
    add("")
    add("## 三、格式模板（照抄表头，列名不要改）")
    add("")
    add("`evidence.md`：")
    add("")
    add("```markdown")
    add("| # | 正文位置 | 正文片段 | 数值或论断 | 来源 | 材料原文行 |")
    add("|-|-|-|-|-|-|")
    add("| E01 | 3 参数 | 学习率设为 3e-4 | 3e-4 | config.yaml:1 | lr: 3e-4 |")
    add("```")
    add("")
    add("- 「正文片段」必须从稿子里**原样复制**连续的一段，不要改写；复核会拿它回稿子里找。"
        "表格单元格里的值，片段只抄单元格文字、不要带竖线，复核会去掉竖线再比。")
    add("- 「来源」写 `文件:行号`；「材料原文行」抄 `work/materials.md` 里那一行**竖线后**的原文，"
        "复核会核它是不是该行的子串。")
    add("- 稿子里每个数字、每个关键论断都要有一行；写不进去的材料事实另起一节"
        "「## 未写入正文的材料事实」说明理由。")
    add("- 清不掉的未过项：写进 `review.md` 的 `## 表外情形`，情形列写体检码（如 `B01`），"
        "处置列写为什么清不掉。")
    add("")
    add("`params.md`（Markdown 表，表头照抄）：")
    add("")
    add("```markdown")
    add("| 名称 | 取值 | 单位 | 作用对象 | 来源 | 写入正文 |")
    add("|-|-|-|-|-|-|")
    add("| 学习率 | 3e-4 | 无量纲 | 优化器 | config.yaml:1 | 3.3 参数 |")
    add("```")
    add("")
    add("「写入正文」填稿子里实际的节名（按你的标题写，如 `3.3 参数`）；"
        "没写进正文的填 `未写入：理由`。")
    add("")
    add("`review.md`：")
    add("")
    add("```markdown")
    add("status: success")
    add("status_reason: 主产物已产出，材料冲突已裁定")
    add("")
    add("## 六要素覆盖")
    add("| 要素 | 覆盖 | 说明 |")
    add("|-|-|-|")
    add("| 步骤 | ✔ | 三步，各带输入/输出/判断条件 |")
    add("| 实验设置 | ✔ | |")
    add("| 参数 | ✔ | |")
    add("| 数据集与划分 | ✔ | |")
    add("| 对照实验 | ✔ | |")
    add("| 复现与限制 | ✘ | 材料未给评测命令，已进材料缺口 |")
    add("")
    add("## 修改差异")
    add("| # | 位置 | 原文 | 改为 | 依据 |")
    add("## 材料缺口")
    add("| # | 缺什么 | 影响哪节 | 建议 |")
    add("## 冲突裁定")
    add("| 参数 | 取值A/来源 | 取值B/来源 | 裁定 |")
    add("## 表外情形")
    add("| # | 情形 | 处置 | 依据 |")
    add("```")
    add("")
    add("`表外情形` 一表两用：六类之外的写作取舍，以及稿子里的**派生数字**（章节数、条目数、"
        "由材料值算出来的数）。派生数字写「派生数字」并给算式，复核才认。")
    add("")
    add("## 四、六类要素清单（缺一类就要在 review.md 的覆盖表里写清原因）")
    add("")
    for k in SIX:
        add(f"- **{k}**：{SIX_HINT[k]}")
    add("")
    add("## 五、写之前先看这三份")
    add("")
    add("- `work/materials.md`：材料全文，每行带 `文件:行号`，引用就抄这个前缀。")
    add("- `work/facts.tsv`：脚本按行扫出来的候选事实（键值/步骤/日志/命令/版本）。"
        "它只是索引，**不是结论**；哪条算数、归哪一节，由你判。")
    add("- `work/manuscript.md`：原稿（生成态为空）。")
    add("")
    add("## 六、状态怎么定（状态由你写，脚本不代填）")
    add("")
    add("| 状态 | 什么时候 |")
    add("|-|-|")
    add("| `success` | 主产物已产出（章节或改稿完整），材料冲突已裁定 |")
    add("| `partial` | 主产物不完整，或同一参数多来源取值不同且未裁定 |")
    add("| `blocked` | 材料缺到写不出主产物（此时不要硬凑） |")
    add("")
    add("材料缺项（缺 std、缺评测命令、缺版本）只进「材料缺口」，不因此降 `partial`。")
    add("")
    add("## 七、写完跑这一条")
    add("")
    add("```bash")
    add("python run.py --stage finalize --input %s --work %s --out %s"
        % (root, work, work.parent / "out"))
    add("```")
    add("")
    add("看 `out/体检.md` 的「未过项」。未过项不空就回上一步改稿，改完再跑一次。")
    add("`result.json` 的 `status` 取你写在 `review.md` 的值；体检只报不改。")
    add("")
    add("## 八、三条禁止")
    add("")
    add("1. 不许把材料里没有的数写进正文（体检会逐个数核来源）。")
    add("2. 不许把「待作者确认」的项写成已确认的事实。")
    add("3. 不许改 `review.md` 的状态去迁就体检；状态错了就改状态并写原因。")
    (work / "guide.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


SIX_HINT = {
    "步骤": "每步的输入、操作、输出、判断条件；多步不要压成一句。",
    "实验设置": "训练/验证/测试分开写；硬件、软件版本、运行环境、随机种子、重复次数。",
    "参数": "名称、取值、单位、作用对象、来源；正文数值与参数表要一致。",
    "数据集与划分": "名称、版本、规模、预处理、划分比例与方式、各子集用途。",
    "对照实验": "基线对象与版本、对照条件是否同预算、评价指标、指标值、统计方式。",
    "复现与限制": "代码版本、环境、命令、数据获取；限制落到具体失效场景。",
}


# ---------------------------------------------------------------------------
# 读模型产物（宽容解析）
# ---------------------------------------------------------------------------
def parse_md_table(text: str, start: str | None = None, end: str | None = None) -> list[dict]:
    """从 markdown 里取第一张表。返回 [{表头: 值}]，空表返回 []。"""
    lines = text.splitlines()
    if start:
        idx = next((i for i, ln in enumerate(lines)
                    if ln.strip().startswith("#") and start in ln), None)
        if idx is None:
            return []
        lines = lines[idx + 1:]
    if end:
        idx = next((i for i, ln in enumerate(lines)
                    if ln.strip().startswith("#") and end in ln), None)
        if idx is not None:
            lines = lines[:idx]
    rows = [ln.strip() for ln in lines if ln.strip().startswith("|")]
    if len(rows) < 2:
        return []
    def split(r: str) -> list[str]:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        return cells
    header = split(rows[0])
    body = [r for r in rows[1:] if not re.match(r"^\|[\s:\-|]+\|?$", r)]
    out = []
    for r in body:
        cells = split(r)
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        out.append({header[i].strip("*# "): cells[i] for i in range(len(header))})
    return out


def pick(row: dict, *names: str) -> str:
    for n in names:
        if n in row and str(row[n]).strip():
            return str(row[n]).strip()
    for k, v in row.items():
        for n in names:
            if n in k and str(v).strip():
                return str(v).strip()
    return ""


def parse_evidence(path: Path) -> tuple[list[dict], list[str]]:
    if not path.exists():
        return [], ["缺 `evidence.md`：事实与来源映射没有落盘"]
    text = read_text(path)[0]
    main = re.split(r"\n##\s*未写入", text, maxsplit=1)[0]
    rows = parse_md_table(main)
    items, errs = [], []
    for n, r in enumerate(rows, 1):
        item = {"id": pick(r, "#", "id", "编号") or f"E{n:02d}",
                "位置": pick(r, "正文位置", "位置", "章节"),
                "片段": pick(r, "正文片段", "片段", "句子"),
                "论断": pick(r, "数值或论断", "数值", "论断", "取值"),
                "来源": pick(r, "来源", "source"),
                "原文行": pick(r, "材料原文行", "原文行", "原文", "raw")}
        if not any(item[k] for k in ("片段", "论断", "来源")):
            continue
        items.append(item)
    if not items:
        errs.append("`evidence.md` 里没有能解析的表格行（表头要含：正文片段 / 数值或论断 / 来源 / 材料原文行）")
    return items, errs


def parse_unwritten(path: Path) -> list[dict]:
    """读 evidence.md 的「未写入正文的材料事实」一节（模型写的，不是脚本推的）。"""
    if not path.exists():
        return []
    text = read_text(path)[0]
    parts = re.split(r"\n##\s*未写入[^\n]*\n", text, maxsplit=1)
    if len(parts) < 2:
        return []
    rows = parse_md_table(parts[1])
    out = []
    for r in rows:
        out.append({k: str(v).strip() for k, v in r.items()})
    return out


def parse_params(path: Path) -> tuple[list[dict], list[str]]:
    if not path.exists():
        return [], ["缺 `params.md`：参数表没有落盘"]
    text = read_text(path)[0]
    rows = parse_md_table(text)
    if not rows:
        return [], ["`params.md` 里没有能解析的表格行（表头要含：名称 / 取值 / 单位 / 作用对象 / 来源 / 写入正文）"]
    return rows, []


def parse_review(path: Path) -> tuple[dict, list[str]]:
    if not path.exists():
        return {"status": "", "reason": "", "sections": {}}, ["缺 `review.md`：状态与边界没有落盘"]
    text = read_text(path)[0]
    m = re.search(r"^\s*(?:status|状态)\s*[:：]\s*`?([A-Za-z_]+)`?", text, re.M)
    status = (m.group(1).strip().lower() if m else "")
    reason = ""
    m2 = re.search(r"^\s*(?:status_reason|状态理由)\s*[:：]\s*(.+)$", text, re.M)
    if m2:
        reason = m2.group(1).strip()
    sections: dict[str, list[dict]] = {}
    parts = re.split(r"^##\s+(.+)$", text, flags=re.M)
    blocks: dict[str, str] = {}
    for i in range(1, len(parts) - 1, 2):
        blocks[parts[i].strip()] = parts[i + 1]
    for key in ("六要素覆盖", "修改差异", "材料缺口", "冲突裁定", "表外情形", "语义核对"):
        body = next((v for k, v in blocks.items() if key in k), "")
        sections[key] = parse_md_table(body) if body else []
    return {"status": status, "reason": reason, "sections": sections,
            "text": text}, []


def parse_facts(path: Path) -> list[dict]:
    """读回脚本自己写的候选事实索引（只用于统计「材料里有、稿子里没用」的清单）。"""
    if not path.exists():
        return []
    lines = read_text(path)[0].splitlines()
    if not lines:
        return []
    header = lines[0].split("\t")
    out = []
    for ln in lines[1:]:
        cells = ln.split("\t")
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        out.append(dict(zip(header, cells)))
    return out


# ---------------------------------------------------------------------------
# preview.html：把稿子渲染成可看的 HTML（公式按 sub/sup 渲染）
# ---------------------------------------------------------------------------
GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
         "theta": "θ", "lambda": "λ", "mu": "μ", "sigma": "σ", "omega": "ω",
         "phi": "φ", "psi": "ψ", "eta": "η", "rho": "ρ", "tau": "τ"}


SYMBOL = {"cdot": "·", "times": "×", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
          "approx": "≈", "sum": "Σ", "prod": "∏", "pm": "±", "infty": "∞",
          "partial": "∂", "nabla": "∇", "rightarrow": "→", "to": "→", "in": "∈"}


WRAPPERS = {"text", "mathrm", "mathbb", "operatorname", "hat", "bar", "tilde",
            "mathcal", "mathbf", "mathit", "textbf", "textit"}


def _match_brace(s: str, i: int) -> int:
    """s[i] 是 `{`，返回配对的 `}` 下标；不配对返回 -1。"""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    return -1


def _render_expr(s: str) -> str:
    """递归渲染一段 LaTeX。支持嵌套花括号，因此 \\frac{N_{\\mathrm{a}}}{N} 也能出分式。"""
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)", s[i:])
            if m:
                name = m.group(1)
                i += len(m.group(0))
                while i < n and s[i] == " ":
                    i += 1
                if name == "frac" and i < n and s[i] == "{":
                    j = _match_brace(s, i)
                    if j > 0:
                        num, i = s[i + 1:j], j + 1
                        while i < n and s[i] == " ":
                            i += 1
                        if i < n and s[i] == "{":
                            k = _match_brace(s, i)
                            if k > 0:
                                den, i = s[i + 1:k], k + 1
                                out.append('<span class="frac"><span class="num">%s</span>'
                                           '<span class="bar">&#8260;</span>'
                                           '<span class="den">%s</span></span>'
                                           % (_render_expr(num), _render_expr(den)))
                                continue
                if name == "sqrt" and i < n and s[i] == "{":
                    j = _match_brace(s, i)
                    if j > 0:
                        out.append("&#8730;(%s)" % _render_expr(s[i + 1:j]))
                        i = j + 1
                        continue
                if name in WRAPPERS and i < n and s[i] == "{":
                    j = _match_brace(s, i)
                    if j > 0:
                        out.append(_render_expr(s[i + 1:j]))
                        i = j + 1
                        continue
                out.append(GREEK.get(name, SYMBOL.get(name, name)))
                continue
            if i + 1 < n:
                ch = s[i + 1]
                if ch in ",;!":
                    out.append(" ")
                elif ch == " ":
                    out.append(" ")
                elif ch in "_%{}&$#":
                    out.append(ch)
                else:
                    out.append(ch)
                i += 2
                continue
            i += 1
            continue
        if c in "_^":
            i += 1
            while i < n and s[i] == " ":
                i += 1
            if i < n and s[i] == "{":
                j = _match_brace(s, i)
                body = s[i + 1:j] if j > 0 else ""
                i = (j + 1) if j > 0 else i
            else:
                body = s[i] if i < n else ""
                i += 1
            tag = "sub" if c == "_" else "sup"
            out.append("<%s>%s</%s>" % (tag, _render_expr(body), tag))
            continue
        if c == "{":
            j = _match_brace(s, i)
            body = s[i + 1:j] if j > 0 else ""
            out.append(_render_expr(body))
            i = (j + 1) if j > 0 else i + 1
            continue
        if c in " \t":
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def render_math(src: str) -> str:
    """LaTeX → HTML 片段。花括号按配对递归处理，不做正则硬套。"""
    return _render_expr(html.escape(html.unescape(src), quote=False))


def inline_md(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    def math(m: re.Match) -> str:
        src = m.group(1)
        return ('<span class="math" data-src="%s">%s</span>'
                % (html.escape(src, quote=True), render_math(src)))
    s = re.sub(r"\$(.+?)\$", math, s)
    return s


def md_to_html(md: str, title: str) -> str:
    out: list[str] = []
    in_code = False
    in_table = False
    first_row = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            if in_table:
                out.append("</table>")
                in_table = False
            if in_code:
                out.append("</code></pre>")
            else:
                out.append("<pre><code>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line, quote=False))
            continue
        if line.strip().startswith("|"):
            if re.match(r"^\|[\s:\-|]+\|?$", line.strip()):
                continue
            if not in_table:
                out.append('<table class="md">')
                in_table = True
                first_row = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            tag = "th" if first_row else "td"
            first_row = False
            out.append("<tr>" + "".join(f"<{tag}>{inline_md(c)}</{tag}>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{inline_md(m.group(2))}</h{lvl}>")
            continue
        if re.match(r"^\s*([-*]|\d+[.)])\s+", line):
            out.append("<p class=\"li\">" + inline_md(line.strip()) + "</p>")
            continue
        if not line.strip():
            out.append("")
            continue
        out.append("<p>" + inline_md(line) + "</p>")
    if in_table:
        out.append("</table>")
    if in_code:
        out.append("</code></pre>")
    body = "\n".join(out)
    return ("<!doctype html><html lang=\"zh\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(title)}</title><style>"
            "body{max-width:860px;margin:32px auto;font:16px/1.7 -apple-system,"
            "'Segoe UI','Microsoft YaHei',sans-serif;color:#222;padding:0 16px}"
            "table.md{border-collapse:collapse;margin:12px 0;font-size:14px}"
            "table.md td,table.md th{border:1px solid #ccc;padding:4px 8px}"
            ".math{font-family:'Cambria Math',serif;background:#f6f8fa;padding:0 3px}"
            ".frac{display:inline-flex;flex-direction:column;vertical-align:middle;"
            "text-align:center;font-size:.9em}.frac .bar{display:none}"
            ".frac .num{border-bottom:1px solid #222;padding:0 2px}"
            ".num,.den{padding:0 2px}code{background:#f2f2f2;padding:1px 4px}"
            "sub,sup{font-size:.75em}</style></head><body>"
            f"<h1>{html.escape(title)}</h1>\n{body}\n</body></html>")


# ---------------------------------------------------------------------------
# 收尾与结果装配
# ---------------------------------------------------------------------------
def rel_out(path: Path, out: Path) -> str:
    try:
        return path.relative_to(out).as_posix()
    except ValueError:
        return path.as_posix()


def copy_into(src: Path, out: Path) -> str:
    """按字节复制：out 里的成稿与 work 里模型写的文件逐字节相同，sha16 才对得上。"""
    dst = out / src.name
    shutil.copyfile(src, dst)
    return dst.name


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def run_finalize(root: Path, work: Path, out: Path, case_id: str, contract: list,
                 files: list[dict], skipped: list[dict], t0: float) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
    import audit  # noqa: E402

    guide = work / "guide.md"
    if not guide.exists():
        print(json.dumps({"ok": False, "error": "先跑 --stage evidence：work/guide.md 不存在"},
                         ensure_ascii=False))
        return 2
    revision = (work / "mode.txt").exists() and read_text(work / "mode.txt")[0].strip() == "rev"
    if not (work / "mode.txt").exists():
        m = re.search(r"形态：\*\*(改稿态|生成态)\*\*", read_text(guide)[0])
        revision = bool(m and m.group(1) == "改稿态")
    product_name = "manuscript_revised.md" if revision else "methods_section.md"
    product = work / product_name
    review, r_errs = parse_review(work / "review.md")
    materials = {(f["rel"], i): ln for f in files for i, ln in enumerate(f["lines"], 1)}

    base = {"case_id": case_id, "skill_version": VERSION,
            "output_contract": contract, "input": {
                "目录": root.as_posix(),
                "文件": [{"路径": f["rel"], "类型": f["type"], "行": f["n_lines"],
                         "字节": f["bytes"], "sha16": f["sha16"]} for f in files],
                "跳过": skipped},
            "分工": {"成品": "调用方模型（work/%s）" % product_name,
                    "证据索引": "run.py（materials.md / facts.tsv 只是候选）",
                    "复核": "scripts/audit.py（只报不改）",
                    "状态": "调用方模型（work/review.md）",
                    "脚本是否代写成品": False}}

    if not product.exists() or len(read_text(product)[0].strip()) < 80:
        # 没有模型产物：不生成假成品，不代写
        result = dict(base)
        result.update({
            "status": "awaiting_model_output",
            "status_reason": "没有找到足够的 `%s`（%d 字符）。成品由调用方模型写，脚本不代写。"
                             % (product_name, len(read_text(product)[0]) if product.exists() else 0),
            "目标产物": None, "事实与来源映射": None, "版本与边界": None,
            "六要素覆盖": {"覆盖": [], "缺失": list(SIX), "声明": {}},
            "统计": {"材料文件": len(files), "材料行": sum(f["n_lines"] for f in files)},
            "体检": {"检查": {}, "未过项": [{"code": "H00", "msg": "模型未交主产物"}],
                    "提示": [], "与模型状态不符": False},
            "gaps": ["模型未交主产物：`%s` 不存在或少于 80 字符" % product_name],
            "uncertainty": r_errs,
            "deliverables": [], "elapsed_s": round(time.perf_counter() - t0, 3)})
        for k in contract:
            result.setdefault(k, None)
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        (out / "体检.md").write_text("# 体检\n\n未过项：模型未交主产物 `%s`。\n" % product_name,
                                     encoding="utf-8")
        print(json.dumps({"ok": True, "status": "awaiting_model_output",
                          "missing": product_name}, ensure_ascii=False))
        return 0

    text = read_text(product)[0]
    evidence, e_errs = parse_evidence(work / "evidence.md")
    params, p_errs = parse_params(work / "params.md")
    facts = parse_facts(work / "facts.tsv")
    original = ""
    if revision:
        orig_path = work / "manuscript.md"
        original = read_text(orig_path)[0] if orig_path.exists() else ""

    # 产物先落盘：G 检查要按真实文件核路径与大小
    out.mkdir(parents=True, exist_ok=True)
    deliverables = [copy_into(product, out)]
    for extra in ("evidence.md", "params.md", "review.md"):
        if (work / extra).exists():
            deliverables.append(copy_into(work / extra, out))
    preview_html = md_to_html(text, "方法与实验章节（渲染预览）")
    (out / "preview.html").write_text(preview_html, encoding="utf-8")
    deliverables.append("preview.html")

    ctx = {"text": text, "evidence": evidence, "params": params, "review": review,
           "materials": materials, "files": files, "mode": "rev" if revision else "gen",
           "original": original, "contract": contract, "facts": facts,
           "preview_html": preview_html}
    rep = audit.check_all(ctx)

    status = review["status"] or "partial"
    if not review["status"]:
        rep["未过项"].append({"code": "G05", "msg": "`review.md` 没写 status（状态归模型写，"
                              "脚本不代填，按 partial 记）"})
    elif status not in ("success", "partial", "blocked"):
        status = "partial"
        rep["未过项"].append({"code": "G05", "msg": "review.md 的 status 不是 "
                              "success/partial/blocked，按 partial 记"})
    rep["未过项"] += [{"code": c, "msg": m} for c, m in
                      (("G06", x) for x in (e_errs + p_errs + r_errs))]

    # G 合同一致性：合同字段有没有平铺、产物路径在不在
    g_bad: list[dict] = []
    sections = [ln.lstrip("#").strip() for ln in text.splitlines()
                if re.match(r"^#{1,6}\s", ln)]
    for d in deliverables:
        if not (out / d).exists():
            g_bad.append({"code": "G01", "msg": f"deliverables 里的 `{d}` 不在 out/ 里"})
    unknown_contract = [k for k in contract if k not in
                        ("目标产物", "事实与来源映射", "版本与边界")]
    for k in unknown_contract:
        g_bad.append({"code": "G04", "msg": f"合同字段 `{k}` 本 Skill 不识别，置 null（不编造）"})
    rep["未过项"] += g_bad
    rep["检查"]["G 合同一致性"] = {"ok": not g_bad,
                                "note": f"合同 {len(contract)} 字段，产物 {len(deliverables)} 件"}

    # 成品内部对照：每一对「产出文件 ↔ 另一份产出文件」比了什么
    ev_ms = 0.0
    _st = work / "stage_time.json"
    if _st.exists():
        try:
            ev_ms = float(json.loads(read_text(_st)[0]).get("evidence_ms") or 0)
        except (json.JSONDecodeError, ValueError):
            ev_ms = 0.0
    pairs = [
        ("稿子正文 ↔ evidence.md", "A 证据锚点",
         "每条证据的「正文片段」在稿子里找得到、「来源 file:line」回得去材料行"),
        ("稿子数字 ↔ evidence.md", "B 数值来源", "稿子里每个数字都有一行来源或参数表取值"),
        ("params.tsv ↔ 材料行 / 稿子", "C 参数一致", "取值在来源行里，且与正文一致"),
        ("稿子节标题 ↔ review.md 覆盖表", "D 六要素", "声明已覆盖的节必须在稿子里存在"),
        ("稿子公式 ↔ preview.html", "E 公式渲染", "上下标、分式结构、数字逐条比渲染结果"),
        ("改后稿 ↔ 原稿 manuscript.md", "F 改稿追溯", "原节标题保留、修改差异可回指"),
        ("result.json ↔ out/ 实际文件", "G 合同一致性", "deliverables 路径存在、合同字段平铺"),
    ]
    cross = [{"对照": a, "检查": b, "通过": bool(rep["检查"].get(b, {}).get("ok", False)),
              "说明": c} for a, b, c in pairs]
    efficiency = {
        "人工需翻的材料文件数": len(files),
        "人工需核的材料行数": sum(f["n_lines"] for f in files),
        "脚本已回指的证据处数": len(evidence),
        "待人工回答的追问数": len(review["sections"].get("材料缺口", [])),
        "交付前需返工的处数": len(rep["未过项"]),
        "白模同任务字符数": WHITE_BASELINE_CHARS,
        "本包字符数": len(text),
        "字符比": round(len(text) / WHITE_BASELINE_CHARS, 3),
        "evidence 阶段耗时 ms": round(ev_ms, 1),
        "finalize 阶段耗时 ms": round((time.perf_counter() - t0) * 1000, 1),
        "口径": "翻材料=输入目录里被读进材料的文本文件数；追问=review.md「材料缺口」行数；"
                "返工=本次 finalize 报出的未过项数（回改后再跑会变）；"
                "字符比=本包字符数÷白模同任务字符数（%d，来源 %s）；"
                "三项对照的口径是 n=1、同模型：白模与本包用同一底层模型、同一份输入各跑一次，"
                "不是多次重复的均值，也不含人工计时"
                % (WHITE_BASELINE_CHARS, WHITE_BASELINE_DOC),
        "对照": "无 Skill 时同一案例要人工通读全部材料并自建来源表；差见 docs/对比与边界.md",
    }

    mismatch = bool(status == "success" and rep["未过项"])

    # 体检.md
    md = ["# 体检（scripts/audit.py，只报不改）", "",
          f"- 检查对象：`{product_name}`、`evidence.md`、`params.md`、`review.md`、`preview.html`",
          f"- 状态来源：`review.md` 写的是 `{status}`" + ("（与体检不符，见下）" if mismatch else ""),
          "", "## 检查项", "", "| 检查 | 结果 | 依据 |", "|-|-|-|"]
    for k, v in rep["检查"].items():
        md.append(f"| {k} | {'通过' if v['ok'] else '未过'} | {v['note']} |")
    md += ["", "## 成品内部对照（每一对文件比了什么）", "",
           "| 对照 | 检查 | 结果 | 说明 |", "|-|-|-|-|"]
    for c in cross:
        md.append(f"| {c['对照']} | {c['检查']} | {'通过' if c['通过'] else '未过'} | {c['说明']} |")
    md += ["", "## 效率度量", ""]
    md += [f"- {k}：{v}" for k, v in efficiency.items()]
    md += ["", "## 未过项", ""]
    if rep["未过项"]:
        md += ["| 码 | 说明 |", "|-|-|"] + [f"| {x['code']} | {x['msg']} |" for x in rep["未过项"]]
    else:
        md.append("（无）")
    md += ["", "## 提示（不阻塞）", ""]
    md += ["- " + x for x in rep["提示"]] if rep["提示"] else ["（无）"]
    if mismatch:
        md += ["", "> `与模型状态不符=true`：你写 success，但体检有未过项。状态不改（它归你写），"
                   "请回上一步改稿，或改状态并写原因。"]
    (out / "体检.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    model_gaps = []
    for row in review["sections"].get("材料缺口", []):
        what = (row.get("缺什么") or row.get("缺口") or "").strip()
        where = (row.get("影响哪节") or row.get("影响") or "").strip()
        if what:
            model_gaps.append(what + (f"（影响 {where}）" if where else ""))
    skip_notes = [f"跳过 {x['rel']}：{x['原因']}" for x in skipped]
    if skip_notes:
        rep["提示"] += skip_notes
    gaps = (list(rep["gaps"]) + model_gaps + skip_notes
            + [f"`{x['code']}` {x['msg']}" for x in g_bad])
    unwritten = parse_unwritten(work / "evidence.md")
    contract_all = contract or ["目标产物", "事实与来源映射", "版本与边界"]
    result = dict(base)
    result.update({
        "status": status,
        "status_reason": review["reason"] or "（review.md 没写 status_reason）",
        "目标产物": {"path": product_name, "kind": "方法与实验章节" if not revision else "改稿",
                 "chars": len(text), "lines": len(text.splitlines()),
                 "sections": sections, "sha16": sha_file(out / product_name)},
        "事实与来源映射": {"unit": "file:line", "rows": len(evidence),
                    "items": evidence,
                    "未写入正文的材料事实": unwritten,
                    "脚本候选未覆盖（补充清单）": audit.unused_facts(ctx)},
        "版本与边界": {"修改差异": review["sections"].get("修改差异", []),
                  "人工确认项": review["sections"].get("材料缺口", []),
                  "冲突裁定": review["sections"].get("冲突裁定", []),
                  "表外情形": review["sections"].get("表外情形", []),
                  "六要素覆盖": review["sections"].get("六要素覆盖", []),
                  "语义核对": review["sections"].get("语义核对", []),
                  "异常": rep.get("异常", [])},
        "契约回显": {k: "full" for k in contract_all},
        "六要素覆盖": rep["覆盖"],
        "材料完备性": {"材料文件": len(files), "跳过文件": len(skipped),
                  "材料缺口": len(model_gaps),
                  "口径": "材料完备性=可读文本文件数是否够写六节；缺口=review.md 材料缺口行数；"
                          "跳过=读不了或非文本的文件（进 gaps 与体检提示）"},
        "统计": rep["统计"],
        "效率度量": efficiency,
        "成品内部对照": cross,
        "体检": {"检查": {k: v["ok"] for k, v in rep["检查"].items()},
               "未过项": rep["未过项"], "提示": rep["提示"],
               "与模型状态不符": mismatch},
        "gaps": gaps,
        "uncertainty": rep["uncertainty"],
        "deliverables": deliverables,
    })
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    print(json.dumps({"ok": True, "status": status, "未过项": len(rep["未过项"]),
                      "status_mismatch": mismatch, "rows": len(evidence),
                      "params": len(params), "chars": len(text)}, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def do_evidence(root: Path, work: Path, out: Path, case_id: str, t0: float) -> int:
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    case_id2, contract, _obj = output_contract(root)
    cid = case_id or case_id2
    files, skipped = discover(root)
    write_materials(work, files, skipped)
    write_facts(work, candidate_facts(files))
    ms_files = [f for f in files if f["type"] == "正文"]
    revision = write_manuscript(work, ms_files)
    write_guide(work, root, files, skipped, cid, contract, revision)
    (work / "mode.txt").write_text("rev" if revision else "gen", encoding="utf-8")
    shas = {f["rel"]: f["sha16"] for f in files}
    (work / "input_sha.json").write_text(json.dumps(shas, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    (work / "stage_time.json").write_text(
        json.dumps({"evidence_ms": round((time.perf_counter() - t0) * 1000, 1)},
                   ensure_ascii=False), encoding="utf-8")
    if not files:
        result = {"case_id": cid, "skill_version": VERSION, "status": "blocked",
                  "status_reason": "输入目录里没有可读文本材料",
                  "目标产物": None, "事实与来源映射": None, "版本与边界": None,
                  "六要素覆盖": {"覆盖": [], "缺失": list(SIX), "声明": {}},
                  "统计": {"材料文件": 0, "材料行": 0},
                  "体检": {"检查": {}, "未过项": [{"code": "H01", "msg": "没有可读材料"}],
                          "提示": [], "与模型状态不符": False},
                  "gaps": ["未找到可读文本材料：" + ("；".join(s["原因"] for s in skipped)
                                                or "输入目录为空")],
                  "uncertainty": ["材料缺失，无法产出章节"],
                  "deliverables": ["materials.md"], "output_contract": contract,
                  "elapsed_s": round(time.perf_counter() - t0, 3)}
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        (out / "materials.md").write_text(read_text(work / "materials.md")[0], encoding="utf-8")
        print(json.dumps({"ok": False, "status": "blocked", "files": 0}, ensure_ascii=False))
        return 1
    print(json.dumps({"stage": "evidence", "case_id": cid,
                      "files": len(files), "lines": sum(f["n_lines"] for f in files),
                      "mode": "改稿" if revision else "生成",
                      "work": work.as_posix()}, ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="方法与实验章节：两段式 Skill")
    ap.add_argument("--stage", required=True, choices=["evidence", "finalize"])
    ap.add_argument("--input", default=None)
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="output")
    ap.add_argument("--case-id", default=None)
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    root = Path(a.input) if a.input else Path(".")
    work, out = Path(a.work), Path(a.out)
    if not root.exists():
        print(json.dumps({"ok": False, "error": "输入目录不存在：%s" % root}, ensure_ascii=False))
        return 1
    if a.stage == "evidence":
        return do_evidence(root, work, out, a.case_id, t0)
    cid, contract, _ = output_contract(root)
    files, skipped = discover(root)
    return run_finalize(root, work, out, a.case_id or cid, contract, files, skipped, t0)


if __name__ == "__main__":
    sys.exit(main())
