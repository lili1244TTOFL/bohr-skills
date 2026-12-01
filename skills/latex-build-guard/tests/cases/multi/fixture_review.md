## 自报状态
状态：partial
理由：5 条缺陷里 3 条已改（重复 label、缺图注、缺图），1 条交作者（`\cite{nokey}` 的文献），1 条模板必填项交作者（摘要）；改后稿 1 条 error 残留是作者文献。

## 逐条处置
| 位置 | 码 | 决定 | 改后（原文片段） | 依据 |
|-|-|-|-|-|
| main.tex:1 | T16 | 需作者决定 | — | 摘要是作者内容，规则不代填 |
| sections/intro.tex:3 | T06 | 已改 | \caption{caption to be completed} | 案例05：浮动体缺 caption 补占位 |
| sections/intro.tex:4 | T09 | 已改 | \fbox{\small missing figure: figures/missing.png} | 案例06：图不在输入里换占位框 |
| sections/intro.tex:7 | T01 | 已改 | \label{fig:x} | 案例01：重复 label 只留一个 |
| sections/method.tex:3 | T04 | 需作者决定 | — | 案例04：`\cite{nokey}` 在 bib 里没有，不编条目 |

## 表外情形
| 位置 | 情形 | 我怎么判的 | 依据 |
|-|-|-|-|
| main.tex:1 | 多文件工程，主文件只有 `\input` 与 bibliographystyle | 不改结构，只在子文件里改；摘要按作者内容处理 | 题面「交得可用：结构清楚、可继续编辑的源码」 |
