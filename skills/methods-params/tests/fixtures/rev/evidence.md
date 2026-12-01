# 事实与来源映射

| # | 正文位置 | 正文片段 | 数值或论断 | 来源 | 材料原文行 |
|-|-|-|-|-|-|
| E1 | 3.1 实验设置 | 在 4 张 A100 上训练模型 | 4 | config.yaml:5 | hardware: 4xA100 |
| E2 | 3.1 实验设置 | 学习率设为 3e-4 | 3e-4 | config.yaml:1 | lr: 3e-4 |
| E3 | 3.1 实验设置 | 批大小为 64 | 64 | config.yaml:2 | batch_size: 64 |
| E4 | 3.1 实验设置 | 随机种子为 42 | 42 | config.yaml:4 | seed: 42 |
| E5 | 3.1 实验设置 | 运行环境为 torch 2.1.0 | 2.1 | config.yaml:6 | torch: 2.1.0 |
| E6 | 3.1 实验设置 | 训练 12 个 epoch | 12 | config.yaml:3 | epochs: 12 |
| E7 | 3.1 实验设置 | 验证集 accuracy 为 0.872 | 0.872 | materials.md:9 | val_acc=0.872 |
| E8 | 3.2 数据集 | 按 8:1:1 划分 | 8 | config.yaml:8 | split: 8:1:1 |
| E9 | 3.3 对照实验 | 基线模型 BERT-base | BERT-base | materials.md:4 | 对照基线为 BERT-base |
| E10 | 3.3 对照实验 | 对照条件为同预算训练 | 同预算 | materials.md:4 | 同预算训练 |
| E11 | 3.3 对照实验 | 评价指标为 accuracy | accuracy | config.yaml:9 | metric: accuracy |
| E12 | 3.2 数据集 | 使用 PubMedQA 数据集 | PubMedQA | materials.md:3 | 数据集为 PubMedQA |

## 未写入正文的材料事实

| # | 事实 | 来源 | 不写入的理由 |
|-|-|-|-|
| U01 | 训练日志起止时刻 09:10 与 17:40 | materials.md:8、materials.md:9 | 日志时刻不是实验条件；正文不写具体时刻，避免读者把墙钟当超参 |
