## 13 判断层：论断配文献

脚本只算候选与编号映射，**「这句由哪篇文献支撑」优先由调用方模型选**。没有判断文件时按候选最高分代行（见下），产物照出，只在判断层标明是代行。

| 判断项 | 填什么 | 由谁核 |
|-|-|-|
| 这句论断配哪篇文献 | `judgments.json` 的 `ids`（0 篇以上，取自该句候选；`[]` 表示该句不需要引用）；或按 `prompts/pass3_match.md` 写 pass3 文件走 `--match` | `run.py` 核 `ids` 是否在该句候选或库内（`in_candidates`）、`basis` 是否该句原文子串（`basis_verbatim`）；再由 `verify_sources.py` 核证据强弱、`check_pass3.py` 核 CITE 句不漏不重 |
| 凭什么配这篇 | `basis`：该句原文的逐字片段（`--match` 走文件自带依据词，不核逐字） | 同上 |

两种情形：

| 情形 | 行为 | 判断层 `status` | 产物 |
|-|-|-|-|
| 给了 `judgments.json`（或 `--match`） | 用模型的 `ids` | `filled` | 照旧 |
| 都没给 | 按候选最高分挂引用（0.30/0.18 分 H/M/L，无候选 `NONE`），逐条 `status=provisional`、`filled_by=内置规则（代行）` | `provisional` | 照出完整 `*_cited.docx` + 编号表 + 引用核验，`gaps` 加「判断未提供，本条/本节由内置规则代行，调用方可按工作单升级」 |

流程与落点：

1. 先跑一次（不给 `--match`、不给 `--judgments`），`--out/match_worklist.md` 出判断单：`uid`、章节、原句、候选（id / 分 / 命中词，另有低分候选条数）。
2. 模型按单写 `judgments.json`（缺省读稿件同目录那份，也可 `--judgments` 指路径）：`{"items":[{"uid","ids","basis","reason","filled_by"}]}`。
3. 再跑，`run.py` 按判断配文献、重排编号、插入 docx，其余核验照跑。

`判断层` 字段：

| 键 | 含义 |
|-|-|
| `unit` | 固定 `论断配文献` |
| `status` | `filled`（判断来自调用方）或 `provisional`（无判断文件，按候选最高分代行） |
| `n` / `filled` / `pending` | 需要模型选的句数（不含已有 `[n]` 的句）/ 有结论句数 / 无结论句数（代行时 `pending=0`） |
| `provisional` | 由内置候选分规则代行的句数 |
| `source` | 读的是哪个 `judgments.json` 或 `--match` 文件；都没有写「按候选最高分代行（N 条）」 |
| `exempt` | 稿件原有 `[n]` 已映射到库条目的句子（编号映射，不是选文献判断），列出来免得被当成漏判 |
| `items[]` | `id`（=uid）、`section`、`原文`、`候选`（前 3）、`候选全量`、`value`（选中的 id 或 `NONE`）、`basis`、`basis_source`、`filled_by`、`status`、`provisional`、`in_candidates`、`basis_verbatim`、`model_note` |

代行不是「假装模型选过」：`value` 就是候选最高分那条，`basis` 写清分数与命中词，`规则命中.match` 里逐句可核；模型给了判断就以判断为准。
