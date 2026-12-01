# 回归（两段式）

```bash
python tests/run_cases.py          # 四个案子，全部本地跑，不需要模型
python tests/run_cases.py --keep   # 保留临时目录看中间产物
```

四个案子都走同一条链：`run.py --stage evidence` 出材料 → 夹具模拟 DS 改稿/写三份文件 → `run.py --stage finalize` 复核 → 断言 `out/result.json`。

| 案子 | 夹具做什么 | 期望 |
|-|-|-|
| `no_model` | 不动 `manuscript.md` | `status=awaiting_model_output`，不产 `*_cited.docx` |
| `success` | 去掉原稿自带标记，插 `[1]` `[2]`；`references.md` 两条、`evidence.md` 两行、`review.md` 写 `success` | `status=success`、`体检.未过项` 空、编号连续且首现递增、产出 docx |
| `overclaim` | 同上，但 `references.md` 只给 `[1]`，`review.md` 仍写 `success` | `体检.与模型状态不符=true`，`status` 仍是 `success`（脚本不改） |
| `original_changed` | 改一个字的措辞再加 `[1]`，`review.md` 写 `partial` | 报「原文被改过」，`status=partial` |

断言写在 `tests/run_cases.py` 里，逐条打印 PASS/FAIL，退出码 0 表示全过。

## 夹具为什么这么写

- 原 `examples/sample.md` 自带 `[1]…[11]`：夹具先把这些字面标记去掉，再自己插两条，引用编号才可控。
- `references.md` 的条目从 `work/library_merged.json` 现取现渲染，避免夹具里写死文献。
- `overclaim` 与 `original_changed` 验的是「脚本只报不改」：状态由 `review.md` 决定，体检只加一条「与模型状态不符」或一条未过项。

## 加新案子

1. 在 `run_cases.py` 的 `run_case()` 里加一个分支，写它要的 `work/*.md`；
2. 在 `main()` 的列表里加名字；
3. 断言尽量贴 `result.json` 的字段（`status`、`体检.未过项`、`体检.检查`、`体检.与模型状态不符`），不要断言实现细节。
