# Integration DB（本地）unavailable for #41 — 已由 CI 钉死

计划：`04-overlay-second-edit-500.md`（GitLab #41）

## 结论（CI 已过）

本机无 Postgres 时未能 REST 复现；MR pipeline 跑 `test_readonly_second_patch_merges_overlay` 时暴露真因：

二次 `upsert_patch` merge 后 `session.flush()` 触发 `updated_at` onupdate → 属性 expire → `_to_row` 同步读 `row.updated_at` → `MissingGreenlet` → 裸 HTTP 500。

已在 `_upsert` merge 路径 `await session.refresh(existing, attribute_names=["updated_at"])`。CI pipeline #368 success。

## 仍建议人工

- 合入后关 GitLab #41
- 手工：只读项有 overlay 后再保存一次应成功
