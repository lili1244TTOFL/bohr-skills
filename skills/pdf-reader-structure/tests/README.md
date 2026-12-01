# 回归测试说明

本目录是复核用的最小测试集，不含预生成答案。**测试输入不放在包里**（包只收 `.md/.py/.json/.yaml/.txt`），由包内脚本现场生成。

## 一、造输入

```bash
# 4 份合成版式（单栏 / 双栏 / 表格 / 中文），各 2 页
python examples/make_cases.py <包外目录>
python examples/make_hard.py <包外目录>          # 3 页：单栏+双栏+三栏 + 2 表 + 2 公式 + 图 + 脚注
python examples/make_garble.py --src <上面的 paper.pdf> --out <包外目录>/garble.pdf --rate 0.7
```

加密样本与空白页样本自己造（例如用 pypdf：`writer.encrypt("1234")`；`writer.add_blank_page(...)`）。

## 二、跑

```bash
python run.py --pdf <包外目录>/paper.pdf --work <包外目录>/w --out <包外目录>/o --case-id demo
```

`--work`/`--out` 必须指向包外，否则会在包内留运行残留。

## 三、判什么

跑完读 `result.json`，逐项核对：

| 检查项 | 期望 | 说明 |
|-|-|-|
| `status` | `success` / `partial` / `undetermined` / `refused` 四值之一 | 加密样本应 `refused`；空白页应 `undetermined`；乱码样本应 `partial` 且 E04 命中 |
| `checks.文字覆盖率` | ≥ 90% | 差额必须在 `gaps` 写明来源（页眉页脚、旋转文字） |
| `checks.区块均有依据` | 分子=分母 | `blocks.json` 每块都有 `why` |
| `checks.页眉页脚已剔除` | 有页眉页脚时为 true | 真论文无重复页眉时该项为 false 且 detail 写明「未检出」 |
| `sections` | 有 `children` 的树，层级按编号点数 | 全平级说明标题判据退化 |
| `tables` | 有网格的带 `n_rows/n_cols`；无网格的带 `caption` 与 `why` | 只认表题、没有矩阵的表也必须能被识别 |
| `页边与图内文字` | pypdf 能抽出而版面没覆盖的行，带页号 | 空数组 = 没有遗漏，或没跑 pypdf |
| `判断层.status` | 无 `judgments.json` 时必须是 `provisional`，且 `block_sections.json` 的 `by` 全是「脚本候选（未经模型复核）」 | 出现 `filled` 或 `by=调用方模型` 而目录里没有 `judgments.json`，说明脚本冒充模型判断 |
| `gaps` | 每条能指回输入或注明「材料未给」 | 空泛的缺口不算数 |

## 四、稳定性

同一输入跑两次，`result.json` 除 `manifest`（路径、耗时）与 `deliverables` 的绝对路径外应完全相等。不相等说明有非确定性来源，须在 `docs/对比与边界.md` 记一条。

## 五、对照

```bash
python examples/baseline/measure.py --base <白模产物目录> --skill <本包 out 目录>
python examples/baseline/compare_extractors.py --pdf <同一份 PDF> --skill <本包 out 目录>
```

前者比结构与证据字段，后者比 pypdf 纯文本。两份结果落进 `examples/baseline/baseline_阅读01.json`（`result.json.baseline` 读同一份）。

## 不做的

- 不预置期望输出的完整副本（会与真实案例混淆）
- 不在此目录放 `.docx/.pdf/.bib/.tex/.tsv`；PDF 现场生成
