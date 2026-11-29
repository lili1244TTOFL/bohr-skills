---
name: graph-jats
description: 把两篇论文的段落材料合成一张可查询、可复核的知识图谱。当任务要求抽实体与关系、判同名与冲突、为每条边绑原文证据、或产出 graph.json / 三元组 / 可执行查询时使用。你自己写图，脚本只做修补与15 项校验。
---

# 构建可查询知识图谱

你（执行本 Skill 的模型）负责读材料、抽实体与关系、判同名与冲突、写查询。脚本负责修图与查错。

## 工作流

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

## 15 项校验

`run.py` 查 15 个码，逐项判过不过：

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

不过项会写进 `check_report.md`，`result.json` 的 `运行状态` 变 `partial`。

## Gotchas

- 表格行里带 `|` 或行号的内容不是实体名。
- 只给一篇材料时图照建，`gaps` 写明缺哪篇，不要拿单篇编跨篇关系。
- `corpus-manifest.json` 里根 DOI、标题、作者属于第一篇，不得套到第二篇。
- 每条边挂的 `quote` 必须是**该 `paragraph_id` 对应那段**的子串，不是别段的。
- 跨篇矛盾写进 `conflicts`，不要用一条边表示两篇互相矛盾。

## 限制

- 脚本查不出关系成不成立，只查有没有对不上的地方。
- 包内示例是自造的 23 节点材料，未经平台案例验证。

## 三种状态

| 状态 | 触发条件 | 写到哪 |
|-|-|-|
| `success` | 15 项校验全过，`gaps` 为空或只含实体缺席说明 | `result.json` 的 `运行状态` |
| `partial` | 有校验不过项，或材料不全、单篇建图、证据被替换过 | 同上，`gaps` 逐条写原因 |
| `blocked` | 输入目录为空、找不到模型产出的 `graph.json`、材料全部不可读 | 同上，附可人工接管位置 |

实体类型缺席（如 `material`、`metric`）只记 `entity_coverage.absent`，不压状态。

## output_contract 回显

`/input/case.json` 给了 `output_contract` 就逐字段回显到 `result.json` 顶层。认不得的字段置 `null` 并记 `gaps`，不猜。
没给时按三字段输出：`阅读/解析结果`、`证据与边界`、`运行状态`。

## 判断层：哪些由你做，脚本只核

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

## 不需要 judgments.json

本包没有两趟跑的设计。判断直接体现在你写的 graph.json 里：实体、关系、合并决策、冲突记录都是图的一部分，脚本只读图不读额外的判断文件。前一版那套 judgments.json 已废弃。

## uncertainty 从哪里来

`result.json` 的 `uncertainty` 汇总两处：`merges[].decision == "undetermined"` 的记录，以及 `graph.json` 的 `unreported[]`。两者都没有时写空数组，不要留 null。