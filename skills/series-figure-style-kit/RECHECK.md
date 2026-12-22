# 系列图的交付复核

在包根目录运行。以下文件名和数量只演示命令。先按本次任务选定产物、字段和数量，再调整示例。案例编号可用 --case-id 指定。输入拼写和相对路径须与任务书一致。

    python -B verify_delivery.py /app/output figures/fig_a_unified.svg figures/fig_a_unified.png figures/fig_b_unified.svg figures/fig_b_unified.png figures/fig_c_new.svg figures/fig_c_new.png asset_map.json style.json --field figures --field asset_mapping

首次接手时先读 SKILL.md 末尾的复核示例，按实际任务替换命令参数。

只看本次要求的交付项。--field 检查顶层字段存在且非 null，--bind 用于顶层字符串路径。--count 对 CSV 数表头以外的记录，对 PDF 和 PPTX 数页。用来源表或计划确定预期值，避免直接抄成品自报数。文件清单变化时同步修改命令。

Python 3.9 及以上。读位图用 Pillow，PDF 用 pypdf，PPTX 用 python-pptx。JSON、CSV 和 SVG 用标准库。其他文件只检查非空。依赖缺失时改用可用的阅读器逐项复核并记录缺口。仅在交付目录有 result.json 时使用。脚本只读，报告写到标准输出，退出码 1 表示有待查项。不要把报告混入交付目录。

复跑示例可把输入目录复制到临时目录，移走一份预期产物，确认错误列出该文件。还原文件后重新执行。脚本不会修改原状态，也无法核实科学解释、视觉效果或来源真实性。
