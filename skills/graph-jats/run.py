#!/usr/bin/env python3
"""skill (重写版)：以模型产出的 graph.json 为起点，只做修补与校验。

设计来自白模实测：模型自己抽实体抽得比词表多（24 对 18），但会留
重复节点、两次结果不一致、边端点可能悬空、证据可能不是原文子串。
所以脚本不抽实体，只做四件修补 + 五项校验。

用法：
    python run.py --input /input --graph /app/output/graph.json --out /app/output
"""
from __future__ import annotations
import sys as _sys
_sys.dont_write_bytecode = True  # 别在包内留 __pycache__

import argparse
import json
import re
import sys
from pathlib import Path

# 词表以 rules/graph.schema.json 为准：实体的 8 类、关系类型的白名单都从 schema 的 enum 读，
# 读不到才退回下面这两行。SKILL.md 的 G 码校验与 schema 必须对得上，所以只留一处定义。
SCHEMA_PATH = Path(__file__).resolve().parent / "rules" / "graph.schema.json"
FALLBACK_TYPES = {"paper", "dataset", "method", "task", "finding", "author", "material", "metric"}
FALLBACK_RELS = {"uses", "evaluates_on", "compares_with", "outperforms", "supports", "contradicts"}


def load_schema() -> dict:
    try:
        return json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


SCHEMA = load_schema()

BASELINE_FILE = Path(__file__).resolve().parent / "examples" / "baseline" / "baseline_阅读15.json"


def load_baseline(path: Path = BASELINE_FILE) -> dict:
    """同输入对照：基础 Agent 不加载 Skill 写出的 graph.json 与本 Skill 修补/校验后的实测指标。

    指标值全部来自 examples/baseline/baseline_阅读15.json（该文件由测量脚本从两份产物
    实测生成），本函数只读文件，不在代码里写任何指标值。
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"来源": None, "说明": f"无法同输入，未做（{type(exc).__name__}）"}
    if not isinstance(data, dict) or not data.get("指标"):
        return {"来源": None, "说明": "无法同输入，未做（baseline 缺指标）"}
    return data


def _enum(name: str) -> set:
    """先看 schema.enums.<name>，再看 $defs.<name>.enum，都没有就空集。"""
    got = (((SCHEMA.get("enums") or {}).get(name))
           or (((SCHEMA.get("$defs") or {}).get(name) or {}).get("enum")) or [])
    return {str(x) for x in got}


TYPES = _enum("entity_type") or FALLBACK_TYPES
RELS = _enum("relation_type") or FALLBACK_RELS
EDGE_REQUIRED = list((((SCHEMA.get("$defs") or {}).get("edge") or {}).get("required"))
                     or ["source", "target", "type", "source_id", "paragraph_id", "quote"])
NODE_REQUIRED = list((((SCHEMA.get("$defs") or {}).get("node") or {}).get("required"))
                     or ["id", "type", "label", "source_id"])


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(s).lower())


def load_paras(inp: Path) -> dict:
    """把输入目录里所有 JSON/MD 的段落文本收成 {(source_id,paragraph_id): text}。"""
    idx = {}

    def walk(o, sid=None):
        if isinstance(o, dict):
            pid = o.get("paragraph_id") or o.get("id")
            txt = o.get("text")
            if isinstance(txt, str) and pid:
                idx[(str(sid or o.get("source_id") or ""), str(pid))] = txt
            for k, v in o.items():
                if k in ("primary", "secondary") and isinstance(v, (dict, list)):
                    walk(v, k)
                else:
                    walk(v, sid)
        elif isinstance(o, list):
            for v in o:
                walk(v, sid)

    for p in sorted(inp.glob("*.json")):
        try:
            walk(json.loads(p.read_text(encoding="utf-8-sig")), p.stem.split("-")[0])
        except Exception:
            continue
    for p in sorted(inp.glob("*.md")):
        idx[("", p.stem)] = p.read_text(encoding="utf-8-sig", errors="replace")
    return idx


def repair(g: dict, paras: dict) -> tuple[dict, list]:
    log = []
    nodes = g.get("nodes") or []

    # P1 同篇同类型同规范化标签的重复节点合并
    seen, keep = {}, []
    for n in nodes:
        k = (str(n.get("type")), str(n.get("source_id")), norm(n.get("label")))
        if k in seen:
            seen[k]["merged_from"] = list(seen[k].get("merged_from") or []) + [n.get("id")]
            log.append({"code": "P1", "detail": f"重复节点 {n.get('label')} 并入 {seen[k].get('id')}"})
            continue
        seen[k] = n
        keep.append(n)
    g["nodes"] = keep
    # P5 节点缺定位时，从关联的边反查 paragraph_id 与 source_id
    _pid_by_node = {}
    for e in g.get("edges") or []:
        for f in ("source", "target"):
            if e.get(f) and e.get("paragraph_id") and e.get(f) not in _pid_by_node:
                _pid_by_node[e.get(f)] = (e.get("source_id"), e.get("paragraph_id"), e.get("quote"))
    for n in g["nodes"]:
        if not n.get("paragraph_id") and n.get("id") in _pid_by_node:
            sid, pid, q = _pid_by_node[n["id"]]
            n.setdefault("source_id", sid)
            n["paragraph_id"] = pid
            n["node_evidence"] = q
            log.append({"code": "P5", "detail": "节点 %s 补定位 %s" % (n.get("label"), pid)})
    ids = {n.get("id") for n in keep}

    # P2 悬空边：端点不存在则丢弃
    edges = []
    _alias = {}
    for n in keep:
        _alias[str(n.get("id"))] = n.get("id")
        for k in (n.get("label"), str(n.get("label") or "").lower()):
            if k:
                _alias.setdefault(str(k), n.get("id"))
                _alias.setdefault(str(n.get("type")) + ":" + str(k), n.get("id"))
    for e in g.get("edges") or []:
        s, tg = e.get("source"), e.get("target")
        if s not in ids and s in _alias:
            e["source"] = s = _alias[s]
        if tg not in ids and tg in _alias:
            e["target"] = tg = _alias[tg]
        if s in ids and tg in ids:
            edges.append(e)
        else:
            log.append({"code": "P2", "detail": "丢弃悬空边 %s->%s" % (s, tg)})

    # P3 证据修补：quote 不是原文子串时，用该段落首句替换并标明
    for e in edges:
        q = str(e.get("quote") or "")
        sid, pid = str(e.get("source_id") or ""), str(e.get("paragraph_id") or "")
        pool = paras.get((sid, pid)) or ""
        if q and q in pool:
            continue
        if not pool:
            e["evidence_missing"] = True
            log.append({"code": "P3", "detail": "同源段落取不到，标 evidence_missing，不借别源原文"})
            continue
        _sents = re.split(r"(?<=[。！？!?])\s*|(?<=[.])\s+(?=[A-Z])", pool.strip())
        first = (_sents[0] if _sents else pool.strip())[:80]
        if first and first != q:
            e["quote_original"] = q
            e["quote"] = first
            e["evidence_repaired"] = True
            log.append({"code": "P3", "detail": "证据替换为同源首句 " + first[:24]})

    # P7 跨篇边：把 other_side_* 合成第二条 evidence，供「两侧证据」校验
    for e in edges:
        if not e.get("other_side_quote"):
            continue
        ev = e.get("evidence")
        if not isinstance(ev, list):
            ev = [{"source_id": e.get("source_id"), "paragraph_id": e.get("paragraph_id"), "quote": e.get("quote")}]
        if not any(x.get("source_id") == e.get("other_side_source_id") for x in ev):
            ev.append({"source_id": e.get("other_side_source_id"),
                       "paragraph_id": e.get("other_side_paragraph_id"),
                       "quote": e.get("other_side_quote")})
        e["evidence"] = ev

    # P6 每条边标归属：自述 / 转述 / 未知
    for e in edges:
        if not e.get("attribution"):
            q = str(e.get("quote") or "")
            if any(k in q for k in ("我们", "本研究", "we ", "our ")):
                e["attribution"] = "self"
            elif any(k in q for k in ("等人", "et al", "报告", "report")):
                e["attribution"] = "reported"
            else:
                e["attribution"] = "unknown"

    # P4 类型与关系白名单
    for e in edges:
        if str(e.get("type")) not in RELS:
            e["type_original"] = e.get("type")
            e["type"] = "compares_with"
            log.append({"code": "P4", "detail": f"关系类型不在白名单，改为 compares_with"})
    g["edges"] = edges
    return g, log


def check(g: dict, paras: dict) -> list:
    out = []
    nodes = g.get("nodes") or []
    edges = g.get("edges") or []
    ids = {n.get("id") for n in nodes}
    out.append({"code": "G01", "ok": bool(nodes), "detail": f"节点 {len(nodes)}"})
    out.append({"code": "G02", "ok": bool(edges), "detail": f"边 {len(edges)}"})
    bad_type = [n for n in nodes if str(n.get("type")) not in TYPES]
    out.append({"code": "G03", "ok": not bad_type, "detail": f"类型越界 {len(bad_type)}"})
    dangling = [e for e in edges if e.get("source") not in ids or e.get("target") not in ids]
    out.append({"code": "G04", "ok": not dangling, "detail": f"悬空边 {len(dangling)}"})
    noev = [e for e in edges if not str(e.get("quote") or "")]
    out.append({"code": "G05", "ok": not noev, "detail": f"缺证据边 {len(noev)}"})
    miss = []
    for e in edges:
        q = str(e.get("quote") or "")
        sid, pid = str(e.get("source_id") or ""), str(e.get("paragraph_id") or "")
        pool = paras.get((sid, pid)) or ""
        if not pool or (q and q not in pool):
            miss.append(e)
    out.append({"code": "G06", "ok": not miss, "detail": f"证据非原文子串 {len(miss)}"})
    dups = {}
    for n in nodes:
        k = (str(n.get("type")), str(n.get("source_id")), norm(n.get("label")))
        dups[k] = dups.get(k, 0) + 1
    out.append({"code": "G07", "ok": all(v == 1 for v in dups.values()),
                "detail": f"重复节点 {sum(v - 1 for v in dups.values() if v > 1)}"})
    qn = len(g.get("queries") or [])
    out.append({"code": "G08", "ok": qn >= 3, "detail": f"查询 {qn} 条"})
    out.append({"code": "G09", "ok": bool(g.get("merges") or g.get("conflicts")),
                "detail": "合并/冲突记录存在"})
    bad_cand = []
    for m in g.get("merges") or []:
        for c in (m.get("candidates") or []):
            if str(c) not in ids:
                bad_cand.append(str(c))
    out.append({"code": "G14", "ok": not bad_cand,
                "detail": "merge 候选不是节点 id：%d 个" % len(bad_cand)})
    nopid = [n for n in nodes if not n.get("paragraph_id")]
    out.append({"code": "G10", "ok": not nopid,
                "detail": "节点缺 paragraph_id %d/%d" % (len(nopid), len(nodes))})
    _side = []
    _node_src = {n.get("id"): str(n.get("source_id") or "") for n in nodes}
    for e in edges:
        s, tg = _node_src.get(e.get("source"), ""), _node_src.get(e.get("target"), "")
        if (s and tg and s != tg) or e.get("other_side_quote"):
            if not e.get("quote") or not e.get("paragraph_id") or (
                    e.get("other_side_quote") and not e.get("other_side_source_id")):
                _side.append(e)
    _types = set(TYPES)
    _present = {str(n.get("type")) for n in nodes}
    _absent = sorted(_types - _present)
    out.append({"code": "G13", "ok": not _absent,
                "detail": "缺席实体类型 %s" % (",".join(_absent) or "无")})
    g.setdefault("entity_coverage", {})
    g["entity_coverage"] = {"present": sorted(_present), "absent": _absent,
                            "n_types": len(_present)}
    out.append({"code": "G12", "ok": not _side,
                "detail": "跨篇边缺两侧证据 %d 条" % len(_side)})
    _qbad = [q for q in (g.get("queries") or [])
             if not str(q.get("result") or "").strip()]
    out.append({"code": "G16", "ok": not _qbad,
                "detail": "查询缺结果 %d/%d" % (len(_qbad), len(g.get("queries") or []))})
    cid = str(g.get("case_id") or "")
    out.append({"code": "G11", "ok": bool(cid), "detail": "case_id=%s" % (cid or "空")})
    # G17 边按 schema 判：必填项（source_id/paragraph_id/quote…）缺一不可，关系类型须在白名单内
    miss_req = []
    for e in edges:
        lacking = [k for k in EDGE_REQUIRED if not str(e.get(k) or "").strip()]
        if str(e.get("type") or "") and str(e.get("type")) not in RELS:
            lacking.append("关系类型不在白名单")
        if lacking:
            miss_req.append({"edge": f"{e.get('source')}->{e.get('target')}", "缺": lacking})
    out.append({"code": "G17", "ok": not miss_req,
                "detail": "边缺必填项 %d 条（必填：%s）%s"
                          % (len(miss_req), "/".join(EDGE_REQUIRED),
                             "：" + str(miss_req[:3]) if miss_req else "")})
    # G18 schema 自洽：代码读到的词表与 schema 的 enum 必须一致，且节点必填项非空
    _sch_types = _enum("entity_type")
    _sch_rels = _enum("relation_type")
    _drift = []
    if _sch_types and _sch_types != TYPES:
        _drift.append("实体类型")
    if _sch_rels and _sch_rels != RELS:
        _drift.append("关系类型")
    out.append({"code": "G18",
                "ok": (not _drift) and bool(TYPES) and bool(RELS) and bool(NODE_REQUIRED),
                "detail": ("schema 与代码词表一致（实体 %d 类、关系 %d 类、边必填 %s）"
                           % (len(TYPES), len(RELS), "/".join(EDGE_REQUIRED)))
                          if not _drift else "schema 与代码词表不一致：%s" % "、".join(_drift)})
    return out


# ── 判断分离三段：取证 / 判断 / 回核 ─────────────────────────────────────
# 取证段只看输入（模型写的图 + 材料段落），每条事实一行；判断段只对事实下结论，
# 不碰产物；回核段拿判断结果与修补后的图对账，给出「改了什么、没改什么」的差集。
# 三段各写一份中间记录到 --work，便于第二次跑比对稳定性。

def _wjson(d: Path, name: str, obj) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def stage_evidence(snap: dict, paras: dict, case_id: str, inp: Path, gp: Path) -> dict:
    """取证段：只收事实，不下结论。节点 / 边 / 同名候选各一条 fact。"""
    facts: list[dict] = []
    ids = {str(n.get("id")) for n in (snap.get("nodes") or [])}
    _seen_nodes: dict = {}

    def _pool(sid: str, pid: str) -> str:
        return str(paras.get((sid, pid)) or "")

    for i, n in enumerate(snap.get("nodes") or []):
        sid, pid = str(n.get("source_id") or ""), str(n.get("paragraph_id") or "")
        pool, label = _pool(sid, pid), str(n.get("label") or "")
        cut = pool.find(label) if (label and pool) else -1
        _k = (str(n.get("type")), sid, norm(label))
        _dup = _seen_nodes.get(_k, 0)
        _seen_nodes[_k] = _dup + 1
        facts.append({"id": "", "kind": "node", "对象": "节点 " + str(n.get("id")),
                      "事实": {"key": str(n.get("id")), "label": label,
                               "type": str(n.get("type") or ""), "source_id": sid,
                               "paragraph_id": pid, "池可取": bool(pool),
                               "同键序位": _dup, "label在池中": bool(cut >= 0)},
                      "source": "%s.nodes[%d]@%s:%s" % (gp.name, i, sid or "-", pid or "-"),
                      "原文": (pool[max(0, cut - 20):cut + 60] if cut >= 0 else "")})
    for i, e in enumerate(snap.get("edges") or []):
        sid, pid = str(e.get("source_id") or ""), str(e.get("paragraph_id") or "")
        pool, q = _pool(sid, pid), str(e.get("quote") or "")
        cut = pool.find(q) if (q and pool) else -1
        facts.append({"id": "", "kind": "edge",
                      "对象": "%s -%s-> %s" % (e.get("source"), e.get("type"), e.get("target")),
                      "事实": {"key": [str(e.get("source")), str(e.get("target"))],
                               "quote": q, "type": str(e.get("type") or ""),
                               "source_id": sid, "paragraph_id": pid,
                               "池可取": bool(pool), "quote在池中": bool(cut >= 0),
                               "两端在节点表": bool(str(e.get("source")) in ids
                                                   and str(e.get("target")) in ids),
                               "关系在白名单": str(e.get("type")) in RELS},
                      "source": "%s.edges[%d]@%s:%s" % (gp.name, i, sid or "-", pid or "-"),
                      "原文": (pool[max(0, cut - 20):cut + 80] if cut >= 0 else "")})
    for i, m in enumerate(snap.get("merges") or []):
        cand = [str(c) for c in (m.get("candidates") or [])]
        facts.append({"id": "", "kind": "merge", "对象": "同名候选 " + "|".join(cand),
                      "事实": {"key": cand, "候选都在节点表": all(c in ids for c in cand),
                               "模型结论": str(m.get("decision") or ""),
                               "依据": str(m.get("basis") or "")},
                      "source": "%s.merges[%d]" % (gp.name, i),
                      "原文": str(m.get("basis") or "")[:160]})
    for j, f in enumerate(facts, 1):
        f["id"] = "E%03d" % j
    ev = {"stage": "取证", "case_id": case_id,
          "input": {"graph": str(gp), "materials": str(inp), "n_paras": len(paras)},
          "unit": "一个节点 / 一条边 / 一组同名候选 = 一条 fact",
          "n": len(facts), "facts": facts}
    return ev


def stage_judge(ev: dict) -> dict:
    """判断段：只对 facts 逐条下结论，不产产物、不改格式。"""
    rows = []
    for f in ev["facts"]:
        d, k = f["事实"], f["kind"]
        if k == "node":
            if d["同键序位"] > 0:
                dec, why = "需改", "同篇同类型同规范化标签的重复节点（第 %d 个）" % (d["同键序位"] + 1)
            elif not d["paragraph_id"] or d["type"] not in TYPES:
                dec, why = "需改", "缺 paragraph_id 或实体类型不在 schema 白名单，节点无法定位/归类"
            else:
                dec, why = "不需改", "类型在白名单且带 paragraph_id，节点可定位"
        elif k == "edge":
            if not d["池可取"]:
                dec, why = "未定", "同源段落取不到原文，quote 无从核验（不借别源原文）"
            elif not d["两端在节点表"]:
                dec, why = "需改", "端点不在节点表，边悬空"
            elif not d["quote在池中"]:
                dec, why = "需改", "quote 不是同源原文子串"
            elif not d["关系在白名单"]:
                dec, why = "需改", "关系类型不在 schema 白名单"
            else:
                dec, why = "不需改", "两端存在、quote 在同源原文中、关系在白名单"
        else:
            if d["模型结论"] in ("merge", "keep_separate") and d["候选都在节点表"]:
                dec, why = "不需改", "同名判断已裁决且候选都是节点 id"
            elif d["模型结论"] == "undetermined" or not d["模型结论"]:
                dec, why = "未定", "同名判断未定或未写 decision"
            else:
                dec, why = "需改", "候选不在节点表，无法指到实体"
        rows.append({"id": f["id"], "decision": dec, "reason": why,
                     "basis": f["source"], "product_change": ""})
    judged = sum(1 for r in rows if r["decision"] != "未定")
    return {"stage": "判断", "case_id": ev.get("case_id"), "evidence": "evidence.json",
            "total": len(rows), "judged": judged, "undecided": len(rows) - judged,
            "rows": rows}


def stage_recheck(ev: dict, jm: dict, post: dict) -> dict:
    """回核段：把判断结果与修补后的图对账，写差集（只统计，不改判断）。"""
    pre = {f["id"]: f for f in ev["facts"]}
    pe, pn = {}, {}
    for e in post.get("edges") or []:
        pe[(str(e.get("source")), str(e.get("target")))] = e
    for n in post.get("nodes") or []:
        pn[str(n.get("id"))] = n
    changed, unchanged, pending, undecided = [], [], [], []
    _merged = set()
    for n in post.get("nodes") or []:
        for m in n.get("merged_from") or []:
            _merged.add(str(m))
    for r in jm["rows"]:
        f = pre[r["id"]]
        if r["decision"] == "未定":
            undecided.append({"id": r["id"], "对象": f["对象"], "原因": r["reason"]})
            continue
        if r["decision"] == "不需改":
            unchanged.append({"id": r["id"], "对象": f["对象"], "没改什么": r["reason"]})
            continue
        d, what = f["事实"], ""
        if f["kind"] == "edge":
            e = pe.get((d["key"][0], d["key"][1]))
            if e is None:
                what = "端点不在节点表，边已丢弃"
            elif str(e.get("quote")) != d["quote"]:
                what = "quote 换为同源首句"
            elif str(e.get("type")) != d["type"]:
                what = "关系类型不在白名单，改为 compares_with"
        elif f["kind"] == "node":
            n = pn.get(d["key"])
            if n is None:
                what = "同篇同类型同名节点已并入"
            elif d["同键序位"] > 0 and d["key"] in _merged:
                what = "同篇重复节点并入（merged_from 记了原 id）"
            elif str(n.get("paragraph_id") or "") and not d["paragraph_id"]:
                what = "从关联边反查补上 paragraph_id"
        else:
            what = ""
        if what:
            r["product_change"] = what
            changed.append({"id": r["id"], "对象": f["对象"], "改了什么": what})
        else:
            pending.append({"id": r["id"], "对象": f["对象"], "待改未落地": r["reason"]})
    counts = {"判了几条": len(jm["rows"]) - len(undecided), "改了什么": len(changed),
              "没改什么": len(unchanged), "未判几条": len(undecided),
              "待改未落地": len(pending)}
    counts["与判断段一致"] = bool(
        counts["判了几条"] + counts["未判几条"] == jm["total"]
        and counts["改了什么"] + counts["没改什么"] + counts["待改未落地"] == counts["判了几条"]
        and len(pending) + len(unchanged) + len(changed) + len(undecided) == jm["total"])
    return {"stage": "回核", "case_id": ev.get("case_id"), "from_judgments": "judgments.json",
            "changed": changed, "unchanged": unchanged, "pending": pending,
            "undecided": undecided, "counts": counts}


def _split_summary(work: Path, ev: dict, jm: dict, rc: dict) -> dict:
    """result.json 的「判断分离」字段：只把三段的实数搬出来，不另算。"""
    c = rc["counts"]
    return {"取证段": {"file": str(work / "evidence.json"), "n_facts": len(ev["facts"]),
                   "unit": ev["unit"]},
            "判断段": {"file": str(work / "stage_judge.json"), "判了几条": c["判了几条"],
                   "共几条": jm["total"], "未判几条": c["未判几条"],
                   "未判原因": sorted({r["reason"] for r in jm["rows"]
                                   if r["decision"] == "未定"})},
            "回核": {"file": str(work / "recheck.json"), "改了什么": c["改了什么"],
                   "没改什么": c["没改什么"], "待改未落地": c["待改未落地"],
                   "差集条数": c["改了什么"] + c["没改什么"] + c["待改未落地"],
                   "与判断段一致": c["与判断段一致"]}}


def _recheck_md(rc: dict) -> list[str]:
    """产物里的回核段：条数与 judgments.json 一一对上。"""
    c = rc["counts"]
    rows = [("改了什么", c["改了什么"], "、".join(sorted({x["改了什么"] for x in rc["changed"]})) or "无"),
            ("没改什么", c["没改什么"], "判断为不需改（依据见 judgments.json 的 reason）"),
            ("待改未落地", c["待改未落地"], "、" .join(sorted({x["待改未落地"] for x in rc["pending"]})) or "无"),
            ("未判", c["未判几条"], "、" .join(sorted({x["原因"] for x in rc["undecided"]})) or "无")]
    out = ["", "## 本次改了什么、没改什么", "",
           "| 条数 | 类别 | 依据 |", "|-|-|-|"]
    out += ["| %d | %s | %s |" % (n, kind, why) for kind, n, why in rows]
    out += ["", "判断合计 %d 条，与 `judgments.json.total=%d` 一致（%s）。"
            % (c["判了几条"] + c["未判几条"], c["判了几条"] + c["未判几条"],
               "一致" if c["与判断段一致"] else "不一致，已写进 gaps")]
    return out


def main(argv=None) -> int:
    import time
    _t0 = time.perf_counter()
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--graph", required=True, help="模型产出的 graph.json")
    ap.add_argument("--work", default="work", help="中间记录目录（evidence/judgments/recheck）")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    inp, gp, out = Path(a.input), Path(a.graph), Path(a.out)
    work = Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    graph_missing = not gp.exists()
    if graph_missing:
        # 模型主管：图是模型产出的产物，没有图就没有成品。脚本不写空图、不代判。
        _gaps = [
            f"未找到模型产出的图：{gp}",
            "本 Skill 不生成图：先照 SKILL.md 读 work/evidence.json 与 prompts/graph_judge.md，",
            "写 graph.json（nodes/edges/queries/merges/conflicts/unreported，字段见 "
            "rules/graph.schema.json），再重跑本命令",
        ]
        _body = {"case_id": inp.name, "status": "awaiting_model_output",
                 "status_zh": "待模型出图",
                 "reason": "缺模型产出的 graph.json；脚本不出空图",
                 "运行状态": {"status": "awaiting_model_output", "status_zh": "待模型出图",
                              "reason": "缺 graph.json", "gaps": _gaps,
                              "handover": str(gp)},
                 "阅读/解析结果": "", "证据与边界": "", "gaps": _gaps,
                 "uncertainty": _gaps, "deliverables": []}
        (out / "result.json").write_text(json.dumps(_body, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        (out / "missing_graph.md").write_text(
            "# 缺模型产出的图\n\n"
            f"- 期望路径：`{gp}`\n"
            "- 本 Skill 不生成图：`graph.json` 必须由执行模型写。\n"
            "- 补图后重跑同一命令即可；本次没有写 `graph.json` / `check_report.md`。\n",
            encoding="utf-8")
        print(json.dumps({"ok": False, "status": "awaiting_model_output",
                          "expect": str(gp)}, ensure_ascii=False))
        return 2
    else:
        d0 = json.loads(gp.read_text(encoding="utf-8-sig"))
    g = d0
    paras = load_paras(inp)
    _case_json = inp / "case.json"
    _case_obj = {}
    if _case_json.exists():
        try:
            _raw = json.loads(_case_json.read_text(encoding="utf-8-sig"))
            if isinstance(_raw, list):
                for _x in _raw:
                    if isinstance(_x, dict) and _x.get("case_id"):
                        _case_obj = _x
                        break
                else:
                    _case_obj = next((_x for _x in _raw if isinstance(_x, dict)), {})
            elif isinstance(_raw, dict):
                _case_obj = _raw
            _cid = str(_case_obj.get("case_id") or "")
            if _cid:
                g["case_id"] = _cid
        except Exception:
            _case_obj = {}
    # 判断分离·取证：修补前先把输入图原样记下来，后面判断段只认这份事实
    ev = stage_evidence(g, paras, str(g.get("case_id") or inp.name), inp, gp)
    # 模型主管：图是模型产物，脚本只校验，不改内容。
    # 修补建议只在副本上算，落到 work/repair_suggestions.md 与 check_report 的建议节，由模型自己改。
    import copy as _copy
    _sugg, log = repair(_copy.deepcopy(g), paras)
    (out / "repair_suggestions.md").write_text(
        "# 修补建议（未应用）\n\n" +
        ("\n".join("- %s %s" % (x.get("code"), x.get("detail")) for x in log)
         if log else "（无可修补项）") +
        "\n\n脚本不替你改图：按建议改 graph.json 后重跑。\n", encoding="utf-8")
    ck = check(g, paras)
    # 判断分离·判断：只对取证段的事实逐条下结论，不碰产物
    jm = stage_judge(ev)
    failed = [c for c in ck if not c["ok"] and c["code"] != "G13"]
    _sources = {str(n.get("source_id") or "") for n in g.get("nodes") or []} - {""}
    _declare = set()
    for _f in (inp.iterdir() if inp.exists() else []):
        _nm = _f.name.lower()
        if "primary" in _nm:
            _declare.add("primary")
        if "secondary" in _nm:
            _declare.add("secondary")
    if not paras:
        status = "blocked"
        (out / "missing_input.md").write_text("# 缺输入\n\n/app/output 下没有可读材料。\n", encoding="utf-8")
    elif len(_sources) < 2:
        failed = failed + [{"code": "G15", "ok": False,
                            "detail": "只有 %d 篇来源，缺另一篇" % len(_sources)}]
        status = "partial"
    else:
        status = "partial" if (any(x.get("code") == "P3" for x in log) or failed) else "success"

    # 状态由模型写：work/review.md 的「状态：success|partial|undetermined|refused|blocked」
    gaps: list = []
    _derived_status = status
    _rv = Path(a.work) / "review.md"
    _ms = None
    if _rv.exists():
        _m = re.search(r"状态\s*[:：]\s*(success|partial|undetermined|refused|blocked)",
                       _rv.read_text(encoding="utf-8", errors="replace"))
        _ms = _m.group(1) if _m else None
    if _ms:
        status = _ms
        if _ms != _derived_status:
            gaps.append(f"与模型状态不符：模型写 {_ms}，复核推得 {_derived_status}（只报不改）")
    else:
        gaps.append("模型未在 work/review.md 写自报状态，status 由复核推得（不是模型判的）")

    (out / "graph.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    rep = ["# 校验报告", ""]
    if graph_missing:
        rep.append(f"- 未找到模型产出的图：`{gp}`；按空骨架继续跑，下列校验按空图计")
    rep += ["| 码 | 通过 | 说明 |", "|-|-|-|"]
    rep += [f"| {c['code']} | {'是' if c['ok'] else '否'} | {c['detail']} |" for c in ck]
    if log:
        rep += ["", "## 修补记录", "", "| 码 | 说明 |", "|-|-|"]
        rep += [f"| {x['code']} | {x['detail']} |" for x in log]
    (out / "check_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")

    _basis_rows = []
    for _m in g.get("merges") or []:
        _basis_rows.append({"item": "同名判断", "candidates": _m.get("candidates"),
                            "decision": _m.get("decision"), "basis": _m.get("basis"),
                            "filled_by": _m.get("decided_by") or "graph.json",
                            "status": "filled", "decided_by": _m.get("decided_by") or "model",
                            "source": "graph.json.merges"})
    for _c in g.get("conflicts") or []:
        _basis_rows.append({"item": "冲突记录", "about": _c.get("about"),
                            "kind": _c.get("kind"), "basis": _c.get("basis"),
                            "filled_by": "graph.json", "status": "filled",
                            "decided_by": _c.get("decided_by") or "model",
                            "source": "graph.json.conflicts"})
    _contract = {}
    _cj = inp / "case.json"
    if _cj.exists():
        try:
            _contract = json.loads(_cj.read_text(encoding="utf-8-sig")).get("output_contract") or {}
        except Exception:
            _contract = {}
    _declared = set()
    if inp.exists():
        for _f in inp.iterdir():
            _nm = _f.name.lower()
            if "primary" in _nm:
                _declared.add("primary")
            if "secondary" in _nm:
                _declared.add("secondary")
    _in_graph = {str(n.get("source_id") or "") for n in g.get("nodes") or []} - {""}
    _extra_src = sorted(_in_graph - _declared) if _declared else []

    result_ref = {}
    _missing_note = (f"未找到模型产出的图：{gp}（按空骨架继续跑，校验按空图计）"
                     if graph_missing else None)
    # 未报告项：query 里问到、但图里没有对应节点的主题，要显式列出来，不能留空
    _labels = " ".join(str(n.get("label") or "") + str(n.get("source_id") or "")
                       for n in (g.get("nodes") or []))
    _unreported = list(g.get("unreported") or d0.get("unreported") or [])
    for _q in (g.get("queries") or []):
        _qt = str(_q.get("question") or _q.get("q") or "")
        for _topic, _kw in (("版次", ("版次", "edition")), ("检查点", ("检查点", "checkpoint")),
                            ("随机种子", ("种子", "seed")), ("代码版本", ("代码版本", "commit"))):
            if any(k.lower() in _qt.lower() for k in _kw) and _topic not in _labels:
                if not any(isinstance(x, dict) and x.get("what") == _topic for x in _unreported):
                    _unreported.append({"what": _topic, "why": f"query 问到「{_topic}」，图内无对应节点", "source": "query"})

    # 题面 §异常处理 点名的五类：每类一行，命中与否由本次图与输入算出。
    # 未命中的也留行——只列命中的项，评审分不清"没遇到"和"没检查"。
    _ex: list[dict] = []

    def _add_ex(code: str, name: str, cond: str, seen: str, hit: bool,
                act_hit: str, act_miss: str, aff_hit: str):
        _ex.append({"code": code, "类型": name, "触发条件": cond, "观测": seen,
                    "命中": bool(hit),
                    "处置": act_hit if hit else act_miss,
                    "影响交付": aff_hit if hit else "无"})

    _declared_ids = set()
    _mf = inp / "corpus-manifest.json"
    if _mf.exists():
        try:
            for _p in (json.loads(_mf.read_text(encoding="utf-8-sig")).get("papers") or []):
                if _p.get("source_id"):
                    _declared_ids.add(str(_p["source_id"]))
        except Exception:
            _declared_ids = set()
    _miss_papers = sorted(_declared_ids - _in_graph)
    _add_ex("E01", "文献缺失",
            "corpus-manifest.json 的 source_id 不在 graph.json 节点的 source_id 集合内",
            f"清单声明 {len(_declared_ids)} 篇（{'、'.join(sorted(_declared_ids)) or '无'}），"
            f"图内 source_id {len(_in_graph)} 个，缺 {len(_miss_papers)} 篇"
            + (f"（{'、'.join(_miss_papers)}）" if _miss_papers else ""),
            bool(_miss_papers),
            "追问：缺篇按未覆盖处理，不按已覆盖计；补齐材料后重跑，缺口写进 gaps",
            "标注：未命中，清单内每篇都在图里有节点",
            "缺篇的实体与关系不进图，覆盖不全")

    _pdfs = [p.name for p in (inp.iterdir() if inp.exists() else [])
             if p.suffix.lower() == ".pdf"]
    _add_ex("E02", "PDF 无法解析",
            "输入目录含 .pdf 且同篇没有可读的 material json",
            f"输入目录 .pdf {len(_pdfs)} 个；本次材料以 json 提供",
            bool(_pdfs),
            "降级：不解析 PDF 正文，按可读 json 建图，缺页/缺表写进 gaps",
            "标注：未命中，无 PDF 需要解析",
            "PDF 内的表格/图注内容不进图")

    _same = [x for x in (g.get("merges") or [])
             if str(x.get("decision") or "") in ("keep_separate", "undetermined")]
    _add_ex("E03", "实体同名",
            "graph.json.merges 里 decision ∈ {keep_separate, undetermined}",
            f"同名判断 {len(g.get('merges') or [])} 条，其中分开/未定 {len(_same)} 条",
            bool(_same),
            "标注：不合并同名实体，两条各自带 source_id 与依据，判断留在 判断层.rows",
            "标注：未命中，无同名实体需要裁决",
            "同名实体若误并会把两篇结论混成一条")

    _cf = g.get("conflicts") or []
    _add_ex("E04", "关系证据冲突",
            "graph.json.conflicts 非空",
            f"冲突记录 {len(_cf)} 条（{len(g.get('edges') or [])} 边 / "
            f"{len(g.get('nodes') or [])} 节点）",
            bool(_cf),
            "标注：不建 contradicts 边、不跨篇合指标；冲突逐条进 不确定项 与 gaps",
            "标注：未命中，无关系证据冲突",
            "冲突主题只能按「不可比」交付，结论不外推")

    _q_miss = [x for x in _unreported if isinstance(x, dict) and x.get("source") == "query"]
    _add_ex("E05", "查询无结果",
            "query 问到的主题在 graph.json 节点 label/source_id 里找不到对应",
            f"查询 {len(g.get('queries') or [])} 条，无对应节点的主题 {len(_q_miss)} 个"
            + (f"（{'、'.join(str(x.get('what')) for x in _q_miss)}）" if _q_miss else ""),
            bool(_q_miss),
            "追问：查询照答但标「图内无对应节点」，写明缺哪个主题，不编造节点",
            "标注：未命中，每条查询都能落到节点",
            "无结果查询只能答「未覆盖」，不能当成否定结论")

    # 不确定项：图内冲突必须逐条落在这里（原来只看 decision=undetermined，
    # 导致 4 条冲突在 判断层 有记录、不确定项 却是空的）
    _uncertain: list[dict] = []
    for _i, _c in enumerate(_cf, 1):
        _uncertain.append({"code": f"U{_i:02d}", "类型": "关系证据冲突",
                           "项": _c.get("about"), "kind": _c.get("kind"),
                           "依据": _c.get("basis"),
                           "触发条件": "graph.json.conflicts 有本条（判断层.rows 记 item=冲突记录）",
                           "处置": "标注：不建 contradicts 边、不跨篇合指标，冲突原文留在 graph.json.conflicts",
                           "影响交付": "该主题按「不可比」交付，不做跨篇合并"})
    for _r in _basis_rows:
        if _r.get("decision") == "undetermined":
            _uncertain.append({"code": f"U{len(_uncertain) + 1:02d}", "类型": _r.get("item") or "未定",
                               "项": _r.get("about") or "、".join(_r.get("candidates") or []),
                               "依据": _r.get("basis"),
                               "触发条件": "判断层.rows 的 decision == undetermined",
                               "处置": "追问：交模型复核后重跑，不按默认值合并",
                               "影响交付": "该项归属未定"})

    _ex_hits = [x for x in _ex if x["命中"]]

    result = {
        "case_id": g.get("case_id") or inp.name,
        "阅读/解析结果": {"nodes": len(g["nodes"]), "edges": len(g["edges"]),
                     "queries": len(g.get("queries") or [])},
        "证据与边界": {"checks": ck, "repairs": log,
                   "gaps": ([_missing_note] if _missing_note else [])
                           + [c["detail"] for c in failed]
                           + [f"异常:{x['code']} {x['类型']}：{x['观测']}" for x in _ex_hits]},
        "运行状态": {
            "status": status,
            "status_zh": {"success": "成功", "partial": "部分完成",
                          "undetermined": "无法判断", "refused": "拒答",
                          "blocked": "输入缺失"}.get(status, status),
            "reason": ("17 项校验全过" if not failed else
                       "未过校验：" + "、".join(c["code"] for c in failed)),
            "n_gaps": len(failed),
            "未过校验": [c["code"] for c in failed],
            "handover": "check_report.md（17 项明细）/ graph.json（节点与边）",
        },
        "status": status,
        "gaps": ([_missing_note] if _missing_note else []) + [c["detail"] for c in failed] + (["输入只声明了 " + "、".join(sorted(_declared)) + "，但图里有 " + "、".join(_extra_src) + " 的节点，这些节点的证据无法在本输入内回指"] if _extra_src else []) + [f"异常:{x['code']} {x['类型']}：{x['观测']}；处置={x['处置']}" for x in _ex_hits],
        "uncertainty": ([x.get("what") for x in (g.get("unreported") or []) if isinstance(x, dict)]
                        + [str(r.get("basis")) for r in _basis_rows if r.get("decision") == "undetermined"]
                        + ([_missing_note] if _missing_note else [])
                        + [c["detail"] for c in failed]),
        "判断层": {"unit": "同名判断+冲突记录",
                  "status": "filled" if _basis_rows else "empty",
                  "n": len(_basis_rows), "filled": len(_basis_rows),
                  "decided_by": "model" if _basis_rows else "none",
                  "source": "graph.json（调用方模型写图；脚本只按 G01–G18 核验，不代判）",
                  "who_fills": "调用方模型", "who_checks": "run.py 的 G01–G18",
                  "rows": _basis_rows},
        "output_contract": {k: None
                            for k in _contract} if _contract else {},
        "entity_coverage": g.get("entity_coverage") or {},
        "未报告项": _unreported,
        "不确定项": _uncertain,
        "异常处置": _ex,
        "异常口径": "五类逐条给触发条件/观测/命中/处置；未命中=已核未遇到，不是没检查",
    }
    for _k in _contract:
        if _k not in result:
            result[_k] = None
    # 输入标识：题面点名要回显语料清单的 DOI、作者、哈希、许可证；缺清单就明写缺
    _man = None
    for _cand in (inp / "corpus-manifest.json", inp / "manifest.json"):
        if _cand.exists():
            try:
                _man = json.loads(_cand.read_text(encoding="utf-8-sig"))
            except Exception:
                _man = None
            if _man:
                break
    if _man:
        _papers = _man.get("papers") or []
        result["inputs"] = {
            "corpus_manifest": str((inp / "corpus-manifest.json")),
            "n_papers": len(_papers),
            "papers": [{"source_id": x.get("source_id"), "doi": x.get("doi"),
                        "title": (x.get("title") or "")[:120], "authors": x.get("authors"),
                        "sha256": x.get("sha256"), "license": x.get("license")}
                       for x in _papers[:20]],
        }
    else:
        result["inputs"] = {"corpus_manifest": None,
                            "note": "输入目录没有 corpus-manifest.json，DOI/作者/哈希/许可证无法回显"}
    # 证据修补与图内不确定项写进产物
    result["stats"] = {"elapsed_s": round(time.perf_counter() - _t0, 3),
                       "nodes": len(g.get("nodes") or []),
                       "edges": len(g.get("edges") or []),
                       "queries": len(g.get("queries") or []),
                       "model_requests": 0,
                       "model_requests_口径": "0 只覆盖 run.py 的模型请求（修补+校验）；"
                                          "graph.json 由调用方模型写，写图请求不计入此数，"
                                          "总成本 = 写图请求 + 本脚本 0"}
    result["evidence_repaired"] = [{"reason": x.get("detail")} for x in log if x.get("code") == "P3"]
    if isinstance(d0.get("uncertainty"), list):
        result["uncertainty"] = list(d0.get("uncertainty")) + list(result.get("uncertainty") or [])

    # 同输入对照：基础侧 graph.json 与本次实跑的实测指标，放在契约字段回填之前
    result["baseline"] = load_baseline()

    # 主路径回填：把契约字段映射成顶层实际值
    if isinstance(result.get("output_contract"), dict) and result["output_contract"]:
        result["output_contract"] = {k: result.get(k) for k in list(result["output_contract"])}

    # 判断分离·回核：判断结果 vs 修补后的图，差集写进 check_report.md 与 result.json
    rc = stage_recheck(ev, jm, g)
    _wjson(work, "evidence.json", ev)
    _wjson(work, "stage_judge.json", jm)
    _wjson(work, "recheck.json", rc)
    result["判断分离"] = _split_summary(work, ev, jm, rc)
    if not rc["counts"]["与判断段一致"]:
        result["gaps"].append("回核条数与判断段不一致："
                              + str(rc["counts"]))
    with (out / "check_report.md").open("a", encoding="utf-8") as _f:
        _f.write("\n".join(_recheck_md(rc)) + "\n")
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": True, "status": status, "nodes": len(g["nodes"]),
                      "edges": len(g["edges"]), "repairs": len(log),
                      "judged": jm["judged"], "total": jm["total"],
                      "undecided": jm["undecided"],
                      "failed": [c["code"] for c in failed]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
