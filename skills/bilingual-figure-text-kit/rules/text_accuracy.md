# 文字、数字与科学符号的准确性

## 1 唯一依据

每个标签的渲染文字必须逐字来自 `case.json` 中该标签对应的给定内容。判断顺序：

1. 在 `case.json` 里找到该标签的替换文字或中英对照字段，记下 JSON 指针（如 `/labels/0/new_text`）；若给定文字只写在 `task.md` 里，记下行号（`task.md:12`）。
2. 把该字段的原文逐字抄进 `plan.json` 的 `given_texts`；`source_ref` 指向同一节点或同一行。
3. `plan.json` 的 `lines` 只由这些 `given_texts` 组成（可插入换行）。`scripts/plan_validate.py` 会核对两者一致，并拒绝多出来的字符。
4. `scripts/check_outputs.py` 逐字符检查所选字体是否真的有这个字形（`font_covers_text`），缺字形就报 `glyph_missing`，不允许用相近字符顶替。

## 2 不能做的改动

- 不凭记忆重打文字、不“顺手”改术语、不翻译未在对照表里出现的词。
- 不删科学限定语（如 `at 25 °C`、`n = 3`、`mean ± SD`、`with 95% CI`）来缩短文字。
- 不改数字、单位、上下标、正负号、比较符、括号。
- 不把给定文字里看起来“不像正确”的写法自行纠正；确实可疑时写进 `gaps` 或 `limits`，不要静默改。
- 不为了让文字塞进框而截断、省略号缩写或合并行。

## 3 科学符号核对表

| 给定写法 | 常见误写 | 处理 |
|---|---|---|
| `μ`（U+03BC，希腊字母 mu）或 `µ`（U+00B5，micro sign） | 混用、写成 `u` | 原样使用给定码点；不擅自互换 |
| `°C`、`°` | `℃`、`度C` | 原样使用给定写法 |
| `±`、`×`、`·`、`−`（U+2212）、`→`、`≤`、`≥` | `+/-`、`x`、`-`、`->` | 原样保留 |
| 上标 `m²`、`cm⁻³`，下标 `CO₂`、`H₂O`、`C_n` | 写成 `m2`、`CO2` | 优先用给定 Unicode 上下标；若字体缺字形，换支持该码点的字体 |
| `Na⁺`、`Cl⁻`、`SO₄²⁻` | `Na+`、`SO4 2-` | 原样保留，不拆电荷 |
| `p < 0.05`、`10⁻³`、`2.5 μm` | 删除空格或乘号 | 保留数字与单位的原始写法 |

字体缺字形时：

1. 在 `plan.json` 的 `label.font` 里给出 `path`，指向支持全部字符的字体文件；或
2. 让 `scripts/layout.py` 按 `need_cjk` 自动找字体，并把实际用的字体写进 `layout.json`；
3. 仍缺字形时，`result.json` 的 `status` 不得为 `success`，把缺失字符写进 `gaps`。

## 4 标签核对结果

`scripts/check_outputs.py` 写出 `label_check.json`，每条记录包含：

| 字段 | 内容 |
|---|---|
| `id` | 标签编号 |
| `object` | 标签对应的对象或位置 |
| `source_ref` | 给定文字所在 `case.json` 的 JSON 指针 |
| `language` | `zh` / `en` / `both` |
| `given_texts` | 从 `case.json` 抄出的原文 |
| `rendered_lines` | 实际写入图稿的每一行 |
| `bbox` | 渲染位置 |
| `font_path`、`font_size` | 实际字体与字号 |
| `status` | `ok` 或 `problem` |
| `problem_codes` | `given_missing_from_lines`、`invented_text`、`glyph_missing` 等 |

## 5 检查落点

| 查什么 | 在哪里 | 失败后 |
|---|---|---|
| 文字来源可追溯 | `scripts/plan_validate.py` 的 `given_not_in_source` | 改 `source_ref` 或 `given_texts`，不猜 |
| 没有增删字符 | 同上的 `given_missing_from_lines`、`invented_text` | 回到给定原文 |
| 字体有字形 | `scripts/check_outputs.py` 的 `glyph_missing` | 换字体或写缺口 |
| 渲染用的就是计划文字 | `scripts/compose_image.py` 只读 `layout.json` 的 `lines`；`render_report.json` 回写实际文字 | 不得另行改字 |
