# 消融：chunks 引擎开/关

同一份 PDF、同一套代码，只切 `R01_NO_CHUNK`（关掉「用 chunks 逐格坐标重建表格与公式结构」）：

```bash
R01_NO_CHUNK=1 python run.py --pdf paper.pdf --work w_off --out o_off --case-id x
python          run.py --pdf paper.pdf --work w_on  --out o_on  --case-id x
```

| 论文 | 指标 | 关 chunks | 开 chunks |
|-|-|-|-|
| Attention（15 页） | 有单元格的表 | 0 | 1 |
| Attention | 公式上下标 | 0 | 10 |
| Attention | 移出正文的表带块 | 0 | 39 |
| ResNet（12 页） | 有单元格的表 | 0 | 3 |
| ResNet | 公式上下标 | 0 | 3 |
| ResNet | 移出正文的表带块 | 0 | 29 |
| BERT（16 页） | 有单元格的表 | 0 | 0 |
| BERT | 公式上下标 | 0 | 4 |
| BERT | 移出正文的表带块 | 0 | 0 |

结论只到两句：

1. 表格单元格与公式上下标在关掉 chunks 时全为 0，打开后才有数——这两项确实是新引擎带来的。
2. 数量不等于质量：Attention 的 1 张表逐格可核，ResNet 3 张（6×2、10×3、11×3），BERT 一张都没重建出来。
