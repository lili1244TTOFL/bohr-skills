# 产物 schema

## 目录

```
out/methods_section.md   正文章节
out/params.tsv           参数表（八列）
out/evidence.md          证据表（三列）
out/review.md            状态与缺口
out/result.json          结构化结果
work/inventory.tsv       材料事实清单（脚本生成）
```

## params.tsv

| 列 | 说明 |
|-|-|
| 名称 | 参数或指标名 |
| 取值 | 与来源行逐字一致 |
| 单位 | 无单位写 `-` |
| 作用对象 | 优化器 / 训练集 / 验证集 / 评测 |
| 来源 | `文件:行号`；推导行给 ≥2 个 |
| 写入正文 | `是` / `未写入：理由` |
| 类型 | `条件` / `结果` / `推导` |
| 推导 | 推导行写算式，其它留空 |

## evidence.md

`来源 | 正文片段 | 论断`。正文片段必须是正文里连续出现的一段原文；推导行的论断写「由哪两行算出」。

## result.json

```json
{
  "case_id": "demo",
  "output_contract": ["目标产物", "事实与来源映射", "版本与边界"],
  "目标产物": {"path": "out/methods_section.md", "chars": 6665, "sections": 12},
  "事实与来源映射": {"unit": "文件:行号", "rows": 61, "sources": 41},
  "版本与边界": {"状态": "partial", "人工确认项": ["…"], "材料缺口": ["…"]},
  "运行状态": {"status": "partial", "reason": "材料缺测试集指标"},
  "coverage": {"清单项": 56, "覆盖": 56, "比例": 1.0},
  "gaps": ["…"]
}
```
