# 04 · 二次编辑覆盖层 HTTP 500

状态：已完成（集成复现见 needs-human/04-overlay-second-edit-db.md）

范围：**中**（先复现再钉根因；写路径在 overlay upsert / etag，不是 CalDAV raw）。本批 1 条。GitLab **#41**。

主要文件（按复现结果取舍，优先后端）：`src/meridian/domain/overlay/service.py`（`upsert_patch` / `_upsert`）、`repository.py`、`patch.py` / `apply.py`（`view_etag`）、`resolve.py`；`src/meridian/domain/events/write.py`、`tasks/write.py`；`src/meridian/api/v1/events.py` / `tasks.py`；必要时 FE：`frontend/src/api/events.ts`（及 tasks）、`EventEditor.vue` / `eventPatch.ts`、`CalendarView.vue`（或 `TaskEditPanel.vue`）保存后 etag 刷新；`tests/integration/test_api_events.py`（及 tasks 对称）。

不要顺手改：CalDAV 合成（`dav/caldav/overlay.py`）、MCP `overlay_*`、搜索/导出/Widget、`copy_to_calendar`、集合 `writable` 语义、GitLab #30 覆盖层展示增强、[02](02-readonly-event-lock-icon.md) 条上图标、历史抽屉对 `uid:`（除非实测踩中）。

## 怎么修

**先复现钉因，再串行修写路径。** 不要一上来并行改 FE + BE。

1. **（须串行 · 主会话）** REST 复现：只读资源 PATCH → 再带新 `If-Match`（GET 合成 etag）PATCH；兼测 overlay-add（`uid:…`）与 base 数字 id；看栈（`_upsert` merge / unique 约束 / GET `parsed_*`+`apply_component`）。区分裸 500 vs 412 etag vs 400 空补丁。
2. **（须串行 · 同上）** 修落在已有 `OverlayService._upsert` / `EventWriteService._overlay_update`（及 tasks 对称）与必要时 FE 保存后刷新 etag（`onEditorSave` / list invalidate）。复用 `view_etag`、`partial_to_overlay_patch`、`resolve_calendar_target`。
3. **（不必拆）** 补集成测：二次 PATCH、ADD+PATCH 再 PATCH、etag 抬升。现有 `test_readonly_patch_keeps_raw_and_marks_overlay` 只盖第一次。
4. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。复现与修可一路；不要同时改日历条 UI。

**禁止：** 新建 overlay REST、改成 copy-to-mine、动 `formats/ical/merge.py` Compat、为修 bug 写回只读 `raw_data`。

修完跑：相关 integration（events/tasks overlay）；手工：只读项首次编辑覆盖层成功 → 再改一次保存应成功且无 500。子代理不要 commit。

---

## 二次编辑有覆盖层的只读项目报 HTTP 500

- **现象：** 只读日历（`source_type != local`）上事件/待办**已有 overlay** 后再保存；Web toast `请求失败（HTTP 500）`（`normalizeApiError`：无领域 message 时的兜底，多为未捕获异常）。复制到我的日历是另一条路，非本故障主路径。
- **位置：** `PATCH /api/v1/events|tasks/{id}` → write.`update` → `_overlay_update` → `OverlayService.upsert_patch` → `_upsert`（同 window 则 merge `patch` 并抬 `overlay_rev`）。If-Match：`view_etag(original_etag, overlay_rev)`。FE：`EventEditor.save` → `buildEventPatch` → `CalendarView.onEditorSave` → `patchEvent`。疑点：集成测缺「已有 overlay 再 PATCH」；首次保存后乐观详情可能不刷新 etag（更像 412）；`reminder_minutes` 不进 `OVERLAY_PATCH_FIELDS`（空补丁更像 400）。契约：`docs/adr/0014-readonly-calendar-overlay.md`、`docs/plan/readonly-calendar-overlay/`。
- **思路：** 先复现再改 upsert/write/etag，不要猜着改 raw。不要新表、不要第三套写入口。
