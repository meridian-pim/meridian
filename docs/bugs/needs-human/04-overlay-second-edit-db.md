# Integration DB unavailable for #41

计划：`04-overlay-second-edit-500.md`（GitLab #41）

## 不确定什么

本机无 PostgreSQL / Docker，无法跑 `tests/integration/test_api_events.py::test_readonly_second_patch_merges_overlay` 做 REST 端到端复现，因此未能 100% 钉死用户侧「二次编辑 → 请求失败 HTTP 500」的唯一栈。

## 已做（带单测）

- `OverlayService._upsert`：安全 merge（`patch is None`）、`flag_modified`、`IntegrityError` 嵌套事务后重试 merge
- REST `_format_point`：未知 TZID 不再 `ZoneInfoNotFoundError` 裸 500
- FE：`encodeURIComponent` 资源 id；保存后刷新 `detailOcc.etag`
- 单元测：`tests/unit/test_overlay_upsert_merge.py`
- 集成测已写好，待有 DB 时跑：`test_readonly_second_patch_merges_overlay`

## 已跳过

- 手工二次编辑复现与关 GitLab #41（需运行中的后端 + 只读日历）
