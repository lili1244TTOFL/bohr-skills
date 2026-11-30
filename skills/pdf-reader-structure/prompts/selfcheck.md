# 回核提示（`finalize` 之后读这一份）

`finalize` 会写 `work/recheck.json` 与 `result.json.checks`。这一步不是重跑，是**读回核结果，决定补判还是认账**。

## 1 先看门

门 = `checks[].门 == true`。任何一条 `结果=fail`，`status` 最多 `partial`，并且 `gaps` 里会有一条 `G05`。

| fail 的门 | 说明什么 | 先改哪里 |
|-|-|-|
| C02 | 有块缺 bbox 或越界 | `lib/layout.py` 的成块 bbox；或块被误判成正文 |
| C03 | 有块没判 | 补 `work/judgments.json` 的 `bands`，别用规则顶 |
| C04 | 续接候选没判 | 补 `续接[]` |
| C05 | 表格行列不齐或两表重叠 | 看 `evidence.tables[]` 的网格线；两表 bbox 相交说明线被误连 |
| C06 | 公式没渲染、上下标没字号依据、渲染用了取证集里没有的字符 | 改 `公式[].渲染`；字符超集说明你添了字 |
| C07 | 图缺 bbox 或题注；或图数与落点数不符 | 看 `figures[]` 与 `pages[].images` |
| C09 | 同栏顺序不单调 | 栏簇或 flow_y 有问题，回看 `pages[].columns` |
| C10 | 有块/格/脚注/题注的文字没进 `parsed.md` | 组装丢块 |
| C13 | baseline 读不到或 case_id 不符 | 看 `--baseline` 路径 |
| C16 | 判为同段的块在 `parsed.md` 里出现了多次或一次都没有 | 段落没落到成品 |

## 2 再看缺口

`gaps[]` 每条有 `code`、`类别`、`位置`、`处置`。逐条处理：

- `G01` 未判块 → 补判，重跑 `finalize`。
- `G02` 未判续接 → 补判。
- `G03` 结构缺项 → 先查是「材料没有」还是「判漏了」。材料没有就留在 `gaps`，判漏了就补。
- `G04` 基线缺失 → 补 `examples/baseline/baseline.json`。
- `G05` 门未过 → 回第 1 节。

## 3 对一遍事实表

`result.json.baseline.对比[]` 每条给 `本次档` 与 `基线档`。规则：

1. `本次档` 低于 `基线档` 的，逐条写进 `gaps` 或修掉——**不许**把差异解释成「白模偏强」而不修。
2. `本次档 = 命中无证据` 的，说明结论对但定位缺，优先补 bbox/依据。
3. 事实表里 `kind` 未知的条目，说明 `baseline.json` 写坏了，不是产物的问题。

## 4 最后写自检

在 `judgments.json` 的 `自检[]` 里写两条以上：哪一条判得最没把握、哪个结论只有语义依据没有几何依据。这些会进 `证据与边界.未报告与不确定`。

## 5 交付前

```bash
python run.py --stage verify --out <out>
```

`verify` 独立读产物重算门，不看内存。PASS 之后再看三件事：

1. `status` 与真实情况一致（缺东西就是 `partial`，别写 `success`）。
2. `证据与边界.未报告与不确定` 至少有编号缺口与图资源声明两条（有就写，没有就写「无」）。
3. 包内文件数与体积：`tests/README.md` 有清点命令。
