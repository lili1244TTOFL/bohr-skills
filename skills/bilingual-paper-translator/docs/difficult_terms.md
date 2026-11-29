# 难翻词句表

样例：`examples/case/paper.txt` 三段。每条给「源词 / 出现段 / 为什么难 / 定译与依据」。

## 一、D1 receptor

**出现段**：第 3 段「The authors suggest that reduced D1 receptor sensitivity may cause this difference」

**为什么难**：受体亚型缩写，中文文献里 D1R、D1 受体、多巴胺 D1 受体三种写法并存；只写「D1 受体」在非药理学语境里指代不清。

**定译**：多巴胺 D1 受体（首次出现时写全，后文可简作 D1 受体）

**依据**：中科院上海药物所两篇公开报道均用「多巴胺受体 D1R」与「多巴胺受体 D1」，说明中文语境把 D1R 与多巴胺受体绑定表述。
来源：https://www.simm.cas.cn/web/xwzx/kydt/202103/t20210312_5974414.html

## 二、working memory capacity

**出现段**：第 1 段「significantly reduced working memory capacity」

**为什么难**：`capacity` 在此不是「能力」也不是「容量」的单义；认知心理学中文文献里「工作记忆容量」与「工作记忆能力」都在用，前者指存储限度，后者指整体表现。原文说「reduced」，指限度下降。

**定译**：工作记忆容量

**依据**：中文认知心理学文献中「工作记忆容量」是 discuss 存储限度的固定说法；「工作记忆能力」多用于训练效应。
来源：http://www.xljsyyy.com/CN/article/downloadArticleFile.do?attachType=PDF&id=557

## 三、n-back task

**出现段**：样例 glossary 已给（工作记忆的测量任务）

**为什么难**：专名，音译（n-back）与意译（倒背任务）都有；严格说 n-back 不可译为「倒背」，后者是另一范式。

**定译**：n-back 任务（保留原名，不意译）

**依据**：中文期刊与学位论文普遍写作「n-back 任务」或「N-Back 任务」，保留拉丁字母。
来源：https://cnki.sris.com.tw/KCMS/detail/detail.aspx?filename=1025490337.nh&dbcode=CMFD&dbname=CMFD2026

## 四、sleep-restricted group

**出现段**：白模 `uncertain` 提到，原文第 1 段语境

**为什么难**：`sleep-restricted` 是实验条件名，中文有「睡眠限制」「睡眠剥夺」两说；睡眠剥夺（sleep deprivation）强度更高，两者不是一回事。

**定译**：睡眠限制组（不用「睡眠剥夺」）

**依据**：有道词典「睡眠限制」词条与双语例句对应 sleep restriction。
来源：https://dict.youdao.com/w/%e7%9d%a1%e7%9c%a0%e9%99%90%e5%88%b6

## 待查

`reaction time` 在样例 glossary 里已给「反应时」，未列入。若后续材料出现 `resilience`、`arousal`、`valence` 这类心理学术语，按同一格式补。

## 用法

`run.py` 生成该表时，每条必须带「出现段」与「依据」；查不到通行译法的写「未找到通行译法，暂定 X，理由 Y」，不留空。
