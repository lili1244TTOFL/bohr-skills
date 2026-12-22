---
name: series-figure-style-kit
description: 适用于科研系列图的素材复用与风格统一任务：读取 case.json、task.md、输入图稿和素材，输出统一风格的 SVG/PNG 系列图、可复用样式配置、素材对应关系和 result.json；不创造无来源的科学内容。
---

# 系列图的素材与风格统一

## 1 用途

本 Skill 把一组已有或待增补的科研图稿，统一到一套可复用的素材、配色、字体、线宽和图标规则下，并交付能继续复用的 `style.json` 与 `asset_map.json`。

| 项 | 内容 |
|---|---|
| 输入 | `/input/case.json`、`/input/task.md`、案例图稿、对象说明、可用素材、参考图或样式要求 |
| 成品 | 每张图的 SVG（可编辑）和案例要求的 PNG 预览、`style.json`、`asset_map.json`、`result.json` |
| 不做什么 | 不创造案例没有给出的科学事实，不改文字、数字、单位、对象身份和数量；不把预览图当源文件；不代替平台输出契约 |

## 2 适用条件

| 适合 | 不适合 |
|---|---|
| 同一论文或研究汇报中的系列图，需要统一对象画法、图标、配色、字体、线宽 | 单张图的自由创作，或没有输入图稿、素材和样式要求的空任务 |
| 新增或替换一张图，并要求继续沿用已确认的素材和样式规则 | 要求从零生成完全新的科学内容、数据或结论 |
| 输入是 SVG、PNG、JPG、参考图和对象说明的混合材料 | 需要复杂三维渲染、动画或交互，而案例没有给出这类要求 |
| 平台提供生图或图像编辑工具，可选用于资产或风格参考 | 没有可编辑源图、没有可用资产、也没有生图工具，却要求精确保留原图文字和结构 |

## 3 调用

平台形态：在容器里从 `/skills/weekly-skill` 读本 Skill，输入在 `/input`，中间文件写 `/app/work`，成品写 `/app/output`。

```powershell
python -B /skills/weekly-skill/scripts/inspect_case.py --input /input --out /app/work/case_summary.json
python -B /skills/weekly-skill/scripts/validate_plan.py --plan /app/work/plan.json --case-root /input
python -B /skills/weekly-skill/scripts/render.py --plan /app/work/plan.json --case-root /input --style /app/work/style.json --asset-map /app/work/asset_map.json --out /app/output --work /app/work
python -B /skills/weekly-skill/scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
python -B /skills/weekly-skill/scripts/assemble_result.py --case /input/case.json --case-root /input --plan /app/work/plan.json --style /app/work/style.json --asset-map /app/work/asset_map.json --work /app/work --out /app/output
python -B /skills/weekly-skill/scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
```

本地形态：把 `/input`、`/app/work`、`/app/output` 换成实际目录，把 `/skills/weekly-skill` 换成包根目录。`scripts/normalize_svg.py` 和 `scripts/compose_svg.py` 可单独跑单张图，调试时用。

开始前先读四份规则：`rules/content_preservation.md`（保什么）、`rules/contract_and_assets.md`（字段和文件怎么写）、`rules/style_system.md`（样式角色和元素写法）、`rules/image_model.md`（何时调用生图、怎么验收）。`templates/` 里的文件是形状示例，不是固定答案；路径、文字、数量和样式必须改成当前 case 的真实值。

## 4 流程

| 步 | 谁做 | 做什么 | 产物 |
|---|---|---|---|
| 1 | 执行模型 | 整篇读 `/input/case.json` 和 `/input/task.md`；跑 `inspect_case.py` 列出文件、图稿文字、颜色、字体和契约字段 | `work/case_summary.json`、`work/case_full.json` |
| 2 | 执行模型 | 为每张图写 `content_manifest`：必须保留的文字、数量、方向、来源；为每个对象写 `asset_map`：用哪个资产、几张图各用几个 | `work/plan.json` 的内容清单、`work/asset_map.json` |
| 3 | 执行模型 | 从案例样式、参考图共识或模板默认值填 `style.json`；每组值写出来源 | `work/style.json` |
| 4 | 执行模型 | 为每张图选 `normalize` 或 `compose`，写 `plan.json`；已有可编辑 SVG 时优先 `normalize` | `work/plan.json` |
| 5 | 执行模型 | 跑 `validate_plan.py`；修掉缺字段、缺资产、重复输出和计数选择器问题 | `work/plan_validation.json` |
| 6 | 执行模型 + 生图模型（若有） | 平台提供生图或图像编辑工具时，至少对风格参考或一个需要重绘的资产调用一次，并按 `rules/image_model.md` 填写输入、提示词、输出和验收结果；没有工具或验收失败时，退回提供资产和矢量渲染并记录原因 | `work/generated/`、`work/image_model_log.json` |
| 7 | 脚本 | 跑 `render.py`，生成 SVG 和 PNG，复制 `style.json`、`asset_map.json` | `/app/output`、`work/render_report.json` |
| 8 | 脚本 + 执行模型 | 跑 `check_outputs.py`；报错时改 plan、样式、资产或图，不把检查器改成放行 | `work/output_checks.json` |
| 9 | 执行模型 | 按 case 的真实字段写 `work/contract_fields.json` 和 `work/contract_map.json`；每个字段写值、产物路径、状态、说明 | `work/contract_fields.json`、`work/contract_map.json` |
| 10 | 脚本 | 跑 `assemble_result.py`，再跑最后一次 `check_outputs.py`；检查报错时不得写 `success` | `/app/output/result.json`、`work/result_build_report.json` |

判断归执行模型：对象与资产的对应、哪些文字必须保留、哪些样式取自案例、生图结果是否可用。脚本只做检查、渲染、计数和合并，不替模型判断科学含义。

## 5 判定口径

下表是本 Skill 的检查口径；字号 0.5、线宽 0.05 的容差是本地自定阈值，不是题面给的数字。

| 判据 | 通过条件 | 不通过时 |
|---|---|---|
| 案例契约 | `case_id` 正确；`output_contract` 的每个字段都在 `result.json` 顶层，字段名原样，产物路径存在 | 补映射；补不了写 `gaps`，状态 `partial` 或 `blocked` |
| 文字保留 | `content_manifest.required_texts` 每项都能在输出 SVG 找到 | 修图；仍缺则 `gaps`，状态不得 `success` |
| 数量保留 | `required_counts` 的 `expected` 与输出 SVG 中 `selector` 数到的数量相等 | 修图或修资产映射；不得改预期数凑通过 |
| 资产用对 | `asset_map.assets[].used_in` 的每张图计数与输出 SVG 的 `data-asset-id` 次数相等 | 修资产或图；缺失资产写 `gaps` |
| 配色统一 | 输出颜色都在 `style.palette` 内，或在 `style.allowed_extra_colors` 内 | 改 `color_map`、样式类或资产换色 |
| 字体统一 | 输出 `font-family` 在 `typography.family` 与 `fallbacks` 内，或属于 `preserve_font_families` | 改 `font_family_map` 或样式类 |
| 字号统一 | 输出字号落在 `typography.sizes` 的值内（误差不超过 0.5） | 改 `font_size_map` 或样式类 |
| 线宽统一 | 输出线宽落在 `stroke.widths` 的值内（误差不超过 0.05），默认 1 也允许 | 改 `stroke_width_map` 或样式类 |
| 文件可用 | SVG 可解析；案例要求的 PNG 存在且非空 | 修文件；PNG 转换失败时换可用转换器或内置渲染器 |
| 来源清楚 | 每项保留内容有 `source_ref`；生图日志只记真实调用；没有调用就写 `used: false` | 补记录；补不了标进 `gaps` |

评分轴与机制的对应：

| 题面评分轴 | 机制 | 落点 |
|---|---|---|
| 指定对象和素材是否用对 | 资产表、语义对应、每图计数 | `asset_map.json`、`data-asset-id`、`check_outputs.py` |
| 系列图的画法、配色和字体是否统一 | 样式表、样式类、normalize 映射、统一渲染器 | `style.json`、`plan.json` |
| 需要保留的内容是否完整准确 | 内容清单、原文来源、文字与计数检查、normalize 丢失文字检查 | `plan.json`、`output_checks.json` |
| 图稿和配置是否符合交付要求 | 案例契约映射、SVG/PNG 产物、`result.json` | `contract_map.json`、`result.json` |

## 6 输出契约

`/app/output/result.json`：

| 字段 | 内容 |
|---|---|
| `case_id` | 与 `/input/case.json` 一致 |
| 每个 `output_contract` 字段 | 字段名原样放在顶层；值可以是路径、路径列表或内联对象 |
| `status` | `success`、`partial`、`blocked`、`undetermined` 或 `refused` |
| `deliverables` | 产物路径、角色、是否存在 |
| `gaps` | 缺什么、为什么缺、影响哪一项 |
| `limits` | 预览、字体、位图读取、生图工具等限制 |
| `evidence_unit` | `source_ref = <input_path>#<element_id> \| <input_path>:<json_pointer> \| <input_path>+bbox` |
| `source_refs` | 本次实际用到的来源位置 |
| `checks` | 检查是否通过、错误数、警告数 |
| `output_contract` | 每个契约字段的状态、产物和说明 |
| `meta` | case、plan、样式、资产表、报告等路径 |

`/app/output/style.json` 是系列图的样式配置；`/app/output/asset_map.json` 是素材对应关系。两者都保留 `case_id`、来源和使用规则，供新增或替换图稿直接复用。

## 7 限制

提交可复用的 Skill 包时，运行时流程之外还有以下包级要求：

| 要求 | 落点 |
|---|---|
| 提交可复用的 Skill | 包根 `SKILL.md`，含 `name` 和 `description` |
| SUBMISSION.md 提交说明（必交） | 包根 `SUBMISSION.md`，按好任务、好作品、好效果三块写 |
| 文件类型 | 包内只放文本类文件，当前使用 `.md`、`.json`、`.py`、`.txt`；不放二进制、字节码和符号链接 |
| 凭证 | 不写账号、密码、令牌或 API Key |
| GitHub 公开作品链接（5 分） | 包根 `GITHUB_URL.txt` 第一行；未取得链接时不得编造 |

- 本 Skill 不创造案例没有给出的科学内容、数据或结论；读不清的位图文字、缺失的资产、互相矛盾的要求写进 `gaps`。
- 本 Skill 不安装外部依赖。PNG 预览按 `cairosvg`、`svglib+reportlab`、`rsvg-convert`、`Inkscape`、`resvg`、ImageMagick 的顺序尝试，最后用内置 SVG 光栅器；复杂滤镜、裁剪路径、遮罩和部分 SVG 特性在内置光栅器中可能不完整。
- 位图读取依赖执行模型的视觉能力或环境里的 OCR 工具；没有可用工具时，位图文字只能人工核对或标 `partial`。
- 生图模型只在工具可用时调用；没有工具时使用提供资产和矢量渲染，并在日志中写 `used: false`，不声称调用过。
- 案例指定的字体在运行环境没有安装时，SVG 保留指定字体族名；PNG 预览用可用字体回退，已知回退写进 `plan.limits`，由 `assemble_result.py` 并入 `result.json.limits`。
- 案例的 `output_contract` 以运行时 `case.json` 为准；本 Skill 不预设固定字段名、固定案例数量或固定文件格式。

## 8 异常处理

| 情况 | 行为 | 状态 |
|---|---|---|
| 找不到 `case.json` 或 `task.md` | 停止；列出缺少的路径 | `blocked` |
| `task.md` 或 `case.json` 为空、互相对不上 | 记录矛盾点；不猜要求 | `blocked` 或 `undetermined` |
| 找不到 `output_contract` | 运行 `inspect_case.py` 查字段；仍找不到时写 `gaps` | `partial` |
| 输入 SVG 解析失败 | 记录文件和错误；不要把坏 SVG 当成品 | `partial` 或 `blocked` |
| 资产路径不存在 | 不找近似对象顶替；写 `gaps`，继续能完成的图 | `partial` |
| 生图模型不可用 | 写 `image_model_log.json` 的 `used: false`；用提供资产和矢量渲染 | 按实际完成度 |
| PNG 转换器不可用 | 内置光栅器失败时保留 SVG；案例要求 PNG 时写 `gaps` | `partial` |
| 必需文字或数量对不上 | 修图后重跑；仍对不上写 `gaps` | `partial` |
| 检查器报错但图已交 | 不得写 `success`；在 `gaps` 和 `limits` 中说明 | `partial` |

## 9 自查与预算

本题参考预算：64 次模型请求、900 秒、单次响应含推理不超过 16384 tokens。脚本检查与渲染不占模型请求；生图调用占请求数。

交付前逐条跑：

```powershell
python -B scripts/inspect_case.py --input /input --out /app/work/case_summary.json
python -B scripts/validate_plan.py --plan /app/work/plan.json --case-root /input
python -B scripts/render.py --plan /app/work/plan.json --case-root /input --style /app/work/style.json --asset-map /app/work/asset_map.json --out /app/output --work /app/work
python -B scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
python -B scripts/assemble_result.py --case /input/case.json --case-root /input --plan /app/work/plan.json --style /app/work/style.json --asset-map /app/work/asset_map.json --work /app/work --out /app/output
python -B scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
python -B scripts/skill_selfcheck.py --root .
```

逐条核：

1. `check_outputs.py` 输出 `OK`，错误数为 0；若有错误，`result.json` 的 `status` 不是 `success`。
2. `result.json` 的 `case_id` 与 case.json 一致，`output_contract` 的字段一个不少。
3. 每张图的 SVG 存在且可解析；案例要求 PNG 时 PNG 存在且非空。
4. `asset_map.json` 里每张图的 `used_in` 计数与 SVG 的 `data-asset-id` 次数一致。
5. `style.json` 的颜色、字体、字号、线宽覆盖输出里用到的所有值。
6. `image_model_log.json` 只有真实调用；没有调用时 `used` 为 false。
7. 没有账号、密码、令牌或 API Key 写进任何产物。


## 最后一次修改后复核成品

同一材料在 A 图用蓝色、B 图用红色时，先依据图例确认两图颜色是否表达相同含义。锁定语义色后统一字体和线宽。把新图与原图按相同倍率并排，逐一指认共用素材，检查导出的 PNG 是否丢失 SVG 中的箭头和图例。

这是复核示例，按当前任务选用。交付文件时，按 RECHECK.md 从任务书独立列出预期，重读最终目录。发现差异就定位到生成步骤修正并复查。保留未解决项，不用脚本代替内容判断。仅要求返回代码或指定格式时保持原输出形式。
