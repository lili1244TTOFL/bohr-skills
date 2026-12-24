# 证据与演示稿 1.0

面向需要把论文讲给特定听众的研究者和执行 Agent。适用已有 PPTX 中的原生文本、普通表格、备注与基于指定版式的新增页。先通读 SKILL.md。对合并表格、复杂动画、签名、宏、公式对象、多层组合、外链和手工重排，用原生 Office 的定点操作并保留相同复核材料。不要对不可信文件启用宏或外部更新。

## 一次完整调用示例

Python 3.10 以上，第三方依赖见 requirements.txt，均为公开 PyPI 项目。优先用现成环境，允许联网的独立环境可用 python -m pip install -r "$K/requirements.txt"。以下在空工作目录执行，K 为本包绝对路径。

~~~sh
python "$K/example.py"
python "$K/deck.py" inspect example/slides.pptx > readback.json
soffice --headless --convert-to pdf --outdir example example/slides.pptx
python "$K/deck.py" seal example LibreOffice
~~~

示例输入由 example.py 创建。两种流程分别观测 12 和 9 分钟，各一次。示意输出是含一张可编辑表和讲稿的 example/slides.pptx，页标题 B took 3 min less，保留单次观测局限。PDF 与 render_check.json 由后两步生成。没有 soffice 可用已装 PowerPoint 另存同名 PDF，再以实际渲染器名 seal。此例不参与正式案例。

## 从案例到计划

1. 先读任务书、case.json、全文、补充说明和勘误。PDF 按实际页数提取并对照页面渲染，双栏、表头和脚注按原图校序。扫描页用 OCR 后回看原图，区分文件页序和印刷页码。把结论、图表和反例定位到同一行证据。正文不能只靠摘要。用环境已有工具，不把本地开发材料带入运行目录。
2. 分别 inspect 模板和原稿。size_pt 和 pt 使用磅，pt 顺序为左、上、宽、高。页序从 1 起，母版与版式索引从 0 起。fonts 为空可能沿用主题，需检查母版和真实 PDF。若是改稿，确认原稿已使用指定模板。若不是，先决定是直接修订还是按原文要求迁移到指定模板。前者保留历史对象，后者须重建映射并解释无法保留项。
3. 制作 plan.json。模板已有目标页就直接填，不调用默认空演示替换模板。纯版式文件无页时在末尾逐页给 layout。版式占位符编号和新页对象编号不一定一致，可以先按真实版式创建空页，保存独立副本并重新 inspect，再精确填槽。原稿页数超过要求时只在明确获准后用原生工具在副本删页或换序，重查隐藏页、节、页码、跳转和引用。deck.py 不暗中删页。
4. 先把最难的一页导出草稿，在投影尺寸辨读。图表趋势是否与标题相符，分母能否直接看到，备注切入能否接上前一页？处理好再铺开。用新目录构建每个版本。

~~~sh
python "$K/deck.py" inspect template.pptx > slots.json
python "$K/deck.py" build plan.json v1
~~~

所有输入路径相对执行时的工作目录或使用运行环境的绝对路径。plan.json 根字段如下。

|字段|含义|
|---|---|
|case, source, materials|原始 case.json 路径、实际编辑底本 PPTX、参与推断的论文和其他文件路径数组。分别保存哈希。|
|base_sha256, version|可选的底本校验值和必填的版本标识。多人改稿时传校验值防止基于错误版本修改。|
|slides|与原顺序相同的逐页操作数组，锁页也必须出现。|
|limits, fields|未解决的限制数组，以及原 output_contract 各键的实际结果字典，不能用字段说明替代真实交付物。|
|external_render|默认自动调用独立配置目录的 LibreOffice，并在有 pdftoppm 时生成 PNG。设 true 时由执行环境另行对实际 PPTX 导出 slides.pdf，再执行 seal。|

每页都给 role、claim、time（秒）、evidence（可复查的原文页码与表格行列、图号或章节）、basis（原值、单位、换算、结论边界）。多条主张在 basis 逐条标出对应的对象与来源。下例形状名和数字仅演示接口，实际名称用 inspect 结果。

~~~json
{"set":{"Title":"B 的单次运行少用 3 分钟","Data":[["流程","时间（分）"],["A","12"],["B","9"]],"Ref":"试运行记录，表 1"},
"notes":"看两行的时间。B 这次用时较短。每组只有一次记录，换流程之前还要同条件复测。",
"time":15,"role":"比较","claim":"本次 B 用时更短","evidence":["试运行记录 表1 第1至2行"],
"basis":"Data 两行分别取 A 12 和 B 9 分钟。标题用 12−9=3。各一次，不能代表长期平均。","why":"保留原值供复算"}
~~~

- 可修改页给 set、notes、why。set 的键为唯一形状名或形状编号（如 #4），值是普通字符串或等尺寸二维字符串数组。只写目标对象，换行继承原段落和首个文本片段样式。局部富文本强调、链接、公式或合并表不适用整框覆盖。仅改一个单词且要保留混合格式时须按原 run 精确定位。只改页内某个对象且无权改备注时省略 notes。
- 锁页给 keep 为 true 以及上述元数据，不给 set、notes 或 add。程序对未改部件用原始字节，新增页给 layout 如 [0,5]。程序按 PPTX 关系加载，复杂重排文件需额外检查原件部件名与读回顺序，避免不同页共用依赖。
- 在空闲、允许的区域新增对象可用 add 数组。每项给唯一 name 与 pt。文本再给 text、size 和可选 font。表格给 rows 二维数组。图片给 image 文件路径，等比完整置入。原生图给 chart（bar、column 或 line）、categories、series（系列名到数值数组）、axis（轴名与单位）。只用可核实数值，按原图标清零点、范围、误差线与样本量。原图有额外语义而原生图无法保留时改用完整引图或有依据的表格。新对象的位置和主题适配由执行者决定。
- 无 python-pptx 时，用环境现有 Office API 或编辑 OOXML 实际部件。沿 presentation.xml 的关系取页序，回写对应幻灯片、讲稿页和必要关系，在副本上保留无关部件。若无法生成则交可用证据映射及失败位置，不能把文字改后缀冒充 PPTX。

## 读回、修稿和交付

核验 inventory.json 原生对象、source_map.json 实际备注、diff.json 对象修改前后值、plan.json 重放计划和 render_check.json 页数、PDF 字体、未确认文字。审查每一个缺字提示，连字或空格差异可能误报。用实际预览逐页核对重叠、边距、行距、图例和母版页脚，PDF 抽字完整也可能有遮挡。必要时重新缩写或分配槽位。确认备注总时长符合要求。复查前后锁页画面、备注和 XML。把检查结果、保留项、改动原因、失败及未核实项记录在交付目录。

默认 result.json 标为 partial，实际完成复核后由执行 Agent 按原任务状态定义填写。原始契约同时留在 output_contract。核对 unfilled 和 review_required，按原字段类型补真实值，记录复核依据。自定义保留字段冲突或契约是列表时手工对照原文补齐。若需改文件名，更新所有映射和相对路径。若程序异常早退，核对文件是否实际存在，移除不存在的引用并保留错误。不要把未执行或导出失败写为成功。

回退时取 rollback 指明的原稿并核摘要。另建工作目录，用原件、完整计划和同版 deck.py 重建，比较页面文本、表格与图数据、来源和备注。版本变更先复制计划，再只修改该页操作。渲染器元数据可能改变，逐页比较画面。平台固定案例的源文件保留在原有受控环境，按任务允许范围交付引用、驱动和必要修改件。
## 只改证据表所在页

若 plan.json 恰好只有一张可改的原生表，使用 python "$K/bind.py" plan.json patch.json next.json。patch.json 顶层用 table 表示完整新二维表，其他键为同页已有的原生文本槽位名，以及可选的 notes、claim、evidence、basis、why。严禁把页码当键。工具根据原来的表自动找到唯一目标，拒绝多个目标和不同维度。修改后的 next.json 用 build 在另一空目录重建。不要省略对新表、时间、页脚和备注的复查，按实际变化同步修改全局 limits。

## 在已有页面校正一个数据点

保留原始 plan 的 case、source、version、materials 和完整 slides。把 inspect 的文件指纹写到 plan.base_sha256。修订页写 evidence、why、更新的 notes 及 patch 数组。例如，某条勘误只更改第四周读数时，在实际槽位名、旧值和证据都核实后使用下列结构。

~~~json
{"evidence":"校准记录表 2，第四周勘误","why":"同步第四周读数","notes":"校正组第四周为 3.1 mV。","patch":[
 {"slot":"Trend","series":"Adjusted","category":"Week 4","before":3.2,"after":3.1},
 {"slot":"Summary","cell":[1,1],"before":"3.2","after":"3.1"},
 {"slot":"Reading","before":"3.2","after":"3.1"}]}
~~~

每个 slot 可用唯一形状名或 #编号。表格行列从 0 开始。单段同样式文字要能唯一命中。point_edit.py 使用 python-pptx 的依赖 lxml，对照系列、类别、旧数、图表缓存及内嵌工作表，写源单元格和图表缓存。只支持单列连续数值范围和字符串类别。共享图表、外链、公式工作表、重复标签、合并单元格及跨样式段修订需要手工核实。不得用 set 同时重写该对象。若同一个数字出现在其他论断里，分别查明是否同一来源。确认输出版本的 diff.json、表格、图源、标题、讲者备注和证据均对应。
