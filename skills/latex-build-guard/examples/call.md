# 最小调用示例（示意输出，非正式案例结果）

> 实际运行时 `.tex` 与 `.bib` 由平台放在 `/input` 下，包内不附 `.tex`（Skill 资源只收 `.md/.py/.json/.yaml/.txt`）。
> 下面的输出取自 2026-12-01 本机实跑 `examples/examples_inputs.md` 里的 16 行示例稿，用来说明接口与产物形态，不代表组织方固定案例的评分结果。

## 输入

```text
/input/case.json     任务契约（case_id、output_contract）
/input/paper.tex     主文件（或被识别为主文件的 .tex）
/input/refs.bib      参考文献库（可选）
```

示例稿含重复 `\label`、悬空 `\ref`、缺 caption 的图、缺图、`\subsection` 提前、`\cite` 无 `\bibliography`。

## 命令与两段

```bash
# 第 1 段：取材料（脚本）
python run.py --stage evidence --input /input --work /app/work --out /app/output

# 第 2 步到第 6 步：模型读材料、改 work/seed/、写 work/review.md

# 第 2 段：复核（脚本）
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

## 示意输出（示例，实跑值）

`--stage evidence`：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "case_id": "demo-latex-001",
 "main": "paper.tex", "defects": 6, "files_in_seed": 2,
 "compile_baseline": {"skipped": "compile_failed", "n_errors": 1, "n_warnings": 3}}
```

`--stage finalize`（模型改完 5 处、仅提示 1 处之后）：

```json
{"ok": true, "stage": "finalize", "status": "success", "defects": 6, "dispositions": 6,
 "uncovered": 0, "residue": 1, "residue_error": 0, "mismatch": false,
 "compile": {"state": "pass", "n_errors": 0, "n_warnings": 0, "pages": 1}}
```

## 产物

| 文件 | 内容 |
|-|-|
| `out/fixed.tex` | 模型改后的主文件（示例 763 B（LF 存盘，Windows 写 CRLF 时 782 B），原 385 B） |
| `out/fixed/` | 整棵改后稿树（含 `refs.bib`） |
| `out/fixed.pdf` | 由 `out/fixed.tex` 真编译出来的 PDF（0 error 且日志报页数才落） |
| `out/changes.md` | 模型的逐条处置原文搬过来，附未处置与不可回指清单 |
| `out/report.md` | 原稿缺陷、处置、残留、体检 |
| `out/result.json` | 三契约键 + `体检` + `处置` + `表外情形` + `compile` |

示意稿的处置（节选）：`T10` 提层级、`T02` 摘悬空 `\ref` 留注释、`T06` 补占位题注、`T09` 换占位框、`T01` 去重复 label、`T05` 未引用条目保留；另外补了 `\bibliographystyle{plain}` + `\bibliography{refs}`。这篇示例稿的模板类是 `article`，`\keywords` 命令在 `article.cls` 里不存在，所以本包不再对这类报 T16 关键词（`rules/templates.json` 的 `only_for`）。

示例仅演示接口，不是组织方案例结果。
