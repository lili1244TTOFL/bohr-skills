# 最小调用示例

本目录的数据、图和结果全部是**合成示例**，不是正式案例的答案，也不代表平台测试结果。

## 输入

[example_data.csv](example_data.csv) 共 12 行，含 `group,subject,value` 三列，两个合成组各 6 个观测。

## 调用

平台环境（Skill 装在 `/skills/weekly-skill`）：

```bash
python -B /skills/weekly-skill/examples/minimal_example.py \
  /skills/weekly-skill/examples/example_data.csv /app/work/example_out
```

本地开发（在 Skill 根目录执行）：

```bash
python -B examples/minimal_example.py examples/example_data.csv work/example_out
```

## 示意输出

命令在输出目录写以下文件（示意，不是正式案例）：

| 文件 | 内容 |
|-|-|
| `example_figure.pdf` | 合成两组的矢量图，PDF 文本为嵌入式 TrueType |
| `example_figure.png` | 同一张图的 300 dpi 位图 |
| `caption.md` | 标为示例的图注 |
| `figure_data.csv` | 图上实际使用的数据表（每行一个点，含 n、均值和 SD 列） |
| `result.json` | 标为示例的结构化结果，含 `reported_numbers` 示例；字段见 [example_result.json](example_result.json) |

图里每个点对应 `example_data.csv` 的一行；中心标记和竖线为每组均值和标准差（n = 6）。图的标题、图注和 `result.json` 都写明这是合成示例。

## 示例结果片段

完整示例见 [example_result.json](example_result.json)。主要字段：

```json
{
  "case_id": "example-synthetic",
  "status": "ok",
  "example": true,
  "summary": "Synthetic two-group example; not a formal case result.",
  "artifacts": ["example_figure.pdf", "example_figure.png", "caption.md", "figure_data.csv"],
  "uncertainty": ["Synthetic example; no scientific inference is intended."]
}
```

## 自查

```bash
python -B /skills/weekly-skill/scripts/audit.py figure /app/work/example_out --require-dpi 300 --require-width-mm 85
python -B /skills/weekly-skill/scripts/audit.py result /app/work/example_out/result.json --out /app/work/example_out
python -B /skills/weekly-skill/scripts/audit.py numbers --result /app/work/example_out/result.json --caption /app/work/example_out/caption.md --pdf /app/work/example_out/example_figure.pdf
```

示例只演示接口和交付形态。正式案例必须按 `/input/case.json` 和 `/input/task.md` 的实际要求生成，不能复制这里的数值、标题或图注。
