# 08 · 待办完成度、日程优先级

范围：**中**。本批 2 条。投影列已经在，缺的是表单和写入。

主要文件：`TaskEditForm.vue`、`src/meridian/api/schemas/tasks.py`（已有 `percent_complete`）、`EventEditorFields.vue`、`EventEditor.vue`、`eventPatch.ts`、`src/meridian/api/schemas/events.py`（Create/Patch/Out **没有** `priority`）。

不要顺手改：待办排序预设（[13](13-task-sort-presets.md)）、高级搜索筛优先级（[12](12-search.md)）。

## 怎么修

**两路并行**（文件不重叠）：

1. 待办：`TaskEditForm` 完成度 0–100（滑块或数字）。PATCH 已有字段。
2. 日程：`EventCreateIn` / `EventPatchIn` / `EventOut` 补 `priority`（与待办同一套 0–9 / high·medium·low·none，复用 `components/tasks/priority.ts`）。编辑器加选择器。写入走 iCal `PRIORITY`，不要 sidecar。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 待办要能写完成度

- **现象：** 索引和 API 有 `percent_complete`，勾选只在 0 和 100 跳。表单没有完成度。
- **位置：** `TaskEditForm` / `TaskDetailSummary` 都没有完成度。勾选走 `completeTask`，乐观更新 0 或 100。`IN-PROCESS` 只能从其它客户端进来，表单不能选。
- **思路：** 编辑里一个 0–100 控件。100 与「完成」对齐（已有 `isTaskCompleted`）。1–99 不要假装已完成。列表本批不必做进度条。不要新表。

## 日程要能写优先级

- **现象：** `calendar_index.priority` 和 `EventOccurrenceOut.priority` 有；创建/PATCH/详情 Out 没有；编辑器没有控件。
- **位置：** `EventCreateIn` / `EventPatchIn` / `EventOut` / `EventFields` 都没有 `priority`（`from_fields.py` 写死 `None`）。列表 `EventOccurrenceOut.priority` 有，日历 UI 不用。ICS 解析会进 `calendar_index`。
- **思路：** 写入走 iCal `PRIORITY`，档位复用 `components/tasks/priority.ts`。OpenAPI 生成类型一起更新。搜索筛优先级是 [12](12-search.md)。
