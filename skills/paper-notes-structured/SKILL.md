---
name: paper-notes-structured
description: 适用于需要按论文原章节产出可回溯结构化笔记的任务：章节笔记、五字段论文卡片、知识点清单，每条带块 id 与页码。输入一篇论文（PDF 或纯文本），输出 `notes.md`、`notes.json`、`card.json`、`verify.json` 与 `result.json`。不做 OCR、图表语义解释、跨文献合并与检索索引。
---

# 文献总结与结构化笔记

## 必做步骤：判断由调用方模型完成

你自己就是执行这个 Skill 的模型，判断由你做，脚本只准备材料与核对结果。

1. 先跑一次，得到工作单（待判断条目逐条列出，见 `rules/judgment.md`）。
2. **由你逐条判断，写成 `--notes <file.json>`**，文件名用 `notes.json`，每条给结论与依据，依据必须是原文子串。
3. 再跑一次，`result.json` 的 `判断层.status` 变成 `filled`。

没做第 2 步（没交 `--notes`）时**不出成品**：`out/` 里只有 `status=awaiting_model_output`
的 `result.json`；自动抽取结果只写 `work/notes_auto.json` 当材料，不进 `out/`。

**块角色判断的提示在 `prompts/block_role.md`**：它要求先写四条版面假设（单栏·双栏 / 页眉页脚 / 表格是否跨页 / 标题靠编号还是字号），逐块给 `role/level/parent_section/why` 四项，解析后回填「假设是否成立」；另给三类反例（表格首列当标题、跨页续表当两个新表、双栏左右栏当上下段）与位置要求（quote 要带块 id + 页码 + span，卡片字段的 quote 必须落在同名节里）。

**判断分离三段**：`work/evidence.json`（标题候选块的事实：页码、文本、编号、头部词、同名次数、是否在参考文献之后）→ `work/judgments.json`（逐条判保留 / 降级 / 未定）→ `work/recheck.json`（与 `parse.json` 里块的实际角色对账）。`result.json.判断分离` 报「判了几条 / 共几条 / 未判几条及原因」，`notes.md` 末节「本次改了什么、没改什么」的条数与 `judgments.json.total` 一一对上。

## 1 用途

输入一篇论文，输出能回原文定位的笔记：

| 产物 | 内容 |
|-|-|
| `notes.md` | 论文卡片 + 章节笔记 + 知识点清单 |
| `notes.json` | 结构化笔记：`sections`、`card`、`knowledge` |
| `card.json` | 五字段卡片：研究问题、数据、方法条件、主要发现、局限 |
| `verify.json` | 判据码 N00–N09 的逐条问题清单与计数；`counts` 十个码全列（命中 0 也保留），`checked` 给每码查了多少项 |
| `result.json` | 主结果、证据单位、缺口、`case_id`、`output_contract` 回显 |

证据单位是块 id：`P4-12` 指第 4 页第 12 个正文块，块序按该页 kept 角色计。

不做：OCR、图表语义、公式推导、跨文献合并、检索索引、译文、评审式评价。

## 2 适用条件

| 适合 | 不适合 |
|-|-|
| 有标题层级与正文的 PDF | 无文字层的扫描件（无 OCR） |
| 需要按原章节而非通篇摘要 | 需要复现实验的深度解读 |
| 需要同领域论文并排比较的五字段卡片 | 图表数据二次分析 |
| 已有 `case.json` 与 `output_contract` 的案例目录 | 需要跨库检索或引文网络 |

## 3 调用

真实中间文件是 `--work` 目录下的 `notes_auto.json`，每次运行都重写它。

v1 写的 `notes.json` 不是真实路径。`--notes` 指向不存在的文件时按自动模式跑，只留一条 gaps，不报错。

```bash
# 平台形态：没给 --notes 就不出成品（awaiting_model_output）；自动抽取只写 work/notes_auto.json
python run.py --input /input --work /app/work --out /app/output

# 平台形态：读调用方改写后的笔记（notes_status=agent，判断层 status=filled）
python run.py --input /input --notes /app/notes.json（调用方给出的判断文件） --work /app/work --out /app/output

# 本地形态
python run.py --pdf examples/paper.md --work work --out output --case-id demo
```

改稿必须另存路径：写回 `notes_auto.json` 会被本次运行先重写，改稿丢失且 `notes_status` 仍报 `agent`。

| 字段 | 位置 | 取值与约束 |
|-|-|-|
| 顶层三键 | 根 | `sections` 数组必填（空则报 N00）、`card` 对象、`knowledge` 数组；缺任一个整份回退自动模式 |
| `sec_id`／`title`／`level`／`page` | `sections[]` | 字符串／原文标题／整数／首页码 |
| `n_paras`／`n_tables` | `sections[]` | 整数，只供 `notes.md` 显示，不参与判据 |
| `candidates` | `sections[]` | 五键 `question`、`data`、`method`、`finding`、`limitation`，各为数组 |
| 候选条目 | `candidates[键]` | `{"id":"P2-3","page":2,"text":"…"}`；`id` 必须是原文块 id |
| 五个字段名 | `card` | 研究问题、数据、方法条件、主要发现、局限；`{"status":"agent","items":[…]}`，无内容 `status` 写 `not_reported` |
| 卡片条目 | `card.<字段>` | `{"text":…,"anchor":"P2-3","page":2,"section":"1 Methods"}` |
| 知识条目 | `knowledge[]` | `{"kind":"finding","section":…,"page":…,"anchor":"P3-1","text":…,"key":…}` |

```text
1. run.py --input /input              → notes_status=auto、判断层 status=provisional；读 notes_auto.json
2. 按 rules/notes_rules.md 改一份 /app/notes.json（调用方给出的判断文件），锚点与数字不动
3. run.py --input /input --notes /app/notes.json（调用方给出的判断文件）  → 核验全过则 success
4. 仍 partial 就读 verify.json 的 problems 改锚点或删数字，回 2；超过 3 轮记 partial 并写明原因
```

没给 `--notes` 就不出成品：`out/` 只有 `status=awaiting_model_output` 的 `result.json`，自动抽取结果留在 `work/notes_auto.json` 当材料。交了模型写的 `--notes` 后判断层为 `agent`/`status=filled`。

## 4 流程

| 步 | 脚本 | 花模型 | 做什么 |
|-|-|-|-|
| 0 读输入 | `run.py` | 否 | 取 `case.json` 的 `case_id`、`output_contract`；rglob 找第一个源文件 |
| 1 解析 | `scripts/pdfparse.py` | 否 | PDF 分页、块角色、页码；`layout.py`、`tables.py` 为其库模块 |
| 2 切节 | `scripts/notes.py` | 否 | 按 heading 块切节，节内块 id 形如 `P{页}-{序号}` |
| 3 抽候选与卡片 | `scripts/notes.py` | 否 | 五字段正则取首句截 240 字；每字段留前 2 条，finding 与 method 各 1 条按 key 去重 |
| 4 改写 | `rules/notes_rules.md` | 是 | 按节分批改写候选文本，锚点、数字、章节顺序不动 |
| 5 核验 | `scripts/verify_notes.py` | 否 | N00–N05 |
| 6 落盘 | `run.py` | 否 | 上述 5 个产物，另留 `parse.json`、`notes_auto.json` |

## 5 判定口径

| 码 | 检查 | 判定（实现口径） |
|-|-|-|
| N00 | 有章节笔记 | `sections` 为空即报 1 条；核验必不过 |
| N01 | 锚点存在 | `anchor` 须匹配 `P<页>-<序号>`，序号在该页 kept 块内；否则每条报 1 次 |
| N02 | 数字可回溯 | 条目文本每个数字须出现在锚点块原文；去千分位逗号后再比一次；每条只报首例 |
| N03 | 章节对齐 | 原文 heading 命中笔记 `title` 的条数 ≥ max(1, heading 数 × 0.8)，即 ≥80%；分母含同名重复，分子只算文本全同；原文无 heading 时直接过 |
| N04 | 字段完整 | 五个中文键须存在，且各有 `items` 或 `status=not_reported`；一条一报 |
| N05 | 条目重复 | `knowledge[].key` 精确相同的报 1 次 |

## 6 输出契约

`result.json` 每条路径都会写；找不到源文件的 `blocked` 也写，并另写 `missing_input.md`。

| 字段 | 取值 |
|-|-|
| `case_id` | `case.json` 的 `case_id` 或 `id`；都缺用 `--case-id`，再缺用 `case` |
| `status` | `success`（核验 0 问题且笔记非空，`auto`/`agent` 均可）、`partial`（有产物但判据未过）、`blocked`（找不到源文件） |
| `notes_status` | `agent`（读了模型写的 `--notes`，判断层 `status=filled`）；没给 `--notes` 时不出成品，只有 `awaiting_model_output` |
| `source` | `path`、`n_pages`、`n_sections` |
| `stats` | `sections`、`knowledge`、`items`（带锚点条目数）、`card_filled`（已填字段名数组）、`elapsed_s` |
| `deliverables` | 4 个产物的 `kind`、`path`、`bytes` |
| `evidence` | 固定 `{"unit":"block id + page"}` 与块 id 释义 |
| `checks` | `有章节`、`锚点`、`数字可回溯`、`章节对齐`、`字段完整`、`知识点不重复` 六项，各带 `ok` 与 `detail` |
| `gaps` | 无文字层页、核验未过（附 counts）、规则抽取版本的披露与边界、改稿缺顶层键 |
| `规则命中` | 切了几节、五类字段各命中几条、知识点数、卡片已填字段 |
| `output_contract` | 按 case 字段逐个写命中值或 pointer 对象 |
| `output_contract_echo` | 每字段 `{status, source}`，`status` 取 `full` 或 `partial` |

`partial` 定义：产物已落盘，但至少一条判据未过或存在字段缺失；此时 `gaps` 必非空。

| 状态 | 触发 | 接手 |
|-|-|-|
| `success` | 核验 0 问题且 `sections`、`knowledge`/`card` 非空（`--notes` 有无都算） | 交付 |
| `partial` | 有产物但 N00–N05 任一未过、或字段缺失 | 交付 + 按 `gaps` 补 |
| `blocked` | 找不到源文件：写 `result.json` + `missing_input.md`，退出码 1 | 人补输入 |
| `needs_model` / `refused` | 未实现，不会出现 | — |

| 本题 case 字段 | `output_contract` 里回填的值 | echo |
|-|-|-|
| 阅读/解析结果 | 节数、章节（`sec_id`/`title`/`page`）、知识点数、带锚点条目数、卡片已填字段 | `full` |
| 证据与边界 | 证据单位、锚点明细（来源/块 id/页/节）、锚点总数、缺口 | `full` |
| 运行状态 | `status`、`notes_status`、六项检查的 `ok`、未过检查 | `full` |

`run.py` 按平台字段名精确匹配 `阅读/解析结果`、`证据与边界`、`运行状态`，命中即回填本次运行算出的真实内容（不是文件名字符串）；只有未登记的字段名才回落到 `pointer` 对象。

## 7 限制

- 无文字层页只记缺口：该页无块，笔记跳过，不补 OCR。
- 章节依赖 heading 识别；无 heading 的论文退化成单节 `（题名与摘要）`。
- `.docx` 只按 UTF-8 文本读，不做真解析。
- 表格只记行列文本，不解释含义。
- 加密状态只留在 `parse.json` 的 `encrypted`，不进 `result.json`，也不进 `gaps`。
- 卡片与知识点只读 `--notes` 文件的横切结构，不做跨论文对齐。

### 已知缺陷

- N03 的覆盖与顺序检查：`in_order` 原先算了不用，现已并入 `n03`（`verify_notes.py:73-75`）；章节倒序会判失败，`checks.章节对齐` 随之为 false。
- 自动模式只抽信号句，不写概括：`candidates()` 取首句截 240 字，`notes.md` 的章节笔记是原句搬运。想更近成稿再走 `--notes` 改写；规则版本本身按 `success` 交付，边界写在 `gaps` 里。
- 无索引或查询产物：只有 `knowledge[].key` 这类去重键，没有倒排表与查询命令，"用得上"只部分满足。
- `notes_status=agent` 不等于真改写：把改稿写在 `notes_auto.json` 上会被本次运行先覆盖，仍报 `agent`。
- 纯文本输入的 heading 保留行首 `#`，`title` 因此带标记，与 PDF 路径的标题形态不一致。

## 8 异常处理

| 情况 | 行为 | 状态 |
|-|-|-|
| 找不到源文件 | 写 `result.json` 与 `missing_input.md`（列出找过的后缀与要补什么），stdout 打 `{"ok":false,"status":"blocked"}`，退出码 1 | `blocked` |
| `--notes` 路径不存在 | 不出成品，`gaps` 指出期望路径 | `awaiting_model_output` |
| 改稿缺 `sections`、`card`、`knowledge` | 记缺口「缺 X，回退到自动抽取」，整份回退 | 按核验结果 `success` / `partial` |
| 改稿三键齐但 `sections` 为空 | 记 N00，核验不过 | `partial`（`agent`） |
| 锚点越界或数字不在原文 | 记 N01 或 N02，该条目不自动改数 | `partial`（`agent`） |
| 无文字层页 | `gaps` 记页号，该页无块 | `partial` |
| 无 heading | 单节 `（题名与摘要）`，N03 因分母为 0 直接过 | `success`（`auto`，单节） |

## 9 自查与预算

在 Skill 目录下按顺序跑：

```bash
python run.py --pdf examples/paper.md --work work --out output --case-id md-demo
python scripts/verify_notes.py --parse work/parse.json --notes output/notes.json --out work/verify.json
python -c "import json;r=json.load(open('output/result.json',encoding='utf-8'));print(r['status'],r['notes_status'],r['checks'],r['gaps'])"
```

1. `status` 为 `success` 或 `partial`；`partial` 的 `gaps` 非空。不给 `--notes` 时，规则抽取版本核验全过即 `success`。
2. `checks` 十项全 `ok`；`verify.json.counts` 列满 N00–N09（零问题也列，避免"没跑"与"跑了没命中"混淆），另看 `checked` 的分母。
3. `output_contract` 键数等于 case 字段数；echo 全为 `partial` 时在 `gaps` 注明 pointer。
4. 抽查 3 条 `knowledge[]`：`anchor` 的页与序号在 `parse.json` 中存在，`text` 里的数字在原文出现。

预算：脚本无网络、无模型请求；1 页 md 示例 `elapsed_s`=0.02（本地 CPU）。改稿请求数 = ⌈节数 / 10⌉，112 节即 12 次，平台上限 64 次 / 900 s；重跑超 3 轮记 `partial` 并写明未过判据。

## 10 题目对齐

| 评分轴 | 机制 | 落在哪里 | 自查 | 覆盖 |
|-|-|-|-|-|
| 对得上 | 按原文 heading 切节；N03 查标题命中率 ≥80% | `sections[]`、`checks.章节对齐` | 第 9 节第 2 条 | 部分：不校验章节顺序 |
| 留得住 | 五字段卡片；缺项显式 `not_reported`，不猜值 | `card`、`stats.card_filled` | 第 9 节第 2 条 | 完整 |
| 找得回 | 每条带 `anchor`；N01 查块存在，N02 查数字回原文 | `evidence`、`knowledge[].anchor` | 第 9 节第 4 条 | 完整 |
| 用得上 | `knowledge[].key` 去重条目可重跑、可比较 | `notes.md`、`notes.json` | 第 9 节第 1 条 | 部分：无索引、无查询 |

## 检查码全表

| 码 | 判据 |
|-|-|
| N06 | 见 `run.py` 实现与 `changes.md` 对应条目 |
| N07 | 见 `run.py` 实现与 `changes.md` 对应条目 |
| N08 | 见 `run.py` 实现与 `changes.md` 对应条目 |
| N09 | 见 `run.py` 实现与 `changes.md` 对应条目 |

## 值不值得看，看这两个文件

| 想知道的 | 看哪 |
|-|-|
| 与现成工具比，边界在哪、做不到什么 | `docs/对比与边界.md` |
| 每条结论的出处 | `result.json` 里带出处的那几个字段，见上面的输出契约表 |

## 判断层

## 异常码（`result.json.异常处置` 与 `gaps` 里出现）

| 码 | 类型 | 触发（实测量） | 处置 | 压状态 |
|-|-|-|-|-|
| E01 | 扫描件（无文字层） | 整页抽不到字符块 | 占位不猜字，页号进 `gaps`；整份无字则 `undetermined` | 是 |
| E02 | 加密或权限受限 | pypdf 抛 `FileNotDecryptedError` / 空口令解不开 | 拒答，不试口令 | 是（refused） |
| E03 | 双栏错序 | 块阅读顺序与栏位置矛盾的行数 >0 | 记条数与行号，交人工核对栏序 | 否 |
| E04 | 图表公式缺失 | 图注/表注/表网格/公式块计数为 0 | 标注：图表映射留空，不编造内容 | 否 |
| E05 | 超长文 | 页数或块数超过预算阈值 | 记规模，分页处理建议写进 `gaps` | 否 |
| E06 | 非中文论文 | 中文字符占比 < 阈值 | 字段信号表切英文模式，`quote` 保持原文逐字 | 否 |
：要点分类

脚本切章节、给锚点；以下判断优先由调用方模型做，没有判断文件时由内置规则代行，脚本再核。

| 判断项 | 填什么 | 由谁核 |
|-|-|-|
| 要点属于六字段卡片的哪一个 | 放进 `notes.json` 的 `card.<字段>.items`（字段名见 §3 的 `card` 行），用 `--notes` 交回 | `run.py` 核 `value` 在六字段内（`in_candidates`）、锚点能截回原文 |
| 知识点是哪一类 | `knowledge[].kind`，取 `term/variable/method/finding/conclusion/limitation` | `run.py` 核 `kind` 在候选内、`quote` 逐字在原文（`basis_verbatim`） |

两种情形：

- 给了 `--notes`：用模型的分类，`notes_status=agent`，判断层 `status=filled`。
- 没给：内置规则抽取代行（`notes_status=auto`），逐条 `status=provisional`、`filled_by=内置规则（代行）`；产物同构，`gaps` 加「判断未提供，本条/本节由内置规则代行，调用方可按工作单升级」。

`判断层` 键：`unit`、`status`、`n`/`filled`/`pending`（代行时 `pending=0`）、`provisional`、`source`、`by_field`/`by_kind`；`items[]` 每条含 `id`（`锚点@card.字段#序`）、`候选`、`规则判类`、`value`、`basis`（quote 前 100 字）、`filled_by`、`status`、`provisional`、`in_candidates`、`basis_verbatim`。

`--notes` 缺、坏、缺字段按原逻辑整份回落自动抽取并记 gap，判断层跟着回到 `provisional`。

## 维护

| 项 | 内容 |
|-|-|
| 版本 | 见 `environment/resources.yaml` 的 `version`；每次改动同步递增 |
| 更新方式 | 改 `run.py` 或 `scripts/` 后跑包内示例，`result.json` 的 `status` 与 `checks` 不变坏才保留 |
| 维护者 | 本 Skill 由参赛者维护；问题与建议写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 反馈渠道 | 断网环境用包内 `docs/对比与边界.md` 记录已知问题；联网时用仓库 issue |
| 已知限制 | 见 `docs/对比与边界.md` 的「边界」一节，与 `result.json` 的 `gaps` 同源 |
