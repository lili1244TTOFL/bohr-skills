# 事实与来源映射

| # | 正文位置 | 正文片段 | 数值或论断 | 来源 | 材料原文行 |
|-|-|-|-|-|-|
| G01 | 3.1 方法步骤 | 读取 PubMedQA v2.1 的原始标注 | PubMedQA | materials.md:10 | 数据准备：读取 PubMedQA v2.1 原始标注（输入：原始 JSON 标注；输出：train/val/test 三个子集） |
| G02 | 3.1 方法步骤 | 连续 3 轮不升即早停 | 3 | materials.md:11 | 微调编码器：按配置文件训练 12 个 epoch（输入：train 子集；输出：checkpoint；判断条件：验证集 accuracy 连续 3 轮不升则早停） |
| G03 | 3.1 方法步骤 | 在 test 子集上计算 accuracy | test 子集 | materials.md:12 | 评测：在 test 子集上计算 accuracy（输入：checkpoint 与 test 子集；输出：test_acc） |
| G04 | 3.2 实验设置 | 硬件为 4 张 A100 | 4 | config.yaml:7 | hardware: 4xA100 |
| G05 | 3.2 实验设置 | PyTorch 2.1.0 | 2.1 | config.yaml:8 | torch: 2.1.0 |
| G06 | 3.2 实验设置 | Python 3.11 | 3.11 | config.yaml:9 | python: 3.11 |
| G07 | 3.2 实验设置 | CUDA 11.8 | 11.8 | README.md:4 | 运行环境：Python 3.11、torch 2.1.0、CUDA 11.8 |
| G08 | 3.2 实验设置 | transformers 4.38.2 | 4.38 | requirements.txt:3 | transformers==4.38.2 |
| G09 | 3.2 实验设置 | datasets 2.18.0 | 2.18 | requirements.txt:4 | datasets==2.18.0 |
| G10 | 3.2 实验设置 | 随机种子固定为 42 | 42 | config.yaml:4 | seed: 42 |
| G11 | 3.2 实验设置 | 主结果重复 3 次取平均 | 3 | materials.md:6 | 重复 3 次取平均。验证集用于早停与模型选择，测试集仅用于最终评测。 |
| G12 | 3.3 参数 | 权重衰减 | 0.01 | config.yaml:6 | weight_decay: 0.01 |
| G13 | 3.4 数据集与划分 | 版本 v2.1 | 2.1 | config.yaml:11 | version: 2.1 |
| G14 | 3.4 数据集与划分 | 共 211269 条样本 | 211269 | config.yaml:12 | n_samples: 211269 |
| G15 | 3.4 数据集与划分 | 词表 32k | 32 | config.yaml:13 | preprocess: lowercase + SentencePiece (32k) |
| G16 | 3.4 数据集与划分 | 划分方式为 stratified | stratified | config.yaml:15 | split_method: stratified |
| G17 | 3.4 数据集与划分 | 规模分别是 169015 | 169015 | config.yaml:16 | train: 169015 |
| G18 | 3.4 数据集与划分 | 169015、21127 与 21127 条 | 21127 | config.yaml:17 | val: 21127 |
| G19 | 3.4 数据集与划分 | 预处理为 lowercase 加 SentencePiece 分词 | lowercase | config.yaml:13 | preprocess: lowercase + SentencePiece (32k) |
| G20 | 3.5 对照实验 | 基线版本 v1.2 | 1.2 | materials.md:5 | 对照基线为 BERT-base，基线版本为 v1.2，同预算训练，评价指标为 accuracy， |
| G21 | 3.5 对照实验 | 验证集 accuracy 为 0.872 | 0.872 | materials.md:17 | epoch 12 done, val_acc=0.872 |
| G22 | 3.5 对照实验 | 主结果按 3 次重复取平均报告 | 3 | README.md:7 | 报告方式：3 次重复取平均（mean±std） |
| G23 | 3.6 复现与限制 | 代码版本 9f3c1a2 | 9f3c1a2 | README.md:3 | 代码版本：9f3c1a2 |
| G24 | 3.6 复现与限制 | 训练命令为 python train.py --config config.yaml --seed 42 | python train.py | README.md:5 | 训练命令：python train.py --config config.yaml --seed 42 |

## 未写入正文的材料事实

| # | 事实 | 来源 | 不写入的理由 |
|-|-|-|-|
| U01 | 日志两个时间点 10:00 与 18:22 | materials.md:16、materials.md:17 | 墙钟时刻不是实验条件，正文不写具体时刻 |
| U02 | 数据下载地址 | README.md:6 | 与 3.6 的「数据地址见 README」重复，不逐字照抄 |
| U03 | 预处理原文写法 lowercase + SentencePiece (32k) | config.yaml:13 | 正文改写成中文句式，词表大小已单独进证据行 G15 |
