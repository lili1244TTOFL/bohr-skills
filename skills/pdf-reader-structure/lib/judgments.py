"""判断层：条目 id、取值域、归一化。

一条判断只四个字段：`{id, decision, reason, basis}`。id 带类型前缀，取值域按前缀写死：

| 前缀 | 条目 | decision 取值域 |
|-|-|-|
| `role:` | 每个块 | rules/roles.md 的 17 个角色值 |
| `para:` | 每个块 | `新段`，或本文档任一 `P<页>-B<序>` 块 id（并到该块所在段，可跨页跨栏） |
| `cont:` | 每个续接候选 | `续接` / `新段` |
| `sec:` | 每个标题候选块 | `层级1` / `层级2` / `层级3` / `不是标题` |
| `table:` | 每张表 | `表头1行` / `表头2行` / `表头3行` |
| `eq:` | 每个公式 | 渲染字符串（字符须都在取证字符集里） |
| `sym:` | 每个符号 | `U+XXXX`，或 `无法映射` |
| `hyp:` | 每条版面假设 | `成立` / `不成立` / `未定` |
| `num:` | 文档自身编号 | `有缺口` / `无缺口`（缺口详情写 reason） |

旧格式（`bands`/`续接`/`公式`/`章节`/`表格`/`符号` 六个数组）也认，读进来后归一成同一份结构。
"""

import re

ROLES = {
    "title", "authors", "affiliation", "abstract_heading", "abstract_body", "keywords",
    "section_heading", "body", "figure_caption", "table_caption", "reference",
    "equation", "footnote", "running_head", "footer", "page_number", "other",
}
BODY_ROLES = {"body", "abstract_body"}
SEC_LEVELS = {"层级1": 1, "层级2": 2, "层级3": 3, "不是标题": None}
CONT_DECISIONS = {"续接", "新段"}
HYP_DECISIONS = {"成立", "不成立", "未定"}

DOMAINS = {
    "role": ROLES,
    "para": None,        # 自由：`新段` 或块 id（归一化时校验）
    "cont": CONT_DECISIONS,
    "sec": set(SEC_LEVELS),
    "table": {"表头1行", "表头2行", "表头3行"},
    "eq": None,          # 自由：渲染字符串
    "sym": None,         # 自由：`U+XXXX` 或 `无法映射`
    "hyp": HYP_DECISIONS,
    "num": {"有缺口", "无缺口"},
}


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def template(evidence):
    """工作单与 judgments.template.json 共用：所有待判条目，decision 给候选值或空。"""
    items = []
    for b in evidence["bands"]:
        items.append({"id": "role:" + b["id"], "decision": b["role_candidate"],
                      "reason": "", "basis": ""})
    for b in evidence["bands"]:
        items.append({"id": "para:" + b["id"], "decision": "新段",
                      "reason": "", "basis": ""})
    for c in evidence["continuations"]:
        items.append({"id": "cont:%s->%s" % (c["from"], c["to"]), "decision": "",
                      "reason": "", "basis": ""})
    for b in evidence["bands"]:
        if b["role_candidate"] in ("section_heading", "abstract_heading"):
            items.append({"id": "sec:" + b["id"], "decision": "层级1",
                          "reason": "", "basis": ""})
    for t in evidence["tables"]:
        items.append({"id": "table:" + t["id"], "decision": "表头1行",
                      "reason": "", "basis": ""})
    for e in evidence["equations"]:
        items.append({"id": "eq:" + e["id"], "decision": "",
                      "reason": "", "basis": ""})
    for i, s in enumerate(evidence["symbols"], 1):
        items.append({"id": "sym:SYM%d" % i, "decision": s["codepoint"],
                      "reason": "", "basis": ""})
    for h in evidence.get("hypotheses", []):
        items.append({"id": "hyp:" + h["id"], "decision": "",
                      "reason": "", "basis": ""})
    items.append({"id": "num:numbering", "decision": "", "reason": "", "basis": ""})
    return {
        "case_id": evidence["case_id"],
        "轮次": 1,
        "确认读过工作单": False,
        "items": items,
    }


def _para_ok(decision, band, page_bands):
    if decision in ("新段", "", None):
        return True
    # 段落可跨页跨栏合并：目标块只要在本文档里就合法
    return decision in page_bands["all"]


def normalize(raw, evidence):
    """把模型给的文件（新格式 items 或旧格式六数组）归一成内部结构。

    返回 dict：roles / paras / conts / secs / tables / eqs / syms / hyps / missing /
    unknown / dup / 确认读过工作单。缺的条目记进 missing（不回退成规则结论）。
    """
    band_ids = [b["id"] for b in evidence["bands"]]
    band_by_id = {b["id"]: b for b in evidence["bands"]}
    page_bands = {"all": set(band_ids)}
    for b in evidence["bands"]:
        page_bands.setdefault(b["page"], set()).add(b["id"])
    out = {
        "roles": {}, "paras": {}, "conts": {}, "secs": {}, "tables": {}, "eqs": {},
        "syms": {}, "hyps": {}, "num": {},
        "missing": [], "unknown": [], "bad": [], "dup": [],
        "确认读过工作单": bool((raw or {}).get("确认读过工作单")),
    }
    if not raw:
        out["missing"] = ([("role:" + i) for i in band_ids]
                          + [("para:" + i) for i in band_ids]
                          + ["cont:%s->%s" % (c["from"], c["to"]) for c in evidence["continuations"]]
                          + ["table:" + t["id"] for t in evidence["tables"]]
                          + ["eq:" + e["id"] for e in evidence["equations"]]
                          + ["sym:SYM%d" % i for i in range(1, len(evidence["symbols"]) + 1)]
                          + ["hyp:" + h["id"] for h in evidence.get("hypotheses", [])]
                          + ["num:numbering"])
        return out

    items = list(raw.get("items") or [])
    if not items:
        # 旧格式兼容
        for item in raw.get("bands", []):
            if item.get("id"):
                items.append({"id": "role:" + item["id"], "decision": item.get("role"),
                              "reason": item.get("note", ""), "basis": item.get("note", "")})
                if item.get("para"):
                    items.append({"id": "para:" + item["id"], "decision": item["para"],
                                  "reason": "", "basis": ""})
        for c in raw.get("续接", []):
            items.append({"id": "cont:%s->%s" % (c.get("from"), c.get("to")),
                          "decision": c.get("判"), "reason": c.get("说明", ""), "basis": ""})
        for e in raw.get("公式", []):
            items.append({"id": "eq:" + str(e.get("id")), "decision": e.get("渲染"),
                          "reason": e.get("依据", ""), "basis": ""})
        for s in raw.get("章节", []):
            lv = s.get("level") or 1
            items.append({"id": "sec:" + str(s.get("band")), "decision": "层级%d" % lv,
                          "reason": "", "basis": ""})
        for t in raw.get("表格", []):
            items.append({"id": "table:" + str(t.get("id")),
                          "decision": "表头%d行" % int(t.get("表头行") or 1),
                          "reason": t.get("说明", ""), "basis": ""})
        for i, s in enumerate(raw.get("符号", []), 1):
            items.append({"id": "sym:SYM%d" % i, "decision": s.get("codepoint") or "无法映射",
                          "reason": s.get("说明", ""), "basis": ""})

    seen = set()
    for item in items:
        iid = (item.get("id") or "").strip()
        if not iid:
            continue
        if iid in seen:
            out["dup"].append(iid)
            continue
        seen.add(iid)
        kind, _, target = iid.partition(":")
        decision = item.get("decision")
        reason = _norm(item.get("reason"))
        basis = _norm(item.get("basis")) or reason
        if kind == "role":
            if target not in band_by_id:
                out["unknown"].append(iid)
                continue
            if decision in ROLES:
                out["roles"][target] = {"role": decision, "by": "model",
                                        "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不在角色表" % (decision,))
        elif kind == "para":
            if target not in band_by_id:
                out["unknown"].append(iid)
                continue
            b = band_by_id[target]
            if _para_ok(decision, b, page_bands):
                out["paras"][target] = {"decision": decision or "新段",
                                        "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不是同页块 id" % (decision,))
        elif kind == "cont":
            if decision in CONT_DECISIONS:
                out["conts"][target] = {"判": decision, "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不在 {续接,新段}" % (decision,))
        elif kind == "sec":
            if target not in band_by_id:
                out["unknown"].append(iid)
                continue
            if decision in SEC_LEVELS:
                out["secs"][target] = {"decision": decision, "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不在层级域" % (decision,))
        elif kind == "table":
            if decision in DOMAINS["table"]:
                out["tables"][target] = {"表头行": int(re.sub(r"\D", "", decision) or 1),
                                         "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不在表头域" % (decision,))
        elif kind == "eq":
            if _norm(decision):
                out["eqs"][target] = {"渲染": _norm(decision), "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision 为空（要写渲染结果）")
        elif kind == "sym":
            m = re.match(r"SYM(\d+)$", target)
            if not m:
                out["unknown"].append(iid)
                continue
            idx = int(m.group(1)) - 1
            syms = evidence["symbols"]
            if idx < 0 or idx >= len(syms):
                out["unknown"].append(iid)
                continue
            ch = syms[idx]["char"]
            d = (decision or "").strip()
            if d == "无法映射" or re.fullmatch(r"U\+[0-9A-F]{4,6}", d):
                out["syms"][ch] = {"decision": d, "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不是 U+XXXX" % (decision,))
        elif kind == "hyp":
            if decision in HYP_DECISIONS:
                out["hyps"][target] = {"判定": decision, "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不在 {成立,不成立,未定}" % (decision,))
        elif kind == "num":
            if decision in ("有缺口", "无缺口"):
                out["num"] = {"decision": decision, "reason": reason, "basis": basis}
            else:
                out["bad"].append(iid + " 的 decision=%r 不在 {有缺口,无缺口}" % (decision,))
        else:
            out["unknown"].append(iid)

    for iid in [("role:" + i) for i in band_ids] + [("para:" + i) for i in band_ids]:
        kind, _, target = iid.partition(":")
        if target not in (out["roles"] if kind == "role" else out["paras"]):
            out["missing"].append(iid)
    for c in evidence["continuations"]:
        key = "%s->%s" % (c["from"], c["to"])
        if key not in out["conts"]:
            out["missing"].append("cont:" + key)
    for t in evidence["tables"]:
        if t["id"] not in out["tables"]:
            out["missing"].append("table:" + t["id"])
    for e in evidence["equations"]:
        if e["id"] not in out["eqs"]:
            out["missing"].append("eq:" + e["id"])
    for i, s in enumerate(evidence["symbols"], 1):
        if s["char"] not in out["syms"]:
            out["missing"].append("sym:SYM%d" % i)
    for h in evidence.get("hypotheses", []):
        if h["id"] not in out["hyps"]:
            out["missing"].append("hyp:" + h["id"])
    if not out["num"]:
        out["missing"].append("num:numbering")
    return out


def apply_paragraphs(evidence, normalized):
    """把 `para:` 判断变成段落归属：并到目标块所在段，`新段` 开新段。

    decision 指向另一块时，并到**该块**的段；目标块还没判就先记它自己开的新段（顺序扫描）。
    """
    para_of = {}
    order = []
    for b in evidence["bands"]:
        bid = b["id"]
        p = normalized["paras"].get(bid)
        if p is None:
            para_of[bid] = "UNJUDGED-" + bid
            order.append(para_of[bid])
            continue
        d = p["decision"]
        if d == "新段":
            pid = "P%d-P%02d" % (b["page"], len(order) + 1)
            para_of[bid] = pid
            order.append(pid)
        elif d in para_of:
            para_of[bid] = para_of[d]
        else:
            # 指向后面的块：先挂到它自己（扫描到那一块时已建段）
            pid = "P%d-P%02d" % (b["page"], len(order) + 1)
            para_of[bid] = pid
            order.append(pid)
    # 第二遍：修正「先引用、后建段」的指针，把引用块的段合并到目标段
    for b in evidence["bands"]:
        p = normalized["paras"].get(b["id"])
        if not p or p["decision"] in ("新段", None):
            continue
        target = p["decision"]
        if target in para_of and para_of[b["id"]] != para_of[target]:
            old, new = para_of[b["id"]], para_of[target]
            for k, v in para_of.items():
                if v == old:
                    para_of[k] = new
    return para_of


def summary(normalized, evidence):
    total = (len(evidence["bands"]) * 2 + len(evidence["continuations"])
             + len(evidence["tables"]) + len(evidence["equations"])
             + len(evidence["symbols"]) + len(evidence.get("hypotheses", [])) + 1
             + len([b for b in evidence["bands"]
                    if b["role_candidate"] in ("section_heading", "abstract_heading")]))
    judged = len(normalized["roles"]) + len(normalized["paras"]) + len(normalized["conts"]) \
        + len(normalized["tables"]) + len(normalized["eqs"]) + len(normalized["syms"]) \
        + len(normalized["hyps"]) + (1 if normalized["num"] else 0) \
        + len([b for b in evidence["bands"]
               if b["id"] in normalized["secs"]
               and b["role_candidate"] in ("section_heading", "abstract_heading")])
    return {"应判": total, "已判": judged, "未判": max(0, len(normalized["missing"])),
            "非法": len(normalized["bad"]), "未知 id": len(normalized["unknown"]),
            "重复": len(normalized["dup"])}
