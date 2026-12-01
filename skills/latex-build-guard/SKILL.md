---
name: latex-build-guard
description: 适用于 LaTeX 稿件编译不过、或要按模板把稿子改到能编译能复现的场景。先用脚本取回工程结构与缺陷事实，由你逐条判断并直接改 work/seed/ 里的 .tex，再跑复核段编译、复检、对账。改引用、图注、缺图、章节层级、文献表这类确定的问题；不做版式外观比对，不代写作者内容。
---

# LaTeX 编译守卫（模型主管版）

## 0 谁做什么

| 谁 | 做什么 |
|-|-|
| 你（执行这个 Skill 的模型） | 读题面与材料、逐条判缺陷、改 `work/seed/` 里的 `.tex`、写 `work/review.md`、自报状态 |
| 脚本 | 取材料（工程结构、缺陷事实、原稿编译日志）、编译你改的稿、复检残留、对账、落盘 |

两条硬规矩：

1. 脚本不改你的稿，也不替你定状态。你不改，`work/seed/` 就还是原稿，复核段照实报。
2. 不要写 `judgments.json`、`root_cause.json` 这类「判断文件」。判断只落在两处：你改过的 `.tex`，和 `work/review.md` 里的处置表。

### 0.1 成本约束（白模实测：读 1 文件、编 3 次、2 分钟就能改完一份小稿）

| 限制 | 数字 | 为什么 |
|-|-|-|
| 只读三份材料 | `task.md`、`prompts/case_table.md`、`work/defects.md` | `project.md` 只在需要看多文件结构时打开；**不要读 `run.py` 与 `scripts/*.py`** |
| 编译只由 `finalize` 做 | 改稿期间手工编译 ≤ 2 次（用来确认断行/断词这类改法），其余交给复核段 | 白模案例里手工试编 22 次，时间翻倍，质量没变 |
| 一次改完整批 | 一处一改、改完一次性跑 `finalize` | 逐处跑复核会把轮次从 1 抬到 5+ |
| 状态只在最后写 | 最后一轮 `finalize` 之后再写 `work/review.md` | 中途写状态会被后面的改动打脸 |

## 1 你要交的东西

| 产物 | 谁写 | 落点 |
|-|-|-|
| 改后稿 `fixed.tex` 与整棵 `fixed/` 树 | 你改 `work/seed/`，脚本拷到 `out/` | `out/fixed.tex`、`out/fixed/` |
| `work/review.md`：状态、逐条处置、表外情形 | 你写 | `work/review.md` |
| `out/result.json`、`out/report.md`、`out/changes.md` | 脚本按事实汇总 | `out/` |
| `out/fixed.pdf` | 脚本编译你改的稿，0 error 且日志报页数才落 | `out/fixed.pdf` |

### 1.1 用途与适用条件

用途：把一份 LaTeX 工程改到能编译，并把每处改动留成能回指 `文件:行` 的记录。

| 适合 | 不适合 |
|-|-|
| 有 `.tex` 主文件（单文件或多文件 `\input` 树）的期刊稿、预印本、学位论文 | 只有 PDF 没有源码：先拿到源码 |
| 编译报错/警告、引用断链、label 冲突、缺图、缺 caption、章节层级错 | 版式外观比对（列宽溢出、浮动体位置、字体嵌入） |
| 模板必填项（标题/作者/摘要；关键词只在有 `\keywords` 的模板类里查）缺失要逐项定位 | 替作者写标题、图注文字、文献条目、引用指向 |
| 需要每处改动能回指 `文件:行` 并复核 | 公式语义、表格数值对错 |

## 2 六步

### 第 1 步 取证

```bash
python run.py --stage evidence --input /input --work /app/work --out /app/output
```

成功时 stdout：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "defects": 6, "files_in_seed": 2}
```

产物：`work/project.md`（主文件、`\input` 树、宏包、每份源码的行数与哈希）、`work/defects.md`（每条缺陷的码、严重度、`文件:行`、原行、编译日志里的错误）、`work/seed/`（工程源码副本，你只改这里）。

### 第 2 步 读四份材料

1. 输入目录里的 `task.md`：整篇读完，不跳节。
2. `prompts/case_table.md`：正反案例，每条一个编号。
3. `work/project.md`：这份稿有几个文件、主文件是谁、宏包与文档类。
4. `work/defects.md`：脚本查到的每条缺陷，位置精确到行。

### 第 3 步 逐条判，改 `work/seed/`

每条缺陷给一个决定，四选一：

| 决定 | 什么情况 | 稿里要做什么 |
|-|-|-|
| 已改 | 改法在案例表里，或原文本身给了确定答案 | 真改 `work/seed/` 里的文件 |
| 需作者决定 | 改的内容属于作者（标题、作者名、图注内容、文献真假、引用指向） | 只放占位或注释，不改内容 |
| 环境缺失 | 缺图、缺宏包、缺字体、缺数据文件 | 换成可编译的占位并写明缺什么 |
| 仅提示 | info 级、不影响编译与正确性（如未被引用的 bib 条目） | 原样保留，处置表里写一句 |

改的时候守住三条：

- 只改 `work/seed/`，不要改 `/input`。
- 每一处都要能说清 `文件:行` 与改前改后原文；改后的片段以后要在稿里逐字找到。
- 不造内容：不编 bib 条目、不替作者补图、不把占位说成已修。

### 第 4 步 写 `work/review.md`

三节，表头照抄：

```markdown
## 自报状态
状态：success|partial|blocked
理由：一句话，说明改了几条、还剩什么

## 逐条处置
| 位置 | 码 | 决定 | 改后（原文片段） | 依据 |
|-|-|-|-|-|
| paper.tex:10 | T02 | 已改 | We cite \cite{smith2018} and \ref{fig:one}. | 案例03：悬空 \ref 只摘引用留注释 |
| paper.tex:11 | T06 | 已改 | \caption{caption to be completed} | 案例05：浮动体缺 caption 补占位，图注内容交作者 |
| refs.bib:11 | T05 | 仅提示 | — | 未引用条目保留 |

## 表外情形
| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| paper.tex:10 | 正文有 \cite 但没有 \bibliography | 补 \bibliographystyle{plain} 与 \bibliography{refs} | 题面要引用收敛；refs.bib 在输入里 |
```

「改后（原文片段）」写改完之后那一行的真实文本，脚本会拿它到稿里逐字找；找不到就记「已改不可回指」。表外情形可以是 0 条，但要在理由里写明「N 条全部命中表内案例」。

### 第 5 步 复核

```bash
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

stdout 会报 `status / dispositions / uncovered / residue / residue_error / mismatch / compile`。然后打开 `out/result.json` 看三处：

- `体检.未处置`：原稿缺陷里没有对应处置行的，列在 `未处置`。
- `体检.与模型状态不符`：`true` 说明你写了 `success`，但还有 error 残留、未处置、或改后片段找不到。
- `PDF核对`：从编译出来的 PDF 里量的事实——
  - `未定义标记数` > 0：正文还有 `??` / `[?]`，引用或文献没解析，回去补 `\label`/`\bibliography` 或摘掉悬空引用；
  - `出界文本数` > 0：有文字跑到版心外（表格太宽、长串不断行），改列宽、加 `\small`、允许断词或拆表；
  - `空白页` 非空：页里既无文字也无图，查浮动体或分页命令；
  - `图对象数` 与源码 `\includegraphics` 数差太多：图没进 PDF，回到缺图处置。
- `体裁与格式`：摘要/关键词/章节/引用/篇幅的事实计数，对照 `task.md` 的体裁与页数要求自己判；脚本不判。

PDF 核对的码（`scripts/pdfcheck.py`）：

| 码 | 量什么 | 命中时写在哪 |
|-|-|-|
| P01 | 正文出现 `??` / `[?]`（引用或文献未解析） | `PDF核对.未定义标记数` 与 `gaps` |
| P02 | 文字块出界（x 起点或估算右端超出页面、y 超出上下边） | `PDF核对.出界文本数` 与样例坐标 |
| P03 | 空白页（无文字且无图） | `PDF核对.空白页` |
| P04 | 图对象数（与源码 `\includegraphics` 数对照） | `PDF核对.图对象数` |
| P05 | 页数 | `PDF核对.页数` 与 `体裁与格式.篇幅` |

内容级核对（`scripts/pdfcontent.py`，不只看有没有 PDF，看 PDF 里的内容对不对）：

| 码 | 量什么 | 怎么判 |
|-|-|-|
| C01 | 未定义标记 | PDF 文本里 `??` / `[?]` 的处数 |
| C02 | 公式覆盖 | 源稿 `equation/align/\[...\]/$...$` 里的符号 token，有多少在 PDF 文本里出现（只核符号落地，不判语义） |
| C03 | 表格覆盖 | `tabular` 每个单元格的文字，有多少在 PDF 文本里出现 |
| C04 | 图表编号 | 每个 `\ref` 指向的 label 按环境顺序得到编号 N，PDF 里有没有 `Figure N` / `Table N` |
| C05 | 正文覆盖 | 源稿正文词（去命令、去公式）在 PDF 文本里出现的比例；丢字、吞段的直接指标 |
| C06 | 引用编号 | 去重 `\cite` 键数 vs PDF 里出现的 `[n]` 种类数 |
| C07 | 缺字 | PDF 文本里的替换字符与控制字符处数 |

### 第 6 步 改到自洽

按体检结果二选一：改稿或降状态。两者必居其一，不许两边都不动。改完重跑同一条命令，`体检` 跟着变才算改到。

## 3 调用与参数

两段都在这条命令上，只换 `--stage`：

```bash
python run.py --stage evidence --input /input --work /app/work --out /app/output
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

| 参数 | 缺省 | 说明 |
|-|-|-|
| `--stage` | `finalize` | `evidence` 只取材料；`finalize` 复核并落盘 |
| `--input` | 无 | 输入目录（含 `case.json`、`.tex`、可选 `.bib`） |
| `--tex` | 无 | 只给单个 `.tex` 时用，等价于把它的目录当 `--input` |
| `--main` | 自动识别 | 显式指定主文件相对路径（识别错时用） |
| `--case-id` | 取 `case.json` | `case.json` 缺 `case_id` 时的回落值；再缺就用输入目录名 |
| `--work` | `work` | 中间产物与 `work/seed/` |
| `--out` | `output` | 交付产物 |
| `--no-compile` | 关 | 跳过编译（本机无 TeX 或只想看静态层） |

`evidence` 退出码 0 且 stdout `defects=N` 才算取到材料；`finalize` 退出码 0 且 `out/result.json` 有 `体检` 才算复核完。

### 3.1 检查码全表（脚本报什么，不是你要背什么）

| 码 | 事实 |
|-|-|
| T01 | 同一 label 键被定义多次 |
| T02 | `\ref` 指向的 label 不存在 |
| T03 | label 定义后没有任何 `\ref` 引用 |
| T04 | `\cite` 键在 `.bib` 里找不到 |
| T05 | `.bib` 条目未被正文引用 |
| T06 | figure/table 环境里没有 `\caption` |
| T07 | 环境 begin/end 不配对 |
| T08 | 花括号不配对（注释与 verbatim 也计入，可能误报） |
| T09 | `\includegraphics` 指向的文件不存在 |
| T10 | `\subsection` 出现在首个 `\section` 之前 |
| T11 | 表格列数与列格式声明不一致 |
| T12 | 数学定界符不闭合 |
| T13 | 浮动体内的 label 写在 caption 之前（或星号数学环境里带 label） |
| T14 | bib 条目缺必填字段 |
| T15 | bib 键重复 |
| T16 | 模板必填项缺失（标题/作者/摘要按类查；关键词只对 `\keywords` 存在的模板类报） |
| T17 | 参考文献资源缺失（`\bibliography` 指向的文件找不到） |
| T18 | 主文件结构缺项（`\documentclass` / `document` 环境） |
| T19 | 编译日志报未定义引用（undefined citation） |
| T20 | 保留码，当前版本无产出点 |

## 3.2 判定口径

| 状态 | 什么时候写 |
|-|-|
| `success` | 该改的都改了：`未处置=0`、`已改不可回指=0`、改后稿 `residue_error=0`、编译 `state=pass` 或本机无 TeX |
| `partial` | 还剩没解决的问题（结构性错要作者改、缺图缺宏包、编译不过），理由里写清是哪条 |
| `blocked` | 没有改后的稿可复核，或没交 `work/review.md` |
| `refused` | 输入 `.tex` 读不到（权限不足）。这一条由脚本按事实判：读不到就没有可判断的材料，并写 `missing_input.md` |

状态由你写，脚本只报「与模型状态不符」，不改你的 `status`。

## 4 脚本会核什么（体检七项）

| 项 | 脚本怎么算 | 你要做到 |
|-|-|-|
| 原稿缺陷数 | `--stage evidence` 查到的条数 | 记住这个数，处置表按它写全 |
| 处置条数 | `work/review.md` 逐条处置表解析出的行数 | 每条缺陷一行 |
| 未处置 | 原稿缺陷的 `文件:行` 在处置表里没有对应行 | 做到 0 |
| 已改可回指 | 「改后片段」在改后稿里逐字找到 | 写真实片段，别写概括 |
| 已改不可回指 | 写了「已改」但片段找不到 | 做到 0 |
| 修复稿残留 | 同一套静态检查查你改的稿，按码计数 | error 级要清，info 可留 |
| 编译 | 真跑一次 `latexmk`（无则 `pdflatex`），记 returncode / error / warning / 页数 | 0 error 且出 PDF |

## 5 案例表怎么用

`prompts/case_table.md` 是这道题上已经踩出来的真实案例，一条一行：情形（原行长什么样）/ 正确做法 / 反例 / 我们怎么发现的。

1. 每处缺陷先问：这条像表里哪一行？
2. 命中就按「正确做法」做，并在处置表的「依据」里写编号（如 `案例03`）。
3. 一行都不像，就按题面与原文自己判，并记进「表外情形」。
4. 表里没有的情形不许硬套，套错比不套更糟。

## 6 异常处理

| 情况 | 怎么发现 | 处置 | 写到哪 |
|-|-|-|-|
| 缺宏包 | 编译日志 `File 'xxx.sty' not found` | 先看本机能不能装；装不上就把该 `\usepackage` 注释掉并写明装什么，能装则补上 | 处置表 + `gaps` |
| 缺字体 | 日志 `Font ... not found` / `fontspec error` | 换可用字族并在注释里写替代关系；不改作者文字 | 处置表 + `gaps` |
| 模板类缺失 | 日志 `File 'xxx.cls' not found`，或 `\documentclass` 指向的类不在输入里 | 不改 `\documentclass` 指向；写清缺哪个类文件、去哪找 | `gaps` |
| 权限不足 | 读文件抛 `PermissionError` | 记路径与错误，不猜内容 | `gaps` |
| 报错级联 | 一条错后面跟一串同类错 | 先修第一条，重编一次看是否消失；剩下的按条处置 | 处置表 |

本机没有 TeX 时 `compile.state=skip`，`gaps` 记 `no_tex_distribution`，不留假 PDF。

复核段会在 `out/result.json.异常处置` 里逐条给这五类的「触发条件 / 观测 / 命中 / 处置」，脚本判码口径：

| 码 | 类型 | 脚本怎么判（只看事实） |
|-|-|-|
| E01 | 缺宏包 | 修复稿编译日志出现 `File 'x.sty' not found` |
| E02 | 缺字体 | 日志出现 `Font ... not found` 或 `fontspec error` |
| E03 | 模板类缺失 | 日志出现 `File 'x.cls' not found` |
| E04 | 报错级联 | `build.n_cascades > 0` |
| E05 | 权限不足 | 逐个试读工程文件，捕获 `PermissionError` |

命中项同时进 `gaps`；处置方式由你在 `work/review.md` 里写，脚本不代写。

## 7 输出契约

证据单位（evidence unit）：`文件:行`，即 `line` 级定位；改后原文片段作为二次回指。不写页码、不写笼统描述。

平台字段 → 产物键 → 档位：

| 平台字段（题面「输出要求」） | `result.json` 里的键 | 档位 |
|-|-|-|
| 目标产物 | `目标产物`（`fixed.tex` 路径、`fixed/` 树、字节前后、改动条数） | `full` |
| 事实与来源映射 | `事实与来源映射`（每条处置的 `文件:行`、改后片段、依据） | `full` |
| 版本与边界 | `版本与边界`（版本、轮次、残留、缺口、人工确认项） | `full` |
| 编译与复现记录（若 `case.json` 有） | `compile` + `out/reproduce.md` | `full` |
| 契约里出现但本包无专门产物的键 | 按最接近的产物回指，`output_contract_status` 记 `partial` | `partial` |

`out/result.json` 的关键键：

| 键 | 内容 |
|-|-|
| `case_id` | 取 `case.json` 的 `case_id`/`id`，缺则用目录名 |
| `status` / `status_reason` | 取你写的 `work/review.md`「状态：」「理由：」两行，脚本不改 |
| `目标产物` | `fixed.tex` 路径、`fixed/` 树、字节前后、改动条数 |
| `事实与来源映射` | 每条处置的 `文件:行`、改后片段、依据 |
| `版本与边界` | 版本、轮次、残留、缺口 |
| `处置` / `表外情形` / `未处置` | 你的处置原样搬，脚本只数条数 |
| `图表清单` | 原稿与改后稿的 figure/table 逐条：`文件:行`、label、有无 caption、图文件在不在（事实，不判好坏） |
| `异常处置` | E01–E05 五类各自的触发条件、观测、命中、处置 |
| `运行状态` | `status`/`reason`/`handover`（交作者、未处置、error 残留、看哪）与 `状态校验` |
| `效率度量` | 人工需翻的材料文件数、一次取证给出的缺陷数、finalize 轮次、返工处数、编译轮次 |
| `版式` | 编译日志里的 Overfull/Underfull 计数（不做像素级比对） |
| `体检` | 七项计数 + `与模型状态不符` |
| `compile` | 原稿与改后稿各一次编译的事实，`affects_status=false` |
| `output_contract` | 按 `case.json` 的 `output_contract` 逐键回显 |

## 8 预算

题面给 64 次请求、900 秒、单次 16384 token。按 5 个文件、20 条缺陷估：

| 花在哪 | 请求数 |
|-|-|
| 取证 + 读四份材料 | 1–2 |
| 改稿（一次改 5–10 处，分批写文件） | 2–4 |
| 写 `work/review.md` | 1 |
| 复核与改一轮 | 2 |
| 合计 | 6–9 |

额度紧时先合并改稿批次，不要退回「只出报告不改稿」。

## 9 自查

交之前逐条过：

1. `work/review.md` 的处置表行数 ≥ `work/defects.md` 的缺陷条数，`未处置=0`。
2. 每条「已改」的「改后片段」都是稿里的真实文本（`已改不可回指=0`）。
3. 改后稿 `residue_error=0`，或 `status=partial` 且理由写清哪条没解决。
4. `状态` 与自己做的事一致：写 `success` 就要能过 1–3 三条。
5. `表外情形` 不是一句「无」糊过去：要么有具体条目，要么理由里写了逐段比对段数。
6. `out/fixed.tex` 非空，`out/result.json` 的 `output_contract` 键集合与 `case.json` 一致。

## 10 限制

- 不做版式外观比对（列宽溢出、字体嵌入、浮动体位置），只看结构、引用、编译。
- 不判公式语义与表格数值对错，只查编号、定界符、列数这类形式问题。
- 不代写作者内容：标题、作者、图注文字、文献真假、引用指向都归作者。
- 不联网；缺的宏包与文献不下载。
- `blocks` 的静态检查有已知误报：T08 把注释与 verbatim 里的花括号也算进去，命中时先人看一眼再改。

## 11 文件地图

| 想知道 | 看 |
|-|-|
| 每类缺陷该怎么改、错成什么样 | `prompts/case_table.md` |
| 怎么读 `work/project.md` 与 `work/defects.md` | `prompts/parse_guide.md` |
| 交付前逐条自查 | `prompts/selfcheck.md` |
| 哪些判断归你、判在哪 | `rules/judgment.md` |
| 模板必填项清单（标题/作者/摘要按类；关键词见 `only_for`） | `rules/templates.json` |
| 静态检查怎么算（T01–T20） | `scripts/texcheck.py` |
| 编译日志怎么解析（returncode、error/warning、页数） | `scripts/build.py` |
| 编译出来的 PDF 怎么量（P01–P05） | `scripts/pdfcheck.py` |
| 工程识别（主文件、`\input` 树、bib、引擎） | `scripts/project.py` |
| 调用命令与真实输出 | `examples/call.md` |
| 与基础 Agent 的对照、边界、指标口径 | `docs/对比与边界.md` |
| 回归用例与期望 | `tests/README.md`、`tests/run_cases.py` |

## 12 维护

| 项 | 内容 |
|-|-|
| 版本 | `environment/resources.yaml` 的 `version`，当前 3.1.0；每次改动递增 |
| 更新方式 | 改 `run.py` 或 `prompts/` 后按 `tests/README.md` 跑两段，三段状态（awaiting / blocked / success）不变坏才保留 |
| 维护者 | 参赛者；问题写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 已知限制 | 见第 10 节与 `docs/对比与边界.md` 的「边界」 |
