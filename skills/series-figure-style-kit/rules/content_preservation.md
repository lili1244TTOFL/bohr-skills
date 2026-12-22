# 科学内容的保留与核对

本文件规定每张图必须留下什么、怎么记来源、怎么让检查器发现内容丢失。

## 1 先列内容清单，再改图

对每张图写 `content_manifest`：

| 字段 | 写什么 |
|---|---|
| `required_texts` | 每个必须出现的文字、数字、单位、标签、图例项，逐项列出 |
| `required_counts` | 节点数、边数、对象数等可数项，写 `expected` 和能在输出 SVG 中匹配的 `selector` |
| `orientation` | 布局方向，例如 left-to-right、top-to-bottom、layered、radial |
| `source_ref` | 这张图的内容来自哪个输入文件或 case 字段 |

`required_texts` 每项建议写成对象：

```json
{"text": "2.5 μm", "role": "unit", "source_ref": "figures/fig_a.svg#lbl-unit"}
```

`required_counts` 每项建议写成对象：

```json
"nodes": {"expected": 3, "selector": "[data-count-key=node]", "source_ref": "figures/fig_a.svg"}
```

## 2 证据单位

结论必须能回到一个具体位置，使用下面的写法：

| 输入形态 | `source_ref` 写法 |
|---|---|
| SVG 元素 | `<input_path>#<element_id>`，例如 `figures/fig_a.svg#lbl-unit` |
| 没有 id 的 SVG | `<input_path>@<x>,<y>,<w>,<h>`，坐标取元素包围盒 |
| 位图 | `<input_path>@<x>,<y>,<w>,<h>` 或 `<input_path>+<区域说明>` |
| case.json 字段 | `<case_path>:<json_pointer>`，例如 `case.json:figures[2]` |
| 文本段落 | `<input_path>:<line>` |

位图上的文字用可用的视觉模型、OCR 或人工查看读出；读不清的标进 `gaps`，不要猜。视觉模型读取位图时，把区域坐标一并写进 `source_ref`。

## 3 不许改的东西

| 项 | 规则 |
|---|---|
| 文字与符号 | 不翻译、不改大小写、不把 `μ` 写成 `u`、不改上下标、不合并或拆散后丢失 |
| 数值 | 不改数据值、单位、误差、样本数、坐标范围 |
| 对象 | 不改对象身份、不替换成别的生物或物理对象、不加未指定的对象 |
| 数量 | 节点数、边数、样本数、对象个数按案例要求保持 |
| 方向与相对位置 | 保持布局方向；替换图稿时保持原图的科学结构 |
| 图例与标注 | 图例项、颜色含义、误差线、比例尺、箭头含义保持 |
| 来源 | 不把没读到的内容写成已读到；不编造缺失的标签 |

版式可以统一，文字内容和数据含义不能为了版式而改。

## 4 normalize 模式的核对

`normalize` 只改样式和资产，不改几何和文字。脚本会记录 `texts_before` 和 `texts_after`；`check_outputs.py` 发现输入文字在输出中消失时，报错并记录。替换对象时，如果被替换的组里有文字，先确认这些文字是否在别处保留；否则不要整体替换。

## 5 compose 模式的核对

新图或替换图的内容来自 case 和已确认的原图。把每个新写的标签写进 `required_texts`，把每个新画的对象数写进 `required_counts`。如果没有原文来源，`source_ref` 写到 case 的具体字段，不写“模型生成”。

## 6 计数选择器

`check_outputs.py` 只支持这些选择器写法：

| 写法 | 含义 |
|---|---|
| `circle` | 标签为 circle 的元素数 |
| `.node` / `circle.node` | 带 class `node` 的元素数 |
| `#id` | 指定 id |
| `[data-count-key=node]` | 指定属性等于指定值 |
| `[data-asset-id]` | 含指定属性 |

选择器要在**输出** SVG 中能数到正确数量。替换资产时，把原元素的 `data-count-key` 保留下来，或在 plan 中给替换项写 `count_key`。如果输出里没有稳定的标记，优先加 `data-count-key`，不要写一个数不到的“预期值”。

## 7 失败处理

| 情况 | 处理 |
|---|---|
| 输入文字读不清 | 写 `gaps`，保留原文件，状态记 `partial` 或 `blocked` |
| 资产缺失 | 不拿近似对象顶替；写 `gaps`，状态记 `partial` |
| 数量对不上 | 先改图或改资产映射；改不了就写 `gaps`，状态不得 `success` |
| 输出文字缺失 | `check_outputs.py` 报错；修图后重跑，不许改检查器放行 |
