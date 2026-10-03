# 04 · REST 覆盖后读写

状态：已完成

范围：**大**（Web / Widget / 搜索前置都吃 `list_occurrences` 和现有 CRUD）。本批 2 条。

主要文件：`src/meridian/domain/events/service.py`、`src/meridian/domain/tasks/service.py`、`src/meridian/domain/events/write.py`、`src/meridian/domain/tasks/write.py`、`src/meridian/api/v1/events.py`、`src/meridian/api/v1/tasks.py`、`src/meridian/api/schemas/events.py`、任务对称 schema、`src/meridian/mcp/serialize.py`（occurrence 摘要字段，06 会再用）。

不要顺手改：[05](05-caldav-synthetic.md) 的 `dav/caldav/*`、[06](06-mcp-overlay-tools.md) 的工具注册、[07](07-search-export-widget.md) 的 `search/repository.py` 与 `imex/service.py`、[08](08-calendar-ui.md) 的 Vue。不要放宽 `ResourceService._assert_write_allowed`。

## 怎么做

**须串行：先读路径合成 + DTO 标记，再把只读集合上的写改到 OverlayService。** `writable_calendar()` 是事件和待办共用，不要两路同时改 `events/write.py`。

1. （须串行）`EventService.list_occurrences` / `TaskService.list_occurrences` 在返回前 `OverlayService.apply_occurrences`（REST 无开关，**总是** apply）。occurrence DTO 增加 overlay 状态、合成 etag。详情 GET 同样叠补丁。
2. （须串行，等第 1 步）`POST/PATCH/DELETE /events`、`POST /tasks/{id}/complete` 以及对应 PATCH：目标日历 `source_type != local` 时走 overlay 原语，而不是 `assert_writable` → 403。`If-Match` 对只读目标匹配 **合成 etag**。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `dav/caldav/query.py`；它应在 05 改为调用已合成的 `list_occurrences`。

做完跑：`tests/integration/test_api_events.py`、`test_api_tasks.py` 增补：只读日历 PATCH 不再 403、原文 `raw_data` 不变、列表带 overlay 标记、hide 仍出现、complete 只写 sidecar。原有 `test_readonly_collection_rejected` 对 **ResourceService.put 用户通道** 仍应成立。子代理不要 commit。

---

## 读路径一律 apply

- **目标：** 会话 REST 列出的实例已经是覆盖后：补丁字段、隐藏浅标记、overlay 新增事件出现在原只读 `collection_id` 下。
- **位置：** `list_occurrences` 两处；`GET /api/v1/events/{id}` / `tasks/{id}`；`EventOccurrenceOut`（及任务列表项）加 `overlay` / `overlay_hidden` / 合成 `etag` 等字段。管理端 `GET /admin/resources/{id}` **不要** apply。
- **思路：**
  - apply 放在领域 list，避免 REST/MCP/Widget 各叠一次。本批 REST 调用处不传 `show_original`。
  - 给 list 增加可选 `apply_overlay: bool = True`，让 05 原文视图的 DAV 传 `False`。默认 True，避免漏叠。
  - 隐藏实例：`include_cancelled` 类比，默认仍返回，前端靠 `overlay_hidden` 淡显。不要用 `is_cancelled` 冒充隐藏。
  - 搜索、导出本批不动（07）。Widget 若走同一 `list_occurrences`，读会自动对；07 再验收。

---

## 只读集合上的写 = 覆盖层

- **目标：** 用户（和 REST 客户端）对 School / Highlights 做增删改/完成，只改 sidecar；原文 ICS 与 etag 不变。
- **位置：** `EventWriteService` / `TaskWriteService` 的 `writable_calendar()` 分叉：local → 现管线；只读 → `OverlayService`。路由仍是现有 `/api/v1/events` `/tasks`，不要 `/api/v2`，不要强制前端先等 `/overlay` 资源。
- **思路：**
  - `POST` 且 `calendar_id` 只读 → `kind=add`。
  - `PATCH` 已有只读资源 → `kind=patch`，只把传入字段写入补丁（与现 PATCH 部分更新一致）。`scope` + `recurrence_id` 原样传入 overlay 窗口。
  - `DELETE` 只读资源 → `hide`（不是 `soft_delete`、不进回收站）。再 DELETE 或 `clear` 的语义：提供清除覆盖（含取消隐藏）的口，建议 `POST /events/{id}/overlay/clear` 或 PATCH 显式 clear，避免第二次 DELETE 语义不清。选一种写进 OpenAPI。
  - `POST /tasks/{id}/complete` 只读 → 补丁 `STATUS=COMPLETED`（及现 complete 会写的字段），scope 照旧。
  - 写后 `queue_live_notify`。未来自动化：HOOK payload 带原 `collection_id`；本批可在 overlay-add 注释或结构化 meta 里留字段，**不要**建 automation 表。
  - `copy` 保持新 UID、切断联系，不要改成 overlay。
  - MCP `READ_ONLY_HINT` 本批可暂留，06 再改文案。
