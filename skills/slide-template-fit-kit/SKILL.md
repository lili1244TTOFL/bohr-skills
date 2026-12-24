---
name: slide-template-fit-kit
description: 适用于学术演示稿的模板套用与格式适配任务：读取 /input/case.json、task.md、真实 .pptx 模板与起始稿，检查母版、版式、占位符、主题字体与颜色，把内容迁入模板并处理文本框溢出、图片等比适配、字体颜色、页脚页码与批量一致性，导出 PDF/PNG 逐页核对，交付可编辑 pptx、页级证据与 result.json；不编造研究内容，不改非目标对象。
---

# 学术 PPT 模板与格式适配

## 迁移先核对容易丢失的对象

对起始稿先按页列出标题、各栏、图表、表格、组和备注，再匹配目标版式。对照页序、图号和讲解顺序后，再运行迁移。不同版式下，普通标题与居中标题可互转，正文槽只匹配一次。两栏要合在一起时，按语义指定目标槽到来源槽的顺序，例如 `"source_slots":{"1":["1","2"]}`。保持两栏对比更易读时选双栏版式。合并后复查段落层级及文字溢出。

本地图表、工作簿与纯矢量组合可直接迁移。想让图落在模板预留区域时，在该页写 `"object_targets":{"原图名称":{"box_in":[0.8,1.6,6.4,4.1]}}`，或用 `{"placeholder":1}` 指定空槽的边界。坐标单位为英寸。核对图例、轴单位、系列顺序、组合内部关系、备注及输出页。查看 build_report.json 的 native、text_mapping、dropped 和 warnings，逐项处理缺失后重跑。

## 1 用途

把已有学术材料或起始演示稿，套进指定的真实 `.pptx` 模板，在模板的母版、版式与占位符约束内重新安排页面；处理版式约束、字体颜色、图表适配与批量一致性，并交付可编辑演示、真实导出件、页级证据与版本记录。

| 项 | 内容 |
|---|---|
| 输入 | `/input/case.json`、`task.md`、真实模板 `.pptx`、起始演示稿（如案例要求改编）、论文/材料、图片/表格、字体与讲述要求 |
| 成品 | 可编辑 `.pptx`、真实导出的 PDF/PNG 预览、页级证据映射、渲染与版本记录、`/app/output/result.json` |
| 不做什么 | 不编造论文数据或结论，不改非目标图形与关系，不把整页做成截图冒充可编辑，不伪造对照或基准成绩 |

## 2 适用条件

| 适合 | 不适合 |
|---|---|
| 有真实模板（母版/版式/占位符可查），需要新建、迁移或改编学术演示 | 没有模板也没有编辑接口，只能生成图片 |
| 需要处理标题过长、文本框溢出、多图并排、跨页字号/位置一致 | 需要自行生成新的科学结论或实验数据 |
| 需要图表等比缩放、保留坐标轴/图例、统一图号与引用 | 需要复杂动画、交互式仪表盘或视频嵌入，案例未要求 |
| 需要导出 PDF/PNG 并与 pptx 逐页核对 | 只有加密或损坏且无法读取的源文件，且没有替代材料 |

## 3 调用

平台形态：从 `/skills/weekly-skill` 读本 Skill，输入在 `/input`，中间文件写 `/app/work`，成品写 `/app/output`。

```powershell
python -B /skills/weekly-skill/scripts/case_scan.py --input /input --out /app/work/case_summary.json
python -B /skills/weekly-skill/scripts/pptx_inspect.py /input/template.pptx --out /app/work/template_inspect.json
python -B /skills/weekly-skill/scripts/pptx_inspect.py /input/start.pptx --out /app/work/source_inspect.json
python -B /skills/weekly-skill/scripts/plan_validate.py --plan /app/work/plan.json --case-root /input --report /app/work/plan_validation.json
python -B /skills/weekly-skill/scripts/template_build.py --plan /app/work/plan.json --case-root /input --out /app/output/talk.pptx --report /app/work/build_report.json
python -B /skills/weekly-skill/scripts/pptx_inspect.py /app/output/talk.pptx --out /app/work/deck_inspect.json
python -B /skills/weekly-skill/scripts/layout_lint.py --inspect /app/work/deck_inspect.json --out /app/work/layout_lint.json
bash /skills/weekly-skill/scripts/render_deck.sh /app/output/talk.pptx /app/output/preview 150
python -B /skills/weekly-skill/scripts/export_check.py --pptx /app/output/talk.pptx --export-dir /app/output/preview --out /app/work/export_check.json
python -B /skills/weekly-skill/scripts/result_build.py --case /input/case.json --case-root /input --out-dir /app/output --work-dir /app/work --plan /app/work/plan.json --export-dir /app/output/preview
python -B /skills/weekly-skill/scripts/selfcheck.py --root /skills/weekly-skill
```

本地形态：把 `/input`、`/app/work`、`/app/output` 换成实际目录，把 `/skills/weekly-skill` 换成包根。只改已有稿时用 `scripts/deck_edit.py inspect/apply`；渲染器用平台 `office-renderer` 或运行环境自带的演示软件接口，替代命令见 `RUN.md` 与 `rules/export_render.md`。`scripts/common.py` 是共用模块，不单独运行。

开始前按需读六份规则：`rules/template_mapping.md`（模板套用/继承）、`rules/layout_fit.md`（版式约束/字号阶梯）、`rules/fonts_colors.md`（字体颜色/缺失回退）、`rules/chart_adapt.md`（图表适配/图号引用）、`rules/export_render.md`（导出渲染/逐页核对）、`rules/evidence_result.md`（页级证据/result.json）。`templates/plan_build.example.json`、`plan_migrate.example.json`、`contract_map.example.json`、`evidence.example.json`、`change_log.example.json`、`render_record.example.json` 只是形状示例，必须换成当前案例的真实值；`RUN.md` 是最小调用示例与操作顺序。

## 4 流程

| 步 | 谁做 | 做什么 | 产物 |
|---|---|---|---|
| 1 | 执行模型 | 读 `/input/case.json`、`task.md` 和实际材料；跑 `case_scan.py` 列文件与候选要求字段 | `work/case_summary.json` |
| 2 | 脚本 + 执行模型 | 用 `pptx_inspect.py` 分别读模板与起始稿：母版、版式、占位符（type/idx/box）、主题字体颜色、页数、图片/表/图、越界与比例问题 | `work/template_inspect.json`、`work/source_inspect.json` |
| 3 | 执行模型 | 定`模板套用`策略（新建/迁移/只改字）与页序；写 `plan.json`：每页版式、标题/正文/占位符、图片/表格、备注、页数/时长/语言约束、证据来源 | `work/plan.json` |
| 4 | 脚本 + 执行模型 | 跑 `plan_validate.py`；修掉版式不存在、页数不符、图片缺失、占位符不存在、源页越界、路径越界 | `work/plan_validation.json` |
| 5 | 脚本 | 跑 `template_build.py`（`build`/`migrate`）或 `deck_edit.py apply`；把内容写入真实模板/起始稿，保留可编辑文本/表格/图片与备注；记录 `dropped` | `/app/output/talk.pptx`、`work/build_report.json` |
| 6 | 脚本 + 执行模型 | 回读成品 `pptx_inspect.py` + `layout_lint.py`；查文本溢出、字号过小、越界、图片拉伸、同版式标题不一致、页脚页码不一致 | `work/deck_inspect.json`、`work/layout_lint.json` |
| 7 | 执行模型 + 渲染器 | 用平台 `office-renderer` 或 `render_deck.sh`/Office 自动化导出 PDF/PNG；**逐页打开 PNG** 检查截断、遮挡、字体替换、图片丢失、备注与页脚 | `/app/output/preview/` |
| 8 | 脚本 + 执行模型 | 跑 `export_check.py`；把实际渲染器、字体替换、检查过的页码写入 `render_record.json` | `work/export_check.json`、`render_record.json` |
| 9 | 执行模型 | 写 `evidence.json`（每页来源/主张/模板版式/可接受范围/不确定性）、`change_log.json`、`contract_map.json`；把 evidence/change_log/render_record 复制到 `/app/output` | `work/*.json`、`/app/output/evidence.json` 等 |
| 10 | 脚本 | 跑 `result_build.py`；状态由真实检查推导，模型不能把失败写成 `success`；再回读 `result.json` 与产物 | `/app/output/result.json` |

判断归执行模型：内容是否与源材料一致、哪页该用什么版式、文字怎么压缩、图表选哪张、字体替换是否可接受、导出图是否真清楚。脚本只做结构盘点、模板写入、度量估计、比对与合并，不替模型判断科学含义。

## 5 判定口径

题面评分维度与机制对应：

| 评分维度（分值） | 评分点 | 机制 | 落点 |
|---|---|---|---|
| 实际效果（40） | 任务完成度 15、结果正确性 15、结果完整性 5、结果可核验性 5 | 真实模板套用（母版/版式/占位符继承可查）；页内文字/数字/图号与源材料一致；图表对应；导出与 pptx 一致；封面到结论页型与六要素覆盖；源文件/模板/导出件/逐页偏差可复跑 | `pptx_inspect.py`、`layout_lint.py`、`export_check.py`、`evidence.json`、`change_log.json` |
| 使用增益（25） | 质量增益 15、效率增益 5、增益可验证性 5 | 同一输入/模板/环境下比基础 Agent 更稳；减少返工页数与人工核对；保留对照可复跑记录（对照由平台提供或生成，参赛者不编造） | 本地自测记录、`change_log.json`、`evidence.json`（只写实际做过的验证） |
| 创新增益（15） | 新增能力 5、方法改进 5、创新证据 5 | 模板结构抽取、占位符继承与替代、字号阶梯、图片等比策略、整册一致性检查、页级证据 | `pptx_inspect.py`、`template_build.py`、`layout_lint.py`、`export_check.py` |
| 可靠体验（10） | 调用与易用性 3、运行稳定性 4、异常处理 3 | 一条命令链可跑；跨模板/页数/字体环境重复运行；缺版式、缺占位符、溢出、字体缺失、图失效、导出失败的识别与处置 | `SKILL.md`、`RUN.md`、脚本错误码、`gaps`/`limits` |
| 生态贡献（10） | 文档完整性 3、资源可复用性 4、分享推广价值 3 | 模板准备规范、参数、导出设置、字体要求、限制与维护信息；脚本/模板/规则可被他人直接复用 | `SKILL.md`、`RUN.md`、`rules/`、`templates/` |

题面五个突破方向与机制：

| 方向 | 机制 | 落点 |
|---|---|---|
| 模板套用 | 读真实母版/版式/占位符；按真实 `slide_layouts` 新建或逐页迁移；保留主题字体与主题色；占位符缺失时替代并记录 | `template_mapping.md`、`template_build.py` |
| 版式约束 | 固定版心；溢出时先压缩文字/拆页/换版式，再降字号；字号与间距阶梯；跨页一致 | `layout_fit.md`、`layout_lint.py` |
| 字体颜色 | 主题字体/颜色继承；中英搭配；缺失检测与回退记录；对比度 | `fonts_colors.md`、`export_check.py` |
| 图表适配 | 等比缩放/受控裁切；保留坐标轴/图例；图号与引用一致；矢/位图混排 | `chart_adapt.md`、`pptx_inspect.py`、`layout_lint.py` |
| 批量一致性 | 整册页脚、页码、标题位置、留白与字号层级统一；处理后校验文件完整性与导出 | `layout_lint.py`、`export_check.py` |
| 导出渲染（横切） | pptx 与 PDF/PNG 页数、字体、图片、备注一致性；导出失败与字体替换记录 | `export_render.md`、`export_check.py` |

本包自定阈值（不是题面给的数字，可在 `--config` 或参数覆盖）：正文 ≥ 12 pt、标题 ≥ 18 pt、注释/出处 ≥ 9 pt、绝对下限 8 pt；同版式标题字号差 ≤ 1 pt、标题位置差 ≤ 0.25 in；图片比例容差 2%；行高按 1.2 估算容量；边缘安全距 0.1 in。`layout_lint.py` 的溢出是度量估计，必须再看真实导出图确认。

## 6 输出契约

`/app/output/result.json`：

| 字段 | 内容 |
|---|---|
| `case_id` | 与 `/input/case.json` 一致 |
| 每个 `output_contract` 字段 | 字段名原样写在顶层，值为路径或内联对象 |
| `status` | `success`、`partial`、`blocked`、`undetermined` 或 `refused` |
| `deliverables` | 可编辑 pptx、PDF/PNG、证据、修改记录、渲染记录、检查文件与是否存在 |
| `gaps` | 缺什么、为什么、影响哪项 |
| `limits` / `uncertainty` | 工具、字体、未验证项与不确定性 |
| `checks` | 页数、版式错误/警告、导出错误/警告、备注数、图片/表/图数 |
| `evidence` | `unit` 与逐页 `items`（`slide`、`claim`、`source_ref`、`template`、`status`、`note`） |
| `evidence_unit` | `slide:<index> layout:<name> | source:<file>#<page/section/figure> | template:<layout>` |
| `change_log` | 每次换版式/改字/换图/缩字号/裁切/换字体的记录 |
| `template` | 模板、源稿、模式与构建哈希 |
| `versions` | Skill、inspect schema、python-pptx/lxml 版本 |
| `meta` | 案例、计划、工作目录、成品目录与生成时间 |

`/app/output/evidence.json`、`change_log.json`、`render_record.json`、`preview/` 随成品一并交付；结构见 `templates/` 与 `rules/evidence_result.md`。

## 7 限制

- `template_build.py` 依赖 `python-pptx` 与 `Pillow`；环境缺少时改用运行环境的 Office/UNO 接口，并保留计划与检查记录。`pptx_inspect.py`、`layout_lint.py`、`export_check.py`、`deck_edit.py` 只用 zipfile/lxml（度量时 Pillow 可选）。
- 迁移会复制文本、表格、图片与备注；scripts/native_move.py 处理嵌入 xlsx 的图表和纯矢量组合。外链、含媒体的组合及不支持的依赖会记入 dropped。
- 版式度量是估计：字体缺失或环境缺少字体时，`layout_lint.py` 用替代字体度量并提示 `inherited_size_unknown` / `metric_font`；最终以真实导出 PNG 为准。
- 导出字体替换、图片丢失、备注错位只在所用渲染器上验证；换机器/换版本要重导重查。
- 不编造论文数据、图号、对照成绩或未做过的检查；平台固定案例、白板与正式评分由平台提供/生成，参赛者不另交预制答案。
- 包级要求：提交可复用的 Skill，入口 `SKILL.md`（含 `name`、`description` frontmatter）；包根 `SUBMISSION.md`（好任务/好作品/好效果）；`GitHub 公开作品链接（5 分）` 写在包根 `GITHUB_URL.txt` 第一行（未取得真实链接时不得编造，本项按缺交处理）；`文件类型` 只收文本类文件；`凭证` 不写账号、密码、令牌或 API Key；最多 50 个 UTF-8 文本文件、单文件 500 KB、总计 2 MB，不含符号链接。

## 8 异常处理

| 情况 | 行为 | 状态 |
|---|---|---|
| 找不到 `case.json`、`task.md`、模板或源稿 | 停止并列出缺少的路径 | `blocked` |
| 模板缺目标版式 | `plan_validate` 报 `layout_not_found`；换同母版里存在且合适的版式，并记录 | 按完成度 |
| 占位符缺失 | 换符合条件的版式；或在空白区加原生文本框并记录替代；不做假占位符 | 按完成度 |
| 文本框溢出 | 按缩短文字→拆页→换版式→降字号顺序处理；仍放不下写 `gaps` | `partial` |
| 图片缺失/损坏 | 不手绘替代；找同口径原表或原文图；仍缺写 `gaps` | `partial` |
| 字体缺失或替换 | 记录实际替换与影响页；能在环境安装/换同族字体则换；不声称一致 | 按完成度 |
| 导出失败或无渲染器 | 保留可编辑 pptx；`status` 不得为 `success` | `partial` |
| 图表或组合有未迁入的依赖 | 用 Office 接口补做；做不到写 `dropped`/`limits` | `partial` |
| 计划与案例要求冲突 | 写出冲突点，不猜；保留可完成部分 | `partial` 或 `undetermined` |
| 要求超出题面边界（伪造数据/对照） | 不执行，写明原因 | `refused` |

## 9 自查与预算

本题参考预算：64 次模型请求、900 秒、单次响应含推理不超过 16384 tokens。脚本盘点、检查与合并不占模型请求。

交付前逐条跑：

```powershell
python -B scripts/plan_validate.py --plan /app/work/plan.json --case-root /input
python -B scripts/template_build.py --plan /app/work/plan.json --case-root /input --out /app/output/talk.pptx --report /app/work/build_report.json
python -B scripts/pptx_inspect.py /app/output/talk.pptx --out /app/work/deck_inspect.json
python -B scripts/layout_lint.py --inspect /app/work/deck_inspect.json --out /app/work/layout_lint.json
bash scripts/render_deck.sh /app/output/talk.pptx /app/output/preview 150
python -B scripts/export_check.py --pptx /app/output/talk.pptx --export-dir /app/output/preview --out /app/work/export_check.json
python -B scripts/result_build.py --case /input/case.json --case-root /input --out-dir /app/output --work-dir /app/work --plan /app/work/plan.json --export-dir /app/output/preview
python -B scripts/selfcheck.py --root .
```

逐条核：

1. 计划校验 0 错误；每页版式名、占位符 idx、页数与案例一致。
2. 成品 `pptx_inspect.py` 显示每页 `layout`/`master` 来自模板；图片、表格、备注数符合预期。
3. `layout_lint.py` 0 错误；警告逐条看过，溢出与字号问题已修或在 `gaps` 写明。
4. 导出 PDF 页数 = pptx 页数，PNG 张数 = 页数；已逐页看图。
5. `result.json` 的 `case_id` 与 `case.json` 一致；`output_contract` 每个字段都在顶层且有产物。
6. `evidence.json` 每页有来源；`change_log.json` 记录所有改动；`render_record.json` 写明渲染器与字体替换。
7. 状态与检查一致：有 gap 就不是 `success`。
8. 包内只含文本文件，没有凭证、二进制、字节码或符号链接。


## 最后一次修改后复核成品

把双栏结果迁入单栏模板时，先记录原页图注、表头和脚注的对应关系。拆页后逐页核对引用和讲稿，保留可编辑表格。用模板的标题区与页脚区检查长标题，空间不够时删重复措辞，保留限定语。

这是复核示例，按当前任务选用。交付文件时，按 RECHECK.md 从任务书独立列出预期，重读最终目录。发现差异就定位到生成步骤修正并复查。保留未解决项，不用脚本代替内容判断。仅要求返回代码或指定格式时保持原输出形式。
