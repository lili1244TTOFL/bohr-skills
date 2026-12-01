# 最小调用示例（示例，非正式案例结果）

## 输入（`examples/` 下，可跑）

| 文件 | 内容 |
|-|-|
| `examples/sample.md` | 样例稿（中文，44 句、12 段，原稿自带 `[1]`…`[11]`） |
| `examples/refs.txt` | 样例稿原有文献表 |
| `examples/lib/enw_sample.txt` | EndNote 导出样例（字段映射用） |
| `examples/make_docx.py` | 把 `sample.md` 转成 docx |
| `examples/case.json` | 示例 `output_contract`，演示契约回显 |

## 两段式命令（在包根跑）

```bash
# 1 取证：只出材料
python run.py --stage evidence --input examples --work /tmp/w --out /tmp/o

# 2 中间由模型改稿（这里用示意内容代替）
#    /tmp/w/manuscript.md   在段落里写 [n]
#    /tmp/w/references.md   逐条渲染文献表
#    /tmp/w/evidence.md     每条引用的依据
#    /tmp/w/review.md       状态 + 表外情形 + 交作者项

# 3 复核：写回 docx、核验、落 result.json
python run.py --stage finalize --input examples --work /tmp/w --out /tmp/o
```

## 示意输出（2026-12-01 实跑）

第一段 stdout：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output",
 "paragraphs": 12, "sentences": 44, "paragraphs_in_manuscript": 10,
 "entries": 14, "cite_candidates": 39}
```

第二段 stdout：

```json
{"ok": true, "stage": "finalize", "status": "partial",
 "problems": [], "gaps": [], "entries": 11, "markers": 11, "mismatch": false}
```

`/tmp/o/result.json` 摘要：

```json
{"status": "partial",
 "体检": {"原稿段落": 12, "正文标记": 11, "文献条目": 11,
          "检查": {"编号连续": true, "首现递增": true, "标记与条目一致": true, "上标数一致": true},
          "未过项": [], "与模型状态不符": false}}
```

`/tmp/o/` 产物：

| 文件 | 实测 |
|-|-|
| `sample_cited.docx` | 可编辑稿；11 个上标 run；文末文献表按 `references.md` 重写成 11 条 |
| `refs_rendered.txt` | 11 条，`[n] 条目` |
| `result.json` | 三个中文字段 + `体检` + `changes` + `gaps` |
| `report.md` | 人读版：状态、未过项、缺口 |

第四步的 `review.md` 写 `partial` 时 `status=partial`；如果写 `success` 而体检有未过项，`体检.与模型状态不符=true`，`status` 仍是 `success`（脚本不改）。以上为示例数据，不是平台固定案例的结果。
