# 证据基础与规则来源

本文件记录改进本 Skill 时参考的公开研究、期刊规范和一个配色来源，以及每条结论在本 Skill 中的落点。执行时不必通读本文件；需要核对某条默认口径的依据时再查。正式评分和同输入对照由平台完成，文献不替代本地实测或平台分数。

## 1 来源与提取的规则

| 来源 | 可核对要点 | 本 Skill 中的落点 |
|-|-|-|
| Rougier, Droettboom, Bourne (2014), *Ten Simple Rules for Better Figures*, PLOS Computational Biology 10(9): e1003833，[DOI](https://doi.org/10.1371/journal.pcbi.1003833) | 先明确读者和要传达的信息；图注不可缺少；不要信任库的默认设置；颜色按数据类型选择；避免误导和 chartjunk；信息优先于美观；按载体调整图 | `SKILL.md` §4 第 3、6 步与 §5；`references/chart_choice.md`；`references/annotation_and_caption.md`；`references/export_and_readability.md`；`scripts/sciviz.py` 的显式样式 |
| Weissgerber, Milic, Winham, Garovic (2015), *Beyond Bar and Line Graphs: Time for a New Data Presentation Paradigm*, PLOS Biology 13(4): e1002128，[DOI](https://doi.org/10.1371/journal.pbio.1002128) | 条形图和线图汇总均值与 SE/SD 会隐藏数据分布、离群值和配对结构；SE 在不同样本量下会夸大视觉差异；小样本应优先展示完整原始数据（散点、箱线图、直方图等） | `SKILL.md` §5；`references/chart_choice.md` 的分布、配对和小样本规则；原始点可见性检查 |
| Cumming, Fidler, Vaux (2007), *Error bars in experimental biology*, Journal of Cell Biology 177(1): 7–11，[DOI](https://doi.org/10.1083/jcb.200611141) | 误差线可能表示置信区间、标准误、标准差或其他量；不同类型含义不同，图注必须说明；`n` 和误差线类型要一起报告；不把误差线误读为个体范围 | `SKILL.md` §5 误差线条；`references/annotation_and_caption.md` §2–3；本地图注中的 CI/SD/SEM 定义 |
| Allen et al. (2019, 版本 2 于 2021), *Raincloud plots: a multi-platform tool for robust data visualization*, Wellcome Open Research 4:63，[DOI](https://doi.org/10.12688/wellcomeopenres.15191.2) | 把原始点、分布和汇总统计放在同一图中可减少汇总图造成的误读；雨云图在极端多的重复测量或密集数据下也会变得难读，应按数据选择 | `references/chart_choice.md` 的“分布与小样本”行；`SKILL.md` §5 的原始点优先规则；不强制所有数据都用雨云图 |
| Wilke (2019), *Fundamentals of Data Visualization*, [在线全文](https://clauswilke.com/dataviz/) | 比例墨迹：线性轴上的柱从 0 开始，对数轴上的柱表示比值、从 1 开始；不要用面积、角度或 3D 夸大差异；重叠点用透明度/抖动/分箱；颜色之外用冗余编码；图例顺序与视觉顺序一致；直接标注可减少图例负担；用分面处理多组；区分数据探索和展示 | `SKILL.md` §5；`references/chart_choice.md` 的编码、图例、分面、对数轴规则；`references/export_and_readability.md` §2 |
| Cleveland & McGill (1984), *Graphical Perception: Theory, Experimentation, and Application to the Development of Graphical Methods*, Journal of the American Statistical Association 79(387): 531–554，[DOI](https://doi.org/10.1080/01621459.1984.10478057) | 人对位置和长度差异的判断通常比对角度、面积更准确，这支持优先使用位置/长度编码、慎用饼图和面积编码 | `references/chart_choice.md` 的视觉编码表；`SKILL.md` §5 图型选择规则 |
| PLOS ONE, *Figures* 指南，[页面](https://journals.plos.org/plosone/s/figures) | 作为期刊规格示例：300–600 dpi、图内文字 8–12 pt、宽度 789–2250 px（300 dpi）、高度上限、文件大小上限、RGB/灰度、海报图注可脱离正文；不同期刊规格不同，以题目指定为准 | `references/export_and_readability.md` §1、§3；`SKILL.md` §5 导出默认值与题面优先原则 |
| Okabe-Ito 色觉友好配色，见 R 包 `see` 的 [scale_color_okabeito](https://search.r-project.org/CRAN/refmans/see/html/scale_color_okabeito.html) | 使用色觉友好的分类色，并配合形状、线型或直接标签，避免只靠颜色区分 | `scripts/sciviz.py` 的 `PALETTE`、`MARKERS`、`LINESTYLES`；`references/export_and_readability.md` §2 |
| Wickham (2010), *A Layered Grammar of Graphics*, Journal of Computational and Graphical Statistics 19(1): 3–28，[DOI](https://doi.org/10.1198/jcgs.2009.07098) | 图可由数据、映射、几何、统计、坐标和分面等层组成；把选择与渲染分离，可以提高复用和可检查性 | `scripts/figure_factory.py` 是对这一思想的简化实现：模型写数据角色和统计选择，确定性脚本负责渲染；边界见 `references/figure_factory.md` |
| Nuijten & Polanin (2020), *“statcheck”: Automatically detect statistical reporting inconsistencies to increase reproducibility of meta-analyses*, Research Synthesis Methods 11(5): 574–579，[DOI](https://doi.org/10.1002/jrsm.1408) | 报告中的统计量可由同一规则核对；报告不一致值得单独发现和修正 | `reported_numbers` 与 `audit.py numbers` 的声明数字/图注/PDF 核对；它只核对声明值，不替代从源数据重算 |
| Thabane et al. (2013), *A tutorial on sensitivity analyses in clinical trials: the what, why, when and how*, BMC Medical Research Methodology 13:92，[DOI](https://doi.org/10.1186/1471-2288-13-92) | 敏感性分析用来检验结果对分析选择/数据处理的稳健性；应与主分析并列报告，不能替代主分析 | `figure_factory` 的重复行去除敏感性分析（`sensitivity` 字段和图注）；主分析不删行 |

## 2 从证据到可执行规则的改动

| 研究建议 | 本 Skill 的具体做法 | 怎么核对 |
|-|-|-|
| 小样本展示全部数据，不用汇总图代替分布 | 图型表把散点/箱线/小提琴/雨云放在分布图首选，并明确“只画均值柱不给分布”不推荐；流程要求在图中显示原始点和 n | 看最终图是否有原始点；看 `result.json` 的 n 与 `figure_data.csv` |
| 误差线必须说明含义 | 图注和 `result.json` 必须写 SD、SEM 或 95% CI 及其计算方式、n；n=1 不画误差线 | `audit.py result` 检查字段；模型对读图注与实际图 |
| 避免比例墨迹错误 | 线性柱从 0；对数柱从 1；不截断柱的视觉长度；不以面积/3D/饼图夸大差异 | `SKILL.md` §5；`chart_choice.md` 反例表 |
| 冗余编码与直接标注 | 类别同时用颜色和形状，线图考虑线型/直接标签；图例顺序匹配数据顺序 | 灰度预览、图例对照、最终 PNG 目视 |
| 不要信任默认风格 | `sciviz.apply_style()` 设置字号、线宽、脊柱、配色、PDF 字体嵌入；导出时记录版本 | `sciviz.py --self-test`；PDF 字体流检查 |
| 论文级导出规格因期刊而异 | 默认只给 300 dpi PDF+PNG 与 85/170 mm 参考；题目给出期刊或尺寸时逐项覆盖默认值 | 读取 `task.md`/`case.json`；`audit.py figure --require-dpi` |
| 可复跑与版本记录 | `plot.py` 从原始数据重算；固定抖动种子和 PDF 日期；`save_figure` 返回 Python/库版本；保存 `figure_data.csv` 供逐元素回查 | 干净目录重跑；哈希比较；`result.json` 的 `evidence`/`export` |
| 模型选择与渲染分离 | 匹配 `group_summary`/`scatter` 时，模型写 JSON spec 选择图型、统计和标签；`figure_factory.py` 只执行渲染、统计计算和数字登记；不匹配时回退手工绘图 | `figure_factory.py` 的三例本地运行；检查 spec、图件、`figure_data.csv` 与 `result.json` 的数值一致 |

## 3 适用边界

- 以上是公开研究支持的做法和默认口径；题目指定图型、统计、期刊或输出契约时以题目为准，不能拿文献压过题目。
- 小样本展示全部数据不等于所有情况都要用雨云图；数据极多或面板太密时，应根据可读性选择分面、密度、箱线或透明点，按 `chart_choice.md` 判断。
- PLOS ONE 的具体数字只是期刊示例，不是本题的通用硬性规则，也不是本 Skill 对每个平台的强制要求。
- 本地自测使用公开 UCI 数据和自建任务；这些文献支持的是规则选择，并不能代替平台在固定案例上的正式对照。
- `figure_factory.py` 只实现 `group_summary` 和 `scatter`；Wickham 的完整分层语法、其他图型和高级统计不在此实现的覆盖范围内，遇到不匹配任务必须回退手写。
