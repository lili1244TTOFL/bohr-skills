## 诊断

| 位置 | 现象 | 根因 | 处置 | 改后片段 | 依据 |
|-|-|-|-|-|-|
| paper.tex:9 | 首个分节是 \subsection，之前没有 \section | 作者把一级标题写成了二级 | 已改 | \section{Intro} | 案例07 |
| paper.tex:10 | \ref{fig:missing} 指向的 label 全文不存在 | 作者删图时没删引用 | 已改 | We cite \cite{smith2018} and \ref{fig:one}. | 案例02 |
| paper.tex:11 | figure 环境没有 \caption | 浮动体缺题注 | 已改 | \caption{caption to be completed} | 案例05 |
| paper.tex:14 | \label{fig:one} 写在 figure 环境外 | label 没放进浮动体 | 已改 | \label{fig:one} | 案例01 |
| paper.tex:15 | 第二个 \label{fig:one} 与 14 行重复 | 复制粘贴 | 已改 | \end{figure} | 案例01 |
| paper.tex:10 | 有 \cite 但全文没有 \bibliography | 文献表没挂上 | 已改 | \bibliography{refs} | 案例03 |
| refs.bib:11 | unused2020 没有被正文引用 | 作者留的备用文献 | 仅提示 | — | 案例08 |
| paper.tex:6 | 摘要只有一句话，与标题重复表达 | 作者摘要写得短 | 仅提示 | — | 体裁观察 |

## 表外情形

| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| paper.tex:10 | 原句里的 and \ref{fig:missing} 被摘掉 | 不补 label；原位留注释 | 案例02 |
