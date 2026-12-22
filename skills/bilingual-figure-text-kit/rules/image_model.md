# 调用生图 / 图像编辑模型

## 1 什么时候调用

平台允许调用生图或图像编辑模型时，按本节的用途调用；调用只增加“擦除旧文字、修复背景或风格参考”的质量，**不决定任何文字内容**。

优先用途：

1. `inpaint`：只在目标标签 `bbox` 内擦除旧文字并补成周围背景，作为 `compose_image.py --inpaint-image` 的输入。
2. 风格参考：生成新文字底衬或与图内样式一致的背景色块，用作参考，不直接写入成品。

不用于：

- 让模型直接生成带新文字的整图（数字、单位、上下标容易被改错）。
- 重画整张图、改配色、改几何形状、改箭头关系。
- 在无法提供掩码且模型会改整图的情况下直接采用输出。

## 2 先探测工具，再决定

1. 查看环境中可用的图像生成 / 图像编辑工具（MCP 工具、CLI、已配置的 API）。
2. 读它的参数说明：是否接受参考图、掩码（mask）、输出尺寸、返回格式。
3. 把用了哪个工具、调用几次、参数写进 `work/image_model_log.json`。没有调用就写 `used: false`，不编造调用记录。
4. 不把账号、密码、令牌或 API Key 写进 Skill 包或 `SUBMISSION.md`；凭据只从运行环境读取。

## 3 提示词要点（`inpaint`）

给模型的指令只描述擦除与补背景，例如：

```text
Edit only the masked regions of this scientific figure.
Remove the old text inside the mask and reconstruct the background to match the
surrounding pixels (solid white or local background).
Do not add, change, or redraw any text, numbers, units, axes, bars, curves,
arrows, legends, colors, or objects.
Do not change the image size. Keep every pixel outside the mask unchanged.
Output one image with the same dimensions as the input.
```

同时提供：

- 原图；
- 若工具支持：只覆盖 `bbox` 并集的二值掩码（白色=可编辑）；
- 目标尺寸（或让工具保持不变）；
- 不要给模型“正确文字”让它写进图里——文字由脚本画。

## 4 验收与合成

图像编辑输出必须通过 `rules/graphics_preservation.md` 第 5 节的四项验收。通过后：

```powershell
python -B scripts/compose_image.py `
  --plan /app/work/plan.json --layout /app/work/layout.json `
  --case-root /input --out /app/output --work /app/work `
  --inpaint-image /app/work/image_model_inpaint.png
```

`compose_image.py` 只在 `bbox` 内取该图的像素，`bbox` 外一律用原图像素，再按 `layout.json` 用真实字体绘制正确文字，所以最终成品仍满足非目标不变与文字准确。

## 5 拒绝与回退

出现任一情况即拒绝该输出，改回脚本填充背景并绘制文字，同时记录：

- 尺寸改变；
- `bbox` 外像素改变超过输出格式允许的压缩容差；
- 掩码内残留旧文字、出现新文字或错误数值；
- 新增/删除了图形、箭头、标签；
- 工具超时、返回空文件、返回非图片。

回退后 `status` 按实际完成度写，不谎称已用模型修复。

## 6 记录文件

`work/image_model_log.json`：

```json
{
  "used": true,
  "tool": "image-edit-tool-name",
  "purpose": "inpaint old labels inside the declared boxes",
  "calls": 1,
  "inputs": ["/input/figures/fig1.png"],
  "mask": "/app/work/text_mask.png",
  "prompt": "Edit only the masked regions ...",
  "outputs": ["/app/work/image_model_inpaint.png"],
  "accepted": true,
  "rejected": [],
  "acceptance": {
    "same_size": true,
    "outside_mask_unchanged": true,
    "old_text_removed": true,
    "no_new_objects": true
  },
  "notes": ""
}
```

没有调用时：

```json
{"used": false, "tool": null, "calls": 0, "reason": "no image-model tool available in this runtime"}
```

## 7 预算

- 每次图像模型调用计入本题参考预算（64 次模型请求、900 秒、单次响应含推理不超过 16384 tokens）。
- 每个案例优先 1 次、最多数次调用；先用脚本完成定位、换行、字号与绘制，模型只补背景。
- 调用失败或超时不要反复重试同一提示词，记为 `rejected` 后回退。
