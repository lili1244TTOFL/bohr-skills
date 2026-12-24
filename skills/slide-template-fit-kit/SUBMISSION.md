# 学术 PPT 模板与格式适配

## 好任务

学术汇报常要把已有材料迁进单位或会议的固定模板。难点在母版、版式与占位符的真实继承，以及迁移后的版式约束：标题过长、文本框溢出、多图并排、字号层级、页脚页码、图表比例与图号引用；最后还要导出 PDF/PNG 与 pptx 逐页对上。

这个任务值得做，因为“看起来像 PPT”不等于能进入科研流程。把模板结构抽取、页面迁移、版式检查、导出核对和页级证据固定成可重复的流程，换模板或改稿时能少返工，也便于他人复核。

不处理的情况：没有真实模板或编辑接口、只能输出图片；需要生成新的科学结论或实验数据；要求编造对照成绩或未做过的检查。

## 好作品

入口是包根 `SKILL.md`，其余按职责分工：

| 文件 | 分工 |
|---|---|
| `SKILL.md` | 触发条件、九节骨架、调用顺序、评分维度对应、输出契约与异常处理 |
| `RUN.md` | 操作手册、依赖、渲染器选择、最小调用示例、失败与复跑 |
| `rules/template_mapping.md` | 母版/版式/占位符检查，新建/迁移/编辑决策与继承保留 |
| `rules/layout_fit.md` | 固定版心、溢出处理顺序、字号阶梯、多图与跨页一致 |
| `rules/fonts_colors.md` | 主题字体/颜色继承、中英搭配、缺失回退与记录 |
| `rules/chart_adapt.md` | 图表等比缩放/裁切、坐标轴图例、图号引用与源文件失效 |
| `rules/export_render.md` | 渲染器选择、逐页看图、pdf/pptx 一致与版本记录 |
| `rules/evidence_result.md` | 页级证据、修改记录、result.json 与状态推导 |
| `scripts/common.py` | JSON、哈希、状态、字体查找与容量估算的共用函数 |
| `scripts/case_scan.py` | 盘点输入文件、模板/材料候选与 case.json 候选字段 |
| `scripts/pptx_inspect.py` | 读真实 pptx：母版、版式、占位符、主题字体颜色、页面/形状/图片/表/图/备注、越界与比例问题 |
| `scripts/plan_validate.py` | 校验计划的版式、页数、占位符、图片、源页、输出路径 |
| `scripts/template_build.py` | 以真实模板新建或从起始稿迁移；保留可编辑文本/表格/图片/备注；记录 dropped |
| `scripts/deck_edit.py` | 只改显式选定的原生文本/表格/备注，其他 OOXML 部件不动 |
| `scripts/layout_lint.py` | 溢出、字号、越界、图片拉伸、同版式标题与页脚一致性 |
| `scripts/export_check.py` | PDF 页数、PNG 张数、PDF 字体与主题字体比对、导出新旧 |
| `scripts/render_deck.sh` | Linux 上用 LibreOffice/soffice 导出 PDF/PNG |
| `scripts/result_build.py` | 按真实检查组装 result.json，检查失败降级状态 |
| `scripts/selfcheck.py` | 包级文本文件、大小、UTF-8、符号链接、字节码与凭证检查 |
| `templates/` | 新建/迁移计划、契约映射、证据、修改记录、渲染记录的形状示例 |

流程：读题与材料 → 抽模板/起始稿结构 → 写计划并校验 → 用真实版式新建/迁移或安全改稿 → 回读成品查版式与比例 → 导出 PDF/PNG 并逐页看 → 导出核对 → 写页级证据/修改记录/契约映射 → 组装 result.json。

设计取舍：

- 模板继承是硬事实：新建/迁移都通过模板的 `slide_layouts` 插入页面；占位符保留 `p:ph`；不把整页截图当交付。
- 文字不靠压缩硬塞：溢出先压缩上屏文字、拆页、换版式，再降字号；字号有自定下限并写进记录。
- 图片默认等比完整放入（contain）；`insert_picture` 的默认裁切会被重置为不裁切，避免图表坐标轴/图例被切掉。
- 已存在且版式正确的稿子走 `deck_edit.py`，只改目标部件；实测只变动了目标页与备注两个 XML 部件。
- 检查与状态联动：`result_build.py` 从检查报告推导状态，存在 gap 就不是 `success`。

## 好效果

本机验证使用自备样例（`sample-ppt-template-01`、`sample-ppt-migrate-01` 与编辑样例），**不是平台公开数据集的结果**；平台正式案例尚未取得。

| 验证 | 实际结果 |
|---|---|
| 新建样例（模板 A，12 个版式，4 页，含图片、表格、备注） | `plan_validate` OK；`template_build` OK、0 dropped；`layout_lint` 0 错误 0 警告；PowerPoint 16 导出 PDF 4 页 + PNG 4 张；`export_check` 0 错误 0 警告；`result.json` 为 `success`，4/4 契约字段已映射 |
| 迁移样例（模板 B + 旧稿 4 页） | 迁入 `Seminar B` 版式；标题、自由文本框、表格与 4 页备注保留；0 dropped；`layout_lint` 0/0；导出 4 页 PDF + 4 张 PNG；`result.json` 为 `success` |
| 已有稿安全编辑 | `deck_edit.py apply` 后 zip 对比只改 `slide1.xml` 与 `notesSlide1.xml` 两个部件；PowerPoint 能打开；目标文字与备注已更新 |
| 图片等比修复 | 首次渲染发现图片占位符裁掉了图表顶部标签；改成 contain（不裁切）后重导，坐标轴与标题完整可见 |
| 文本溢出 | 26 段正文塞入内容占位符：`layout_lint` 报 `text_overflow_risk`（估算 874 pt > 335 pt，ratio 2.60），退出 1 |
| 字号过小 | 7 pt 正文：报 `font_too_small`（< 8 pt），退出 1 |
| 图片拉伸 | 把图片宽度拉大 1.6 倍：报 `image_stretched`（比例差 60.0%）与 `off_slide_shape`，退出 1 |
| 计划错误 | 版式不存在、页数不符、图片缺失、占位符不存在、输出路径越界、源页越界：`plan_validate` 均报对应错误 |
| 结果缺口 | 删掉导出检查/修改记录/一个契约字段：`result_build` 降为 `partial` 并在 `gaps` 写明 |
| 运行时契约审计 | `audit_output.py` 在新建、迁移两个样例上 A00、A02–A10 全部 PASS，FAIL=0 |

仍会失败或有限制的情况：

- 平台固定案例、白板与正式对照未取得；没有在官方 3 个案例上运行，也没有平台分数。上面的对照是自备样例单轮结果。
- 没有与基础 Agent 做正式对照；`SUBMISSION.md` 不声称质量或效率增益已被证明。
- 本地追加测试把三页起始稿迁入宽屏模板，重复使用其中一页。原实现漏掉两张图表和一个组合，新实现保留三者及两份独立工作簿。另测标题、单双栏切换和嵌套段落，按来源槽顺序合并后无遗漏。两份成品共七页，已用 PowerPoint 导出并核对 PDF 与逐页 PNG。外部链接、嵌套媒体和跨组连线仍需人工处理。
- `template_build.py` 依赖 `python-pptx` 与 `Pillow`；环境缺少时改用 Office/UNO 接口。Linux 的 `render_deck.sh` 已写好但本机只在 Windows + PowerPoint 16 上实际导出过。
- 字体替换只按本机 PowerPoint 导出的字体表核对；换机器/换 Office 版本后需重新导出核对。

公开作品目录见 [GITHUB_URL.txt](GITHUB_URL.txt)。
另测宽高缩至 80% 的模板。检出原母版标题超出页面，明确允许该页调整后，实际导出的标题末尾单位恢复完整。表格内部行列尺寸之和与外框相符。
