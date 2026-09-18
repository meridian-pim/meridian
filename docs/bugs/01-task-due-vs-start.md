# 01 · 代办截止日期被起始日顶替

状态：已完成

范围：**中**（消费侧 due 优先级 + 日历跨度；写路径已对，不必重做表单）。本批 1 条。GitLab **#25**。

主要文件：`frontend/src/components/tasks/grouping.ts`、`TaskRow.vue`、`TaskDetailSummary.vue`、`frontend/src/components/calendar/taskCalendar.ts`、`grouping.spec.ts`。可选：`src/meridian/formats/ical/parse.py`、`src/meridian/api/v1/tasks.py`。

不要顺手改：[02](02-admin-row-actions.md) 管理后台 DataTable；[03](03-context-menu-hover.md) 右键/悬浮（`TaskRow` 只改日期文案/逾期 class，不要动 Tooltip/ContextMenu 嵌套）；`TaskEditForm.vue` / `patch.ts` / `dates.ts` / `TaskEditPanel` 写路径；`TaskQuickAdd.vue`；事件 `DTEND`。

## 怎么修

**同消费链，不必拆子代理。** 主会话一次做完。若做完前端后 API 投影仍错，再串行可选后端。

1. **（须串行 · 主会话）** 改 `grouping.ts` 的 `occurrenceDueKey`：有 `due` 用 `due`，否则回退 `instance_start`（对齐 Widget `status.ts`）。重复实例有 `recurrence_id` 时仍用实例时间、不用母件 due（保住现有 `grouping.spec`）。
2. **（须串行 · 同上）** `TaskRow.vue`、`TaskDetailSummary.vue` 展示复用同一 helper，不要再写一套 `instance_start ?? due`。
3. **（须串行 · 同上）** `taskCalendar.ts`：有 `due` 时条的结束落到截止；复用 `eventDayKey` / `addDaysYmd`，不新建映射模块。
4. **（可选 · 仅当前端仍对不上 API）** `parse.py`：VTODO 同时有 DTSTART+DUE 时 `span.end` 用 DUE；`keep_today_occurrence` 逾期看 `due`/`due_utc`。
5. 子代理若拆：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `TaskRow` 的菜单嵌套（那是 03）。

修完跑：`pnpm test -- grouping taskCalendar`；回归 `taskEditForm`。子代理不要 commit。

---

## 代办编辑页截止日期没用，起始日期被当成截止日期计算

- **现象：** 表单「开始 / 结束」能填也能 PATCH（`dtstart`+`due` 入库），但列表逾期、分组、行上日期、详情摘要仍把**起始**当截止。开始=周一、截止=周五时按周一切逾期/进「今天」。仅有截止、无开始时碰巧对（后端把 DUE 投影成 `instance_start`）。Widget 已是 `due ?? instance_start`，待办页相反。
- **位置：** `grouping.ts` → `occurrenceDueKey` = `instance_start ?? due`；`isTaskOverdue` / `groupTasks` / 默认排序走该 key；`TaskRow.vue`、`TaskDetailSummary.vue` 同样 `instance_start ?? due`；`sort.ts` 的 `end` 已是 `instance_end ?? due`；`taskCalendar.ts` 条用 `instance_*` 不吃 DUE；可选 `parse.py` 有 DTSTART 时 `span.end` 不吃 DUE。契约：开始→`DTSTART`/`dtstart`，结束→`DUE`/`due`。归档 `archive/2026-09-18/02-task-dates.md` 已做双日期表单但明确没改 grouping。
- **思路：** 截止语义对齐 Widget：有 `due` 用 `due`。复用 `occurrenceDueKey`，不要新日期组件。不要重做 `TaskEditForm` 写路径。
