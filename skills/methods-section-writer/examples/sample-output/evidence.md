# 证据表

列说明：来源写 `文件:行号`，指向 `E:\finalber\04_pkg\skill_runs\product-arena-05-64faa4a2\05_build\examples\case\` 下的材料文件，行号按材料原文计；正文片段从 `methods_section.md` 原文抄出，去空白后与正文逐字可比；论断是该片段对应的可核查结论。正文里出现的每个数字取值都能在本表找到一行：该行的片段含这个取值，该行所引的来源行也含这个取值。

| 来源 | 正文片段 | 论断 |
| --- | --- | --- |
| config.yaml:1 | 学习率 3e-4 | 学习率取 3e-4；材料只给这一个取值，没有扫描区间与调度策略 |
| config.yaml:2 | 批大小 64 | 批大小取 64；是全局批大小还是每卡批大小材料未报告 |
| config.yaml:3 | 训练轮数上限 12 个 epoch | 训练轮数上限为 12 |
| config.yaml:4 | 随机种子 42 | 配置里的随机种子为 42 |
| config.yaml:5 | 优化器 AdamW | 优化器为 AdamW；一阶矩、二阶矩系数与 eps 未报告 |
| config.yaml:6 | 权重衰减 0.01 | 权重衰减系数为 0.01；作用层范围未报告 |
| config.yaml:7 | 硬件为 4xA100 | 配置里硬件写作 4xA100 |
| config.yaml:7 | 4 张 A100 | 4xA100 按材料原意读作 4 张 A100 |
| config.yaml:8 | torch 2.1.0 | 配置里的 torch 版本为 2.1.0 |
| config.yaml:9 | Python 3.11 | 配置里的 Python 版本为 3.11 |
| config.yaml:10 | 数据来源为 PubMedQA | 数据集为 PubMedQA |
| config.yaml:11 | `version` 取 2.1 | 配置里版本为 2.1 |
| config.yaml:12 | 211269 条样本 | 样本总数为 211269 条 |
| config.yaml:13 | lowercase + SentencePiece (32k) | 预处理写法为 lowercase + SentencePiece (32k) |
| config.yaml:13 | 词表规模 32k | 分词词表规模为 32k |
| config.yaml:14 | 划分比例 8:1:1 | 划分比例为 8:1:1 |
| config.yaml:14 | train 占 8 份，val 与 test 各占 1 份 | 8:1:1 里 train 占 8 份，val 与 test 各占 1 份 |
| config.yaml:15 | 分层抽样（`stratified`） | 划分方式为 stratified 分层抽样 |
| config.yaml:16 | train 169015 条 | 训练集 169015 条 |
| config.yaml:17 | val 21127 条 | 验证集 21127 条 |
| config.yaml:18 | test 21127 条 | 测试集 21127 条 |
| config.yaml:19 | 重复 3 次取平均 | 重复 3 次取平均 |
| config.yaml:20 | accuracy 是整组实验唯一的评价指标 | 整组实验只有一个评价指标 accuracy |
| materials.md:3 | 学习率 3e-4、批大小 64、训练轮数上限 12 个 epoch | 材料正文复述的三个训练取值与配置一致 |
| materials.md:3 | 4 张 A100 | 材料正文写 4 张 A100，与配置的 4xA100 一致 |
| materials.md:4 | PubMedQA v2.1 | 材料写的数据集与版本为 PubMedQA v2.1 |
| materials.md:4 | 按 8:1:1 分层抽样，随机种子 42 | 材料写按 8:1:1 划分、随机种子 42 |
| materials.md:4 | 三者相加为 211269 条 | 三个子集相加等于材料给的样本总数 211269 |
| materials.md:5 | 对照基线为 BERT-base | 基线模型为 BERT-base |
| materials.md:5 | 基线版本为 v1.2 | 基线版本为 v1.2 |
| materials.md:5 | 同预算训练 | 基线与本文同预算训练；预算口径未展开 |
| materials.md:5 | 基线的评价指标同样是 accuracy | 基线指标同为 accuracy |
| materials.md:6 | 验证集用于早停与模型选择 | 验证集用途为早停与模型选择 |
| materials.md:6 | 测试集仅用于最终评测 | 测试集只在最终评测时使用 |
| materials.md:6 | 重复 3 次取平均，报告 mean±std | 重复 3 次取平均，报告 mean±std |
| materials.md:10 | 1. 数据准备 | 第 1 步为数据准备，输出 train/val/test 三个子集 |
| materials.md:10 | 原始 JSON 标注 | 第 1 步输入为原始 JSON 标注 |
| materials.md:10 | 读取 PubMedQA v2.1 原始标注 | 第 1 步读取 PubMedQA v2.1 原始标注 |
| materials.md:11 | 2. 微调编码器 | 第 2 步为微调编码器，输出 checkpoint |
| materials.md:11 | 按配置文件训练 12 个 epoch | 第 2 步按配置训练 12 个 epoch |
| materials.md:11 | 验证集 accuracy 连续 3 轮不升则早停 | 第 2 步判断条件为验证集 accuracy 连续 3 轮不升即停 |
| materials.md:12 | 3. 评测 | 第 3 步为评测，输出 test_acc |
| materials.md:12 | 在 test 子集上计算 accuracy | 第 3 步在 test 子集上算 accuracy |
| materials.md:12 | 输出名 test_acc | 第 3 步输出名为 test_acc |
| materials.md:16 | 2026-01-01 10:00 start training | 日志第一条：时间戳与原文，只标记录位置 |
| materials.md:16 | 时间戳只标记录位置 | 时间戳不是实验条件，正文不据它推算时长 |
| materials.md:17 | 2026-01-01 18:22 epoch 12 done, val_acc=0.872 | 日志第二条：第 12 轮结束，val_acc=0.872 |
| materials.md:17 | val_acc=0.872 | 该读数在验证集上、第 12 轮结束，不是测试集结果 |
| README.md:1 | 材料自述为示例材料、非正式案例结果 | README 标题标注为示例材料、非正式案例结果 |
| README.md:3 | 代码版本 9f3c1a2 | 代码版本为 9f3c1a2 |
| README.md:4 | Python 3.11、torch 2.1.0、CUDA 11.8 | 运行环境为 Python 3.11、torch 2.1.0、CUDA 11.8 |
| README.md:5 | python train.py --config config.yaml --seed 42 | 训练命令原文，配置与种子都从命令行固定 |
| README.md:5 | 训练命令为 | 训练入口是这一条命令 |
| README.md:6 | https://huggingface.co/datasets/qiaojin/PubMedQA | 数据下载地址 |
| README.md:7 | 3 次取平均（mean±std） | 重复 3 次取平均（mean±std）的报告口径 |
| README.md:9 | requirements.txt | 依赖清单文件为 requirements.txt |
| requirements.txt:1 | 材料自述为示例材料 | 依赖清单同样标注为示例材料 |
| requirements.txt:2 | torch==2.1.0 | 依赖 torch 的版本为 2.1.0 |
| requirements.txt:3 | transformers==4.38.2 | 依赖 transformers 的版本为 4.38.2 |
| requirements.txt:4 | datasets==2.18.0 | 依赖 datasets 的版本为 2.18.0 |
| case.json:1 | 记交付契约 | 交付契约三项：目标产物、事实与来源映射、版本与边界 |

## 表外说明

- 本表 61 行，引用 41 个不同的来源行；同一行可支撑多条论断，行号按 `文件:行号` 计。
- 日期与时刻只出现在 materials.md:16 与 materials.md:17 两条日志里，对应表中四行；正文写明它们不是实验条件，没有用来算时长、轮速或任何派生量。
- 复合串（4xA100、8:1:1、9f3c1a2、2.1.0、2.18.0、两条时间戳）按原串照录，没有被拆成独立事实；证据行引的就是含该串的原始行。
- 材料没有给的项，正文写「材料未报告」，本表不为这些项造来源行。
