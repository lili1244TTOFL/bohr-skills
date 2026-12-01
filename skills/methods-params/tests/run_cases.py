#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：两段式在十四种情形下的行为。

跑法（在包根）：
    python tests/run_cases.py                 # 用系统临时目录
    python tests/run_cases.py --tmp D:\\tmp\\w09 # 临时目录不可写时显式给一个

十四案：
    t1 no_model      只有证据段，没交模型产物 → awaiting_model_output，不生成假成品
    t2 ok_gen        生成态正常交付 → success、未过项 0、preview.html 里有公式渲染、效率对照可复算
    t3 overclaim     模型写 success 但有一条数值没有证据 → 与模型状态不符=true，status 仍 success
    t4 bad_anchor    证据来源行不存在 → A03
    t5 bad_formula   公式花括号不配对 → E01
    t6 revision      改稿态：原节标题保留、改值可追溯 → F 组通过
    t7 blocked       空输入目录 → exit 1、status=blocked
    t8 determinism   同一输入跑两次 finalize → result.json 除 elapsed_s 外逐字节相同
    t9 no_permission 输入里有一个读不了的文件（Windows 用 icacls 拒绝 Everyone 读）→
                     evidence 退出 0、进 result.input.跳过、gaps 与体检提示都写「跳过 …」、还原后可读
    t10 only_log     材料只有 run.txt（无配置）→ success、参数表 ≥2 行、gaps 不写「没有可读材料」
    t11 only_ms      材料只有原稿（无配置无日志）→ finalize 退出 0、状态不是 blocked、
                     缺口写明「未提供配置与日志」、产物是改稿 manuscript_revised.md
    t12 rev_formula  改稿态稿子里有公式 → 统计.公式 ≥1、E 组通过、preview.html 有 class="math"
    t13 n2_repeat    同一输入、两份不同措辞的产物各跑一次 finalize → 两次都 success、未过项 0、
                     正文数字都 ≥20（证明复核不是只认一份稿子）
    t14 wet_lab      湿实验材料（非深度学习）→ mode=生成、files≥2；产物六要素覆盖全六类、未过项 0
"""

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
SAMPLE = ROOT / "examples" / "sample_output"
PRODUCT_NAMES = ("methods_section.md", "manuscript_revised.md", "evidence.md",
                 "params.md", "review.md")
CASES = ["t1 no_model", "t2 ok_gen", "t3 overclaim", "t4 bad_anchor",
         "t5 bad_formula", "t6 revision", "t7 blocked", "t8 determinism",
         "t9 no_permission", "t10 only_log", "t11 only_ms", "t12 rev_formula",
         "t13 n2_repeat", "t14 wet_lab"]
fails: list[str] = []
ok = 0


def run(args: list[str], tmp: Path) -> tuple[int, str]:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", TMP=str(tmp), TEMP=str(tmp))
    p = subprocess.run([sys.executable, str(ROOT / "run.py")] + args, cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def copy_case(name: str, tmp: Path) -> Path:
    src = ROOT / "examples" / name
    dst = tmp / ("in_" + name)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return dst


def stage(inp: Path, work: Path, out: Path, mode: str = "evidence") -> tuple[int, str]:
    return run(["--stage", mode, "--input", str(inp), "--work", str(work),
                "--out", str(out)], work.parent)


def fixture_dir(kind: str) -> Path:
    """生成态的合格产物就是公开样例 examples/sample_output：同一份文件，不重复存放。"""
    if kind == "gen":
        return SAMPLE
    return FIX / kind


def put_fixture(kind: str, work: Path, mutate=None, also=()) -> None:
    """把夹具里的模型产物拷进 work/。只拷产物名，夹具目录里的 README 与结果快照不进 work/。"""
    for f in sorted(fixture_dir(kind).iterdir()):
        if f.name in PRODUCT_NAMES:
            (work / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    for p in also:
        (work / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    if mutate:
        mutate(work)


def check(case: str, cond: bool, msg: str) -> None:
    global ok
    if cond:
        ok += 1
    else:
        fails.append(f"{case}: {msg}")


def load(out: Path) -> dict:
    return json.loads((out / "result.json").read_text(encoding="utf-8"))


def last_json(log: str) -> dict:
    """取 stdout 里最后一行 JSON（evidence 阶段只打印一行）。"""
    for ln in reversed([x for x in log.splitlines() if x.strip()]):
        try:
            return json.loads(ln)
        except json.JSONDecodeError:
            continue
    return {}


def lock_file(path: Path):
    """让一个文件读不了：Windows 用 icacls 拒绝 Everyone 的读数据权限，其他平台 chmod 000。

    Windows 这里拒绝的是 `(RD)`（读数据），不是 `(R)`（通用读）：`(R)` 连 READ_CONTROL 一起拒，
    DACL 读不回来，`icacls /remove:d` 会报 Access is denied，文件就永久读不了（在系统临时目录上是实测到的）。
    `(RD)` 只拒读数据：open() 照样 PermissionError，权限也还能还原。

    返回 restore()：跑完必须调用，把权限还原（否则临时目录删不掉、下次跑也不干净）。
    """
    if os.name == "nt":
        subprocess.run(["icacls", str(path), "/deny", "Everyone:(RD)"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")

        def restore() -> None:
            subprocess.run(["icacls", str(path), "/remove:d", "Everyone"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    else:
        os.chmod(path, 0)

        def restore() -> None:
            os.chmod(path, 0o644)
    return restore


def t1(tmp: Path) -> None:
    inp = copy_case("case", tmp)
    out = tmp / "t1"
    rc, log = stage(inp, out / "work", out / "out")
    check("t1", rc == 0, "evidence 退出码应为 0：" + log[-200:])
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    check("t1", rc == 0, "finalize 退出码应为 0")
    check("t1", r["status"] == "awaiting_model_output", f"status 应是 awaiting_model_output，实际 {r['status']}")
    check("t1", not (out / "out" / "methods_section.md").exists(), "不该生成假成品")
    check("t1", r["体检"]["未过项"] and r["体检"]["未过项"][0]["code"] == "H00", "应报 H00")


def t2(tmp: Path) -> None:
    inp = copy_case("case", tmp)
    out = tmp / "t2"
    stage(inp, out / "work", out / "out")
    put_fixture("gen", out / "work")
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    check("t2", rc == 0, "退出码 0")
    check("t2", r["status"] == "success", f"status 应 success，实际 {r['status']}：{log[-200:]}")
    check("t2", r["体检"]["未过项"] == [], f"未过项应空：{r['体检']['未过项']}")
    check("t2", all(r["体检"]["检查"].values()), f"七组检查应全过：{r['体检']['检查']}")
    check("t2", (out / "out" / "preview.html").exists(), "preview.html 应存在")
    check("t2", 'class="math"' in (out / "out" / "preview.html").read_text(encoding="utf-8"),
          "preview.html 应有公式渲染")
    check("t2", r["统计"]["公式"] >= 1, "统计里应有公式")
    check("t2", r["分工"]["脚本是否代写成品"] is False, "分工应写明脚本不代写成品")
    # 效率对照：三项都可复算（白模数字来自 docs/对比与边界.md 第二节）
    eff = r["效率度量"]
    doc = (ROOT / "docs" / "对比与边界.md").read_text(encoding="utf-8")
    check("t2", eff["白模同任务字符数"] == 5968, f"白模同任务字符数应 5968，实际 {eff['白模同任务字符数']}")
    check("t2", "| 正文字符 | 5968 |" in doc, "5968 应能在 docs/对比与边界.md 第二节复算")
    check("t2", eff["本包字符数"] == r["统计"]["稿子字符"],
          f"本包字符数应等于稿子字符：{eff['本包字符数']} vs {r['统计']['稿子字符']}")
    check("t2", eff["字符比"] == round(eff["本包字符数"] / eff["白模同任务字符数"], 3),
          f"字符比应可复算：{eff['字符比']}")
    check("t2", "n=1" in eff["口径"] and "同模型" in eff["口径"], "效率对照口径应写明 n=1、同模型")


def t3(tmp: Path) -> None:
    inp = copy_case("case", tmp)
    out = tmp / "t3"
    stage(inp, out / "work", out / "out")

    def drop_one(work: Path) -> None:
        p = work / "evidence.md"
        lines = [ln for ln in p.read_text(encoding="utf-8").splitlines()
                 if "211269" not in ln]
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    put_fixture("gen", out / "work", drop_one)
    stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    check("t3", r["status"] == "success", "状态取模型写的 success，脚本不改")
    check("t3", r["体检"]["与模型状态不符"] is True, "应报与模型状态不符")
    check("t3", len(r["体检"]["未过项"]) > 0, "应有未过项")


def t4(tmp: Path) -> None:
    inp = copy_case("case", tmp)
    out = tmp / "t4"
    stage(inp, out / "work", out / "out")

    def bad(work: Path) -> None:
        p = work / "evidence.md"
        p.write_text(p.read_text(encoding="utf-8").replace("config.yaml:1", "config.yaml:99"),
                     encoding="utf-8")

    put_fixture("gen", out / "work", bad)
    stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    codes = {x["code"] for x in r["体检"]["未过项"]}
    check("t4", "A03" in codes, f"应检出 A03，实际 {sorted(codes)}")


def t5(tmp: Path) -> None:
    inp = copy_case("case", tmp)
    out = tmp / "t5"
    stage(inp, out / "work", out / "out")

    def bad(work: Path) -> None:
        p = work / "methods_section.md"
        p.write_text(p.read_text(encoding="utf-8").replace("$a_{t}$", "$a_{t$"),
                     encoding="utf-8")

    put_fixture("gen", out / "work", bad)
    stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    codes = {x["code"] for x in r["体检"]["未过项"]}
    check("t5", "E01" in codes or "E03" in codes, f"应检出公式问题，实际 {sorted(codes)}")


def t6(tmp: Path) -> None:
    inp = copy_case("case_revision", tmp)
    out = tmp / "t6"
    stage(inp, out / "work", out / "out")
    put_fixture("rev", out / "work")
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    check("t6", rc == 0, "退出码 0")
    check("t6", r["status"] == "success", f"status 应 success：{log[-300:]}")
    check("t6", r["体检"]["未过项"] == [], f"未过项应空：{r['体检']['未过项']}")
    text = (out / "out" / "manuscript_revised.md").read_text(encoding="utf-8")
    check("t6", "3.1 实验设置" in text and "3.2 数据集" in text and "3.3 对照实验" in text,
          "原稿三个节标题应保留")
    check("t6", "0.01" not in text, "改后的稿子里不该再有原稿的 0.01")
    check("t6", "0.931" not in text, "改后的稿子里不该再有原稿的 0.931")


def t7(tmp: Path) -> None:
    inp = tmp / "empty_in"
    if inp.exists():
        shutil.rmtree(inp)
    inp.mkdir(parents=True)
    out = tmp / "t7"
    rc, _log = stage(inp, out / "work", out / "out")
    r = load(out / "out")
    check("t7", rc == 1, f"空输入应退出 1，实际 {rc}")
    check("t7", r["status"] == "blocked", "status 应 blocked")
    check("t7", r["gaps"], "gaps 应写材料缺失")


def t8(tmp: Path) -> None:
    inp = copy_case("case", tmp)
    out = tmp / "t8"
    stage(inp, out / "work", out / "out")
    put_fixture("gen", out / "work")
    stage(inp, out / "work", out / "out", "finalize")
    first = (out / "out" / "result.json").read_text(encoding="utf-8")
    sha1 = (out / "out" / "methods_section.md").read_text(encoding="utf-8")
    stage(inp, out / "work", out / "out", "finalize")
    second = (out / "out" / "result.json").read_text(encoding="utf-8")
    sha2 = (out / "out" / "methods_section.md").read_text(encoding="utf-8")

    def strip_elapsed(s: str) -> str:
        d = json.loads(s)
        d.pop("elapsed_s", None)
        # 耗时会变，不算进确定性；其余字段必须逐字节相同
        if isinstance(d.get("效率度量"), dict):
            for k in list(d["效率度量"]):
                if "耗时" in k:
                    d["效率度量"].pop(k)
        return json.dumps(d, ensure_ascii=False, sort_keys=True)

    check("t8", strip_elapsed(first) == strip_elapsed(second), "两次 finalize 结果应一致")
    check("t8", sha1 == sha2, "两次产物应逐字节相同")


def t9(tmp: Path) -> None:
    """权限不足：一个文件读不了，不许把整轮判成没有材料，也不许静默丢掉它。"""
    inp = copy_case("case", tmp)
    locked = inp / "locked_field_notes.md"
    locked.write_text("# 现场记录\n\n本文件用来测权限不足：应当被跳过，不进材料，也不许静默丢。\n",
                      encoding="utf-8")
    restore = lock_file(locked)
    out = tmp / "t9"
    try:
        try:
            locked.read_text(encoding="utf-8")
            denied = False
        except PermissionError:
            denied = True
        check("t9", denied, "本机没能造出不可读文件（ACL 未生效或当前是 root）：本项没测到，"
                            "请在非 root 用户下或 Windows 上重跑")
        rc, log = stage(inp, out / "work", out / "out")
        check("t9", rc == 0, "有读不了的文件时 evidence 仍应退出 0：" + log[-200:])
        put_fixture("gen", out / "work")
        rc, log = stage(inp, out / "work", out / "out", "finalize")
        r = load(out / "out")
    finally:
        restore()
    check("t9", rc == 0, "finalize 退出码 0")
    skip_rels = [x["rel"] for x in r["input"]["跳过"]]
    check("t9", "locked_field_notes.md" in skip_rels, f"该文件应进 input.跳过，实际 {skip_rels}")
    check("t9", "locked_field_notes.md" not in [x["路径"] for x in r["input"]["文件"]],
          "读不了的文件不该被当成材料")
    gap_hits = [g for g in r["gaps"] if g.startswith("跳过 ") and "locked_field_notes.md" in g]
    check("t9", len(gap_hits) == 1, f"gaps 里应有一条「跳过 …」，实际 {[g for g in r['gaps'] if g.startswith('跳过')]}")
    hints = [h for h in r["体检"]["提示"] if h.startswith("跳过 ") and "locked_field_notes.md" in h]
    check("t9", len(hints) == 1, f"体检提示里应有同一句，实际 {[h for h in r['体检']['提示'] if h.startswith('跳过')]}")
    check("t9", gap_hits[:1] == hints[:1], "gaps 与体检提示应是同一句")
    try:
        locked.read_text(encoding="utf-8")
        restored = True
    except OSError:
        restored = False
    check("t9", restored, "跑完应还原权限（icacls /remove:d Everyone），文件要重新可读")


def t10(tmp: Path) -> None:
    """只有日志：没有配置也要能写，日志里的键值仍作来源；缺的节进缺口。"""
    inp = FIX / "in_only_log"
    out = tmp / "t10"
    rc, log = stage(inp, out / "work", out / "out")
    check("t10", rc == 0, "只有日志时 evidence 应退出 0：" + log[-200:])
    put_fixture("log", out / "work")
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    check("t10", rc == 0, "finalize 退出码 0：" + log[-200:])
    check("t10", r["status"] == "success", f"status 应 success，实际 {r['status']}")
    check("t10", r["统计"]["参数行"] >= 2, f"参数表至少 2 行，实际 {r['统计']['参数行']}")
    check("t10", r["统计"]["材料文件"] == 1, f"run.txt 应是唯一材料，实际 {r['统计']['材料文件']}")
    check("t10", not any("没有可读材料" in g for g in r["gaps"]),
          f"只有日志不算没有材料，gaps 不该出现「没有可读材料」：{r['gaps'][:3]}")
    codes = [x["code"] for x in r["体检"]["未过项"]]
    check("t10", codes == ["D01"], f"五节产物按口径只应报缺节 D01，实际 {codes}")
    check("t10", r["体检"]["与模型状态不符"] is True,
          "产物只有五节却写 success，脚本应如实报状态不符且不改模型状态")


def t11(tmp: Path) -> None:
    """只有正文：输入只有原稿，没有配置与日志；改稿要能落盘，缺口要写明这一点。"""
    inp = FIX / "in_only_ms"
    out = tmp / "t11"
    rc, log = stage(inp, out / "work", out / "out")
    check("t11", rc == 0, "只有正文时 evidence 应退出 0：" + log[-200:])
    check("t11", '"mode": "改稿"' in log, f"有原稿时应判改稿态：{log[-200:]}")
    put_fixture("onlyms", out / "work")
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    check("t11", rc == 0, "finalize 退出码 0：" + log[-200:])
    check("t11", r["status"] != "blocked", f"status 不该是 blocked，实际 {r['status']}")
    check("t11", r["目标产物"]["path"] == "manuscript_revised.md",
          f"产物应是改稿，实际 {r['目标产物']['path']}")
    blob = " ".join(r["gaps"]) + " " + json.dumps(r["版本与边界"]["人工确认项"],
                                                 ensure_ascii=False)
    check("t11", "未提供配置" in blob and "日志" in blob,
          f"gaps 或材料缺口应写明「未提供配置/日志」：{r['gaps'][:3]}")
    check("t11", r["体检"]["未过项"] == [], f"未过项应空：{r['体检']['未过项']}")


def t12(tmp: Path) -> None:
    """改稿态带公式：稿子里有 $...$，E 组要逐条比渲染结果。"""
    inp = copy_case("case_revision", tmp)
    out = tmp / "t12"
    stage(inp, out / "work", out / "out")
    put_fixture("rev", out / "work")
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    html = (out / "out" / "preview.html").read_text(encoding="utf-8")
    check("t12", rc == 0, "退出码 0：" + log[-200:])
    check("t12", r["统计"]["公式"] >= 1, f"统计.公式 应 ≥1，实际 {r['统计']['公式']}")
    check("t12", r["体检"]["检查"].get("E 公式渲染") is True,
          f"E 组应通过，实际 {r['体检']['检查'].get('E 公式渲染')}")
    check("t12", 'class="math"' in html, "preview.html 里应有 class=\"math\"")
    check("t12", 'data-src="a_{v}=0.872"' in html, "preview.html 应带上公式原文（data-src）")
    check("t12", r["目标产物"]["path"] == "manuscript_revised.md", "产物应是改稿")
    check("t12", r["体检"]["未过项"] == [], f"未过项应空：{r['体检']['未过项']}")


def t13(tmp: Path) -> None:
    """n=2：同一输入、两份不同措辞的产物各跑一次 finalize，两次都要成立。"""
    inp = copy_case("case", tmp)
    out = tmp / "t13"
    stage(inp, out / "work", out / "out")
    put_fixture("gen", out / "work")
    rc1, log1 = stage(inp, out / "work", out / "out", "finalize")
    r1 = load(out / "out")
    # 第二份：同输入、不同措辞；params.md 与 review.md 复用（同一份输入，参数与缺口不变）
    put_fixture("gen2", out / "work", also=[SAMPLE / "params.md", SAMPLE / "review.md"])
    rc2, log2 = stage(inp, out / "work", out / "out", "finalize")
    r2 = load(out / "out")
    check("t13", rc1 == 0 and rc2 == 0, f"两次 finalize 都应退出 0：{rc1}/{rc2} {log2[-200:]}")
    check("t13", r1["status"] == "success" and r2["status"] == "success",
          f"两份产物都应 success：{r1['status']}/{r2['status']} {log2[-200:]}")
    check("t13", r1["体检"]["未过项"] == [], f"第一份未过项应空：{r1['体检']['未过项']}")
    check("t13", r2["体检"]["未过项"] == [], f"第二份未过项应空：{r2['体检']['未过项']}")
    check("t13", r1["统计"]["正文数字"] >= 20, f"第一份正文数字应 ≥20，实际 {r1['统计']['正文数字']}")
    check("t13", r2["统计"]["正文数字"] >= 20, f"第二份正文数字应 ≥20，实际 {r2['统计']['正文数字']}")
    check("t13", r1["目标产物"]["sha16"] != r2["目标产物"]["sha16"],
          "两份产物应是不同稿子（sha16 相同说明没换稿）")
    check("t13", r1["统计"]["参数行"] == r2["统计"]["参数行"] == 10,
          f"同一输入下参数行应一致：{r1['统计']['参数行']}/{r2['统计']['参数行']}")


def t14(tmp: Path) -> None:
    """非深度学习材料：湿实验的六类要素照样对号入座，不按领域标签套模板。"""
    inp = ROOT / "examples" / "wet_lab"
    out = tmp / "t14"
    rc, log = stage(inp, out / "work", out / "out")
    ev = last_json(log)
    check("t14", rc == 0, "湿实验 materials.md 跑 evidence 应退出 0：" + log[-200:])
    check("t14", ev.get("mode") == "生成", f"两文件都是说明类材料，应判生成态：{ev.get('mode')}")
    check("t14", (ev.get("files") or 0) >= 2, f"应读到 ≥2 个材料文件，实际 {ev.get('files')}")
    put_fixture("wet", out / "work")
    rc, log = stage(inp, out / "work", out / "out", "finalize")
    r = load(out / "out")
    six = {"步骤", "实验设置", "参数", "数据集与划分", "对照实验", "复现与限制"}
    check("t14", rc == 0, "finalize 退出码 0：" + log[-200:])
    check("t14", six <= set(r["六要素覆盖"]["覆盖"]),
          f"六要素覆盖应含全部六类，实际 {r['六要素覆盖']['覆盖']}")
    check("t14", r["六要素覆盖"]["缺失"] == [], f"不该有缺失：{r['六要素覆盖']['缺失']}")
    check("t14", r["体检"]["未过项"] == [], f"未过项应空：{r['体检']['未过项']}")
    check("t14", r["status"] == "success", f"status 应 success，实际 {r['status']}")
    check("t14", r["统计"]["参数行"] >= 20, f"湿实验参数表应 ≥20 行，实际 {r['统计']['参数行']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp", default=None)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args(argv)
    base = Path(a.tmp) if a.tmp else Path(tempfile.mkdtemp(prefix="w09run_"))
    base.mkdir(parents=True, exist_ok=True)
    cases = [t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11, t12, t13, t14]
    for i, case in enumerate(cases):
        sub = base / f"c{i+1}"
        sub.mkdir(parents=True, exist_ok=True)
        try:
            case(sub)
        except Exception as exc:  # noqa: BLE001
            fails.append(f"{CASES[i]}: 抛异常 {type(exc).__name__}: {exc}")
        print(f"{'PASS' if not any(f.startswith(CASES[i]) for f in fails) else 'FAIL'}  "
              f"{CASES[i]}")
    print()
    if fails:
        print(f"失败 {len(fails)} 条：")
        for f in fails:
            print(" -", f)
        return 1
    print(f"十四案全过（{ok} 条断言），退出码 0")
    if not a.keep:
        shutil.rmtree(base, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
