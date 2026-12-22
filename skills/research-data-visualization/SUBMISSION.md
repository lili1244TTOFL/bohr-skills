# 科研数据可视化 Skill 提交说明

## 好任务

科研数据可视化要把原始数据表或数据库结果做成可投稿、可放进正式报告的图件。常见问题包括图型与数据结构不匹配，坐标轴截断或尺度被误读，误差线不说明是 SD、SEM 还是 95% CI，显著性标记没有对应检验，配色在灰度或色觉障碍下不可辨，导出分辨率、字体或栏宽不合格，以及清洗和统计口径没有留下可复跑记录。

本题用 3 个固定案例比较基础 Agent 和加载 Skill 的 Agent；题面的案例修复说明使用 UCI Concrete（1030 行）、Iris（150 行）、Wine（178 行）快照和实际 SQLite 数据库。正式案例由平台运行，本包不包含这些案例的预制答案或正式输出。

本作品把数据口径、图型选择、视觉编码、统计与标注、图注、可读性和发表级导出串成一条可检查的流程。判断标准是：图上的每个元素能否回到源数据，交付图能否直接用于报告或投稿，他人能否按记录复跑。

## 好作品

### 怎么用

入口是 `SKILL.md`。执行时先读 `/input/case.json`、`/input/task.md`、数据字典和实际数据；题目指定的图型、字段、文件名、格式、统计和预算优先。默认流程如下：

| 步骤 | 做什么 |
|-|-|
| 1 读契约 | 抄出 `case_id`、`output_contract`、必交文件、图型/统计要求、目标规格和预算 |
| 2 盘数据 | 检查字段、类型、单位、缺失、重复、分组 n 和异常值；SQLite 查表名、字段和连接；写清处理规则及影响行数 |
| 3 选图与编码 | 按数据角色和传达目标选图型，确定 x/y、分组、颜色、形状、线型、尺度、误差线、统计和面板；记录拒绝的备选图型 |
| 4 计算与标注 | 从保存的数据计算图上出现的统计量；写清误差线类型、检验、单双侧、多重比较校正和 n |
| 5 画图 | 面板匹配 `group_summary`/`scatter` 时写 `figure_spec.json` 并运行 `figure_factory.py`，否则写 `plot.py`；两者都用 `scripts/sciviz.py` 设置样式和导出 |
| 6 图注与结果 | 读回工厂生成的 `caption.md`/`result.json` 草稿，或从手写流程写图注和结果；模型核对数值、补结论，并把关键视觉元素连到源字段、筛选、统计和图中位置 |
| 7 验收与交付 | 在干净目录重跑，跑 `audit.py figure`/`result`/`numbers`，查看最终渲染图，修完后把最终文件和证据放到 `/app/output` |

### 资源

| 文件 | 用途 |
|-|-|
| `SKILL.md` | 入口：流程、判定口径、输出契约、异常处理和自查清单 |
| `scripts/sciviz.py` | matplotlib 风格、Okabe-Ito 配色、面板编号、PDF/PNG 导出和版本记录 |
| `scripts/figure_factory.py` | 模型写 JSON spec 后，一次生成常见组间比较/分组散点的图、驱动脚本、图注、数据表和结果草稿 |
| `scripts/audit.py` | CSV/TSV/XLSX/SQLite 数据概况；图件格式、PNG DPI、PDF 页面与字体流；`result.json` 字段和产物存在性检查；物理尺寸和声明数字核对 |
| `references/figure_factory.md` | 工厂的接口、支持的图型/统计、边界和调用示例 |
| `references/chart_choice.md` | 数据类型与传达目标对应的图型、视觉编码和常见失败 |
| `references/annotation_and_caption.md` | 坐标轴、误差线、统计标注和图注要求 |
| `references/export_and_readability.md` | 尺寸、字号、配色、字体、导出规格和最终渲染检查 |
| `references/research_basis.md` | 规则所依据的公开研究、期刊规范、配色来源、敏感性分析与适用边界 |
| `references/design_notes.md` | 来源分级、评分点承接和边界 |
| `requirements.txt` | Python 运行库声明与本地测试环境说明 |
| `environment/resources.yaml` | 资源入口：Skill 路径、版本、安装与依赖、适用条件、资源清单、模型请求说明 |
| `examples/minimal_example.md` | 最小调用方式与示例说明 |
| `examples/minimal_example.py` | 可运行的合成示例脚本 |
| `examples/example_data.csv` | 合成示例数据 |
| `examples/example_result.json` | 示例 `result.json`（已标明示例） |

### 相比通用绘图脚本的机制

- 先读输入契约并回显 `output_contract`，再选图，不假设正式案例的内容。
- 数据问题先盘点再处理：缺失、重复、异常值、单位和分组 n 都要有规则和影响行数；不把缺失当 0，不静默删除或插补。
- 图型选择有明确映射和拒绝理由：柱状图基线、时间序列、饼图适用条件、类别过多、对数轴、小样本展示原始数据等都有可检查的口径，依据见 `references/research_basis.md`。
- 误差线必须定义类型和 n；显著性只在有合适检验时出现，写明检验和校正；组间检验报告效应量或区间（适用时）；图注要求能独立读懂并给出缺失/异常处理。
- 颜色和形状双编码，图例顺序与视觉顺序一致，优先直接标注；检查灰度和色觉障碍可读性；检查中文字体、上标缺字、文字重叠、裁切和原始点是否被填充盖住。
- 图上实际使用的数据另存为 `figure_data.csv`（默认证据文件，题目未禁止时），方便逐元素回查。
- 导出重复运行可复现：固定 PDF 日期，记录字体、Python 和库版本、DPI 与画布尺寸。
- 图面标题、括号、图注和 `result.json` 的统计数字从同一份计算结果生成；`reported_numbers` 登记显示值，`audit.py numbers` 对比 `stats`、图注和可提取 PDF 文本，避免图注与结果自相矛盾。
- `group_summary` 默认把每组均值 [95% CI] 或中位数 [Q1,Q3] 写到 x 轴标签下，单面板默认加底部图例；整体检验附效应量（如 eta squared）；两两比较在 `result.json` 和适用时图注中给出均值差与区间。
- 有完整重复行时，`figure_factory` 默认在**不改变主分析**的前提下，另在去重副本上重算整体/两两检验，把结果写入 `sensitivity` 字段、图注和 `reported_numbers`；结论是否改变由模型写入 `uncertainty`。这是敏感性分析，不替代主分析。
- 默认保持画布物理尺寸（`bbox_inches=None`），需要裁切才显式开启；`audit.py figure` 可检查 DPI 和要求的宽高，`save_figure` 返回 `glyph_warnings` 供缺字检查。
- 机械审计脚本只报告文件、数据概况和字段事实，不代替模型做图型、统计和语义判断；数字一致性检查也不能替代从源数据独立复算。
- 效率路径：`figure_factory.py` 把模型已选择的图型、数据角色、统计和标签写成 JSON spec，再由确定性代码完成布局、配色、原始点、统计计算、图注、数字登记和导出；模型仍负责选型、核对和结论，不匹配时回退手写 `plot.py`。工厂只覆盖 `group_summary` 和 `scatter` 两类面板，不把简化语法当成完整绘图系统。

按题组织：`SKILL.md` 第 11 节把题面的图表选择、编码方式、标注与图注、可读性、发表级导出五个方向逐项映射到流程、参考文件和脚本。

### 依赖与实测环境

脚本使用 Python 标准库和 matplotlib；`figure_factory.py` 另用 numpy、pandas、scipy；`audit.py data` 读 XLSX 需要 openpyxl；`audit.py numbers --pdf` 使用可选的 `pypdf`。根目录 `requirements.txt` 给出依赖声明。本地实测环境为 Python 3.12.14、numpy 2.3.5、pandas 3.0.1、matplotlib 3.11.2、scipy 1.18.1、Pillow 12.3.0、openpyxl 3.1.5、pypdf 6.20.0。脚本不调用网络。脚本自身不加载正式案例数据；执行时以平台提供的输入为准。

### 适用条件与边界

适用于用科研表格或 SQLite 结果出图、做图型选择、编码、标注、图注和发表级导出的任务。不适用于实验设计、统计方法创新、论文写作、图像后期美化、交互式仪表盘、3D 和 GIS。字段含义或单位不明时先查数据字典和任务书，仍不明就按原值呈现并标注未知；缺少字体、格式或依赖时记录缺口；不补造数据、来源或平台分数。

## 好效果

题面写明：“平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。”又写明：“正式测试案例、白板和测评结果由平台提供或生成。”所以正式增益由平台测量；本包不把本地自检或本地对照写成平台分数，也不把对照材料装进提交包。

### 本地三类数据自检（非官方）

| 本地案例 | 输入 | 实际验证 |
|-|-|-|
| `local-iris-01` | Iris CSV，150 行 | 三组 n=50；完整行重复 1 对保留并说明；Shapiro-Wilk、Levene、单因素 ANOVA F(2,147)=49.16、p=4.49e-17；Tukey HSD 两两比较；PDF 85 mm、PNG 300 dpi；`audit.py figure` 与 `result.json` 检查通过 |
| `local-concrete-01` | Concrete SQLite，1030 行 | SQLite 表读取；三组 n=749/145/136；Shapiro-Wilk 不满足正态后用 Kruskal-Wallis H(2)=237.42、p=2.78e-52；Mann-Whitney U + Holm 校正；重复 25 行保留并说明；图件与结果检查通过 |
| `local-wine-01` | Wine CSV，178 行 | 双面板；三组 n=59/71/48；Pearson r=0.415/-0.038/0.076；颜色+形状双编码；单位未给出，按原值标注并写入不确定性；图件与结果检查通过 |

三例都实际生成了 PDF、300 dpi PNG、`plot.py`、`caption.md` 和 `result.json`，并运行了机械审计。它们是公开 UCI 数据和合成任务的本地自测，不代表平台正式案例，也不用于平台评分。

### 模型选择 + 确定性渲染的本地验证（非官方）

在同样的 Iris、Concrete、Wine 数据上，用 `figure_factory` 的 JSON spec 生成图件、图注、`figure_data.csv`、`reported_numbers` 和结果草稿；三例分别通过 `audit.py figure`、`audit.py result`、`audit.py numbers`，宽度、DPI 和 PDF 文本数字核对也通过。模型需要写的图形配置分别为 1,260 / 1,588 / 2,165 字节，白模 Iris 手写 `plot.py` 为 25,005 字节；工厂另生成 561 字节的复跑驱动。也就是说，模型侧的图形代码配置约为白模手写绘图代码的 5%–9%。这是本地代码量与正确性验证，不是同预算的模型步骤/时间对照，也不代表平台得分。

### 本轮独立会话 A/B（本地，非官方）

两个独立 DSH 子代理在同一 Iris 案例上运行；白模组未读 Skill，Skill 组读取本包并使用了 `figure_factory` 的 `group_summary` 路径。按最终会话事件计数：白模 34 个 assistant 消息、35 次工具调用、272.4 秒；Skill 32 个 assistant 消息、46 次工具调用、230.2 秒。Skill 少 2 个 assistant 步骤（约 5.9%）和 42.3 秒（约 15.5%），但多 11 次工具调用（约 31.4%）；模型写的绘图代码从白模的 28,240 字节降到 `figure_spec.json` 的 2,598 字节（约少 90.8%）。两组核心统计均正确；白模的 `result.json` 没有 `status` 和顶层 `output_contract`，本包审计失败，Skill 组通过 figure/result/numbers，并有 26 条 `reported_numbers`、13 条 evidence、效应量、均值差/CIs、均值 [CI] 轴标签、图例和去重敏感性分析。白模的图注更长，另有行独立性假设说明；这些仍由模型按题面判断。单次、本地、非平台固定案例，不能据此声称平台分差。

### 本地同输入独立对照（旧手动路径，Iris 小案）

另用两个独立会话对同一本地 Iris 案例做了对照：一个加载本 Skill，一个不读 Skill、只读同一份案例材料。两边都生成了图件、代码、图注和结果，统计计算一致，图件都可在最终尺寸下阅读。加载 Skill 的一次还按案例 `output_contract` 在结果顶层回显 `figure_pdf`、`figure_png`、`plot_code`、`caption`，带 `status`，`audit.py result` 通过；基础组采用自己的 `deliverables` 结构，缺少这些顶层字段和 `status`，同一检查报 2 个问题。该对照只覆盖一个本地案例，未锁定完全相同的请求预算，只能作为本地流程自检，不是正式平台对照。

### 本地验证中修过的问题

- 独立执行时 Unicode 上标字体缺字，图里出现方块：已把“优先 ASCII 或 mathtext、导出后检查方块”写进 Skill 和参考文档。
- 小提琴填充盖住原始点、底部图例压住轴标签、统计文字与括号重叠：在本地案例中修过布局，并在 Skill 中加入原始点可见性、最终渲染检查的要求。
- 本地 Iris 自测图注曾把 Welch ANOVA 的 F/p 写进单因素 ANOVA 图注：已改为实际使用的 F(2,147)=49.16、p=4.49e-17；这也验证了“图注数字必须与图和检验一致”的必要。
- 相同输入重跑时 PDF 的 CreationDate 导致哈希变化：`save_figure` 固定 PDF 日期后，PDF 和 PNG 重跑均可逐字节一致。

## 复现与自查

- 结构检查：`python -B /skills/weekly-skill/scripts/sciviz.py --self-test`；`python -B /skills/weekly-skill/scripts/audit.py figure /app/output --require-dpi 300`；`python -B /skills/weekly-skill/scripts/audit.py result /app/output/result.json --case /input/case.json --out /app/output`；`python -B /skills/weekly-skill/scripts/audit.py numbers --result /app/output/result.json --caption /app/output/caption.md --pdf /app/output/figure.pdf`。
- 最小示例：`python -B /skills/weekly-skill/examples/minimal_example.py /skills/weekly-skill/examples/example_data.csv /app/work/example_out`。示例数据和输出都标为合成示例，不是正式案例结果。
- 本地脚本实测：自测约 1.5 s；三个本地案例单次运行约 2.4–2.6 s；脚本不调用网络。
- 包体：17 个 UTF-8 文本文件，总计约 168 KB，最大单文件约 45.9 KB；无 BOM、无二进制、无符号链接、无字节码缓存，低于 50 文件 / 500 KB 单文件 / 2 MB 总量上限。
- 本地检查：`skill_lint.py` 结构检查 0 errors；三个本地案例与工厂快速路径的图件、结果、尺寸和数字核对通过；最小示例的图件与结果检查通过。

## 提交边界

- 提交包只含文本文件，不含账号凭证、API Key、个人绝对路径或正式案例输出。
- 正式提交仍按用户要求先申请许可；本文件不构成提交授权。

公开作品目录见 [GITHUB_URL.txt](GITHUB_URL.txt)。
