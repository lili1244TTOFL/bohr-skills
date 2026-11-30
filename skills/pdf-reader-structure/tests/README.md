# 回归测试说明

本目录只放说明、造样本脚本与实测表（`cases.md`），不放预生成答案、不放样例 PDF。测试一律把 `--work`/`--out` 指向包外临时目录。

## 跑法

```bash
PY=python    # 3.10+，无第三方依赖
CASE=<案例目录，里面有 case.json 与 paper.pdf>
OUT=<包外临时目录>

# T0 主路径
$PY run.py --stage evidence --case $CASE --work $OUT/work --out $OUT/out
# stdout 会打印「下一步请你填写 <work>/judgments.json」；按 work/worklist.md 与 prompts/judgment.md 写出它
$PY run.py --stage finalize --work $OUT/work --out $OUT/out
$PY run.py --stage verify --out $OUT/out          # 期望退出码 0，打印 verify: PASS

# 自己造版式样本（5 份，含缺字）
$PY tests/make_cases.py <输出根>
```

## 五个用例（都实跑过，下面是实测值）

### T1 判断层缺失：`status` 必须掉下来，且脚本不许代写判断文件

不写 `judgments.json` 直接 `finalize`：

```text
finalize: status=partial checks=19 gaps=7 facts=13/18 证据=13
  FAIL C03 每个块都有模型判的角色 | bands=21，模型判=0，规则代判=21
  FAIL C04 每个续接候选都有模型判定 | 候选=5，未判=5
  FAIL C08 文档有但产物缺=['abstract']
  FAIL C18 版面假设 | 假设=4，已判=0
gaps: G01, G02, G03, G07, G05, G05, G05
```

同时核六件事（这是判断回流的关键）：

| 项 | 期望 | 实测 |
|-|-|-|
| `result.json.判断分离.判断.status` | `unjudged` | `unjudged` |
| `result.json.判断分离.判断.decided_by` | `rule` | `rule` |
| `work/judge_auto.json` | 存在，首句写「脚本代行…不是模型判断」 | 存在 |
| `work/judgments.json` | **不存在**（脚本不写模型文件名） | 不存在 |
| `checks.C17` | pass（status 与模型判 0/21 一致） | pass |
| `异常 A07` | 命中 = true | true |

判据：`status` 必须是 `partial`（不是 `success`）；`gaps` 非空；`A07 命中=true`；`verify` 在这条上**会 FAIL**（门没过是应该的）。**若这条能写出 `success`，或 `判断层.status` 写成 `filled`，说明判断层是空的却硬报通过。**

### T2 稳定性：同输入两次，产物逐字节相同

```bash
# 两次分别跑 evidence + 复制同一份 judgments + finalize
```

实测（2026-11-30）：

| 项 | 结果 |
|-|-|
| `status` | 两次都是 `success` |
| `checks` 19 条 (id, 结果) | 完全相等 |
| `blocks.json` | 完全相等 |
| `版面假设.条目` | 完全相等 |
| `parsed.md` sha256 前 16 位 | 两次都是 `abc595a97f2162cb` |
| `statistics` | **除 `elapsed_s` 外全等**（`elapsed_s` 是本次耗时，必然变） |

判据：除时间字段外任一不等，说明有非确定性来源（随机序、缓存、遍历顺序），要在 `docs/对比与边界.md` 记一条。

### T3 材料缺失：`blocked`，不是 `partial`

```bash
$PY run.py --stage evidence --case F:\nonexistent\case.json --work $OUT/work --out $OUT/out
$PY run.py --stage finalize --work $OUT/work --out $OUT/out
$PY run.py --stage verify   --out $OUT/out
```

实测：

```text
finalize: status=blocked checks=19 gaps=14 facts=0/18
异常 A06 命中 = true，观测 = 缺失=['F:\nonexistent\case.json\case.json', 'case.json 不可读', ...]
verify: PASS（status=blocked，checks=19，门全过，parsed.md 与 blocks 对齐）
```

判据：`status=blocked`、`gaps` 写清找过的路径、`verify` 对 `blocked` 只要求 `gaps` 非空（不要求门全过）。

### T4 提示词确实进了交给模型的材料

```bash
grep -c "判断须知" <work>/worklist.md                     # ≥1
head -6 <work>/worklist.md                                # 第 5 行是「## 0 判断须知（prompts/judgment.md 原文…）」
grep -c "版面假设" <work>/layout_hypothesis.md            # ≥1（四条假设 + 回填要求）
python -c "import json;d=json.load(open(r'<work>/recheck.json',encoding='utf-8'));print(len(d['回核提示']['原文']))"   # >1000
grep -n "prompts/" environment/resources.yaml             # 第 19、20 行登记两份提示词
```

实测：`worklist.md` 16.9KB、`layout_hypothesis.md` 有 4 条 `hyp:H1-H4`、`recheck.json.回核提示.原文` 1585 字符、`resources.yaml:19-20` 登记两份。任一条不成立说明提示词是摆设。

### T5 多案例：5 份版式样本各跑一次

```bash
$PY tests/make_cases.py <输出根>
# 逐份 evidence/finalize/verify
```

实测表见 `tests/cases.md`：`single_column`/`table_grid`/`chinese` 与真实案例 `hard_layout` 均 `success`；`two_column` 与 `missing_glyph`（故意不填判断）为 `partial` + `unjudged`，`gaps` 非空。**没有一份出现脚本异常或 `blocked`。**

### T6 包内文件清点

```powershell
$root = <包目录>
$pkg = Get-ChildItem $root -Recurse -File | Where-Object { $_.FullName -notmatch '\\_(bare|v1|v2|cases)\\' }
"文件数 {0}，最大 {1} 字节，合计 {2} KB" -f $pkg.Count,
  ($pkg | Measure-Object Length -Maximum).Maximum,
  [math]::Round((($pkg | Measure-Object Length -Sum).Sum)/1024, 1)
$pkg | Group-Object Extension | ForEach-Object { "{0} x {1}" -f $_.Name, $_.Count }
Get-ChildItem $root -Recurse -Directory -Filter '__pycache__'
```

判据：扩展名只有 `.md/.py/.json/.yaml/.txt`；文件数 ≤ 50；单文件 ≤ 500KB；合计 ≤ 2MB；无符号链接；**没有 `__pycache__`**（`run.py` 里已设 `sys.dont_write_bytecode = True`）。

## 做不到的

- 不能验「判得对不对」：`role`、段落合并、公式渲染的对错要人或评审看 `work/worklist.md` 与 `out/parsed.md`。脚本只能验计数与守恒。
- 不能替代平台对照：白板与三案例对照由平台生成（题面第 24、78 行），本目录的 T0-T6 只是自检。
- 5 份样本是造出来的版式样本，不是平台正式案例；它们能测版式，测不了真实论文的内容分布。
- 不在这里放期望输出的完整副本（会与正式案例混淆）；对照结论在 `docs/对比与边界.md`。
