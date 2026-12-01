# 回归用例（v5 两段式）

包内只许 `.md/.py/.json/.yaml/.txt`，所以用例源码存成 `*.tex.txt` / `*.bib.txt`，`run_cases.py` 跑之前还原成 `.tex` / `.bib`。

## 怎么跑

```bash
python tests/run_cases.py            # 五案，不编译
python tests/run_cases.py --compile  # finalize 段真编译（本机要有 TeX）
python tests/run_cases.py --keep     # 保留临时目录看中间产物
```

2026-12-01 实跑：五案全部 PASS，失败断言 0（`--compile` 下三案真编译通过）。临时目录落在系统 temp（`w13-<案名>-*`），不写回包内。

## 五个案子

| 案子 | 输入 | 期望（`case.json` 的 `expect`） |
|-|-|-|
| `single` | 16 行单文件稿 + `refs.bib`：重复 label、悬空 `\ref`、缺 caption、缺图、`\subsection` 提前、`\cite` 无 `\bibliography`、`\includegraphics` 无 `graphicx`、label 在浮动体外 | evidence 出 10 条（T01/T02/T05/T06/T09/T10 + S01/S02/S04×2）；给 findings（9 条，含 1 条脚本没查到的体裁观察）与改后稿后：`status=success`、`findings=9`、`extra=1`、`unmentioned=0`、`unlanded=0`、`residue_error=0`、`mismatch=false`、`fixed.tex` 在 |
| `multi` | 三文件工程 `main.tex` + `sections/{intro,method}.tex` + `refs.bib`，`\graphicspath{{figures/}}`，跨文件 `\label`/`\ref`/`\cite`，`\cite{nokey}` 不在 bib | 主文件 `main.tex`；evidence 出 7 条（T01/T04/T06/T09/T16 + S04×2）；finalize 后 `status=partial`、`findings=7`、`unmentioned=0`、`residue_error=1`（作者文献）、`mismatch=false` |
| `single_overclaim` | 同 `single` 输入 + 改后稿；findings 里**漏掉** `paper.tex:12` 的两条 error，review 仍写 `success` | `status=success`（模型写的，脚本不改）、`unmentioned_error=2`、`mismatch=true`、`residue_error=0` |
| `report` | `report` 文档类 + `\chapter` 结构，缺 caption 的图、缺图、`\includegraphics` 无 `graphicx`、缺摘要 | 主文件 `thesis.tex`；evidence 出 4 条（T06/T09/S01/T16 摘要那条）；此案只跑 evidence 段 |
| `no_model` | 同 `single` 输入，不给 findings、不改 `seed/` | finalize 出 `status=blocked`，`out/fixed.tex` 不存在；证明脚本不代改 |

`single_overclaim` 证明「漏写初检 error」会被对账抓到且不改 `status`；`no_model` 证明没有模型产物就不出成品。`multi` 的模型产物放在 `fixed/` 子目录（`*.tex.txt`），`run_cases.py` 会把它铺到 `work/seed/` 再跑 finalize。

## 每个案子带什么

| 文件 | 作用 |
|-|-|
| `case.json` | `case_id`、`output_contract`、`expect`（主文件、初检码集合、初检条数、finalize 期望） |
| `*.tex.txt` / `*.bib.txt` | 输入源码（按原文件名还原） |
| `fixture_fixed.tex.txt` / `fixed/**` | 可选：模型改后稿（模拟模型产物） |
| `fixture_findings.md` | 可选：模型写的 `work/findings.md`（没有它就当模型没写） |
| `fixture_review.md` | 可选：模型写的 `work/review.md` |

## 没有覆盖到的

- 中文稿（`ctexart` + XeLaTeX）：本机 TinyTeX 无中文字体与 ctex 宏包，未跑；判据写在 `prompts/case_table.md` 案例22。
- 缺宏包 / 缺字体 / 模板类缺失：E01–E05 的分支在 3.1.0 用包外构造输入验过（`F:\finalber\09_temp\_w13exc`），v5 未改这些分支，但没有做成自动用例。
- 真实论文规模（几百行、多图多表）：本机只有示例稿，未跑。
- `llncs` / `elsarticle` 模板：要装 TeX 包，未跑。
- 重复运行的逐字节一致性：实测过（`fixed.tex` 同哈希、PDF 同字节、六组复核字段相等），但没做成自动用例。
