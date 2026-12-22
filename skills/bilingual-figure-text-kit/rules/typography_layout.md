# 文字排版：换行、字号、位置与间距

## 1 先定文字块，再选字号与换行

每个标签在 `plan.json` 里至少给出：

| 字段 | 含义 |
|---|---|
| `bbox` | `[x0, y0, x1, y1]`，原标签文字所在区域；只有这个区域内的像素允许被改写 |
| `lines` | 语义行：单语通常一行；双语一行语言一组 |
| `align` | `left` / `center` / `right` |
| `valign` | `top` / `middle` / `bottom` |
| `font` | `family` 或 `path`、`size`、`min_size`、`max_size`、`line_height_ratio` |
| `rotation` | 旋转角（度），原图文字有旋转时保留 |

`bbox` 应紧贴原文字、只包住需要改写的标签；不要把坐标轴、柱子、箭头、图例色块包进去。

## 2 换行规则

`scripts/layout.py` 按以下顺序处理：

1. 先保留模型给定的语义行（双语天然两行）。
2. 单行超宽时再自动换行：
   - 英文在空格、连字符后断行；不在单词中间断。
   - 中文可在汉字之间断行；数字、单位、化学式、上下标组合（如 `25 °C`、`CO₂`、`m²`、`Na⁺`、`p < 0.05`）尽量保持在同一行。
   - 不把标点放在新行开头。
   - 只有单个 token 比整行还宽时才按字符硬拆，并在 `layout.json` 的 `warnings` 里记 `hard_split`。
3. 换行只加在允许的位置；不改动任何字符。

## 3 字号与行距

- 起点：案例或 `plan.font.size` 给定的字号。
- 放不下时：先换行，仍放不下再把字号逐级缩小，最低到 `min_size`（默认给定字号的约 60%，自动字号时默认 8 px）。
- 缩小后仍在 `layout.json` 记 `font_shrunk`，并在 `label_check.json` 能查到最终字号。
- 行距 `line_height_ratio` 默认 1.25，建议落在 1.15–1.35。双语两行之间使用同一行距，不压扁、不粘连。
- 同一图里同类标签应保持同一字号；只对个别放不下的标签缩小，并写下原因。

## 4 位置与避让

- 文字块在 `bbox` 内按 `align`、`valign` 对齐，默认居中。
- 需要扩大 `bbox` 时，只向空白处扩：先测 `protected_regions` 与其他标签的 `bbox`，扩后不得与它们相交。
- 不得覆盖柱子、曲线、数据点、图例色块、坐标轴等关键图形。
- 带指示线或箭头的标签：对象一端固定不动；只允许在标签一端随文字块调整，保持指向的是同一个对象。
- 文字块不得越出画布。需要更大画布时，先确认题面/案例是否允许，否则写 `gaps`。

## 5 图表必须给出的保护区域

`plan.protected_regions` 列出不允许被文字覆盖的矩形（关键数据区、图例、坐标轴、箭头头部等）：

```json
"protected_regions": [
  {"id": "plot_area", "bbox": [80, 40, 640, 400]},
  {"id": "legend", "bbox": [660, 60, 780, 180]}
]
```

`layout.py` 输出 `label_label` 与 `label_protected` 两组重叠；任一非空都报问题，返回非零。

## 6 放不下的处理顺序

1. 在空白处扩大 `bbox`；
2. 增加换行（不拆 token）；
3. 缩小字号到 `min_size`；
4. 在空白处平移文字块（保持与原对象的对应关系）；
5. 仍放不下：写 `gaps`，`status` 至少为 `partial`，不要用遮挡或删文字解决。

## 7 检查落点

| 查什么 | 位置 | 失败后 |
|---|---|---|
| 是否放得下 | `scripts/layout.py` 的 `text_does_not_fit` | 走第 6 节顺序 |
| 是否重叠 | 同上的 `label_overlap`、`label_overlaps_protected` | 挪位置或扩空白 |
| 字号下限 | 同上按 `min_size` 搜索，不会低于下限 | 写 `gaps` |
| 最终行与位置 | `layout.json`；`compose_image.py` 只按它绘制 | 重新生成 layout |
