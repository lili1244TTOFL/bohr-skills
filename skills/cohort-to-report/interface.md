# 详细接口 2.2.1

入口调用 s.compare(group,y,method,reason) 和 s.associate(x,y,method,reason,ols=False,strata=None)，默认分析键分别为 comparison 和 association，底层都调用 measure。默认用 s.deliver(title,interpretation,limits,status,driver=__file__) 拼合实算事实与模型解释，随后调用 finish。自定义分析可直接调用下列底层接口。示例中的自定义键 assoc 仅在用户显式选用时才存在。

- Study(src,out,file,numeric=(),dedup=None,flags=(),units=None,encoding='utf-8-sig',na=('',),**read_options)。文件名相对 src。CSV、TSV 用 sep，xlsx 指定 sheet_name。numeric 只列测量值，分组标签默认字符串。按字典指定空值码，0 和 999 无依据不置空。dedup=None 保留，'all' 按原始列值完全相同保留首次，列名列表按非缺失键保留首次。先有依据再删，同值可能是独立重复。flags 列名列表按去重后全体有效值 1.5 IQR 标记保留。s.raw 为类型转换后未去重表，s.df 为清洗表，索引是从 1 起原数据记录号。s.q 含 missing、invalid、removed、flags（各列 bounds、n、records）。原始字符串见 raw/ 快照。冲突单位按未知保留数值，图表不标任一候选单位，写明矛盾与确认办法。比较备注与独立判定。
- s.measure(key,kind,x,y,method,reason,ols=False) 返回本次主结果 d，key 用唯一英文标识符。去重时自动在未去重表复算，见 s.a[key]['undropped']，与 main 同结构。失败返回空字典或含 gap，详见 s.gaps。不要强取不存在的键。fmt 数值或区间转 5 位有效数字。输入独立性要从设计判断，配对/重复测量/聚类不可当独立组。
- groups 的 x 是组别，y 是数值。关心均值差可用 welch，方差齐且适用时 anova，比较秩用 rank，只描述用 describe。仅当任务要求诊断分流才用 screen（逐组 Shapiro，超过5000用 normaltest，任一 p<0.05 用秩法，否则按中位数 Levene p<0.05 选 Welch，余下 ANOVA）。这只是筛查，不能证明假设。d['groups'][组名字符串] 有 n,mean,median,sd,q,mean_ci；推断成功还有 method,statistic,p,pairs。ANOVA/Tukey–Kramer 和 Welch/Games–Howell 有 descriptive_eta2，pairs 各项 left,right,mean_diff,adjusted_p,simultaneous_mean_ci。Kruskal–Wallis 有 epsilon2，Mann–Whitney + Holm 的 pairs 另有 rank_biserial,simultaneous_rank_ci。所有差值均左减右。正文指出差异落在哪两组，给量纲、区间和校正 p，说明最接近的组是否仍可区分；秩检验不直接推断均值或中位数。小样本说明区间不稳定。
- relation 方法 pearson、spearman 或按任务用 screen（任一边际正态检验 p<0.05 选 Spearman，否则 Pearson）。d 有 n,method,r,p,ci；ols=True 另有 d['ols'] 的 slope,ci,intercept,r2,p,residual,BP_p,hc3_ci。先看散点、并列与曲率。区分秩趋势和线性解释度，比较两种斜率区间，结合残差和分层解释为何不能外推，避免因果推断。若组别可能混杂，对同时有分组和相关的任务，调用 rows=s.by_group('assoc','分组列名')，返回每组含 group、n、r、records 的字典列表。与总体方向对照，说明合并相关能否代表组内。精确指定的检验、公式、置信度优先，超出接口自行实现。
- s.query(file,sql,expected=None) 只读 SELECT，返回含 rows, count 的字典或 error。expected 传列名与排序一致的独立 DataFrame。分组键需与 SQL 类型对齐。核对同口径后再解释清洗前后差异。缺库缺列不要改查其他表。仅有数据库时先只读查表到工作目录，连同 case、原库、SQL 与来源映射保留。跨表先分别核验键唯一性、未匹配数、连接前后基数和单位，再组装分析表。
- s.figure(key,xlabel,ylabel,title) 画主分析一次。分组箱线叠原始点，小组仅点；关系散点，已拟合时附直线，离散 x 附各水平均值。标签避免缺字，可用英文；未知单位明确标未定。需要其他图或文件时直接扩展 run.py。图数据、PNG、PDF、独立 plot.py 自动交付。
- s.finish(title,summary,limits,status,fields=None,driver='run.py')。summary 写完整发现段，用真实返回值动态插入关键数字、方向和边界，别把结论留给读者拼。limits 是字符串列表。默认产生 clean.csv、quality.json、records.csv、decisions.csv、stats.json、report.md、result.json 和复跑代码。原始 output_contract 全量保留，自动映射已有同名文件。对其他契约键用 fields 字典逐个填实际内容，包括嵌套字段，必要时生成指定路径，禁止填描述占位。状态由你判定，未完成先 partial，可用成果都有且无实质缺口再 ok，受阻写 blocked，题面指定枚举优先。自定义失败追加 s.gaps，不能把空查询当作 0 值。

只在材料明示时填写单位，禁止自行猜测。清洗、诊断和图件已有专节，首段不要复制流程。首句写最大实质差异或主要关系、强度与范围，接着用关键对照说明哪些推断不成立。仅描述时调用 s.measure('desc','groups','组别列','观测列','describe','依据')。没有库也可以直接 s.query，它会记录查询失败并保留其他结果。

## 执行前确认驱动已用 from lab import Study 和 s.deliver 或 s.finish，再读回成品

1. 只读成品，开头能否回答研究问题？清洗前后估计和结论是否稳定？哪个对照最能改变解释？用结果改写首段。记录方法选择、版本差异、依据位置、允许范围、反证与待确认事项。所有科学判断由执行者结合任务作出。
2. 打开图检查单位、点数、误差与可读性。按原记录重算一个关键差值，核对表、图、正文、result.json 和统计结果。检查未映射字段 unmapped、缺失文件、状态、分母、严格 JSON、变更和来源。复跑按 README.md。按案例约束限制交付文件与快照。
3. 每案 64 次请求、900 秒、每次含推理 16384 token。先跑首版保存可用部分，再读回改进。空表、列缺失、编码、权限、除零或依赖失败时分开记录材料缺失、无法判断、执行错误。捕获失败保留已完成步骤，修复后新目录重跑。连导入都失败时手写含 case_id、原契约各字段、具体状态、来源、缺口与恢复办法的 result.json。禁止虚构运行与观测。
