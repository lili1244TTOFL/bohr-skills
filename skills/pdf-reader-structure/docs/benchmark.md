# 小基准：3 篇公开论文 × 本包 / pypdf

PDF 不入包（题面只收文本类文件），复算需自行下载。

| 论文 | arXiv | PDF 字节 | sha256（前 16 位） |
|-|-|-|-|
| Attention Is All You Need | 1706.03762 | 2 215 244 | 见 `sha256sum attn.pdf` |
| Deep Residual Learning (ResNet) | 1512.03385 | 819 383 | `1E0651B6810ECBA3` |
| BERT | 1810.04805 | 775 166 | `5692A5514787A8C6` |

```bash
curl -L -o attn.pdf  https://arxiv.org/pdf/1706.03762
curl -L -o resnet.pdf https://arxiv.org/pdf/1512.03385
curl -L -o bert.pdf   https://arxiv.org/pdf/1810.04805
python run.py --pdf resnet.pdf --work w_resnet --out o_resnet --case-id resnet
python examples/baseline/compare_extractors.py --pdf resnet.pdf --skill o_resnet
```

## 本包实测（三篇同跑，2026-12-01）

| 指标 | Attention 15 页 | ResNet 12 页 | BERT 16 页 |
|-|-|-|-|
| 状态 | success | success | success |
| 块数 | 717 | 1252 | 1635 |
| 段数 | 453 | 710 | 943 |
| 章节节点 | 25 | 105 | 47 |
| 表（识别到的） | 4 | 13 | 10 |
| 表（有单元格的） | 1 | 3 | 0 |
| 公式 / 上下标 | 3 / 10 | 2 / 3 | 2 / 4 |
| 脚注 | 1 | 0 | 0 |
| gaps | 8 | 10 | 8 |
| bbox 可疑（同框/越界，已 clamp） | 293 | 351 | 397 |

## pypdf 对照（同三篇）

| 指标 | Attention | ResNet | BERT |
|-|-|-|-|
| 段落数 | 1 | 10 | 1 |
| 块坐标 / 角色 | 0 / 0 | 0 / 0 | 0 / 0 |
| 章节树节点 | 0 | 0 | 0 |
| 表格网格 | 0 | 0 | 0 |
| 公式编号 | 0 | 0 | 0 |
| 字符数（pypdf / 本包） | 33486 / 32385 | 49574 / 45444 | 53921 / 51878 |

本包字符数一律略低：差值是剔除的页眉页脚与旋转文字；这部分在 `gaps` 与 `页边与图内文字` 里逐条记。

## 已知失败（写在这里，不藏）

1. **表格只有一张能逐格核**：Attention p10 的 Table 4（13×3，39 格）抽 3 格与 pypdf 原文一致；ResNet 3 张（6×2、10×3、11×3），BERT 仍 0 张——它的表格行在文字层里被并成一整段，按 token 切会切出假表，宁可不做。判据是「表头定列 + 整行 >70 字符截断 + 正文味格拒绝」，对真期刊的无线表仍然偏严。
2. **公式结构 1/3 是 partial**：Attention (2) 的 `xW_{1}` 被拆错（`0_{1}`），所以 `structure=partial`；`(1)(3)` 是 `full`。渲染串和原文都留，不猜。
3. **bbox 293 块是段落级回填**（同框或越界），已标 `bbox_est=true` 并 clamp 到页内，不冒充实测。
