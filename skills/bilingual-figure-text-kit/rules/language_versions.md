# 语言版本与中英对照

## 1 语言由案例决定，不由提示词决定

- 必须从 `case.json` / `task.md` 的语言字段读取要求，把该字段的 JSON 指针写进 `plan.json` 的 `language_source_ref`。
- `scripts/plan_validate.py` 解析该指针并规范化语言，要求与 `plan.target_language` 一致；不一致报 `language_version_mismatch`。
- 不能因为任务提问用了中文，就把要求英文的图稿改成中文；反过来也一样。

## 2 规范化取值

| 案例写法（示例） | 规范值 `target_language` | 行顺序 | 输出图稿 |
|---|---|---|---|
| `English`、`en`、`英文` | `en` | 仅英文 | 只生成英文版 |
| `Chinese`、`zh`、`中文` | `zh` | 仅中文 | 只生成中文版 |
| `bilingual`、`中英双语`、`中文+英文`、`中英对照` | `bilingual_zh_en` | 中文在上、英文在下 | 双语版 |
| `English+Chinese`、`en-zh`、`英文/中文` | `bilingual_en_zh` | 英文在上、中文在下 | 双语版 |

- 对照表本身规定了先后顺序时，以对照表为准；没有规定时默认中文在上、英文在下，并把该假设写进 `plan.limits`。
- 案例只要求一种语言时，不额外生成另一种语言版本；双语版才同时渲染两种文字。

## 3 文字从哪里来

- 双语标签的 `given_texts` 必须同时包含对照表里的中文与英文原文，`lines` 按目标顺序排列；`line_languages` 与 `lines` 一一对应。
- 单语标签只取要求语言的原文；`given_texts` 里不要混入另一语言，除非它是该术语的规范写法（如中文标签里的 `pH`、`DNA`）。
- 对照表没有给出的语言：不翻译、不猜。写进 `gaps`，`status` 记 `partial`，其余标签照常完成。
- 不擅自增删术语中的限定语，不为了排版把中英两行合并成一行。

## 4 每行语言记录

`plan.json` 的每个标签写 `language` 与可选 `line_languages`：

```json
{
  "id": "L1",
  "language": "both",
  "lines": ["温度（°C）", "Temperature (°C)"],
  "line_languages": ["zh", "en"],
  "given_texts": ["温度（°C）", "Temperature (°C)"]
}
```

- `scripts/textrules.py` 会检查：含中文字符的行不能标成 `en`；双语标签在对照表同时给出中英文时，`lines` 必须同时出现两种语言；单语标签出现错误语言且原文另有正确语言时，报 `wrong_language_version`。
- 科学中性写法（`pH`、`CO₂`、`n = 3`）本身不含 CJK，`language_of_text` 会判为 `en`；在中文行里作为术语出现时，按整行标注 `zh` 即可，检查只看“含 CJK 却标成 en”这一种明确错误。

## 5 失败处理

| 情况 | 行为 | `status` |
|---|---|---|
| 案例语言字段缺失或无法识别 | 不猜；在 `gaps` 写明找不到哪个字段 | `partial` 或 `blocked` |
| 只给了部分标签的目标语言文字 | 完成有文字的标签，缺的写 `gaps` | `partial` |
| 中英对照两列互相矛盾 | 不自行选一列；写 `gaps` | `partial` |
| 要求双语但某标签只有一种语言且无对照 | 不翻译；该标签标缺口 | `partial` |
