#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 自测：造一份小材料，验证登记与探针的行为是否符合预期。

不依赖任何平台案例；只验「脚本该报的报、该过的过」。
用法：python tests/selftest.py   退出码 0 = 全过
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY = sys.executable


def run(args):
    return subprocess.run([PY] + args, capture_output=True, text=True, encoding="utf-8")


def main() -> int:
    fails = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        mat = tmp / "in"
        mat.mkdir()
        (mat / "config.yaml").write_text(
            "lr: 3e-4\nbatch_size: 64\nseed: 42\nhardware: 4xA100\n", encoding="utf-8")
        (mat / "run.log").write_text(
            "2026-01-01 10:00:00 INFO start\n"
            "2026-01-01 10:00:01 INFO lr=3e-4 batch_size=64\n"
            "2026-01-01 11:00:00 INFO val_acc=0.81\n", encoding="utf-8")

        inv = tmp / "inventory.tsv"
        r = run([str(ROOT / "tools/inventory.py"), "--input", str(mat), "--out", str(inv)])
        if r.returncode != 0:
            fails.append("inventory 退出码 %d：%s" % (r.returncode, r.stderr[-200:]))
        rows = inv.read_text(encoding="utf-8").splitlines()[1:] if inv.exists() else []
        kinds = {}
        for row in rows:
            parts = row.split("\t")
            if len(parts) > 1:
                kinds[parts[1]] = kinds.get(parts[1], 0) + 1
        if kinds.get("键值", 0) < 6:
            fails.append("键值登记太少：%s（日志行内 lr=3e-4 应当被认出）" % kinds)
        if any("2026-01-01" in r.split("\t")[3] for r in rows if len(r.split("\t")) > 3):
            fails.append("日期被登记成数值")

        # 好稿：覆盖全部取值
        good = tmp / "good.md"
        good.write_text("# 方法\n\n学习率 3e-4，批大小 64，随机种子 42，硬件 4xA100，验证准确率 0.81。\n",
                        encoding="utf-8")
        r1 = run([str(ROOT / "tools/probe.py"), "--inventory", str(inv), "--draft", str(good)])
        if r1.returncode != 0:
            fails.append("覆盖齐全的稿子被判缺项：%s" % r1.stdout[-300:])

        # 坏稿：缺取值
        bad = tmp / "bad.md"
        bad.write_text("# 方法\n\n学习率 3e-4。\n", encoding="utf-8")
        r2 = run([str(ROOT / "tools/probe.py"), "--inventory", str(inv), "--draft", str(bad)])
        if r2.returncode != 1:
            fails.append("缺项稿子没被判 1（实际 %d）" % r2.returncode)

        # 词边界：21127 不应被 211269 命中
        inv2 = tmp / "inv2.tsv"
        inv2.write_text("id\t类别\t键\t取值\t来源\t上下文\nI001\t数值\t\t21127\ta.md:1\tx\n",
                        encoding="utf-8")
        doc = tmp / "doc.md"
        doc.write_text("样本总数 211269 条。\n", encoding="utf-8")
        r3 = run([str(ROOT / "tools/probe.py"), "--inventory", str(inv2), "--draft", str(doc)])
        if r3.returncode != 1:
            fails.append("21127 被 211269 误判为已覆盖")

        # 参数表：六列应报错，八列推导缺来源应报错
        p6 = tmp / "p6.tsv"
        p6.write_text("名称\t取值\t单位\t作用对象\t来源\t写入正文\nlr\t3e-4\t-\t优化器\tconfig.yaml:1\t是\n",
                      encoding="utf-8")
        r4 = run([str(ROOT / "tools/probe.py"), "--inventory", str(inv), "--draft", str(good),
                  "--params", str(p6), "--check-params"])
        if r4.returncode != 1 or "PARAM" not in r4.stdout:
            fails.append("六列参数表没被查出")

    for f in fails:
        print("FAIL " + f)
    print("自测：%d 项检查，%d 项失败" % (5, len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
