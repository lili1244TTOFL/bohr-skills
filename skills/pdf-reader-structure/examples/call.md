# 最小调用示例（示意输出，非正式案例结果）

> 实际运行时 PDF 由平台提供，放在 `/input` 下，包内不附 PDF（Skill 资源只收 `.md/.py/.json/.yaml/.txt`）。
> 下面的示意输出取自本机对一份两页双栏测试页的实跑结果，用来说明接口与产物形态，
> 不代表组织方固定案例的评分结果。

## 输入

运行时 `/input` 目录应包含：

```
/input/case.json   任务契约（case_id、output_contract）
/input/paper.pdf   待解析论文（平台提供；需带文字层，扫描件不补 OCR）
```

本示例用一份两页双栏论文说明接口：第 1 页有页眉、通栏标题、作者、摘要、左栏 `1 Introduction` + `1.1 Motivation`、右栏 `2 Method` + `2.1 Table extraction`、页脚页码；第 2 页有 `3 Results`、表 1 的 3×3 网格、公式 `S = A / N (1)`、参考文献。

## 调用

```bash
python run.py --input /input --out /app/output
```

本机自测时可用 `--pdf <路径>` 直接指定文件，或 `--input <目录>` 指向含 `case.json` 与 PDF 的目录：

```bash
python run.py --pdf <自备的两页双栏 PDF> --out ./out --case-id demo
```

## 示意输出

`result.json`（节选，数值取自本机实跑）：

```json
{
 "case_id": "demo",
 "status": "success",
 "docmeta": {"title": "Multi-column Reading Order and Structure",
             "authors": "A. Author, B. Author", "affiliation": ""},
 "stats": {"pages": 2, "parsed_pages": 2, "blocks": 32, "tables": 1,
           "formulas": 1, "captions": 1, "columns": [2, 1],
           "bbox_estimated": 0, "mojibake_ratio": 0.0},
 "checks": {"页覆盖": {"ok": true, "detail": "2/2"},
            "表格列数一致": {"ok": true, "detail": [3]},
            "有正文": {"ok": true, "detail": 16},
            "页眉页脚已剔除": {"ok": true, "detail": "header=2 footer=0；parsed.md 残留=0"}},
 "gaps": []
}
```

这份两页双栏稿编号从 `1 Introduction` 起、页间断处已收句，所以 `checks` 里只有固定 8 条，没有 `章节标题缺失` 与 `跨页断句`。两条是条件项，检出才出现：
`章节标题缺失` 的依据是「原文标题行（heading 块 + 形如「编号 + 标题」的行）不在 `sections` 里」或「一级编号断号（编号从 1 起、或文档有 Abstract 时判）」；
`跨页断句` 的依据是「上页末段无句末标点 + 下页首段带 `continued_from`」。两条都进 `gaps`，都带页码与原文片段，都不压 `status`。

`parsed.md`（节选，左栏读完才读右栏）：

```markdown
<!-- page 1 -->

# Multi-column Reading Order and Structure

A. Author, B. Author
# Abstract

We test column order, headings, tables and formulas in
a two-column layout with running heads.
# 1 Introduction

Two-column papers are common in science. A reader must
follow the left column before the right column, otherwise
sentences from different columns get spliced together.
...
## 1.1 Motivation
...
# 2 Method
...
<!-- page 2 -->

# 3 Results

**Table 1 Parse accuracy by layout type**

| Layout | Columns | Accuracy |
| --- | --- | --- |
| single | 1 | 99.1% |
| double | 2 | 97.4% |

The score is computed from aligned characters:
$$ S = A / N (1) $$

# References

[1] A. Author. Layout parsing. J. Testing, 2024.
```

`blocks.json`（节选，每块带页码与测量框）：

```json
{"page": 1, "role": "title", "bbox": [50.0, 767.0, 382.8, 783.0],
 "text": "Multi-column Reading Order and Structure", "size": 16.0}
```

## 说明

- 示例只覆盖单栏/双栏、3×3 网格、单条公式；三栏、跨页续表、扫描件不在示例内。
- 包内另有四份版式样例（`examples/make_cases.py` 生成到 `_cases/`）：单栏英文、双栏英文、
  4×5 表格页、单栏中文。每份都可以用 `python examples/make_cases.py <包外目录>` 生成后自己跑。

## 材料不全时的形态

中文单栏页（`make_cases.py` 生成的 chinese 版式）实跑：

```json
{"ok": true, "status": "success", "tables": 0, "gaps": 1}
gaps: 中文页共 422 字：CJK 无词间空格，标题行分段以字距为准，标题层级需人工核对
```

无文字层的 PDF（用 pypdf 造的两页空白）实跑：

```json
{"ok": true, "status": "partial", "tables": 0, "gaps": 3}
gaps: 第 1 页没有文字层 / 第 2 页没有文字层 / 无文字层页：1,2（需 OCR，本 Skill 未内置 OCR）
```

此时另出 `unreadable.md`，逐页写页码与原因；`parsed.md` 只写真实抽到的文字，缺的页按页留空，不做推测。
输入目录没有 PDF、或 `--pdf` 指的文件不存在时，写 `result.json` + `missing_input.md`，`status=blocked`、退出码 1。

## 命令

```bash
# 解析输入目录里的 PDF
python run.py --input /input --work /app/work --out /app/output

# 直接指定单个 PDF
python run.py --pdf <包外目录>/two_column/paper.pdf --work w --out o --case-id pdf-A
```

产物：`parsed.md`、`blocks.json`、`sections.json`、`tables/tableN.md`、`result.json`；读不全时另有 `unreadable.md`。
