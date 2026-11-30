# 角色与段落：判据表

`judgments.json` 的 `bands[].role` 只能取这张表里的值。每条判据写成能判真假的形式；判不出就写 `other` 并在 `note` 里说明，不许猜。

| role | 判据（满足全部才算） | 反例（这些不是它） |
|-|-|-|
| `title` | 首页；字号等于本页最大字号；位于页顶正文区（y 高于作者行） | 页眉（y ≥ 页高 − 62，且跨页重复）；章节标题（有编号且字号小于最大） |
| `authors` | 紧跟标题下方；人名字段以逗号或 `and` 分隔；不含机构词 | 单位行（含 University/Institute/Department/Laboratory）；脚注里的通讯作者 |
| `affiliation` | 紧跟作者；含机构词（University/Institute/Department/Laboratory/College/Academy）；含邮编或城市 | 作者行；资助说明 |
| `abstract_heading` | 文本去空格小写后等于 `abstract` 或 `摘要` | 正文里出现 "abstract" 的句子 |
| `abstract_body` | 位于 abstract_heading 之后、下一个标题之前的正文块 | 关键词行；正文第一节 |
| `keywords` | 以 `Keywords:` / `Key words:` / `关键词` 开头 | 正文里出现 "keyword" 的句子 |
| `section_heading` | 有编号前缀（`^(\d+(\.\d+)*)\s+`）或字号 ≥ 正文 1.18 倍且长度 ≤ 60 且无句末标点；或等于 References/Acknowledg/Appendix | 题注（以 Figure/Table 开头）；页眉 |
| `body` | 字号等于正文主字号；不含题注前缀；不在脚注分隔线以下 | 摘要段（abstract_heading 之后的那块）；参考文献条目 |
| `figure_caption` | `^Figure\s+\d+` 或 `^图\s*\d+`；位置在对应图像 bbox 的下方 48pt 内或上方 48pt 内 | 正文里引用 "Figure 1" 的句子 |
| `table_caption` | `^Table\s+\d+` 或 `^表\s*\d+`；位置在对应表格 bbox 的上方 72pt 内（或下方） | 正文里引用 "Table 1" 的句子 |
| `reference` | 以 `^\[\d+\]` 或 `^\d+\.\s` 开头；位于 References 标题之后 | 正文里的编号列表 |
| `equation` | 由脚本按公式块给出（编号右对齐 + 同基线主干 + 字号更小的上下标）；模型不改这一项 | 正文里带编号 "(1)" 的行内引用 |
| `footnote` | 位于页脚带以上、全宽横线以下；字号小于正文主字号 | 正文末段 |
| `running_head` | 同一文本在 ≥2 页出现且 y ≥ 页高 − 62 | 首页标题 |
| `footer` | 同一文本在 ≥2 页出现且 y ≤ 58；不含纯页码 | 参考文献之后的一行 |
| `page_number` | y ≤ 58 且文本形如 `- N -` / `N` / `Page N` | 表格里的数字单元格 |
| `other` | 以上都不满足；必须在 `note` 写清是什么 | —— |

## 段落（`para`）

1. `para` 相同的块并成一段，按阅读顺序拼接，中间补一个空格。
2. 跨栏、跨页可以同段，但**不许改阅读顺序**：段落拼接按 `flow` 里的先后，不按语义另排。
3. 只有满足下面一条时才能跨块同段：
   - 前块末行没有终止标点（`. ! ? : ;` 或右引号右括号），且后块以小写字母开头；
   - 多栏页面里相邻两栏的边界（`worklist.md` 第 3 节的候选），且后块读起来接着前块；
   - 跨页边界，且前一页末块没有终止标点。
4. 标题、题注、脚注、参考文献各自成段，不与正文合并。
5. 一句话被排版拆成两行不算两段（同一块内）。两段被排在同一行基线的不算一段（跨栏断开，见 `rules/layout.md`）。

## 反例（实测踩过）

| 反例 | 为什么错 | 正确做法 |
|-|-|-|
| 把同基线左右两栏的文字并成一句 | 内容流同一行 y，视觉上是两栏 | `layout` 已按横向间距 > 2.2 倍字号断开；不要手工再并 |
| 把 "2 Results" 当正文第一句的一部分 | 它是标题，且下一页正文接着上一页末段 | 标题独立成段；续接标记挂在跨页的两块上 |
| 把页眉 `Journal of Hard Layouts, Vol. 3, No. 1, 2025` 当标题 | y=800 在页眉带、三页重复 | 剔除，记 `excluded` |
| 把图题注当正文 | 以 `Figure 1` 开头、位于图像下方 | `figure_caption` |
| 把摘要段判成 body | 摘要在 `Abstract` 标题之后 | `abstract_body` |
