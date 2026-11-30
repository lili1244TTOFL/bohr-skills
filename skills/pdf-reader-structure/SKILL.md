---
name: sci-pdf-structured-reader
description: 适用于要把有文字层的科研 PDF 拆成可继续处理结构的场景：要正文、章节层级、表格网格、公式上下标、图位与题注、脚注、参考文献，并且每条都要能指回页码与区块。输入一份 PDF 与 case.json，输出 parsed.md、blocks.json、sections.json、tables/、formulas.json、symbols.json 与 result.json。不做 OCR、不翻译、不解释图表与公式的科学含义。
---

# 科研 PDF 结构化阅读

## 1 用途

输入一份有文字层的科研 PDF（可带 `case.json`）。本 Skill 产出 `out/result.json`（主结果 + 状态 + 检查 + 缺口 + 异常 + 基线 + 判断分离）、`out/parsed.md`（阅读顺序正文，可继续编辑）、`out/blocks.json`、`out/sections.json`、`out/tables/tN.md`、`out/formulas.json`、`out/figures.json`、`out/footnotes.json`、`out/symbols.json`、`out/excluded.json`，中间记录写 `work/`。不产出预生成答案。

| 产物 | 内容 |
|-|-|
| `out/parsed.md` | 阅读顺序正文；同段的块只写一次正文，后出现的锚点标「已并入上段」；每块带 `<!--块id-->`，页边界带 `<!--page N-->`；末段列已剔除项与续接判定 |
| `out/blocks.json` | 块数组：`id` `page` `role` `para` `text` `bbox` `size` `column` `source{unit,page,bbox,line_ys}` |
| `out/sections.json` | 标题树：`title` `level` `编号` `page` `bbox` `band` |
| `out/tables/tN.md` | 每张表的 Markdown 网格（来自矢量线重建，不来自空格） |
| `out/formulas.json` | 公式：编号、渲染、上下标（字号 + 基线偏移）、依据 |
| `out/figures.json` `footnotes.json` `symbols.json` `excluded.json` | 图落点与题注、脚注（横线以下）、符号码点、已剔除的页边项 |
| `work/run.log.md` | 每条命令的时间、退出码、耗时、计数（自动追加） |
| `out/result.json` | 主结果 + `status` + `checks` + `gaps` + `异常` + `baseline` + `判断分离`；顶层带 `case_id` 与 `output_contract` 回显 |

不做：不 OCR（扫描件只记未读）、不翻译、不改写原文、不解释图表与公式的科学含义、不猜缺失内容。

## 2 适用条件

| 能用 | 不能用（按 `rules/anomaly.md` 记异常，不进正文） |
|-|-|
| PDF 有文字层，能抽到文字与坐标 | 加密 PDF：报 `blocked`，不猜 |
| 单栏、双栏、多栏、跨栏、跨页 | 整份无文字层的扫描件：逐页记未读，`partial` |
| 有矢量线画的表格；有 `(N)` 编号的公式 | 纯图片表格：记 bbox 与题注，`cells=[]` |
| 字体带 `/Differences` 或 `/ToUnicode` | 字体映射不到的字：逐个记，不猜 |

## 3 调用：四步，第 2 步是你干

```bash
# 0 环境：Python 3.10+，只用标准库；无第三方依赖
python --version

# 1 取证（脚本）—— 出 work/evidence.json、evidence.md、worklist.md、layout_hypothesis.md
python run.py --stage evidence --case <案例目录或 case.json> --work <work目录> [--pdf <pdf>]

# 2 判断（你自己，必经）—— 读 work/worklist.md 第 0 节，写 <work>/judgments.json
#    跑完第 1 步时 stdout 会打印「下一步请你填写 <work>/judgments.json」

# 3 组装 + 回核（脚本）—— 出 out/ 全部产物 + out/result.json + work/recheck.json
python run.py --stage finalize --work <work目录> --out <out目录> [--judgments <json>] [--baseline <json>]

# 4 自查（脚本）—— 门全过、parsed.md 与 blocks 对齐则 PASS
python run.py --stage verify --out <out目录>
```

一条命令跑完第 1、3 步（判断仍是缺的）：`--stage all`。**不要**用 `all` 代替第 2 步。

路径约定：`--work` 与 `--out` 必须在包外，例如 `--work /app/work --out /app/output`。不写回包内。

### 3.1 填判断文件（必经步骤）

| 项 | 内容 |
|-|-|
| 你是谁 | 执行本 Skill 的模型就是判断者。脚本只给证据与候选，判断必须由你写进文件 |
| 路径 | `<work>/judgments.json`，与第 1 步生成的 `worklist.md` 同一目录；`--work` 用哪个目录就写那个目录 |
| 时机 | `--stage evidence` 跑完之后、`--stage finalize` 之前。跑 `finalize` 时脚本先读它，读不到就进 `unjudged` |
| 读什么 | `work/worklist.md` 第 0 节（判断须知）、第 1.5 节（版面假设）、第 2-6 节（待判条目）、第 1.6 节（编号线索） |
| 写什么 | `{"case_id", "轮次", "确认读过工作单": true, "items": [{id, decision, reason, basis}, ...]}`，一条四字段 |
| 取值域 | 按 id 前缀写死：`role:` 17 个角色；`para:` `新段` 或任一 `P<页>-B<序>`；`cont:` `续接`/`新段`；`sec:` `层级1/2/3`/`不是标题`；`table:` `表头N行`；`eq:` 渲染串；`sym:` `U+XXXX`/`无法映射`；`hyp:` `成立/不成立/未定`；`num:` `有缺口/无缺口` |
| 覆盖 | `role:`/`para:`/`cont:`/`table:`/`eq:`/`sym:`/`hyp:`/`num:` 一条不能少，`sec:` 候选不能少 |
| 不填的后果 | 判断层 `status=unjudged`、`decided_by=rule`，顶层 `status=partial`，`gaps` 出 `G01`（未判块）与 `G02`（未判续接），并写 `work/judge_auto.json`（脚本代行草稿，不是判断） |
| 判不全的后果 | 判了一部分 → `status=provisional`，缺的条目仍进 `gaps.G01/G02` |
| 填对的标志 | `判断分离.判断.status=filled`、`checks.C03` 的「规则代判块=0」、`checks.C17` pass |

模板：第 1 步会写 `work/judgments.template.json`（脚本给候选值），复制成 `judgments.json` 后逐条改也行；但**每条都要有你自己的 reason 与 basis**，空着不算判。

## 4 环境与依赖

| 项 | 值 |
|-|-|
| 解释器 | Python ≥ 3.10（用到 `re` `zlib` `json` `argparse`） |
| 第三方依赖 | 无。`lib/textract.py` 自带 PDF 对象扫描、FlateDecode 解压、内容流解释、字体差异表与 `/ToUnicode`、预定义 UCS-2 CMap |
| 出处 | 全部代码在本包 `run.py` 与 `lib/` 下，无外部下载 |
| 体积 | 文本文件 ≤ 50 个、单文件 ≤ 500KB、合计 ≤ 2MB、无符号链接（题面第 78 行） |

## 5 判断层契约（哪些字段你填、填成什么、谁校验）

判断只认一种格式：`items[{id, decision, reason, basis}]`，id 带类型前缀。

| id 前缀 | 你填什么 | 形状 | 谁校验 |
|-|-|-|-|
| `role:<块id>` | 块的语义角色 | `rules/roles.md` 的 17 个值 | `checks.C03`（规则代判块必须为 0） |
| `para:<块id>` | 段落归属 | `新段`，或本文档任一 `P<页>-B<序>` | `checks.C10` / `C16` |
| `cont:<from>-><to>` | 续接候选 | `续接` / `新段` | `checks.C04` |
| `sec:<块id>` | 标题层级 | `层级1/2/3` / `不是标题` | `lib/assemble.py` 回查块；`checks.C18` 之外按条记 |
| `table:<表id>` | 表头行数 | `表头1行/2行/3行` | `checks.C05` |
| `eq:<公式id>` | 渲染结果 | Unicode 字符串（`x²`、`N_k`） | `checks.C06`（字符 ⊆ 取证字符集） |
| `sym:<SYMn>` | 字符码点 | `U+XXXX` 或 `无法映射` | `checks.C12` |
| `hyp:<H1-H4>` | 版面假设判定 | `成立` / `不成立` / `未定` | `checks.C18`（门） |
| `num:numbering` | 编号序列缺口 | `有缺口` / `无缺口` | 产物 `编号缺口` 字段 + `证据与边界` |
| `reason` / `basis` | 理由与依据 | 自由文本，basis 给字号/坐标/文本片段 | 人工复核；空 basis 不算判 |

### 5.2 预算

题面给 64 次请求、900 秒、单次 16384 tokens（第 78 行）。按页一批（每页 role+para ≤ 40 行）+ 续接/章节/假设/编号一批 + 表/公式/符号一批 + 复核一批 ≈ **5 次**；页多时先加每批行数，再降粒度；额度不够时在 `gaps` 写明哪几条没判，**不许退回纯规则**。

## 6 输出：产物结构（`out/result.json`）

顶层固定这些键，不为别的格式让步：

| 键 | 内容 |
|-|-|
| `case_id` | 回填 `case.json` 的值 |
| `output_contract` | 逐字回显 `case.json` 的字段数组 |
| `status` | `success` / `partial` / `blocked` / `refused`，**只在顶层**，`运行状态` 里不再放一份 |
| `checks` | 每条 `{id, 判据, 门, 结果, 证据, decided_by}`；19 条（C01-C19），门 13 条 |
| `gaps` | 每条 `{code, 类别, 内容, 位置, 影响, 处置}`；码 G01-G07 |
| `异常` | 题面点名的 8 类，每条 `{code, 类型, 触发条件, 观测, 命中, 处置}` |
| `statistics` | 现算的 40+ 项计量：块角色分布、字号/字体分布、页面类型、栏数分布、字符数、跨页段、bbox 来源、`mojibake_ratio` 等 |
| `版面假设` | `{回填提示, 条目[{id, 假设, 取证线索, 判定, 依据, 成立}], 成立率, 判定条数}` |
| `baseline` | 从 `examples/baseline/case_<case_id>.json` 读；没有同名基线时写 `来源: null` 并降级（不 FAIL） |
| `判断分离` | `取证` / `判断` / `回核` 三段，各自指向 `work/` 下的记录文件与条目数；`判断.status` 取 `filled/provisional/unjudged` |
| `阅读/解析结果` `证据与边界` `运行状态` | `output_contract` 的三个字段，`full` 档，不写成指针 |
| `变更记录` | 这次改了哪些角色、合并了哪些段、判了哪些续接、哪些版面假设 |

判断层 `status` 三值的判定条件：

| status | 什么时候 | `decided_by` | 产物是什么 |
|-|-|-|-|
| `filled` | 收到 `judgments.json`，且 all 条目齐、无非法值 | `model` | 模型判断 |
| `provisional` | 收到文件但条目没判全或有非法值 | `model`（缺的按规则候选） | 模型判断 + 规则补齐，缺的进 `gaps` |
| `unjudged` | **没有**模型判断文件 | `rule` | 规则候选草稿，写 `work/judge_auto.json` 并注明「脚本代行，不是模型判断」 |

三条硬规矩：

1. `stage_judge(evidence, judgments_path)` 是判断层唯一入口，签名里带模型文件路径；读不到返回 `unjudged`，不自己算结论。
2. 脚本**不写** `judgments.json`：模板写 `judgments.template.json`，代行草稿写 `judge_auto.json`，名字都不与模型文件相同。
3. `prompts/judgment.md` 被 `run.py` 读进 `work/worklist.md` 第 0 节；`prompts/selfcheck.md` 被读进 `work/recheck.json` 的 `回核提示.原文`。两份都在 `environment/resources.yaml` 里登记。`checks.C17` 核 status 与实收模型判断是否一致。

`status` 的算法：有 fail 的门或有 `gaps` → 至多 `partial`；`PDF 不存在`、加密、脚本异常 → `blocked`。


## 7 异常处理

逐条见 `rules/anomaly.md`，8 类都在 `result.json.异常[]` 里各占一条，`命中=true` 的必须写处置落点：

| code | 类型 | 本包怎么处置 |
|-|-|-|
| A01 | 加密 PDF | 报 `blocked`，不解密不猜 |
| A02 | 无文字层扫描件 | 逐页记未读，`partial`，不 OCR |
| A03 | 图片型表格 | 记 bbox 与题注，`cells=[]`，进 `gaps` |
| A04 | 乱码字体 | 按 `/Differences` 映射并记码点；映射不到进 `读不出` |
| A05 | 页码错乱 | 记 fail，正文按物理页序 |
| A06 | 材料缺失 | 写清找了哪些路径，`partial`/`blocked` |
| A07 | 无法判断 | `decided_by=rule` + `gaps`，`status` 至少 `partial` |
| A08 | 运行失败 | `blocked`，写出异常与已落盘产物 |

## 8 Gotchas（没写就会做错）

1. **图数按 `Do` 落点算**，不按 `/XObject` 资源算。三页都声明同一个 `Im1`，实际只落 1 页 → 图 1 张。
2. **两栏同基线不能并成一句**。`layout` 按横向间距 > 2.2 倍字号断开；判角色时别看成一整行。
3. **页眉在 y ≥ 页高 − 62**，标题在页顶正文区。尺子量，别按「第一行」。
4. **脚注靠全宽横线定位**，不靠字号。横线以下、页脚带以上才是脚注区。
5. **两张表左右边界相同也可能不相接**，别并。
6. **上下标靠字号与基线偏移**（例如 6.5 与 ±7/−4），不靠语感。
7. **续接只标不挪**：版面顺序不动。
8. **编号缺口照实记**：从第 2 节开始就记缺口，不补第 1 节。
9. **`status` 只放顶层**；`运行状态` 放已完成/未完成/原因/可人工接管位置。
10. `examples/` 下的示例结果标了「示例」，不许当正式案例结果。
11. **判断要落到成品**：判了同段，`parsed.md` 就必须只出现一次正文；只写进 `judgments.json` 不算（`checks.C16` 会抓）。
12. **资源声明不等于落点**：`pages[].declared_images` 是资源里声明的，`pages[].images` 是实际 `Do` 的；图数只认后者，两者都记进 `evidence.json`，`未报告与不确定` 里写明差数。

## 9 验证：成立的样子

```bash
python run.py --stage verify --out <out目录>
```

要同时满足：

1. 退出码 0，输出 `verify: PASS`。
2. `out/result.json` 有第 6 节的全部顶层键；`status` 在四值内；门全 `pass`；`status=success` 时 `gaps` 为空。
3. `out/parsed.md` 里能查到 `blocks.json` 每一块的文字；块数 = `blocks.json` 条数。
4. `checks.C03` 的 `已判块 = 应判块`（判断层没缺）。
5. `checks.C10` 无丢失项（每块/每格/脚注/题注都在 `parsed.md`）。
6. `checks.C16` 判为同段的多个块，正文在 `parsed.md` 里只出现一次（判断落到成品，不是只写进 JSON）。
7. `checks.C17` 的 `判断层 status` 与「模型判了几块」一致：`filled` 必须全判，`unjudged` 必须零判。
8. `checks.C18` 四条版面假设都有 `成立/不成立/未定`，`版面假设.成立率` 有值。
9. `checks.C19` 的 `statistics` 项数 ≥ 25（现算，不是常量）。
10. `checks.C15` 的 `资源声明` 与 `实际落点` 分别有数（图数按落点算）。
11. `work/run.log.md` 有本轮每条命令的时间、退出码、耗时。
12. 有同名基线时 `baseline.汇总.本次带证据 ≥ 基线带证据`；没有同名基线时 `baseline.来源=null`，增益写「不可比」，不 FAIL。

## 11 限制

- 只做有文字层的 PDF；扫描件记未读，不 OCR。
- 不合并跨页续表；不解释图表与公式的科学含义（题面明说不要求理解科学含义）。
- 表格靠矢量线重建；无线表格会退化成文字块，`tables` 为空。
- 字体只覆盖 `/Differences` 字形名、`/ToUnicode` CMap、WinAnsi；映射不到的字进 `读不出`，不猜。
- 旋转页、自由排版会失效；行内公式只按正文处理。
- 事实表是案例级的：基线按 `examples/baseline/case_<case_id>.json` 存；没有同名基线时降级为「无同输入对照」，增益不可比，但**不**因此判 FAIL。
- 版面假设是**假设**：脚本给四条与线索，成立与否由模型判；判错也要记，`成立率` 只是本次自评，不是基准分。
- 多案例实测只覆盖 5 份造出来的版式样本（`tests/cases.md`），不是平台三案例。
- 完整边界与覆盖矩阵见 `docs/对比与边界.md` 第 6、7 节。

## 12 自查

| # | 查什么 | 命令或落点 | 成立的样子 |
|-|-|-|-|
| 1 | 产物齐、门全过 | `python run.py --stage verify --out <out>` | 退出码 0，`verify: PASS` |
| 2 | 判断层收到模型输入 | `result.json.判断分离.判断.status` | `filled`（不是 `unjudged`/`provisional`） |
| 3 | 判断落到成品 | `checks.C16` | pass（同段只输出一次正文） |
| 4 | 判断层 status 没造假 | `checks.C17` | pass |
| 5 | 每块有 page+bbox | `checks.C02` | pass |
| 6 | 字没丢没添 | `checks.C10`、`checks.C06` | pass |
| 7 | 基线可比 | `baseline.汇总` | `本次带证据 ≥ 基线带证据` |
| 8 | 运行有日志 | `work/run.log.md` | 每条命令一行，含退出码与耗时 |
| 9 | 包体合规 | `tests/README.md` T5 的命令 | 扩展名只 `.md/.py/.json/.yaml/.txt`；≤50 文件；无 `__pycache__` |

跑法见 `tests/README.md` 的 T0-T5；不成立就按 `prompts/selfcheck.md` 逐条处理，处理不了进 `gaps`。

## 13 检查码表

`checks` 的 19 条（`门=true` 的必须过，否则 `status` 至多 `partial`）：

| 码 | 查什么 | 门 |
|-|-|-|
| C01 | 每页有 mediabox 与文字层 | 是 |
| C02 | 每块有 page+bbox 且在页内 | 是 |
| C03 | 每块有模型判的角色 | 是 |
| C04 | 续接候选全判 | 是 |
| C05 | 表格行列对齐、多表不重叠 | 是 |
| C06 | 公式有渲染 + 上下标有依据 + 不添字 | 是 |
| C07 | 图有 bbox 与题注、图数 = 落点数 | 是 |
| C08 | 文档里有的结构产物里都有（文档没有的不算缺） | 否 |
| C09 | 栏优先、栏内 y 单调 | 是 |
| C10 | 取证文字都能在 `parsed.md` 找到 | 是 |
| C11 | 每页至少剔除 1 条、页边项跨页重复 | 否 |
| C12 | 符号码点与字符一致 | 否 |
| C13 | baseline 可读、case_id 一致 | 是 |
| C14 | `status` 与门一致 | 否 |
| C15 | 资源声明与实际落点分别记 | 否 |
| C16 | 同段只输出一次正文 | 是 |
| C17 | 判断层 status 与模型判块数一致 | 是 |
| C18 | 版面假设四条都有判定 | 是 |
| C19 | statistics 现算且 ≥ 25 项 | 否 |

`gaps` 的 7 个码：`G01` 未判块、`G02` 未判续接、`G03` 结构缺项、`G04` 基线不符、`G05` 门未过、`G06` 判断层状态不符、`G07` 版面假设未回填。

## 14 文件地图

| 想了解 | 看 |
|-|-|
| 判什么、怎么判（角色与段落） | `rules/roles.md` |
| 版面判据（栏、表、公式、图、页边） | `rules/layout.md` |
| 证据单位与守恒 | `rules/evidence.md` |
| 8 类异常怎么判怎么处置 | `rules/anomaly.md` |
| 判断层提示与反例（判前必读） | `prompts/judgment.md`（`run.py` 会把它读进 `work/worklist.md` 第 0 节） |
| 判完怎么复核 | `prompts/selfcheck.md`（`run.py` 会把它读进 `work/recheck.json` 的 `回核提示`） |
| 最小调用示例 | `examples/call.md`、`examples/case.json`、`examples/baseline/case_<case_id>.json` |
| 与白模的逐评分点对照、边界、预算 | `docs/对比与边界.md` |
| 回归怎么跑 | `tests/README.md`（T1-T5） |
| 造版式样本 | `tests/make_cases.py`（5 份，含缺字） |
| 5 份样本的实测表 | `tests/cases.md` |
