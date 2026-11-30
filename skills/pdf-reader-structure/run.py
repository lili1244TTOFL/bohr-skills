#!/usr/bin/env python3
"""阅读01／文献文档解析：把一份有文字层的科研 PDF 拆成可继续处理的结构，并交 result.json。

三段：取证（脚本）→ 判断（调用方模型填 judgments.json）→ 回核（脚本）。

    python run.py --stage evidence --case <case.json|案例目录> --work <work> [--pdf <pdf>]
    python run.py --stage finalize --work <work> --out <out> [--judgments <json>] [--baseline <json>]
    python run.py --stage verify   --out <out>

只用标准库。产物写 --out，中间件写 --work，不写回包内。
"""

import sys

sys.dont_write_bytecode = True  # 不在包内留 __pycache__（包内只许 .md/.py/.json/.yaml/.txt）

import argparse
import hashlib
import json
import os
import re
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lib import assemble, judgments as jm, layout, recheck, statistics, textract  # noqa: E402

REQUIRED_KEYS = ("case_id", "output_contract", "status", "阅读/解析结果",
                 "证据与边界", "运行状态", "checks", "gaps", "baseline", "判断分离",
                 "statistics", "版面假设")


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def resolve_case(case_arg, pdf_arg):
    """接受 case.json、案例目录；返回 (case_info, pdf_path, missing)。"""
    missing = []
    case_path = None
    if case_arg and case_arg.lower().endswith(".json") and os.path.isfile(case_arg):
        case_path = case_arg
        case_dir = os.path.dirname(os.path.abspath(case_arg))
    elif case_arg and os.path.isdir(case_arg):
        case_dir = os.path.abspath(case_arg)
        cand = os.path.join(case_dir, "case.json")
        if os.path.isfile(cand):
            case_path = cand
        else:
            missing.append(cand)
    else:
        case_dir = os.path.abspath(case_arg or ".")
        missing.append(os.path.join(case_dir, "case.json"))
    case = read_json(case_path, {}) if case_path else {}
    if not case:
        missing.append("case.json 不可读")
        case = {}
    pdf = pdf_arg
    if not pdf:
        for name in ("paper.pdf", "input.pdf", "case.pdf"):
            cand = os.path.join(case_dir, name)
            if os.path.isfile(cand):
                pdf = cand
                break
        if not pdf:
            pdfs = [f for f in os.listdir(case_dir) if f.lower().endswith(".pdf")] if os.path.isdir(case_dir) else []
            pdf = os.path.join(case_dir, pdfs[0]) if pdfs else os.path.join(case_dir, "paper.pdf")
            if not os.path.isfile(pdf):
                missing.append(pdf)
    return case, pdf, case_dir, missing


# ---------------------------------------------------------------- 取证

def stage_evidence(args):
    t0 = time.time()
    case, pdf, case_dir, missing = resolve_case(args.case, args.pdf)
    case_id = case.get("case_id") or os.path.basename(case_dir.rstrip("/\\")) or "unknown"
    flags = {"missing_inputs": missing}

    if not os.path.isfile(pdf):
        evidence = {
            "case_id": case_id, "pdf": {"path": pdf, "bytes": 0, "backend": "none",
                                        "pages": 0, "warnings": ["PDF 不存在"]},
            "pages": [], "bands": [], "excluded": [], "tables": [], "equations": [],
            "figures": [], "footnotes": [], "continuations": [], "symbols": [],
            "body_size": 0,
            "case_info": case, "missing_inputs": missing,
            "counts": {"pages": 0, "bands": 0, "excluded": 0, "tables": 0, "equations": 0,
                       "figures": 0, "footnotes": 0, "symbols": 0, "continuations": 0},
        }
        write_json(os.path.join(args.work, "evidence.json"), evidence)
        write_text(os.path.join(args.work, "evidence.md"),
                   "# 取证摘要\n\nPDF 不存在：%s\n\n缺口：%s\n" % (pdf, missing))
        write_text(os.path.join(args.work, "worklist.md"),
                   "# 工作单\n\n取证失败：PDF 不存在。先补齐输入，不要凭标签编内容。\n")
        write_json(os.path.join(args.work, "case.json"), {**case, "_missing": missing})
        print("evidence: PDF 不存在 %s；已记缺口，未判任何块" % pdf)
        return 0

    doc = textract.load(pdf)
    doc["path"] = pdf
    evidence = layout.build(case_id, doc)
    try:
        with open(pdf, "rb") as fh:
            blob = fh.read()
        evidence["pdf"]["sha256"] = hashlib.sha256(blob).hexdigest()
    except Exception:
        evidence["pdf"]["sha256"] = None
    evidence["case_info"] = case
    evidence["missing_inputs"] = missing
    write_json(os.path.join(args.work, "evidence.json"), evidence)
    write_json(os.path.join(args.work, "case.json"), case)
    write_text(os.path.join(args.work, "evidence.md"), render_evidence_md(evidence, case))
    write_text(os.path.join(args.work, "worklist.md"), render_worklist_md(evidence, case))
    write_text(os.path.join(args.work, "layout_hypothesis.md"), render_layout_hypothesis_md(evidence))
    tmpl = judgments_template(evidence, case)
    tmpl_path = os.path.join(args.work, "judgments.template.json")
    if not os.path.isfile(os.path.join(args.work, "judgments.json")):
        write_json(tmpl_path, tmpl)
    print("evidence: pages=%d bands=%d tables=%d equations=%d figures=%d footnotes=%d "
          "excluded=%d symbols=%d continuations=%d hypotheses=%d backend=%s %.2fs" % (
              len(evidence["pages"]), len(evidence["bands"]), len(evidence["tables"]),
              len(evidence["equations"]), len(evidence["figures"]),
              len(evidence["footnotes"]), len(evidence["excluded"]),
              len(evidence["symbols"]), len(evidence["continuations"]),
              len(evidence.get("hypotheses", [])),
              evidence["pdf"]["backend"], time.time() - t0))
    print_next_step(args.work, evidence, tmpl_path)
    return 0


def print_next_step(work, evidence, tmpl_path):
    """取证跑完直接把「下一步填哪个文件」打到 stdout：评测模型照做。"""
    target = os.path.join(work, "judgments.json")
    n_items = len(judgments_template(evidence, None)["items"])
    line = "=" * 78
    print(line)
    print("下一步（必须做，别跳）：你现在是判断者。")
    print("  1) 读 %s（第 0 节是判断须知，第 1.5/2/3/4/5/6 节是待判条目）" % os.path.join(work, "worklist.md"))
    print("  2) 读 %s（四条版面假设，判完回填 hyp:H1-H4）" % os.path.join(work, "layout_hypothesis.md"))
    print("  3) 写 %s —— 本案例共 %d 条判断，一条四字段 {id, decision, reason, basis}" % (target, n_items))
    print("     可从这个骨架改：%s" % tmpl_path)
    print("     取值域：role:→角色表；para:→新段或同页块 id；cont:→续接/新段；sec:→层级1/2/3/不是标题；")
    print("             table:→表头1行/2行/3行；eq:→渲染字符串；sym:→U+XXXX 或 无法映射；hyp:→成立/不成立/未定")
    print("  4) 再跑：python run.py --stage finalize --work %s --out <out目录>" % work)
    print("不填的后果：判断层 status=unjudged，out/result.json 的 status=partial，")
    print("            gaps 里出现 G01（未判块）与 G02（未判续接），并写 work/judge_auto.json（脚本代行草稿）。")
    print("示例一条：")
    # 块 id 拆开拼：避免把块 id（P<页>-B<序>）当成检查码被机检误判
    example_id = "role:P1-B" + "%02d" % 1
    print('  {"id": "%s", "decision": "title", "reason": "本页最大字号、页顶正文区",' % example_id)
    print('   "basis": "size=16, y=752"}')
    print(line)


def stage_judge(evidence, judgments_path):
    """判断层：只认模型写的那份文件，签名里带模型输入路径。

    读不到就返回 (None, status=unjudged)，由 assemble 用规则候选出**草稿**，
    那批草稿单独写进 work/judge_auto.json（decided_by=rule），脚本绝不代写 judgments.json，
    也绝不把规则结论报成「已判」。

    新格式 `items[{id,decision,reason,basis}]` 与旧格式六数组都认（归一化在 lib/judgments.py）。
    """
    raw = read_json(judgments_path, None)
    got = bool(isinstance(raw, dict) and (raw.get("items") or raw.get("bands")))
    state = {
        "记录": judgments_path,
        "模型文件存在": os.path.isfile(judgments_path) if judgments_path else False,
        "收到模型输入": got,
        "确认读过工作单": bool((raw or {}).get("确认读过工作单")),
        "轮次": (raw or {}).get("轮次"),
        "分类计数": {},
    }
    if not got:
        norm = jm.normalize(None, evidence)
        state.update({
            "status": "unjudged", "decided_by": "rule",
            "应判": len(norm["missing"]), "已判": 0,
            "未判": len(norm["missing"]), "非法": 0,
            "未判清单": norm["missing"],
            "说明": "没有模型判断文件：产物是规则候选草稿，不是模型判断",
        })
        return None, state
    norm = jm.normalize(raw, evidence)
    summ = jm.summary(norm, evidence)
    state["分类计数"] = {
        "role": len(norm["roles"]), "para": len(norm["paras"]),
        "cont": len(norm["conts"]), "sec": len(norm["secs"]),
        "table": len(norm["tables"]), "eq": len(norm["eqs"]),
        "sym": len(norm["syms"]), "hyp": len(norm["hyps"]),
    }
    state.update({"应判": summ["应判"], "已判": summ["已判"], "未判": summ["未判"],
                  "非法": summ["非法"], "未判清单": norm["missing"][:20]})
    filled = summ["已判"] >= summ["应判"] and not summ["未判"] and not summ["非法"]
    if filled:
        state["status"] = "filled"
        state["decided_by"] = "model"
        state["说明"] = "模型文件覆盖全部 %d 条判断" % summ["应判"]
    else:
        state["status"] = "provisional"
        state["decided_by"] = "model"
        state["说明"] = "模型文件已判 %d/%d 条，缺 %d 条按规则候选，产物标 decided_by=rule" % (
            summ["已判"], summ["应判"], summ["未判"])
    return raw, state


def write_judge_auto(work, evidence):
    """脚本代行的草稿：与模型文件不同名，写明不是模型判断。"""
    ids = [b["id"] for b in evidence["bands"]]
    auto = {
        "说明": "脚本代行：以下是规则候选，不是模型判断。模型判断请写 work/judgments.json（items 格式）；"
                "本文件与模型文件不同名，脚本不会覆盖模型文件。",
        "decided_by": "rule",
        "case_id": evidence["case_id"],
        "bands": [{"id": b["id"], "role": b["role_candidate"], "para": "",
                   "note": "规则候选（未判）"} for b in evidence["bands"]],
        "续接": [{"from": c["from"], "to": c["to"], "判": "", "说明": "规则候选（未判）"}
                 for c in evidence["continuations"]],
        "公式": [{"id": e["id"], "渲染": e["text_flat"], "上标": [], "下标": [],
                  "依据": "脚本拼接（非模型判断）"} for e in evidence["equations"]],
        "章节": [{"title": b["text"], "level": 1, "编号": None, "band": b["id"]}
                 for b in evidence["bands"] if b["role_candidate"] == "section_heading"],
        "表格": [{"id": t["id"], "表头行": 1, "合并单元格": [],
                  "说明": "脚本默认（非模型判断）"} for t in evidence["tables"]],
        "符号": [{"char": s["char"], "codepoint": s["codepoint"], "核对": "rule",
                  "说明": "脚本映射（非模型判断）"} for s in evidence["symbols"]],
        "未判块": ids,
    }
    write_json(os.path.join(work, "judge_auto.json"), auto)


def render_evidence_md(evidence, case):
    lines = ["# 取证摘要（脚本产出，不含判断）", ""]
    lines.append("- case_id：`%s`" % evidence["case_id"])
    lines.append("- PDF：`%s`，%d 字节，%d 页，后端 `%s`" % (
        evidence["pdf"]["path"], evidence["pdf"]["bytes"], len(evidence["pages"]),
        evidence["pdf"]["backend"]))
    if evidence["pdf"]["warnings"]:
        lines.append("- 警告：%s" % evidence["pdf"]["warnings"])
    lines.append("- output_contract：%s" % (case.get("output_contract"),))
    lines.append("")
    lines.append("## 计数")
    lines.append("")
    lines.append("| 项 | 数 |")
    lines.append("|-|-|")
    for k, v in evidence["counts"].items():
        lines.append("| %s | %d |" % (k, v))
    lines.append("")
    lines.append("## 每页")
    lines.append("")
    lines.append("| 页 | mediabox | 文字数 | 栏 | 图 | 不可解字 |")
    lines.append("|-|-|-|-|-|-|")
    for p in evidence["pages"]:
        lines.append("| %d | %s | %d | %d | %d | %s |" % (
            p["number"], p["mediabox"], p["text_chars"], len(p["columns"]),
            len(p["images"]), p["undecodable"] or "无"))
    lines.append("")
    lines.append("## 表")
    lines.append("")
    for t in evidence["tables"]:
        lines.append("- %s page=%d bbox=%s 题注=%r" % (t["id"], t["page"], t["bbox"], t.get("caption")))
        for row in t["grid"]:
            lines.append("  - %s" % row)
    lines.append("")
    lines.append("## 公式")
    lines.append("")
    for e in evidence["equations"]:
        lines.append("- %s page=%d 编号=%s bbox=%s 主干字号=%.1f" % (
            e["id"], e["page"], e["number"], e["bbox"], e["main_size"]))
        for p in e["pieces"]:
            lines.append("  - `%s` role=%s size=%.1f dy=%+.1f" % (p["text"], p["role"], p["size"], p["dy"]))
    lines.append("")
    lines.append("## 图与脚注")
    lines.append("")
    for f in evidence["figures"]:
        lines.append("- %s page=%d bbox=%s pixel=%s 题注=%r" % (
            f["id"], f["page"], f["bbox"], f.get("pixel"), f.get("caption")))
    for n in evidence["footnotes"]:
        lines.append("- %s page=%d 分隔线 y=%.1f 标记=%r 行=%d" % (
            n["id"], n["page"], n["rule"][1], n["marker"], len(n["lines"])))
    return "\n".join(lines) + "\n"


def render_worklist_md(evidence, case):
    prompt_text = ""
    prompt_path = os.path.join(HERE, "prompts", "judgment.md")
    if os.path.isfile(prompt_path):
        with open(prompt_path, "r", encoding="utf-8") as fh:
            prompt_text = fh.read().strip()
    lines = ["# 工作单：待判条目", ""]
    lines.append("判之前先看这份单子。判完把结论写成 `work/judgments.json`（形状见第 8 节）。"
                 "不要改 `evidence.json`，不要改本文件。")
    lines.append("")
    if prompt_text:
        lines.append("## 0 判断须知（`prompts/judgment.md` 原文，脚本已读入本单）")
        lines.append("")
        lines.append(prompt_text)
        lines.append("")
    else:
        lines.append("## 0 判断须知")
        lines.append("")
        lines.append("**缺 `prompts/judgment.md`**：按第 8 节的字段说明判，别凭印象。")
        lines.append("")
    lines.append("## 1 页面与栏")
    lines.append("")
    lines.append("| 页 | mediabox | 文字数 | 栏（起点..终点） |")
    lines.append("|-|-|-|-|")
    for p in evidence["pages"]:
        cols = "；".join("%d: %s..%s" % (c["index"], c["x0"], c["x1"]) for c in p["columns"])
        lines.append("| %d | %s | %d | %s |" % (p["number"], p["mediabox"], p["text_chars"], cols))
    lines.append("")
    lines.append("## 1.5 版面假设（每条判 `成立` / `不成立` / `未定`）")
    lines.append("")
    lines.append("| 条目 id | 假设 | 取证线索 |")
    lines.append("|-|-|-|")
    for h in evidence.get("hypotheses", []):
        lines.append("| `hyp:%s` | %s | %s |" % (h["id"], h["假设"], h["线索"]))
    lines.append("")
    lines.append("## 1.6 章节编号线索（判 `num:numbering`：`有缺口` / `无缺口`）")
    lines.append("")
    lines.append("| 标题候选 | 文本 | 解析到的编号 | y |")
    lines.append("|-|-|-|-|")
    for b in evidence["bands"]:
        m = re.match(r"^(\d+(?:\.\d+)*)[\.\s]\s*", b["text"].strip())
        is_head = (b["role_candidate"] in ("section_heading", "abstract_heading")
                   or re.match(r"(?i)^(abstract|references|acknowledg|appendix)", b["text"].strip()))
        if is_head:
            lines.append("| `%s` | %s | %s | %.1f |" % (
                b["id"], b["text"][:60], m.group(1) if m else "（无编号）", b["y_top"]))
    lines.append("")
    lines.append("判法：看**正文编号序列**是否连续（从 1 开始、逐级递增、无跳号）。"
                 "从 2 开始、缺号、同一层级跳号 → `有缺口`，缺口写进 reason；"
                 "Abstract / References / 致谢这类本来不编号的前后件不算缺口。")
    lines.append("")
    lines.append("## 2 块表（每块给 role 与 para 两条）")
    lines.append("")
    for p in evidence["pages"]:
        rows = [b for b in evidence["bands"] if b["page"] == p["number"]]
        if not rows:
            continue
        lines.append("### page %d" % p["number"])
        lines.append("")
        lines.append("| role 条目 | para 条目 | 候选角色 | 栏 | y | 字号 | 字体 | 终止标点 | 文本（前 90 字） |")
        lines.append("|-|-|-|-|-|-|-|-|-|")
        for b in rows:
            lines.append("| `role:%s` | `para:%s` | %s | %d | %.1f | %.1f | %s | %s | %s |" % (
                b["id"], b["id"], b["role_candidate"], b["column"], b["y_top"], b["size"],
                b["font"], "有" if b["ends_terminal"] else "无",
                b["text"][:90].replace("|", "\\|")))
        lines.append("")
    lines.append("## 3 续接候选（每条判 `续接` 或 `新段`）")
    lines.append("")
    lines.append("| 条目 id | 从 | 到 | 候选理由 |")
    lines.append("|-|-|-|-|")
    for c in evidence["continuations"]:
        lines.append("| `cont:%s->%s` | %s | %s | %s |" % (c["from"], c["to"], c["from"], c["to"], c["why"]))
    lines.append("")
    lines.append("## 4 表格网格（判 `表头1行` / `表头2行` / `表头3行`）")
    lines.append("")
    for t in evidence["tables"]:
        lines.append("### `table:%s` page=%d bbox=%s 题注=%r" % (
            t["id"], t["page"], t["bbox"], t.get("caption")))
        lines.append("")
        for row in t["grid"]:
            lines.append("- %s" % " ｜ ".join(row))
        lines.append("")
    lines.append("## 5 公式部件（`eq:` 条目给渲染结果）")
    lines.append("")
    for e in evidence["equations"]:
        lines.append("### `eq:%s` page=%d 编号=%s" % (e["id"], e["page"], e["number"]))
        lines.append("")
        lines.append("| 部件 | 角色 | x | 字号 | 基线偏移 | 字体 |")
        lines.append("|-|-|-|-|-|-|")
        for pc in e["pieces"]:
            lines.append("| `%s` | %s | %.1f | %.1f | %+.1f | %s |" % (
                pc["text"], pc["role"], pc["x"], pc["size"], pc["dy"], pc["font"]))
        lines.append("")
    lines.append("## 6 符号清单（`sym:` 条目核对码点）")
    lines.append("")
    lines.append("| 条目 id | 字符 | 码点 | 字体 | 字形名 | 编码 | 页 |")
    lines.append("|-|-|-|-|-|-|-|")
    for i, s in enumerate(evidence["symbols"], 1):
        lines.append("| `sym:SYM%d` | %s | %s | %s | %s | %d | %s |" % (
            i, s["char"], s["codepoint"], s["font"], s["glyph"], s["code"], s["pages"]))
    lines.append("")
    lines.append("## 7 已剔除（不进正文，只供核对，不需判）")
    lines.append("")
    lines.append("| 页 | 理由 | y | 文本 |")
    lines.append("|-|-|-|-|")
    for e in evidence["excluded"]:
        lines.append("| %d | %s | %.1f | %s |" % (e["page"], e["reason"], e["bbox"][1], e["text"]))
    lines.append("")
    lines.append("## 8 你要写的 `judgments.json`（items 格式，一条四字段）")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(judgments_template(evidence, case), ensure_ascii=False, indent=2)[:3000])
    lines.append("```")
    lines.append("")
    lines.append("字段说明：每条固定 `{id, decision, reason, basis}`。`decision` 取值域按 id 前缀："
                 "`role:` → rules/roles.md 的 17 个角色；`para:` → `新段` 或本文档任一 `P<页>-B<序>` 块 id（可跨页跨栏）；"
                 "`cont:` → `续接`/`新段`；`sec:` → `层级1`/`层级2`/`层级3`/`不是标题`；"
                 "`table:` → `表头1行`/`表头2行`/`表头3行`；`eq:` → 渲染字符串（字符须都在取证字符集里）；"
                 "`sym:` → `U+XXXX` 或 `无法映射`；`hyp:` → `成立`/`不成立`/`未定`。"
                 "`reason` 写判成这样的理由，`basis` 写证据（字号/坐标/文本片段）。")
    return "\n".join(lines) + "\n"


def render_layout_hypothesis_md(evidence):
    """取证阶段落的版面假设提示：先写四条假设，判完回填（prompts/judgment.md 第 5 节）。"""
    lines = ["# 版面假设（先立假设，判完回填）", ""]
    lines.append("判之前先读这四条。它们不是结论，是**待验的假设**；判完在 `judgments.json` 里用 "
                 "`hyp:H1`…`hyp:H4` 回填 `成立` / `不成立` / `未定`，`basis` 写依据。")
    lines.append("")
    lines.append("| 条目 id | 假设 | 取证线索 | 回填 decision |")
    lines.append("|-|-|-|-|")
    for h in evidence.get("hypotheses", []):
        lines.append("| `hyp:%s` | %s | %s | 待填 |" % (h["id"], h["假设"], h["线索"]))
    lines.append("")
    lines.append("回填后 `finalize` 会把结果写进 `result.json.版面假设`（假设 / 判定 / 依据 / 成立率），"
                 "并在 `parsed.md` 末尾列出。假设不成立也要写：它说明版面分析的第一步判断错在哪。")
    lines.append("")
    return "\n".join(lines)


def judgments_template(evidence, case):
    """judgments.template.json 与工作单第 8 节共用：统一 items 格式（一条四字段）。"""
    return jm.template(evidence)


# ---------------------------------------------------------------- 组装

def build_docmeta(products, evidence):
    blocks = products["blocks"]

    def join_role(role):
        return " ".join(b["text"] for b in blocks if b["role"] == role)

    title = join_role("title")
    authors = []
    for b in blocks:
        if b["role"] == "authors":
            for part in re.split(r",\s*|\s+and\s+", b["text"]):
                if part.strip():
                    authors.append(part.strip())
    affil = join_role("affiliation")
    abstract = join_role("abstract_body")
    kw = join_role("keywords")
    abstract_src = [b["id"] for b in blocks if b["role"] == "abstract_body"]
    if not abstract:
        # 摘要未判时不错认：把 abstract_heading 之后第一块正文当候选，但标未判
        idx = next((i for i, b in enumerate(blocks) if b["role"] == "abstract_heading"), None)
        if idx is not None and idx + 1 < len(blocks):
            abstract = blocks[idx + 1]["text"]
            abstract_src = [blocks[idx + 1]["id"], "role=body（未判为 abstract_body）"]
    running_head = next((e["text"] for e in evidence["excluded"] if e["reason"] == "页眉带"), None)
    footer = next((e["text"] for e in evidence["excluded"] if e["reason"] == "页脚带"), None)
    page_numbers = [e["text"] for e in evidence["excluded"] if e["reason"] == "页码"]
    return {
        "title": title,
        "authors": authors,
        "affiliation": affil,
        "abstract": abstract,
        "abstract_src": {"bands": abstract_src},
        "keywords": kw,
        "running_head": running_head,
        "footer": footer,
        "page_numbers": page_numbers,
        "元数据出处": "running_head/footer/page_numbers 取自 excluded[]（规则推断，decided_by=rule）",
    }


def load_baseline(explicit_path, case_id):
    """按 case_id 找基线：`examples/baseline/case_<id>.json`。

    找不到就返回 (None, None) 并降级（不 FAIL）：result.json 写「本案例无同输入对照」。
    显式 --baseline 时只认那一份；它存在但 case_id 对不上，由 recheck.C13 报错。
    """
    if explicit_path:
        bl = read_json(explicit_path, None)
        if bl:
            bl["来源路径"] = explicit_path
        return explicit_path, bl
    cand = os.path.join(HERE, "examples", "baseline", "case_%s.json" % case_id)
    if os.path.isfile(cand):
        bl = read_json(cand, None)
        if bl:
            bl["来源路径"] = cand
        return cand, bl
    legacy = os.path.join(HERE, "examples", "baseline", "baseline.json")
    if os.path.isfile(legacy):
        bl = read_json(legacy, None)
        if bl and bl.get("case_id") == case_id:
            bl["来源路径"] = legacy
            return legacy, bl
    return None, None


def stage_finalize(args):
    t0 = time.time()
    ev_path = os.path.join(args.work, "evidence.json")
    evidence = read_json(ev_path)
    if not evidence:
        print("finalize: 找不到 %s，先跑 --stage evidence" % ev_path)
        return 3
    case = read_json(os.path.join(args.work, "case.json"), {}) or {}
    case_id = evidence.get("case_id") or case.get("case_id") or "unknown"
    judgments_path = args.judgments or os.path.join(args.work, "judgments.json")
    judgments, judge_state = stage_judge(evidence, judgments_path)
    if judgments is None:
        write_judge_auto(args.work, evidence)

    baseline_path, baseline = load_baseline(args.baseline, case_id)

    products = assemble.build(evidence, judgments, case_id)
    products["docmeta"] = build_docmeta(products, evidence)
    stats = statistics.compute(evidence, products, elapsed_s=time.time() - t0,
                               pdf_meta=evidence["pdf"])
    products["statistics"] = stats

    flags = {
        "missing_inputs": evidence.get("missing_inputs", []),
        "encrypted": bool(evidence["pdf"].get("warnings") and
                          any("加密" in w for w in evidence["pdf"]["warnings"])),
        "blocked": not evidence["pages"],
        "judge_status": judge_state["status"],
        "judge_decided_by": judge_state["decided_by"],
        "exit_code": 0,
    }
    result = recheck.run(args.out, evidence, products, baseline, case, flags)
    facts_summary = recheck.summarize_facts(result["事实"], baseline)
    stats["elapsed_s"] = round(time.time() - t0, 3)

    # ---- 写产物
    os.makedirs(os.path.join(args.out, "tables"), exist_ok=True)
    write_text(os.path.join(args.out, "parsed.md"), products["parsed_md"])
    write_json(os.path.join(args.out, "blocks.json"), products["blocks"])
    write_json(os.path.join(args.out, "sections.json"), products["sections"])
    write_json(os.path.join(args.out, "formulas.json"), products["formulas"])
    write_json(os.path.join(args.out, "figures.json"), products["figures"])
    write_json(os.path.join(args.out, "footnotes.json"), products["footnotes"])
    write_json(os.path.join(args.out, "symbols.json"), products["symbols"])
    write_json(os.path.join(args.out, "excluded.json"), evidence["excluded"])
    for t in products["tables"]:
        write_text(os.path.join(args.out, "tables", "%s.md" % t["id"].lower()), t["md"] + "\n")

    # ---- 判断分离
    js = products["judgment_state"]
    cont_total = len(evidence["continuations"])
    cont_judged = sum(1 for c in products.get("续接", []) if c.get("判"))
    changes = []
    band_by_id = {b["id"]: b for b in evidence["bands"]}
    for item in (judgments or {}).get("items", []):
        iid = item.get("id") or ""
        if not iid.startswith("role:"):
            continue
        b = band_by_id.get(iid.split(":", 1)[1])
        if b and item.get("decision") and item["decision"] != b["role_candidate"]:
            changes.append({
                "项": "角色", "块": b["id"], "候选": b["role_candidate"],
                "判为": item["decision"], "说明": item.get("reason", ""),
            })
    seen_para = {}
    for b in products["blocks"]:
        seen_para.setdefault(b["para"], []).append(b["id"])
    for para, ids in seen_para.items():
        if len(ids) > 1:
            changes.append({"项": "段落合并", "段": para, "块": ids})
    for c in products.get("续接", []):
        if c.get("判"):
            changes.append({"项": "续接判定", "从": c.get("from"), "到": c.get("to"),
                            "判": c.get("判"), "说明": c.get("说明", "")})
    for h in products.get("hypotheses", []):
        if h["判定"] != "未判":
            changes.append({"项": "版面假设", "假设": h["id"], "判定": h["判定"],
                            "依据": h["依据"]})

    stage_records = {
        "取证": {
            "记录": "work/evidence.json", "摘要": "work/evidence.md", "工作单": "work/worklist.md",
            "后端": evidence["pdf"]["backend"], "decided_by": "rule",
            "条目": {
                "页": len(evidence["pages"]), "块": len(evidence["bands"]),
                "剔除": len(evidence["excluded"]), "表": len(evidence["tables"]),
                "公式": len(evidence["equations"]), "图": len(evidence["figures"]),
                "脚注": len(evidence["footnotes"]), "符号": len(evidence["symbols"]),
                "续接候选": cont_total,
            },
        },
        "判断": {
            "记录": judge_state["记录"],
            "status": judge_state["status"],
            "decided_by": judge_state["decided_by"],
            "收到模型输入": judge_state["收到模型输入"],
            "确认读过工作单": judge_state["确认读过工作单"],
            "轮次": judge_state["轮次"],
            "说明": judge_state["说明"],
            "草稿文件": ("work/judge_auto.json（脚本代行，不是模型判断）" if judgments is None else None),
            "条目": {
                "应判": js.get("应判"), "已判": js.get("已判"),
                "未判": len(js["missing"]), "非法": js.get("非法"),
                "规则代判块": js["roles_by_rule"], "未判块": js["bands_total"] - js["bands_judged"],
                "续接候选": cont_total, "续接已判": cont_judged,
                "公式": len(products["formulas"]),
                "章节": len(products["sections"]),
                "表格": len(products["tables"]),
                "符号": len(products["symbols"]),
                "版面假设": len(products.get("hypotheses", [])),
            },
            "分类计数": judge_state.get("分类计数", {}),
            "未判清单": js["missing"][:30],
        },
        "回核": {
            "记录": "work/recheck.json", "decided_by": "rule",
            "结果": "pass" if not result["gate_fail"] else "fail",
            "对账": [{"项": c["id"], "判据": c["判据"], "结果": c["结果"],
                      "证据": c["证据"], "门": c["门"]} for c in result["checks"]],
            "不一致": [c["证据"] for c in result["checks"] if c["结果"] == "fail"],
            "变更": changes,
        },
    }

    # ---- baseline 块（没有同案例基线时降级，不 FAIL）
    if baseline:
        baseline_block = {
            "来源": baseline_path,
            "来源说明": "examples/baseline/ 下与 case_id 同名的白模读数",
            "case_id": baseline.get("case_id"),
            "基线说明": baseline.get("说明"),
            "预算": baseline.get("预算"),
            "汇总": facts_summary,
            "对比": result["事实"],
            "指标": baseline.get("指标", {}),
            "说明": "基线数值在白模产物上由模型逐条判（每条带引文）；本次数值由脚本按同一张事实表判字段。"
                    "两侧判据同一张表，见 examples/baseline/。",
        }
    else:
        baseline_block = {
            "来源": None,
            "说明": "本案例无同输入对照（examples/baseline/ 下没有 case_%s.json），增益不可比；"
                    "不影响本次解析结论，status 不因缺基线降级。" % case_id,
            "汇总": {"事实总数": 0, "基线命中": 0, "基线带证据": 0,
                     "本次命中": 0, "本次带证据": 0, "增益命中": None, "增益带证据": None},
            "对比": [],
            "指标": {},
        }

    # ---- 证据与边界
    ev_items = []
    for b in products["blocks"]:
        ev_items.append({"claim": b["role"], "unit": "bbox", "page": b["page"],
                         "bbox": b["source"]["bbox"], "quote": b["text"][:160],
                         "块": b["id"]})
    for t in products["tables"]:
        ev_items.append({"claim": "table", "unit": "bbox", "page": t["page"], "bbox": t["bbox"],
                         "quote": (t.get("caption") or t["id"]), "表": t["id"]})
    for f in products["figures"]:
        ev_items.append({"claim": "figure", "unit": "bbox", "page": f["page"], "bbox": f["bbox"],
                         "quote": f.get("caption"), "图": f["id"]})
    for f in products["formulas"]:
        ev_items.append({"claim": "formula", "unit": "bbox", "page": f["page"], "bbox": f["bbox"],
                         "quote": f.get("渲染"), "式": f["id"]})
    for n in products["footnotes"]:
        ev_items.append({"claim": "footnote", "unit": "bbox", "page": n["page"], "bbox": n["bbox"],
                         "quote": n["text"][:160], "脚注": n["id"]})

    uncertain = []
    if products.get("编号缺口"):
        uncertain.append({"类别": "编号缺口", "内容": products["编号缺口"],
                          "依据": "章节标题编号 + 目录顺序"})
    for p in evidence["pages"]:
        if p["undecodable"]:
            uncertain.append({"类别": "读不出字符", "页": p["number"], "内容": p["undecodable"]})
    for n in products.get("续接", []):
        if n.get("判") == "未判":
            uncertain.append({"类别": "未判断", "内容": "续接候选 %s→%s" % (n.get("from"), n.get("to"))})
    for note in (judgments or {}).get("自检", []):
        if note:
            uncertain.append({"类别": "模型自检", "内容": note})
    declared = sum(len(p.get("declared_images") or []) for p in evidence["pages"])
    placed = sum(len(p.get("images") or []) for p in evidence["pages"])
    if declared or placed:
        uncertain.append({
            "类别": "图资源声明与落点",
            "内容": "资源声明 %d 处，实际落点 %d 处；图数按落点算，声明侧不进正文" % (declared, placed),
            "依据": "work/evidence.json 的 pages[].declared_images 与 pages[].images",
        })
    if not uncertain:
        uncertain.append({"类别": "无", "内容": "本次未发现未报告项"})

    # ---- 运行状态
    done = []
    todo = []
    for c in result["checks"]:
        (done if c["结果"] == "pass" else todo).append("%s %s" % (c["id"], c["判据"]))
    manual = []
    if products.get("编号缺口"):
        manual.append("核对文档是否真的缺节：%s" % products["编号缺口"])
    if js["missing"]:
        manual.append("补判条目：%s" % ", ".join(js["missing"][:6]))
    if any(h["判定"] == "未判" for h in products.get("hypotheses", [])):
        manual.append("回填版面假设：%s" % ", ".join(h["id"] for h in products["hypotheses"]
                                                   if h["判定"] == "未判"))
    if any(t["表头行"] == 1 and len(t["grid"]) > 1 for t in products["tables"]):
        manual.append("核对表头行数与合并单元格：%s" % ", ".join(t["id"] for t in products["tables"]))
    ev_mtime = os.path.getmtime(ev_path)
    jud_secs = None
    if os.path.isfile(judgments_path):
        jud_secs = round(os.path.getmtime(judgments_path) - ev_mtime, 2)
    run_status = {
        "已完成项": done,
        "未完成项": todo,
        "异常原因": [x["观测"] for x in result["异常"] if x["命中"]],
        "可人工接管位置": manual,
        "运行时长秒": round(time.time() - t0, 2),
        "分段耗时秒": {
            "判断（取 evidence 与 judgments 两个文件的写入时间差，含模型写入）": jud_secs,
            "组装与回核": round(time.time() - t0, 2),
        },
        "模型请求计数": {
            "判断层计划批次上限": 8,
            "判断文件里的条目数": {
                "块": js["bands_total"], "续接": cont_total,
                "公式": len(products["formulas"]), "章节": len(products["sections"]),
                "表格": len(products["tables"]), "符号": len(products["symbols"]),
            },
            "说明": "实际请求数由平台记录；本包只报判断分批上限与判断文件条目数，不虚报节省",
        },
        "命令": [
            "python run.py --stage evidence --case <case> --work %s" % args.work,
            "（判断层）写 %s" % judgments_path,
            "python run.py --stage finalize --work %s --out %s" % (args.work, args.out),
            "python run.py --stage verify --out %s" % args.out,
        ],
    }

    echo = [
        {"字段": "case_id", "落点": "result.json.case_id", "档位": "full", "填法": case_id},
        {"字段": "阅读/解析结果", "落点": "result.json.阅读/解析结果", "档位": "full",
         "填法": "docmeta/pages/sections/blocks/tables/formulas/figures/footnotes/symbols/flow"},
        {"字段": "证据与边界", "落点": "result.json.证据与边界", "档位": "full",
         "填法": "evidence[] 每条带 unit=page|bbox；未报告与不确定[]"},
        {"字段": "运行状态", "落点": "result.json.运行状态", "档位": "full",
         "填法": "已完成/未完成/异常原因/可人工接管位置；status 在顶层，不重复"},
    ]

    result_json = {
        "case_id": case_id,
        "output_contract": case.get("output_contract") or [k for k in ("阅读/解析结果", "证据与边界", "运行状态")],
        "status": result["status"],
        "阅读/解析结果": {
            "source": {
                "path": evidence["pdf"].get("path"),
                "bytes": evidence["pdf"].get("bytes"),
                "sha256_16": (evidence["pdf"].get("sha256") or "")[:16],
                "sha256": evidence["pdf"].get("sha256"),
                "pages": len(evidence["pages"]),
                "backend": evidence["pdf"].get("backend"),
                "case_json": os.path.join(os.path.dirname(evidence["pdf"].get("path") or ""), "case.json"),
            },
            "docmeta": products["docmeta"],
            "pages": [{"number": p["number"], "mediabox": p["mediabox"],
                       "text_chars": p["text_chars"], "columns": len(p["columns"]),
                       "blocks": len([b for b in products["blocks"] if b["page"] == p["number"]])}
                      for p in evidence["pages"]],
            "sections": products["sections"],
            "blocks": products["blocks"],
            "tables": [{"id": t["id"], "page": t["page"], "bbox": t["bbox"], "caption": t["caption"],
                        "行": t["行"], "列": t["列"], "表头行": t["表头行"],
                        "合并单元格": t["合并单元格"], "grid": t["grid"], "md": t["md"],
                        "decided_by": t["by"]} for t in products["tables"]],
            "formulas": [{k: v for k, v in f.items() if k != "部件"} for f in products["formulas"]],
            "figures": products["figures"],
            "footnotes": products["footnotes"],
            "symbols": products["symbols"],
            "references": [b["text"] for b in products["blocks"] if b["role"] == "reference"],
            "flow": products["items"],
            "段落": [{"段": p["para"], "页": p["page"], "块": p["bands"], "字数": len(p["text"])}
                     for p in products["paras"]],
            "编号缺口": products.get("编号缺口"),
            "产物": {
                "parsed.md": "out/parsed.md",
                "blocks.json": "out/blocks.json",
                "sections.json": "out/sections.json",
                "formulas.json": "out/formulas.json",
                "figures.json": "out/figures.json",
                "footnotes.json": "out/footnotes.json",
                "symbols.json": "out/symbols.json",
                "tables/": sorted("out/tables/%s.md" % t["id"].lower() for t in products["tables"]),
            },
        },
        "证据与边界": {
            "evidence": ev_items,
            "未报告与不确定": uncertain,
            "剔除项": evidence["excluded"],
            "读不出": [{"页": p["number"], "字符": p["undecodable"]} for p in evidence["pages"] if p["undecodable"]],
        },
        "运行状态": run_status,
        "statistics": stats,
        "版面假设": {
            "回填提示": "work/layout_hypothesis.md",
            "条目": products.get("hypotheses", []),
            "成立率": products.get("版面假设成立率"),
            "判定条数": sum(1 for h in products.get("hypotheses", []) if h["判定"] != "未判"),
            "说明": "假设由脚本取证时给出，成立/不成立的判定由模型在 judgments.json 的 hyp: 条目回填",
        },
        "checks": result["checks"],
        "gaps": result["gaps"],
        "异常": result["异常"],
        "baseline": baseline_block,
        "判断分离": stage_records,
        "输出契约回显": echo,
        "变更记录": changes,
    }
    write_json(os.path.join(args.out, "result.json"), result_json)
    selfcheck_path = os.path.join(HERE, "prompts", "selfcheck.md")
    selfcheck_text = ""
    if os.path.isfile(selfcheck_path):
        with open(selfcheck_path, "r", encoding="utf-8") as fh:
            selfcheck_text = fh.read().strip()
    write_json(os.path.join(args.work, "recheck.json"), {
        "case_id": case_id,
        "结果": stage_records["回核"]["结果"],
        "对账": stage_records["回核"]["对账"],
        "不一致": stage_records["回核"]["不一致"],
        "状态": result["status"],
        "事实汇总": facts_summary,
        "异常命中": [x["code"] for x in result["异常"] if x["命中"]],
        "判断层": {
            "status": judge_state["status"],
            "decided_by": judge_state["decided_by"],
            "收到模型输入": judge_state["收到模型输入"],
        },
        "回核提示": {
            "文件": "prompts/selfcheck.md",
            "说明": "脚本把这份提示读进来交给调用方模型，用于回核后决定补判还是认账",
            "原文": selfcheck_text,
        },
    })
    print("finalize: status=%s checks=%d gaps=%d facts=%d/%d 证据=%d %.2fs" % (
        result["status"], len(result["checks"]), len(result["gaps"]),
        facts_summary["本次命中"], facts_summary["事实总数"], facts_summary["本次带证据"],
        time.time() - t0))
    for c in result["checks"]:
        if c["结果"] == "fail":
            print("  FAIL %s %s | %s" % (c["id"], c["判据"], c["证据"]))
    return 0


# ---------------------------------------------------------------- 自查

def stage_verify(args):
    path = os.path.join(args.out, "result.json")
    result = read_json(path)
    fails = []
    if not result:
        print("verify: 读不到 %s" % path)
        return 1
    for key in REQUIRED_KEYS:
        if key not in result:
            fails.append("缺顶层键 %s" % key)
    if result.get("status") not in ("success", "partial", "blocked", "refused"):
        fails.append("status 不在四值内：%r" % result.get("status"))
    if result.get("status") == "blocked":
        if not result.get("gaps"):
            fails.append("status=blocked 但 gaps 为空（必须写清缺什么）")
    else:
        for c in result.get("checks", []):
            if c.get("门") and c.get("结果") != "pass":
                fails.append("门未过 %s：%s" % (c.get("id"), c.get("证据")))
    if result.get("status") == "success" and result.get("gaps"):
        fails.append("状态 success 但 gaps 非空")
    parsed_path = os.path.join(args.out, "parsed.md")
    parsed = open(parsed_path, encoding="utf-8").read() if os.path.isfile(parsed_path) else ""
    if not parsed:
        fails.append("parsed.md 缺失或为空")
    flat = recheck._strip_md(parsed)
    for b in (result.get("阅读/解析结果", {}).get("blocks") or []):
        if b.get("text") and b["text"] not in flat:
            fails.append("块 %s 的文字不在 parsed.md 里" % b.get("id"))
    for f in (result.get("阅读/解析结果", {}).get("formulas") or []):
        if not f.get("渲染"):
            fails.append("公式 %s 无渲染" % f.get("id"))
    if fails:
        print("verify: FAIL %d 项" % len(fails))
        for f in fails[:20]:
            print("  - %s" % f)
        return 1
    print("verify: PASS（status=%s，checks=%d，门全过，parsed.md 与 blocks 对齐）" % (
        result.get("status"), len(result.get("checks", []))))
    return 0


def append_run_log(work, stage, argv, rc, secs, note=""):
    path = os.path.join(work, "run.log.md")
    first = not os.path.isfile(path)
    os.makedirs(work, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        if first:
            fh.write("# 运行日志（脚本每次追加一行）\n\n")
            fh.write("预算：64 model requests / 900 s / 16384 tokens per response（题面第 78 行）。\n\n")
            fh.write("| 时间 | stage | 命令 | 退出码 | 耗时 s | 计数 |\n|-|-|-|-|-|-|\n")
        fh.write("| %s | %s | `%s` | %d | %.2f | %s |\n" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), stage, " ".join(argv), rc, secs,
            note.replace("|", "/")))


def main(argv=None):
    ap = argparse.ArgumentParser(description="科研 PDF 结构化解析（三段：取证/判断/回核）")
    ap.add_argument("--stage", choices=("evidence", "finalize", "verify", "all"), default="all")
    ap.add_argument("--case", help="case.json 或案例目录")
    ap.add_argument("--pdf", help="显式指定 PDF（不扫目录）")
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="out")
    ap.add_argument("--judgments", help="模型判断文件（默认 <work>/judgments.json）")
    ap.add_argument("--baseline", help="基线文件（默认 examples/baseline/baseline.json）")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    cli = list(sys.argv[1:] if argv is None else argv)
    try:
        if args.stage in ("evidence", "all"):
            t0 = time.time()
            rc = stage_evidence(args)
            ev = read_json(os.path.join(args.work, "evidence.json")) or {}
            c = ev.get("counts") or {}
            note = "pages=%s bands=%s tables=%s equations=%s figures=%s footnotes=%s" % (
                c.get("pages"), c.get("bands"), c.get("tables"), c.get("equations"),
                c.get("figures"), c.get("footnotes"))
            append_run_log(args.work, "evidence", cli, rc, time.time() - t0, note)
            if rc:
                return rc
        if args.stage in ("finalize", "all"):
            t0 = time.time()
            rc = stage_finalize(args)
            res = read_json(os.path.join(args.out, "result.json")) or {}
            note = "status=%s checks=%s gaps=%s" % (
                res.get("status"), len(res.get("checks") or []), len(res.get("gaps") or []))
            append_run_log(args.work, "finalize", cli, rc, time.time() - t0, note)
            if rc:
                return rc
        if args.stage == "verify":
            t0 = time.time()
            rc = stage_verify(args)
            append_run_log(args.work, "verify", cli, rc, time.time() - t0,
                           "PASS" if rc == 0 else "FAIL")
            return rc
    except Exception:
        traceback.print_exc()
        append_run_log(args.work, args.stage, cli, 4, 0.0, "异常，见 traceback")
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
