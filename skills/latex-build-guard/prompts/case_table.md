# 案例提示表（LaTeX 编译与改稿的正反案例）

这是这道题上已经踩出来的真实案例，一条一行。给的是判断的形状，不是阈值。

## 怎么用

1. 先自己读源码与 `work/build_original.md`，把你的判断写进 `work/findings.md`。
2. 写的时候拿这张表对照：这条像表里哪一行？像就按「正确做法」做，并在依据里写编号（如 `案例01`）。
3. 一行都不像，按题面与原文自己判，记进 `work/review.md` 的「表外情形」。
4. 最后再看 `work/scan.md` 有没有你漏掉的，不拿它当起点。
5. 表里没有的情形不许硬套。套错比不套更糟。

「怎么发现的」写的是这条从哪来：`demo` 指 `examples/` 的 16 行示例稿实跑；`白模` 指 `02_bare\bare\写作13`；`实测` 指本包某次运行；`未实跑` 表示只有判据、没有跑过的样例，照做可以，不要声称测过。

## 表

| 编号 | 情形（原行长什么样） | 正确做法 | 反例（错成什么样） | 我们怎么发现的 |
|-|-|-|-|-|
| 案例01 | 同一个 `\label` 出现两次：`\label{fig:one}` 紧接又一行 `\label{fig:one}` | 留第一次，后出现的删掉；若后一处确实指另一个图，改名加后缀 `fig:one-b`，两处都保留 | 两处都留（T01 复检还在），或把两处都删（引用断链） | demo：`paper.tex` 14/15 行重复 label，处置后复检 T01 消失 |
| 案例02 | `\ref{fig:missing}`，全文没有 `\label{fig:missing}` | 把这半句从正文摘掉，原位留一行注释写明原句与原因；不补 `\label` | 补一个 `\label{fig:missing}` 冒充指向；或整句删掉不留痕 | demo：`paper.tex:10`，白模同稿也选择删引用 |
| 案例03 | 正文有 `\cite{smith2018}`，但全文没有 `\bibliography` | 在 `\end{document}` 前补 `\bibliographystyle{plain}` 与 `\bibliography{refs}`（按输入里的 `.bib` 文件名） | 补完不写 `\bibliographystyle`（bibtex 出空 bbl，引用仍 `??`） | demo：补两行后编译 0 warning、引用收敛 |
| 案例04 | `\cite{nokey}`，`.bib` 里没有 `nokey` | 属作者内容：保留 `\cite`，在 findings 的处置列写「需作者决定」，依据写「需作者补该文献」，`gaps` 记明缺哪个键 | 自己编一条 bib 条目让它「不报错」 | 未实跑（判据来自题面「引用…与原文意图一致」与白模做法） |
| 案例05 | `\begin{figure}` 环境里没有 `\caption` | 补占位题注 `\caption{caption to be completed}`（纯 ASCII 稿）或 `\caption{（图注待补）}`（中文稿），并在 findings 的处置列标「需作者决定」 | 编一句真图注；或把 figure 环境整个删掉 | demo：`paper.tex:11`，补占位后 T06 消失 |
| 案例06 | `\includegraphics{missing.png}`，文件不在输入里 | 换成 `\fbox{\small missing figure: missing.png}` 占位，注释写原名与回退方式；findings 的处置列标「环境缺失」 | 留 `\includegraphics`（编译直接 error）；或用 `\rule` 画个假图 | demo：`paper.tex:12`，换占位框后编译 0 error |
| 案例07 | 首个分节是 `\subsection{Intro}`，之前没有 `\section` | 提成 `\section{Intro}`，只改层级不改标题文字 | 把 `\subsection` 改成 `\subsubsection`（层级更错）；或补一个空 `\section{}` | demo：`paper.tex:9`，提升后 T10 消失 |
| 案例08 | `.bib` 里有条目正文没引用：`@book{unused2020, ...}` | 保留，findings 的处置列写「仅提示」 | 删掉作者的文献条目 | demo：`refs.bib:11`，复检仍 T05（info，不压状态） |
| 案例09 | 稿子是 `article` / `report` 这类标准类，没有 `\keywords{...}` | 不管这一项：本包按文档类判必填项（`rules/templates.json` 的 `only_for`），`\keywords` 只对 llncs / IEEEtran / acmart / elsarticle / ctex / thesis 这类真有该命令的模板报 | 替作者编关键词；或为了「补必填项」加宏包、自定义 `\keywords` 宏（会把编译改坏） | 12-01 实测：单文件案原报 T16（关键词），改判据后 defects 7→6、复检残留 2→1；白模同稿同步减少 |
| 案例10 | 环境不配对：`\begin{figure}` 没有对应 `\end{figure}`，或多了 `\end` | 读环境栈定位缺在哪一层，把缺的 `\end` 补在该环境最后一个子环境之后；改完在 findings 里写清补在第几行 | 把两个环境都删了「让它编过」；或在文件末尾乱补 `\end` | 未实跑（判据：texcheck 的 T07 报栈顶名字） |
| 案例11 | 花括号不配对：全文 `{` 比 `}` 多 2 | 按报出的行号找最近的 `{` 补 `}`；注意注释与 verbatim 里的括号脚本也会数进去，先人看一眼 | 凭计数在文件末尾补 `}}` | 未实跑；已知误报：注释里的大括号会被计入（旧版实测示例差值 2） |
| 案例12 | `\label{sec:x}` 定了但全文没 `\ref` 指它 | 仅提示，保留 | 删 label（可能破坏后续引用） | 未实跑（T03 是 info） |
| 案例13 | 表格列格式写 `{lll}`，某行有 4 个 `&` | 按表头列数改行（把多余的 `&` 与内容并进最后一列，或补 `\multicolumn`）；改不了就标「需作者决定」 | 把列格式改成 `{llll}` 掩盖 | 未实跑（T11 判据：列数与 `&` 计数） |
| 案例14 | 数学定界符不闭合：`$x + y` 结尾没有第二个 `$` | 找到该行成对的定界符补上；跨行公式按 `\[ \]` 或 `equation` 补完 | 把 `$` 全删了 | 未实跑（T12 判据） |
| 案例15 | 编译日志 `File 'bm.sty' not found` | 本机有就用 `tlmgr` 装；装不上就注释掉该 `\usepackage` 并在注释写清装什么、怎么回退 | 留着不管（编译继续失败）；或删掉数学公式绕开 | 实测（旧版 F07 在 demo 上走过同一分支） |
| 案例16 | 编译日志 `Font 'SimSun' not found`（XeLaTeX） | 换可用字族（如 `Noto Serif CJK SC`）并在注释写替代关系；不改作者正文 | 把 `\setCJKmainfont` 整行删掉（中文变成方框） | 未实跑（本机 TinyTeX 无中文字体） |
| 案例17 | 日志 `File 'elsarticle.cls' not found` | 记「模板类缺失」，写清缺哪个类、去哪拿；不改 `\documentclass` 指向 | 把 `\documentclass` 换成 `article` 让它编过 | 未实跑 |
| 案例18 | 输入目录里有文件不可读（`PermissionError`） | 记路径与错误，不猜内容；能绕过就用同名的可读副本并写明 | 静默跳过当没这个文件 | 未实跑 |
| 案例19 | 一条 error 后面跟 10 条同类 error | 先修第一条，重编一次看级联是否消失；剩下的再逐条处置 | 从最后一条开始改 | 实测：旧版 `build.n_cascades` 在 demo 上记 0，真实级联见 `reproduce.md` 的轮次记录 |
| 案例20 | 主文件写 `\input{sections/intro}`，子文件在 `sections/intro.tex` | 改子文件时按 `work/project.md` 的文件树找；改主文件里的路径要保证相对路径仍对 | 把子文件内容整段搬进主文件（破坏作者结构） | 未实跑（`tests/cases/multi` 有同一结构的输入） |
| 案例21 | `\graphicspath{{figures/}}`，图在 `figures/x.png` | 只改引用名，不改 `\graphicspath`；图缺失时按案例06 处理 | 把 `\graphicspath` 删掉 | 未实跑 |
| 案例22 | 中文稿：`\documentclass{ctexart}` + `\setCJKmainfont` | 引擎用 `xelatex`（`work/project.md` 的「引擎」一行已给出）；缺字体按案例16 | 用 `pdflatex` 编中文稿 | 未实跑（本机无中文宏包） |
| 案例23 | 占位题注写成中文，但整篇是纯 ASCII 稿 | 纯 ASCII 稿用英文占位 `caption to be completed`，避免引入编码问题 | 中英混排的占位（`\caption{图注待补}` 出现在只声明 `inputenc` 的稿里） | 实测：旧版 F03 按稿子语言选占位，两种都跑过 |
| 案例24 | 编译成功但日志页数为 0，或 PDF 是空的 | 不认这份 PDF：`gaps` 记「日志没有写出页数」，不产出 `fixed.pdf` | 把上一轮的旧 PDF 拷过去充数 | 实测：旧版 `build.pdf_note` 会拦这一条 |
| 案例25 | 本机没有 `latexmk`/`pdflatex` | `compile.state=skip`，`gaps` 记 `no_tex_distribution`；照样交改后稿 | 伪造 `fixed.pdf` 或写「已编译通过」 | 实测：清白环境跑一次即得 skip |
| 案例26 | 稿子里 `\title{}` `\author{}` 都是作者事实，但为空 | 只记「模板必填项缺失」，不代填 | 编一个标题/作者名 | 未实跑（T16 判据在 `rules/templates.json`） |
| 案例27 | `\author{A \and B}` 多作者行，字号与位置像标题 | 不要动结构；只按 T16 查必填项在不在 | 把它当标题移走 | 未实跑（排版层判断，本包不做） |
| 案例28 | 用了 `\includegraphics`，但导言区没有 `graphicx`，编译报 `Undefined control sequence` | 补 `\usepackage{graphicx}`；如果图文件也不在输入里，再按案例06 换占位框 | 只换占位框不补宏包（后面还有 `\includegraphics` 就继续报）或只补宏包不处理缺图（编译照样 error） | 实测：单个 `.tex` 案例 `paper.tex:12`，原稿 `pdflatex rc=12`，补宏包后过 |
| 案例29 | 主文件 `\input{sections/method}`，`sections/method.tex` 不存在 | 按 `project.md` 的文件树核相对路径；真缺就补一个最小骨架（`\section{...}` + `% 待作者补正文`），或在主文件里注释掉并把这条写成交作者 | 改 `\input` 指向一个已存在的文件（把内容搬到一起，破坏作者结构）；或放着不管，编译直接 `File not found` | 实测：三文件案例拆掉子文件后 `pdflatex` 报 `File 'sections/method.tex' not found` |
| 案例30 | `\ref{fig:pipeline}` 没有 label，就在引用附近补一行 `\label{fig:pipeline}` | 不补 label：label 要放进真正的 `figure` 环境才有正确编号；补不了就摘掉该引用并在原位留注释。`fig:`/`tab:` 前缀的 label 落在浮动体外，引用会指到章节号 | 在 `\ref` 附近补 label（`??` 消失，编号指到第 1 节，语义更错）；或把 label 放在 `\section` 下面 | 实测：旧版修复逻辑插 label 后 `PDF核对` 无 `??`，但 `Figure 1` 指向章节 |
| 案例31 | 有 `\documentclass` 的文件里 `\title` / `\author` 都在，全文没有 `\maketitle` | 补 `\maketitle`（模板用自定义落版命令时按模板来）；标题作者内容不动 | 只查主文件、漏掉工程里第二份 `.tex` 的 `\maketitle`；或替作者改标题 | 实测：三文件案例第二份文档缺 `\maketitle`，旧版只查主文件漏报 |

## 表里没有的情形

下面这些是这题的真实空白，遇到就按题面与原文判，记进「表外情形」并写清依据：

- 公式语义对不对（符号含义、推导正确性）——本包只查定界符与编号，语义不判
- 表格里的数值对不对——本包只查列数与 `&` 计数
- 图表的版式位置（浮动体落在哪一页）——不判
- 期刊模板的版式细节（页边距、行距、字体大小）——不判
- 参考文献样式（`.bst` 排序与缩略）——不判，只比对键集合
