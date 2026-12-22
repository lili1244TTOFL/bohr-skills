# 系列图的风格系统

本文件规定 `style.json` 怎么填、`normalize` 和 `compose` 怎么共用同一套视觉规则。

## 1 取值顺序

1. 案例明确写出的颜色、字体、线宽、图标风格，照用。
2. 案例没有写死的，取参考图稿和已有图稿的共识；把依据写进 `_provenance`。
3. 案例与参考都没有的，用 `templates/style.tokens.json` 的默认值，并在 `_provenance` 中注明是默认值。

不要为了“好看”改掉案例指定的颜色、字体或图标风格。

## 2 必须统一的项

| 项 | 落在哪里 | 说明 |
|---|---|---|
| 配色 | `palette` | 每个颜色有语义角色；输出 SVG 只使用调色板里的颜色，或 `style.allowed_extra_colors` 明确允许的颜色 |
| 字体 | `typography.family`、`fallbacks` | 同一系列图稿的文字统一到一个字体栈；保留科学符号所需的字体时，写进 `preserve_font_families` |
| 字号 | `typography.sizes` | 标题、标签、刻度、图注、正文、图例各有角色；输出字号必须落在这些值里 |
| 线宽 | `stroke.widths` | 坐标轴、网格、轮廓、数据线、图关系边、细线、粗线各有角色 |
| 线型 | `stroke.dash`、`stroke.linecap`、`stroke.linejoin` | 网格和参考线用统一虚线；线端和拐角统一 |
| 图标 | `icons` | 风格、圆角、线宽、默认尺寸；资产表的 `recolor` 与 `tint` 决定图标如何套用主色 |
| 版式 | `layout` | 画布边距、分栏间距、面板内边距、面板圆角、背景 |
| 文字规则 | `labels` | 图例位置、单位写法、大小写风格 |
| 资产规则 | `assets` | 优先矢量、嵌入方式、允许的换色方式 |

## 3 调色板角色

| 角色 | 用途 |
|---|---|
| `background` | 画布或面板底色 |
| `text` | 标题、正文、标签 |
| `muted` | 单位、刻度、次要说明 |
| `grid` | 网格线 |
| `axis` | 坐标轴、图关系边 |
| `primary` | 第一数据色、主对象轮廓 |
| `secondary` | 第二数据色 |
| `tertiary` | 第三数据色 |
| `accent` | 需要强调的少量对象 |
| `node_fill` | 图节点填充 |
| `node_stroke` | 图节点轮廓 |
| `panel_fill` | 面板底色 |
| `panel_stroke` | 面板边框 |

案例的颜色数量不够时，可以只使用其中一部分；不要把同一个对象在不同图里换成不同角色。

## 4 字号与线宽角色

| 字号角色 | 典型用途 |
|---|---|
| `title` | 图标题 |
| `label` | 对象标签、轴标题 |
| `tick` | 刻度标签、单位 |
| `caption` | 图注 |
| `body` | 正文式说明 |
| `legend` | 图例文字 |

| 线宽角色 | 典型用途 |
|---|---|
| `axis` | 坐标轴 |
| `grid` | 网格线 |
| `outline` | 对象轮廓、面板边框 |
| `data` | 数据曲线、柱线 |
| `edge` | 图关系边、箭头 |
| `thin` | 刻度线、细辅助线 |
| `thick` | 需要强调的主线 |

## 5 样式类

`style.classes` 把一组属性绑成一个名字。元素写 `"class": "panel"`，渲染器就从样式类取值。默认类如下：

| 类 | 默认属性 |
|---|---|
| `title` | 标题字号、粗体、`text` 填充、居中锚点 |
| `label` | 标签字号、常规字重、`text` 填充、居中锚点 |
| `tick` | 刻度字号、`muted` 填充 |
| `unit` | 刻度字号、`muted` 填充、右端锚点 |
| `axis` | `axis` 描边、`axis` 线宽、无填充 |
| `grid` | `grid` 描边、`grid` 线宽、网格虚线、无填充 |
| `panel` | `panel_fill` 填充、`panel_stroke` 描边、轮廓线宽 |
| `node` | 节点填充、节点轮廓、轮廓线宽、标签字号、文字色 |
| `edge` | 图关系边、`axis` 描边、`edge` 线宽 |
| `arrow` | 箭头线、`axis` 填充与描边、`edge` 线宽 |
| `legend_text` | 图例字号、`text` 填充 |
| `legend_swatch` | 图例色块、轮廓描边、细线宽 |

需要新类时，先在 `style.classes` 中定义，再在 plan 中使用；不要只在一个图里写临时颜色。

## 6 normalize 模式的映射

已有可编辑 SVG 时优先用 `normalize`。按这个顺序填：

1. `class_map`：把输入 SVG 的旧 class 映射到样式类。先处理旧 class，脚本会写入样式类的填充、描边、线宽、字号和锚点。
2. `color_map`：class 没有覆盖到的颜色，用 `{"#旧颜色": "调色板角色"}` 映射。颜色值可写角色名或目标十六进制值。
3. `font_family_map`：输入字体名到目标字体族。脚本默认把所有未保留的 `font-family` 统一到 `typography.family`。
4. `font_size_map`：输入字号到目标字号，例如 `{"14": "13", "20": "18"}`。值写数字或 CSS 长度，不写角色名。
5. `stroke_width_map`：输入线宽到目标线宽，例如 `{"2": "1.5"}`；也可用 `stroke_scale` 统一缩放。
6. `asset_replacements`：把指定对象替换成资产。每项写 `match`（如 `{"id": "mito1"}`）和 `asset_id`；可选 `index`、`limit`、`x`、`y`、`width`、`height`、`keep_aspect`。几何默认从被替换元素读取；多个匹配时不要只给一组几何。

脚本先套样式类，再套颜色、字体、字号和线宽映射。映射完仍不在调色板或字号表里的值会被 `check_outputs.py` 报出来。

## 7 compose 模式

新图或替换图用 `compose`。元素用 `class` 取样式，也允许显式写 `fill` 或 `stroke` 角色。支持的元素：

| 元素 | 必要字段 | 说明 |
|---|---|---|
| `panel` | `x`、`y`、`width`、`height` | 面板 |
| `rect` | `x`、`y`、`width`、`height` | 矩形 |
| `circle` | `cx`、`cy`、`r` | 圆 |
| `ellipse` | `cx`、`cy`、`rx`、`ry` | 椭圆 |
| `line` | `x1`、`y1`、`x2`、`y2` | 线段 |
| `arrow` | `x1`、`y1`、`x2`、`y2` | 带箭头的线 |
| `edge` | `x1`、`y1`、`x2`、`y2` | 图关系边，可选 `arrow`、`bidirectional`、`bend`、`label` |
| `polyline` / `polygon` | `points` | 折线或多边形 |
| `path` | `d` | SVG 路径 |
| `text` | `x`、`y`、`text` 或 `lines` | 文本；可写 `font`、`font_size`、`anchor`、`baseline` |
| `image` | `x`、`y`、`width`、`height`、`asset_id` 或 `href` | 资产图；可写 `count_key` |
| `group` | `children` | 组合；可写 `transform` |
| `node` | `x`、`y`、`label` | 节点；可写 `width`、`height`、`r`、`shape`、`asset_id` |
| `axis` | `x`、`y`、`length`、`orientation` | 坐标轴；`ticks` 列表写 `pos` 和 `label` |
| `legend_item` | `x`、`y`、`width`、`height`、`label` | 图例项 |

新图必须复用已经确认的 `style.json` 和 `asset_map.json`。引入新的调色板角色、字体或字号前，先写清案例出处，再改样式表。

## 8 自查

```powershell
python scripts/validate_plan.py --plan /app/work/plan.json --case-root /input
python scripts/render.py --plan /app/work/plan.json --case-root /input --style /app/work/style.json --asset-map /app/work/asset_map.json --out /app/output --work /app/work
python scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
```

`check_outputs.py` 报出颜色、字体、字号或线宽越界时，回到 `style.json` 和 plan 修改，不要改检查器放行。
