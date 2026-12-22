# 图件工厂：常见图型的声明式快速路径

`scripts/figure_factory.py` 是给执行 Agent 用的可选快速路径。它把“选择数据角色、图型、统计量”留给模型，把布局、配色、原始点、参考线、坐标轴、导出和数字登记交给确定性代码。只有面板类型匹配时才用；不匹配时按 `SKILL.md` 手工写 `plot.py`。

## 支持范围

- `group_summary`：一个连续响应变量按一个分类组比较；支持小提琴或箱线图、原始点、组 n、均值 + 95% t 置信区间或中位数 + IQR、整体检验、两两比较、诊断检验。
- `scatter`：两个连续变量按分类组绘制散点；支持逐组 Pearson 或 Spearman 相关、组图例。
- 一个 spec 可以有 1 个或多个面板，`figure.ncols` 控制列数；每个面板可设 `id`（A、B…）。
- 不支持的图型、配对设计、时间序列、地图、3D、回归调整、复杂分层结构：不要硬套，改用手工 matplotlib 流程。

## 调用

在 `/app/work` 写一个 JSON spec，例如：

```bash
python -B /skills/weekly-skill/scripts/figure_factory.py \
  --spec /app/work/figure_spec.json
```

spec 必须写 `data`、`panels`、`out`；建议写 `case` 指向 `/input/case.json`，这样 `case_id`、`output_contract` 和顶层契约字段会自动回显。工厂会写：

- `figure.pdf`、`figure.png`（默认 stem 为 `figure`）
- `plot.py`（当前环境的可复跑驱动）
- `figure_spec.json`（规范化后的 spec）
- `caption.md`（由同一份统计值和显示字符串生成）
- `figure_data.csv`（每行一个原始点及本组汇总字段）
- `result.json`（含 `statistics`、`reported_numbers`、`evidence`、`data_quality` 的草稿；`status` 取 spec 中的 `result.status`）

`plot.py` 从 `/skills/weekly-skill/scripts` 导入工厂；本地测试可设环境变量 `FIGURE_FACTORY_SCRIPTS` 指向 `scripts/` 所在目录。工厂不会提交、发布或改变原始数据。

## 最小 spec 结构

```json
{
  "case": "/input/case.json",
  "data": "/input/data.csv",
  "out": "/app/output",
  "case_note": "按实际题目说明填写；示例时必须标明示例。",
  "figure": {"width_mm": 85, "height_mm": 100, "dpi": 300, "stem": "figure"},
  "panels": [
    {
      "id": "A",
      "kind": "group_summary",
      "group": "species",
      "y": "sepal_width",
      "x_label": "物种 Species",
      "y_label": "萼片宽度 Sepal width (cm)",
      "title": "物种间萼片宽度比较",
      "order": ["setosa", "versicolor", "virginica"],
      "chart": "violin",
      "summary": "mean_ci",
      "global": "anova",
      "posthoc": "tukey",
      "show_pairs": "all",
      "diagnostics": true,
      "y_unit": "cm",
      "source": "data.csv"
    }
  ],
  "result": {
    "status": "partial",
    "summary": "模型在核对输入、图表和统计后写一句结论；本地自测要标明非平台案例。",
    "uncertainty": []
  }
}
```

## 面板字段

### `group_summary`

必填：`group`、`y`。`group` 通常是列名；也可以是对象：

```json
{"column": "age", "bins": [0, 28, 90, 10000],
 "labels": ["≤28 天", "29–90 天", ">90 天"],
 "right": true, "include_lowest": true, "name": "age_group"}
```

或分类映射：

```json
{"column": "cultivar", "map": {"1": "Cultivar 1", "2": "Cultivar 2", "3": "Cultivar 3"},
 "name": "cultivar_label"}
```

- `chart`：`"violin"` 或 `"box"`。
- `summary`：`"mean_ci"`（均值菱形 + 95% t 置信区间）或 `"median_iqr"`（中位数 + IQR；箱线图本身也显示）。
- `global`：`"anova"`、`"welch"`、`"kruskal"` 或 `"none"`。
- `posthoc`：`"tukey"`、`"games_howell"`、`"mannwhitney_holm"` 或 `"none"`。
- `show_pairs`：`"all"`、`"significant"` 或 `"none"`；不显著也必须在图注或结果中如实保留，不能写成“无差异”。
- `diagnostics`：是否计算 Shapiro-Wilk（各组）与 Levene 检验并写入结果。
- `show_summary_labels`：默认 `true`，在 x 轴组名/n 下显示均值 [95% CI] 或中位数 [Q1,Q3]，题面有特殊排版时可关。
- `sensitivity_duplicates`：默认 `true`；存在完整重复行时，在不改主分析的前提下，额外在去重副本上重算整体/两两检验，并写入 `statistics.panels.<id>.sensitivity`、图注和 `reported_numbers`。这是敏感性分析，不替换主分析；如果去重后某组为空，则该组不进入该敏感性检验并写入 `group_n`。
- `x_label`、`y_label`、`title`、`order`、`jitter`、`jitter_seed`、`y_unit`、`source`。
- `legend`：group_summary 默认在单面板图中生成底部图例（组颜色/形状 + 均值±CI 或中位数±IQR 的符号）；多面板图默认关闭，避免与 scatter 面板的 ax 图例重复，模型可在其中一个面板显式开启。

### `scatter`

必填：`x`、`y`；可选 `group`、`correlation`（`"pearson"`/`"spearman"`）、`legend`、`order`、`x_label`、`y_label`、`title`、`source`。组可按上面的 group 映射写法。

## 运行后必须做

1. 读 `result.json` 的 `data_quality`、`statistics` 和 `reported_numbers`，核对数值和任务口径。
2. 打开最终 PNG/PDF，检查原始点、标签、图例、误差线、括号、字体和裁切；`save_figure` 的 `glyph_warnings` 必须为空或已处理。
3. 把 `result.status` 从 `partial` 改成模型确认后的真实状态（`ok`/`partial`/`blocked`），补写 `summary`/`uncertainty`；不要保留占位文字。
4. 运行 `audit.py figure`、`audit.py result` 和 `audit.py numbers`；不一致时修 spec 或图，不要改声明掩盖差异。
5. 工厂只执行模型填写的分析选择与配置；它不负责发现题目遗漏的统计设计、替代图型或因果解释，这些仍由模型判断。
6. 如果某个组在必需列上全部缺失，工厂不会补造；它把该组写入 `data_quality` 的 `dropped_groups`、`uncertainty` 和图注，该组不进入绘图/统计；这时应按题目要求处理缺失，必要时回退手工流程，不要静默删除。
