# 页级证据、版本记录与 result.json

## 1 页级证据

`work/evidence.json`（同时交付到 `/app/output/evidence.json`）：

```json
{
  "unit": "slide:<index> layout:<name> | source:<file>#<page/section/figure> | template:<layout>",
  "items": [
    {
      "slide": 1,
      "claim": "本页主张",
      "source_ref": "paper.pdf#p3 Fig.2",
      "template": {"layout": "Seminar A", "master": "slideMaster1.xml"},
      "status": "ok",
      "note": "可接受范围或不确定性"
    }
  ]
}
```

- 每页至少一条；来源要能回到文件的具体页/章节/图表/数据，不能只写“见论文”。
- 主观判断（如讲解顺序、强调点）写可接受范围与不确定性。
- 数值、单位、分母、图号写精确来源；推算写算式。
- 缺失、无法判断、软件失败分别写清，不混成一句“部分完成”。

## 2 修改记录

`change_log.json`：

```json
{
  "changes": [
    {"slide": 2, "change": "正文从长段落改为三条要点", "reason": "原占位符容量不足", "before": "…", "after": "…"}
  ]
}
```

每一次换版式、改字、换图、缩字号、裁切、替换字体都记一条；没有改的页写空对象或省略。

## 3 result.json

由 `scripts/result_build.py` 生成：

| 字段 | 内容 |
|---|---|
| `case_id` | 与 `case.json` 一致 |
| 每个 `output_contract` 字段 | 字段名原样写在顶层，值为路径或内联对象 |
| `status` | `success` / `partial` / `blocked` / `undetermined` / `refused` |
| `deliverables` | 产物路径、角色、是否存在 |
| `gaps` | 缺什么、为什么、影响哪项 |
| `limits` / `uncertainty` | 工具、字体、未验证项与不确定性 |
| `checks` | 页数、版式错误/警告、导出错误/警告、备注数、图片/表/图数 |
| `evidence` | `unit` 与逐页 `items` |
| `change_log` | 修改记录 |
| `template` | 模板、源稿、模式与构建哈希 |
| `versions` | Skill、inspect schema、python-pptx/lxml 版本 |
| `meta` | 案例、计划、工作目录、成品目录与生成时间 |

## 4 状态怎么定

`result_build.py` 从真实检查文件推导，模型不能把失败写成 `success`：

- `success`：计划校验、版式检查、导出检查全部 0 错误，契约字段全部映射且产物存在，页级证据与修改记录齐全。
- `partial`：存在任何 gap（缺契约、缺产物、检查错误、缺证据/记录、导出缺失）。
- `blocked`：最终 pptx 不存在或输入不可读，无法完成。
- `undetermined`：材料齐全但对要求无法判定（如互相矛盾）。
- `refused`：要求超出题面边界（如需自行编造数据、伪造对照结果）。

`plan.status` 只能写得更谨慎（`partial`/`blocked`），不能覆盖检查失败。

## 5 契约映射

`work/contract_map.json`：

```json
{
  "fields": {
    "editable_pptx": {"value": "talk.pptx", "artifact": "talk.pptx", "status": "full"},
    "rendered_preview": {"value": "preview/talk.pdf", "artifact": "preview/talk.pdf", "status": "full"},
    "slide_evidence": {"value": "evidence.json", "artifact": "evidence.json", "status": "full"},
    "render_record": {"value": "render_record.json", "artifact": "render_record.json", "status": "full"}
  }
}
```

字段名从运行时 `case.json` 的 `output_contract` 原样读取，不猜近义词、不自造字段。
