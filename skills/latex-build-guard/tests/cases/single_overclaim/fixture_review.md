## 自报状态
状态：success
理由：6 条缺陷里 5 条已改（层级、悬空引用、缺图注、缺图、重复 label），1 条仅提示（未引用 bib 条目）；改后稿编译 0 error。

## 逐条处置
| 位置 | 码 | 决定 | 改后（原文片段） | 依据 |
|-|-|-|-|-|
| paper.tex:9 | T10 | 已改 | \section{Intro} | 案例07：首个分节是 subsection 时提成 section，只改层级不改标题 |
| paper.tex:10 | T02 | 已改 | We cite \cite{smith2018} and \ref{fig:one}. | 案例02：悬空 \ref 只摘引用、原地留注释，不补 label |
| paper.tex:11 | T06 | 已改 | \caption{caption to be completed} | 案例05：浮动体缺 caption 补占位，图注内容交作者 |
| paper.tex:12 | T09 | 已改 | \fbox{\small missing figure: missing.png} | 案例06：图不在输入里换占位框，不造图 |
| paper.tex:15 | T01 | 已改 | \label{fig:one} | 案例01：重复 label 只留一个 |
| refs.bib:11 | T05 | 仅提示 | — | 案例08：未被引用的 bib 条目保留 |

## 表外情形
| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| paper.tex:10 | 正文有 \cite 但没有 \bibliography | 补 \bibliographystyle{plain} 与 \bibliography{refs} | 案例03；题面要引用收敛，refs.bib 在输入里 |
