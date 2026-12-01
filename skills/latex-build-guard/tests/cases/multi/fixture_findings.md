## 诊断

| 位置 | 现象 | 根因 | 处置 | 改后片段 | 依据 |
|-|-|-|-|-|-|
| main.tex:1 | 有 \title/\author，全文没有 abstract | 节选稿，作者没给摘要 | 需作者决定 | — | 案例26；摘要内容归作者 |
| sections/intro.tex:3 | figure 环境没有 \caption | 浮动体缺题注 | 已改 | \caption{caption to be completed} | 案例05；scan.md T06 |
| sections/intro.tex:4 | \includegraphics{figures/missing.png} 指向的文件不在输入里 | 图没随稿提供 | 已改 | \fbox{\small missing figure: figures/missing.png} | 案例06；project.md 图表清单 |
| sections/intro.tex:6 | \label{fig:x} 在 \end{figure} 之后，引用会指到第 1 节 | label 放错位置 | 已改 | \label{fig:x} | 案例01；scan.md S04 |
| sections/intro.tex:7 | 第二个 \label{fig:x} 与第 6 行重复 | 复制粘贴 | 已改 | \end{figure} | 案例01；scan.md T01 |
| sections/intro.tex:7 | 同一处 label 仍在浮动体外（S04 在同一行的另一条） | 两处 label 都要移进浮动体 | 已改 | \label{fig:x} | 案例01 |
| sections/method.tex:3 | \cite{nokey} 的键在 refs.bib 里没有 | 作者漏给这篇文献 | 需作者决定 | — | 案例04；bib.md 的「找不到的键」 |

## 表外情形

| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| main.tex:1 | 多文件工程，主文件只有 \input 与 bibliographystyle | 不改结构，只在子文件里改 | 题面「交得可用：结构清楚、可继续编辑的源码」 |
