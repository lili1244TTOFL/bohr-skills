---
name: research-data-visualization
description: 适用于需要把科研数据表、SQLite 查询结果或统计结果做成可复核科研数据可视化图件的任务，包括图表选择、视觉编码、误差线与显著性标注、图注和发表级 PDF/PNG 导出；输入数据和任务要求，输出图件、绘图代码、图注和结构化结果；不用于实验设计、统计方法创新、论文写作或图像后期美化。
---

# 科研数据可视化

先读 `/input/case.json` 和 `/input/task.md`。题目指定的图型、字段、文件名、格式、统计和预算优先于本文件；本文件给默认流程和默认规格。图上的每个视觉元素都要能回到源数据。本文件写给执行 Agent；`SUBMISSION.md` 和 `references/design_notes.md` 供复核者查阅。

## 1 用途

输入是案例要求（`/input/case.json`、`/input/task.md`）和数据文件（CSV、TSV、XLSX、SQLite 或题目给出的其他材料），输出是可复核的图件、绘图代码、图注和 `result.json`，并保留数据口径与图型选择记录。

本 Skill 不负责实验设计、统计方法创新、论文写作、图像后期美化、交互式仪表盘、3D 和地理信息系统。它不产出“建议使用柱状图”之类文字说明，而要实际生成图件并交付可检查的文件。

## 2 适用条件

| 适合 | 不适合 |
|-|-|
| 用准备好的科研表格或数据库结果出图 | 没有数据，只有文字要求 |
| 需要选图型、编码、标注、图注或发表级导出 | 交互式仪表盘、动画、3D、GIS/地图 |
| 需要图、数值与源数据逐项对应 | 需要新的统计模型或实验设计 |
| 数据含缺失、重复、多组、中文列名、混合类型 | 题目明确要求且与本流程冲突的专用流程 |
| 需要在给定时间内交付可复跑的图件 | 要求伪造数据、来源或软件状态 |

## 3 调用

平台执行时，Skill 安装在 `/skills/weekly-skill`，输入在 `/input`，中间产物放 `/app/work`，最终产物放 `/app/output`。本地开发时，把 `/skills/weekly-skill` 换成 Skill 根目录，把输入输出路径换成实际目录。下文 `work/` 指 `/app/work/`。输入目录与约定不同时，先列出实际目录再读；辅助脚本路径不存在或缺少依赖时，用可用的 Python 库按同样功能实现并在 `uncertainty` 记录，不要因此编造结果。

绘图时可以这样导入辅助模块：

```python
import sys
sys.path.insert(0, "/skills/weekly-skill/scripts")
import sciviz

sciviz.apply_style(base_size=8)
fig = sciviz.new_figure(width_mm=85, height_mm=60)
ax = fig.add_subplot(111)
# ... 画图 ...
sciviz.save_figure(fig, "/app/output", "figure", formats=("pdf", "png"), dpi=300)
```

```bash
python -B /skills/weekly-skill/scripts/sciviz.py --self-test
python -B /skills/weekly-skill/scripts/sciviz.py --font
python -B /skills/weekly-skill/scripts/audit.py data /input/data.csv
python -B /skills/weekly-skill/scripts/audit.py data /input/data.sqlite --sql "SELECT * FROM table_name"
python -B /skills/weekly-skill/scripts/audit.py figure /app/output --require-dpi 300
python -B /skills/weekly-skill/scripts/audit.py figure /app/output --require-width-mm 85
python -B /skills/weekly-skill/scripts/audit.py result /app/output/result.json --case /input/case.json --out /app/output
python -B /skills/weekly-skill/scripts/audit.py numbers --result /app/output/result.json --caption /app/output/caption.md --pdf /app/output/figure.pdf
```

最小可运行示例见 `/skills/weekly-skill/examples/minimal_example.md`。先读案例的 `output_contract` 和交付字段；有规定时按它，没有时采用第 6 节默认值。

常见图型快速路径：当面板的数据角色匹配 `group_summary` 或 `scatter` 时，写 `work/figure_spec.json` 并运行 `python -B /skills/weekly-skill/scripts/figure_factory.py --spec work/figure_spec.json`；spec 写法、可支持的检验和边界见 `references/figure_factory.md`。工厂只执行模型已选定的图型、统计和标签，生成图、驱动脚本、图注、`figure_data.csv`、`reported_numbers` 和结果草稿；模型仍须读回、目视核对、补结论和 `status`，并按第 7 步审计。不匹配时回退到手写 `plot.py`。

依赖：`sciviz.py`/`figure_factory.py` 使用 matplotlib、numpy、pandas 和 scipy；`audit.py data` 读 XLSX 还需要 openpyxl；`audit.py numbers --pdf` 使用可选依赖 `pypdf` 抽取 PDF 文本。依赖声明写在根目录 `requirements.txt`。缺少某个库时按已有工具完成并在 `uncertainty` 记录，不联网安装未授权依赖。

## 4 流程

| 步 | 做什么 | 留下什么 |
|-|-|-|
| 1 读题与契约 | 读 `/input/case.json`、`/input/task.md`、数据字典、`environment/resources.yaml`（若存在）和资源说明；抄出必须交付的图、文件名、格式、统计要求、尺寸与预算；不凭文件名猜内容 | `work/contract.md`：`case_id`、`output_contract`、必交文件、图型/统计要求、目标规格 |
| 2 盘数据与口径 | 用 `audit.py data` 和 pandas/sqlite 看表结构、类型、单位、缺失、重复、分组 n、异常值；SQLite 查表名、主键和连接；写清每项处理规则及其影响 | `work/data_profile.md`：字段、单位、n、缺失/重复/异常计数、处理规则；不改原始文件 |
| 3 选图与编码 | 题目指定图型就照做；未指定时按 `references/chart_choice.md` 选；写清数据角色、传达目标、图型、x/y、分组、颜色/形状/线型、坐标轴尺度、误差线、统计、面板和拒绝的备选图型 | `work/figure_plan.md`：图型及理由、编码表、统计和标注计划 |
| 4 计算与标注 | 从保存的数据计算图上会出现的均值、中位数、区间、误差线、相关系数等；定义误差线是 SD、SEM 还是 95% CI；只有设计合适的检验才标显著性；核对 n、筛选和排除规则 | `work/stats.md` 或 `figure_plan.md`：公式、输入行数、结果、误差线定义、检验与校正 |
| 5 画图 | 若面板匹配 `group_summary` 或 `scatter`，优先写 `work/figure_spec.json` 并运行 `scripts/figure_factory.py`，一次生成图、`plot.py`、图注、`figure_data.csv`、`reported_numbers` 和结果草稿；否则写 `plot.py`，从原始数据生成所有面板；图面标题、括号、图注和结果里的统计数字从同一份计算结果格式化，禁止在代码或图注里手写另一份数值；颜色和形状在灰度与色觉障碍下可分；按题目导出格式和尺寸 | `plot.py`（或工厂生成的驱动）、`figure_spec.json`（用工厂时）、`/app/output` 下的图件、`figure_data.csv` |
| 6 图注与结果 | 读回工厂或手写的 `caption.md` 与 `result.json`；写能独立读懂的图注和模型自己的结论，把关键视觉元素和结论逐条连到源字段、筛选、统计和图中位置；核对 `reported_numbers` 和组均值/CIs 的图面数值；组间检验写明效应量或区间（题目要求或适用时）；工厂默认给出完整重复行的去重敏感性分析，模型要核对它是敏感性分析而非替换主分析；模型必须核对后把 `status` 定为真实状态，不保留占位文案 | `caption.md`、`result.json`、图注与结果的互相对照 |
| 7 验收与交付 | 在干净目录按记录命令重跑 `plot.py`；跑 `audit.py figure`、`audit.py result` 和适用时的 `audit.py numbers`；按第 5 节逐项检查实际渲染图；修完后把最终文件放到 `/app/output`，把数据口径、图型和统计记录复制到 `/app/output/evidence/`（题目未禁止时） | 自查记录、最终图和 `result.json`、证据文档、如实状态与缺口 |

不要只交脚本或图的文字建议；必须真的生成并检查图件。

## 5 判定口径

题目另有规定时按题目。以下为未指定时的默认口径：

| 项 | 口径 |
|-|-|
| 图型 | 连续分布优先直方图、箱线图、点图；组间比较优先箱线/点图；时间趋势用折线；构成只在单一整体且类别少时用饼图；不推荐图型见 `references/chart_choice.md` |
| 数据展示 | 小样本或各组观测不多时显示全部原始点；不要只用均值柱或均值线代替分布；样本很大时用透明点、抖动、密度、箱线或分面，但不隐藏分布问题 |
| 柱状图基线 | 0；只有可说明理由时才截断，并改用点图或注明截断范围；对数轴上的柱表示比值，基线为 1，不把绝对量画成对数柱 |
| 时间序列 | 用折线保留顺序；不用并排柱代替连续趋势 |
| 类别数 | 约 8 类以内可用颜色+形状；更多时用分面、直接标签或排序点图，不靠颜色硬分；图例顺序与视觉顺序一致 |
| 坐标轴 | 每个有数据的轴写 `变量名 (单位)`；对数轴写明底数和尺度；零值不进对数轴；数值精度一致 |
| 误差线 | 必须写清是 SD、SEM 还是 95% CI，并给 n；n = 1 不画；小样本叠加原始点；没有不确定性数据时不编造 |
| 显著性 | 只有做了合适检验才标；写明检验、单/双侧、多重比较校正；星号必须有定义；不把不显著写成无差异，不写“证明”；有检验时报告效应量或区间（题目要求或适用时） |
| 缺失、重复、异常值 | 计数并写明处理规则和影响行数；不把缺失当 0；不静默删除或插补；显示排除后的 n；异常值区分真实极值和错误 |
| 图例 | 系列颜色、形状、线型和标签一一对应；颜色或形状无法说明的编码放图例；能直接标注时优先直接标注，减少图例阅读负担 |
| 图注 | 能独立读懂：展示对象、数据来源、样本量、统计量、误差线定义、检验和 p 值或 n.s.、缺失/异常处理、单位和缩写 |
| 导出 | 题目未指定时给 PDF 与 300 dpi PNG；PDF 优先嵌入 TrueType 文本；中文字体要实际渲染检查；默认单栏 85 mm、双栏 170 mm 仅在题目无规格时使用 |
| 可读性 | 按最终排版宽度检查：字号不小于约 6 pt、线宽 0.5–1.5 pt、刻度、图例、轴标目不重叠不裁切；颜色在灰度下仍可区分；原始点、均值符号和误差线不被小提琴/箱体填充盖住；上标、下标、乘号和减号不依赖缺字的 Unicode 字符，必要时用 mathtext 或 ASCII，渲染后无方块 |
| 可复跑 | `plot.py` 从干净目录按记录命令重跑得到相同文件；输入、库版本、字体、样式、筛选和统计口径写进记录；不依赖未说明的本机路径 |
| 复现证据 | 每个关键结论或视觉元素可追到字段、筛选、统计和图中位置；不能核实的标为未核实 |
| 数字一致性 | 图面标题/括号、图注、`result.json` 和 `reported_numbers` 中的统计数字来自同一份计算结果；`audit.py numbers` 能核对声明数字与 `stats`/图注/PDF 文本；不一致必须修正或不标成功 |
| 敏感性 | 完整重复、异常记录或分析选择可能改变结论时，报告不改变主分析的敏感性检查；工厂在有完整重复行时默认重算去重后的整体/两两结果，结论变化须写入 uncertainty；敏感性不替代主分析 |
| 画布尺寸 | 需要固定宽高时不用默认裁切；用固定画布和约束布局，导出后按题目要求的宽高核对物理尺寸 |

## 6 输出契约

先抄 `output_contract`。若 `/input/case.json` 或 `task.md` 规定了字段、文件名、目录或格式，逐字遵守，不能改名、漏字段或改成相似词。

题目没有规定文件名时的默认交付：

| 文件 | 内容 |
|-|-|
| `/app/output/figure.pdf` | 主图矢量版（按题目要求的格式替换） |
| `/app/output/figure.png` | 默认 300 dpi 位图（题目要求其他规格时替换） |
| `/app/output/plot.py` | 从数据生成全部图的代码 |
| `/app/output/caption.md` | 自包含图注 |
| `/app/output/result.json` | 结构化结果和证据 |
| `/app/output/figure_data.csv` | 图上实际使用的数据表：每行一个绘制点或汇总量，至少含面板、系列、x、y（或 y_low/y_high）、n、统计量/误差线类型、单位和源字段；数据太大时至少保存绘图用汇总表和源数据哈希/行范围（题目未禁止额外文本时） |
| `/app/output/evidence/data_profile.md` | 数据口径、缺失/重复/异常、单位与版本记录（题目未禁止额外文本时） |
| `/app/output/evidence/figure_plan.md` | 图型选择、编码、统计和标注计划（题目未禁止额外文本时） |
| `/app/output/evidence/stats.md` | 图上统计量的公式、输入和计算结果（题目未禁止额外文本时） |

若题目只允许特定文件或规定了 `output_contract`，以题目为准，把证据并入 `result.json`，不要额外增加文件。

`result.json` 默认字段（题面未规定形式时采用，已有 `output_contract` 时以它为准）：

| 字段 | 要求 |
|-|-|
| `case_id` | 与输入案例一致，必填 |
| `status` | `ok`、`partial` 或 `blocked`；题目另有取值时按题目 |
| `output_contract` | 回显题目要求的输出契约；题目要求顶层字段时把这些字段放在顶层 |
| `summary` | 图件表达的结论，限定条件和不确定性，不夸大 |
| `artifacts` | 交付文件相对路径列表，逐个存在 |
| `evidence` | 列表；每条含 `claim`、`figure_element`、`source`，把图上元素连到源字段、筛选、统计或 `figure_data.csv` 的行 |
| `reported_numbers` | 列表；每条含 `label`、`display`、`value`，可选 `stats_path` 和 `where`；登记图面/图注中出现的统计数字。`display` 是图上或图注中的实际显示片段，`value` 是显示数值，`stats_path` 指向 `result.json` 的 `stats` 路径，`where` 写该数字出现的位置（如 `["caption","pdf"]` 或 `["caption"]`）；由同一计算结果生成，供 `audit.py numbers` 核对 |
| `uncertainty` | 缺失材料、无法核实、假设、遗留问题 |
| `checks` | 机械检查和看图检查的实际结果 |
| `changes` | 处理了哪些数据、改了什么规则、为什么 |

状态含义：`ok` 表示要求的产物都生成并检查过；`partial` 表示可用部分已交付，缺口写入 `uncertainty`；`blocked` 表示关键输入或步骤失败，写清原因和位置。不得把未生成或未检查的产物写成成功。

## 7 限制

- 不设计实验、不提出新统计方法、不代写论文、不做图像后期美化。
- 不负责交互式仪表盘、3D、动画、GIS；题目需要时只做题目明确给出的子集。
- 不补造数据、单位、来源、统计量、软件状态或平台分数。
- 不假设正式案例内容；没有实际文件就读不到，不能凭题面标签补。
- 本地没有某种绘图依赖、字体或格式能力时，如实记录缺口。
- 未获得当次许可，不提交、不发布、不上传私人材料或轨迹。

## 8 异常处理

| 情况 | 行为 | 状态 |
|-|-|-|
| 输入文件缺失或读失败 | 记录准确路径和错误，不换数据、不编数据 | `blocked` |
| SQLite 表或查询失败、空结果 | 记录表名、查询和错误；不拿别的表替代；其他部分可做时先交付可用部分 | `blocked` 或 `partial` |
| 字段含义或单位不明 | 先查数据字典和任务书；仍不明确就按原值呈现并标注未知，不猜换算 | `partial` |
| 有缺失值 | 报每列缺失数和缺失率；不填 0；按题面决定删除/保留/标记并写明影响 | `ok` 或 `partial` |
| 有重复记录 | 报重复行数和重复键；写明保留或删除规则及数量 | `ok` 或 `partial` |
| 有异常值 | 结合物理范围、分布和任务判断是真实值还是错误；报告标志值、规则和影响 | `ok` 或 `partial` |
| 样本量很小或组内零方差 | 展示原始点，不硬做检验或误差线；说明原因 | `ok` 或 `partial` |
| 类别过多 | 分面、排序、直接标签或合并有依据的类别；不靠颜色硬分 | `ok` 或 `partial` |
| 中文字体缺失或乱码 | 换已安装 CJK 字体；仍缺且题目允许英文时改英文并写明；不允许就保留缺口，不交方块图 | `partial` 或 `blocked` |
| 导出失败或格式不支持 | 记录错误，尝试题目允许的替代格式；仍失败就交可用部分 | `partial` 或 `blocked` |
| 时间或预算不足 | 先保存可用的部分交付物和缺口，不报完成 | `partial` |
| 要求互相冲突 | 以 `task.md`/`case.json` 的明文要求为准，在 `uncertainty` 记录冲突 | `partial` |

## 9 自查与预算

交付前运行：

```bash
python -B /skills/weekly-skill/scripts/audit.py figure /app/output --require-dpi 300
python -B /skills/weekly-skill/scripts/audit.py figure /app/output --require-width-mm 85
python -B /skills/weekly-skill/scripts/audit.py result /app/output/result.json --case /input/case.json --out /app/output
python -B /skills/weekly-skill/scripts/audit.py numbers --result /app/output/result.json --caption /app/output/caption.md --pdf /app/output/figure.pdf
```

`--require-width-mm` 和 `--require-height-mm` 按题目要求的物理尺寸替换；题目没有规定时再用默认值。

逐条检查：

| # | 检查 |
|-|-|
| 1 | `case_id`、`output_contract` 和题目要求的字段、文件名、格式齐全 |
| 2 | 原始数据未被改写；缺失、重复、异常值、缺失率和排除后 n 有记录 |
| 3 | 图型与数据角色、传达目标匹配；拒绝的备选图型有理由 |
| 4 | 坐标轴、单位、刻度、尺度、颜色、形状、线型、图例都正确 |
| 5 | 误差线类型和 n 明确；统计检验、单双侧、校正、效应量或区间（适用时）和 p 值如实 |
| 6 | 图注能独立读懂；图注数字与图中数字一致；示例标为示例 |
| 7 | 颜色在灰度下可区分；中文和特殊符号无方块、无裁切；在最终宽度下可读；图例顺序与视觉顺序一致 |
| 8 | `plot.py` 可重跑；输入、版本、字体、筛选和统计口径有记录 |
| 9 | 最终 PDF/PNG 实际打开看过；`audit.py` 的失败项都已处理 |
| 10 | 图上的每个元素都能回到源字段、筛选、统计和 `figure_data.csv`；不确定处已写入 `uncertainty` |
| 11 | 图面/图注/`result.json` 的统计数字一致；`audit.py numbers` 的声明数字、`stats`、图注和可提取 PDF 文本检查没有未处理的 issue |
| 12 | 要求的物理宽高与导出文件一致；`save_figure` 返回的 `glyph_warnings` 为空或已处理 |
| 13 | 有完整重复或关键分歧时，已报告去重/替代检查的敏感性结果；敏感性没有替换主分析；结论是否变化写入 `uncertainty` |

题面给定执行预算：64 次模型请求、900 秒、单次响应 16384 token（含推理）；3 个案例、每条件 3 次重复由平台执行。本 Skill 的本地脚本不改变这些预算，也不调用外部服务。

执行预算建议：读输入约 4 次、盘数据约 4 次、定图与统计约 6 次、画图与修正约 12 次、图注与 `result.json` 约 8 次、验收约 8 次，目标在约 40 次模型请求内交付，给返工留余量；匹配 `figure_factory` 时，把图画步骤合并为写 spec、运行一次、读回核对，减少手写绘图代码的请求。先落盘可用的图、代码、图注和 `result.json`，再做附加核对；字体只检查一次，同一渲染图最多修正两轮；没有题目要求时不反复尝试期刊格式、PDF 解析或字体测试。预算紧张时保住必交文件并如实写缺口。

## 10 参考文件与示例

按需读取，不要在执行时一次把全部文件塞进上下文。

| 文件 | 什么时候读 |
|-|-|
| `references/chart_choice.md` | 题目未指定图型，或类别多、数据是多变量/时间/构成时 |
| `references/annotation_and_caption.md` | 要写轴标目、误差线、显著性、检验说明或图注时 |
| `references/export_and_readability.md` | 要定尺寸、字体、配色、格式或检查最终可读性时 |
| `references/research_basis.md` | 要核对某条默认口径的公开来源、证据和适用边界时 |
| `references/design_notes.md` | 复核设计依据、评分点承接和来源分级时 |
| `references/figure_factory.md` | 面板匹配 `group_summary`/`scatter`，要写 spec 或判断能否使用快速路径时 |
| `scripts/sciviz.py` | 需要配色、样式、面板编号或保存图件时 |
| `scripts/figure_factory.py` | 常见组间比较或分组散点的一次性生成 |
| `scripts/audit.py` | 盘点数据、检查图件文件或检查 `result.json` 时 |
| `examples/minimal_example.md` | 需要最小调用方式或接口示例时 |
| `requirements.txt` | 核对运行库依赖和测试版本时 |

## 11 本题方向落点

| 题面方向 | 主要落点 | 关键动作 |
|-|-|-|
| 图表选择 | `references/chart_choice.md`；§4 第 3 步 | 按数据角色、传达目标、样本量和设计选图，记录拒绝的备选图型 |
| 编码方式 | `references/chart_choice.md` §3；§5 | 优先位置和长度；类别用颜色+形状；处理对数轴、零基线、类别过多和分面 |
| 标注与图注 | `references/annotation_and_caption.md`；§4 第 4、6 步 | 轴标目与单位、图例、误差线定义、n、检验与校正、自包含图注 |
| 可读性 | `references/export_and_readability.md` §2–5；§5 | 颜色与灰度、字号与线宽、图例顺序、直接标注、最终宽度检查 |
| 发表级导出 | `references/export_and_readability.md` §1、§4；`scripts/sciviz.py`；§6 | 按题目规格输出 PDF/位图；字体嵌入、尺寸、DPI、版本与审计 |
| 常见图型效率 | `scripts/figure_factory.py`；`references/figure_factory.md`；§4 第 5 步 | 数据角色匹配时用模型选择的 spec 一次生成图、图注、数字登记和结果草稿；不匹配时回退手写 `plot.py` |


## 最后一次修改后复核成品

核对 reported_numbers 时，把分组名、单位和对应的数值放在一起读。数值检查排除较长数字中的片段，例如 15 不能用 150 或 −15 佐证。检查到文本只说明该值出现过，仍要逐组复算，特别是两组数值相同、负数或科学计数法的情况。

若同一张图包含三组样本且缺失率不同，在图注分组写出有效样本数。挑一个组复算点估计和区间，并检查误差线对应标准差还是置信区间。缩至刊印尺寸，对照 PDF 和 PNG 确认标识与图例可辨。

这是复核示例，按当前任务选用。交付文件时，按 RECHECK.md 从任务书独立列出预期，重读最终目录。发现差异就定位到生成步骤修正并复查。保留未解决项，不用脚本代替内容判断。仅要求返回代码或指定格式时保持原输出形式。
