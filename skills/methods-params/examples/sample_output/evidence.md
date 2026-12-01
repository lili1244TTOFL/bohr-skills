# 事实与来源映射

| # | 正文位置 | 正文片段 | 数值或论断 | 来源 | 材料原文行 |
|-|-|-|-|-|-|
| E1 | 3.1 方法步骤 | PubMedQA v2.1 的原始标注文件 | 2.1 | materials.md:4 | 数据集为 PubMedQA v2.1 |
| E2 | 3.1 方法步骤 | 训练 12 个 epoch | 12 | config.yaml:3 | epochs: 12 |
| E3 | 3.1 方法步骤 | 连续 3 轮不升即早停 | 3 | materials.md:11 | 验证集 accuracy 连续 3 轮不升则早停 |
| E4 | 3.2 实验设置 | 硬件为 4 张 A100 | 4 | config.yaml:7 | hardware: 4xA100 |
| E5 | 3.2 实验设置 | 随机种子固定为 42 | 42 | config.yaml:4 | seed: 42 |
| E6 | 3.2 实验设置 | 重复 3 次取平均 | 3 | config.yaml:19 | num_runs: 3 |
| E7 | 3.2 实验设置 | PyTorch 2.1.0 | 2.1 | config.yaml:8 | torch: 2.1.0 |
| E8 | 3.2 实验设置 | Python 3.11 | 3.11 | config.yaml:9 | python: 3.11 |
| E9 | 3.2 实验设置 | CUDA 11.8 | 11.8 | README.md:4 | CUDA 11.8 |
| E10 | 3.2 实验设置 | transformers 4.38.2 | 4.38 | requirements.txt:3 | transformers==4.38.2 |
| E11 | 3.2 实验设置 | datasets 2.18.0 | 2.18 | requirements.txt:4 | datasets==2.18.0 |
| E12 | 3.3 参数 | 学习率 3e-4 | 3e-4 | config.yaml:1 | lr: 3e-4 |
| E13 | 3.3 参数 | 批大小 64 | 64 | config.yaml:2 | batch_size: 64 |
| E14 | 3.3 参数 | 训练轮数 12 | 12 | config.yaml:3 | epochs: 12 |
| E15 | 3.3 参数 | 随机种子 42 | 42 | config.yaml:4 | seed: 42 |
| E16 | 3.3 参数 | 优化器 AdamW | AdamW | config.yaml:5 | optimizer: AdamW |
| E17 | 3.3 参数 | 权重衰减 0.01 | 0.01 | config.yaml:6 | weight_decay: 0.01 |
| E18 | 3.4 数据集与划分 | 版本 v2.1 | 2.1 | config.yaml:11 | version: 2.1 |
| E19 | 3.4 数据集与划分 | 共 211269 条样本 | 211269 | config.yaml:12 | n_samples: 211269 |
| E20 | 3.4 数据集与划分 | 词表 32k | 32 | config.yaml:13 | SentencePiece (32k) |
| E21 | 3.4 数据集与划分 | 比例为 8:1:1 | 8 | config.yaml:14 | split: 8:1:1 |
| E22 | 3.4 数据集与划分 | 169015 | 169015 | config.yaml:16 | train: 169015 |
| E23 | 3.4 数据集与划分 | 21127 | 21127 | config.yaml:17 | val: 21127 |
| E24 | 3.4 数据集与划分 | 21127 条 | 21127 | config.yaml:18 | test: 21127 |
| E25 | 3.5 对照实验 | 基线版本 v1.2 | 1.2 | materials.md:5 | 基线版本为 v1.2 |
| E26 | 3.5 对照实验 | accuracy 为 0.872 | 0.872 | materials.md:17 | val_acc=0.872 |
| E27 | 3.5 对照实验 | 按 3 次重复取平均 | 3 | README.md:7 | 3 次重复取平均 |
| E28 | 3.4 数据集与划分 | 训练、验证、测试三部分 | PubMedQA | config.yaml:10 | dataset: PubMedQA |
| E29 | 3.6 复现与限制 | 材料声明 3 次重复取平均 | 3 | README.md:7 | 3 次重复取平均 |
| E30 | 3.4 数据集与划分 | 划分方式为 stratified | stratified | config.yaml:15 | split_method: stratified |

## 未写入正文的材料事实

| # | 事实 | 来源 | 不写入的理由 |
|-|-|-|-|
| U01 | 运行日志起点 2026-01-01 10:00、终点 18:22 | materials.md:16、materials.md:17 | 只用于核对训练确实跑完；正文不写具体时刻，避免把日志时间当实验条件 |
| U02 | 数据下载地址 | README.md:6 | 已写进 3.6 复现清单，不重复 |
| U03 | 预处理 lowercase + SentencePiece 组合写法 | config.yaml:13 | 正文已改写为「lowercase 加 SentencePiece 分词」，不逐字照抄配置值 |
