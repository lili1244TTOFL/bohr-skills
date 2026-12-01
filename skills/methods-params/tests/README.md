# tests：十四案回归与夹具

```bash
python tests/run_cases.py                 # 用系统临时目录
python tests/run_cases.py --tmp D:\tmp\w09 # 临时目录不可写时显式给一个
```

跑完打印每个案子 PASS/FAIL，末行给断言数（当前 82 条）；退出码 0 = 全过。t9 需要有「造得出不可读文件」的权限
（Windows 用 `icacls <文件> /deny Everyone:(RD)` 只拒读数据，跑完 `icacls <文件> /remove:d Everyone` 还原；
非 Windows 用 `chmod 000`）。这里不用 `(R)`：`(R)` 把 READ_CONTROL 也拒掉，DACL 读不回来，
`/remove:d` 会报 Access is denied，文件在系统临时目录上就永久读不了（实测过）。以 root 跑时 ACL 不生效，
t9 会直接报失败并提示原因，不会假装通过。

## 十四案

| # | 案子 | 输入 | 期望 |
|-|-|-|-|
| t1 | no_model | `examples/case` 只跑 evidence | `status=awaiting_model_output`，`out/` 无 `methods_section.md`，体检报 `H00` |
| t2 | ok_gen | `examples/case` + `examples/sample_output` 四份 | `status=success`、未过项 0、七组检查全 true、`preview.html` 有公式渲染；效率度量三项可复算（5968 / 稿子字符 / 字符比），口径含 n=1、同模型 |
| t3 | overclaim | 同上，删掉一条证据行 | `status` 仍是模型写的 `success`，`与模型状态不符=true`，未过项非空 |
| t4 | bad_anchor | 同上，把来源改成 `config.yaml:99` | 检出 `A03` |
| t5 | bad_formula | 同上，把 `$a_{t}$` 改成 `$a_{t$` | 检出 `E01` 或 `E03` |
| t6 | revision | `examples/case_revision` + `tests/fixtures/rev` | `success`；原稿三个节标题保留；改后稿里没有 `0.01` 与 `0.931` |
| t7 | blocked | 空输入目录 | 退出码 1、`status=blocked`、`gaps` 写明材料缺失 |
| t8 | determinism | 同上，连跑两次 finalize | `result.json` 除 `elapsed_s` 与耗时字段外相同；产物逐字节相同 |
| t9 | no_permission | `examples/case` 副本里加一个被 ACL 拒绝读的文件 | evidence 退出 0；该文件名进 `result.input.跳过`、不进 `input.文件`；`gaps` 与体检提示里有同一句「跳过 …」；跑完权限还原、文件重新可读 |
| t10 | only_log | `tests/fixtures/in_only_log`（只有 `run.txt`）+ `tests/fixtures/log` | `status=success`、参数表 ≥2 行、`材料文件=1`、`gaps` 不含「没有可读材料」、未过项只有 `D01`（产物是五节，缺数据集与划分）、`与模型状态不符=true` |
| t11 | only_ms | `tests/fixtures/in_only_ms`（只有原稿）+ `tests/fixtures/onlyms` | evidence 判改稿态；finalize 退出 0；`status` 不是 `blocked`；产物是 `manuscript_revised.md`；`gaps` 或材料缺口写明「未提供配置与日志」；未过项 0 |
| t12 | rev_formula | `examples/case_revision` + `tests/fixtures/rev`（稿子里有 `$a_{v}=0.872$`） | `统计.公式 ≥1`、`体检.检查.E 公式渲染=true`、`preview.html` 有 `class="math"` 与 `data-src="a_{v}=0.872"`、未过项 0 |
| t13 | n2_repeat | `examples/case` + 同一输入的**两份不同措辞**产物（`sample_output` 与 `fixtures/gen2`） | 两次 finalize 都退出 0、都 `success`、未过项都 0、`统计.正文数字` 都 ≥20、两次 sha16 不同、参数行都是 10 |
| t14 | wet_lab | `examples/wet_lab`（湿实验材料）+ `tests/fixtures/wet` | evidence 退出 0、`mode=生成`、`files≥2`；finalize 退出 0、`六要素覆盖.覆盖` 含全部六类、`缺失` 为空、未过项 0、`status=success`、参数表 ≥20 行 |

## 夹具（都是夹具，不是正式案例答案）

| 路径 | 是什么 | 被谁用 |
|-|-|-|
| `examples/sample_output/` | 生成态的**示例输出**，同时是回归夹具（同一份文件，不重复存放） | t2–t5、t8、t13 |
| `tests/fixtures/rev/` | 改稿态夹具：`manuscript_revised.md` 带公式 `$a_{v}=0.872$`，配证据/参数/复核 | t6、t12 |
| `tests/fixtures/log/` | 只有日志时的最小产物（五节，数据集与划分一类明确写 ✘ 并进缺口） | t10 |
| `tests/fixtures/onlyms/` | 只有原稿时的改稿产物（原稿三节保留，补参数与复现两节） | t11 |
| `tests/fixtures/wet/` | 湿实验材料的产物：试剂批号与浓度、仪器型号、步骤与终止判据、样本量、对照组、复现与限制 | t14 |
| `tests/fixtures/gen2/` | 同一输入、不同措辞的第二份产物；`params.md` 与 `review.md` 复用 `sample_output/` 的（同一份输入，参数与缺口不变） | t13 |
| `tests/fixtures/in_only_log/` | 输入夹具：只有 `run.txt`，没有配置 | t10 |
| `tests/fixtures/in_only_ms/` | 输入夹具：只有 `manuscript.md`，没有配置与日志 | t11 |

这些目录只驱动回归，不参与平台提交，也不是任何案例的标准答案：它们由包内示例输入跑出来，
满足「六节齐、每个数字有证据行、体检 0 未过项」（`log` 按口径留一条 `D01`）。

## 文件预算带来的两处取舍

1. `in_only_log/` 与 `in_only_ms/` 里**没有放 `task.md`**：`run.py` 的 `SKIP_NAMES` 会跳过它，
   放进夹具也测不到任何分支，为守住包内 ≤50 文件上限省掉。
2. `tests/fixtures/gen` 已并入 `examples/sample_output/`：两者的四份产物逐字节相同，
   分两处存就是重复占文件数。改夹具时改 `examples/sample_output/`，测试随即生效。

## 改动流程

改 `run.py` 或 `scripts/audit.py` 后先跑 `python scripts/audit.py --self-test`
（验复核层能检出 12 类坏样本），再跑本文件（验两段式在十四种情形下的行为）。

## 与 `scripts/audit.py --self-test` 的分工

| 命令 | 测什么 |
|-|-|
| `scripts/audit.py --self-test` | 复核层本身：好样本 0 未过项、12 类坏样本各检出对应码 |
| `tests/run_cases.py` | 两段式的编排：无产物、正常、虚报、坏锚点、坏公式、改稿、空输入、重复运行、权限不足、只有日志、只有正文、改稿带公式、n=2 换稿复核、湿实验材料 |
