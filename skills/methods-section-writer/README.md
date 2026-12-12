# methods-section-writer

根据配置、日志、数据说明写论文「方法与实验」章节的 Skill：先把材料摊成事实清单，模型写章节与两张表，
再用探针查漏，补到 0 再交。

## 快速开始

```bash
python tools/inventory.py --input <材料目录> --out work/inventory.tsv
# 模型写 out/methods_section.md、out/params.tsv、out/evidence.md、out/review.md
python tools/probe.py --inventory work/inventory.tsv --draft out/methods_section.md --params out/params.tsv --sections 10 --check-params
```

## 目录

| 路径 | 内容 |
|-|-|
| `SKILL.md` | 说明书：错误警示、三步流程、判据 |
| `tools/inventory.py` | 材料事实登记（键值、数值、步骤；跳过日期） |
| `tools/probe.py` | 覆盖率与参数表校验 |
| `rules/writing_rules.md` | 句级与覆盖规则、常见错法 |
| `prompts/attention.md` | 读材料时该盯哪几处 |
| `docs/对比与边界.md` | 与基础 Agent 的实测对照、边界 |
| `references/` | 方法、产物 schema、评测、排错 |
| `examples/` | 示例输入输出与基线产物（均标 EXAMPLE） |
| `tests/README.md` | 验收与复跑方式 |

## 依赖

Python 3.9+，只用标准库。详见 `requirements.txt`。
