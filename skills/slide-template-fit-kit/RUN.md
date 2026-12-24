# 操作手册（slide-template-fit-kit 1.0.0）

若任务明确要求 PDF，调用 export_check.py 时加 --require-pdf。纯色预览触发 png_blank，检查渲染器和原页是否为空。png_duplicate 表示两张预览图像素相同，逐页确认是否有意重复。脚本不会验证讲稿与画面语义是否一致。

每次渲染使用空目录。用 Pillow 解码全部 PNG，按 page-1、page-2 等页码核对连续性，允许前导零。出现 png_sequence 时先检查缺号、重复页和旧稿残留。修复后对照同页 PDF 和备注，检查图注是否仍指向正确图片。

以平台实际文件与任务书为准。正文中的实验结论、数字、单位、限制由执行模型核对；脚本只负责盘点、写入、导出核对和结果合并。

## 0 环境与依赖

| 组件 | 用于 | 依赖 | 缺失时 |
|---|---|---|---|
| `scripts/pptx_inspect.py` | 读模板/成品结构 | Python 3.10+、lxml、zipfile | 用 office API 读母版/版式，手工整理事实 |
| `scripts/plan_validate.py` | 计划校验 | 同上 | 人工核对版式与来源 |
| `scripts/template_build.py` | 新建/迁移 | Python、`python-pptx`、`Pillow` | 用运行环境 Office/UNO 接口按计划建立页面 |
| `scripts/deck_edit.py` | 改已有稿的文本/表格/备注 | lxml | 用 Office API 改显式 shape |
| `scripts/layout_lint.py` | 溢出/字号/一致性/图片比例 | lxml（由 inspect 提供数据）、Pillow 可选 | 用真实导出图人工看版；保留可复核的导出核对 |
| `scripts/export_check.py` | 导出核对 | lxml；`pdfinfo`/`pdffonts` 可选 | 没有工具时按 PDF 结构计数与 `BaseFont` 列表 |
| `scripts/result_build.py` | 组装 result.json | lxml（经 inspect） | 手工写等价 JSON 并在 `limits` 说明 |

渲染器：优先平台 `office-renderer`；Linux 用 `scripts/render_deck.sh`（`soffice`/`libreoffice` + `pdftoppm`）；Windows 用 PowerPoint COM 或 Office 自动化。没有渲染器时保留可编辑 pptx 并写明限制。

## 1 盘点与读源

```powershell
python -B scripts/case_scan.py --input /input --out /app/work/case_summary.json
python -B scripts/pptx_inspect.py /input/template.pptx --out /app/work/template_inspect.json
python -B scripts/pptx_inspect.py /input/start.pptx --out /app/work/source_inspect.json
```

先读 `/input/case.json`、`task.md` 和实际材料，再到 `template_inspect.json` 看：

- `masters[].name`、`masters[].layouts[].name`、`placeholders[]`（type/idx/box_in）
- `theme.major/minor`（latin/ea/cs）与 `theme.colors`
- 每页 `layout`、`master`、`shapes[]`（`ph`、`box_in`、`text`、`body`）、`notes`
- `summary`：页数、图片/表/图数、越界、图片比例问题

**不要从文件名推断研究领域或内容。** 没有读取到的事实写进缺口。

## 2 写计划并校验

计划字段见 `templates/plan_build.example.json`（新建）与 `templates/plan_migrate.example.json`（迁移）。先写 `/app/work/plan.json`：

```powershell
python -B scripts/plan_validate.py --plan /app/work/plan.json --case-root /input --report /app/work/plan_validation.json
```

修掉 `layout_not_found`、`slide_count_mismatch`、`image_missing`、`placeholder_not_in_layout`、`source_out_of_range` 等错误后再生成。

## 3 生成/迁移/编辑

```powershell
# 新建或迁移（按 plan.mode）
python -B scripts/template_build.py --plan /app/work/plan.json --case-root /input --out /app/output/talk.pptx --report /app/work/build_report.json

# 只改已有稿（plan.mode=edit 时用 deck_edit；动作文件形如 {"slides":[{"set":{"3":"新文字"},"note":"新备注"}, {}, ...]}）
python -B scripts/deck_edit.py inspect /input/start.pptx /app/work/slots.json
python -B scripts/deck_edit.py apply /input/start.pptx /app/output/talk.pptx --plan /app/work/actions.json
```

生成后回读：

```powershell
python -B scripts/pptx_inspect.py /app/output/talk.pptx --out /app/work/deck_inspect.json
python -B scripts/layout_lint.py --inspect /app/work/deck_inspect.json --out /app/work/layout_lint.json
```

`template_build.py` 报告的 `dropped` 包括未匹配的文字、外链图表或复杂组合，需用 Office 接口补做或记录限制。

## 4 导出与逐页查看

```powershell
# Linux
bash scripts/render_deck.sh /app/output/talk.pptx /app/output/preview 150
# 或使用平台 office-renderer 工具
```

然后**实际看每一页 PNG**。Windows 上可用本机 PowerPoint COM 导出 PDF 与 PNG；命令示例：

```powershell
$app=New-Object -ComObject PowerPoint.Application
$p=$app.Presentations.Open('C:\path\talk.pptx',-1,0,0)
$p.SaveAs('C:\path\preview\talk.pdf',32)
foreach($s in $p.Slides){ $s.Export(('C:\path\preview\page-'+$s.SlideIndex+'.png'),'PNG',1200,675) }
$p.Close()
```

导出后：

```powershell
python -B scripts/export_check.py --pptx /app/output/talk.pptx --export-dir /app/output/preview --out /app/work/export_check.json
```

## 5 证据、修改记录与结果

在 `/app/work` 写 `contract_map.json`、`evidence.json`、`change_log.json`；把 `evidence.json`、`change_log.json`、`render_record.json` 放到 `/app/output`，然后：

```powershell
python -B scripts/result_build.py `
  --case /input/case.json --case-root /input `
  --out-dir /app/output --work-dir /app/work `
  --plan /app/work/plan.json --export-dir /app/output/preview
```

`/app/output` 至少包含：`talk.pptx`（名称按实际）、`preview/`（PDF/PNG）、`evidence.json`、`change_log.json`、`render_record.json`、`result.json`、`label_check` 不适用（本题），以及 `result.json` 里每个 `output_contract` 字段指向的产物。

## 6 最小调用示例（示意，不计入正式案例）

输入：`template.pptx`（真实模板）、`figures/result.png`、`/input/case.json`（`output_contract` 含 `editable_pptx`、`rendered_preview`、`slide_evidence`、`render_record`）。

```json
{
  "case_id": "example-ppt-01",
  "mode": "build",
  "template": "template.pptx",
  "output": "talk.pptx",
  "slides": [
    {"layout": "标题幻灯片", "title": "示例研究", "notes": "开场"},
    {"layout": "图片与标题", "title": "结果", "images": [{"path": "figures/result.png", "placeholder": "1", "fit": "contain"}], "notes": "看图"}
  ]
}
```

预期：`talk.pptx` 的每页 `layout`/`master` 来自模板，图片等比完整；导出 PDF 页数=2、PNG=2；`result.json` 的 `case_id` 与契约字段齐全，状态按检查结果给出。**示意输出不是正式案例结果。**

## 7 失败与复跑

- 版式缺失、占位符不足、图片缺失、字体缺失、导出失败：分别写进 `gaps`/`limits`/`uncertainty`，保留可编辑部分与已导出的文件。
- 重跑时输出到新文件名或先归档旧版；不要用未经验证的缓存覆盖已交付版本。
- 保留 `plan.json`/`actions.json`、`build_report.json`、`deck_inspect.json`、`layout_lint.json`、`export_check.json`，他人可据此复跑与逐页核对。
