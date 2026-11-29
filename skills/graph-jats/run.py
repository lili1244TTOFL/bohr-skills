#!/usr/bin/env python3
"""skill (重写版)：以模型产出的 graph.json 为起点，只做修补与校验。

设计来自白模实测：模型自己抽实体抽得比词表多（24 对 18），但会留
重复节点、两次结果不一致、边端点可能悬空、证据可能不是原文子串。
所以脚本不抽实体，只做四件修补 + 五项校验。

用法：
    python run.py --input /input --graph /app/output/graph.json --out /app/output
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TYPES = {"paper", "dataset", "method", "task", "finding", "author", "material", "metric"}
RELS = {"uses", "evaluates_on", "compares_with", "outperforms", "supports", "contradicts"}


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
    _types = {"paper", "dataset", "method", "task", "finding", "author", "material", "metric"}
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
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--graph", required=True, help="模型产出的 graph.json")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    inp, gp, out = Path(a.input), Path(a.graph), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if not gp.exists():
        res = {"case_id": inp.name, "status": "blocked", "运行状态": "blocked",
               "阅读/解析结果": {}, "证据与边界": {"gaps": [f"未找到模型产出的图：{gp}"]},
               "gaps": [f"未找到模型产出的图：{gp}"], "uncertainty": ["无图可校验"],
               "output_contract": {"阅读/解析结果": None, "证据与边界": None, "运行状态": None}}
        (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"ok": False, "status": "blocked"}, ensure_ascii=False))
        return 1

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
    g, log = repair(g, paras)
    ck = check(g, paras)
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
        status = "partial"
        failed = failed + [{"code": "G15", "ok": False, "detail": "只有 %d 篇来源，缺另一篇" % len(_sources)}]
    else:
        status = "partial" if (any(x.get("code") == "P3" for x in log) or failed) else "success"

    (out / "graph.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    rep = ["# 校验报告", "", "| 码 | 通过 | 说明 |", "|-|-|-|"]
    rep += [f"| {c['code']} | {'是' if c['ok'] else '否'} | {c['detail']} |" for c in ck]
    if log:
        rep += ["", "## 修补记录", "", "| 码 | 说明 |", "|-|-|"]
        rep += [f"| {x['code']} | {x['detail']} |" for x in log]
    (out / "check_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")

    _basis_rows = []
    for _m in g.get("merges") or []:
        _basis_rows.append({"item": "同名判断", "candidates": _m.get("candidates"),
                            "decision": _m.get("decision"), "basis": _m.get("basis"),
                            "filled_by": _m.get("decided_by") or "graph.json"})
    for _c in g.get("conflicts") or []:
        _basis_rows.append({"item": "冲突记录", "about": _c.get("about"),
                            "kind": _c.get("kind"), "basis": _c.get("basis"),
                            "filled_by": "graph.json"})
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
    result = {
        "case_id": g.get("case_id") or inp.name,
        "阅读/解析结果": {"nodes": len(g["nodes"]), "edges": len(g["edges"]),
                     "queries": len(g.get("queries") or [])},
        "证据与边界": {"checks": ck, "repairs": log,
                   "gaps": [c["detail"] for c in failed]},
        "运行状态": status,
        "status": status,
        "gaps": [c["detail"] for c in failed] + (["输入只声明了 " + "、".join(sorted(_declared)) + "，但图里有 " + "、".join(_extra_src) + " 的节点，这些节点的证据无法在本输入内回指"] if _extra_src else []),
        "uncertainty": ([x.get("what") for x in (g.get("unreported") or []) if isinstance(x, dict)]
                        + [str(r.get("basis")) for r in _basis_rows if r.get("decision") == "undetermined"]
                        + [c["detail"] for c in failed]),
        "判断层": {"n": len(_basis_rows), "rows": _basis_rows},
        "output_contract": {k: None
                            for k in _contract} if _contract else {},
        "entity_coverage": g.get("entity_coverage") or {},
        "未报告项": g.get("unreported") or d0.get("unreported") or [],
        "不确定项": [r.get("basis") for r in _basis_rows if r.get("decision") == "undetermined"],
    }
    for _k in _contract:
        if _k not in result:
            result[_k] = None
    # 证据修补与图内不确定项写进产物
    result["evidence_repaired"] = [{"reason": x.get("detail")} for x in log if x.get("code") == "P3"]
    if isinstance(d0.get("uncertainty"), list):
        result["uncertainty"] = list(d0.get("uncertainty")) + list(result.get("uncertainty") or [])

    # 主路径回填：把契约字段映射成顶层实际值
    if isinstance(result.get("output_contract"), dict) and result["output_contract"]:
        result["output_contract"] = {k: result.get(k) for k in list(result["output_contract"])}
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": True, "status": status, "nodes": len(g["nodes"]),
                      "edges": len(g["edges"]), "repairs": len(log),
                      "failed": [c["code"] for c in failed]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())