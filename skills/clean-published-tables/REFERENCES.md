# 方法与文献依据

这份说明记录本包采用的清洗原则从哪里来，以及对应到哪个文件和动作。论文只作为公开方法依据，不是平台答案；实现、示例数据和测试均为本项目自写或原创合成。

## Chu et al. 2016：约束优先，定量诊断另列

Xu Chu, Ihab F. Ilyas, Sanjay Krishnan, Jiannan Wang. **Data Cleaning: Overview and Emerging Challenges.** SIGMOD 2016. https://doi.org/10.1145/2882903.2912574

文章把清洗方法分为以约束、规则、模式为核心的定性清洗，以及统计估计/异常检测等定量方法，并指出约束发现、可解释修复和统计假设都会影响结果。对应到本包：

- `SKILL.md` 和 `METHOD.md` 要求先把字典、单位、范围、整数、分母和版本优先级写成字段级规则；不把“看起来异常”直接等同于错误。
- `ledger.py`/`tableflow.py` 对每个来源格先判键、特殊值、单位、格式、范围和整数，再做同键裁决；每个来源格恰好保留一个处置，冲突不回退，不取均值。
- 软离群、超过软阈值和保留警告只进入 `flags`/报告，不用全表分位数删除真实高值。

## Sandve et al. 2013：可复现链路

Geir Kjetil Sandve, Anton Nekrutenko, James Taylor, Eivind Hovig. **Ten Simple Rules for Reproducible Computational Research.** PLOS Computational Biology, 2013. https://doi.org/10.1371/journal.pcbi.1003285

采用其中的“记录如何产生结果、避免手工改数据、记录中间结果、把文字结论接回结果、保留原件”等原则：

- `plan.json` 保存本案规则；`decisions.csv` 和 `cells.json` 保存逐格中间结果与来源坐标。
- `log.json` 记录输入/代码/规则哈希、Python 版本和输出哈希；`replay/` 收录只读原件副本、规则和运行入口；`checks.json` 逐指标核对 `total = kept + missing + invalid + duplicates + conflicts + other`。
- 报告中的数值从读回的输出生成；成组、跨期和跨版本说明都写明不能把不同来源拼成同一次共同观测，不手工写另一套数字。
- 原件只读，失败不覆盖旧输出；重跑使用新目录。

## CleanBench 2026：真实错误稀少，合法极端值容易误伤

Kaiwen Chen, Yeye He, Tal Kariv, Itay Ariav, Yair Helman, Surajit Chaudhuri. **CleanBench: A Real-World Benchmark for Unsupervised Data Cleaning.** arXiv:2612.17791, 2026. https://arxiv.org/abs/2612.17791

该工作强调真实表格中的错误稀少、合法值常与错误相似，人工标注和合成错误都有覆盖/偏倚风险。对应到本包：

- 对已发表汇总表，只执行工单和字典能支持的处置；没有依据时保留原貌并报告缺口/冲突，不自动补值、不做学习式修复。
- 不把统计离群检测当作修复依据；需要统计诊断时明确为“待核”或独立诊断，不改变主表的 K 判定。
- 适用边界明确：本 Skill 不是原始个体数据的通用清洗器，也不替代源表核对。

## 本包的取向

这些原则共同支持一条保守的清洗路线：**先用显式约束和可核对来源还原统计对象，再报告哪些值能用、哪些必须停下来问**。不补缺、不根据例数反推比例、不在没有来源依据时消除高值，也不用“清洗得更干净”替代证据。该路线对已发表汇总表更可控，但遇到字典缺失、未知单位或源表本身矛盾时需要研究者补充材料。
