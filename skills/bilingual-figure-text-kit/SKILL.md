---
name: bilingual-figure-text-kit
description: 适用于科研图中的标签文字修正与中英双语排版任务：读取 /input/case.json 与 task.md，按给定的准确文字或中英对照表改写标签，只输出要求的语言版本，交付更新后的图片、标签核对结果 label_check.json 和满足 output_contract 的 result.json；不自行翻译术语，不改非目标图形与指示关系。
---

# 科研图的文字修正与中英双语排版

## 1 用途

本 Skill 把科研图稿里错误、缺符号或写法不规范的标签，改成 `case.json` 给定的准确文字，并按要求的语言版本（中文、英文或中英双语）完成换行、字号、位置与间距安排，同时保持非目标图形和指示关系不变。

| 项 | 内容 |
|---|---|
| 输入 | `/input/case.json`、`/input/task.md`、原图、目标标签位置或对象说明、准确替换文字或中英对照表、字体要求 |
| 成品 | 要求语言版本的更新图片、`label_check.json` 标签核对结果、`/app/output/result.json` |
| 不做什么 | 不自行翻译学术语、不删除科学限定语、不改数字/单位/符号、不重画图形、不额外生成未要求的语言版本 |

## 2 适用条件

| 适合 | 不适合 |
|---|---|
| 给定准确替换文字或已确认的中英对照表，需要修正错字、遗漏符号、单位写法 | 没有给定正确文字，需要自行翻译或决定科学术语 |
| 短标签换长标签、单语转双语，需要重新换行/字号/位置 | 需要重绘整张图、改数据或改变图形结构 |
| 有原图和标签位置/对象说明，能定位待改文字区域 | 只有低分辨率位图且完全无法定位文字，又没有视觉或 OCR 工具 |
| 要求只输出中文、只输出英文或中英双语之一 | 要求生成图表之外的新科学内容或新结论 |

## 3 调用

平台形态：在容器里从 `/skills/weekly-skill` 读本 Skill，输入在 `/input`，中间文件写 `/app/work`，成品写 `/app/output`。

```powershell
python -B /skills/weekly-skill/scripts/inspect_case.py --input /input --out /app/work/case_summary.json
python -B /skills/weekly-skill/scripts/plan_validate.py --plan /app/work/plan.json --case-root /input --report /app/work/plan_validation.json
python -B /skills/weekly-skill/scripts/layout.py --plan /app/work/plan.json --case-root /input --out /app/work/layout.json
python -B /skills/weekly-skill/scripts/compose_image.py --plan /app/work/plan.json --layout /app/work/layout.json --case-root /input --out /app/output --work /app/work --inpaint-image /app/work/image_model_inpaint.png
python -B /skills/weekly-skill/scripts/check_outputs.py --plan /app/work/plan.json --layout /app/work/layout.json --case-root /input --out /app/output --work /app/work --case /input/case.json
python -B /skills/weekly-skill/scripts/assemble_result.py --plan /app/work/plan.json --layout /app/work/layout.json --case /input/case.json --case-root /input --out /app/output --work /app/work
python -B /skills/weekly-skill/scripts/check_outputs.py --plan /app/work/plan.json --layout /app/work/layout.json --case-root /input --out /app/output --work /app/work --case /input/case.json
python -B /skills/weekly-skill/scripts/skill_selfcheck.py --root .
```

本地形态：把 `/input`、`/app/work`、`/app/output` 换成实际目录，把 `/skills/weekly-skill` 换成包根目录。没有图像编辑工具时去掉 `--inpaint-image`；脚本位置相对包根。`scripts/common.py` 与 `scripts/textrules.py` 是各脚本共用的模块，不单独运行。

开始前按需读六份规则：`rules/text_accuracy.md`（文字、数字、符号）、`rules/language_versions.md`（语言版本与中英对照）、`rules/typography_layout.md`（换行、字号、位置、间距）、`rules/graphics_preservation.md`（非目标图形与关系）、`rules/image_model.md`（何时调用生图/图像编辑模型）、`rules/contract_and_result.md`（`output_contract`、`label_check.json`、`result.json`）。`templates/` 里的 `plan_raster.example.json`、`plan_svg.example.json`、`contract_map.example.json`、`label_check.example.json`、`image_model_log.example.json` 只是形状示例，字段值必须换成当前案例的真实值。

## 4 流程

| 步 | 谁做 | 做什么 | 产物 |
|---|---|---|---|
| 1 | 执行模型 | 整篇读 `/input/case.json` 和 `/input/task.md`，若存在 `environment/resources.yaml` 一并读取资源清单；**不用摘要代替原文**；跑 `inspect_case.py` 列出文件、图片候选、语言字段、标签字段、字体与契约字段 | `work/case_summary.json` |
| 2 | 执行模型 | 从案例里找语言要求字段，写 `language_source_ref` 与规范化 `target_language`；从每个标签的给定内容抄出 `given_texts`、`source_ref`（`case.json:/...` 或 `task.md:<行号>`）和 `lines` | `work/plan.json` 的语言与标签文字 |
| 3 | 执行模型 | 为每个标签定 `bbox`、字号/字体、对齐、旋转；列出不允许覆盖的 `protected_regions`；双语按对照表顺序排列，单语不生成另一语言 | `work/plan.json` 完整 |
| 4 | 脚本 + 执行模型 | 跑 `plan_validate.py`，修掉来源、文字增删、语言版本、bbox 越界等错误 | `work/plan_validation.json` |
| 5 | 生图模型（若可用） | 按 `rules/image_model.md` 调用图像编辑模型，只在标签 `bbox` 内擦除旧文字并补背景；记录真实调用；没有工具就写 `used: false` | `work/image_model_inpaint.png`（可选）、`work/image_model_log.json` |
| 6 | 脚本 + 执行模型 | 跑 `layout.py`，检查 `text_does_not_fit`、`label_overlap`、`label_overlaps_protected`；改 bbox、换行或字号后重跑 | `work/layout.json` |
| 7 | 脚本 | 跑 `compose_image.py`：只在标签 `bbox` 内改像素或用 `<text>` 节点，文字按 `layout.json` 用真实字体绘制 | `/app/output/<output_image>`、`work/render_report.json` |
| 8 | 执行模型 | 按案例 `output_contract` 写 `work/contract_map.json`，每个字段原样映射到产物或值 | `work/contract_map.json` |
| 9 | 脚本 + 执行模型 | 跑 `check_outputs.py`：文字来源、字形覆盖、语言、排版、非目标像素、契约映射、`label_check.json`；报错就修，不把检查器改成放行 | `work/output_checks.json`、`/app/output/label_check.json` |
| 10 | 脚本 | 跑 `assemble_result.py`，再跑最后一次 `check_outputs.py`；状态由检查结果决定，模型不能把失败写成 `success` | `/app/output/result.json` |

判断归执行模型：给定文字是哪一段、语言版本是什么、标签能否移动、哪些区域不能覆盖、图像模型输出是否可用。脚本只做定位、排版、擦除背景、绘制、计数、比对和合并，不替模型判断科学含义。

## 5 判定口径

题面评分维度与机制对应：

| 题面评分轴 | 机制 | 落点 | 先查谁 |
|---|---|---|---|
| 文字、数字和符号是否准确 | `given_texts` 逐字来自 `case.json`；`labels` 只由它们组成；字体逐字符检查 cmap 字形 | `plan_validate.py`、`check_outputs.py`、`label_check.json` | 每条标签都能回到 `source_ref` |
| 语言版本是否符合要求 | `language_source_ref` 规范化后与 `target_language` 比对；双语要求两种语言都出现；单语不得错用另一语言 | `plan_validate.py` 的 `language_version_mismatch`、`wrong_language_version`、`bilingual_incomplete` | 只生成案例要求的版本 |
| 文字排版是否清楚易读 | 换行、字号下限、行距、对齐、`label_overlap`、`label_overlaps_protected`、`text_does_not_fit` | `layout.py`、`layout.json` | 无重叠、无遮挡、不越界 |
| 不该改的图形和关系是否保持原样 | 栅格只改 `bbox` 内像素；SVG 只改点名的 `<text>`；其余像素/元素比对 | `compose_image.py`、`check_outputs.py` 的 `non_target_changed` | `bbox` 外差异为 0 |

自定判据（不是题面给的数字）：

| 判据 | 通过条件 | 不通过时 |
|---|---|---|
| 文字来源 | 每个 `given_texts` 能在 `source_ref` 指向的节点里找到，且能从 `lines` 重建 | 改来源或文字，不猜 |
| 无增删字符 | `lines` 去掉 `given_texts` 后只剩空白或分隔符 | 回到给定原文 |
| 字形覆盖 | 渲染字体对每个非空白字符都有字形 | 换字体或写 `gaps` |
| 字号下限 | 最终字号不低于 `min_size` | 换行或扩空白，否则 `partial` |
| 非目标不变 | `bbox` 外 0 个像素变化（有损输出按格式容差）；SVG 非目标元素无变化 | 拒绝该输出或回退 |

## 6 输出契约

`/app/output/result.json`：

| 字段 | 内容 |
|---|---|
| `case_id` | 与 `/input/case.json` 一致 |
| 每个 `output_contract` 字段 | 字段名原样放在顶层，值可以是路径、路径列表或内联对象 |
| `status` | `success`、`partial`、`blocked`、`undetermined` 或 `refused` |
| `deliverables` | 产物路径、角色、是否存在 |
| `gaps` | 缺什么、为什么缺、影响哪一项 |
| `limits` | 字体回退、未调用生图、位图读取等限制 |
| `label_check_path` | 标签核对结果文件路径（若 `output_contract` 也有名为 `label_check` 的字段，两者互不冲突） |
| `output_contract` | 每个契约字段的映射状态 |
| `checks` | 标签数、通过数、契约字段数与映射数 |
| `evidence` | `unit` 与逐标签 `items`（`source_ref`、`given_texts`、`rendered_lines`、`bbox`） |
| `evidence_unit` | `source_ref = case.json:<json_pointer> | task.md:<line> | <input_path>+bbox` |
| `source_refs` | 本次实际用到的来源位置 |
| `meta` | 计划、布局、案例、工作目录与生成时间 |

`/app/output/label_check.json` 的结构见 `templates/label_check.example.json` 与 `rules/text_accuracy.md` 第 4 节。运行时要交的三件是：实际更新文字后的图片、标签核对结果与 `result.json`。

## 7 限制

- 本 Skill 不翻译术语、不决定科学内容；给定文字就是唯一依据。
- 位图定位依赖案例提供的 `bbox` 或执行模型的视觉能力；没有视觉或 OCR 工具时，文字区域定位可能不准，写进 `gaps`。
- 字体：优先用案例指定字体；环境缺少时按 `layout.py` 的 `font_fallback` 回退并在 `limits` 写明；缺字形时报 `glyph_missing`。
- 矩形擦除可能覆盖 `bbox` 内原本的箭头或背景纹理；把 `bbox` 收紧，或使用图像编辑输出作为 `--inpaint-image`。
- SVG 路径只处理点名的 `<text>` 元素；旋转与复杂 `<tspan>` 结构可能不如栅格路径可靠，必要时改用栅格图。
- 图像模型只在工具可用时调用；没有工具时 `image_model_log.json` 写 `used: false`，本地不声称调用过。
- 案例的 `output_contract` 以运行时 `case.json` 为准；本 Skill 不预设固定字段名或固定案例数量。
- 提交可复用的 Skill：入口为包根 `SKILL.md`，含 `name` 与 `description` frontmatter；实际依赖的脚本、规则与模板一并放入包中。
- `SUBMISSION.md 提交说明（必交）`：放在包根，按“好任务、好作品、好效果”三块撰写。
- `GitHub 公开作品链接（5 分）`：包根 `GITHUB_URL.txt` 第一行放可公开访问的链接；未取得真实链接时不得编造，本项按缺交处理。
- `文件类型`：只收文本类文件（`.md`、`.json`、`.py`、`.txt` 等）；不放 PDF、DOCX、PNG 等二进制。
- 凭证：包内任何文件都不得写入账号、密码、令牌或 API Key。
- 体积：最多 50 个 UTF-8 文本文件，单文件不超过 500 KB，总计不超过 2 MB，不含符号链接与字节码。

## 8 异常处理

| 情况 | 行为 | 状态 |
|---|---|---|
| 找不到 `case.json` 或 `task.md` | 停止，列出缺少的路径 | `blocked` |
| 语言字段缺失或无法识别 | 不猜，写 `gaps` | `partial` 或 `blocked` |
| `case.json` 有 `output_contract` 但字段没映射 | 补 `contract_map.json`；补不了写 `gaps` | `partial` |
| 找不到某标签的给定文字 | 不翻译、不补写；写 `gaps`，其余标签继续 | `partial` |
| 双语案例缺某一语言对照 | 不自行补译；写 `gaps` | `partial` |
| 字体缺字形 | 换支持该码点的字体；仍缺则写 `gaps` | `partial` |
| 文字放不进 `bbox` | 按扩空白→换行→缩字号→平移的顺序处理；仍放不下写 `gaps` | `partial` |
| 标签互相重叠或覆盖关键图形 | 调位置/扩空白；仍重叠写 `gaps`，不遮挡 | `partial` |
| 图像编辑模型输出改了非目标区域 | 拒绝该输出，回退脚本填充与绘制，记录 `rejected` | 按实际完成度 |
| 检查器报错但图已交 | 不得写 `success`；在 `gaps` 与 `limits` 说明 | `partial` |
| 要求超出题面边界（自行翻译、生成未要求语言） | 不执行，写明原因 | `refused` |

## 9 自查与预算

本题参考预算：64 次模型请求、900 秒、单次响应含推理不超过 16384 tokens。脚本检查与绘制不占模型请求；生图/图像编辑调用占请求数。

交付前逐条跑：

```powershell
python -B scripts/inspect_case.py --input /input --out /app/work/case_summary.json
python -B scripts/plan_validate.py --plan /app/work/plan.json --case-root /input
python -B scripts/layout.py --plan /app/work/plan.json --case-root /input --out /app/work/layout.json
python -B scripts/compose_image.py --plan /app/work/plan.json --layout /app/work/layout.json --case-root /input --out /app/output --work /app/work
python -B scripts/check_outputs.py --plan /app/work/plan.json --layout /app/work/layout.json --case-root /input --out /app/output --work /app/work --case /input/case.json
python -B scripts/assemble_result.py --plan /app/work/plan.json --layout /app/work/layout.json --case /input/case.json --case-root /input --out /app/output --work /app/work
python -B scripts/check_outputs.py --plan /app/work/plan.json --layout /app/work/layout.json --case-root /input --out /app/output --work /app/work --case /input/case.json
python -B scripts/skill_selfcheck.py --root .
```

逐条核对：

1. `plan_validate.py` 退出码 0；`given_texts` 与 `source_ref` 逐条对得上。
2. `layout.py` 退出码 0；无 `text_does_not_fit`、`label_overlap`、`label_overlaps_protected`。
3. `check_outputs.py` 输出 `OK`，错误数 0；若有错误，`result.json` 的 `status` 不是 `success`。
4. `result.json` 的 `case_id` 与 `case.json` 一致；`output_contract` 的每个字段都在顶层。
5. 更新图片存在且是要求的语言版本；`label_check.json` 每条标签都有记录。
6. 栅格图 `bbox` 外 0 个像素变化；SVG 非目标元素无变化。
7. `image_model_log.json` 只有真实调用；没有调用时 `used` 为 false。
8. 包内没有账号、密码、令牌或 API Key，没有二进制、字节码或符号链接。


## 最后一次修改后复核成品

只把横轴的 Time (s) 改为时间（秒）。先锁定原标签与边框，保留图例中同名词。放大查看中文缺字、括号和刻度间距，再把非目标元素与源图叠合。若译文挤入绘图区，先调整换行和锚点，禁止覆盖数据。

这是复核示例，按当前任务选用。交付文件时，按 RECHECK.md 从任务书独立列出预期，重读最终目录。发现差异就定位到生成步骤修正并复查。保留未解决项，不用脚本代替内容判断。仅要求返回代码或指定格式时保持原输出形式。
