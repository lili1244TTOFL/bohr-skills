---
name: pdf-reader-structure
description: 适用于需要把有文字层的科研 PDF 拆成可继续处理结构的任务。输入一份 PDF，输出 `parsed.md`、`blocks.json`、`sections.json`、`tables/` 与 `result.json`。不做 OCR，不合并跨页续表，不按字号还原上下标。
---

# 文献文档解析

## 必做步骤：判断由调用方模型完成

你自己就是执行这个 Skill 的模型，判断由你做，脚本只准备材料与核对结果。

1. 先跑一次，得到工作单（待判断条目逐条列出，见 `rules/judgment.md`）。
2. **由你逐条判断，写成 `--judgments <file.json>`（工作单见 `block_section_worklist.md`）**，文件名用 `judgments.json`，每条给结论与依据，依据必须是原文子串。
3. 再跑一次，`result.json` 的 `判断层.status` 变成 `filled`。

没做第 2 步时 `判断层.status` 是 `provisional`、`decided_by=rule`：脚本候选把块→节补满，`block_sections.json` 逐条标 `by=脚本候选（未经模型复核）`，`gaps` 写明补了多少块。两种情况分数不同。

**版面假设的提示在 `prompts/layout_hypothesis.md`**：它要求解析前先写四条版面假设（栏数、页眉页脚、表格是否跨页、标题层级靠编号还是字号），解析后逐页回填「成立 / 不成立 / 未定」；另给三类反例（标题居中当双栏、表头当正文块、页眉未检出当已剔除）与位置要求（页码 + 块 id `P<页>-<序>`，同一块在 `blocks.json` 与 `parsed.md` 的 role 必须一致）。

**判断分离三段**：`work/evidence.json`（每个版面块与每页版面假设的事实：页码、bbox、role、字号、正文块左边界簇数）→ `work/judgments.json`（逐条判投影一致 / 需改 / 未定）→ `work/recheck.json`（与 `parsed.md`、`gaps` 对账，报版面假设成立率）。`result.json.判断分离` 报「判了几条 / 共几条 / 未判几条及原因」，`parsed.md` 末节「本次改了什么、没改什么」的条数与 `judgments.json.total` 一一对上。

## 1 用途

回答：输入什么、输出什么、不做什么。

输入一份有文字层的科研 PDF，输出按页组织的结构：

| 产物 | 内容 |
|-|-|
| `parsed.md` | 阅读顺序正文；每页带 `<!-- page N -->` 标记 |
| `blocks.json`、`sections.json` | 块数组（`page` `role` `text` `bbox` `size`）；标题树（`title` `level` `page` `bbox` `children`） |
| `tables/tableN.md` | 表格网格的 Markdown |
| `result.json` | 主结果 + 证据 + 边界 + `case_id` + `output_contract` 回显；`docmeta` 装标题/作者/单位/摘要 |
| `unreadable.md` | 读不出或读不全时另有这份：逐页写页码与原因（无文字层、整份 0 页、无正文块） |

不做：不 OCR、不翻译、不改写原文、不合并跨页续表、不解释图表与公式的科学含义。

## 2 适用条件

回答：哪些输入能用、哪些不能用。

| 适合 | 不适合 |
|-|-|
| 有文字层的期刊论文、预印本、报告 | 扫描件，无文字层；`gaps` 记页号，另出 `unreadable.md` |
| 单栏与双栏版式 | 三栏及以上：栏数由行首聚集决定，不封顶（见第 5 节「分栏与顺序」） |
| 内容流里有 `m/l S` 线段或 `re` 矩形的规则表格 | 图片型表格、跨页续表、合并单元格语义 |
| 字体嵌入且带 ToUnicode | 无 ToUnicode 的字体，缺字只能标注 |
| 英文与中文页（`STSong-Light` 这类预定义 CMap 的中文可解） | 中文标题层级只按编号点数判，行内字距极端时需人工核对 |

## 3 调用

回答：怎么跑起来，参数各做什么。

```bash
# 平台形态
python run.py --input /input --work /app/work --out /app/output

# 本地形态
python run.py --pdf paper.pdf --out output --work work --case-id demo
```

| 参数 | 作用 |
|-|-|
| `--input` | 平台输入目录；按文件头 `%PDF-` 嗅探 PDF，不信扩展名 |
| `--pdf` | 直接指定 PDF；`--input` 里没嗅到 PDF 时作回退 |
| `--case-id` `--work` `--out` | 覆盖 `case_id`；中间产物目录；交付产物目录 |

无模型改写，无 `needs_model` 循环，一次运行即产出。coords 引擎只能直接调脚本：`python scripts/pdfparse.py paper.pdf --engine coords --out work/parse.json`；`run.py` 不暴露该开关，默认走 layout。

## 4 流程

回答：每一步谁执行、花不花模型。

| 步 | 脚本 | 花模型 | 做什么 |
|-|-|-|-|
| 0 读输入 | `run.py` | 否 | 取 `case.json` 的 `case_id` 与 `output_contract`；`rglob` 嗅探 `%PDF-` |
| 1 取行 | `scripts/layout.py` | 否 | `extraction_mode="layout"` 取文本；连续 ≥5 空格切段 |
| 2 表格先行 | `scripts/tables.py` | 否 | 线段 → 网格 → 文字按中心点入格；单元格文字从正文段里剔除 |
| 3 聚栏排序 | `scripts/layout.py` | 否 | 段起始列按 8 列取整计数；副栏需与主栏同行共现 ≥2 次；栏左→右，栏内行号上→下 |
| 4 定框定角色 | `scripts/layout.py` | 否 | 段文本回查 visitor 字符块拿实测 bbox 与字号；正则与字号判 `title` `heading` `caption` `reference` `formula` `page_number`，其余 `body` |
| 5 页眉页脚 | `scripts/pdfparse.py` | 否 | 上下边缘重复文本跨 ≥60% 页则标 `header`/`footer` |
| 6 文档元数据 | `run.py` | 否 | `role=title` 合并成标题，标题后两块取作者/单位，Abstract 到下一个标题之间取摘要 |
| 7 自检落盘 | `run.py` | 否 | 8 条固定 `checks` + 2 条条件 `checks`、`gaps`、`result.json` |

## 5 判定口径

回答：每条判据的具体阈值，以及规则文件与代码不一致时以谁为准。

| 判据项 | 实际规则（以代码为准） | 出处 |
|-|-|-|
| 段切分 | 行内连续 ≥5 个空格或制表符断开成两段（layout 路径） | `layout.py:25` |
| 行合并 | 基线差 ≤ max(1.5, 0.35×字号)（coords 路径） | `pdfparse.py:86-90` |
| 分栏与顺序 | 主栏取出现最多的行首列；副栏需与主栏相距 ≥20 列、占比 ≥15%，且两栏在同一视觉行共现 ≥2 次（防居中标题被当成一栏）；栏左→右、栏内上→下；表格单元格段先剔除再聚栏 | `layout.py:80-119` |
| 标题 | 先判编号标题（`1. Introduction`、`1.1 Motivation`），再判参考文献；长度 ≤90；或字号 ≥ 正文 1.15 倍 | `layout.py:121-152` |
| 标题层级 | 编号点数 +1（`1.`→1 级，`1.1`→2 级）封顶 3；Abstract/References 这类词表标题记 1 级 | `layout.py:153-161` |
| 题注 | 行首匹配 图/表/Figure/Fig/Table + 数字；若数字后紧跟小写词（`Table 1 reports ...`）判正文 | `layout.py:26-28,131` |
| 表格 | ≥2 条水平线且 ≥2 条垂直线；坐标差 <2.0 合并；文字按中心点入格。网格过小（行 <2 或列 <2 或填充格 <2）不出 `tables/*.md`，改记 `result.json.table_drops` 并写进 `gaps` | `tables.py:57-94`、`run.py:1185` |
| 页眉页脚 | 页高上下 8% 内，同文本重复 ≥max(2, 60%×页数)，长度 <100 | `pdfparse.py:309-340` |
| 公式编号 | 行尾 `(n)` 或 `（n）` 命中即 `formula`；编号独段且与前块同一视觉行则并入前块 | `layout.py:251-260` |
| bbox | 段文本在 visitor 字符块里最长匹配，取实测 x0/x1/y；匹配不上退回推算框并置 `bbox_est=True` | `layout.py:180-201,226-244` |
| 质量标记 | `U+FFFD` 与 `□` 占正文字符 >2% 记一条 `gaps`；整页无字符块且无表格记「第 N 页没有文字层」 | `run.py:136-139,415-416` |

`rules/parse_rules.md` 的判栏一节写的是 coords 引擎的 `find_columns`，默认 layout 引擎不读它；两处不一致时以本节为准。

### 5.1 两条版面不确定项：只在检出时出现

这两条不是恒定检查项：检出才进 `checks` 与 `gaps`，没检出就两条都不出现（干净文档里 `checks` 只有上面 8 条）。

| 判定 | 有依据的算法 | 报什么样 | 不报的情形 |
|-|-|-|-|
| 章节标题缺失 | ① 差集：原文标题行（已判 `heading` 的块，加上形如「编号 + 标题」或章节词开头的行）减去 `sections` 的标题集合；② 断号：一级编号缺哪个号 | `p2「2 Method」在原文标题行里，sections 里没有` / `编号 1 没有对应标题（sections 里只有 2、3、4）` | 标题行与 `sections` 一致且编号连续；编号从 3 起又没有 Abstract 的节选片段不按断号报（原文本来就没有前两节） |
| 跨页断句 | 相邻页：上页最后一个正文块没有句末标点、下页首个正文块被 `postpass` 标了 `continued_from`，即同一句被页分隔 | `p1 末段「…and is left unterminated」没有句末标点，p2 首段「clusters the line starts…」接着写 → 同一句被页分隔` | 上页已收句、或下页另起一段 |

两条都给页码与原文片段，`stats.heading_missing` / `stats.cross_page_splits` 记条数。都不压 `status`：这是版面边界，不是解析失败。

## 6 输出契约

回答：`result.json` 每个字段装什么，平台的三个字段怎么对上。

| 字段 | 内容 |
|-|-|
| `case_id` | 取 `case.json` 的 `case_id`；缺省用 `--case-id`，再缺省 `case` |
| `status` | 四态（题面点名）＋ 一种输入缺失：`success` 成功／`partial` 部分完成／`undetermined` 无法判断（打开过但一个字都没抽到）／`refused` 拒答（加密且一页都打不开，不解密不猜内容）／`blocked`（输入里没有 PDF 或指定的 PDF 不存在） |
| `status_zh` | 上面四态的中文：成功／部分完成／无法判断／拒答；`blocked` 原样 |
| `运行状态` | `{status, status_zh, reason, n_pages, n_gaps, exceptions[], handover}`：`exceptions` 是本份命中的异常码，`handover` 写可人工接管的具体文件 |
| `exceptions` | 五类异常版式逐条 `{code, 类型, 触发, 处置, 影响状态}`：E01 加密 PDF（实测 `refused`）／E02 无文字层扫描件（空白页实测 `undetermined`）／E03 图片型表格（含网格过小被丢弃、只有表题无网格两种）／E04 乱码字体／E05 页码错乱·跨页；没命中就是空数组 |
| `table_drops` | 网格过小未出表的记录：页码、行列、填充格、bbox、判据。这类网格多半是图框或页底横线，不出空文件 |
| `效率度量` | 页数、块数、带实测 bbox 的块、需人工确认项、可直接接续的产物、重跑轮次 + 口径；数的是「下一环节还要人工补多少」 |
| `baseline` | 读 `examples/baseline/baseline_阅读01.json`：同输入白模对照 13 项 + 第三方（pypdf）对照，含复算命令 |
| `异常命中` / `异常全检` | 只列命中的异常码 / 本次检查了几类；`exceptions` 仍是五类全列 |
| `页边与图内文字` | pypdf 能抽出、版面流程没覆盖到的行（页边戳记、图内文字）：页码 + 原文 + 8 字窗口已覆盖率；只补录，不进栏序 |
| `checks.文字覆盖率` | 块文本字符 / pypdf 原文；差额写来源。真论文 96.7%、合成页 97.3%、中文页 100% |
| `handover` | 可人工接管位置（`work/parse_raw.json`、`out/blocks.json`、`out/unreadable.md`、`out/tables/`…），拒答/无法判断时写明先补什么源 |
| `状态口径` | 一句话解释五种 status 的边界，免得读的人把 `partial` 当失败、把 `success` 当全对 |
| `source` | `path` `sha256`（前 16 位）`n_pages` `parsed_pages` `encrypted` |
| `docmeta` | `title` `authors` `affiliation` `abstract` `keywords`；标题取页面最靠上的 title 块单块，作者取标题下方 8 倍字号窗口内的人名块，单位取该窗口内含机构词或公司名的一块，摘要取 Abstract 之后到下一个标题/图注/公式/表/脚注/关键词之前；取不到是空串，不编 |
| `stats` | `pages` `parsed_pages` `blocks` `body_blocks` `headings` `tables` `formulas` `captions` `references` `headers` `footers` `bbox_estimated` `columns` `chars` `mojibake_ratio` `elapsed_s` |
| `sections` | 嵌套树，节点含 `title` `level` `page` `bbox` `children` |
| `tables` | `no` `page` `n_rows` `n_cols` `path` |
| `formulas` | `page` `no` `text` `bbox` |
| `figures` | `page` `text` `bbox`，取自 `caption` 角色块 |
| `references` | `page` `text`，取自 `reference` 角色块 |
| `deliverables` | `kind` `path` `bytes`；表格项另带 `table_no` `n_rows` `n_cols` |
| `evidence` | `unit`=`page+bbox`，`blocks`=`blocks.json`，`note` 说明实测框与 `bbox_est` 的区别 |
| `gaps` | 字符串数组，每条对应具体页、比例或页集；无文字层页、栏序未验证、中文提示这类版面边界**不压 `status`** |
| `checks` | 固定项：`页覆盖` `表格列数一致` `有正文` `页眉页脚已剔除` `公式原文保真` `表格单元归属` `正文区外的块` `区块均有依据`；条件项：`章节标题缺失` `跨页断句`。各带 `ok` 与 `detail` |
| `规则命中` | 块角色计数、每页判定的栏数、表格网格行列、borrow 实测/推算框数、规则说明 |
| `output_contract` | 键取自 `case.json`；每个键给**摘要 + 指针**：解析结果给页数/标题/作者/章节/表/公式/图/脚注/段/参考文献条数，表格给 `{no, page, n_rows, n_cols, path}`。全文在同名字段与 `parsed.md`，不再整份内嵌（600 KB 的 result.json 评审读不动） |
| `output_contract_echo` | 每键 `{status: full 或 partial, source}` |

平台字段映射：`run.py` 按平台字段名精确匹配，命中即装真实内容。

| 平台字段 | 回显内容 | 状态 |
|-|-|-|
| 阅读/解析结果 | `{pages, title, authors, affiliation, abstract_chars, headings[], tables[], formulas[], references}` | `full` |
| 证据与边界 | `{unit, measured_blocks, estimated_blocks, sample[3], checks, gaps}` | `full`（有实测框时） |
| 运行状态 | `{status, reason, n_pages, n_gaps}` | `full` |

## 7 限制

回答：没覆盖什么，已知但未修的缺陷有哪些。

- 无 OCR：扫描页只记 `gaps`，不调外部识别。
- 图片型表格与跨页续表不合并；合并单元格按最小网格输出，不推断跨行跨列；不做上下标还原，不转 LaTeX。
- 只有表题、没有网格线的表（booktabs 等无线表）：先用 `chunks` 引擎的逐格坐标重建（右缘取短格 95 分位、整行 >70 字符截断、正文味格与填充率门槛；同一 y ±3pt 的段归一行，列数取各行格数的众数）；过不了三道门槛（填充率 ≥0.5、单字符碎片 ≤15%、2 列且行数 >12 判为双栏正文）时，改用 layout 模式的空格版式把这段整段抄进 `tables/tableN.md`（固定宽度 text 块，**不做单元格合并**），正文留一行指针 `〔表 第 N 页｜tables/tableN.md｜无线表，按版面整段保留〕`，并把这段文字对应的块标 `table_text` 不再进正文。这条只在表题横跨 ≥60% 页宽时启用：双栏页上表只占一栏时，layout 每一行会把另一栏正文一起带进来。两样都不成时退回只记表题（`why=table:caption_only`）。
- 乱码率高（`stats.mojibake_ratio > 2%`）时状态降为 `partial`；样本可用 `python examples/make_garble.py --src <PDF> --out <乱码 PDF>` 现场造（把字体 /ToUnicode 全映射到 U+FFFD）。
- 公式结构：用 `chunks` 引擎按「行」对齐公式文本，上下标按字号与基线偏移挂到最近的同向主段上；`formulas[].inline` 是带 `^{}`/`_{}` 的渲染串，`original` 保留原文。多行分式/根号仍可能挂错，产物里两者都留，不猜。
- 旋转文字（页边页码、水印）：解析库（pypdf layout 模式）不提取，只把警告写进 `gaps`，不补猜。
- 表格线围成的区域内、落不进任何单元格的文字仍会被丢弃（`assign` 的未归属列表没有接进 `gaps`）。
- 中文标题层级只按编号点数判；行内字距极端时标题行分段可能不准，`gaps` 会写一条。

### 已知缺陷（未修）

| # | 缺陷 | 证据 | 使用时的含义 |
|-|-|-|-|
| 1 | bbox 分两种：`bbox_est=True` 的块仍是推算框（页宽 × 字符列 / 100） | `layout.py:235-244` | 这类块只作指示；未标 `bbox_est` 的块是 visitor 实测坐标 |
| 2 | 落不进任何单元格的表格文字被丢弃：`assign` 返回未归属列表，两处调用都没接 | `tables.py:78-94`、`pdfparse.py:282` | 这类丢字不进 `gaps`，缺口看起来为空 |
| 3 | 无 PDF 或 `--pdf` 指向的文件不存在时，写 `status=blocked` 的 `result.json` 与 `missing_input.md`，再退出 1 | `run.py:311-345` | 调用方直接读 `status`，不必靠文件缺失推断 |
| 4 | 整宽单栏页不触发栏序提示；只有正文宽度 < 页宽 45% 的单栏页才写 `gaps` | `run.py:382-397` | 窄栏页可能被判成单栏，需要人工看一眼 |
| 5 | `页眉页脚已剔除` 是实测量：检出数 >0 且 `parsed.md` 无残留才 `ok` | `run.py:420-431` | 检出 0 表示未识别，不等于已剔除 |
| 6 | 多个 PDF 只读按路径排序后的第一个 | `run.py:333` | 多篇输入必须逐篇调用，不能一次传两个 |
| 7 | 只有一页的 PDF 检不出页眉页脚（重复判据需要 ≥2 页） | `pdfparse.py:309-312` | 单页输入的 `checks` 该项为 false |

## 8 异常处理

回答：每种异常落到什么状态、调用方怎么接。**五类异常版式都进 `result.json.exceptions`**，逐条带
`{code, 类型, 触发, 处置, 影响状态}`；命中的码同时写进 `运行状态.exceptions`。

| 情况 | 行为 | 状态 |
|-|-|-|
| 输入里没有 PDF | 写 `result.json` + `missing_input.md`（列出找过的判据与要补什么）后返回 1 | `blocked` |
| `--pdf` 指的文件不存在 | 同上，另写 `missing_input.md`；不再抛栈 | `blocked` |
| PDF 有页树但 0 页 | `gaps` 记「未解析出任何页面」，另写 `unreadable.md` | `partial` |
| PDF 损坏，pypdf 抛 `PdfStreamError` | 未捕获，非零退出，不产生 `result.json` | 由调用方判 `blocked` |
| **E01 加密 PDF**：pypdf 抛 `FileNotDecryptedError` | 不试破解口令、不从文件名猜内容；写 `refused` 的 `result.json`（三契约键齐全、内容为空数组）＋`unreadable.md` 写明原因与接管方式，返回 1 | `refused`（拒答）；能打开部分页则 `partial` |
| **E02 无文字层页** | 该页写占位 `_（本页无可提取文字层）_`，`gaps` 记页号，另写 `unreadable.md` 逐页说明 | 有文字页则 `success`；一个字都没抽到则 `undetermined` |
| **E03 图片型表格** | 只输出表格位置、行列数与题注；`cells_filled=0` 时 `exceptions` 记 E03，不从图片里编单元格 | 表格字段标不完整，不单独压状态 |
| **E04 字体缺字 / 乱码** | `gaps` 记乱码比例（>2% 触发 E04），字符原样保留不改写 | 不压状态（涉及页按 partial 口径看） |
| **E05 页码错乱 / 跨页** | 段带 `page_from/page_to` 与 `continued_from`；页数不一致、跨页断句记 `gaps` 与 E05 | 记 gaps，不改正文顺序 |
| 表格线段不足 2×2 | 不当表格，文字留在正文 | 不记 `gaps` |
| 中文正文 | `gaps` 记中文页字数，提示标题层级需人工核对 | 不压状态 |

拒绝与无法判断都要给「可人工接管位置」：`handover` 字段点名 `work/parse_raw.json`、`out/blocks.json`、
`out/unreadable.md`、`out/tables/` 里的哪一份能接着做。

## 9 自查与预算

回答：跑完怎么验，代价多大。

```bash
python run.py --input ../_cases/two_column --work w --out o
python -c "import json;r=json.load(open('o/result.json',encoding='utf-8'));print(r['status'],r['gaps'],r['checks'])"
```

1. `result.json` 存在；缺失按第 7 节第 3 条计 `blocked`。
2. `status` 为 `success` / `partial` / `undetermined` / `refused` 之一：`success` = 有页解析出来且抽到真文字；`partial` 时看 `unreadable.md` 与 `gaps` 说明哪几页读不出；`undetermined` = 打开了但一个字都没抽到（如纯图形页）；`refused` = 加密且打不开。`status_zh` 给中文，`handover` 给接管位置。
3. `checks["页覆盖"].ok` 为 true，即 `parsed_pages` 等于 `n_pages`。
4. `checks["表格列数一致"].ok` 为 true，即每张表各行等宽。
5. `stats["mojibake_ratio"]` ≤ 0.02。
6. `output_contract` 的键数等于 `case.json` 的键数，且每个键都给摘要并指到实际产物（标题/章节数/表格文件路径）。
7. 抽 3 条 `blocks[].bbox` 与原文对照：未标 `bbox_est` 的应当落在正文列内；标了的按推算框对待。
8. 第 5.1 节两条条件项：有就必在 `checks` 与 `gaps` 里出现并带页码与原文片段，没有就两条都不出现
   （`stats.heading_missing` 与 `stats.cross_page_splits` 同时为 0）。

包内四份版式样例（`examples/make_cases.py` 生成）：

| 样例 | 版式 | 实测要点 |
|-|-|-|
| `_cases/single_column` | 单栏英文，2 页 | 编号 `1.` 标题 5 个、页眉页脚 2+2、参考文献 3 |
| `_cases/two_column` | 双栏英文，2 页 | 左栏先于右栏、公式 `S = A / N (1)` 合并、题注 1 |
| `_cases/table_grid` | 单栏表格，2 页 | 4×5 网格 1 张、表题在表前、单元格文字不进正文 |
| `_cases/chinese` | 单栏中文，2 页 | 标题/作者/单位/摘要可出，`gaps` 记中文页字数 |

预算：2 页样例 0.1 s（本地 CPU，实测 `elapsed_s` 0.1）；按 0.05 s/页外推，50 页 <5 s（本地 CPU，无模型）；模型请求 0 次；单次运行受平台 900 s 上限。

## 10 题目对齐

回答：题目的四个轴各由什么机制接住。

| 评分轴 | 机制 | 输出字段 | 自查步 |
|-|-|-|-|
| 提得全 | layout 模式逐段取文，按页分块，跨页重复的页眉页脚剔出正文 | `parsed.md`、`stats`、`checks["页覆盖"]` | 第 9 节第 3 条 |
| 排得对 | 表格单元格先剔除再聚栏，栏左→右、栏内上→下 | `blocks.json` 的 `col`、`stats["columns"]` | 第 9 节第 2 条 |
| 拆得清 | 标题层级、标题/作者/单位/摘要、表格网格、公式编号 | `docmeta`、`sections`、`tables`、`formulas` | 第 9 节第 4 条 |
| 核得回 | 每块给 `page` 与实测 bbox；实测不到的块标 `bbox_est` | `evidence`、`blocks.json` | 第 9 节第 7 条 |

## 值不值得看，看这两个文件

| 想知道的 | 看哪 |
|-|-|
| 与现成工具比，边界在哪、做不到什么 | `docs/对比与边界.md`；小基准 `docs/benchmark.md`；消融 `docs/ablation.md` |
| 每条结论的出处 | `result.json` 里带出处的那几个字段，见上面的输出契约表 |

## 判断层：块归属章节

归到哪一节优先由调用方模型判；`caption`/`table`/`formula` 不进判断项，按题面「图表与公式不要求理解科学含义」由脚本按阅读顺序定（`exempt` 列明）。

| 判断项 | 填什么 | 由谁核 |
|-|-|-|
| 块属于哪一节 | `judgments.json` 的 `section`，取该块候选里的标题 | `run.py`：`in_candidates` |
| 依据 | `basis`：该块原文的逐字片段 | `run.py`：`basis_verbatim` |

两种情形：

| 情形 | 行为 | 判断层 `status` | `block_sections.json` |
|-|-|-|-|
| 给了 `judgments.json` | 用模型的 `section` | `filled` | 只含已判条目，`by=调用方模型` |
| 没给 | 脚本候选补满块→节，逐条标「脚本候选（未经模型复核）」；`gaps` 记补了多少块 | `provisional` | 全量（`judged=n`），`by` 标明来源 |

先跑一次出 `--out/block_section_worklist.md` 判断单；模型写 `judgments.json`（缺省读输入目录或 PDF 同目录，也可 `--judgments` 指路径）；再跑一次，`判断层` 落进 `result.json`，全量块→节写 `--out/block_sections.json`。键与填写格式见 `rules/parse_rules.md` §10。脚本归属同时作为候选列出，模型可按判断单覆盖。

## 维护

| 项 | 内容 |
|-|-|
| 版本 | 见 `environment/resources.yaml` 的 `version`；每次改动同步递增 |
| 更新方式 | 改 `run.py` 或 `scripts/` 后跑包内示例，`result.json` 的 `status` 与 `checks` 不变坏才保留 |
| 维护者 | 本 Skill 由参赛者维护；问题与建议写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 反馈渠道 | 断网环境用包内 `docs/对比与边界.md` 记录已知问题；联网时用仓库 issue |
| 已知限制 | 见 `docs/对比与边界.md` 的「边界」一节，与 `result.json` 的 `gaps` 同源 |
