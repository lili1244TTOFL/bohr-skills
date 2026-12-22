# 科研图的文字修正与中英双语排版

## 好任务

面向科研插图里的标签文字修正与语言版式：按 `case.json` 给定的准确替换文字或已确认的中英对照表，修正错拼、遗漏符号和单位写法，并把短标签换成更长的文字或做成中英双语，安排好换行、字号、位置与间距，同时不改动非目标图形和指示关系。

典型输入是 `/input/case.json`、`task.md`、原图、目标标签的位置或对象说明、准确替换文字或中英对照表，以及字体要求。期望产出是案例要求语言版本（仅中文、仅英文或中英双语之一）的更新图片、标签核对结果 `label_check.json`，以及满足 `output_contract` 的 `result.json`。

明确不处理的情况：没有给定正确文字、需要自行决定术语翻译的任务；需要重绘整张图、改数据或改变图形结构的任务；以及要求生成图表之外新科学内容或新结论的任务。

这个任务值得做，因为科研图里的改字同时牵动两件事：文字必须逐字符准确（尤其是数字、单位、上下标和中英文对照），图形又不能因为重排而走样。把核对、换行、字号和保留规则固定成可复用步骤，换图或换语言版本时不必每次重新调。

## 好作品

入口是包根 `SKILL.md`，其余文件按职责分工：

| 文件 | 分工 |
|---|---|
| `SKILL.md` | 触发条件、九节骨架、调用顺序、判定口径、输出契约与异常处理 |
| `rules/text_accuracy.md` | 给定文字的唯一依据、科学符号核对表、字形回退、标签核对字段 |
| `rules/language_versions.md` | 语言版本规范化、中英对照顺序、不得自行翻译的边界 |
| `rules/typography_layout.md` | 换行、字号下限、行距、位置、避让顺序与保护区域 |
| `rules/graphics_preservation.md` | 非目标像素/元素的保留、擦除方式、图像模型输出验收 |
| `rules/image_model.md` | 何时调用生图/图像编辑模型、提示词、验收、回退与日志 |
| `rules/contract_and_result.md` | `output_contract` 映射、`label_check.json`、`result.json` 字段与状态 |
| `scripts/common.py` | JSON 读写、语言规范化、JSON 指针、字体 cmap 字形覆盖检查 |
| `scripts/textrules.py` | 文字来源与语言版本的确定性校验，供校验脚本共用 |
| `scripts/inspect_case.py` | 盘点 case 的文件、语言字段、标签字段、字体与契约字段，不做语义判断 |
| `scripts/plan_validate.py` | 校验计划的 `given_texts`、`source_ref`、语言版本、bbox 与字体 |
| `scripts/layout.py` | 换行、字号、对齐与重叠检测，输出 `layout.json` |
| `scripts/compose_image.py` | 栅格只改标签框内像素；SVG 只改点名 `<text>`；按布局用真实字体绘制 |
| `scripts/check_outputs.py` | 文字来源、字形缺失、排版、非目标像素/元素、契约映射与 `label_check.json` |
| `scripts/assemble_result.py` | 按契约字段与真实检查结果组装 `result.json`，检查失败时降级状态 |
| `scripts/skill_selfcheck.py` | 包级文件数、大小、扩展名、UTF-8、符号链接、字节码与凭证检查 |
| `templates/` | 栅格/SVG 计划、契约映射、标签核对、图像模型日志的形状示例 |

主要步骤：读完整题面和 `case.json`；从案例里找语言要求字段，逐标签抄出给定原文与来源指针；为标签定 `bbox`、字体、对齐和保护区；跑 `plan_validate.py`；按需调用图像编辑模型或记录未调用；跑 `layout.py` 排队换行、字号与重叠；跑 `compose_image.py` 出图；写 `contract_map.json`；跑 `check_outputs.py`；最后 `assemble_result.py` 并再跑一次检查。

设计上的取舍：

- 文字不交给图像模型生成：模型只用于在 `bbox` 内擦除旧文字并补背景，文字始终由脚本按 `given_texts` 用真实字体绘制；字形缺失会被 cmap 检查报出。
- 非目标保留做成可验证的硬约束：栅格比较 `bbox` 外像素，SVG 比较非目标元素；不满足就报 `non_target_changed`。
- 契约字段从运行时 `case.json` 的 `output_contract` 读取并原样写在 `result.json` 顶层；字段与内部信息键同名时契约字段优先，内部信息移到 `internal_*`。
- 检查失败会改变状态：`assemble_result.py` 从 `output_checks.json` 推导，模型不能把失败写成 `success`。
- 包内只放文本文件（`.md`、`.json`、`.py`），不放测试图、PDF 或字节码。

## 好效果

本机验证使用的是自备样例（`sample-g04-raster-01`、`sample-g04-bilingual-01`、`sample-g04-svg-01`，以及由栅格样例派生的自动换行样例 `wrap`），**不是平台公开数据集的结果**。平台数据集未取得，详见下方限制。

| 验证 | 实际结果 |
|---|---|
| 英文栅格样例 | 3 个标签改写；L2 按计划分成两行并居中；`plan_validate`、`layout`、`compose_image`、`check_outputs` 全过（0 错误 0 警告）；`result.json` 为 `success`，2/2 契约字段已映射 |
| 自动换行样例 | L2 用单行文本、18 px、160 px 宽框：`layout.py` 自动换成 `Concentration` / `(mg/L)` 两行；检查全过，`result.json` 为 `success` |
| 中英双语样例 | 2 个标签中英两行，中文在上英文在下；字段名用中文契约（`更新后的图片`、`标签核对结果`）也能映射；检查全过，`result.json` 为 `success` |
| SVG 样例 | 只替换点名的 `<text id="label-1">`，非目标 `<text>` 与矩形元素不变；检查全过，`result.json` 为 `success` |
| 语言版本不符 | 案例要求英文、计划写中文：`plan_validate.py` 报 `language_version_mismatch`，退出 1 |
| 删单位 / 改单位 | 删掉 `(°C)` 或把 `°C` 改成 `K`：报 `given_missing_from_lines`，退出 1 |
| 双语缺中文 | 双语案例只给英文：报 `bilingual_incomplete`，退出 1 |
| 字体缺字形 | Arial 排 `₂`（U+2082）：`check_outputs.py` 报 `glyph_missing`，退出 1 |
| 缺契约字段 | 从 `contract_map.json` 删一个字段：`check_outputs.py` 报 `contract_field_unmapped`，`assemble_result.py` 把状态降为 `partial` |
| 改到非目标像素 | 在标签框外的图片角落注入 1 个红色像素：报 `non_target_changed`（1 个像素），状态降为 `partial`；重新渲染后恢复 `success` |
| 文字放不下 | 把标签框缩到 20×10：`layout.py` 报 `text_does_not_fit`，退出 1 |
| 标签重叠 | 让两个标签框相交：`layout.py` 报 `label_overlap`，退出 1 |
| 运行时契约审计 | `audit_output.py` 在三个自备样例上 A00、A02–A10 全过，FAIL=0 |
| 结构检查 | `skill_selfcheck.py` 0 错误；`brief_check.py` B00–B07 全过 |

仍会失败或有限制的情况：

- 官方公开数据集没有取得：wenyon 需要 Bohrium 的 vouch 登录，当前环境未登录；Playground 侧的题目接口只列出资源名，没有可用的下载地址。因此没有在 `case-G04R01-input` 至 `case-G04R04-input` 上运行，也没有平台分数。上面的结果只说明自备样例上的行为。
- 本次本地验证没有实际调用生图或图像编辑模型；只验证了调用规则、提示词模板、日志格式与回退路径，`image_model_log.json` 记为 `used: false`。
- 矩形擦除（`erase.mode = "fill"`）可能替换 `bbox` 内原本的箭头或背景纹理；需要把 `bbox` 收紧，或提供图像编辑模型输出的 `--inpaint-image`。
- 位图文字区域依赖案例给出的 `bbox` 或执行模型的视觉能力；没有视觉或 OCR 工具时定位可能不准。
- SVG 路径只处理点名的 `<text>` 元素；复杂 `<tspan>` 结构与旋转的支持有限。

公开作品目录见 [GITHUB_URL.txt](GITHUB_URL.txt)。
