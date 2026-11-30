# 最小调用示例

> **示例**：下面的输入、命令与输出都是示例，不是平台正式案例结果。正式案例由平台下发，`case_id` 会变。示意输出取自本包在示例材料上的一次实跑。

## 1 示例输入

| 项 | 值 |
|-|-|
| `case.json` | `examples/case.json`（`case_id=example-hard-layout`，`output_contract` 三项） |
| 材料 | 一份 3 页、595×842 的合成论文 PDF：首页单栏（图 + 编号公式 + 脚注），第 2 页双栏（两张矢量表 + 第二个公式 + 参考文献），第 3 页三栏；含带 `/Differences` 的符号字体 |

正式案例只需把 `--case` 指到平台给的目录（里面有 `case.json` 与 PDF）。

## 2 调用

```bash
# 1 取证：出 evidence.json / evidence.md / worklist.md
python run.py --stage evidence \
  --case /input/case.json \
  --pdf /input/paper.pdf \
  --work /app/work \
  --out /app/output

# 2 判断：读 /app/work/worklist.md 与 prompts/judgment.md，写 /app/work/judgments.json
#    （这一步由你——调用方模型——完成，脚本代不了）

# 3 组装与回核：出 parsed.md、blocks.json、tables/、result.json
python run.py --stage finalize \
  --work /app/work --out /app/output

# 4 自查
python run.py --stage verify --out /app/output
```

示例材料上的实际输出：

```text
evidence: pages=3 bands=21 tables=2 equations=2 figures=1 footnotes=1 excluded=9 symbols=5 continuations=5 backend=builtin 0.07s
finalize: status=success checks=16 gaps=0 facts=18/18 证据=18 0.28s
verify: PASS（status=success，checks=16，门全过，parsed.md 与 blocks 对齐）
```

## 3 示意输出（示例）

`out/parsed.md` 片段：

```markdown
# 解析结果：hard-layout

> 文档标题（从角色 `title` 的块取）：Recovering Figures, Formulas and Footnotes

<!--page 1-->

<!--P1-B01-->
# Recovering Figures, Formulas and Footnotes

<!--P1-B04-->
## Abstract

<!--P1-B05-->
We test a parser on a page that carries an embedded image, a numbered equation ...

<!--FIG1-->
[图 FIG1] page=1 bbox=(185.0, 420.0)-(405.0, 570.0) 像素=8×8

*Figure 1 Parsing pipeline with figure placement*

<!--EQ1-->
**公式 (1)**（page 1，bbox=[150.0, 322.0, 261.25, 340.0]）

$$ λ = Σ α x² / N_k $$

依据：上标 `2` 字号 6.5、基线 +7；下标 `k` 字号 6.5、基线 -4
```

`out/result.json` 片段：

```json
{
  "case_id": "hard-layout",
  "output_contract": ["阅读/解析结果", "证据与边界", "运行状态"],
  "status": "success",
  "阅读/解析结果": {
    "docmeta": {"title": "Recovering Figures, Formulas and Footnotes",
                "authors": ["Q. Zhang*", "L. Wang", "M. Ito"],
                "running_head": "Journal of Hard Layouts, Vol. 3, No. 1, 2025"}
  },
  "checks": [{"id": "C03", "判据": "每个块都有模型判的角色…", "门": true,
              "结果": "pass", "证据": "bands=21，已判=21，缺=[]", "decided_by": "model"}],
  "gaps": [],
  "baseline": {"来源": "examples/baseline/case_<case_id>.json",
               "汇总": {"事实总数": 18, "基线命中": 13, "基线带证据": 9,
                        "本次命中": 18, "本次带证据": 18, "增益命中": 5, "增益带证据": 9}},
  "判断分离": {"取证": {"记录": "work/evidence.json", "decided_by": "rule"},
               "判断": {"记录": "work/judgments.json", "decided_by": "model"},
               "回核": {"记录": "work/recheck.json", "结果": "pass"}}
}
```

## 4 示例基线

`examples/baseline/case_<case_id>.json` 是同一份示例材料上的白模读数（18 条事实 + 指标），由 `run.py` 默认读取。它：

- 期望值来自 PDF 内容流与页面文字，不是从任一侧产物抄的；
- 基线档由模型读白模产物逐条判，每条带「依据」引文；
- 换案例时另写一份 baseline 并 `--baseline` 指过去；没有 baseline 时 `status` 至多 `partial`，`gaps.G04` 写明。

## 5 别踩

- **别把示例输出当正式结果**：`case_id=example-hard-layout` 与 `hard-layout` 不是同一案例。
- **别让 `--work`/`--out` 指向包内**：包内只许文本资源，运行残留会破坏文件数与体积约束。
- **别跳过第 2 步**：跳了之后 `status` 至多 `partial`，`gaps` 出 `G01/G02`（实测见 `tests/README.md` T1）。
