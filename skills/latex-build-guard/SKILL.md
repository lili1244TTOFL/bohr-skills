---
name: latex-build-guard
description: 适用于 LaTeX 稿子编译不过、报错定位不到根因、引用印成 [?]、图表编号不对、模板必填项缺失、或要按模板把稿子改到能编译能复现的场景。做法是脚本取回工程事实与原稿编译日志，你（执行模型）自己读源码诊断、改 work/seed/ 里的 .tex、声明引擎与状态，脚本只编译你改的稿并复核。命令是 run.py --stage evidence / --stage finalize。
---

# LaTeX 编译守卫（模型主管版）

## 0 用途与适用条件（你负责什么）

用途：把一份 LaTeX 工程改到能编译，并把每处改动留成能回指 `文件:行` 的记录。

| 适合 | 不适合 |
|-|-|
| 有 `.tex` 主文件（单文件或多文件 `\input` 树）的期刊稿、预印本、学位论文 | 只有 PDF 没有源码：先拿到源码 |
| 编译报错/警告、引用断链、label 错位、缺图、缺 caption、缺文献表挂接、缺宏包 | 版式外观比对（页边距、字体嵌入、浮动体落页） |
| 模板必填项（标题/作者/摘要/`\maketitle`）按类逐项核 | 替作者写标题、图注文字、文献条目、引用指向 |
| 需要每处改动回指 `文件:行` 并可被脚本复核 | 公式语义、表格数值对错 |

| 谁 | 做什么 | 落在哪 |
|-|-|-|
| 你（执行这个 Skill 的模型） | 读源码与编译日志、自己诊断、改 `.tex`、选引擎、写状态 | `work/findings.md`、`work/seed/**.tex`、`work/review.md` |
| 脚本 | 取材料、按你声明的引擎编译、复检、与 PDF 对账、落盘 | `work/`（材料）、`out/`（产物） |

三条硬规矩：

1. 脚本不替你诊断、不替你改稿、不替你选引擎、不替你写状态。你没写 `findings.md` 或没动 `work/seed/`，复核段会记 `blocked`，不出成品。
2. `work/scan.md` 是**复核基线**，不是待办清单。先自己读源码与日志写 findings，最后拿它对照；不要按它的编号逐条处置。
3. 你的判断只落在两处：改过的 `.tex`，和 `findings.md` 里每条的位置、根因、依据。

## 1 调用方式：两条命令

```bash
python run.py --stage evidence --input /input --work /app/work --out /app/output
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

| 参数 | 缺省 | 说明 |
|-|-|-|
| `--stage` | `finalize` | `evidence` 只取材料；`finalize` 复核并落盘 |
| `--input` | 无 | 输入目录（含 `case.json`、`.tex`、可选 `.bib` 与图片） |
| `--tex` | 无 | 只给单个 `.tex` 时用，等价于把它的目录当 `--input` |
| `--main` | 自动识别 | 显式指定主文件相对路径（识别错时用） |
| `--case-id` | 取 `case.json` | `case.json` 缺 `case_id` 时的回落值 |
| `--work` | `work` | 中间产物与 `work/seed/` |
| `--out` | `output` | 交付产物 |
| `--no-compile` | 关 | 跳过编译（本机无 TeX 或只想看静态层） |

`evidence` 退出码 0 且 stdout 有 `scan_defects=N` 算取到材料；`finalize` 退出码 0 且 `out/result.json` 有 `复核` 算复核完。

## 2 七步

### 第 1 步 取证

```bash
python run.py --stage evidence --input /input --work /app/work --out /app/output
```

stdout 示例（示意，不是正式案例结果）：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "scan_defects": 10,
 "files_in_seed": 2, "compile_baseline": {"skipped": "compile_failed", "n_errors": 1, "n_warnings": 3}}
```

产出（都只放事实）：

| 文件 | 内容 |
|-|-|
| `work/guide.md` | 你要交什么、findings / review 的格式、状态口径 |
| `work/project.md` | 主文件、文档类、引擎信号、宏包、文件树、模板必填项的在/不在、图表清单 |
| `work/build_original.md` | 原稿编译：引擎、返回码、逐条 error 的 `文件:行`、日志尾 |
| `work/scan.md` | T 码（静态）与 S 码（结构语义）初检，**参照用，不是待办** |
| `work/bib.md` | bib 条目、正文引用键、找不到的键、没引用的条目 |
| `work/seed/` | 工程源码副本，你只改这里 |

### 第 2 步 读材料

按这个顺序读，读完再动手：

1. 输入目录的 `task.md` 全文（不跳节）与 `case.json`。
2. `work/guide.md`（一次读完，格式照它写）。
3. `work/project.md`：几份 `.tex`、主文件是谁、引擎信号、模板必填项在不在。
4. `work/build_original.md`：原稿第一条 error 在哪个文件哪一行、日志尾部。
5. `work/seed/` 里**每个** `.tex`（多文件工程逐个读，不只主文件）。
6. `work/bib.md`：正文引用了哪些键、哪些键 bib 里没有。
7. 最后才看 `work/scan.md`，用它检查自己有没有漏，不拿它当起点。

不要读 `run.py` 与 `scripts/*.py`：那里面没有新的稿子事实，只会把时间花在猜脚本行为上。

### 第 3 步 写 `work/findings.md`

一节 `## 诊断`，一张表，一行一条：

```markdown
## 诊断

| 位置 | 现象 | 根因 | 处置 | 改后片段 | 依据 |
|-|-|-|-|-|-|
| paper.tex:12 | 用了 \includegraphics，编译日志报 Undefined control sequence | 导言区没有 graphicx | 已改 | \usepackage{graphicx} | 编译日志 paper.tex:12；案例15 |
```

四条硬要求：

- **现象**写你看到的事实（源码长什么样、日志报什么），不写「有问题」。
- **根因**写「为什么会坏」。写不出根因，说明还没读到那一层，回去读源码与日志。
- **处置**只填五个值：`已改` / `需作者决定` / `环境缺失` / `仅提示` / `不成立`。`不成立` 是你判这条其实不是缺陷，必须在依据里写理由。
- **改后片段**写改完那一行的真实文本（脚本逐字找，找不到记「已改未落地」）；位置写 `文件:行`，与 `work/seed/` 一致。

### 第 4 步 改 `work/seed/`

只改 `work/seed/` 下的文件，不改 `/input`。改法见第 3 节的诊断表；每一步都守住：

- 改后的片段要能回到 `findings.md` 的「改后片段」。
- 不造内容：不编 bib 条目、不替作者写图注文字、不把占位说成已修。
- 一处一改，改完整批再跑复核，不要每改一行跑一次 `finalize`。

### 第 5 步 写 `work/review.md`

```markdown
## 自报状态
状态：success
理由：8 条诊断全部处置，7 条已改、1 条仅提示；改后稿按 pdflatex 编译 0 error。
引擎：pdflatex

## 表外情形
| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
```

状态口径见第 5 节。引擎写你决定的那一个，脚本按它编。

### 第 6 步 复核

```bash
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

stdout 报 `status / findings / extra / unmentioned / unlanded / residue / mismatch / engine_*`。打开 `out/result.json` 看 `复核`：

| 字段 | 含义 | 你要做什么 |
|-|-|-|
| `模型发现` | 你 findings 的条数 | 应当 ≥ 你实际改的处数 |
| `模型额外发现` | 你发现了、脚本初检没查到的 | 这是诊断在你手里的证据；越多越好，但要真 |
| `脚本初检未提及` | 初检有、你 findings 里没提到的 | error 级项逐条回应：真缺陷就改，误报就写 `不成立` + 理由 |
| `已改未落地` | 写了「已改」，但片段找不到或文件根本没变 | 回去改，或把处置改成 `需作者决定` |
| `复检残留` | 改后稿上同一套 T+S 码的结果 | error 要清；info 可留 |
| `编译.声明引擎/实际引擎` | 你声明的引擎编没编过、矩阵里哪条路出 PDF | 声明引擎没过就改引擎再跑一次 |
| `PDF核对` / `PDF内容` | 出界、`??`/`[?]`、空白页、图对象、正文词覆盖 | 有命中就回第 4 步改，不要只改状态 |
| `与模型状态不符` | 你写 success 但事实不支持 | 脚本不改你的 status；你自己改状态或改稿 |

### 第 7 步 交之前自查

1. `findings.md` 每条都有根因，不是「脚本报了这条」。
2. `已改未落地=0`；`脚本初检未提及` 里的 error 都有回应。
3. 改后稿 `复检残留.error=0`，或状态写 `partial` 并说清哪条没解决。
4. `review.md` 的引擎是你真的选的那个；声明引擎编不过就换引擎重跑。
5. 交作者/环境缺失的项没有被写成「已改」。
6. `out/fixed.tex` 非空，`out/result.json` 的 `output_contract` 键集合与 `case.json` 一致。

## 3 怎么诊断（这一步脚本替不了）

读编译日志的三条规则：

1. **第一条 error 才有信息量。** 后面的多半是级联（缺 `}`、缺 `\end`、缺宏包会连锁）。先修第一条，重编一次看剩下的。
2. **报错位置不等于根因位置。** `Undefined control sequence` 报在用了命令的那一行，根因常在导言区（没加载宏包）；`File not found` 要看是图、是子文件、还是 `.cls`。
3. **日志里的 warning 也要读。** `Overfull \hbox`、`Citation ... undefined`、`Reference ... undefined` 不会让编译失败，但会进 PDF（文字出界、`[?]`、`??`）。

常见缺陷与查法：

| 症状 | 怎么确认 | 怎么改 | 案例 |
|-|-|-|-|
| `Undefined control sequence` 在 `\includegraphics` / `\toprule` / `\SI` | 看导言区有没有对应宏包（`graphicx` / `booktabs` / `siunitx`） | 补 `\usepackage{...}`；补不了就在注释里写清缺什么 | 案例15 |
| 正文有 `\cite`，PDF 印 `[?]` | 全文搜 `\bibliography` / `\addbibresource` / `thebibliography` | 有 `.bib` 就补 `\bibliographystyle{plain}` + `\bibliography{<文件名>}`（`\end{document}` 前）；用 biblatex 就补 `\addbibresource` + `\printbibliography` | 案例03 |
| `\input{sections/method}` 目标不存在 | 按 `project.md` 的文件树核相对路径 | 子文件在别处就改路径；真缺就补一个最小骨架（章节标题 + `% 待作者补正文`），或在主文件里注释掉并交作者 | 案例20 |
| `\ref` 印 `??` | 搜 label 是否存在、是否在浮动体里 | 悬空引用摘掉该半句并原地留注释（不补 label）；label 在浮动体外就把 `\label` 移进对应 `figure`/`table` | 案例02、案例01 |
| 图表编号指到章节 | `fig:`/`tab:` 前缀的 label 不在浮动体里（S04） | 把 `\label` 移到 `\caption` 之后、`\end{figure}` 之前 | 案例01 |
| 图文件不在输入里 | `project.md` 图表清单的「图文件存在=否」 | 换 `\fbox{\small missing figure: 原名}` 占位并注释原名；不造图 | 案例06 |
| 浮动体没有 `\caption` | 搜 `\begin{figure}` 到 `\end{figure}` 之间 | 补占位题注（纯 ASCII 稿写 `caption to be completed`，中文稿写中文占位），标 `需作者决定` | 案例05、案例23 |
| 同一 label 定义两次 | 搜 `\label{` 的键 | 留第一次，后出现的删掉；确实指另一个图就改名加后缀 | 案例01 |
| 首个分节是 `\subsection` | 看第一个 `\section` 之前有没有 `\subsection` | 提成 `\section`，只改层级不改标题文字 | 案例07 |
| 模板必填项缺失（标题/作者/摘要/`\maketitle`） | 看 `project.md` 的模板必填项表；再按 `\documentclass` 逐个文件核 `\maketitle` | 缺 `\maketitle` 且模板要用就补；标题/作者/摘要内容归作者，只记「需作者补」 | 案例26 |
| 中文稿用 pdflatex 编 | 看文档类 `ctex*` 或 `\setCJKmainfont` / `\usepackage{xeCJK}` / `fontspec` | 引擎声明改 `xelatex`；字体缺失见案例16 | 案例22 |
| `File 'xxx.sty' not found` | 看日志原句 | 本机能装就装；装不上注释掉该 `\usepackage` 并写明装什么 | 案例15 |
| `File 'xxx.cls' not found` | 看日志原句与输入目录 | 记「模板类缺失」，不改 `\documentclass` 指向 | 案例17 |

不该你改的：

- 标题、作者、单位、图注文字、文献真假、引用指向——这些是作者内容，写成 `需作者决定`。
- 公式语义、表格数值对不对——只查定界符、编号、列数这类形式问题。
- 版式外观（页边距、字体嵌入、浮动体落页）——不做像素比对，只看日志与 PDF 出界。

## 4 引擎怎么选

`work/project.md` 的「引擎信号」是脚本读到的线索，不是结论。按这张表自己判，把结果写进 `review.md` 的「引擎：」一行：

| 源码信号 | 用哪个 | 为什么 |
|-|-|-|
| 有 `fontspec`、`xeCJK`、`ctex` 字族设置、中文正文 | `xelatex` | pdflatex 不认这些字体命令 |
| 只有 `\usepackage[utf8]{inputenc}` 或纯 ASCII | `pdflatex` | 最快，warning 最少 |
| `ctex` + 本机 xelatex 报 fontconfig 找不到字体 | `lualatex` | 同一份源码 LuaTeX 能解析字族 |
| 不认识的模板类 | 先按信号声明，编不过再看矩阵换 | 矩阵会告诉你哪条路出 PDF |

声明引擎编不过时，`复核.编译` 会给出矩阵（其余引擎的 rc/error/页数）。改 `review.md` 的「引擎：」一行再跑一次 `finalize`，不要直接改脚本。

## 5 状态口径

| 状态 | 什么时候写 |
|-|-|
| `success` | 你判定的 error 级问题都处置完；`已改未落地=0`；初检的 error 都回应过；改后稿按你声明的引擎编译 0 error（本机无 TeX 时记 skip 并在 gaps 写明） |
| `partial` | 还有 error 残留；或有初检 error 未提及；或声明引擎编不过、换引擎才过；或重项交作者未完成 |
| `blocked` | 没写 findings，或 `work/seed/` 与基线逐字节相同（等于没改） |
| `refused` | 输入 `.tex` 读不到（权限不足）。这条由脚本按事实判，并写 `missing_input.md` |

状态由你写，脚本只报 `与模型状态不符`，不改它。

## 6 检查码（复核语言，不是待办清单）

T 码与 S 码是脚本复检时用的词汇。`scan.md` 与复检残留里出现这些码，表示「查到了什么」，不表示「必须这么改」。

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
| T16 | 模板必填项缺失（标题/作者/摘要按类查；关键词只对真有 `\keywords` 的模板类报） |
| T17 | 参考文献资源缺失（`\bibliography` 指向的文件找不到） |
| T18 | 主文件结构缺项（`\documentclass` / `document` 环境） |
| T19 | 编译日志报未定义引用（undefined citation，由 `scripts/build.py` 从日志映射） |
| S01 | 用了 `\includegraphics` 但导言区没有 `graphicx`/`graphics`，也没有用自带该命令的文档类 |
| S02 | 有 `\cite` 但全文没有文献表挂接（`\bibliography`/`\addbibresource`/`thebibliography`/`\printbibliography`） |
| S03 | `\input`/`\include` 的目标文件不存在 |
| S04 | `fig:`/`tab:` 前缀的 label 不在 figure/table 环境里 |
| S05 | 任一 `\documentclass` 文件里 `\title` 存在但 `\maketitle` 缺失（不只主文件） |

PDF 版面（`scripts/pdfcheck.py`）：

| 码 | 量什么 |
|-|-|
| P01 | 正文出现 `??` / `[?]`（引用或文献未解析） |
| P02 | 文字块出界（带坐标） |
| P03 | 空白页 |
| P04 | 图对象数（与源码 `\includegraphics` 数对照） |
| P05 | 页数 |

PDF 内容（`scripts/pdfcontent.py`）：

| 码 | 量什么 |
|-|-|
| C01 | 未定义标记处数 |
| C02 | 公式符号 token 在 PDF 文本里的覆盖 |
| C03 | 表格单元格文字的覆盖 |
| C04 | `\ref` 指向的图表编号在 PDF 里出没出现 |
| C05 | 正文词覆盖（丢字、吞段） |
| C06 | 去重 `\cite` 键数与 PDF 里 `[n]` 种类数 |
| C07 | 缺字（U+FFFD / 控制字符） |

## 7 异常处理（脚本报事实，处置由你写）

| 码 | 类型 | 脚本怎么判 | 你写什么 |
|-|-|-|-|
| E01 | 缺宏包 | 日志 `File 'x.sty' not found` | 装/注释掉该宏包，或说明缺什么，写进 findings |
| E02 | 缺字体 | `Font ... not found` / `fontspec error` | 换可用字族并注替代关系；不改作者正文 |
| E03 | 模板类缺失 | 日志 `File 'x.cls' not found` | 写清缺哪个类、去哪拿，不改 `\documentclass` |
| E04 | 报错级联 | `n_cascades > 0` | 先修第一条，重编看级联是否消失 |
| E05 | 权限不足 | 逐个文件试读，捕获 `PermissionError` | 记路径，不猜内容；有可读副本就用副本并写明 |

本机没有 TeX 时 `compile.state=skip`，`gaps` 记 `no_tex_distribution`，不留假 PDF。

## 8 输出契约

证据单位：`文件:行`（`line` 级）+ 改后原文片段；`result.json` 的 `事实与来源映射` 与 `work/findings.md` 都按这个粒度写（`evidence` 的 `unit` 就是这个）。

| 平台字段（题面「输出要求」） | `result.json` 里的键 | 档位 |
|-|-|-|
| 目标产物 | `目标产物`（`fixed.tex`、`fixed/` 树、字节前后、编译） | `full` |
| 事实与来源映射 | `事实与来源映射`（每条 finding 的 `文件:行`、现象、根因、改后片段、依据） | `full` |
| 版本与边界 | `版本与边界`（版本、轮次、残留、缺口、不确定项） | `full` |
| 编译与复现记录（若 `case.json` 有） | `compile` + `out/reproduce.md` | `full` |
| 契约里出现但本包无专门产物的键 | 按最接近的产物回指，`output_contract_status` 记 `partial` | `partial` |

`out/result.json` 的关键键：

| 键 | 内容 |
|-|-|
| `case_id` | 取 `case.json` 的 `case_id`/`id`，缺则用目录名 |
| `status` / `status_reason` | 取你 `review.md` 的「状态：」「理由：」，脚本不改 |
| `模型诊断` | findings 条数、五类处置计数、模型额外发现、初检未提及、已改未落地、判不成立 |
| `复核` | 脚本初检、模型发现、对账四栏、复检残留、编译、异常、`与模型状态不符` |
| `目标产物` / `事实与来源映射` / `版本与边界` | 契约三键的实体 |
| `PDF核对` / `PDF内容` / `编译矩阵` / `体裁与格式` / `跨发行版` | 从 PDF 与编译日志量出来的事实 |
| `异常处置` | E01–E05 的触发条件、观测、命中、处置 |
| `图表清单` | 原稿与改后稿每个 figure/table 的 `文件:行`、label、caption、图文件在不在 |
| `效率度量` | 脚本初检、模型发现、额外发现、finalize 轮次、返工处数、编译轮次 |
| `gaps` / `uncertainty` | 未解决的、需要人接手的、本机做不到的 |

## 9 预算

题面给 64 次请求、900 秒、单次 16384 token。建议 5–7 次：

| 花在哪 | 请求数 |
|-|-|
| 取证 + 读材料（一批读完） | 1–2 |
| 写 findings + 改稿 | 1–2 |
| 写 review | 1 |
| 复核与返工 | 1–2 |

额度紧时合并读材料与改稿，不要退回「只出报告不改稿」。

## 10 限制

- 不做版式外观比对（页边距、字体嵌入、浮动体落页），只看日志与 PDF 出界。
- 不判公式语义与表格数值对错。
- 不代写作者内容（标题、作者、图注、文献真假、引用指向）。
- 不联网；缺的宏包与文献不下载。
- 静态检查有已知误报：T08 把注释与 verbatim 里的花括号算进去；S03 不认用宏拼出来的路径。命中先看一眼再改。

## 11 文件地图

| 想知道 | 看 |
|-|-|
| findings / review 格式与操作约定 | `work/guide.md`、本文件第 2 节 |
| 每类缺陷怎么改、错成什么样 | `prompts/case_table.md` |
| 材料逐份怎么读 | `prompts/parse_guide.md` |
| 交付前逐条自查 | `prompts/selfcheck.md` |
| 谁判、判在哪 | `rules/judgment.md` |
| 模板必填项清单 | `rules/templates.json` |
| T 码怎么算 | `scripts/texcheck.py` |
| S 码怎么算 | `scripts/recheck.py` |
| 编译日志怎么解析 | `scripts/build.py` |
| PDF 版面怎么量 | `scripts/pdfcheck.py` |
| PDF 内容怎么核 | `scripts/pdfcontent.py` |
| 工程识别（主文件、`\input` 树、bib、引擎） | `scripts/project.py` |
| 调用命令与真实输出 | `examples/call.md` |
| 白模对照、边界、指标口径 | `docs/对比与边界.md` |
| 回归用例 | `tests/README.md`、`tests/run_cases.py` |

## 12 维护

| 项 | 内容 |
|-|-|
| 版本 | `environment/resources.yaml` 的 `version`，当前 5.0.0；每次改动递增 |
| 更新方式 | 改 `run.py` 或 `prompts/` 后按 `tests/README.md` 跑两段；状态三档（blocked / partial / success）不变坏才保留 |
| 维护者 | 参赛者；问题写进 `GITHUB_URL.txt` 指向的仓库 issue |
| 已知限制 | 见第 10 节与 `docs/对比与边界.md` 的「边界」 |
