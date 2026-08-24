# 02 · 代办日期模型：时间精度 + 开始/结束 + 自动展开

状态：已完成

范围：**大**（表单重构 + patch/create 扩展 + 测试；后端已支持）。本批 3 条。

主要文件：`frontend/src/components/tasks/TaskEditForm.vue`、`frontend/src/components/tasks/patch.ts`、`frontend/src/components/tasks/dates.ts`、`frontend/src/components/tasks/TaskEditPanel.vue`、`frontend/src/components/calendar/EventEditorFields.vue`、相关测试（`taskEditForm.spec.ts`、`patch.spec.ts`、`eventEditorFields.spec.ts`）、`frontend/src/locales/zh-CN/tasks.ts`。

不要顺手改：`TaskQuickAdd.vue`（仍 date-only）；`taskCalendar.ts`（已支持 timed task）；后端 `from_fields.py` / API schema（已支持 `dtstart`+`due`+`time_type`+`tzid`）；`grouping.ts` / `sort.ts`（已认 `instance_start`）；Widget `TaskRow.vue`；`EventEditor.vue`。

## 怎么修

三条都改 `TaskEditForm.vue`，**须串行、不拆子代理**。先做日期模型（时间精度 + 开始/结束），再改 `moreOpen` 默认。

1. **（串行 · 主会话）日期模型重构**：
   - `TaskEditForm` 的单个 `NaturalDateInput` 改为双日期+可选时间区，复用 `eventTime.ts`（`isoToDateTimeLocal`、`dateTimeLocalToOffsetIso`、`eventFormTimesForAllDay`）和 `Switch`（全天/指定时间）+ `datetime-local` + `TimezonePicker`。
   - 布局参照 `EventEditorFields` 的 start/end 网格。
   - `patch.ts` / `dates.ts`：`TaskPatchDraft` 增 `allDay`/`tzid`/`dtstart` ref；`buildTaskPatch` 在改时间时发 `time_type`、`due`、`dtstart`、`tzid`。
   - `TaskEditPanel.draftToCreate`：按表单状态发 `time_type: 'date' | 'zoned'` + 完整 ISO `due` + 可选 `dtstart`。
   - **不要**新建独立 `TaskTimeInput` 组件；内联或抽与事件共用的 form 片段（YAGNI 优先内联）。

2. **（串行 · 同上）自动展开更多选项**：
   - `TaskEditForm`：`resetCreate()` 和 `resetFromTask()` 改 `moreOpen = true`。
   - `EventEditorFields`：`watch(openNonce)` 改为 `moreOpen.value = true`。
   - 保留 `Collapsible` 让用户仍可手动收起。

3. 更新测试：`taskEditForm.spec.ts`（双日期 + 时间 + 新建默认展开）；`patch.spec.ts`（`dtstart`+`time_type`+`tzid` PATCH）；`eventEditorFields.spec.ts`（空新建也展开）。

修完跑：`pnpm test -- taskEditForm patch dates eventEditorFields`。子代理不要 commit。

---

## 代办也像日程一样支持精确到分钟，但也可以不填写时间

- **现象：** 表单只用 `NaturalDateInput`（`<input type="date">`），只能选日历日。创建时强制 `time_type: 'date'`。编辑时 `dueValueForPatch` 会保留原 ISO 里的时刻，但用户无法在表单里改。后端/CalDAV 已完整支持 `time_type`（`date`/`zoned`/`utc`/`floating`）、`due`、`dtstart`、`tzid`。列表/详情展示已能显示分钟（`TaskRow` 在 `!is_all_day` 时用 `Intl.DateTimeFormat` 带 `hour/minute`）。
- **位置：** `TaskEditForm.vue`（单 `NaturalDateInput`）；`TaskEditPanel.draftToCreate` L353–356（强制 `time_type: 'date'`）；`dates.ts`（`dueValueForPatch` 保留时刻但无入口设置）；`patch.ts`（`buildTaskPatch` 不发 `tzid`）；后端 `TaskCreateIn`/`TaskPatchIn`（已有 `time_type`/`due`/`dtstart`/`tzid`）。
- **思路：** 把 `NaturalDateInput` 换成与 `EventEditorFields` 同构的日期/时间区——复用 `eventTime.ts` 和 `Switch`（全天切换）+ `datetime-local` + `TimezonePicker` + 时刻预设。`draftToCreate` 按表单状态发 `time_type: 'date' | 'zoned'`。不要新建独立组件，内联复用。

## 代办支持开始日期和结束日期

- **现象：** UI 只有一个「截止日期」（`NaturalDateInput` → `due`），无开始字段。API 响应已有 `dtstart`、`dtend`（span 起止）、`due`（iCal `DUE`）。CalDAV `DTSTART` + `DUE` 组合后端已完整解析和写入。`TaskCreateIn`/`TaskPatchIn` 有 `dtstart` 和 `due`，但前端从不发 `dtstart`。排序已有 `start` → `instance_start`。
- **位置：** `TaskEditForm.vue`（单 `due`）；`TaskEditPanel.occurrenceFromTask` L149–150（`instance_start ← dtstart`）；后端 `from_fields.py`（VTODO `DTSTART`+`DUE`）；`TaskPatchIn`（有 `dtstart`）。
- **思路：** 产品语义：开始 → `dtstart`（iCal `DTSTART`），结束 → `due`（iCal `DUE`）——与现有 CalDAV 数据一致。表单改双字段（开始、结束），布局复用 `EventEditorFields` start/end 网格。可选：开始为空（仅截止）、结束为空（仅开始）、都无。`buildTaskPatch` 分别 PATCH `dtstart`、`due`、`time_type`/`tzid`。不要 invent `DTEND`。

## 在侧边栏新建和编辑代办和日历时自动展开更多选项

- **现象：** 待办新建 `moreOpen = false`，编辑看 `hasAdvancedValues`（无标签/描述/重复/提醒/优先级/完成度/非默认日历则收起）。日历同理：`EventEditorFields` watch `openNonce` → `hasEventAdvancedValues`。
- **位置：** `TaskEditForm.vue` L77/L129/L168（`moreOpen`）；`EventEditorFields.vue` L61–68（`moreOpen` + `openNonce`）；测试 `taskEditForm.spec.ts` L71–77（空表单收起）、`eventEditorFields.spec.ts` L238–243（空新建收起）。
- **思路：** `TaskEditForm` 的 `resetCreate()`/`resetFromTask()` 和 `EventEditorFields` 的 `watch(openNonce)` 都改 `moreOpen = true`。保留 `Collapsible` 让用户仍可手动收起。更新测试断言。不要动侧栏容器或全局 store。
