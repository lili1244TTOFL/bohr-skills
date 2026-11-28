## 7 限制

- 不联网核验条目真伪；`doi_status.json` 只判形态，不判存在性。
- 旧标记不移位：原句只有一个标记、语义上要拆成两个时，第二个留在原位（`--merge-new-into-mark` 可并回一处）。
- 图片内容不可读，只读题注、题注上下文与表格单元格文本。
- 预览依赖外部 LibreOffice；找不到时跳过并记 `material_gaps`。
- 英文稿件：文献表节标题按中文「参考文献」匹配，纯英文 `References` 需人工确认该节是否被识别。

已知缺陷（v2 未改代码，使用时必须知情）：

- 步骤状态：非必需步骤失败时 `status` 已会降为 `partial`（本次已修）；`required=True` 的步骤失败仍记 `blocked`。判断成品是否可信，除 `status` 外还要看 `report.json` 分项。
- 目标规范以命令行 `--style` 为准；从 `task.md` 自动识别的规范写在内部 `plan["style"]`，平台形态下不被采纳，需显式传 `--style apa7|ieee`。
