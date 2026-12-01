# 自检：由模型读，不用脚本判

本文件替代关键词检查器。逐项给「通过 / 不通过 / 部分」与证据行号。六项里有一项不通过就不要交。

## 一、术语一致性

读译文与术语表，逐条查：

术语表里的每个源术语，在译文中是否都用了表里的译法。表里没有的新术语，是否补了词条并在译文里统一。

不通过：同一术语在译文里出现两种以上译法，或表里有的没用表里的。

## 二、段号与对齐

每个译段是否带原段的 `paragraph_id`，且该 id 在原文里存在。

不通过：出现原文没有的段号、译段数比原段少、或静默合并两段。

## 三、未译标注

术语不确定、原文本身残缺、公式与上下标被线性化这三类情况，是否显式标注，而不是硬翻或留空。

不通过：有段落直接跳过且没标注；把线性化的公式硬翻成自然语言。

## 四、证据与定位

每条术语决定、每处不确定，能否回到原文的具体段落与原文片段。

不通过：只给译法不给依据；依据指向的段落里找不到该句。

## 五、result.json 三契约键

`阅读/解析结果`、`证据与边界`、`运行状态` 三键是否都在，`case_id` 是否取自 `case.json`。`output_contract` 有则逐字段回显。

只看代码里有没有写入不算，要看实际跑出来的文件。

## 六、冷启动能否跑通

假设执行者只读过 `SKILL.md`：第一步跑什么、产出写哪、失败怎么看，三问都要能在文档里找到答案。找不到的位置就是会卡住的位置，写清行号。

## 七、长文实测（`examples/full`，19 段 / 39 句）

跑 `python run.py --input examples/full --work w --out o` 后的实测数，写在 `result.json.stats`：

| 项 | 值 | 怎么核 |
|-|-|-|
| segments | 19 | `stats.segments` 与 `segments.json.segments` 长度一致 |
| sentences | 39 | `stats.sentences` 与各段 `sentences` 之和一致 |
| coverage | 1.0 | `stats.coverage`（原文非空白字符覆盖率），<0.999 会报 Q02 |
| cross_page | `["S017"]`（1 段） | `stats.cross_page`：跨页接续的段号，本样例含 1 处分页 |
| pages | 2 | `stats.pages`（原文分页符计数） |
| role 分支 | 9 支全有内容 | `阅读/解析结果.roles.branches`：title 1 / heading 7 / abstract 1 / body 5 / caption_fig 1 / caption_tab 1 / table 1 / equation 1 / reference 1 |

这一跑同时抓到 1 条 `Q03 hedge`：`S003` 译文多出「似乎」（原文 `rose by 0.8%` 没有限定词），
`checks.problems` 与 `checks.hedge` 都记了，`status=partial`。样例译文本身有这一处偏差，
按判据就该报出来，没有为了跑绿去改样例。

短样例 `examples/case`（3 段 / 4 句）走另一头：`coverage=1.0`、`cross_page=[]`、9 个 role 分支里
只有 `body=3`，其余 8 支记 0 并在 `gaps` 写「本输入没有以下分支内容……不是漏译」。

## 输出格式

```text
一、术语一致性：通过｜不通过｜部分 —— 证据 SKILL.md:NN / 译文:NN
二、段号对齐：…
三、未译标注：…
四、证据定位：…
五、三契约键：…
六、冷启动：能｜不能 —— 卡在 SKILL.md:NN

必须先修的三处：
1. …
2. …
3. …
```
