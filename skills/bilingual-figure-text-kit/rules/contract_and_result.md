# 输出契约、标签核对与 result.json

## 1 契约字段从运行时 case.json 读取

- `case.json` 的 `output_contract` 是字段名的唯一来源；字段名原样写到 `result.json` 顶层，不改写、不翻译、不猜近义词。
- `work/contract_map.json` 逐个字段写明值或产物路径，例如：

```json
{
  "case_id": "case-01",
  "fields": {
    "updated_image": {"value": "figures/fig1_updated_en.png", "artifact": "figures/fig1_updated_en.png", "status": "full"},
    "label_check": {"value": "label_check.json", "artifact": "label_check.json", "status": "full"}
  }
}
```

- 字段没有映射、产物文件不存在或没有值，`assemble_result.py` 会写 `gaps` 并把 `status` 降为 `partial`。
- 契约字段与内部信息键（如 `gaps`、`meta`）同名时，契约字段仍按原名写在顶层，内部信息改放到 `internal_<key>`；与 `case_id`、`status` 同名时无法两全，写 `contract_field_name_collision` 并降为 `partial`。
- 平台没有在 `case.json` 里给出 `output_contract` 时，不自行编字段；保留 `case_id`、`status` 等通用字段，并在 `warnings`/`limits` 说明。

## 2 运行时要交的文件

| 文件 | 位置 | 说明 |
|---|---|---|
| 更新后的图片 | `/app/output/<output_image>` | 只生成案例要求的语言版本 |
| 标签核对结果 | `/app/output/label_check.json` | 每个标签的原文、实际行、字体、位置、状态 |
| `result.json` | `/app/output/result.json` | `case_id` + `output_contract` 字段 + 状态与证据 |

## 3 result.json 字段

| 字段 | 内容 |
|---|---|
| `case_id` | 与 `case.json` 一致 |
| 每个 `output_contract` 字段 | 字段名原样在顶层，值为路径或内联对象 |
| `status` | `success` / `partial` / `blocked` / `undetermined` / `refused` |
| `deliverables` | 产物路径、角色、是否存在 |
| `gaps` | 缺什么、为什么、影响哪项 |
| `limits` | 字体回退、未调用生图、位图读取等限制 |
| `label_check_path` | 标签核对结果文件路径（与契约里的 `label_check` 字段分开，互不冲突） |
| `output_contract` | 每个契约字段的映射状态（`full` / `missing`） |
| `checks` | 标签数、通过数、契约字段数与映射数 |
| `evidence` | `unit` 与逐标签 `items`（`source_ref`、`given_texts`、`rendered_lines`、`bbox`） |
| `evidence_unit` | `source_ref = case.json:<json_pointer> | task.md:<line> | <input_path>+bbox` |
| `source_refs` | 每个标签引用到的来源（`case.json` 指针或 `task.md` 行号） |
| `meta` | 计划、布局、案例、工作目录与生成时间 |

## 4 状态怎么定

`assemble_result.py` 从 `work/output_checks.json` 推导，模型不能把失败写成成功：

- `success`：检查 0 错误、所有契约字段已映射、产物存在。
- `partial`：存在检查错误、缺契约字段、缺产物或检查文件。
- `blocked`：源图或计划缺失，无法完成。
- `undetermined`：输入齐全但无法判定（如语言要求互相矛盾）。
- `refused`：要求超出题面边界（如要求自行翻译未给定的术语）。

`plan.status` 只能写得更谨慎（`partial`/`blocked` 等），不能覆盖检查失败。

## 5 证据粒度

- 文字来源：`case.json:<json_pointer>`，如 `case.json:/labels/0/new_text`；给定文字只写在任务书时用 `task.md:<行号>`，如 `task.md:12`。
- 图稿位置：`<input_path>+bbox` 或 `label_check.json` 里该标签的 `bbox`。
- 每条标签都要能回到给定文字所在节点；找不到就写 `gaps`。

## 6 检查落点

| 查什么 | 位置 |
|---|---|
| 字段是否齐全、是否映射 | `scripts/check_outputs.py` 的 `contract_field_unmapped` |
| 结果字段与状态 | `scripts/assemble_result.py` |
| 标签核对记录 | `scripts/check_outputs.py` 写 `label_check.json` |
