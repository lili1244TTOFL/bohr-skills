# 一次调用的输入、命令与产物（示例）

本文件是**示例**，用包内材料示意接口，不是任何正式案例的结果。

## 输入（示例）

```
/input/config.yaml        # 训练配置
/input/materials.md       # 材料说明、步骤、日志
/input/task.md            # 任务说明
```

## 命令（示例）

```bash
python tools/inventory.py --input /input --out work/inventory.tsv
# 读材料，写 out/methods_section.md、out/params.tsv、out/evidence.md、out/review.md
python tools/probe.py --inventory work/inventory.tsv --draft out/methods_section.md --params out/params.tsv
```

## 产物骨架（示例）

`out/params.tsv`：

```
名称	取值	单位	作用对象	来源	写入正文
学习率	3e-4	-	优化器	config.yaml:1	是
```

`out/probe.py` 输出：

```
清单 56 项，覆盖 56 项（100.0%），缺 0 项
```
