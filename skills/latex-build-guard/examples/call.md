# 最小调用示例（示意输出，非正式案例结果）

> 实际运行时 `.tex` 与 `.bib` 由平台放在 `/input` 下，包内不附 `.tex`（Skill 资源只收 `.md/.py/.json/.yaml/.txt`）。
> 下面的输出取自 2026-12-01 本机实跑 `tests/cases/single` 的输入（16 行示例稿），用来说明接口与产物形态，不代表组织方固定案例的评分结果。

## 输入

```text
/input/case.json     任务契约（case_id、output_contract）
/input/paper.tex     主文件（或被识别为主文件的 .tex）
/input/refs.bib      参考文献库（可选）
```

示例稿含重复 `\label`、悬空 `\ref`、缺 caption 的图、缺图、`\subsection` 提前、`\cite` 无 `\bibliography`、`\includegraphics` 未加载 `graphicx`。

## 命令

```bash
# 第 1 段：取材料（脚本）
python run.py --stage evidence --input /input --work /app/work --out /app/output

# 中间：你读 work/guide.md、project.md、build_original.md、seed/**.tex、bib.md
#      写 work/findings.md，改 work/seed/，写 work/review.md

# 第 2 段：复核（脚本）
python run.py --stage finalize --input /input --work /app/work --out /app/output
```

## 示意输出（实跑值）

`--stage evidence`：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "case_id": "test-single",
 "main": "paper.tex", "scan_defects": 10, "scan_error": 7, "files_in_seed": 2, "figures": 1,
 "compile_baseline": {"skipped": "compile_failed", "n_errors": 1, "n_warnings": 3}}
```

`--stage finalize`（模型写 9 条 findings、改 7 处、2 处仅提示之后）：

```json
{"ok": true, "stage": "finalize", "status": "success", "scan_defects": 10, "findings": 9,
 "extra": 1, "unmentioned": 0, "unlanded": 0, "residue": 1, "residue_error": 0,
 "mismatch": false, "engine_declared": "pdflatex", "engine_used": "pdflatex",
 "exceptions": 0, "compile": {"state": "pass", "n_errors": 0, "n_warnings": 0, "pages": 1}}
```

## 产物

| 文件 | 内容 |
|-|-|
| `out/fixed.tex` | 模型改后的主文件（示例 19 行，原 16 行 385 B） |
| `out/fixed/` | 整棵改后稿树（含 `refs.bib`） |
| `out/fixed.pdf` | 按 `review.md` 声明引擎真编译出来的 PDF（0 error 且日志报页数才落） |
| `out/changes.md` | 模型 findings 原文搬过来，附初检未提及与已改未落地清单 |
| `out/report.md` | 工程、模型诊断、脚本初检、复检残留、复核 |
| `out/result.json` | 契约三键 + `模型诊断` + `复核` + `PDF核对` / `PDF内容` / `编译矩阵` + `gaps` |

示意稿的 findings（节选）：`T10` 提层级、`T02` 摘悬空 `\ref` 留注释、`T06` 补占位题注、`S01/T09` 两条原因一处改（换占位框，顺带不用 graphicx）、`S04/T01` 把 label 移进浮动体并去重、`S02` 补 `\bibliographystyle{plain}` + `\bibliography{refs}`、`T05` 未引用条目保留。另有一条脚本初检没查到的体裁观察（摘要只有一句），记在 `模型额外发现`。

示例仅演示接口，不是组织方案例结果。
