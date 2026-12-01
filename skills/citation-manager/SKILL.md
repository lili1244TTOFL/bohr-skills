---
name: citation-manager
description: 适用于给中英文论文补引用、重排编号、合并重复文献、核对正文与文献表的场景：输入 docx 稿件加 BibTeX/RIS/EndNote 文献库，两段式——脚本取证出可改的稿件文本，调用方模型判断哪句要引、配哪篇、文献表怎么排，脚本再把模型改后的文本写回 docx 并复核。判断归调用方模型，脚本只取材料与复核，不代写成品。
---

# 引用管理（判断归你，脚本只取材料与复核）

## 1 用途与适用条件

你就是执行这个 Skill 的模型。判断全归你：哪句要挂引用、挂在哪个位置、配哪条文献、文献表怎么排、哪两条要合并、哪条交作者。脚本只做两件事：第一段把材料摆好，第二段把你改后的文本写回 docx 并跑机械核验。

| 适合 | 不适合 |
|-|-|
| 有 docx 稿件（或 md 稿，`scripts/caseinput.py` 会先转 docx）与 `.bib` / EndNote / RIS 文献库 | 只有 PDF 没有可编辑稿：先拿到源码或 docx |
| 要补引用、改号、合并重复条目、按 GB/T 7714-2015 / APA 7 / IEEE 出文献表 | 要判文献内容真伪：本包只取 DOI/题名事实，不替你下真伪结论 |
| 要逐条留下「这句为什么挂这条」的记录 | 公式语义、图片内容识别 |

## 2 调用：两段式

```bash
# 第一段：只取材料，不出成品
python run.py --stage evidence --input /input --work /app/work --out /app/output

# （中间由你改稿、写文献表、写依据与状态——见第 3 节）

# 第二段：只复核，把成果写回 docx
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

第一段 stdout 报 `paragraphs` / `sentences` / `entries` / `cite_candidates`；第二段报 `status` / `problems` / `entries` / `markers` / `mismatch`。

## 3 六步

| 步 | 做什么 | 产物 | 判定 |
|-|-|-|-|
| 1 | 跑第一段 | `work/manuscript.md`、`work/library.md`、`work/candidates.tsv`、`work/guide.md`、`work/project.json` | stdout `status=awaiting_model_output` |
| 2 | 读 `/input/task.md` 全文、`case.json`、`work/guide.md`、`work/manuscript.md`、`work/library.md` | 无 | 能说出这篇要挂几处、哪些句是自有内容 |
| 3 | 改 `work/manuscript.md`：在该挂的位置写 `[n]`，编号按首次出现从 1 排；只加标记，不改原文措辞、不改行首 `[Pnnn]` | 改后的 `manuscript.md` | 每处 `[n]` 对得上一条文献；原句一字未改 |
| 4 | 写 `work/references.md`：按目标样式逐条渲染，一行一条 `[n] 条目文本` | `references.md` | 字段按类型齐全（作者/题名/年/出处/卷期页/DOI） |
| 5 | 写 `work/evidence.md`（句子片段 → 编号 → 依据）与 `work/review.md`（状态 / 表外情形 / 交作者项） | 两份 md | 三节齐全；没挂引用的段落、库里没用上的条目都要写一句理由；判不了的写 `partial` 并写明缺什么 |
| 6 | 跑第二段，看 `out/result.json` 的 `体检.未过项` | `out/` 下 docx、`refs_rendered.txt`、`result.json` | 未过项不空就回第 3 步改，再跑第二段 |

三条禁止：不许把「脚本代行」写成 `success`；不许改 `manuscript.md` 里的原文措辞；不许把「需作者决定」的项当已处理。

## 4 三个文件怎么写

### 4.1 `work/manuscript.md`

```text
[P004] 睡眠是维持认知功能的基础生理过程。已有研究表明，慢性睡眠限制会导致注意力和执行功能下降。Smith 等[1] 对 1 200 名成年人进行了两周追踪……
[P005] 睡眠限制范式最早由 Van Dongen 等[2] 系统化……
```

- 行首 `[Pnnn]` 是段落锚点，脚本靠 `work/manuscript_pids.json` 找 docx 段落；不要改、不要删、不要自己造段。
- 行内是原文：措辞一字不改，只在需要来源的句子末尾或句中插 `[n]`；一句多引写 `[1,2]`，连续多篇写 `[3-5]`。
- 原稿里已有的 `[n]` 可以挪位置、改编号、删掉；摘要、关键词、致谢、作者简介不挂；自有数据与自有方法不挂。

### 4.2 `work/references.md`

```text
[1] ZHANG Q, LI W. Sleep restriction and working memory: a meta-analysis of effect sizes[J]. Sleep Medicine Reviews, 2019, 46: 1-12. DOI:10.1016/j.smrv.2019.03.002.
[2] VAN DONGEN H P A, MAISLIN G. The cumulative cost of additional wakefulness[J]. Sleep, 2003, 26(2): 117-126.
```

编号从 1 连续到 N，与正文标记一一对应；条目从 `work/library.md` 取，不编造库外文献；库里重复条目合并成一条并在 `evidence.md` 写合并依据。

### 4.3 `work/evidence.md` 与 `work/review.md`

```text
| 句子片段（20 字内，逐字） | 编号 | 依据（库里的 key、题名、DOI、命中词） |
|-|-|-|
| 已有研究表明，慢性睡眠限制会 | [1] | zhang2019：元分析，同自变量同类结果 |
```

```text
## 自报状态
状态：success | partial | blocked
理由：一句话

## 表外情形
| 位置 | 情形 | 我怎么判的 | 依据 |

## 交作者项
| 位置 | 缺什么 | 为什么不能替你补 |
```

`状态` 只能你写：改完且未过项为空写 `success`；有未过项或交作者项写 `partial`；缺稿件/缺文献库写 `blocked`。表外情形可以 0 条，但要写依据。

## 5 状态与对账

| 情况 | 脚本行为 |
|-|-|
| `manuscript.md` 与取证时逐字节相同 | `status=awaiting_model_output`，脚本不代写 |
| `manuscript.md` 里没有任何 `[n]` | 同上 |
| `review.md` 没有 `状态：` 行 | 按 `partial` 记，并在 `gaps` 写明「状态只能由模型写」 |
| 你写 `success` 而体检有未过项 | `体检.与模型状态不符=true`，`status` 仍是 `success`，脚本不改 |
| 你写 `partial` | 原样记 `partial` |

## 6 检查口径（脚本只报事实）

| 检查 | 口径 |
|-|-|
| 编号连续 | 正文出现过的编号去重后应为 1..N |
| 首现递增 | 编号按正文首次出现顺序递增 |
| 标记↔条目 | 每个编号在 `references.md` 有条目；条目没被引用记提示 |
| 原文未改 | 去掉 `[n]` 后每段与 docx 原文逐字一致，不一致报 error 并跳过该段 |
| 上标数 | 写回 docx 后上标 run 数等于正文标记数 |
| 条目字段 | 按 GB/T 7714-2015 查作者/题名/年/出处等字段（`scripts/check_gbt.py`） |
| 成品内部对照 | `scripts/render_audit.py`：A 文献表每条回溯到库、逐项比年份/刊名/卷/期号/页/DOI/出版地出版社、比作者姓、查 et al./等 是否保留、查标点与作者体例；B docx 段落（去掉上标）与 `manuscript.md`（去掉 `[n]`）逐段比、上标序列与标记序列比、docx 文献节与 `refs_rendered.txt` 逐条比；C 文献表顺序与正文首现比 |

## 输出（第二段落盘）

| 文件 | 内容 | 谁产出 |
|-|-|-|
| `out/<原文件名>_cited.docx` | 上标 `[n]` 已插入、文末文献表已按你的 `references.md` 重写的可编辑稿 | 脚本按你的稿写回 |
| `out/refs_rendered.txt` | 文献表纯文本（`[n] 条目`），供复核 | 脚本从 `references.md` 生成 |
| `out/preview/<稿名>.pdf` | 成品 PDF 预览（有 LibreOffice/Word 时生成；没有就 `版本与边界.预览` 报 unavailable） | 脚本渲染 |
| `out/result.json` | 三个中文字段 + `体检` + `gaps` + `steps` | 脚本汇总 |
| `out/report.md` | 状态、未过项、缺口的人读版 | 脚本汇总 |

## 7 预算

两段都是纯本地、零模型请求；请求只花在你读材料与改稿上。`work/candidates.tsv` 只当词面参考，不要求逐条抄；先通读 `manuscript.md` 一次定哪些句要挂，再一次改完。题面给 64 次请求上限，本包用不到那么多。

## 8 异常与限制

| 情况 | 表现与处置 |
|-|-|
| 输入目录没有 docx/md 稿 | 第一段报 `blocked`，`gaps` 写「没找到稿件」；补稿件后重跑 |
| 只给 `refs.txt` 没有 `.bib` | 第一段记 `gaps`「文献表条目仍需从 .bib/导出文件补」；把文献库补进输入重跑 |
| 文献库字段缺（无 DOI/卷期页） | 不让编造；`references.md` 照实渲染，缺字段在 `evidence.md` 或 `review.md` 写明 |
| 离线环境 | 默认不联网；要给 DOI 事实加 `--online-doi`，取不到就在 `review.md` 写「DOI 未核验」 |
| 平台固定案例 | 参赛者拿不到，只用 `examples/` 与自造输入验证 |
| 目标样式 | 只做 GB/T 7714-2015、APA 7、IEEE（`--style`） |
| 公式与图片 | 不解析公式语义、不读图片里的文字 |

## 9 自查

交之前逐条过：

1. `manuscript.md` 里每个 `[n]` 都能在 `references.md` 找到同号条目？
2. 编号是不是按首次出现从 1 连续？
3. 去掉 `[n]` 后，每段和 docx 原文是否一字不差？
4. `evidence.md` 是否覆盖了正文所有编号，且句子片段是逐字复制？
5. `review.md` 的状态与体检的未过项是否对得上（有未过项就不该写 `success`）？
6. `python tests/run_cases.py` 是否 0 失败？

## 10 包内文件

| 文件 | 作用 |
|-|-|
| `run.py` | 两段式入口：`--stage evidence` 取材料，`--stage finalize` 复核并写回 |
| `SKILL.md` | 本文件 |
| `environment/resources.yaml` | 资源入口：版本、安装、条件、文件清单 |
| `scripts/manuscript_text.py` | docx ↔ 可改稿件文本：`--emit` 出 `manuscript.md` 与段号表，`--apply` 把 `[n]` 写回上标 |
| `scripts/pass1_prep.py` | 拆段拆句、标章节、`--verify` 校验分流结果 |
| `scripts/caseinput.py` | 读 `/input`：找 docx、md 转 docx、找 `refs.txt` 与文献库 |
| `scripts/mklib.py` | 建文献库：解析 `.bib` / EndNote / RIS |
| `scripts/ingest_refs.py` | 把稿件原有文献表并进库 |
| `scripts/dedupe_audit.py` | 去重候选与判据码（只给证据，合并由你定） |
| `scripts/doi_check.py` | 取 DOI/Crossref 事实（`--online` 才联网） |
| `scripts/match_candidates.py` | 逐句词面候选与分值（材料，不是结论） |
| `scripts/check_gbt.py` | 按 GB/T 7714-2015 查条目字段 |
| `scripts/docx_io.py` | docx 读写与上标插入的底层函数 |
| `scripts/render_audit.py` | 成品内部逐项对照：文献表↔库、正文↔docx、编号↔首现 |
| `scripts/preview.py` | 把成品 docx 渲染成 PDF 预览（LibreOffice/Word COM，都没有就报 unavailable） |
| `rules/codes.md` | 证据与问题的编码说明 |
| `rules/gbt7714.md` | GB/T 7714-2015 渲染与字段要求 |
| `rules/glossary_zh_en.md` | 中英题名/术语对照（去重与检索用） |
| `rules/paper_sections.md` | 章节判定与「该不该挂引用」的判据参考 |
| `examples/call.md` | 最小调用示例与示意输出 |
| `examples/sample.md` | 示例稿；`examples/make_docx.py` 把它转 docx |
| `examples/refs.txt` | 示例稿的原有文献表 |
| `examples/lib/enw_sample.txt` | EndNote 导出样例（字段映射用） |
| `examples/lib/REFERENCE.md` | 文献库字段说明 |
| `examples/case.json` | 示例 `output_contract`，演示契约回显 |
| `tests/run_cases.py` | 两段式回归四案；`tests/README.md` 写每个案子与夹具口径 |
| `docs/对比与边界.md` | 与基础 Agent 的边界、判断归属、改前改后对照 |
| `docs/notes.md` | 变更记录（4.0.0 起为模型主管版） |

## 11 case_id 与 output_contract

- `case_id`：第一段从 `--input` 的 `case.json` 读 `case_id`，读不到就用稿件文件名；第二段把它原样写进 `result.json.case_id`，不改写。
- `output_contract`：把 `case.json` 的 `output_contract` 原样搬进 `result.json.output_contract`，另在 `output_contract_echo` 里逐键报档位。字段与档位的显式映射：

| 平台字段 | result.json 键 | 内容 | 档位 |
|-|-|-|-|
| 目标产物 | `目标产物` | 交付物清单（`cited_manuscript` / `reference_list` / 三份 md） | full |
| 事实与来源映射 | `事实与来源映射` | `evidence.md` 解析出的逐条证据行（句子片段 + 编号 + 依据） | full |
| 版本与边界 | `版本与边界` | `status` + `changes` + `未过项` + `提示` + `gaps` + 状态校验说明 | full |

三个中文字段在 `result.json` 顶层都有实体值（不是指针）：缺哪个就记 `partial` 并在 `gaps` 写明缺什么。

## 12 维护

| 项 | 值 |
|-|-|
| 版本 | 4.0.3（与 `environment/resources.yaml` 的 `version` 同步） |
| 调用方模型 | DeepSeek Harness（ds）；判断归模型，脚本只复核 |
| 回归 | `python tests/run_cases.py`（四案，见 `tests/README.md`） |
| 变更 | `docs/notes.md` 的 4.0.0 一节写了这一版改了什么 |
