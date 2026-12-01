---
name: graph-jats
description: 适用于需要把两篇论文的段落材料合成可查询、可复核知识图谱的场景：抽实体与关系、判同名与冲突、为每条边绑原文证据、产出 graph.json / 三元组 / 可执行查询。当任务要求抽实体与关系、判同名与冲突、为每条边绑原文证据、或产出 graph.json / 三元组 / 可执行查询时使用。你自己写图，脚本只做修补与17 项校验。
---

# 构建可查询知识图谱

你（执行本 Skill 的模型）负责读材料、抽实体与关系、判同名与冲突、写查询。脚本负责修图与查错。

## 工作流

- [ ] 0. 建图前先读 `prompts/graph_judge.md`：它要求你先写四条材料假设（段落 id 体系、表头页眉会不会混进实体、哪类实体缺席、两篇指标是否可比），建图后逐条回填成立与否；三类反例与位置要求都在那份提示里。
- [ ] 1. 读 `/input` 下全部材料：`primary-material.json`、`secondary-material.json`、`corpus-manifest.json`、`case.json`。段落 id 用材料里的 `paragraph_id`，它是 JATS 段落 ID，不是 PDF 页码。
- [ ] 2. 自己写出 `/app/output/graph.json`，格式见下节。
- [ ] 3. 跑校验，命令见下方「两种环境」一节。
- [ ] 4. 读 `/app/output/check_report.md`，有不过项就改 `graph.json` 再跑一次，最多两轮。
- [ ] 5. 校验通过后确认 `result.json` 有三个契约键。

## 两种环境

**平台容器内**（`/input` 只读挂载，`/app/output` 为输出）：

```bash
python run.py --input /input --graph /app/output/graph.json --out /app/output
```

**本机执行**（`/input`、`/app/output` 会被当成盘符路径，必须换绝对路径）。两条命令二选一，不要都跑：

```bash
python run.py --input <材料目录> --graph <输出目录>/graph.json --out <输出目录>
```

## graph.json 格式

```json
{
  "case_id": "从 case.json 取，没有就用目录名",
  "nodes": [{"id":"method:bert","type":"method","label":"BERT","source_id":"primary","paragraph_id":"JATS-P-0007"}],
  "edges": [{"source":"method:bert","target":"method:cnn","type":"outperforms","source_id":"primary","paragraph_id":"JATS-P-0011","quote":"原文里真实出现的一段"}],
  "merges": [{"candidates":["a","b"],"decision":"merge|keep_separate","basis":"原文短句"}],
  "conflicts": [{"kind":"attribution|metric|missing_common_ground","about":"...","claims":[{"text":"...","source_id":"primary"}],"basis":"..."}],
  "queries": [{"question":"...","expression":"...","result":"..."}],
  "unreported": [{"what":"材料未报告的事项","source_id":"primary"}],
  "uncertainty": ["无法判断的判断及其原因"]
}
```

`type` 限 paper/dataset/method/task/finding/author/material/metric。
`edges[].type` 限 uses/evaluates_on/compares_with/outperforms/supports/contradicts。

## 抽得准

实体只取论文里真实出现的科研对象。原文没有的概念不要补。每个节点给 `source_id` 与 `paragraph_id`。
区分作者自述与他人转述：作者自己做的写 `attribution: self`，转述别人的写 `reported`。

## 连得对

只建有证据的关系，每条边必须有 `quote`，且是该段原文的连续子串。
共现不算关系。综述转述不算直接证据。
关系要有方向和适用条件：`A outperforms B` 与 `B outperforms A` 不是一回事。

## 对得齐

同名不等于同一对象。默认 `keep_separate`，有实例级证据才 `merge`。

判 `merge` 要能回答：是不是同一物理样品、同一模型实例、同一数据集版本与划分、同一实验条件。四条都指不到原文，就分开写理由。

题面第 86 行：相同通用方法或材料术语，不代表两篇用了相同实例。`sst-2` 在两篇各自设评、指标不同（accuracy 与 F1），是两个评测实例。
别名与缩写（`BERT` 与 `bert`、全称与简称）合并；泛指类别与具体模型（`transformer encoder` 与 `BERT`）不合并。

## 查得到、回得去

至少 4 条查询，其中 1 条跨篇。每条给问题、表达式、结果。
查询跑不出结果时保留语句与空结果，写明原因。

## 17 项校验

`run.py` 查 17 个码（G01–G14、G16–G18；G15 仅在两篇来源不全时补报，属兜底位），逐项判过不过：

| 码 | 查什么 |
|-|-|
| G01 | 节点非空 |
| G02 | 边非空 |
| G03 | 实体类型在白名单内 |
| G04 | 无悬空边 |
| G05 | 每条边带 quote |
| G06 | quote 是该段落原文子串 |
| G07 | 同篇无重复节点 |
| G08 | 查询至少 4 条 |
| G09 | 合并与冲突记录存在 |
| G10 | 每个节点有 paragraph_id |
| G11 | case_id 非空，且能对应到输入材料（不是目录名兜底） |
| G12 | 两端来源不同的边、以及任何带 other_side_quote 的边，两侧都要有 source_id 与 quote |
| G13 | 八类实体各出现几次；缺席的类型只记录进 entity_coverage.absent，不压状态 |
| G14 | merge 候选是节点 id |
| G16 | 每条查询都有非空 result；空 result 说明查询没真跑 |
| G17 | 边按 schema 判：`source`/`target`/`type`/`source_id`/`paragraph_id`/`quote` 缺一不可，关系类型须在 schema 白名单内（`quote` 必须非空） |
| G18 | schema 自洽：`run.py` 读到的实体类型与关系类型必须与 `rules/graph.schema.json` 的 enum 完全一致（词表漂移即报） |

**判据在哪**：实体 8 类与关系类型白名单只写在 `rules/graph.schema.json`（`enums.entity_type` /
`enums.relation_type`，`$defs.node` / `$defs.edge` 的 `required`）。`run.py` 启动时读该文件，
`TYPES` / `RELS` / `EDGE_REQUIRED` / `NODE_REQUIRED` 全部由它派生，读不到才退回内置默认值；
G03（实体类型）、G17（边必填与关系白名单）、G18（schema 与代码一致）都按它判。
改词表只改 schema 一处，不用改代码；G18 会用 `false` 告诉你代码与 schema 不一致。

不过项会写进 `check_report.md`，`result.json` 的 `运行状态` 变 `partial`。

## 输入标识（`result.json.inputs`）

- 有 `corpus-manifest.json`（或 `manifest.json`）：回显 `n_papers` 与每篇的
  `source_id`/`doi`/`title`/`authors`/`sha256`/`license`。
- 没有清单：`inputs = {"corpus_manifest": null, "note": "输入目录没有 corpus-manifest.json，
  DOI/作者/哈希/许可证无法回显"}`——明写缺什么、为什么这几栏核不了，不编输入标识。

## Gotchas

- 表格行里带 `|` 或行号的内容不是实体名。
- 只给一篇材料时图照建，`gaps` 写明缺哪篇，不要拿单篇编跨篇关系。
- 没交 `graph.json`（`--graph` 指向不存在的文件）时**不出成品**：`out/` 只有
  `status=awaiting_model_output` 的 `result.json` 与 `missing_graph.md`，不写空图、不写 `check_report.md`。
- `corpus-manifest.json` 里根 DOI、标题、作者属于第一篇，不得套到第二篇。
- 每条边挂的 `quote` 必须是**该 `paragraph_id` 对应那段**的子串，不是别段的。
- 跨篇矛盾写进 `conflicts`，不要用一条边表示两篇互相矛盾。

## 限制

- 脚本查不出关系成不成立，只查有没有对不上的地方。
- 包内示例是自造的 23 节点材料，未经平台案例验证。

## 三种状态

| 状态 | 触发条件 | 写到哪 |
|-|-|-|
| `success` | 17 项校验全过，`gaps` 为空或只含实体缺席说明 | `result.json` 的 `运行状态` |
| `partial` | 有校验不过项，或材料不全、单篇建图、证据被替换过 | 同上，`gaps` 逐条写原因 |
| `blocked` | 输入目录为空、找不到模型产出的 `graph.json`、材料全部不可读 | 同上，附可人工接管位置 |

实体类型缺席（如 `material`、`metric`）只记 `entity_coverage.absent`，不压状态。

## output_contract 回显

`/input/case.json` 给了 `output_contract` 就逐字段回显到 `result.json` 顶层。认不得的字段置 `null` 并记 `gaps`，不猜。
没给时按三字段输出：`阅读/解析结果`、`证据与边界`、`运行状态`。

## 判断

## 异常码（`result.json` 与 `check_report.md` 里出现）

| 码 | 类型 | 触发 | 处置 | 压状态 |
|-|-|-|-|-|
| E01 | 文献缺失 | 输入里只有一篇材料的段落 | 图照建，`gaps` 写明缺哪篇，不拿单篇编跨篇关系 | 否 |
| E02 | PDF 无法解析 | 段落材料抽不出来 | 记缺口，不猜内容 | 是（partial） |
| E03 | 实体同名 | 两篇出现同名实体且未合并/未标 conflict | 进 `conflicts`，不擅自合并 | 否 |
| E04 | 关系证据冲突 | 同一对实体的边证据互相矛盾 | 两条都留，`basis` 各写原文，交评审判 | 否 |
| E05 | 查询无结果 | `queries[].result` 为空 | 查不到就报空，不补造结果 | 否 |
层：哪些由你做，脚本只核

| 判断项 | 由谁 | 填什么 | 谁校验 |
|-|-|-|-|
| 抽哪些实体、什么类型 | 你 | graph.json 的 
odes[] | 脚本查类型白名单、节点定位 |
| 建哪些关系、方向与类型 | 你 | edges[] 的 source/target/type/quote | 脚本查 quote 是否该段原文子串 |
| 两条同名记录合不合 | 你 | merges[].decision 与 basis | 脚本查候选是否为节点 id |
| 冲突怎么记 | 你 | conflicts[].kind/claims | 由模型自查，脚本只校验候选 id 是否在节点里 |
| 查询问什么 | 你 | queries[] | 脚本查条数 ≥4 |

脚本只做修补与校验；其中 P1（同篇重复合并）、P2（悬空边丢弃与端点重映射）、P3（证据取同源首句）、P4（关系类型归一）、P5（节点补定位）、P6（归属推断）、P7（跨篇证据合成）七处是机械规则，会改变图的内容，所以补过的 quote 一律把状态降为 partial，并在 result.json 里标 evidence_repaired。

## 自检怎么走

本包不用关键词检查器。改完图之后，按 CHECK.md 走六项自检，逐项给「通过/不通过/部分」与证据行号。六项里有一项不通过，就不要交。

## 判断分三段跑，中间记录在 `--work` 下

取证段只收事实，判断段只下结论，回核段拿判断与修好的图对账。三段各写一份记录：

| 文件 | 谁写 | 内容 |
|-|-|-|
| `work/evidence.json` | 取证段 | 一个节点 / 一条边 / 一组同名候选 = 一条 fact，含 `source_id:paragraph_id` 与原文片段；只有事实，没有结论 |
| `work/judgments.json` | 判断段 | 每条 fact 一行 `{id, decision, reason, basis}`，`decision` 只用「需改 / 不需改 / 未定」 |
| `work/recheck.json` | 回核段 | 判断与修补后的图对账，给出「改了什么 / 没改什么 / 待改未落地 / 未判」四类条数 |

`result.json.判断分离` 直接报「判了几条 / 共几条 / 未判几条及原因」，以及回核的差集条数。
`check_report.md` 末节「本次改了什么、没改什么」的条数与 `judgments.json.total` 一一对上；
四类条数之和不等于 total 时 `gaps` 会多一条，此时不许当通过。

## 判断仍写在 graph.json 里，但判断过程可回放

交付判断仍体现在你写的 `graph.json`（实体、关系、合并决策、冲突记录都是图的一部分）。
脚本不代你判断，只把每条 fact 的判断结果落到 `work/judgments.json` 便于复核与第二次跑比对；
`--work` 不指到包外时，记录会落在当前目录的 `work/`。

## uncertainty 从哪里来

`result.json` 的 `uncertainty` 汇总两处：`merges[].decision == "undetermined"` 的记录，以及 `graph.json` 的 `unreported[]`。两者都没有时写空数组，不要留 null。

## 维护

| 项 | 内容 |
|-|-|
| 版本 | 见 `environment/resources.yaml` 的 `version`；每次改动同步递增 |
| 更新方式 | 改 `run.py` 或 `scripts/` 后跑包内示例，`result.json` 的 `status` 与 `checks` 不变坏才保留 |
| 维护者 | 本 Skill 由参赛者维护；问题与建议写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 反馈渠道 | 断网环境用包内 `docs/对比与边界.md` 记录已知问题；联网时用仓库 issue |
| 已知限制 | 见 `docs/对比与边界.md` 的「边界」一节，与 `result.json` 的 `gaps` 同源 |

## 用途

输入两篇论文的段落材料（`--input` 目录），输出 `graph.json`（节点、边、查询、合并、冲突、未报告项）、`check_report.md`（17 项校验）与 `result.json`。
图由执行模型写，脚本只修补与校验；没交 `graph.json` 就不出成品。

## 调用

```bash
python run.py --input /input --graph /app/output/graph.json --work /app/work --out /app/output
```

| 参数 | 作用 |
|-|-|
| `--input` | 材料目录（两篇论文的段落 md/json + case.json） |
| `--graph` | **模型写出的** graph.json；不存在则 `awaiting_model_output` |
| `--work` / `--out` | 中间记录 / 交付目录 |
