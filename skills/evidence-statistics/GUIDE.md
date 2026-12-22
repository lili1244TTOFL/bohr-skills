# 从一张表到可复算的判断

适用于含表头的 UTF-8 CSV、TSV 和单张 SQLite 实表。一次计划回答一个问题。输入材料始终以实际任务书、字典、修订和数据为准。主入口 SKILL.md 负责分析判断。engine.py 和 methods.py 计算，decision.py 核对门槛，brief.py 生成能直接引用的中文证据段。后两项可选。

## 最小示例

依赖见 requirements.txt，软件包来源为公开 PyPI。优先用现有环境，具备安装条件时执行 python -m pip install -r "$K/requirements.txt"。在空工作目录运行以下命令，K 是本包绝对路径。

~~~sh
K=/skills/weekly-skill
python "$K/engine.py" inspect "$K/demo.csv"
python "$K/engine.py" run "$K/demo.json" first
python "$K/decision.py" first/result.json 1
python "$K/brief.py" first 1 > evidence.md
python first/engine.py run first/replay.json second
~~~

示例数据为六个独立对象的模拟计时，id 唯一。before 与 after 是前后用时，秒，无缺失码。问题是平均增加是否至少一秒。每行后减前为 2、2、3、3、4、4。示意输出为配对均差 3 秒，样本 SD 约 0.8944，t(5) 约 8.216，双侧 95% 均差区间 [2.061, 3.939] 秒。按配对 t 的假设，区间整体高于一秒。六次配对很少且差值有并列，精度依赖模型，不能从均差推出每次都至少增加一秒。示例仅供接口验算。复跑比对 analysis、sensitivity、flag_counts 和有效行键，输入文件名、日志及图像元数据可能不同。


## 计划与证据

文件位置相对计划文件或为运行环境绝对路径。临时目录与交付目录分开。CSV 默认不把 NA 字样视为缺失，避免误删类别。SQLite 先 inspect 文件，再 inspect 文件 表名，核对 DDL、PRAGMA、行数、样例及存储类型。SQL 仅读实表，值筛选或多表连接另存显式参数化 SQL。需要稳定行定位时使用业务键，SQLite 未排序查询的返回序号只定位本次快照。

~~~json
{
  "case_id":"example-groups",
  "file":"study.csv","mirror":{"file":"study.sqlite","table":"measurements"},
  "numeric_mirror":["response"],"kind":"groups","group":"arm","order":["B","A"],
  "method":"welch","y":"response","unit":"ms","unit_source":"dictionary, response",
  "key":["id"],"missing":{"response":["NA","-999"]},
  "dates":["visit"],"date_format":"%Y-%m-%d","seed":2718,"B":2000,"copy_inputs":true
}
~~~

上面是字段示意，实际调用应替换为本案例内容。只传适用字段。若以数据库为主源，在顶层写 file 与 table，将快照作为 mirror。镜像核对要求同列名，行次不限，保留出现次数。声明为 numeric_mirror 的数值字段及分析数值以 12 位有效数字比对，其他字段按文本，空字符串和 NULL 在此比对中等价。精度、空值含义、编码或字段映射另有要求时，先逐项核对并保存转换脚本及前后计数。不得将 ID 当浮点数。遇到整库多表或敏感输入时不复制无关数据。

|字段|选择与限制|
|---|---|
|case_id、file、y、unit、unit_source|从案例实取标识、文件、结局、单位和出处。统一尺度有明文依据但缺少物理单位时，可注明只在原始刻度内比较。混合单位另做有依据的换算并核对。|
|kind=groups|group 为分组，类别按首次出现顺序，建议显式 order 字符串数组。method 可取 welch、rank、describe。每个计划内所有两两比较构成一个族，跨结局或预定少数组合须另按题面重新组族。|
|kind=paired|每行必须是同一单位的一次配对，key 为标识列数组，差值 y−x，同量纲。长表先检查每个 ID 与时点是否唯一，按键对齐后保留未配对侧，不能直接依行序相减。|
|kind=linear|x 为连续特征，x_unit 必填。可传 cluster 字段数组和 levels 两个数值。前者用于聚类标准误，两者同时使用时还给出两个水平交集的键内差，以后减前。核实键的精度、缺测与样本覆盖。|
|missing、dates、allowed|缺失码按列指定。空值、空白、无法解析的数值和无穷值分开记录。日期解析错误只标记。若时间决定入组，须另按病例定义处理。allowed 为列到闭区间 [最小,最大]，越界先暂停。|
|key、dedup、dedup_basis|key 定义单行身份；若同人复测，单独的人号并非行键。全同默认保留。确认原样重复导出才用 dedup=true 并填依据，仅保留第一次。冲突键暂停核查。|
|B、seed、copy_inputs|B 为按组有放回重采样次数，100–50000，默认2000；随机种子默认2718。copy_inputs 默认 false。题目要求快照且准许复制时设 true，保留复跑用相对路径，否则保存原件受控位置、哈希和恢复方法。|

## 推断口径

- 通过 flags.csv 的 __row 按本次原始数据次序从1定位，不含表头。eligible.csv 是满足字段条件的行。若状态 partial，其行数只表示初筛合格，不能宣称已进入推断。排除数按行取并集，标记数可重叠。输出样本 SD（分母 n−1）、线性插值分位数、校正样本偏度及超额峰度。IQR 标记以 Q1−1.5IQR 和 Q3+1.5IQR 为界，分组内或配对差值上计算；回归另查自变量。不能据此断定数据错误。
- 独立均值用 Welch F、Welch t 和 Satterthwaite 自由度。双侧 p 乘族内比较数并截至1，家族区间用每对 α=0.05/比较数。普通 ci95 为点态。均差是主要原单位效应。Hedges g 用合并样本 SD 和近似小样本修正，仅辅助描述。样本 η² 为组间平方和/总平方和，按组重采样的百分位区间独立于 Welch F。主效应与补充效应不要混用区间。
- rank 用 Kruskal–Wallis 和成对 Mann–Whitney，优势概率按并列计半，区间为点态分层 bootstrap。形状不同不能解释为中位数差。小样本有并列时按题目另作置换。配对 t 用完整差值，dz 为均差/差值 SD。符号检验只用非零差，回答正负是否均衡。均值区间均基于相应 t 近似，不是观测范围。
- 线性模型含截距，按行最小二乘。无簇用 HC3，声明簇时按键用 CR1，参考自由度为簇数减1。聚类少时渐近近似可能不可靠。Pearson、Spearman 是补充关联量，不能用来推断因果。描述部分的 mean_ci95 是按行独立的普通区间，不用于聚类推断。键内对照先在各键各水平取均值，再将完整键视为独立单位。一次改变一项处理检查敏感性，不能把去标记后的样本当作主样本。

## 生成短报告

对 Welch、配对、带交集估计的线性分析，可从结果目录导出工具表。

~~~sh
python "$K/decision.py" first/result.json 1 > decisions.json
python "$K/brief.py" first 1 > evidence.md
~~~

数字参数是事先规定的最低原单位差。没有门槛时省略 brief.py 的数字参数，跳过 decision.py。只在有明确目标总数的等权配对问题、且所有未纳入单位都属缺差值时，另加一个整数 N，须大于有效对数。由量纲和方向核实门槛；不适用于比例、非劣界或相反方向的上限。decision.py 给出两种方向，brief.py 在有门槛的分组情形按正向差展示，题面规定方向时回用相应行。表格数值显示约四位有效数字，门槛比较使用未舍入值。极近边界回查原精度。在表前补研究判断、假设适用性、复核顺序和未决问题。对照敏感性明细，不要从表中省略的比较推断结果。

## 复核和恢复

每个结果目录独立创建。保存日志和 plan.json、result.json、flags.csv、eligible.csv、diagnostics.png、代码、适用时的 block_means.csv 和复跑输入。另保存报告和生成报告所需的 brief.py、decision.py、依赖及原始字典。每次变更记录旧值、新值、影响的分母与理由。核对实际输出与 output_contract 的名称、类型、路径和层级。若合同有额外文件，依题创建，不能以本工具输出代替。

脚本 ok 仅表示所请求计算完成，科学结论由执行 Agent 核实。partial 保留描述或部分结果，检查 limitations；failed 返回非零退出码，查 error 和实际文件。无法解析计划、只读查询失败、空源、缺列时修正输入或表名并用新目录运行。量纲或键冲突、镜像不一致、范围越界、有效率低于60%会暂停，60%是工具的复核提醒，不是普适统计界限。零方差、过小样本、无重叠等查看对应 limit。未安装依赖时先记录环境与缺项。若诊断图文字缺字或分组过多，换已安装字体或分面重绘再审查。

超出接口时在副本里写最短的专用分析，并保存调用和复算。例如列联表先列分母、观测频数和期望频数，满足条件才用卡方，稀疏二乘二表用 Fisher，预先确定参照组与风险差或比值及相应区间。调整模型在设计矩阵里注明编码及参考水平，核对秩、残差、影响点和缺失，按设计选择稳健协方差。不能用未调整斜率假冒调整效应。计算结果需能从独立脚本或解析公式复核。每次升级维护时复跑示例和相关失败样本。
配对差的双侧符号检验只统计非零差，原始配对数和零差数另报。独立配对且零假设下正负等可能时，可用它复核变化方向。六对均增加同一数值时，双侧符号检验 p=0.03125，配对 t 检验因差值无变异无法计算。不要把方向证据当作均值区间或替代预先指定的主检验。
