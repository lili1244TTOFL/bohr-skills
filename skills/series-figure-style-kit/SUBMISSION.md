# 系列图的素材与风格统一

## 好任务

面向论文或研究汇报中的系列科研插图：同一批对象在已有图稿、替换图稿和新增图稿里保持同一套素材、图标、配色、字体、线宽和版式。典型输入是 `/input/case.json`、`task.md`、若干 SVG/PNG 图稿、对象说明、可用素材、参考图或样式要求；期望产出是统一后的 SVG/PNG 图稿、可复用的 `style.json`、`asset_map.json`，以及满足运行时 `output_contract` 的 `result.json`。

不处理的情况：不创造案例没有给出的科学事实、数据或结论；不把位图里读不清的文字猜成确定内容；不保证没有可编辑源图、没有可用资产、也没有生图工具时还能精确保留原图文字和结构；不承担平台输出契约之外的自定义协议。

这个任务值得做，因为系列图的漂移通常发生在重复劳动里：同一对象在不同图里被重画成不同颜色或图标，新增一张图又要重新对齐。把素材、样式和核对规则固定下来，后续替换或新增图稿可以直接复用，不必每次从头调。

## 好作品

入口是包根 `SKILL.md`，其余文件按职责分工：

| 文件 | 分工 |
|---|---|
| `SKILL.md` | 触发条件、九节骨架、调用顺序、判定口径、输出契约和异常处理 |
| `rules/content_preservation.md` | 内容清单、来源单位、文字与数量保留、失败处理 |
| `rules/style_system.md` | 调色板、字体、字号、线宽、样式类、normalize/compose 的写法 |
| `rules/image_model.md` | 何时调用生图或图像编辑模型、提示词、验收、拒收和日志 |
| `rules/contract_and_assets.md` | `output_contract`、`asset_map.json`、`contract_map.json`、`result.json` 的组装 |
| `scripts/inspect_case.py` | 盘点 case、文件、图稿文字、颜色、字体和契约字段，不做语义判断 |
| `scripts/validate_plan.py` | 检查 plan、样式表、资产表和契约字段的结构与引用 |
| `scripts/normalize_svg.py` | 在已有 SVG 上套样式、嵌入资产、替换对象，不改文字和几何 |
| `scripts/compose_svg.py` | 按 plan 组成新的可编辑 SVG，复用同一套样式类 |
| `scripts/render.py` | 批量渲染 SVG/PNG，复制样式配置和资产表 |
| `scripts/check_outputs.py` | 检查文字、数量、资产计数、颜色、字体、字号、线宽和契约映射 |
| `scripts/assemble_result.py` | 把契约字段和实际检查结果写进 `result.json` |
| `scripts/skill_selfcheck.py` | 检查包内文件数、大小、扩展名、UTF-8、符号链接、字节码和凭证 |
| `scripts/style_tools.py` | 样式表加载与校验、SVG 样式应用、图稿事实抽取和类映射 |
| `scripts/common.py` | 路径解析、JSON 读写、SVG 解析、文本抽取和颜色解析 |
| `scripts/svg_raster.py` | 没有外部 SVG 转换器时的内置 PNG 预览光栅器 |
| `templates/` | 样式表、plan、资产表、契约表的形状示例 |

主要步骤：先读完整题面和 case，列每张图必须保留的文字、数量和来源；再写对象到资产的映射和系列样式；已有可编辑 SVG 时走 `normalize`，新增或替换图走 `compose`；需要新资产或风格参考时按 `rules/image_model.md` 调用生图模型，并记录真实调用；最后渲染、检查、按案例字段组装 `result.json`。

设计上的取舍：

- 科学文字、数字、坐标轴、图例和对象计数走可编辑矢量层；生图模型默认用于资产、背景或风格参考，案例明确要求整图生成时按案例要求执行并验收。这样能保住原文和数据，避免模型改字或漏项。
- 样式通过 `style.json` 和样式类集中管理，normalize 和 compose 共用。新增图稿复用同一份样式表和资产表，不另起一套颜色或字体。
- 契约字段从运行时 `case.json` 的 `output_contract` 读取，字段名原样写到 `result.json` 顶层，不按英文近义词猜中文字段名。
- 检查失败会改变状态：存在错误、缺字段、缺产物、资产数量不符或必需文字缺失时，`result.json` 不得写 `success`。模型可以写更差的状态，不能把检查失败写成成功。
- 包内只放文本文件。当前使用 `.md`、`.json`、`.py`、`.txt`；不把样例渲染的 PNG、PDF、SVG 放进提交包。

## 好效果

本机验证使用自备样例 `sample-series-01`，不是平台公开数据集的测试结果。样例包含两张已有 SVG（配色、字体、图标不同）和一张新增图；原有的两张走 `normalize`，新增图走 `compose`，三张图使用同一份 `style.json` 和 `asset_map.json`。

| 验证 | 实际结果 |
|---|---|
| 正常流程 | 3 张图都生成 SVG 和 PNG；`check_outputs.py` 报 0 错误、0 警告；`asset_map.json` 的每图计数与 SVG 的 `data-asset-id` 次数一致；3 个契约字段全部映射；`result.json` 状态为 `success` |
| 新增图复用 | `fig_c` 用同一份样式表和资产表组成，未新增颜色或字体；标题、标签、单位与主色和原有图一致 |
| PNG 资产 | 用一个自制 PNG 资产测试 `compose`：资产被嵌入并换成主色，SVG 与 PNG 均生成，检查通过 |
| 缺资产 | 删除 `assets/nucleus.svg` 后，`validate_plan.py` 报错并退出 1；没有用近似对象顶替 |
| 缺必需文字 | 在 plan 里加一条输出中不存在的必需文字后，`check_outputs.py` 报错并退出 1；`assemble_result.py` 把状态降为 `partial`，`gaps` 写明缺哪条文字 |
| 缺契约字段 | 从 `contract_map.json` 删除 `style_config` 后，`assemble_result.py` 把状态降为 `partial`，`gaps` 写明该字段未映射 |
| 结构检查 | `skill_lint.py` 报 0 错误；`brief_check.py` 的 B00–B07 通过；`skill_selfcheck.py` 报 0 错误 |

仍会失败或有限制的情况：

- 官方公开数据集没有取得。本次本地运行没有使用 `case-0101-input` 到 `case-0104-input`，也没有得到平台测试分数。上面的结果只说明自备样例上的行为。
- 本次本地验证没有实际调用生图模型，只验证了调用规则、提示词模板、日志格式和验收清单；平台运行时按可用工具执行，没有工具时写 `used: false`，不声称调用过。
- 位图文字依赖执行模型的视觉能力或环境中的 OCR 工具。读不清时只能标 `partial` 或 `blocked`，不能保证逐字保留。
- PNG 预览优先用 CairoSVG、svglib/reportlab、rsvg-convert、Inkscape、resvg 或 ImageMagick；都没有时使用内置 SVG 光栅器。内置光栅器不完整支持复杂滤镜、裁剪路径、遮罩和部分 SVG 特性，这类图的 PNG 预览可能和浏览器渲染有差异；可编辑 SVG 仍是主交付物。

公开作品目录见 [GITHUB_URL.txt](GITHUB_URL.txt)。
