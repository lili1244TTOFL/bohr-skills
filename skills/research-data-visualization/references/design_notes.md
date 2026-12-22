# 设计说明与评分点对照

本文件给复核者看，不参与执行时的主流程。执行一个案例时按 `SKILL.md` 的流程走。

## 1 来源分级

| 决定 | 等级 | 出处或说明 |
|-|-|-|
| `SKILL.md` 放在提交包根目录 | A | 题面 `Harbor 技术提交约定`：`Create /app/submission/SKILL.md` |
| `result.json` 保留 `case_id` 和 `output_contract` 字段 | A | 题面：`result.json with all original output_contract fields and case_id` |
| 输出图、绘图代码、图注三类产物 | A | 题面交付要求：图的“分析结果”“质量与复现证据” |
| 图注写明样本量、统计量、误差线定义、来源与缺失处理 | A | 题面“标注与图注”“异常说明”“质量与复现证据” |
| 配色要考虑色觉障碍和灰度可辨 | A | 题面“编码方式”“可读性”中的失败清单 |
| 导出考虑字体嵌入、300 dpi、栏宽 | A | 题面“发表级导出” |
| 默认 `figure.pdf`、`figure.png`、`plot.py`、`caption.md` 文件名 | B | 题面未规定文件名和目录，本实现自定；以 `output_contract` 为准 |
| `status` 取 `ok` / `partial` / `blocked` | B | 题面只要求诚实状态，未规定取值 |
| `figure_plan.md`、`data_profile.md`、`evidence` 字段模板 | B | 题面要求保留规则、来源和异常说明，未规定字段名 |
| 默认单栏 85 mm、双栏 170 mm、300 dpi | B | 题面要求考虑期刊或报告要求，未规定数值；题目给出规格时以题目为准 |
| `scripts/sciviz.py`、`scripts/audit.py` | B | 题面不要求脚本名称，本实现提供机械辅助；语义判断仍由模型完成 |
| `scripts/figure_factory.py`、`references/figure_factory.md` | B | 题面不要求快速路径；本实现把模型选择的数据角色、图型、统计和标签写成 JSON spec，再由确定性代码渲染常见面板；只覆盖 `group_summary` 和 `scatter` |
| `requirements.txt` 中的 `pypdf` | B | `audit.py numbers --pdf` 的可选文本抽取依赖；缺失时只警告，不能声称已完成 PDF 文本核对 |
| 示例数据和示意输出 | A | 题面要求最小调用示例，示意输出必须标明为示例 |
| 默认 `figure_data.csv` 与 `/app/output/evidence/` 文本证据 | B | 题面要求保留来源、规则、结果和异常说明，未规定文件名；题目有输出契约时以题目为准 |
| `reported_numbers` 与 `audit.py numbers` | B | 题面要求图、图注、代码和结果一致；未规定数字登记字段，本实现用声明数字做跨产物机械核对 |
| 固定画布默认 `bbox_inches=None`、物理宽高检查 | B | 题面要求考虑期刊或报告尺寸；本实现默认保持声明尺寸，裁切需显式开启并复查 |
| `requirements.txt` 依赖声明 | B | 题面要求资源写清版本、安装方式和适用条件，未指定文件名；本实现采用根目录 `requirements.txt` |
| `references/research_basis.md` | B | 记录规则所依据的公开研究、期刊规范和配色来源；题面不要求文献清单 |
| 评分点逐条承接表 | B | `skillmaker` 的内部复核要求，题面未要求单独成文件 |

## 2 评分点承接

| 维度 | 评分点 | 落在哪里 | 怎么自查 | 判定 |
|-|-|-|-|-|
| 实际效果 | 任务完成度：真的有图件、绘图代码和图注 | `SKILL.md` §4 第 5–6 步；`figure_factory.py`/`references/figure_factory.md`；`result.json` 产物清单 | 对照题目要求列出每个交付文件，检查存在且非空 | 模型 + 文件存在检查 |
| 实际效果 | 结果正确性：数值、坐标轴类型、刻度、单位、图例、误差线含义、显著性、色标范围与源数据一致 | `SKILL.md` §5；`references/annotation_and_caption.md`；`work/evidence` | 从成品逐元素回到源字段、筛选和统计公式；`scripts/audit.py` 只查文件级事实 | 模型逐项核对 |
| 实际效果 | 结果完整性：坐标轴、刻度、单位、图例、误差线、显著性、色标、图注、面板编号、比例尺、导出规格逐项覆盖 | `SKILL.md` §5 检查表和 `references/annotation_and_caption.md` | 只对题目要求的元素逐项打勾，题目没有的要求不硬加 | 模型 |
| 实际效果 | 可核验性：从源数据到成图可独立复跑、逐元素核对 | `work/data_profile.md`、`work/figure_plan.md`、`plot.py`、`figure_data.csv`、`result.json` 的 evidence 和 `reported_numbers` | 在干净目录按命令重跑，比较输出；核对 evidence 每条的来源位置、`figure_data.csv` 和 `audit.py numbers` | 模型 + 重跑 |
| 使用增益 | 质量、效率、增益可验证性 | 平台提供对照；本 Skill 不提交对照材料；本地可用同一案例做自检 | 在自检记录中写明输入、命令、产物和差异；不冒充平台分数；本地对照只作自检 | 平台评分；本地仅自检 |
| 创新增益 | 图型选择、编码映射、一致性校验、目标规格导出、灰度与色觉检查、统计标注与图注生成、图上数据的单独证据表、模型选择到确定性渲染的快速路径 | `references/chart_choice.md`、`references/annotation_and_caption.md`、`references/export_and_readability.md`、`references/research_basis.md`、`references/figure_factory.md`、`scripts/sciviz.py`、`scripts/figure_factory.py`、`scripts/audit.py` | 用实际案例说明哪种输入触发了哪条规则；脚本只给机械事实；公开来源可回溯；工厂覆盖范围和回退条件可检查 | 模型 + 实际运行记录 |
| 可靠体验 | 调用与易用性：触发、命令、输入输出清楚 | `SKILL.md` §1–3；`examples/minimal_example.md`；`references/figure_factory.md` | 从空目录按示例命令执行一次；按 spec 跑一个工厂快速路径 | 模型 |
| 可靠体验 | 运行稳定性：宽表/长表、缺失、混合类型、中文列名、日期时间、不同规模、重复运行 | 流程第 2 步；异常表；`audit.py data`；`figure_factory.py` 的 group_summary/scatter | 用含缺失、中文列、类型混杂的本地小表各跑一次；三例用同一 spec 重跑并比较 | 模型 + 本地测试 |
| 可靠体验 | 异常处理：缺失、异常值、重复、样本量不足、类别过多、导出失败、字体缺失、权限不足 | `SKILL.md` §8 异常表 | 人为触发一种异常，确认 `status` 与 `uncertainty` 如实变化 | 模型 |
| 生态贡献 | 文档完整性、资源可复用、分享价值 | 本文件、`references/`、`scripts/`、`examples/`、`SUBMISSION.md` | 检查依赖、版本、边界、维护信息，确认没有私人路径和凭据 | 模型 |

## 3 边界与未覆盖项

- 本 Skill 不提供正式案例的预制答案，也不假设正式案例的数据内容；执行时以 `/input/case.json`、`task.md` 和实际数据文件为准。
- 平台负责基础 Agent 与加载 Skill 的对照、重复次数和最终评分；本 Skill 不伪造增益数字或平台分数。
- `scripts/audit.py` 做数据概况、文件/尺寸检查和声明数字核对，不能判断图型是否合适、统计方法是否正确、误差线含义是否真实，也不能替代人工看图。
- `scripts/figure_factory.py` 只执行模型已选的 `group_summary` 和 `scatter` 配置；它不替模型选图型、选检验或解释结果，不匹配的面板必须回退手工绘图。
- 本地测试数据使用公开 UCI 数据集或在本地构造的合成小表，所有自测产物留在包外，不进入参赛包。
