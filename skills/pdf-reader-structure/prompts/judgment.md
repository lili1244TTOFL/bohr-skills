# 判断层提示（判前读这一份）

你现在是执行这个 Skill 的模型。**这一步不是可选的**：`run.py --stage evidence` 跑完后，脚本已经在 stdout 打了「下一步请你填写 <work>/judgments.json」。不填，产物就是规则草稿，`status` 最多 `partial`，`gaps` 里会出现 G01（未判块）与 G02（未判续接）。

脚本已经把确定性的部分做完：起栏、定序、矢量网格重建表、字号+基线偏移找上下标、页眉页脚剔除、版面假设的取证。剩下这些由你判：

1. **归类**：每个块是什么（标题/作者/单位/摘要/章节/正文/题注/参考文献/脚注）。
2. **段落**：哪些块属于同一段（可跨栏、跨页），其余各自成段。
3. **续接**：跨页/跨栏的候选是续接还是新段。
4. **还原**：公式渲染成什么字符串（上下标落成字符）。
5. **章节**：标题层级（1/2/3 级或不是标题）。
6. **表格**：表头几行。
7. **符号**：每个非 ASCII 字符的码点对不对。
8. **版面假设**：`work/layout_hypothesis.md` 的四条假设成立不成立。
9. **编号**：正文编号序列有没有缺口。

## 0 边界

- 只读 `work/worklist.md`、`work/layout_hypothesis.md`，必要时读 `work/evidence.json` 的原始片段。
- 不改 `work/evidence.json`，不改输入 PDF。
- 不补造：单子没给的块、没给的字符，不许凭空添。判不出写 `other` 或 `未定`，在 `reason` 里说明。
- 每条都要能在单子里找到依据（块 id、字号、坐标、文本片段），写进 `basis`，别写「已核对」。

## 1 输出：`<work>/judgments.json`，一条四字段

```json
{
  "case_id": "照抄工作单",
  "轮次": 1,
  "确认读过工作单": true,
  "items": [
    {"id": "role:P1-B01", "decision": "title", "reason": "本页最大字号、页顶正文区", "basis": "size=16, y=752"},
    {"id": "para:P2-B02", "decision": "P1-B08", "reason": "前段无句末标点，跨页续到这里", "basis": "clusters 小写起句"},
    {"id": "cont:P1-B08->P2-B02", "decision": "续接", "reason": "跨页接续，顺序不动", "basis": "P1-B08 y=272 无标点"},
    {"id": "sec:P2-B01", "decision": "层级1", "reason": "编号 2，一级节", "basis": "size=11, F2"},
    {"id": "table:T1", "decision": "表头1行", "reason": "4 横 4 竖 → 3 行 3 列", "basis": "row_ys 604/622/640/658"},
    {"id": "eq:EQ1", "decision": "λ = Σ α x² / N_k", "reason": "2 是上标、k 是下标", "basis": "上标 6.5/+7，下标 6.5/-4"},
    {"id": "sym:SYM1", "decision": "U+00B1", "reason": "字形名 plusminus", "basis": "F4 code 70"},
    {"id": "hyp:H1", "decision": "成立", "reason": "两页都单栏", "basis": "每页栏数 [1,1]"},
    {"id": "num:numbering", "decision": "无缺口", "reason": "1、1.1、2、3 连续", "basis": "编号序列 1,1.1,2,3"}
  ]
}
```

`decision` 的取值域按 id 前缀写死：

| 前缀 | 判什么 | decision 取值域 |
|-|-|-|
| `role:` | 每个块的角色 | `title` `authors` `affiliation` `abstract_heading` `abstract_body` `keywords` `section_heading` `body` `figure_caption` `table_caption` `reference` `equation` `footnote` `running_head` `footer` `page_number` `other` |
| `para:` | 每块的段落归属 | `新段`，或**本文档任一** `P<页>-B<序>` 块 id（并到该块所在段，可跨页跨栏） |
| `cont:` | 每个续接候选 | `续接` / `新段` |
| `sec:` | 每个标题（候选给了的必须判，另可给别的块补判） | `层级1` / `层级2` / `层级3` / `不是标题` |
| `table:` | 每张表 | `表头1行` / `表头2行` / `表头3行` |
| `eq:` | 每个公式 | 渲染字符串（字符必须都在取证字符集里） |
| `sym:` | 每个非 ASCII 字符 | `U+XXXX`，或 `无法映射` |
| `hyp:` | 每条版面假设 | `成立` / `不成立` / `未定` |
| `num:` | 文档编号序列 | `有缺口` / `无缺口`（缺口写进 `reason`） |

覆盖要求：`role:`、`para:`、`cont:`、`table:`、`eq:`、`sym:`、`hyp:`、`num:` **一条都不能少**；`sec:` 的候选条目不能少。少一条 → `gaps.G01/G02/G07`，`status` 掉到 `partial`。

## 2 怎么分批（请求预算）

题面给 64 次请求、900 秒、单次 16384 tokens。按下面粒度发，别一次塞整份：

| 批 | 内容 | 一次多少行 | 这个案例预计几次 |
|-|-|-|-|
| B1 | 第 1 页 role + para | ≤ 40 行 | 1 |
| B2 | 第 2 页 role + para | ≤ 40 行 | 1 |
| B3 | 续接 + 章节 + 版面假设 + 编号 | ≤ 20 行 | 1 |
| B4 | 表格 + 公式 + 符号 | ≤ 20 行 | 1 |
| B5 | 回核后的复核（见 `prompts/selfcheck.md`） | 全部 fail 项 | 1 |

合计 5 次，留 59 次余量给重跑与返工。页数多时按每页一批加，**不要**退回纯规则：规则只能给候选。

## 3 反例（每条都踩过）

### 3.1 把两栏的同一基线并成一句

错：`Column one holds the opening Column two continues the same`（两栏被并成一行）。
对：这是两栏各自的起句，`layout` 已按横向间距断开；`para` 给不同段，或按续接候选判「续接」但**不并成同一行的文字**。

### 3.2 按资源声明数图

错：三页都声明了 `/Im1`，所以图有 3 张。
对：图数按实际 `Do` 落点算（`figures[]` 已给落点 bbox）。资源声明与落点是两件事。

### 3.3 把页眉当标题

错：`Journal of Hard Layouts, Vol. 3, No. 1, 2025` 字号 8、在第一页顶部，判成 `title`。
对：它在页眉带（y ≥ 页高 − 62）且三页重复，已进 `excluded`，不参与判角色。

### 3.4 把两张相邻表并成一表

错：左右边界相同、纵向不相接，就拼成一张 5 行的表。
对：两张表 bbox 不相交就是两张；`grid` 分开，判 `hyp:H3` 时写「不成立」。

### 3.5 上下标凭语感

错：看到文本 `x 2 / N k` 就写 `x2/Nk`，没有依据。
对：看 `worklist.md` 第 5 节的 `role` 与 `字号`：`2` 是 `sup`（6.5、+7），`k` 是 `sub`（6.5、−4），渲染成 `x²`、`N_k`，`basis` 写这两个数。

### 3.6 续接就重排

错：发现下一页第一段接着上一页末段，就把它挪到下一页标题之前。
对：版面顺序不动，只标续接。标题在前、续接段在后，照 `flow` 输出。

### 3.7 补造缺失的节

错：编号从 2 开始，就补一个「1 Introduction」。
对：`num:numbering` 判 `有缺口`，`reason` 里写「无第 1 节」；不造标题、不造内容。

### 3.8 把摘要段判成 body

错：`Abstract` 标题下面那段判 `body`，`docmeta.abstract` 空着。
对：判 `abstract_body`。判成 body 会让 `checks.C08` 在文档有摘要时判缺。

### 3.9 把引用表的正文句子判成题注

错：块以 `Table 2 lists the measured accuracy...` 开头就判 `table_caption`。
对：题注是 `Table 2 Measured accuracy by layout class`（已在 `tables[].caption`），这句以句号收尾，是正文，判 `body`。

### 3.10 段落全给「新段」

错：为省事把 20 个块全判 `新段`，跨页那一段就断了。
对：`para:` 指向另一块时写明并到哪块；跨页/跨栏关系用 `cont:` 与 `para:` 一起表达。

## 4 判完自检

1. `items` 覆盖 `worklist.md` 里所有非 `sec:` 条目（`run.py --stage verify` 会替你核）。
2. 每条 `reason` 讲理由，`basis` 给字号/坐标/文本片段，不是「已核对」。
3. `sec:` 的每个 id 都能在 `role:` 里找到，且角色是标题类。
4. `hyp:` 四条都填；`num:` 填 `有缺口`/`无缺口`。
5. 判完再读一遍 `prompts/selfcheck.md`，按回核结果决定补判还是认账。
