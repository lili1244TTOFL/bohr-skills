# 最小调用示例

本示例用包内 `examples/case`（生成态）、`examples/case_revision`（改稿态）与 `examples/wet_lab`
（湿实验材料，非深度学习）。**这是示例，不是正式案例结果。**

`examples/sample_output/` 是生成态的**示例输出**（六份文件，含 `result.json` 与 `体检.md` 快照）：
跑完下面三步可以对着它核结果；它同时被 `tests/run_cases.py` 当夹具用，**不是预制答案**。

## 生成态

```bash
# 1 取证
python run.py --stage evidence --input examples/case --work work --out out

# 2 按 work/guide.md 写四份文件（正文、证据、参数表、review）

# 3 复核
python run.py --stage finalize --input examples/case --work work --out out
```

第 1 步 stdout：

```json
{"stage": "evidence", "case_id": "methods-demo", "files": 4, "lines": 50, "mode": "生成", "work": "work"}
```

第 3 步 stdout（用 `examples/sample_output` 的四份文件实跑）：

```json
{"ok": true, "status": "success", "未过项": 0, "status_mismatch": false, "rows": 30, "params": 10, "chars": 2295}
```

`out/` 得到：`methods_section.md`、`evidence.md`、`params.md`、`review.md`、`preview.html`、
`体检.md`、`result.json`。

## 改稿态

```bash
python run.py --stage evidence --input examples/case_revision --work work2 --out out2
# 写 work2/manuscript_revised.md 等四份（夹具见 tests/fixtures/rev）
python run.py --stage finalize --input examples/case_revision --work work2 --out out2
```

`result.json` 里 `目标产物.path` 是 `manuscript_revised.md`，`版本与边界.修改差异` 逐条给出
「原文 → 材料值 → 依据」。改后稿里保留原稿的 `3.1 实验设置 / 3.2 数据集 / 3.3 对照实验` 三个节标题；
稿子里的 `$a_{v}=0.872$` 会在 `preview.html` 里渲染成带下标的公式，E 组逐条核渲染结果。

## 非深度学习材料（湿实验）

```bash
python run.py --stage evidence --input examples/wet_lab --work work3 --out out3
# 写四份（夹具见 tests/fixtures/wet）
python run.py --stage finalize --input examples/wet_lab --work work3 --out out3
```

第 1 步 stdout：

```json
{"stage": "evidence", "case_id": "wet-lab-demo", "files": 2, "lines": 64, "mode": "生成", "work": "work3"}
```

材料是试剂批号与浓度、仪器型号、操作步骤与终止判据、样本量、对照组、复现与限制这六类湿实验要素；
六要素照样对号入座，`result.json` 的 `六要素覆盖.覆盖` 收全六类，未过项 0。

## 看什么

| 文件 | 说明 |
|-|-|
| `out/体检.md` | 七组检查结果、未过项、提示、效率度量（含与本包字符数的对照） |
| `out/preview.html` | 渲染预览（公式按上下标渲染，可核对公式有没有坏） |
| `out/result.json` | 结构化结果：三份合同字段 + 状态 + 统计 + 分工 |
| `examples/sample_output/` | 生成态的示例输出，用来对照「合格」的样子 |
