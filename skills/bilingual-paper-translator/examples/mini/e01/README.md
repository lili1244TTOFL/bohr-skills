# E01 文字层缺失：没有文本样本，验法是空输入

E01 的触发条件是「读入阶段告警含文字层/扫描件/抽出文本为空，或原文正文为空」。文本样本永远带文字层，所以这一类用**空输入**验，不造假 PDF。

## 实跑与期望

```powershell
$py="C:\Users\1244\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
$tmp="F:\finalber\09_temp\_e01"
New-Item -ItemType Directory -Force -Path "$tmp\in","$tmp\work","$tmp\out" | Out-Null
cd F:\skill_runs\product-arena-01-5a9928c1\05_build
& $py run.py --stage finalize --input "$tmp\in" --work "$tmp\work" --out "$tmp\out"
```

期望：

- stdout `{"ok": false, "status": "blocked"}`，退出码 1；
- `out/missing_input.md` 存在，写清找过哪些后缀、缺什么、补齐后怎么重跑；
- `out/result.json` 的 `运行状态.status = blocked`。

E01 的处置在 `run.py` 的 `exception_scan()` 里写死为「停：不按上下文猜原文，写 missing_input.md 并让 status=blocked」。空输入走的是同一条 `blocked` 分支，只是没有分段结果，所以 `异常处置` 表不会出现——这不等于没检查。
