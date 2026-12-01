# 最小调用示例（示例，非正式案例结果）

下面三组都是本机真实运行的输出，用来演示接口。示例输出已标明为示例，不是组织方固定案例结果。

## 输入

| 目录 | 内容 | 用来看什么 |
|-|-|-|
| `examples/case` | 3 段英文摘要 + 3 条术语 + 对应译文，含引用编号与否定句 | 正常路径 |
| `examples/defects` | 5 段，故意埋了数值、单位、图表编号、公式编号、禁用译名五类错 | 体检能不能抓出来 |
| `examples/plain` | 只有原文，没有译文也没有术语表 | 缺模型产出时怎么报 |

## 一、正常路径

```bash
# 1 取材料（不产出译文，只出 work/evidence.md）
python run.py --stage evidence --input examples/case --work work --out output
```

真实 stdout：

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "segments": 3, "sentences": 4, "glossary_terms": 3, "evidence": "work\\evidence.md"}
```

```bash
# 2 模型读 evidence.md 与 prompts/case_table.md，写 work/targets.txt 与 work/review.md

# 3 合并 + 体检
python run.py --stage finalize --input examples/case --work work --out output
```

真实 stdout：

```json
{"ok": true, "status": "blocked", "segments": 3, "sentences": 4, "translated": 3, "residue": 0, "problems": 0, "table_hit": 0, "outside": 0, "term_rate": 1.0}
```

`blocked` 的原因不是译文有问题，是这次没写 `work/review.md`：`status` 取自该文件的「状态：」一行，脚本不替它填。补上 `review.md` 再跑第 3 步，`status` 就变成模型写的那个值。

## 二、带模型记录跑一遍（`examples/defects`）

`examples/defects` 的译文故意错了五处：`122 ms→121 ms`、`5 mg→5 g`、`Fig. 2→图 3`、`(1)→(2)`、`working memory→操作记忆`。

真实 stdout：

```json
{"ok": true, "status": "partial", "segments": 5, "sentences": 5, "translated": 5, "residue": 0, "problems": 11, "table_hit": 4, "outside": 1, "term_rate": 0.75}
```

```json
{"ok": true, "stage": "evidence", "status": "awaiting_model_output", "segments": 5, "sentences": 5, "glossary_terms": 3, "evidence": "work\\evidence.md"}
```

`result.json.checks.problems` 命中的码：`Q03:num`（两段）、`Q04:unit`（两段）、`Q06:figtab`、`Q06:eqno`、`Q01:term`、`Q05:term`、`Q02:duplicate`。`term_rate=0.75`，`体检.与模型状态不符=false`（模型自报 `partial`，与体检一致）。

## 三、只有原文（`examples/plain`）

```bash
python run.py --stage finalize --input examples/plain --work work2 --out output2
```

真实 stdout 与退出码：

```json
{"ok": false, "status": "blocked", "missing": 3}
```

```text
exit code: 1
```

`result.json.gaps` 写明缺哪几段，并给出下一步：先跑 `--stage evidence`，由模型写 `work/targets.txt` 与 `work/review.md`，再跑 `--stage finalize`。脚本不代译——没有模型译文就没有成品，这是设计选择，不是失败路径。

## 产物清单

| 文件 | 内容 |
|-|-|
| `output/bilingual.md` | 成品：逐段原文与译文，末节是模型写的逐段比对与表外情形 |
| `output/result.json` | 三契约键 + `checks`（六项守恒与 problems）+ `体检` + `表外情形` + `stats` |
| `output/verify.json` | 体检明细（术语、保护标记、结构、段连续性） |
| `output/segments.json` | 段结构：角色、页码、字符区间、句边界、保护标记 |
| `output/translation_brief.md` | 译前清单 |
| `output/retranslate.md` | 有未过项时给的回译清单 |
| `work/evidence.md` | 取材料段产物，模型读它 |
| `work/review.md` | 模型写的工作记录（自报状态、逐段比对、表外情形） |
