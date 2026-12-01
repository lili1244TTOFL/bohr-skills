# 回归用例（两段式）

包内只许 `.md/.py/.json/.yaml/.txt`，所以用例源码存成 `*.tex.txt` / `*.bib.txt`，`run_cases.py` 跑之前还原成 `.tex` / `.bib`。

## 怎么跑

```bash
python tests/run_cases.py            # 四个案子，不编译
python tests/run_cases.py --compile  # finalize 段真编译（本机要有 TeX）
python tests/run_cases.py --keep     # 保留临时目录看中间产物
```

2026-12-01 实跑：四个案子全部 PASS，失败断言 0。临时目录落在系统 temp（`w13-<案名>-*`），不写回包内。

## 四个案子

| 案子 | 输入 | 期望（`case.json` 的 `expect`） |
|-|-|-|
| `single` | 16 行单文件稿 + `refs.bib`：重复 label、悬空 `\ref`、缺 caption、缺图、`\subsection` 提前、`\cite` 无 `\bibliography`、未引用 bib 条目（`article` 类不查关键词，见 `rules/templates.json` 的 `only_for`） | evidence 出 6 条（T01/T02/T05/T06/T09/T10）；给模型产物与 review 后 finalize：`status=success`、`uncovered=0`、`residue_error=0`、`mismatch=false` |
| `multi` | 三文件工程 `main.tex` + `sections/{intro,method}.tex` + `refs.bib`，`\graphicspath{{figures/}}`，跨文件 `\label`/`\ref`/`\cite`，`\cite{nokey}` 不在 bib | 主文件识别为 `main.tex`；evidence 出 5 条（T01/T04/T06/T09/T16，摘要那条；关键词不报）；finalize 后 `status=partial`、`uncovered=0`、`residue_error=1`、`mismatch=false` |
| `single_overclaim` | 同 `single` 的输入；模型 `review.md` 写 `success`，但改后稿里 `\subsection{Intro}` 没提级 | `status=success`（模型写的，脚本不改）、`uncovered=0`、`residue_error=1`、`mismatch=true` |
| `report` | `report` 文档类 + `\chapter` 结构，缺 caption 的图、缺图、缺摘要（`report` 类不查关键词） | 主文件识别为 `thesis.tex`；evidence 出 3 条（T06/T09/T16 摘要那条）；此案只跑 evidence 段 |

第三案证明模型虚报能被抓到且不改 `status`；`multi` 的模型产物放在 `fixed/` 子目录（`*.tex.txt`），`run_cases.py` 会把它铺到 `work/seed/` 再跑 finalize。

## 每个案子带什么

| 文件 | 作用 |
|-|-|
| `case.json` | `case_id`、`output_contract`、`expect`（主文件、缺陷码、缺陷数、finalize 期望） |
| `*.tex.txt` / `*.bib.txt` | 输入源码（按原文件名还原） |
| `fixture_fixed.tex.txt` / `fixed/**` | 可选：模型改后稿（模拟模型产物） |
| `fixture_review.md` | 可选：模型写的 `work/review.md` |

## 没有覆盖到的

- 中文稿（`ctexart` + XeLaTeX）：本机 TinyTeX 无中文字体与 ctex 宏包，未跑；判据写在 `prompts/case_table.md` 案例22。
- 缺宏包 / 缺字体 / 模板类缺失：只在 `case_table.md` 里给判据，样本在包外（`F:\finalber\09_temp\_w13exc`）。
- 真实论文规模（几百行、多图多表）：本机只有示例稿，未跑。
- 同输入重复运行的逐字节一致性：实测过（`fixed.tex` 哈希相同），但没做成自动用例。
