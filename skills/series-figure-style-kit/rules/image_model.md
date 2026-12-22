# 生图模型的使用与验收

本文件规定什么时候调用生图或图像编辑模型、怎么给输入、怎么验收、什么时候拒收。

## 1 用在哪里

| 用途 | 适合调用生图模型 | 说明 |
|---|---|---|
| 风格参考 | 可以 | 从参考图提取配色、图标风格、材质和笔触；把结果转成 `style.json` 的 token |
| 对象资产 | 可以 | 案例允许生成缺失对象，或需要把给定资产重绘成同一风格时 |
| 背景或纹理 | 可以 | 只生成背景或纹理，不带文字和数据 |
| 最终图稿的文字、数字、坐标轴、图例 | 不默认使用 | 优先用可编辑矢量文字和图形，避免模型改字、漏字、编造数值 |
| 案例明确要求整图生成 | 按案例要求 | 生成后逐项核对，必要时用矢量层修复文字和标注 |

生图模型的输出不能替代科学内容核对。模型画得好看但改了对象、数量、方向或标签，必须拒收。

平台提供生图或图像编辑工具、且案例需要风格统一或新增图稿时，至少对风格参考或一个需要重绘的资产调用一次。结果用于风格 token 或资产表，按第 6 节验收；调用失败或验收不通过时退回提供资产和矢量渲染，并把原因写进日志。不要为了调用而让模型重画整张带文字的科学图。

## 2 什么时候不调用

- 没有可用的生图或图像编辑工具时，不要假装调用。把 `work/image_model_log.json` 写成 `"used": false`，用案例提供的资产和矢量渲染完成能做的部分，并在 `gaps` 或 `limits` 中说明。
- 已有可编辑 SVG 且只需要统一颜色、字体、线宽时，最终图仍用 `normalize`；工具可用时把风格参考调用用于核对 `style.json`，不要让模型重画整张图。
- 生图模型会改掉关键文字或结构时，改用矢量资产或提供的原资产。

## 3 调用前准备

1. 读 `style.json` 的调色板、字体、线宽、图标风格。
2. 读 `asset_map.json`，确认这个对象是否已经有可用资产。
3. 读案例对对象数量、朝向、结构、保留内容的限制。
4. 选定输入：提供的资产、参考图或原图区域；记录路径。
5. 写清验收条件：对象身份、数量、朝向、必须保留的结构、不能出现的文字。

## 4 提示词模板

按工具支持的输入方式填入。图像编辑接口优先给参考图或资产图；纯文生图接口只用于没有可用输入的情况。

```text
Create one scientific illustration asset for a journal figure series.

Object: <object name and scientific meaning>
Use: <icon | illustration | background | texture>
Count in this call: 1 object (or the exact requested count)
Orientation: <left-to-right | top-to-bottom | upright | as in the reference>
Required structure: <list the anatomical or physical features that must stay>
Style: flat vector-like scientific illustration, clean outlines, no shadows,
       consistent with the series style.
Palette: primary=<#hex>, secondary=<#hex>, tertiary=<#hex>,
         outline=<#hex>, background=transparent.
Line width: <number> (match the series outline width).
Output: transparent background PNG, square or <w>:<h>, no text, no numbers,
        no axes, no legend, no watermark, no extra objects.
Do not change: object identity, object count, orientation, internal structure,
              or the meaning of any color.
```

只生成对象本身。文字、数字、坐标轴、图例和误差线留给矢量层。

## 5 输入与输出记录

每次实际调用写进 `/app/work/image_model_log.json`，结构参考 `templates/image_model_log.example.json`：

```json
{
  "used": true,
  "tool": "<the actual tool name>",
  "calls": [
    {
      "purpose": "restyle asset",
      "input": ["/input/assets/example.png"],
      "prompt": "<the actual prompt>",
      "output": "/app/work/generated/example.png",
      "verified": true,
      "decision": "accepted",
      "notes": "object count and orientation match; no text in output"
    }
  ],
  "notes": "..."
}
```

只记实际发生的调用。没有调用就写 `used: false`，不要编造工具名、输出路径或调用次数。

生成的图像放在 `/app/work/generated/` 下，不要覆盖 `/input` 里的原文件。把生成的图像作为新资产写入 `asset_map.json`：

```json
{
  "id": "generated_asset_id",
  "source": "/app/work/generated/example.png",
  "kind": "generated",
  "semantic": "<object name>",
  "recolor": "preserve",
  "provenance": "image model: <tool>; call id <id>; prompt in image_model_log.json"
}
```

`source` 可以是绝对路径，也可以是相对 case 根的路径；两种写法在 `normalize_svg.py` 和 `compose_svg.py` 中都能解析。

## 6 验收清单

每次生成后逐条看。看不清就放大看，不要凭提示词猜。

| 检查 | 通过条件 | 不通过时 |
|---|---|---|
| 对象身份 | 与案例指定的对象一致 | 重新生成或改用提供资产 |
| 对象数量 | 与本次要求的数量一致 | 重新生成 |
| 朝向与结构 | 与参考图或案例说明一致 | 重新生成 |
| 颜色 | 只用调色板角色，或 `allowed_extra_colors` 中的颜色 | 调色板映射或重新生成 |
| 文字 | 不含文字、数字、坐标轴、图例；若案例要求含文字，逐字核对 | 去掉文字或改用矢量层 |
| 背景 | 透明或与 `style.json` 的背景一致 | 重新生成或后处理 |
| 质量 | 轮廓清晰、分辨率足够、无明显噪点或变形 | 重新生成或退回提供资产 |
| 来源 | 日志里有真实工具、输入、提示词、输出、验收结果 | 补记录；补不了就标 `gaps` |

拒收条件：对象身份变化、数量变化、方向变化、关键结构变化、出现乱码文字、出现未指定对象、颜色语义被改、输出缺失。拒收后最多重试到预算允许；仍失败就退回提供资产或原矢量，写进 `gaps`。

## 7 预算

本题参考执行预算：64 次模型请求、900 秒、单次响应含推理不超过 16384 tokens。生图调用也计入请求数。

- 先本地检查、先在矢量层完成能做的部分，再调用生图模型。
- 一个资产服务多张图时只生成一次，用 `asset_map` 复用。
- 一次调用尽量只解决一个对象；需要批量时先确认工具支持。
- 重试只发生在验收不通过时，并在日志里写拒收原因。

## 8 没有生图工具时

把工作降级为：使用案例提供的资产、可编辑 SVG 和本地矢量渲染，完成配色、字体、线宽、图标复用和配置交付。不要声称调用了生图模型。可以继续交付时，状态按实际完成度写 `success` 或 `partial`；缺少案例指定的生成结果时，写 `gaps`，状态不得为 `success`。
