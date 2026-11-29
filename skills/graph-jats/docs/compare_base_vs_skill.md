# 基线 vs Skill：同输入对照

输入：`examples/` 下两份材料（primary-material.json、secondary-material.json）与 case.json、corpus-manifest.json。
两组用同一输入、同一交付规格（节点/边/merge/conflict/query 五段结构，边必须带 source_id+paragraph_id+原文短引）。

## 产物

| 组 | 文件 | 节点 | 边 | 查询 | 实体类型 | 跨篇边（两侧证据） | 边带归属 |
|-|-|-|-|-|-|-|-|
| 白模 | `blind_base_1.json` | 24 | 22 | 4 | 5/8 | 0 | 0 |
| 白模 | `blind_base_2.json` | 24 | 23 | 4 | 5/8 | 0 | 0 |
| Skill | `examples/graph.example.json` | 23 | 23 | 6 | 8/8 | 4 | 23 |

## 硬标准（17 条）

| 组 | 失败项 |
|-|-|
| Skill | 无 |
| 白模 1 | M3（节点缺段落定位）、M7（跨篇边无两侧证据）、M8（交件状态与契约字段） |
| 白模 2 | 同上 |

## 结论

Skill 在三项硬标准上全过，白模三项全挂。图内容上，Skill 的实体类型 8/8、跨篇边 4 条（两侧证据齐）、每条边带 attribution；白模 5/8、跨篇 0 条、无归属。

复算：

```powershell
$py="C:\Users\1244\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
& $py F:\skill_runs\_audit\std_check.py F:\finalber\_c15run\graph.json F:\finalber\_c15run\result.json
```
