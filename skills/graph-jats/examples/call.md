# 最小调用示例（示意输出，非正式案例结果）

## 输入

`/input/` 下四份：`case.json`、`corpus-manifest.json`、`primary-material.json`、`secondary-material.json`。

## 命令

```bash
python run.py --input /input --graph /app/output/graph.json --out /app/output
```

先由模型写出 `/app/output/graph.json`，再跑这条命令做修补与校验。

## 示意输出

```json
{"ok": true, "status": "success", "nodes": 26, "edges": 31, "repairs": 0, "failed": []}
```

`check_report.md` 摘要：

| 码 | 通过 | 说明 |
|-|-|-|
| G06 | 是 | 证据非原文子串 0 |
| G10 | 是 | 节点缺 paragraph_id 0/23 |
| G14 | 是 | merge 候选不是节点 id 0 个 |

单篇输入时 `status=partial` 并列出缺哪篇；输入目录空时 `status=blocked` 并写 `missing_input.md`。

说明：以上为接口演示，不是正式案例结果。
