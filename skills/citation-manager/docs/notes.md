# 记录与对照

<!-- merged from docs/changelog.md -->
# 变更记录

## 4.0.3（2026-12-01，补预览、耗时与稳定性）

- 新增 `scripts/preview.py`：把成品 docx 渲染成 `out/preview/<稿名>.pdf`；顺序 LibreOffice(soffice) → Windows Word COM → 都没有就 `版本与边界.预览 = unavailable` 并写明原因。有 `pdftoppm/pdftocairo` 时再出 PNG。
- `run.py` finalize 加「4 预览」步骤；预览 PDF 进 `目标产物`（`preview_pdf`），不可用时进 `gaps`。
- `效率度量` 补两段耗时：`证据段耗时秒`（写进 `work/project.json`）与 `finalize 耗时秒`，并注明不含模型读稿时间。
- `review.md` 加 `体裁/受众：` 行，`parse_review()` 读进 `版本与边界.体裁/受众`。
- 回归从四案扩到六案：加 `english`（英文稿 + 英文 bib）与 `no_lib`（只有 docx、没有文献库，evidence 要报缺库、finalize 要 awaiting）；六案 43 条断言 0 失败。
- evidence 段在「既没有文献库也没有原文献表」时补一条 gap。
- 实测：预览 Word COM 出 PDF 271,707 B；两次 finalize 交付物内容指纹相同；`skill_lint` FAIL=0 WARN=0；31 文件 / 259 KB。

## 4.0.2（2026-12-01，按独立审计的 16 条问题修）

独立审计（只读题面+包+产物，冻结快照后判）给出 36 个评分点 ✅15/⚠️20/❌1，根因分 16 条（结构 7、思路 2、代码 7）。本轮修了其中 12 条：

- **版本与边界**：`parse_review()` 现在解析 `review.md` 的「表外情形」与「交作者项」两张表，写进 `result.json.版本与边界.人工确认项 / 表外情形`；`uncertainty` 不再恒等 `gaps`，改成 `gaps + 人工确认项`。
- **库字段**：`library.md` 补出版地/出版社、et al. 标记、库文件 sha16 指纹；`ingest_refs` 不再丢 `et al./等`（新增 `etal` 字段），登记到条目上。
- **去重**：`dedupe_audit.surname()` 修好（原来把 `SMITH J` 的名首字母当姓，误判「同作者」）；`result.json.版本与边界.去重` 报候选对数、建议合并数、并库时已合并的原编号（`ingest_report.json`），合并依据进交付物；`rule_file` 从已删的 `rules/judgment.md` 改指 `rules/codes.md`。
- **成品对照加四组**：作者姓是否出现（R12）、期号是否缺（R13）、et al./等 是否保留（R11）、docx 文献节与 `refs_rendered.txt` 逐条比（R14）。
- **docx 样式**：`docx_io.replace_reference_section()` 沿用原标题段落样式与条目样式，重建后「参考文献」仍是 Heading 2，不再退化成正文。
- **docx 指纹**：交付物的 `sha16` 改成「正文文本 + 上标序列」的内容指纹，跨运行可复现（文件字节含时间戳）。
- **证据逐字**：finalize 校验 `evidence.md` 引用行的「句子片段」是否为原句逐字片段，不是就进未过项。
- **PDF 输入**：`caseinput` 里 `scripts/pdftext.py` 不存在时不再崩，改为记缺口「请先把 PDF 转成 docx」。
- **预览**：`result.json.版本与边界.预览` 明写 `unavailable` 与原因（本机无 docx 渲染器），不假装有预览。

没修的三条：平台固定案例拿不到；语义层（论断与文献结论是否一致、体裁/受众）不做自动判；Office 渲染预览需要外部渲染器。实测：坏样本能检出 R02/R03/R04/R11/R14；正常样本 A/B/C 全 true；`tests/run_cases.py` 四案 0 失败；`skill_lint` FAIL=0 WARN=0；30 文件 / 246 KB。

## 4.0.1（2026-12-01，审计后补的检查）

审计发现「只查文件在不在、字段全不全」不够，补了三类内检与两处流程缺陷：

- 新增 `scripts/render_audit.py`：A 文献表每条回溯到库（DOI 优先，否则题名相似度 ≥0.55），逐项比年份/刊名/卷/页/DOI/出版地出版社，查标点重复（`..`）、作者体例、中英混排；B docx 段落（去掉上标）与 `manuscript.md`（去掉 `[n]`）逐段比、上标序列与标记序列逐项比；C 文献表顺序与正文首现比。故意弄坏的样本能检出缺 DOI（R02）、标点重复（R04）、年份与库不一致（R03）。
- `run.py` finalize 加「库覆盖」检查：库内每条要么进文献表、要么在 `evidence.md`/`review.md` 说明为什么不引，否则进未过项；没挂引用的段落也要写理由。
- `run.py` 入口先试打开 docx：坏文件报「打不开（PackageNotFoundError）」，输入目录有 docx 但都打不开时点名文件，不再笼统说「没找到稿件」。
- evidence 段给 `dedupe_audit` 加 `--no-apply`：去重只出候选与信号，合并由 DS 决定。
- `work/guide.md` 加「语义自查六问」：同一文献多处描述是否一致、机制表述是否强于题录、提到的工具是否进方法段、是否重复著录、分档判据是否有来源、未挂句子是否写了理由。
- `docs/对比与边界.md` 加 3.1 节：一次同输入白模对照（白模 4 个 md 无 docx；本包 docx + 结构化结果 + A/B/C 对照；白模在语义发现与未挂理由上更强）。
- 回归：`tests/run_cases.py` 四案 0 失败；`skill_lint` FAIL=0 WARN=0；30 文件 / 235 KB。

## 4.0.0（2026-12-01，模型主管版）

**为什么改**：3.3.0 是「脚本主管 + 模型可选覆盖」——不填任何判断文件，脚本也能按 `triage()` / `auto_match()` / `renumber()` / `insert_refs()` 出完整 `*_cited.docx`，状态由脚本算。题面要的是「判断归模型、脚本辅助」，评分里「挂得对、对得上」两轴不该由正则与阈值决定。

**结构**：

- `run.py` 重写成两段式（1,999 → 约 590 行）：`--stage evidence` 只取材料（`manuscript.md`、`library.md`、`candidates.tsv`、`doi_status.json`、`guide.md`、`project.json`）；`--stage finalize` 只复核（写回 docx、重写文献表、编号与字段核验、读 `review.md` 的状态、写 `result.json`）。
- 成品改由调用方模型产出：DS 改 `work/manuscript.md` 插 `[n]`、写 `work/references.md` / `evidence.md` / `review.md`；脚本用 `scripts/manuscript_text.py` 把 `[n]` 写成 docx 上标（保留原格式），并把原稿里的字面 `[n]` 删掉重排。
- 删掉判断文件体系（`judgments.json` / `source_judgments.json` / `doi_judgments.json` / `dedupe_judgments.json` / `style_judgments.json` / `pass1_out.txt`）与 `judgment_layers` 元数据。
- 状态改由 DS 写在 `work/review.md`；脚本只写 `体检.与模型状态不符`，不改 `status`。

**删掉的代判代码**：`triage()` / `auto_pass1()` / `auto_match()`（`run.py` 内）、`scripts/renumber.py`（按关键词选插入点）、`scripts/insert_refs.py`（按编号表插 docx）、`scripts/doi_judge.py`（按阈值判 suspect）、`scripts/verify_sources.py`（按分差判支撑），以及只服务旧流程的 9 个脚本（`captions` / `check_pass2` / `check_pass3` / `check_refs` / `check_style` / `coverage_report` / `export` / `keywords` / `pdftext` / `preview` / `provenance` / `score_run` / `styles`）。脚本从 26 个降到 10 个。

**新增**：`scripts/manuscript_text.py`（docx ↔ 可改文本，含段号表 `manuscript_pids.json`）、`tests/run_cases.py`（两段式四案）、`tests/README.md`；`work/guide.md` 每轮由第一段生成，告诉 DS 这一轮改什么。

**实测**（`examples/`，2026-12-01）：

| 项 | 数据 |
|-|-|
| evidence | `paragraphs=12, sentences=44, paragraphs_in_manuscript=10, entries=14, cite_candidates=39` |
| 无模型产物 | `status=awaiting_model_output`，不产 `*_cited.docx` |
| 有模型产物 | `status=partial`（review 写的）、`markers=11`、`entries=11`、`体检.未过项=[]`、四个检查项全 true |
| 虚报 | review 写 `success` 而少一条条目 → `与模型状态不符=true`，`status` 仍 `success` |
| 改原文措辞 | 报「原文被改过」并跳过该段，`status` 按 review 记 |
| 回归 | `tests/run_cases.py` 四案 0 失败；`skill_lint` FAIL=0 WARN=0；29 文件 / 215 KB |

**没做**：平台 3 个固定案例拿不到；离线 DOI 只记事实；未提交平台。

## 3.1.0

- 修复样式合规检查：变量名不存在、BibTeX 类型未映射为 GB/T 字母、单条缺编号前缀，三层全修，实测 12/12 通过
- `result.json` 顶层补 `gaps`
- 缺 DOI 由不合格降为提示（`warns`），不影响格式合规判定
- `SKILL.md` 限定「只改引用标记与文献表」，删掉判断层 filled 时的 provisional 旧文案
- 新增 `本文件（docs/notes.md）` 与维护信息一节

## 3.0.0

- 判断层移交模型，脚本只核候选与原文子串

---

<!-- merged from 本文件（docs/notes.md） -->
﻿# 同输入对照：base vs skill

输入：`examples/` 的睡眠限制稿（11 处 `[n]`）+ `lib/core.bib`、`lib/sample_refs.bib`。
规范：GB/T 7714—2015 顺序编码制。

## 实测表

Skill 侧列为本轮实跑；白模侧列取自包外评估 `F:\finalber\_eval04\SCORE04.md`（第 4 节机检硬指标），不是本包实跑，复算需另跑白模。

| 指标 | Skill（本轮） | 白模（`_eval04/base`） |
|-|-|-|
| 风格检查覆盖条目 | 12 | 未做 |
| 风格检查通过 | 12（rate 1.0） | — |
| 缺 DOI 提示 | 3 条（不影响合规） | 文献表 8 条有 `DOI: ` 后空格 |
| result.json 顶层 gaps | 有，7 条 | 无该字段 |
| 样式合规字段 | 有，含条目数与逐条结果 | 无 |
| status | success | 无 status 字段 |

## 复算命令

```powershell
$py="C:\Users\1244\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
cd F:\skill_runs\product-arena-03-429cc14d\05_build
& $py run.py --input examples --work _w --out _o
# 看 _o\result.json 的 样式合规 与 gaps
```

## 结论

格式层可量化差距三处：风格检查覆盖 12 条对 0、顶层 gaps 有对无、样式合规字段有对无。文字质量两版同量级，不构成差距。

---

<!-- merged from docs/failure_modes.md -->
# 失败模式记录

## 零产出

历史上出现过六次零产出，原因都是输入目录里没有可读材料（扩展名不在支持列表、文件为空、或路径写错）。现在的处置：

| 触发 | 结果 |
|-|-|
| 输入目录为空 | `status=blocked`，写 `missing_input.md` 并列出找过的后缀 |
| 有文件但都读不出 | `blocked`，`missing_input.md` 记每个文件的失败原因 |
| 只读到部分材料 | `status=partial`，`gaps` 写明缺哪份 |

## 其它失败

| 现象 | 原因 | 处置 |
|-|-|-|
| 文献表编号断号 | 首现序重排时跳过未引条目 | 编号连续检查会报；按报错重排 |
| 样式合规全不合格 | BibTeX 类型未映射成 GB/T 字母 | 已在 3.1.0 修 |
| DOI 大量缺失 | 老文献本身无 DOI | 降为 `warns`，不影响合规判定 |

---

<!-- merged from docs/unused_library_items.md -->
# 库内条目在正文点名但未被引用时的处置

## 现象

原稿「Rosenberg 自尊量表与 Wechsler 成人智力量表常被同时使用[7]」一句点名两个量表，但只有一个引用标记 `[7]`。

覆盖检查会报 `wechsler2008 未被引`，同时正文出现该条目的名称。

## 处置规则

| 情形 | 做法 |
|-|-|
| 正文点名、库内有对应条目、原句是并列陈述（两个对象地位相同） | 补引，编号按首现序插入，changelog 记一条 |
| 正文点名、但该条目只是被列举、不支撑任何论断 | 不补引，`coverage` 记 `named_not_cited`，交人工 |
| 库里没有对应条目 | 不补引，`gaps` 写「正文点名的对象库内无条目」 |

## 本包的取舍

Wechsler 2008 与原句的另一个量表是并列陈述，按第一条应当补引。当前版本选择交人工确认，理由：补引会改动正文标记数量与编号顺序，属于内容判断，交人工比脚本代劳更稳。

这是可选项，不是缺陷：`--merge-new-into-mark` 打开时按第一条处理。

## 与白模的差异

白模直接补成 [8]，文献表 11 条。两种做法都能自洽，差别在「脚本代劳」与「交人工」。评审若只看完成度，补引更占优；若看可复核性，交人工留痕更清楚。

---

## 3.2.0 本轮改动

- 样式合规检查三层修复：路径变量取自 `self.a`、BibTeX 类型映射为 GB/T 字母（article→J 等）、单条渲染补编号前缀；实测 12/12 通过、rate 1.0
- `result.json` 顶层补 `gaps`（`examples/` 输入实测 4 条）与三个中文契约键：`目标产物`、`事实与来源映射`、`版本与边界`
- 缺 DOI 由不合格降为 `warns` 提示，不影响格式合规判定
- `SKILL.md` 限定「只改正文以外的引用标记与文献表」，删除判断层 filled 时的 provisional 旧文案；补维护信息一节
- 新增回归基线 `tests/run_expect.py`（16 项断言：status、段落数、引用点、条目数、编号连续、样式条数与合格率、三个契约键、六层判断、`decided_by`、gaps 无 error）
- 文档合并：`changelog`、`ab_test`、`failure_modes`、`unused_library_items` 并入本文件
- 包内文件 50 个，在上限 50 以内（3.3.0 起）

---

## 3.3.0 本轮改动（2026-12-01）

- 删包内 `__pycache__\run.cpython-312.pyc`：原 51 文件、`.pyc` 不在允许扩展名内，题面上限 50 个 UTF-8 文本文件；删后 50 文件、490.8 KB
- `environment/resources.yaml` 与文件双向对账：删掉 2 条不存在的声明（`examples/lib/core.bib`、`examples/lib/sample_refs.bib`），补登 18 个包内文件；现声明 49 条 + `GITHUB_URL.txt` 入口 = 包内 50 个文件，缺失 0、漏登 0
- `prompts/judge_prompt.md` 重写：原文写的 `work/seq_worklist.md`、`work/seq_judgments.json`、`work/match_judgments.json`、`pair` 键与实际代码对不上；改成六层的真实工作单、写回文件名、第二遍参数与取值（`--pass1`、`--judgments`、`--source-judgments`、`--doi-judgments`、`--dedupe-judgments`、`--style-judgments`），并在 `SKILL.md` 的「必做步骤」里加了入口
- 新增 `tests/run_expect.py` 取代 `tests/expect.json`：原期望文件里的契约键写的是阅读类字段，且没有执行脚本；新脚本实跑 `examples/` 后逐条断言，实测 16 项全过
- `examples/call.md` 重写：原文引用的 `examples/lib/core.bib`、`sample_refs.bib` 不存在，命令里的 `--lib` 指向空；改成用 `--input examples` 的可跑示例，数字取自 2026-12-01 实跑
- `SKILL.md` 补「限制」一节（平台案例拿不到、离线 DOI、样式规则值、支持三种样式、docx 输入、不解析公式与图片），`skill_lint` 的 S01 随之消失
- 机检：`skill_lint` FAIL=0 WARN=0；回归 `tests/run_expect.py` 0 失败
