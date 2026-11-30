# 多案例自测（5 份版式样本 + 真实案例）

样本由 `tests/make_cases.py` 造（版面沿用旧包 `examples/make_cases.py`，新增 `missing_glyph`；旧包只读未改）：每份写出 `<输出根>/<name>/{paper.pdf,case.json}`。生成命令：

```bash
python tests/make_cases.py <输出根>        # 需要 Python 3.10+，无第三方依赖
```

跑法（每份一份 work/out，全部落在包外）：

```bash
python run.py --stage evidence --case <输出根>/<name>/case.json --work <out根>/<name>/work --out <out根>/<name>/out
# 有 judgments.json 的那几份：--stage finalize 直接读 work/judgments.json
python run.py --stage finalize --work <out根>/<name>/work --out <out根>/<name>/out
python run.py --stage verify   --out <out根>/<name>/out
```

本表的数取自各份 `out/result.json`（`statistics` / `判断分离` / `版面假设`），实跑于 2026-11-30。

| 案例 | 版式 | status | 页 | 每页栏数 | 段落 | 块 | 表 | 公式 | 脚注 | 符号 | 版面假设 | 成立率 | 判断层 | gaps | 基线 |
|-|-|-|-|-|-|-|-|-|-|-|-|-|-|-|-|
| `single_column` | 单栏英文，编号小节 + 页眉页脚 + 参考文献 | success | 2 | 1/1 | 11 | 25 | 0 | 0 | 0 | 0 | 4/4 | 0.5 | filled 60/60 | 0 | 无 |
| `two_column` | 双栏英文，跨栏标题 + 公式编号 + 题注（无网格线） | partial | 2 | 2/2 | 12 | 26 | 0 | 1 | 0 | 0 | 0/4 | 0.0 | unjudged 0/68 | 7 | 无 |
| `table_grid` | 单栏英文，4×5 带线表格 + 表题 | success | 2 | 1/1 | 7 | 13 | 1 | 0 | 0 | 0 | 4/4 | 0.5 | filled 36/36 | 0 | 无 |
| `chinese` | 单栏中文（Type0 + UniGB-UCS2-H），摘要/章节/参考文献 | success | 2 | 1/1 | 9 | 21 | 0 | 0 | 0 | 0 | 4/4 | 0.5 | filled 52/52 | 0 | 无 |
| `missing_glyph` | 单栏英文，符号字体含不认字形 `/notaglyph` | partial | 1 | 1 | 5 | 10 | 0 | 0 | 1 | 1 | 0/4 | 0.0 | unjudged 0/28 | 5 | 无 |
| `hard_layout` | 真实案例：3 页（单/双/三栏）+ 2 表 + 2 式 + 图 + 脚注 | success | 3 | 1/2/3 | 7 | 21 | 2 | 2 | 1 | 5 | 4/4 | 0.25 | filled 66/66 | 0 | 有 |

读表说明：

- `two_column` 与 `missing_glyph` 是**故意没填 judgments.json** 的两份：前者验「有公式但没网格线的双栏」，后者验「读不出的字」。它们 `status=partial`、`判断层=unjudged`、`gaps` 非空，是设计内的结果，不是失败。
- `missing_glyph` 的 `符号=1`（α 映射成功），另 1 个字形 `/notaglyph` 进了 `未报告与不确定.读不出`，`异常.A04` 命中。
- `table_grid` 造出的网格是 6 条横线 × 5 条竖线 → 5 行 4 列；题注 `Table 2 Measured accuracy by layout class` 被当作表题注吸收，正文里以 `Table 2 lists...` 开头的句子仍判 body（见 `prompts/judgment.md` 3.9）。
- `two_column` 的 `表=0` 是对的：那份样本只有题注文字，没有矢量网格，`hyp:H3` 因此判「不成立」。
- 成立的假设条数与 `成立率` 只表示本次自评，不是基准分；`版面假设.条目[]` 里逐条有判定与依据。
- 全部 6 份都没有同名 `examples/baseline/case_<id>.json`（只有 `hard_layout` 有），因此 `baseline.来源=null`，增益标「不可比」——这是降级路径的实测，`C13` 不因此 FAIL。

## 复跑要点

- `--work`/`--out` 必须指向包外；否则包内会多出 `evidence.json` 之类运行残留。
- 换 PDF 后块 id（`P<页>-B<序>`）可能变，`judgments.json` 里的 id 要同步；对不上的条目会进 `judgments` 的「未知 id」而不是被静默忽略。
- 这 5 份是版式样本，不是平台正式案例；正式案例由平台下发，`case_id` 会变。
