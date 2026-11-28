## 判断层：哪些交给调用方模型

脚本准备候选与锚点，判断优先由调用方模型做；没有 `judgments.json` 时按规则结论代行，脚本再核结果。本节说明本包的判断项。

| 判断项 | 口径 |
|-|-|
| 这句含几条可判断真假的断言 | 并列与转折常含两条以上 |
| 每条的主语与关系是什么 | 关系词必须在原句里能找到 |

脚本给句子、候选关系词、字符区间；模型判拆分与主客；脚本核每条断言的文字是原句子串。

两种情形（`result.json.判断层.status`）：

| 情形 | 行为 | 判断层 `status` | 产物 |
|-|-|-|-|
| 给了 `<输入目录>/judgments.json` | 用模型给的 `assertions` | `filled` | 照旧 |
| 没给 | 按规则结论代行：未成断言的句子记 0 条断言并附原因原文（`value=[]`、`basis=原因`），逐条 `status=provisional` | `provisional` | `assertions.tsv`/`nanopubs.json`/`unresolved.md` 照出，`gaps` 加「判断未提供，本条/本节由内置规则代行，调用方可按工作单升级」 |

判断结果写进 `result.json` 的 `判断层` 字段：每条含 `item`（判断项）、`value`（结论）、`basis`（依据，必须是原句子串）、`filled_by`（模型名或 caller）、`status`（`filled`/`provisional`）、`provisional`。判断文件只覆盖一部分时，`status=filled`、未覆盖的条按规则代行并计入 `provisional`，`gaps` 同样记那句代行说明。
