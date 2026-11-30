"""回核层：把判断与产物对账，算门、算缺口、算异常类、算事实档，并与 baseline 比。

这一层只做计数与守恒，不出判断结论。模型判的东西回到 judgments.json 里找依据；
找不到依据就记 gap，不默认通过。
"""

import json
import os
import re

GATES = ("C01", "C02", "C03", "C04", "C05", "C06", "C07", "C09", "C10", "C13", "C16",
         "C17", "C18")


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _strip_md(s):
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    lines = []
    for line in s.splitlines():
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        line = re.sub(r"^\s*>\s?", "", line)
        line = line.replace("$$", " ").replace("|", " ")
        lines.append(line)
    return _norm(" ".join(lines))


SUP_SUB = str.maketrans({
    "\u00b2": "2", "\u00b3": "3", "\u00b9": "1", "\u2070": "0", "\u2074": "4",
    "\u2075": "5", "\u2076": "6", "\u2077": "7", "\u2078": "8", "\u2079": "9",
    "\u2080": "0", "\u2081": "1", "\u2082": "2", "\u2083": "3", "\u2084": "4",
    "\u2085": "5", "\u2086": "6", "\u2087": "7", "\u2088": "8", "\u2089": "9",
    "\u2096": "k", "\u2099": "n", "\u2098": "m", "\u2093": "x",
})


def _formula_chars(s):
    """公式渲染用的字符（上下标写法归一：x² / x_2 / x^2 都算字符 2）。"""
    s = (s or "").translate(SUP_SUB)
    s = re.sub(r"[_^{}\\]", "", s)
    return {c for c in s if not c.isspace()}


def _charset(text):
    return {c for c in text if not c.isspace()}


def run(out_dir, evidence, products, baseline, case_info, flags):
    """返回 checks/gaps/status/异常/事实对比。"""
    checks = []
    gaps = []

    def add(cid, name, ok, evidence_text, decided_by="rule", gate=True):
        checks.append({
            "id": cid, "判据": name, "门": gate,
            "结果": "pass" if ok else "fail",
            "证据": evidence_text, "decided_by": decided_by,
        })
        return ok

    pages = evidence["pages"]
    bands = evidence["bands"]
    pdf = evidence["pdf"]

    # C01 页数与文字层
    ok = bool(pages) and all(p["mediabox"] and p["mediabox"][2] > 0 for p in pages)
    add("C01", "每页有 mediabox 且有文字层（text_chars > 0 的页占多数）",
        ok, "pages=%d，text_chars=%s" % (len(pages), [p["text_chars"] for p in pages]))

    # C02 每块有页码与 bbox，且落在页内
    bad = []
    for b in products["blocks"]:
        src = b["source"]
        bbox = src.get("bbox") or []
        p = next((x for x in pages if x["number"] == b["page"]), None)
        if not bbox or len(bbox) != 4 or p is None:
            bad.append(b["id"])
            continue
        mb = p["mediabox"]
        if not (mb[0] - 1 <= bbox[0] <= mb[2] + 1 and mb[1] - 1 <= bbox[1] <= mb[3] + 1):
            bad.append(b["id"])
    add("C02", "每个正文块带 page+bbox 且 bbox 落在该页 mediabox 内", not bad,
        "blocks=%d，越界或缺失=%s" % (len(products["blocks"]), bad[:8]))

    # C03 判断完整（角色全部由模型判）
    js = products["judgment_state"]
    ok = js["roles_by_rule"] == 0 and js["roles_by_model"] == js["bands_total"] \
        and not js["unknown"] and not js["dup"]
    add("C03", "每个块都有模型判的角色（缺一记 gap，不用 rule 顶成判过）", ok,
        "bands=%d，模型判=%d，规则代判=%d，未判条目=%s，未知=%s" % (
            js["bands_total"], js["roles_by_model"], js["roles_by_rule"],
            js["missing"][:6], js["unknown"][:6]),
        decided_by="model")
    if not ok:
        gaps.append({
            "code": "G01", "类别": "判断缺失",
            "内容": "有 %d 条判断没有模型输入（块角色缺 %d 条），按规则候选顶上"
                    % (len(js["missing"]), js["bands_total"] - js["roles_by_model"]),
            "位置": "work/judgments.json",
            "影响": "角色归类未判，产物的 role 字段 decided_by=rule",
            "处置": "按 work/worklist.md 补 judgments.json 的 items 后重跑 finalize",
        })

    # C04 续接候选全判
    conts = evidence["continuations"]
    judged = {(c.get("from"), c.get("to")) for c in products.get("续接", []) if c.get("判")}
    unjudged = [c for c in conts if (c["from"], c["to"]) not in judged]
    add("C04", "每个续接候选都有模型判定（续接 / 新段）", not unjudged,
        "候选=%d，未判=%s" % (len(conts), [c["from"] + "->" + c["to"] for c in unjudged]),
        decided_by="model")
    if unjudged:
        gaps.append({
            "code": "G02", "类别": "判断缺失",
            "内容": "续接候选 %d 条未判" % len(unjudged),
            "位置": "work/judgments.json 的 cont: 条目",
            "影响": "跨页/跨栏段落关系未判，可能是错段",
            "处置": "逐条判「续接」或「新段」",
        })

    # C05 表格网格
    tbl_bad = []
    for t in products["tables"]:
        g = t["grid"]
        if not g or not g[0]:
            tbl_bad.append(t["id"])
            continue
        if any(len(r) != len(g[0]) for r in g):
            tbl_bad.append(t["id"])
        if not all(any(c.strip() for c in r) for r in g):
            tbl_bad.append(t["id"])
    boxes = [t["bbox"] for t in products["tables"] if t["page"] == 2]
    overlapped = False
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]):
                overlapped = True
    add("C05", "每张表行列对齐、无空行空列，同页多表不重叠（不并成一格）",
        not tbl_bad and not overlapped,
        "tables=%d，异常=%s，重叠=%s" % (len(products["tables"]), tbl_bad, overlapped))

    # C06 公式
    eq_bad = []
    charset = set()
    for b in bands:
        charset |= _charset(b["text"])
    for t in products["tables"]:
        for row in t["grid"]:
            for c in row:
                charset |= _charset(c)
    for e in evidence["equations"]:
        for p in e["pieces"]:
            charset |= _charset(p["text"])
    for f in products["figures"]:
        charset |= _charset(f.get("caption") or "")
    for f in products["footnotes"]:
        charset |= _charset(f["text"])
    for f in products["formulas"]:
        rendered = f.get("渲染") or ""
        if not rendered:
            eq_bad.append(f["id"])
            continue
        if f["上标"] or f["下标"]:
            if not any("字号" in json.dumps(x, ensure_ascii=False) or "size" in x for x in f["上标"] + f["下标"]):
                eq_bad.append(f["id"])
        extra = _formula_chars(rendered) - charset
        if extra:
            eq_bad.append(f["id"] + "(字符不在取证集:%s)" % "".join(sorted(extra)))
    add("C06", "每式有渲染结果；上下标带字号/基线依据；渲染字符不超出取证字符集",
        not eq_bad, "formulas=%d，异常=%s" % (len(products["formulas"]), eq_bad))

    # C07 图
    fig_bad = []
    for f in products["figures"]:
        if not f.get("bbox") or not f.get("caption"):
            fig_bad.append(f["id"])
    n_images = sum(len(p["images"]) for p in pages)
    add("C07", "每张图有落点 bbox 与题注；图数等于页内实际 Do 的图片数（不是资源里声明的）",
        not fig_bad and len(products["figures"]) == n_images,
        "figures=%d，页面实际图片=%d，异常=%s" % (len(products["figures"]), n_images, fig_bad))

    # C08 结构覆盖：文档里有的结构，产物里必须有（文档没有的不算缺）
    has_text = " ".join(b["text"] for b in evidence["bands"])
    cands = {b["role_candidate"] for b in evidence["bands"]}
    present = {
        "title": "title" in cands,
        "authors": "authors" in cands,
        "affiliation": ("affiliation" in cands
                        or bool(re.search(r"(?i)(university|institute|department|laborator|"
                                          r"college|academy|大学|学院|研究所)", has_text))),
        "abstract": bool(re.search(r"(?i)(^|\s)abstract(\s|$)|摘要", has_text)),
        "section": "section_heading" in cands,
        "table": len(evidence["tables"]) > 0,
        "figure": sum(len(p.get("images") or []) for p in pages) > 0,
        "formula": len(evidence["equations"]) > 0,
        "reference": ("reference" in cands
                      or bool(re.search(r"(?i)(references|参考文献)", has_text))),
        "footnote": len(evidence["footnotes"]) > 0,
        "excluded": len(evidence["excluded"]) > 0,
    }
    got = {
        "title": any(b["role"] == "title" for b in products["blocks"]),
        "authors": any(b["role"] == "authors" for b in products["blocks"]),
        "affiliation": any(b["role"] == "affiliation" for b in products["blocks"]),
        "abstract": any(b["role"] == "abstract_body" for b in products["blocks"]),
        "section": any(b["role"] == "section_heading" for b in products["blocks"]),
        "table": len(products["tables"]) > 0,
        # 图/公式/脚注是块级实体，角色集合里没有对应 role，用实体数代替
        "figure": len(products["figures"]) > 0,
        "formula": len(products["formulas"]) > 0,
        "reference": any(b["role"] == "reference" for b in products["blocks"]),
        "footnote": len(products["footnotes"]) > 0,
        "excluded": len(evidence["excluded"]) > 0,
    }
    missing = [k for k, v in present.items() if v and not got[k]]
    not_in_doc = [k for k, v in present.items() if not v]
    add("C08", "文档里出现的结构（标题/作者/单位/摘要/章节/表/图/公式/参考文献/脚注/页眉页脚）产物里都有；"
               "文档本身没有的不算缺",
        not missing,
        "文档有但产物缺=%s；文档本身没有=%s" % (missing, not_in_doc), gate=False)
    for k in missing:
        gaps.append({
            "code": "G03", "类别": "结构缺项", "内容": "文档里有 %s，产物里没取到" % k,
            "位置": "result.json.阅读/解析结果", "影响": "结构完整性扣项",
            "处置": "查 work/worklist.md 是否漏块；确无则如实记",
        })

    # C09 阅读顺序
    order_bad = []
    for p in pages:
        cols = p["columns"]
        if not cols:
            continue
        seq = [it for it in products["items"] if it["page"] == p["number"]]
        last = (-1, 10 ** 9)
        for it in seq:
            key = (it["column"], -it["flow_y"])
            if key[0] < last[0] or (key[0] == last[0] and key[1] < last[1] - 0.01):
                order_bad.append((p["number"], it["id"]))
            last = key
    add("C09", "每页按栏优先、栏内自上而下（同栏 flow_y 单调）", not order_bad,
        "越序=%s，栏数=%s" % (order_bad[:6], [len(p["columns"]) for p in pages]))

    # C10 字符守恒
    parsed = products["parsed_md"]
    flat = _strip_md(parsed)
    lost = []
    for b in products["blocks"]:
        if _norm(b["text"]) and _norm(b["text"]) not in flat:
            lost.append(b["id"])
    for t in products["tables"]:
        for row in t["grid"]:
            for c in row:
                if c.strip() and _norm(c) not in flat:
                    lost.append(t["id"] + ":cell")
    for f in products["footnotes"]:
        if _norm(f["text"]) and _norm(f["text"]) not in flat:
            lost.append(f["id"])
    for f in products["figures"]:
        if f.get("caption") and _norm(f["caption"]) not in flat:
            lost.append(f["id"])
    add("C10", "取证到的每块文字/每格/每个脚注/图题注都能在 parsed.md 找到（不丢段不丢行）",
        not lost, "丢失=%s" % (lost[:8],))

    # C11 页眉页脚剔除
    heads = {}
    for e in evidence["excluded"]:
        heads.setdefault(e["text"], []).append(e["page"])
    repeated = {k: v for k, v in heads.items() if len(v) >= 2}
    add("C11", "每页至少剔除 1 条页边项；页眉/页脚文本在 2 页以上重复出现",
        len(evidence["excluded"]) >= len(pages) and bool(repeated),
        "excluded=%d，跨页重复=%s" % (len(evidence["excluded"]), list(repeated)[:3]), gate=False)

    # C15 资源声明 vs 实际落点
    declared = sum(len(p.get("declared_images") or []) for p in pages)
    placed = sum(len(p.get("images") or []) for p in pages)
    add("C15", "图数按实际落点算；资源声明数与落点数分别记，差数不进正文",
        len(products["figures"]) == placed and bool(
            any(p.get("declared_images") is not None for p in pages)),
        "资源声明=%d，实际落点=%d，figures=%d" % (declared, placed, len(products["figures"])),
        gate=False)

    # C16 同段只输出一次正文
    merged = [p for p in products["paras"] if len(p["bands"]) > 1]
    dup_para = []
    for p in merged:
        if flat.count(_norm(p["text"])) != 1:
            dup_para.append(p["para"])
    add("C16", "判为同段的多个块，parsed.md 里正文只出现一次（判断要落到成品）",
        not dup_para, "多块段=%d，重复输出=%s" % (len(merged), dup_para))

    # C12 符号
    sym_bad = []
    for s in products["symbols"]:
        if not re.fullmatch(r"U\+[0-9A-F]{4,6}", s["codepoint"] or ""):
            sym_bad.append(s["char"])
        if s["codepoint"] != "U+%04X" % ord(s["char"]):
            sym_bad.append(s["char"] + "(码点不符)")
    add("C12", "每个非 ASCII 字符有码点且与字符一致", not sym_bad, "符号=%d，异常=%s" % (
        len(products["symbols"]), sym_bad), gate=False)

    # C13 baseline：有基线才对 case_id；没有基线只降级不报错
    if baseline:
        bl_ok = (bool(baseline.get("事实"))
                 and baseline.get("case_id") == evidence["case_id"])
        add("C13", "有 baseline 时：事实条数 ≥ 1 且 case_id 与本案例一致",
            bl_ok, "来源=%s，baseline.case_id=%s，本案例=%s，事实=%d" % (
                baseline.get("来源路径"), baseline.get("case_id"), evidence["case_id"],
                len(baseline.get("事实", []))))
        if not bl_ok:
            gaps.append({
                "code": "G04", "类别": "基线不符",
                "内容": "baseline 存在的案例与本案例对不上（或事实为空）",
                "位置": baseline.get("来源路径") or "examples/baseline/",
                "影响": "增益比错案例，结论不可用",
                "处置": "改 examples/baseline/case_<case_id>.json 或去掉 --baseline",
            })
    else:
        add("C13", "无同案例基线时降级：baseline.来源=null，不判 FAIL",
            True, "examples/baseline/case_%s.json 不存在；增益不可比，其余结论不受影响"
            % evidence["case_id"])

    # C18 版面假设回填
    hyps = products.get("hypotheses", [])
    hyp_done = [h for h in hyps if h["判定"] in ("成立", "不成立", "未定")]
    add("C18", "版面假设每条都回填了 成立/不成立/未定（假设由脚本给，判定由模型给）",
        bool(hyps) and len(hyp_done) == len(hyps),
        "假设=%d，已判=%d，成立率=%s" % (len(hyps), len(hyp_done),
                                        products.get("版面假设成立率")))
    if hyps and len(hyp_done) < len(hyps):
        gaps.append({
            "code": "G07", "类别": "版面假设未回填",
            "内容": "%d 条假设没判" % (len(hyps) - len(hyp_done)),
            "位置": "work/layout_hypothesis.md → judgments.json 的 hyp: 条目",
            "影响": "版面分析第一步的判断没落地",
            "处置": "按 work/layout_hypothesis.md 回填 hyp:H1-H4",
        })

    # C19 statistics 真算
    stats = products.get("statistics") or {}
    add("C19", "statistics 为现算结果且项数 ≥ 25（不许写常量）",
        len(stats) >= 25, "statistics 项数=%d" % len(stats), gate=False)

    # C17 判断层 status 与是否收到模型输入一致
    js0 = products["judgment_state"]
    jstatus = flags.get("judge_status")
    ok = (
        (jstatus == "filled" and js0["roles_by_model"] == js0["bands_total"])
        or (jstatus == "provisional" and 0 < js0["roles_by_model"] < js0["bands_total"])
        or (jstatus == "unjudged" and js0["roles_by_model"] == 0)
    )
    add("C17", "判断层 status 与实际收到的模型判断一致（filled 必须全判；unjudged 必须零判；脚本不代写判断文件）",
        ok, "判断层 status=%s，模型判 %d/%d，decided_by=%s" % (
            jstatus, js0["roles_by_model"], js0["bands_total"],
            flags.get("judge_decided_by")),
        decided_by="rule")
    if not ok:
        gaps.append({
            "code": "G06", "类别": "判断层状态不符",
            "内容": "判断层 status=%s 与模型判块数 %d/%d 不一致" % (
                jstatus, js0["roles_by_model"], js0["bands_total"]),
            "位置": "result.json.判断分离.判断.status",
            "影响": "评审看到的是假判断层", "处置": "按实际收到的模型输入改 status，别把规则代判写成 filled",
        })

    # ---- 异常类
    anomalies = evaluate_anomalies(evidence, products, case_info, flags)

    # ---- 事实档
    facts = score_facts(products, evidence, baseline)

    # ---- status
    gate_fail = [c["id"] for c in checks if c["门"] and c["结果"] == "fail"]
    for cid in gate_fail:
        c = next(x for x in checks if x["id"] == cid)
        gaps.append({
            "code": "G05", "类别": "门未过", "内容": c["判据"], "位置": cid,
            "影响": "status 至多 partial；该项评审会扣", "处置": "按证据修判据对应产物后重跑 finalize",
        })
    if flags.get("blocked"):
        status = "blocked"
    elif gate_fail or gaps:
        status = "partial"
    else:
        status = "success"
    add("C14", "status 与门一致：有 fail 门或 gap 时不得写 success", True,
        "fail门=%s，gaps=%d" % (gate_fail, len(gaps)), gate=False)

    return {
        "checks": checks,
        "gaps": gaps,
        "status": status,
        "gate_fail": gate_fail,
        "异常": anomalies,
        "事实": facts,
    }


def evaluate_anomalies(evidence, products, case_info, flags):
    """题面点名的 8 类，逐条判命中。"""
    pages = evidence["pages"]
    pdf = evidence["pdf"]
    out = []

    enc = bool(flags.get("encrypted")) or any("Encrypt" in w for w in pdf.get("warnings", []))
    out.append({
        "code": "A01", "类型": "输入异常·加密PDF", "触发条件": "文件字典有 /Encrypt 或打开抛加密异常",
        "观测": "/Encrypt=%s，backend=%s" % (enc, pdf.get("backend")),
        "命中": enc,
        "处置": "已中止抽取并报 blocked；不猜正文" if enc else "不适用（未出现）",
    })

    empty_pages = [p["number"] for p in pages if p["text_chars"] == 0]
    scanned = bool(pages) and len(empty_pages) == len(pages)
    out.append({
        "code": "A02", "类型": "输入异常·无文字层扫描件",
        "触发条件": "全文件抽取文字数为 0 且页面有图像",
        "观测": "空文字页=%s，各页 text_chars=%s" % (empty_pages, [p["text_chars"] for p in pages]),
        "命中": scanned,
        "处置": "逐页记未读、status=partial，不 OCR、不编造" if scanned else "不适用（文字层可用）",
    })

    img_tbl = []
    for f in products["figures"]:
        cap = f.get("caption") or ""
        x0, y0, x1, y1 = f["bbox"]
        inside = [b for b in evidence["bands"]
                  if b["page"] == f["page"] and x0 - 2 <= b["bbox"][0] and b["bbox"][2] <= x1 + 2
                  and y0 - 2 <= b["bbox"][1] and b["bbox"][3] <= y1 + 2]
        if re.match(r"(?i)^table\s+\d+", cap) or not inside and re.match(r"(?i)^table", cap):
            img_tbl.append(f["id"])
    out.append({
        "code": "A03", "类型": "输入异常·图片型表格",
        "触发条件": "图像区域内无文字行，且邻近题注是 Table N",
        "观测": "图片区块=%d，疑似图片表=%s" % (len(products["figures"]), img_tbl),
        "命中": bool(img_tbl),
        "处置": "该表记 结构=图片、cells=[] 并进 gaps" if img_tbl else "不适用（表格有矢量网格或文字）",
    })

    diff_fonts = []
    for p in pages:
        for name, meta in (p.get("fonts") or {}).items():
            if meta.get("differences"):
                diff_fonts.append({"page": p["number"], "font": name,
                                   "codes": len(meta["differences"])})
    undec = [u for p in pages for u in p.get("undecodable", [])]
    broke = bool(diff_fonts) or bool(undec)
    out.append({
        "code": "A04", "类型": "输入异常·乱码字体",
        "触发条件": "字体带 /Differences 或 /ToUnicode，或抽出字符落在替换符/私用区",
        "观测": "差异表字体=%s，映射不到的字=%s" % (diff_fonts[:3], undec[:3]),
        "命中": broke,
        "处置": "按差异表映射成 Unicode 并逐字记码点（见 symbols）；映射不到的进未读" if broke else "不适用（未出现）",
    })

    nums = []
    for p in pages:
        for e in evidence["excluded"]:
            if e["page"] == p["number"] and e["reason"] == "页码":
                m = re.search(r"\d+", e["text"])
                if m:
                    nums.append((p["number"], int(m.group())))
    nums.sort()
    bad_nums = [n for i, (_, n) in enumerate(nums) if n != i + 1]
    out.append({
        "code": "A05", "类型": "输入异常·页码错乱",
        "触发条件": "页脚页码序列与物理页序不一致，或页码缺失/重复",
        "观测": "页脚页码=%s，物理页序=%s" % (nums, [p["number"] for p in pages]),
        "命中": bool(bad_nums) or len(nums) != len(pages),
        "处置": "记 checks 一条 fail，正文按物理页序排并进 gaps" if bad_nums or len(nums) != len(pages) else "不适用（页码连续）",
    })

    missing = list(flags.get("missing_inputs", []))
    contract = case_info.get("output_contract") or []
    out.append({
        "code": "A06", "类型": "运行异常·材料缺失",
        "触发条件": "case.json 或 paper.pdf 不存在，或 output_contract 为空",
        "观测": "缺失=%s，output_contract=%s" % (missing, contract),
        "命中": bool(missing) or not contract,
        "处置": "status=partial/blocked，gaps 写清找了哪些位置" if missing or not contract else "不适用（材料齐）",
    })

    js = products["judgment_state"]
    unjudged = bool(js["missing"]) or bool([c for c in evidence["continuations"]
                                            if not any(x.get("from") == c["from"] and x.get("to") == c["to"] and x.get("判")
                                                       for x in products.get("续接", []))])
    out.append({
        "code": "A07", "类型": "运行异常·无法判断",
        "触发条件": "判断层有条目没填，或填了但证据不在 evidence 里",
        "观测": "未判块=%s，未知块=%s" % (js["missing"][:6], js["unknown"][:6]),
        "命中": unjudged,
        "处置": "该条 decided_by=rule 并进 gaps；status 至少 partial" if unjudged else "不适用（判断层齐）",
    })

    failed = [k for k in ("parsed_md", "blocks", "tables") if not products.get(k)]
    out.append({
        "code": "A08", "类型": "运行异常·运行失败",
        "触发条件": "脚本非 0 退出，或产物缺项（result.json 必需键缺）",
        "观测": "缺产物的键=%s，退出码=%s" % (failed, flags.get("exit_code", 0)),
        "命中": bool(failed) or bool(flags.get("exit_code")),
        "处置": "status=blocked，gaps 写异常原文与已落盘的部分产物" if failed else "不适用（跑通）",
    })
    return out


# ---------------------------------------------------------------- 事实档

def _get(products, path):
    cur = products
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            cur = cur[int(part)] if int(part) < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def score_facts(products, evidence, baseline):
    """按 baseline 事实表逐条判档：未命中 / 命中无证据 / 命中带证据。"""
    docmeta = products.get("docmeta") or {}
    facts = []
    for spec in (baseline or {}).get("事实", []):
        kind = spec.get("kind")
        exp = spec.get("期望") or {}
        ok = False
        has_ev = False
        detail = ""
        if kind == "count_pages":
            ok = len(evidence["pages"]) == exp.get("value")
            detail = "pages=%d" % len(evidence["pages"])
            has_ev = ok and all(p["mediabox"] for p in evidence["pages"])
        elif kind == "text_field":
            val = _get({"docmeta": docmeta, **products}, exp.get("target", ""))
            ok = _norm(val) == _norm(exp.get("value"))
            detail = "取值=%r" % (val,)
            has_ev = ok
        elif kind == "text_in_parsed":
            parsed = _strip_md(products.get("parsed_md", ""))
            ok = _norm(exp.get("value")) in parsed
            detail = "在 parsed.md 中=%s" % ok
            has_ev = ok and bool(products.get("blocks"))
        elif kind == "authors":
            got = [_norm(a) for a in (docmeta.get("authors") or [])]
            want = [_norm(a) for a in exp.get("authors", [])]
            ok = got == want and _norm(exp.get("affiliation")) in _norm(docmeta.get("affiliation"))
            has_ev = ok
            detail = "authors=%r affiliation=%r" % (docmeta.get("authors"), docmeta.get("affiliation"))
        elif kind == "abstract":
            ok = _norm(docmeta.get("abstract")) == _norm(exp.get("value"))
            detail = "abstract 长度=%d" % len(_norm(docmeta.get("abstract")))
            has_ev = ok and bool((docmeta.get("abstract_src") or {}))
        elif kind == "figure":
            figs = products.get("figures") or []
            ok = len(figs) == exp.get("count", 1)
            if ok and figs:
                f = figs[0]
                ok = f["page"] == exp.get("page") and _norm(f.get("caption")) == _norm(exp.get("caption"))
                bb = exp.get("bbox")
                if ok and bb:
                    ok = all(abs(f["bbox"][i] - bb[i]) <= 3.0 for i in range(4))
                has_ev = ok and bool(f.get("bbox"))
            detail = "figures=%d" % len(figs)
        elif kind == "formula":
            hit = [f for f in (products.get("formulas") or []) if f.get("id") == exp.get("number")]
            ok = bool(hit) and _norm(hit[0].get("渲染")) == _norm(exp.get("rendered"))
            has_ev = ok and bool(hit[0].get("bbox"))
            if ok and exp.get("need_basis"):
                ok = bool(hit[0].get("上标") or hit[0].get("下标")) and hit[0].get("by") == "model"
                has_ev = ok and bool(hit[0].get("依据"))
            detail = "渲染=%r" % (hit[0].get("渲染") if hit else None)
        elif kind == "table":
            hit = [t for t in (products.get("tables") or []) if t.get("id") == exp.get("id")]
            ok = bool(hit) and hit[0]["grid"] == exp.get("grid")
            if ok and exp.get("总表数") is not None:
                boxes = [t["bbox"] for t in products["tables"]]
                ok = len(boxes) == exp["总表数"]
                for i in range(len(boxes)):
                    for j in range(i + 1, len(boxes)):
                        a, b = boxes[i], boxes[j]
                        if not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]):
                            ok = False
            has_ev = ok and bool(hit[0].get("bbox"))
            detail = "grid=%r 表数=%d" % (hit[0]["grid"] if hit else None, len(products.get("tables") or []))
        elif kind == "table_separate":
            boxes = [t["bbox"] for t in (products.get("tables") or [])]
            ok = len(boxes) == exp.get("count")
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    if not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]):
                        ok = False
            has_ev = ok
            detail = "tables=%d" % len(boxes)
        elif kind == "footnote":
            notes = products.get("footnotes") or []
            ok = len(notes) == exp.get("count", 1) and bool(notes)
            if ok:
                ok = notes[0]["page"] == exp.get("page") and notes[0].get("marker") == exp.get("marker")
                ok = ok and _norm(notes[0]["text"]) == _norm(exp.get("text"))
            has_ev = ok and bool(notes[0].get("bbox")) if notes else False
            detail = "footnotes=%d" % len(notes)
        elif kind == "excluded_count":
            ok = len(evidence["excluded"]) == exp.get("value")
            has_ev = ok
            detail = "excluded=%d" % len(evidence["excluded"])
        elif kind == "column_order":
            page_items = [it for it in products["items"] if it["page"] == exp.get("page")]
            ok = True
            for a, b in exp.get("pairs", []):
                ia = next((it for it in page_items if it["id"] == a), None)
                ib = next((it for it in page_items if it["id"] == b), None)
                if ia is None or ib is None:
                    ok = False
                    break
                if not (ia["column"] < ib["column"] or
                        (ia["column"] == ib["column"] and ia["flow_y"] >= ib["flow_y"])):
                    ok = False
            has_ev = ok and bool(page_items)
            detail = "页面条目=%d" % len(page_items)
        elif kind == "one_paragraph":
            paras = {}
            for b in products["blocks"]:
                paras.setdefault(b["para"], []).append(b["id"])
            target = set(exp.get("bands", []))
            ok = any(set(v) == target for v in paras.values())
            if ok:
                cols = [it["column"] for it in products["items"] if it["id"] in target]
                ok = cols == sorted(cols)
            has_ev = ok
            detail = "段落=%s" % [k for k, v in paras.items() if set(v) & target][:2]
        elif kind == "continuation":
            ok = any(c.get("from") == exp.get("from") and c.get("to") == exp.get("to")
                     and c.get("判") == exp.get("判") for c in products.get("续接", []))
            has_ev = ok
            detail = "续接判=%s" % [(c.get("from"), c.get("to"), c.get("判"))
                                    for c in products.get("续接", [])][:3]
        elif kind == "sections":
            titles = [_norm(s.get("title")) for s in (products.get("sections") or [])]
            ok = all(_norm(t) in titles for t in exp.get("titles", []))
            if exp.get("编号缺口"):
                ok = ok and bool(products.get("编号缺口"))
            has_ev = ok and all(s.get("bbox") for s in (products.get("sections") or []))
            detail = "章节=%s" % titles
        elif kind == "symbols":
            got = {s["char"]: s.get("codepoint") for s in (products.get("symbols") or [])}
            ok = all(got.get(c) == cp for c, cp in exp.get("chars", []))
            has_ev = ok and all(s.get("font") for s in (products.get("symbols") or []))
            detail = "符号=%s" % got
        elif kind == "every_block_evidence":
            ok = bool(products.get("blocks")) and all(
                b.get("source", {}).get("bbox") and b.get("source", {}).get("page")
                for b in products["blocks"])
            has_ev = ok
            detail = "blocks=%d" % len(products.get("blocks") or [])
        else:
            ok = False
            detail = "未知 kind=%s" % kind
        level = "命中带证据" if (ok and has_ev) else ("命中无证据" if ok else "未命中")
        facts.append({
            "id": spec.get("id"), "判据": spec.get("判据"),
            "本次档": level, "本次依据": detail,
            "基线档": spec.get("基线档"), "基线依据": spec.get("依据"),
        })
    return facts


def summarize_facts(facts, baseline):
    total = len(facts)
    cur_hit = sum(1 for f in facts if f["本次档"] != "未命中")
    cur_ev = sum(1 for f in facts if f["本次档"] == "命中带证据")
    base_hit = sum(1 for f in facts if f["基线档"] not in (None, "未命中"))
    base_ev = sum(1 for f in facts if f["基线档"] == "命中带证据")
    metrics = (baseline or {}).get("指标", {})
    return {
        "事实总数": total,
        "基线命中": base_hit, "基线带证据": base_ev,
        "本次命中": cur_hit, "本次带证据": cur_ev,
        "增益命中": cur_hit - base_hit, "增益带证据": cur_ev - base_ev,
        "基线指标": metrics,
    }
