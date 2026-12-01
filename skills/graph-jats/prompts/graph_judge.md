# 建图前的材料假设与建图后的回填（主提示）

这份提示是 `run.py` 取证段与判断段的说明书：脚本只收事实（`work/evidence.json`），结论要你写。
**建图前读一次**，把材料假设写进 `graph.json` 之外的草稿；**跑完校验再读一次**，逐条回填假设成立与否。

## 第一步：先写四条材料假设，再动图

建第一张节点表之前，先用四句话回答下面四问，写在你的工作草稿里（不写进 graph.json）：

1. 两篇材料的段落 id 体系是否一致？（都是 JATS 段落 id，还是一篇 JATS 一篇 markdown 行号）
2. 哪些行会被误当实体？（页眉页脚、表头行、参考文献条目、脚注）
3. 八类实体里哪几类本次一定缺席？（缺席要写进 `entity_coverage.absent`，不是硬凑节点）
4. 两篇的指标口径是否可比？（同一数据集不同指标、不同划分、不同评测设置）

## 第二步：建图

按 `SKILL.md` 的 graph.json 格式写。节点、边、merges、conflicts、queries 五样都要有位置信息。

## 第三步：回填假设（这一步决定 status 能不能报 success）

跑完校验后，对第一步的四条假设逐条写「成立 / 不成立 / 无法判断」，并给出判断依据的位置：
`source_id + paragraph_id + 原文片段`。回填结果进 `graph.json.unreported`（不成立且材料未报告时）
或 `result.json` 的 `uncertainty`（无法判断时）。

| 假设 | 判定 | 依据位置 |
|-|-|-|
| 段落 id 体系一致 | 成立/不成立 | `primary:JATS-P-0007` 原文片段 |
| 没有表头/页眉混进实体 | 成立/不成立 | 该 paragraph_id |
| 缺席实体类型已声明 | 成立/不成立 | entity_coverage |
| 两篇指标可比 | 成立/不成立/无法判断 | 两侧 evidence 的 quote |

## 三类反例：这样写不算判断成立

1. **同名当同一对象**：「都叫 `sst-2`」不构成合并理由。同一数据集在不同论文里可能是不同版本、不同划分、不同指标（accuracy 与 F1），此时 `decision=keep_separate` 才是结论，`basis` 要写「两篇各自设评」的原文位置。反过来，`BERT` 与 `bert` 是同一实体的两种写法，`merge` 成立。
2. **同实体不同名**：全文与缩写（`Bidirectional Encoder Representations from Transformers` 与 `BERT`）是同一实体；泛指类别与具体模型（`transformer encoder` 与 `BERT`）不是。写成两个节点又标 `merge` 是可以的，写成两个节点却不给 `merges` 记录不算判断。
3. **跨篇指标不可比**：A 篇报 accuracy、B 篇报 F1，直接建 `outperforms` 是错的。这类只进 `conflicts`（`kind=metric`），不进边。

## 位置要求：「有证据」不够，要「在同一位置」

- 只写「这条结论原文有依据」不算判断；要写清 quote 落在**哪一篇的哪个 `paragraph_id`**，且是该段原文的连续子串。
- 同一结论在两篇里各有一段支持时，两侧都要给（`source_id` + `paragraph_id` + `quote`），只给一侧的跨篇边按 G12 判不过。
- 共现（两句话在同一段出现）不算关系证据；必须有关系词或明确陈述句。

## 与脚本的中间记录对齐

脚本的 `work/judgments.json` 每条是 `{"id","decision","reason","basis","product_change"}`：

- `decision` 只用「需改 / 不需改 / 未定」三值；「未定」必须写 `reason`（缺哪份材料导致的）。
- `basis` 必须写 `graph.json.nodes[i]` / `graph.json.edges[i]` + `source_id:paragraph_id`，能指回输入。
- `product_change` 由回核段填，你不要手写。

`work/recheck.json` 与 `check_report.md` 末节的「本次改了什么、没改什么」由脚本从这份判断里算出来，
条数必须与 `judgments.json.total` 对上；对不上时 `result.json.gaps` 会多一条，别当通过。
