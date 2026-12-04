---
name: bilingual-paper-translator
description: 适用于把一份带文字层的科研论文翻成中英双语对照结果的场景：逐段对齐、术语锁定、数字与引用守恒、表外情形留痕。输入论文原文与可选术语表，输出 bilingual.md、work/review.md 与 result.json。不做 OCR，不做指代消解，不猜原文残缺处。
---

# 文献双语句对照翻译

## 0 谁做什么

你就是执行这个 Skill 的模型。译文、术语定名、这段像不像案例表里的某一行，全由你判。

脚本只做三件：**取材料**（切段切句、算字符区间、标角色、命中术语）、**体检**（数守恒项与异常，只报不拦）、**合并**（把你的译文叠成双语对照，原样搬，不改写）。脚本不下任何语义结论，也不替你填状态。

## 0.1 判断层：哪些判断由你做，写在哪

这一层交给你，脚本做不了也不许代做。

| 待判断的条目 | 你判什么 | 写成什么格式 | 由谁校验 |
|-|-|-|-|
| 每段译文 | 这一段的中文怎么写 | `work/targets.txt`，`### S001` + 译文正文 | 脚本数守恒项，不判通顺 |
| 术语定名（表外词） | 这个词译成什么，全篇统一 | 译名落进 `targets.txt`，定名理由写进 `work/review.md` 表外情形 | 脚本查前后是否一致（Q01） |
| 逐段比对 | 这段像案例表哪一行，照哪条做 | `work/review.md` 的「逐段比对」表，一行一段 | 脚本数行数，不判对错 |
| 表外情形 | 表里没有的情形怎么处理、依据是什么 | `work/review.md` 的「表外情形」表，四列齐全 | 脚本原样搬进成品，评审照原文看 |
| 自报状态 | 成品到哪一步，哪些没解决 | `work/review.md` 的「状态：success\|partial\|blocked」与「理由：」 | 脚本与体检对账，不一致只报；脚本另给 `建议状态`（体检最低值） |

没写 `work/review.md` 时 `status` 记 `blocked`：脚本不替你编一个状态。

## 1 用途

输入一份带文字层的论文（`.md` / `.txt` / 可抽文字的 PDF）与可选的 `glossary.md`，输出逐段双语对照，并留下每段的比对依据与表外情形。

| 产出 | 是什么 | 谁生成 |
|-|-|-|
| `bilingual.md` | 成品：每段原文与译文成对，段号一一对应，末节是逐段比对与表外情形 | 脚本合并，内容全是你的 |
| `work/review.md` | 你的工作记录：自报状态、逐段比对、表外情形 | 你写，脚本只读 |
| `work/targets.txt` | 你的逐段译文，按 `### S001` 标记 | 你写 |
| `result.json` | 三契约键 `阅读/解析结果`、`证据与边界`、`运行状态` + `checks`（体检）+ `表外情形` + `使用增益` | 脚本汇总 |
| `gain_metrics.json` / `gain_report.md` | 扁平指标与一页纸的增益报告（质量/效率/可验证性三节） | 脚本 |
| `verify.json` / `segments.json` / `translation_brief.md` | 体检明细、段结构、译前清单 | 脚本 |

## 2 适用条件

| 适合 | 不适合 |
|-|-|
| 有文字层的期刊论文、预印本、报告 | 扫描件：`status` 走 `blocked`，`gaps` 写缺文字层 |
| 单栏或双栏、有页眉页脚 | 图表为图片且无题注：只译题注，图内文字不猜 |
| 中英混排（中文段不动，英文段按表译） | 需要指代消解、需要补全残缺原文的任务 |

## 3 调用方式：五步

下面每条命令都在 Skill 目录下跑。平台运行时输入在 `/input`，中间产物写 `/app/work`，成品写 `/app/output`；本机跑就把这三个路径换成实际目录。

### 第 1 步 读题面全文

把输入目录里的 `task.md` 整篇读完，不跳节。记下三件事：要交什么、按什么评分、哪些不许做。题目要求的交付字段以题面为准，本文件只给默认形状。

### 第 2 步 跑取材料段

```bash
python run.py --stage evidence --input <输入目录> --work <中间目录> --out <输出目录>
```

成功时 stdout 长这样：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "segments": 19, "sentences": 39, "glossary_terms": 7, "evidence": "<work>/evidence.md"}
```

拿到 `evidence.md` 再往下。这一步不产出译文，也不判任何东西。

### 第 3 步 读三份材料

1. `work/evidence.md`：段表 + 逐段原文 + 句子边界 + 术语命中 + 要原样保留的记号。
2. `prompts/case_table.md`：22 条正反案例，编号 案例01–案例22，每条一个编号。
3. `prompts/parse_guide.md`：按 role 怎么处理、跨页怎么接、读不懂怎么办。

### 第 4 步 逐段比对，写两个文件

**每段先比对再译**：这段像 `case_table.md` 里哪一行？命中就按「正确做法」处理；一行都不像，就按原文与题面自己判。

写 `work/targets.txt`，每段一块：

```text
### S001
译文正文（可以有多个句子，也可以有多行）

### S002
…
```

段号必须覆盖 `evidence.md` 段表里的全部段，一段不缺。

写 `work/review.md`，三节，表头照抄：

```markdown
## 自报状态
状态：success|partial|blocked
理由：一句话，说明成品到哪一步、哪些段没把握
模型请求数：N        （可选；脚本读不到，写进来它才能算效率）
返工轮次：N          （可选；同上）

## 逐段比对
| 段号 | 比对结果 | 命中案例 | 处置 |
|-|-|-|-|
| S001 | 命中 | 案例01 标题压多个术语 | 按术语表逐词落译 |
| S015 | 表外 | — | 表体逐行译，表头沿用 |

## 表外情形
| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| S015 | 三行数值表，无表题 | 按行顺序译，不合并单元格 | 题面要求覆盖表头与表格内容 |
```

写不出「逐段比对」就说明没比对。哪些算表外、记几条由你定，可以是 0 条；0 条时在理由里写明「逐段比对 N 段，全部命中表内案例」。脚本只数你写了几条，不设门槛。

### 第 5 步 跑合并段，看体检，改到自洽

```bash
python run.py --stage finalize --input <输入目录> --work <中间目录> --out <输出目录>
```

stdout 里 `table_hit` 是命中表内的段数、`outside` 是表外段数、`problems` 是未确认的守恒问题数。成功时：

```json
{"ok": true, "status": "success", "segments": 19, "sentences": 39, "translated": 19, "residue": 0, "problems": 0, "table_hit": 18, "outside": 1, "term_rate": 1.0}
```

然后打开 `result.json` 看三处：

- `checks.problems` 与 `checks.未过项`：有 `num` / `cite` / `neg` / `hedge` / `term_consistency` 未过，回去改对应段的译文，重跑第 5 步。
- `运行状态.建议状态`：脚本按体检给出的最低状态。**你的 `status` 不许高于它**；确实不同意，就在 `review.md` 的理由里写明哪条不成立及依据。
- `体检.与模型状态不符`：`true` 说明你写了 `success` 但体检有未过项。改译文或降状态，二者必居其一。

改完必须重跑同一条命令，`status` 与 `体检` 跟着变才算改到。

### 3.1 执行模型较弱时：照单做，不靠自觉

执行模型较小或一次只能稳住一件事时，改用 `prompts/weak_model.md`。它把判断拆成三张单子：术语表、每段的数字/引用/编号、禁译清单。模型只做四步：抄单子 → 写「应有」→ 译 → 逐项打勾；末尾强制列 3 条没把握的地方。

实测（`deepseek-chat`，`examples/full` 19 段，各 2 次）：只给一句「按术语表译、保留数字」，数字从 46 掉到 34、引用从 8 掉到 5、4 条缺陷；照 `weak_model.md` 做，数字 46/46、引用 8/8、缺陷 0。差别在有没有把「要保住什么」写成可直接对照的单子。

## 4 输入输出

| 方向 | 内容 |
|-|-|
| 输入 | 原文文件（`--source` 可显式指定，不指定就在输入目录里找 `.md/.txt/.pdf`）；`glossary.md`（Markdown 表格，列：原文 / 译名 / 禁用译名）；可选 `case.json`（含 `output_contract`）；可选 `acknowledged.json`（人工确认豁免，带理由） |
| 输出 | `bilingual.md`、`result.json`、`verify.json`、`segments.json`、`translation_brief.md`、必要时 `retranslate.md`；中间件在 `--work` |

`result.json` 里可直接核的几处：

| 字段 | 给什么 |
|-|-|
| `status` / `status_reason` | 取自 `work/review.md` 的「状态：」一行；脚本不代判 |
| `运行状态.建议状态` | 脚本按体检算的最低状态；自报高于它时 `体检.与模型状态不符=true`，`gaps` 有一条 |
| `stats.efficiency` | `model_requests`、`rework_rounds`（从 `review.md` 自报读）、`segments`、`sentences`、`review_rows`、`manual_items`、`problems`、`segments_per_request`、`script_seconds`；缺自报记 null |
| `checks` | 六项守恒计数与未过项、`problems`、人工确认条数 |
| `体检` | 未确认的 Q 码数、同形残留段数、`与模型状态不符` |
| `表外情形` | 来源文件、条数、逐段比对的三项计数、原文表格 |
| `证据与边界` | 每段 `seg_id` + 句号 + 字符区间 + 页码，可回指原文 |
| `stats` | 段数、句数、覆盖率、跨页段、术语数、耗时 |

### 4.1 平台字段怎么回显

| 平台字段（题面「输出要求」） | 本包产物里的键 | 档位 |
|-|-|-|
| `case_id` | `result.json.case_id`，取自 `case.json` 的 `case_id`/`id`；没有 case.json 时取输入目录名 | `full` |
| 阅读/解析结果 | `result.json.阅读/解析结果`（段数、句数、译文段数、术语数、roles、成品路径） | `full` |
| 证据与边界 | `result.json.证据与边界`（anchors 每段字符区间、gaps、manual_check） | `full` |
| 运行状态 | `result.json.运行状态`（status 取自 `work/review.md`、reason、`状态校验`、handover） | `full` |
| output_contract | `result.json.output_contract` 逐字段回显，键名按 `case.json` 的 `output_contract` 原样，不猜同义词 | `full` |

### 4.2 检查码

体检只报不拦，命中不等于失败；`status` 由你按体检结果自报。

| 码 | 查什么 | 命中时写在哪 |
|-|-|-|
| `Q01` | 术语一致率 < 1（有段没用指定译名） | `checks.problems`、`checks.term_consistency.missed` |
| `Q02` | 段区间交叠/重复、覆盖率 < 1、外部译文段数 ≠ 原文段数 | `checks.problems` |
| `Q03` | 逐段数字多重集、否定计数、限定/模糊计数不相等 | `checks.problems`、`checks.num/neg/hedge` |
| `Q04` | 「数字+单位」配对不相等 | `checks.problems`、`checks.单位` |
| `Q05` | 出现术语表的禁用译名 | `checks.problems`、`checks.term_consistency.banned` |
| `Q06` | 图表编号、公式编号、行内公式未原样保留 | `checks.problems` |
| `E01` | 文字层缺失 | `异常处置`、`gaps` |
| `E02` | 扫描件模糊（乱码率高） | `异常处置`、`gaps` |
| `E03` | 公式与表格为图片 | `异常处置`、`gaps` |
| `E04` | 参考文献无法解析 | `异常处置`、`gaps` |
| `E05` | 原文残缺（段内无句末标点） | `异常处置`、`gaps` |
| `E06` | 语言混杂 | `异常处置`、`gaps` |

### 4.3 预算

题面给的额度：64 次模型请求、900 秒、单次回复 16384 token。脚本零模型请求。按 19 段算：

| 花在哪 | 请求数 | 说明 |
|-|-|-|
| 读题面 + 三份 prompt + evidence | 1 | 一次读完，不分次 |
| 写译文 | 2–3 | 一次写 8–10 段，`targets.txt` 分批追加 |
| 逐段比对与表外情形 | 1 | 与译文同一批写，不单独起请求 |
| 看体检、改一轮 | 2 | 只改命中段，不全文重写 |

合计 6–7 次，落在 64 次内。额度紧时先合并译文批次，不要退回规则代译。

## 5 异常处理

| 情况 | 脚本行为 | 你该做什么 |
|-|-|-|
| 没有可切分的原文 | `status=blocked` + `missing_input.md` | 报告缺文字层或路径错，不猜内容 |
| 没交 `targets.txt` | `status=blocked`，`gaps` 写缺哪几段 | 先跑第 2 步再写译文 |
| 没交 `review.md` | `status=blocked`，成品里标注「没有逐段比对记录」 | 写 `review.md` 再跑第 5 步 |
| 术语表缺失 | 照常出稿，`term_rate=null` | 自定译名并写进表外情形 |
| 体检查出未过项 | 只报不拦：`checks` 记数，`体检.与模型状态不符` 置 `true` | 改译文或降状态，二者必居其一 |
| 请求额度不够 | 与脚本无关（脚本零模型请求） | 按段批量译，一次写 20 段左右 |

## 6 自查

`prompts/selfcheck.md` 六条，逐条过。最短的三条：段数对得上、`体检.与模型状态不符` 是 `false`、`表外情形` 不是靠一句「无」糊过去。

## 7 限制

- 脚本查「有没有」，查不了「对不对」：`num3 cite1` 只说明这段有 3 个数字 1 个引用，不说明你译对了。
- 不做指代消解：`manual_check` 只给规则候选所指与上下文，最终指代由人确认。
- 不做 OCR、不补全残缺原文。
- 术语表外的定名由你负责，脚本只能事后发现前后不一致。
- `prompts/case_table.md` 里标「样例未复现」的几条只有判据没有实跑样例，照做可以，别声称测过。

## 8 维护

| 项 | 内容 |
|-|-|
| 版本 | `environment/resources.yaml` 的 `version`，当前 3.3.3；每次改动递增 |
| 更新方式 | 改 `run.py` 或 `prompts/` 后跑 `--stage evidence` 与 `--stage finalize` 两遍，`result.json` 的 `status` 与 `checks` 不变坏才保留 |
| 维护者 | 本 Skill 由参赛者维护；问题写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 已知限制 | 见 `docs/对比与边界.md` 的「边界」一节，与 `result.json.gaps` 同源 |

## 9 文件地图

| 想知道 | 看 |
|-|-|
| 正反案例与「表里没有的情形」 | `prompts/case_table.md` |
| 怎么读 `work/evidence.md`、按 role 怎么处理 | `prompts/parse_guide.md` |
| 交付前逐条自查 | `prompts/selfcheck.md` |
| 术语表格式、段号句号、未译标注、Q 码判定线 | `rules/conventions.md` |
| 哪些判断归模型、判在哪 | `rules/judgment.md` |
| 三条已定的裁决（状态归属、准备层、表外情形） | `rules/decisions.md` |
| 回译校验怎么做（改译文时用，可选） | `prompts/backtranslate.md` |
| 执行模型较弱时照单做（三张单子 + 强制列缺口） | `prompts/weak_model.md` |
| 调用命令与真实输出 | `examples/call.md` |
| 六项自查口径与两种样例的实测数 | `CHECK.md` |
| 与基础 Agent 的对照、边界、指标口径 | `docs/对比与边界.md` |
| 难翻词句的定译与依据 | `docs/difficult_terms.md` |
| 回归用例说明 | `tests/README.md` |
| 四个小输入（复现案例15/16/17/21） | `examples/mini/c15`、`c16`、`c17`、`c21` |
| 同输入对照怎么测 | `examples/baseline/measure.py` |
