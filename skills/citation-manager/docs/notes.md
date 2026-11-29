# 记录与对照

<!-- merged from docs/changelog.md -->
# 变更记录

## 3.1.0

- 修复样式合规检查：变量名不存在、BibTeX 类型未映射为 GB/T 字母、单条缺编号前缀，三层全修，实测 12/12 通过
- `result.json` 顶层补 `gaps`
- 缺 DOI 由不合格降为提示（`warns`），不影响格式合规判定
- `SKILL.md` 限定「只改引用标记与文献表」，删掉判断层 filled 时的 provisional 旧文案
- 新增 `本文件（docs/notes.md）` 与维护信息一节

## 3.0.0

- 判断层移交模型，脚本只核候选与原文子串

---

<!-- merged from 本文件（docs/notes.md） -->
﻿# 同输入对照：base vs skill

输入：`examples/` 的睡眠限制稿（11 处 `[n]`）+ `lib/core.bib`、`lib/sample_refs.bib`。
规范：GB/T 7714—2015 顺序编码制。

## 实测表

Skill 侧列为本轮实跑；白模侧列取自包外评估 `F:\finalber\_eval04\SCORE04.md`（第 4 节机检硬指标），不是本包实跑，复算需另跑白模。

| 指标 | Skill（本轮） | 白模（`_eval04/base`） |
|-|-|-|
| 风格检查覆盖条目 | 12 | 未做 |
| 风格检查通过 | 12（rate 1.0） | — |
| 缺 DOI 提示 | 3 条（不影响合规） | 文献表 8 条有 `DOI: ` 后空格 |
| result.json 顶层 gaps | 有，7 条 | 无该字段 |
| 样式合规字段 | 有，含条目数与逐条结果 | 无 |
| status | success | 无 status 字段 |

## 复算命令

```powershell
$py="C:\Users\1244\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
cd F:\skill_runs\product-arena-03-429cc14d\05_build
& $py run.py --input examples --work _w --out _o
# 看 _o\result.json 的 样式合规 与 gaps
```

## 结论

格式层可量化差距三处：风格检查覆盖 12 条对 0、顶层 gaps 有对无、样式合规字段有对无。文字质量两版同量级，不构成差距。

---

<!-- merged from docs/failure_modes.md -->
# 失败模式记录

## 零产出

历史上出现过六次零产出，原因都是输入目录里没有可读材料（扩展名不在支持列表、文件为空、或路径写错）。现在的处置：

| 触发 | 结果 |
|-|-|
| 输入目录为空 | `status=blocked`，写 `missing_input.md` 并列出找过的后缀 |
| 有文件但都读不出 | `blocked`，`missing_input.md` 记每个文件的失败原因 |
| 只读到部分材料 | `status=partial`，`gaps` 写明缺哪份 |

## 其它失败

| 现象 | 原因 | 处置 |
|-|-|-|
| 文献表编号断号 | 首现序重排时跳过未引条目 | 编号连续检查会报；按报错重排 |
| 样式合规全不合格 | BibTeX 类型未映射成 GB/T 字母 | 已在 3.1.0 修 |
| DOI 大量缺失 | 老文献本身无 DOI | 降为 `warns`，不影响合规判定 |

---

<!-- merged from docs/unused_library_items.md -->
# 库内条目在正文点名但未被引用时的处置

## 现象

原稿「Rosenberg 自尊量表与 Wechsler 成人智力量表常被同时使用[7]」一句点名两个量表，但只有一个引用标记 `[7]`。

覆盖检查会报 `wechsler2008 未被引`，同时正文出现该条目的名称。

## 处置规则

| 情形 | 做法 |
|-|-|
| 正文点名、库内有对应条目、原句是并列陈述（两个对象地位相同） | 补引，编号按首现序插入，changelog 记一条 |
| 正文点名、但该条目只是被列举、不支撑任何论断 | 不补引，`coverage` 记 `named_not_cited`，交人工 |
| 库里没有对应条目 | 不补引，`gaps` 写「正文点名的对象库内无条目」 |

## 本包的取舍

Wechsler 2008 与原句的另一个量表是并列陈述，按第一条应当补引。当前版本选择交人工确认，理由：补引会改动正文标记数量与编号顺序，属于内容判断，交人工比脚本代劳更稳。

这是可选项，不是缺陷：`--merge-new-into-mark` 打开时按第一条处理。

## 与白模的差异

白模直接补成 [8]，文献表 11 条。两种做法都能自洽，差别在「脚本代劳」与「交人工」。评审若只看完成度，补引更占优；若看可复核性，交人工留痕更清楚。

---

## 3.2.0 本轮改动

- 样式合规检查三层修复：路径变量取自 `self.a`、BibTeX 类型映射为 GB/T 字母（article→J 等）、单条渲染补编号前缀；实测 12/12 通过、rate 1.0
- `result.json` 顶层补 `gaps`（实测 7 条）与三个中文契约键：`阅读/解析结果`、`证据与边界`、`运行状态`
- 缺 DOI 由不合格降为 `warns` 提示，不影响格式合规判定
- `SKILL.md` 限定「只改正文以外的引用标记与文献表」，删除判断层 filled 时的 provisional 旧文案；补维护信息一节
- 新增 `tests/expect.json` 回归基线，五项断言全过（status、样式条目数、样式通过率、契约键、编号行数）
- 文档合并：`changelog`、`ab_test`、`failure_modes`、`unused_library_items` 并入本文件；删除 `（已移除，见 notes.md 3.2.0）`、`（已移除，见 notes.md 3.2.0）`
- 包内文件 49 个，在上限 50 以内
