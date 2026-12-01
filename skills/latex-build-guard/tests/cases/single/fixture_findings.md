## 诊断

| 位置 | 现象 | 根因 | 处置 | 改后片段 | 依据 |
|-|-|-|-|-|-|
| paper.tex:9 | 首个分节是 \subsection，之前没有 \section；目录层级是错的 | 作者把一级标题写成了二级 | 已改 | \section{Intro} | 案例07；project.md 显示这是第一个分节 |
| paper.tex:10 | \ref{fig:missing} 指向的 label 全文不存在；PDF 会印 ?? | 作者删图时没删引用 | 已改 | We cite \cite{smith2018} and \ref{fig:one}. | 案例02；scan.md T02 |
| paper.tex:11 | figure 环境没有 \caption，图表编号出不来 | 浮动体缺题注 | 已改 | \caption{caption to be completed} | 案例05；scan.md T06 |
| paper.tex:12 | \includegraphics 既没加载 graphicx，文件 missing.png 也不在输入里；编译日志 paper.tex:12 Undefined control sequence | 缺宏包与缺图两个原因叠在一起 | 已改 | \fbox{\small missing figure: missing.png} | 案例28/06；scan.md S01、T09 |
| paper.tex:14 | \label{fig:one} 写在 figure 环境外，引用会指到第 1 节 | label 没放进浮动体 | 已改 | \label{fig:one} | 案例01；scan.md S04 |
| paper.tex:15 | 第二个 \label{fig:one} 与 14 行重复 | 复制粘贴留下的重复键 | 已改 | \end{figure} | 案例01；scan.md T01 |
| paper.tex:10 | 有 \cite 但全文没有 \bibliography，引用会印 [?] | 文献表没挂上 | 已改 | \bibliography{refs} | 案例03；scan.md S02 |
| refs.bib:11 | unused2020 没有被正文引用 | 作者留的备用文献 | 仅提示 | — | 案例08 |
| paper.tex:6 | 摘要只有一句话，与标题重复表达 | 作者摘要写得短 | 仅提示 | — | 体裁观察；不属编译缺陷 |

## 表外情形

| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| paper.tex:10 | 原句里的 and \ref{fig:missing} 被摘掉 | 不补 label：补了等于替作者指定指向；原位留注释说明 | 案例02 |
