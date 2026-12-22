# 导出渲染：pptx 与 PDF/PNG 一致

## 1 渲染器

优先顺序（按运行环境实际可用选择，不假设已安装）：

1. 平台提供的 `office-renderer` 工具；
2. Linux：`soffice` 或 `libreoffice`（`scripts/render_deck.sh <deck.pptx> <outdir> [dpi]`，再用 `pdftoppm` 出 PNG）；
3. Windows：本机 PowerPoint COM 或 Office 自动化；
4. 其他运行环境自带的演示软件接口。

没有可用渲染器时：保留可编辑 pptx、写清 `limits` 与未渲染原因，`status` 不得为 `success`（导出检查会报 `export_check_missing` / `no_pdf`）。

## 2 必须逐页看图

导出后**实际打开预览图逐页检查**：

- 页面顺序与页数；
- 文字截断、溢出、重叠、遮挡；
- 长标题、表格密度、小数与单位、上下标、图例与坐标轴；
- 字体是否被替换、图片是否丢失或变形、备注是否还在；
- 页脚/页码/LOGO 是否整册一致。

任何重排、改字、换字号、换图后都要重新导出再查。

## 3 导出检查

```powershell
python -B scripts/export_check.py --pptx /app/output/talk.pptx --export-dir /app/output/preview
```

它核对：

| 检查 | 代码 |
|---|---|
| PDF 页数 = pptx 页数 | `pdf_page_count` |
| PNG 张数 = pptx 页数 | `png_count` |
| PDF 字体与主题/使用字体比对 | `font_not_in_pdf`、`pdf_fonts_unchecked` |
| PNG 尺寸一致 | `png_size_inconsistent` |
| 导出件是否早于 pptx | `export_stale` |

## 4 版本与复跑记录

`render_record.json` 写清楚：

```json
{
  "renderer": "LibreOffice 7.x / PowerPoint 16 / office-renderer",
  "pdf": "preview/talk.pdf",
  "png": "preview/page-*.png",
  "font_substitutions": [],
  "checked_pages": [1, 2, 3, 4],
  "notes": "逐页查看后未发现截断"
}
```

同时保留实际执行的命令、动作文件（`plan.json` 或 `actions.json`）、输入摘要与相对路径，方便他人复跑。

## 5 备注

- 讲者备注保留在 pptx 的 notes 部件；导出 PDF 默认不带备注，需要时另存讲稿并在证据里定位。
- 备注写成口语，不重复屏幕文字；说明看图位置、关键比较与过渡。
