## 13 判断层：逐句改写判断

脚本只做四件事：切句、给每句的命中码（D01–D10）、给内置词面规则的建议、事后核验。**这一句改不改、怎么改，由调用方模型判**。内置的 10 条词面规则只是草案，不是结论。

| 判断项 | 填什么 | 由谁核 |
|-|-|-|
| 这一句改不改 | `judgments.json` 的 `decision`，取 `改写` / `保留` | `run.py` 核取值是否在这两个里（`in_candidates`） |
| 改成什么 | `decision=改写` 时给 `text`（改后整句），脚本按它逐句拼出 `polished.md`；`保留` 则原文不动 | `evaluate()` 核六项守恒（数字/单位/引用/图表/公式/否定）、强度（K02/K07）、术语、缩写、最小编辑（M01/M02） |
| 凭什么 | `basis` 必须是该句原文的逐字片段 | `run.py` 核 `basis_verbatim` |

流程与落点：

1. 先跑一次（不给 `--polished`、不给 `--judgments`），`--out/rewrite_worklist.md` 出判断单：`id`（`S段号-句号`）、句文本、命中码、规则建议。
2. 模型按单写 `judgments.json`：`{"items":[{"id","decision","text","basis","reason","filled_by"}]}`，`reason` 写判断理由。
3. 再跑，`run.py` 按判断拼 `polished.md`，写 `判断层`，其余核验一字不改地照跑。

`判断层` 字段：

| 键 | 含义 |
|-|-|
| `unit` | 固定 `逐句改写判断` |
| `status` | `filled`（判断来自调用方）或 `provisional`（无判断文件，内置规则代行） |
| `n` / `filled` / `pending` | 总句数 / 有结论句数 / 无结论句数（规则代行时 `pending=0`） |
| `provisional` | 由内置规则代行的句数 |
| `source` | 读的是哪个 `judgments.json`；整篇 `--polished` 时写「--polished 整篇」；都没有写「内置最小词面规则代行（N 条）」 |
| `by_decision` | `改写` / `保留` / `pending` 各几句 |
| `rules_available` | 内置词面规则条数（当前 10） |
| `items[]` | `id`、`段`、`句`、`原文`、`候选码`、`规则建议`、`value`、`basis`、`rewrite`、`model_note`、`filled_by`、`status`、`in_candidates`、`basis_verbatim`、`derived` |

三种入口的 `filled` 口径：

- `judgments.json`：逐句判断，`derived=false`。
- `--polished` 整篇：逐句「改写/保留」由改后稿与原文对齐推得，`derived=true`（改后稿是模型给的，改没改由脚本比出来）。
- 两者都没有：**内置规则代行**。按 `evaluate()` 对齐结果逐句填 `改写`（该句真的被词面规则改了，`rewrite` 给改文）或 `保留`，逐句 `status=provisional`、`filled_by=内置规则（代行）`；`polished.md` 照常出，判断层 `status=provisional`，`provisional` 记代行条数，`filled` 记有结论条数（此时 `pending=0`）。
