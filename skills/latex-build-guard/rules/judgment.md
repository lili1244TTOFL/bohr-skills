## 判断层：缺陷根因归类

脚本出候选与原文锚点；有判断文件用模型结论，没有则按每个码的首选根因代行，脚本再核。本节说明本包的判断项。

| 判断项 | 填什么 | 由谁核 |
|-|-|-|
| 每条缺陷属于哪类根因 | 从该条候选里选 1 个：标签冲突 / 引用断链 / 文献缺条 / 浮动体不合规 / 语法不闭合 / 素材缺失 / 章节层级 / 表格结构 / 模板缺项 / 冗余未引用 / 误报计数 | `run.py` 核 `value` 是否落在 `candidates` 内（`in_candidates`） |
| 这条判断的依据 | 该条 `snippet`（原文那一行）或 `detail` 里的**原文子串**，不改写 | `run.py` 核 `basis` 是否为原文子串（`basis_verbatim`） |

两种情形（`result.json.判断层.status`）：

| 情形 | 行为 | 判断层 `status` |
|-|-|-|
| 给了 `<输入目录>/judgments.json` | 用模型的 `decision` | `filled` |
| 没给 | 按该码 `candidates[0]`（首选根因）代行，`basis` 取现象原文片段，逐条 `status=provisional`、`filled_by=内置规则（代行）`；`fixed.tex`/`fixes.md`/`report.md` 照出，`gaps` 加「判断未提供，本条/本节由内置规则代行，调用方可按工作单升级」 | `provisional` |

流程：静态检查把每条缺陷写成 `--out/judgment_worksheet.md`（稳定 id `码@文件:行#序号`、现象、原文、候选根因）；模型按单填 `<输入目录>/judgments.json` 的 `items[{id,decision,basis,filled_by}]`；再跑同一条命令，`run.py` 读它并写进 `result.json` 的 `判断层`。

`判断层` 字段：

| 键 | 含义 |
|-|-|
| `unit` / `status` | 固定 `缺陷根因归类` / `filled`（判断来自 `judgments.json`）或 `provisional`（无判断文件，首选根因代行） |
| `n` / `filled` / `pending` / `provisional` | 总条数 / 有结论条数 / 无结论条数（代行时 0）/ 代行条数 |
| `source` | 读的是哪个 `judgments.json`，读不到就写「按各码首选根因代行（N 条）」 |
| `who_fills` / `who_checks` | 谁填（调用方模型）、谁核（`run.py`） |
| `items[]` | 每条含 `id`、`item`、`value`、`basis`、`filled_by`、`candidates`、`in_candidates`、`basis_verbatim`、`status`、`provisional` |

代行时 `value` 一定在候选内、`basis` 是现象原文片段，第三方可回 `fixed.tex` 与 `checks.json` 对账；`status`（success/partial）不因代行改变。
`judgments.json` 缺、坏、或 id 不在工作单内都不中断主路径：没覆盖的条按首选根因代行，多余的 id 记进 `skipped_ids`。
