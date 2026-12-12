# 评测与复算

## 对照设置

- 材料：包内示例（配置型）与测试夹具（日志型）。
- 对照：基础 Agent 与加载本 Skill 的 Agent，同一底层模型、同一份材料、各跑一次（n=1）。
- 度量：正文字符、章节数、参数行数、证据来源行数、清单覆盖率、数字直接回指率、含推导声明率。

## 复算命令

```bash
python tools/inventory.py --input examples/case --out work/inventory.tsv
python tools/probe.py --inventory work/inventory.tsv --draft out/methods_section.md --params out/params.tsv --sections 10 --check-params
```

`probe.py` 退出码：0 全过，1 有漏项或参数表不合格。

## 实测（n=1）

| 材料 | 版本 | 字符 | 章节 | 参数行 | 清单覆盖 | 直接回指 | 含推导 |
|-|-|-|-|-|-|-|-|
| 配置型 | 基础 Agent | 5940 | 10 | 39 | 92.9% | 62.5% | 83.3% |
| 配置型 | 本 Skill | 6665 | 12 | 62 | 100% | 100% | 100% |
| 日志型 | 基础 Agent | 2374 | 8 | 24 | 100% | 68.2% | 100% |
| 日志型 | 本 Skill | 2724 | 12 | 28 | 100% | 52.9% | 100% |

日志型的直接回指较低，是因为本 Skill 写了更多推导值（34 个数字里 16 个推导），分母被撑大；
所有推导都在证据表给了算式与来源。结论只对这两份材料成立，不当平台分。
