# 质量检查判据（qc）

本文件是 `result.json` 里 `质量检查.criteria` 指向的判据清单，覆盖实际会出现的 9 个质检码（与 `run.py` 的 `QC_CATALOG` 及触发条件一致）。每条只判「能机械判真假」的东西，判不了的进人工确认。

## 一、九项质检码

| 码 | 触发条件（机械判定） | 处置 |
|-|-|-|
| `wide` | 断言分句超长度阈值：中文 >80 字、英文 >160 字符（`WIDE_CJK`/`WIDE_LATIN`） | 标 review，`status` 降 partial |
| `evidence_insufficient` | 关系词后无客体；或「主体→关系词→客体头部」窗口不足最小片段、未同时含关系词与客体头部 | 退回整分句并标 review |
| `relation_conflict` | 客体区又命中方向不同的关系词；或方向词与负向表述同现 | 取因果优先或句内最早命中，标 review |
| `subject_confusion` | 并列分句省略主语（继承前句）；关系词前无主体；主体以指代词开头；主体 >40 字 | 照原文记下并标 review |
| `source_missing` | `paper` / `authors` / `year` / `identifier` 任一缺失 | 写 `unknown` 并记 `gaps` |
| `cross_figure` | 断言引用图/表/公式（`figure_ref` 命中） | 标 review，提示回图表核对 |
| `assertion_evidence_conflict` | 原文是否定表述却按 `affirmed` 直读；或分句内含转折（两侧结论未分开） | 标 review，不按方向直读 |
| `negation_scope` | 否定词覆盖关系词 | `polarity=negated`，方向交人工 |
| `duplicate` | 归一主客后与同次运行的其他断言相同 | 标 `duplicate_of` 并合并计数 |

## 二、判不了的

以下情况一律进人工确认，不硬判：

- 指代消解（`it`、`this`、`该` 指哪一项）
- 语义等价（同义改写是否等值）
- 学术惯例与文体（被动/主动、时态选择）

## 三、状态口径

- 任一条断言带上述码 → `status=partial`，`gaps` 逐码给条数，明细逐条写进 `qc.md`
- 无质检码且七字段齐全 → `status=success`
- 正文可读但无受控关系词命中、产不出断言 → `status=undetermined`，逐句说明写进 `unresolved.md`
- 九项质检码与 `自查`（结构项 7 条）是两套口径：`自查.all_pass=true` 只说明产物结构可读回，不代表质检无标记

## 四、证据单位

`file:line` 或 `segment_id`（断言 id + 原文 `char_start/char_end`）。每条判据的结论都要能指回原文位置，指不回的写「位置待核」。
