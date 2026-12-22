---
name: cohort-to-report
description: 根据科研原始表、字典与 SQLite 实际执行多步清洗、统计检验、相关回归、查询核对、图表与可复算报告。在交付真实分析文件时使用。
---

# 从观测记录到研究结论 2.2.1

读完 /input/case.json、task.md、资源清单与实际原件。核对字段、单位、独立观测单位、数据库 schema、版本和 output_contract。任务原文优先。对表格的独立组、相关或描述任务，必须直接调用随包提供的 Study。你的工作是依据数据选择口径、写本案短驱动、读回结果并解释，工具负责复算和输出。

## 原件和异常数据的处理

Study 必须从有 case.json 的原始 input 目录直接读表。它已经会清洗和记录原值。哪怕是非 UTF-8、含非法数字、缺值、重复键或备注冲突的表，也只传原始文件名与 encoding、numeric、dedup、flags。禁止先清洗再送入 Study，禁止用 ../ 或把 work 当作 input。每个驱动只建一个 Study。缺库一律通过 s.query 或 s.reconcile，只读打开，切勿另用 sqlite3.connect 创建空库。缺列单独检查 s.raw.columns，告诉读者缺了什么以及对哪项结果有影响。缺少支持推断的样本时用 describe，保留可用数据。
## 写 run.py 并实际运行

在 /app/work 新建目录，用 input/ 指向 /input，skill/ 指向 /skills/weekly-skill。已有相对目录就直接用。output/ 必须为空。运行 python -B run.py，按实际任务将产物交至 /app/output。驱动只需以下几种调用，按需组合。两种分析都做时分别调用，且按分组列传 strata。无需自己导入绘图库、编写输出模板或再次打开标准文件写入。下例变量名须换成真实列名。

~~~python
import sys
sys.path.insert(0,'skill')
from lab import Study,fmt
s=Study('input','output','table.csv',numeric=['x','y'],dedup=None,flags=['y'],units={})
g=s.compare('group','y','screen','为什么用这个方法')
r=s.associate('x','y','screen','为什么用这个方法',ols=False,strata='group')
q=s.reconcile('db.sqlite','samples','y',group='group')
s.figure('comparison','Group','Length (unit unspecified)','Length by group')
interpretation='根据研究问题解释发现，说明什么影响外推。'
s.deliver('标题', interpretation, ['设计限制和未决事项'], 'partial' if s.gaps else 'ok', driver=__file__)
~~~

- CSV 默认 UTF-8，可传 encoding、sep、na=('',) 或 xlsx 的 sheet_name。只把测量列放 numeric，组别和标识保留字符串。单位仅在原文明示时写入 units，否则用空字典，轴用英文 unit unspecified，冲突则 unit unresolved，不换算。dedup=None 保留，'all' 按全列精确相同保留首次，列名列表按指定非空键留首次。遵循字典，不把同值自动当重复。flags 列表按去重后 1.5 IQR 只标记。s.q['flags'][列名] 含 bounds、n、records，原始数据记录号从 1 开始。逐条说明备注与重算是否一致。len(s.df) 是清洗保留行数，含缺失和非法值，**有效样本数必须取 g['n'] 或 r['n']**。s.raw 未去重。
- 分组只调一次 compare，方法 describe 只描述，welch 比均值，anova 适用齐方差，rank 比秩。只有任务要求按诊断选法才用 screen（逐组 Shapiro，超5000用 normaltest，任一 p<0.05 走秩法，否则 Levene 中位数 p<0.05 走 Welch，余下 ANOVA）。g['groups'][组名字符串] 含 n、mean、median、sd。推断成功另有 method、statistic、p、pairs。每对 left、right、mean_diff、adjusted_p，左减右。区间和效应量会自动入报告。工具会列出最大和最小均值差及校正结果。秩二列效应区间用有界差分保守同时界，区间不用于反推 Holm 检验。秩差异不直接解释成均值差。
- 关系用 associate，按问题选 pearson 或 spearman，任务要求自动判定可用 screen（任一边际正态检验 p<0.05 选秩相关）。r 有 n、method、r、ci、p。要求简单回归才开 ols=True，r['ols'] 有 slope、ci、p、r2、BP_p、hc3_ci、bands（每项 fit_diff 是该段观察均值减拟合均值）。说明单调关系与直线解释度为何不同。只有另有独立分组列才传 strata，否则省略，不能按 x 或 y 自身分层。r['strata']['rows'] 每组有 group、r、n，比较合并与组内方向。独立性由设计决定，筛查不证明假设。
- 库中核对样本数与数值列平均数用 reconcile，整体时省略 group，自动执行只读 SQL、原表同口径复算与清洗后对照。q.get('matched') 为真才说吻合。其他查询用 s.query('文件名','SELECT ...')。缺库会记录，不中断。缺列在 s.gaps 追加影响。失败结果可能没有估计字段，先读 s.gaps。
- 一次 s.figure，首参分组固定 'comparison'，关系固定 'association'。已画箱线叠点或散点，含 n 和图注。给英文短标签与标题，分组图由两轴生成标题，箱体始终为 Q1 至 Q3。已自动复算删除重复前的结果，见 s.a['comparison' 或 'association'].get('undropped')，量化变化再判断稳健性。
- 驱动以 s.deliver 结束。它自动插入完整数字首段（有效 n、各组均值、最大和最小绝对差、校正 p 与效应区间、相关及分层、回归和未去重对照），自动出表和标注。**不要另算首段、重复这些数或重新排序**。interpretation 由你结合设计和返回值写成两三句中文科学解释。讲清限制如何影响读者判断。低样本、缺失、异常或备注矛盾时交代有依据的处置，不要把缺库写成已查过库表。必要时用 fmt 引用额外指标。
- s.deliver 已生成 clean.csv、stats.json、figure.png/pdf 与 plot.py（已调 figure 时）、report.md、result.json、原件、规则、版本与复跑代码，自动填 case_id、原契约、同名文件字段、来源、变更与不确定性。只有自定义契约键才另传 fields 字典。由你依据实际完成情况选择 ok、partial 或 blocked，按题面调整。不要在 deliver 后覆盖文件。使用脚本自身作为 driver，不要嵌套代码字符串。尽量只写上面约十行的调用和必要解释。额外分析有明确任务需求才加。

## 首段和复核规则

- 驱动第二段只给研究解释，勿重复输出已有数值。不要在修订时把这次读回的数值写死到代码、解释、限制或标题。用返回对象动态取值。不要凭观测猜抽样方式或宣称独立；同一数据的 SQLite 核对不能当独立实验。matched 只指原始库和原始表，清洗后统计另计。
- 记录单位时把明确的单位同步写入 units 和轴。诊断用“方差齐性”。读回后区分 p 值改变与显著性判断改变，核对每一对再谈稳健性。避免把完全分离样本的退化 bootstrap 区间解释为总体确定。描述缺失与冲突时，先查表的列，再分开记录查不到库和缺少字段。
- 先研究问题再解释，不复述流程。使用短英文图题。只写实际分析过的内容，禁止断言未计算的趋势形状或因果。避免重复调用同一个查询。
- 分组列只是标签，独立单位应从研究设计查证。同一任务既比较组别又研究两个不同数值列时，务必在 associate 传 strata=分组列名，实际对比组内与合并关系。观测或采样设计未知就明确说未知。修订按实际返回的键取值，不能假设字段存在。每版独立运行，若改动报错就保留上一版有效成果并记录失败。

## 读回并改进

逐项检查契约的 unmapped、失败、文件、正文和图表。打开图核对点数、单位和字形。从原始记录独立复算关键数值，检查分母、重复前后、图注、区间和 SQL。改进报告首段后全新目录再跑。按 README.md 复现。64 次请求、900 秒、单次含推理 16384 token 内优先保存真实可用成果。

详见 interface.md。超出接口的配对、聚类、定制清洗、多表连接等，自写所需部分并附同等复跑证据。空表、权限、编码、除零或依赖错误要保留已完成部分，区分材料缺失、无法判断与执行失败。连导入都失败时仍写 result.json，列原始字段、来源、缺口与恢复办法。不得用预制答案、虚构数据或假定运行成功。



## 最后一次修改后复核成品

两行观测值相同但受试者编号不同时，保留两个独立样本。若去重规则有争议，对照保留与去除两套结果。沿 records.csv 从图中一个点找回原始行，核对统计表和摘要使用同一分母。方向翻转时并列报告。

这是复核示例，按当前任务选用。交付文件时，按 RECHECK.md 从任务书独立列出预期，重读最终目录。发现差异就定位到生成步骤修正并复查。保留未解决项，不用脚本代替内容判断。仅要求返回代码或指定格式时保持原输出形式。
