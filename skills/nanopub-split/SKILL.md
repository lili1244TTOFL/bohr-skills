---
name: nanopub-split
description: 适用于把论文段落拆成可判断真假的科研断言并绑定证据的场景：输入正文与来源元数据，输出 nanopubs.json、assertions.tsv 与 result.json，每条断言带最小证据片段与原文行列区间。不做 OCR、不做联网核验。
---

# 断言拆解与证据绑定

## 必做步骤：判断由调用方模型完成

你自己就是执行这个 Skill 的模型，判断由你做，脚本只准备材料与核对结果。

1. 先跑一次，得到工作单（待判断条目逐条列出，见 `rules/judgment.md`）。
2. **由你逐条判断，写成 输入目录下的 `judgments.json`**，文件名用 `judgments.json`，每条给结论与依据，依据必须是原文子串。
3. 再跑一次，`result.json` 的 `判断层.status` 变成 `filled`。

没做第 2 步（没写 `judgments.json`）时**不出成品**：`out/` 里只有 `status=awaiting_model_output`
的 `result.json` 与 `missing_judgments.md`。断言由你判，规则只出候选句。

**断言回填校验的提示在 `prompts/assertion_backcheck.md`**：它把守恒项（主体／客体／否定／数值／限定）从「片段里有没有」改成「在不在同一位置」，并给三类位置漂移的例子（客体前置、否定换位、数值串位）；每条 fact 必须给主体位置／关系词位置／客体位置三个整数，任一取 -1 就判「未定」。

**判断分离三段**：`work/evidence.json`（每条断言的三元组回填证据片段的字符位置）→ `输入目录 judgments.json`（逐条判位置一致／位置漂移／未定）→ `work/recheck.json`（漂移写进 `unresolved.md` 的「位置漂移清单」并对账）。`result.json.判断分离` 报「判了几条 / 共几条 / 未判几条及原因」与位置漂移条数、回填一致条数；`unresolved.md` 末节「本次改了什么、没改什么」的条数与 `judgments.json.total` 一一对上。

## 1 用途

把论文正文拆成一条条**单独可判断真假**的断言，每条绑一个最小证据片段与原文位置，导出成机器可读结构。

| 产物 | 内容 |
|-|-|
| `nanopubs.json` | 断言数组 + 来源元数据 + 统计 |
| `assertions.tsv` | 表格形态：id、主体、关系、客体、行号、字符区间、置信度 |
| `result.json` | 题面三个契约字段平铺到顶层 |

不做：OCR、联网核验、图表内文字抽取、跨论文去重。

## 2 适用条件

| 适合 | 不适合 |
|-|-|
| 有文本层的正文（.md / .txt） | 扫描版 PDF |
| 结论句含显式关系词（提高、采用、导致…） | 全靠推论、无显式关系的段落 |
| 需要逐条核对断言与证据 | 需要读懂图表 |

## 3 调用

```bash
python run.py --input /input --work /app/work --out /app/output
python run.py --input examples/case --work work --out output --case-id np-demo
```

退出码：0 正常（`status` 可能为 `partial`）；1 材料缺失（`blocked`，仍写 `result.json` 与 `missing_input.md`）。

## 4 流程

| 步 | 做什么 |
|-|-|
| 1 读材料 | 找 `manuscript*.md` 或任意 `.md/.txt`；读 `case.json` 取 paper/authors/year/doi |
| 2 切句 | 按 `。！？；` 与换行切分，保留全文字符偏移 |
| 3 判关系 | 命中 `run.py` 的 `RELATIONS` 才成为断言；因果类优先，其余取句内最早命中 |
| 3b 拆长句 | 命中关系但超过长度阈值的句子，先按「；，、and」分句切成 ≤阈值的块，逐块再判关系词；切不出仍标 `review` |
| 4 拆主客 | 转述前缀（作者认为/结果显示/...）进 `attribution`；主体取关系词前并去掉话语标记与系动词；客体取关系词后 |
| 5 绑证据 | 证据取「主体→客体」连续窗口，不取整句；记 `line`、`char_start`、`char_end`，方法记作 `attribution+subject-object-window` |
| 6 导四份 | `nanopubs.json`、`assertions.tsv`、`unresolved.md`、`result.json` |

## 5 判定口径

| 情形 | 判定 |
|-|-|
| 句子无关系词 | 不生成断言，计入 `skipped`，逐句写进 `unresolved.md`；覆盖率随之下降 |
| 断言超过长度阈值（中文 80 字 / 英文 160 字） | 先按分句切分（步 3b）；切完仍超才标 `review=断言过宽，需拆细`，置信度降为 medium |
| 正文找不到 | `status=blocked`，写 `result.json` 与 `missing_input.md` 后退出 1 |
| 来源字段缺失 | 写 `unknown`，不编造，并进 `gaps` |
| 同一句多个关系词 | 因果类优先，其余取句内最早命中；另记 `confidence_basis` |
| 转述前缀 | 单独记 `attribution`，不并进 `subject` |

`status` 取值：`success`（有断言且无过宽）、`partial`（有断言但有过宽或缺口；或断言 0 条但有 `unresolved.md`）、`blocked`（无正文）。

`coverage` = 成断言的**句子数** / 句子总数（一条长句切出多条断言时不会超过 1）。

## 6 输出契约

| 字段 | 内容 |
|-|-|
| `case_id` | 取自 `case.json`，缺失时用输入目录名；写进 `result.json` 顶层 |
| `阅读/解析结果` | 断言条数、覆盖率、逐条 `{id, subject, relation, object}` |
| `证据与边界` | 逐条 `{quote, line, char_start, char_end}`、待复核条数、缺口 |
| `运行状态` | `{status, reason, assertions, n_gaps}` |
| `output_contract` | 三个平台字段装上面的真实内容；`output_contract_echo` 逐键记 `full`/`partial` |
| `evidence.items` | 每条断言的 id 与三处位置 |
| `uncertainty` | 与 `gaps` 相同，列需人工确认的项 |
| `规则命中` | 关系词命中分布、切分记录（原句/切块数/规则）、未命中句子数 |

`nanopubs.json` 里另有 `unresolved`（未成断言的句子原文数组）与同一份 `规则命中`；`unresolved.md` 是人读版，逐句说明为什么没成断言。

`case.json` 里 `output_contract` 的键逐个回显：认得的写真实内容，认不得的置 `null` 并记入 `gaps`，不猜。

单条断言的字段：`id`、`identifier`（`np:` + 12 位哈希）、`assertion`、`subject`、`relation`、`object`、`attribution`、`confidence`、`confidence_basis`、`review`、`evidence`（`quote`/`line`/`char_start`/`char_end`/`object_head`/`method`）、`source`。七项齐全才进 `assertions`，缺项写 `gaps`。

`阅读/解析结果.items[]` 逐条回填这七项对应的键位（`assertion`、`subject`+`relation`、`evidence.quote`、
`evidence.line/char_start/char_end`、`source`、`confidence_basis`、`identifier`），并给
`items_field_map`（字段 → 键位）与 `evidence.quote_chars`/`object_head`。这样
`质量指标.traceability.fields_checked` 声称查过的每一项都能在 `items` 里看到，`complete_rate`
不是空口无凭。`complete_rate` 的分母含断言七字段**加**文档级来源元数据六字段
（`paper`/`authors`/`year`/`identifier`/`version`/`license`），`license` 空着会把它拉低，不再报 1.0；
只看断言七字段时读 `assertion_rate`，两个口径与 `complete_rate_口径` 一并落在 `traceability` 里。

**最小证据片段**：`evidence.quote` 取「主体尾部（≤40 字符）→ 关系词 → 客体头部（≤28 字符）」的连续窗口，
不含整个客体从句（完整客体在 `object` 字段）。实测 `mean_quote_chars` 从 104.9 降到 62.7，
14 条里 11 条短于原断言；窗口不足最小片段或未同时含关系词与客体头部时退回整分句，并记
`evidence_insufficient`。

**白模对照**：`result.json.baseline` 给同输入白模产物的逐项差（`{指标, 白模, 本 Skill, 方向, 差}`）与一句
结论。默认读 `examples/baseline/index.json`，只在本次输入的 `sha1` 与记录一致时才对照；也可用
`--baseline <白模 result.json 或目录>` 显式指定。指标带方向（证据片段越低越好，其余越高越好，
断言条数与断言长度判中性），不把"条数多"当增益。

## 7 限制

- 关系词表只覆盖常见科研动词；`RELATIONS` 在 `run.py` 里，`rules/relations.md` 是人读副本，改词表要改代码并同步该文件。
- 不做指代消解：主体若是"该结果""上述方法"，会照原文记下来，标为待确认。
- 证据是「主体→客体」窗口，不是子句级；长句切分只在过宽时发生，切完客体仍可能带上并列分句，需人工收窄。
- 长句切分按「；，、and」找切点，不做句法分析；切完仍超阈值才标 `wide` 交人工。
- 不判断断言的真假，只保证它可判断、可回指。

## 8 异常处理

| 情况 | 行为 | 状态 |
|-|-|-|
| 无正文文件 | 写 `result.json` 与 `missing_input.md`，退出 1 | `blocked` |
| 正文无显式关系句 | 断言 0 条，交 `unresolved.md` 逐句说明，`gaps` 记明 | `partial` |
| `case.json` 缺来源字段 | 写 `unknown`，进 `gaps` | `partial` |
| 断言过宽（切分后仍超阈值） | 标 `review`，`uncertainty` 列出 | `partial` |
| 过长句已切分 | 逐条记 `规则命中.切分`，`gaps` 记明多出几条 | 不压状态 |

## 9 自查与预算

```bash
python run.py --input examples/case --work work --out output --case-id np-demo
python -c "import json;r=json.load(open('output/result.json'));print(r['运行状态'],r['阅读/解析结果'])"
```

1. 每条断言的 `evidence.quote` 能在正文里按 `char_start/char_end` 截出。
2. `assertions.tsv` 行数 = 断言数 + 1。
3. `gaps` 与 `uncertainty` 一致；`unresolved.md` 的未命中句数等于 `stats.skipped`。
4. 换一篇正文重跑，覆盖率应随文本变化。
5. 拿一段超长句（无分号、>80 字）跑一遍：应出现 `规则命中.切分`，`wide` 归零。

**自查范围 = 结构项 7 条**（证据可截出、七字段齐全、id/identifier 唯一、TSV 行数、unresolved 行数、result.json 契约键、run_digest），结果写 `result.json.自查.范围`；**不含**《质量检查》的 9 个质检码（`wide`/`evidence_insufficient`/`relation_conflict`/`subject_confusion`/`source_missing`/`cross_figure`/`assertion_evidence_conflict`/`negation_scope`/`duplicate`，判据见 `rules/qc.md`）。因此 `自查.all_pass=true` 与 `质量检查.flagged>0` 可以同时成立，后者已使 `status=partial`。

预算：零模型请求，纯本地处理；单篇 10 KB 正文为毫秒级。

## 10 题目对齐

| 关注点 | 机制 | 落在哪 |
|-|-|-|
| 拆得细 | 一句一断言，只承一个关系；过宽先按分句切，切完仍超才标待拆细 | `assertions[].review`、`规则命中.切分` |
| 对得上 | 证据取主体→客体窗口，另记转述前缀与置信度依据 | `evidence.quote`、`attribution`、`confidence_basis` |
| 追得回 | 断言→证据→paper/authors/year/doi 链路 | `source` 字段 |
| 读得懂 | JSON + TSV 双导出，字段固定；未成断言的句子另出 `unresolved.md` | `nanopubs.json`、`assertions.tsv`、`unresolved.md` |

## 契约字段映射（字段 → 产物 → 完整度）

| 字段 | 产物 | 完整度 |
|-|-|-|
| 阅读/解析结果 | `result.json` 的 `阅读/解析结果`：条数、覆盖率、逐条三元组 | full：来自本次运行的断言数组 |
| 证据与边界 | `result.json` 的 `证据与边界`：逐条 quote 与字符区间、待复核数、gaps | full：每条 quote 可按区间截出 |
| 运行状态 | `result.json` 的 `运行状态`：status + reason | full：success / partial / blocked |

`case.json` 给了 `output_contract` 就逐键回显真实内容；没给时仍输出上面三项。

## 值不值得看，看这两个文件

| 想知道的 | 看哪 |
|-|-|
| 与现成工具比，边界在哪、做不到什么 | `docs/对比与边界.md` |
| 每条结论的出处 | `result.json` 里带出处的那几个字段，见上面的输出契约表 |

## 判断

## 资源

| 文件 | 用途 |
|-|-|
| `rules/vocab.json` | 受控关系词表与触发词；规则只按它给候选，能不能成断言由你判 |
| `rules/relations.md`、`rules/qc.md` | 关系白名单与质检码口径 |
| `prompts/assertion_backcheck.md` | 逐句判定的操作单（拆几条、主客、证据片段） |
| `scripts/make_judgment_batch.py` | 生成待判批次；`scripts/apply_batch.py` | 回填与位置核验 |
层

拆分、匹配、分组、改写、归类这类判断由调用方模型做；脚本只准备候选、核验结果。
字段、填写格式、核验码与示例见 `rules/judgment.md`。

## 脚本清单

| 脚本 | 作用 |
|-|-|
| `scripts/apply_batch.py` | 见同目录实现与调用处的参数说明 |
| `scripts/make_judgment_batch.py` | 见同目录实现与调用处的参数说明 |

## 维护

| 项 | 内容 |
|-|-|
| 版本 | 见 `environment/resources.yaml` 的 `version`；每次改动同步递增 |
| 更新方式 | 改 `run.py` 或 `scripts/` 后跑包内示例，`result.json` 的 `status` 与 `checks` 不变坏才保留 |
| 维护者 | 本 Skill 由参赛者维护；问题与建议写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 反馈渠道 | 断网环境用包内 `docs/对比与边界.md` 记录已知问题；联网时用仓库 issue |
| 已知限制 | 见 `docs/对比与边界.md` 的「边界」一节，与 `result.json` 的 `gaps` 同源 |

## 12 模型通路实测补充（2026-12-02，独立会话跑出的口径）

这一节是拿一份没读过本包的会话实跑后补的，补的都是「说明书没说、只能猜」的地方。
上面各节的规则不变，冲突时以本节为准。

### 12.1 退出码

| 退出码 | 含义 |
|-|-|
| 0 | 出了成品（status 看 `result.json`） |
| 1 | 输入缺失 / 判定文件不合 schema |
| 2 | `awaiting_model_output`：还没写 `judgments.json`。**这是正常中间态，不是报错** |

### 12.2 判定文件写在哪

按优先级找：`--judgments <路径>` > `<输入目录>/judgments.json` > `work/judgments.json`。
题面若要求「只写 work/out」，就写 `work/judgments.json`；两种都被认。

### 12.3 `judgments.json` 的字段（含上面没写的两个）

```json
{"items": [{
  "id": "S-0001",
  "assertions": [{
    "subject": "…", "relation": "uses", "relation_surface": "采用",
    "object": "…", "quote": "原句里逐字截取的片段",
    "polarity": "affirmed|negated", "attribution": "结果显示｜作者认为｜…"
  }],
  "basis": "原句里逐字截取的依据片段",
  "filled_by": "你的名字"
}]}
```

- **`relation_surface` 必填**：脚本要用它去 quote 里定位关系词。不填就退回用关系键名（`decreases`），
  在中文 quote 里必然找不到 → 位置判「未定」。
- **`attribution`**：转述前缀（「结果显示」「作者认为」）写这里，会进产物的 `attribution` 栏。
- **`polarity`**：肯定句写 `affirmed`；否定句写 `negated`，别指望脚本从汉字里猜。
- **`basis`**：一律写**原句的逐字子串**。判 0 条时的理由另用 `reason` 键（脚本不校验 basis，但评审看）。

### 12.4 判 0 条的句子会留在 `unresolved.md`

只有**真给出了断言**的句子才从 `unresolved.md` 让位；判 0 条的仍列出，并把你的 `reason` 抄进「原因」栏。
所以「未成断言 N 句」= 模型判过但没有断言的句子数，不是「没人判」。

### 12.5 模型断言与规则断言不并排

模型判过的句子，规则生成的那条**让位**（不 append 成两条）。产物里每句至多一条断言，
`gaps` 会记「模型判过的句子有 N 条规则断言已让位」。

### 12.6 位置检查抓不到客体边界

`assertion_backcheck.md` 的「位置一致」只验三元组在 quote 里的先后与偏移，
**验不出客体切错**（把「了」算进客体也能过）。切边界靠你读句义，别靠位置码。
关系词不在受控表时（如「大于」「控制」「实施」），不许硬挂最近的关系；判 0 条并写 `reason`。

### 12.7 判定范围

按题面「逐句判断」做：**全部句子都判**，不是只判未命中关系词的那几句。
判过的句子必须有 `items` 条目，`assertions` 可以是空数组。

### 12.8 status 不由这个文件定

本包 `status` 由脚本按复核结果给（`success` = 自查全过且九项质检无标记）。
模型断言的 `review_codes` 目前恒为空，所以**你改对内容也压不动 status**。
觉得某条该人工复核，写进 `basis`/`reason` 并另建 `work/review.md` 说明，不要指望状态变。
