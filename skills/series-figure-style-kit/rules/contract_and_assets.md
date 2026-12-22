# 契约、资产映射与结果文件

本文件规定 case.json 的读法、`asset_map.json` 的写法、`result.json` 的组装方式。

## 1 先找 output_contract

运行：

```powershell
python scripts/inspect_case.py --input /input --out /app/work/case_summary.json
```

输出里的 `contract` 段会列出 `output_contract` 的字段。字段名以 case.json 的真实键名为准，不按英文近义词猜。

把字段名写入 `/app/work/contract_fields.json`：

```json
["figures", "asset_mapping", "style_config"]
```

如果 `output_contract` 是 JSON Schema，取 `properties` 的键；如果它是对象映射，取对象的键；如果它是字符串指向 schema 文件，先读那个文件。没有找到时，把字段来源写进 `gaps`，不要编一组字段。

## 2 写工作文件

| 文件 | 内容 |
|---|---|
| `/app/work/case_full.json` | `inspect_case.py` 保存的完整 case 副本 |
| `/app/work/case_summary.json` | 文件、图片、文字、颜色、字体、契约字段的索引 |
| `/app/work/style.json` | 从 `templates/style.tokens.json` 起稿并填好的样式配置 |
| `/app/work/asset_map.json` | 从 `templates/asset_map.example.json` 起稿并填好的资产映射 |
| `/app/work/plan.json` | 每张图的模式、来源、输出、内容清单、normalize 或 compose 配置；已知限制写 `plan.limits`，会被并入 `result.json.limits` |
| `/app/work/contract_fields.json` | 本案例要求的输出字段名 |
| `/app/work/contract_map.json` | 每个字段对应的值、产物、状态和说明 |
| `/app/work/image_model_log.json` | 实际生图调用记录；没有调用也要写 `used: false` |
| `/app/work/render_report.json` | `render.py` 生成的渲染结果 |
| `/app/work/output_checks.json` | `check_outputs.py` 生成的核对结果 |
| `/app/work/reports/` | 每张图的 normalize 或 compose 报告 |

## 3 asset_map.json

每个资产写：

```json
{
  "id": "mitochondria",
  "source": "assets/mitochondria.svg",
  "kind": "svg",
  "semantic": "mitochondria",
  "recolor": "monochrome",
  "tint": "primary",
  "used_in": [
    {"figure": "fig_a", "count": 2, "roles": ["object"], "source_ref": "figures/fig_a.svg#mito1;figures/fig_a.svg#mito2"}
  ]
}
```

| 字段 | 规则 |
|---|---|
| `id` | 包内唯一，plan 和替换项用它引用 |
| `source` | 相对 case 根或绝对路径；文件必须存在 |
| `kind` | `svg`、`raster`、`image` 或 `generated` |
| `semantic` | 对象名称；不要用文件名代替语义 |
| `recolor` | `preserve`、`monochrome` 或 `palette`；没有要求时用 `preserve` |
| `tint` | 换色时的目标角色或颜色，例如 `primary` |
| `used_in` | 每张图用了几个；`count` 必须与输出 SVG 里 `data-asset-id` 的出现次数一致 |

`object_to_asset` 写对象到资产的对应规则；一张图里有多个同类对象时，写清每个对象用哪个资产、数量是多少。

## 4 contract_map.json

每个案例字段一项：

```json
{
  "fields": {
    "figures": {
      "value": ["figures/fig_a.svg", "figures/fig_a.png"],
      "artifacts": ["figures/fig_a.svg", "figures/fig_a.png"],
      "status": "full",
      "note": ""
    },
    "asset_mapping": {
      "value": "asset_map.json",
      "artifacts": ["asset_map.json"],
      "status": "full",
      "note": ""
    },
    "style_config": {
      "value": "style.json",
      "artifacts": ["style.json"],
      "status": "full",
      "note": ""
    }
  }
}
```

| 字段 | 规则 |
|---|---|
| `value` | 该案例字段要的值；可以是路径、路径列表或内联对象 |
| `artifacts` | 这个字段依赖的产物路径；相对 `/app/output` 或绝对路径 |
| `status` | `full`、`partial` 或 `missing` |
| `note` | 缺什么、为什么缺，或图片限制 |

`assemble_result.py` 把 `value` 写到 `result.json` 的顶层字段名下；字段名保持 case.json 原样，不改写、不翻译。

## 5 style.json

`style.json` 是系列图的可复用样式配置。顶层的 `palette`、`typography`、`stroke`、`icons`、`layout`、`classes` 见 `rules/style_system.md`。至少写：

- 调色板角色和值；
- 字体族与回退；
- 字号角色；
- 线宽角色；
- 样式类；
- `_provenance`：每组取值的来源（案例原文、参考图共识或模板默认）。

新增图稿时，复用同一个 `style.json`；不要为新图另建一份互不兼容的样式表。

## 6 result.json

`assemble_result.py` 生成 `/app/output/result.json`。结构：

```json
{
  "figures": ["figures/fig_a.svg", "figures/fig_a.png"],
  "asset_mapping": "asset_map.json",
  "style_config": "style.json",
  "case_id": "case-id",
  "status": "success",
  "deliverables": [],
  "gaps": [],
  "limits": [],
  "evidence_unit": "...",
  "source_refs": [],
  "checks": {},
  "output_contract": {},
  "meta": {}
}
```

规则：

- `case_id` 必须与 case.json 一致。
- 案例要求的每个 `output_contract` 字段都在顶层，字段名不改。
- 我们的附加信息放在 `status`、`deliverables`、`gaps`、`limits`、`evidence_unit`、`source_refs`、`checks`、`output_contract`、`meta`。如果案例字段与这些名字冲突，冲突的附加信息放在 `meta`。
- `status` 取 `success`、`partial`、`blocked`、`undetermined`、`refused`。检查有错、字段缺失、资产数量不符或路径不存在时，不得写 `success`。
- `gaps` 写缺什么、为什么缺、影响了哪一项。不要把“没做”写成“做不了”或“已完成”。
- 不写账号、密码、令牌、API Key。
- 产物路径默认相对 `/app/output`；案例指定绝对路径时按案例。

## 7 交付前检查

```powershell
python scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
python scripts/assemble_result.py --case /input/case.json --case-root /input --plan /app/work/plan.json --style /app/work/style.json --asset-map /app/work/asset_map.json --work /app/work --out /app/output
python scripts/check_outputs.py --plan /app/work/plan.json --case-root /input --out /app/output --work /app/work
```

最后一条检查通过后再收尾。检查报错时修改图、样式、资产或契约映射，不改检查器放行。
