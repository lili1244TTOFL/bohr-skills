# 示例输出（示例输出，非正式案例结果，也不是预制答案）

本目录是**示例输出**：不是正式案例结果，也不是预制答案。内容由包内 `examples/case` 跑
`run.py --stage evidence` → 调用方模型写四份产物 → `run.py --stage finalize` 得到，用来给读者看
「一份合格产物长什么样、体检怎么读」。换一个案例要按 `SKILL.md` 重写，不能照抄这里的段落。

这四份产物同时是 `tests/run_cases.py` 的生成态夹具（t2–t5、t8、t13 用它们驱动复核）；
夹具身份与每个案子测什么写在 `tests/README.md`。

## 复现

```bash
python run.py --stage evidence --input examples/case --work work --out out
# 把本目录的四份产物拷进 work/（Windows 用 copy，Linux/macOS 用 cp）
python run.py --stage finalize --input examples/case --work work --out out
```

## 文件

| 文件 | 是什么 | 谁写 |
|-|-|-|
| `methods_section.md` | 方法与实验章节成稿（六节，正文 1500 字以上） | 调用方模型 |
| `evidence.md` | 事实与来源映射（每个数字一行，来源落到 `文件:行号`） | 调用方模型 |
| `params.md` | 参数表（10 行，带单位、作用对象与来源） | 调用方模型 |
| `review.md` | 状态、六要素覆盖、材料缺口、冲突裁定、表外情形 | 调用方模型 |
| `result.json` | 脚本装配的结构化结果（一次运行的快照） | `run.py` |
| `体检.md` | 七组检查、成品内部对照、效率度量（同一次运行的快照） | `run.py` |

## 快照数字

| 项 | 值 |
|-|-|
| `status` | `success` |
| 未过项 | 0 |
| 证据行 | 30 |
| 参数行 | 10 |
| 稿子字符 | 2295 |
| 公式 | 3 |
| 效率度量·白模同任务字符数 | 5968 |
| 效率度量·本包字符数 | 2295 |
| 效率度量·字符比 | 0.385 |

`result.json` 与 `体检.md` 是一次运行的快照，耗时字段每次跑都不同；判「合格」看的是
`status` 与 `未过项`，不是耗时。`python tests\run_cases.py` 会用这四个产物重跑一遍并核这些数字。
