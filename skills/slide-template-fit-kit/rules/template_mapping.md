# 模板套用：母版、版式与占位符

## 1 先读真实文件，不靠文件名推断

1. 用 `scripts/case_scan.py` 列出输入文件与候选要求字段。
2. 对模板与起始稿分别跑 `scripts/pptx_inspect.py`，拿到母版、版式清单、每版式的占位符（类型、idx、几何）与主题字体/颜色。
3. 实际打开模板预览（或导出 PNG）看留白、页眉页脚、LOGO 与不可动区域。**不要默认页标题是 shape id 2，也不要假设模板只有一套母版。**

## 2 三种做法怎么选

| 情况 | 做法 | 命令 |
|---|---|---|
| 内容为新写，或整本要换模板 | 以真实模板为底新建：每页选一个 `slide_layout` 插入，再填占位符 | `template_build.py`（`mode=build`） |
| 已有起始稿，目标模板不同 | 逐页重建：把旧页内容按版式迁入目标模板，保留可编辑文本/表格/图片/备注 | `template_build.py`（`mode=migrate`） |
| 起始稿就是目标模板，只需改字/备注 | 只改显式选定的 shape 与备注，其他 OOXML 部件不动 | `deck_edit.py apply` |

## 3 继承关系必须真实

- 输出页面的版式关系保留在 `p:sld` → `slideLayout` → `slideMaster`；检查 `pptx_inspect.py` 输出的每页 `layout` 与 `master` 名称。
- 版式自带的页眉/LOGO/页脚/页码占位符不要复制成静态图片，也不要删除后用文本框重画。
- 新建页用模板里的 `slide_layouts` 对象（跨多母版时逐个母版枚举），不是从零生成形状。
- 占位符缺失时：
  1. 先找同母版里占位符类型匹配的替代版式；
  2. 再在允许的空白区加原生文本框，并在 `change_log.json` 写明替代原因与位置；
  3. 仍不满足，写 `limits`/`uncertainty`，不要伪造版式或裁切内容。

## 4 迁移时保留什么

- 文本：标题、正文、自由文本框（保留原名、几何、段落）。
- 表格：原生 `a:tbl` 可整体复制，保持行列与单元格文本；合并单元格的复杂表先核对再迁移。
- 图片：从原图字节重新插入，按容器等比缩放；默认 `contain`，明确要求铺满时才 `cover` 并记录裁切。
- 备注：复制源页讲者备注；没有备注时按页面内容补写并在证据里标明。
- 本地图表嵌入独立工作簿。纯矢量组合只变换外框，保留组内坐标。逐页查 native 和 dropped，外链、图片组合等未迁入项用 Office 补做并重新核对。

## 5 模板约束核对

对齐 `pptx_inspect.py` 的事实：

- 幻灯片尺寸与源稿不一致时，`template_build.py` 按统一比例缩放并居中，报告里记录缩放；
- 主题字体（`majorFont`/`minorFont` 的 `latin`/`ea`）与主题色（`dk1`…`accent6`）不随意覆盖，强调色只用主题或案例允许的值；
- 不新增母版、不修改模板母版；不把整页做成一张截图。

## 6 检查落点

| 查什么 | 位置 |
|---|---|
| 版式/母版继承 | `pptx_inspect.py` 的每页 `layout`、`master`、`placeholder` |
| 模板版式是否存在 | `plan_validate.py` 的 `layout_not_found` |
| 占位符是否存在 | `plan_validate.py` 的 `placeholder_not_in_layout` |
| 迁移漏项 | `template_build.py` 报告的 `dropped` / `warnings` |
若源模板只改了画布大小，标题占位框可能横向越界。默认报告警告。优先换用匹配版式，确实允许修改当前页时再在页计划加 `"fit_offpage_title":true`，可配合 `"min_title_pt":24`。脚本保留母版，只改该页标题框及字号，记录 title_adjustment。导出后核对整行末尾和换行位置。表格缩放时行高、列宽随外框同步调整。
