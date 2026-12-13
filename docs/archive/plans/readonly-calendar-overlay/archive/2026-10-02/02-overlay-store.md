# 02 · 覆盖层存储与 apply

状态：已完成

范围：**大**（所有读写真身；表形状错了后面全要返工）。本批 2 条。

主要文件：`src/meridian/db/migrations/versions/0024_*.py`（序号接当时 head，现为 `0023_user_plugin_settings`）、`src/meridian/db/models/`、`src/meridian/domain/overlay/`（新）、`src/meridian/db/models/__init__.py`。

不要顺手改：[03](03-token-flags.md) 的令牌列（下一号迁移）、[04](04-rest-read-write.md) 的 `EventWriteService` / `api/v1/events.py`、[05](05-caldav-synthetic.md) 的 DAV 模块、`ResourceService._assert_write_allowed` 的只读语义。

## 怎么做

**须串行：先迁移+ORM，再 OverlayService。** 同批不要两路改 `__init__.py`。

1. （须串行 / 主会话或一路子代理）Alembic + 模型。完成前不要写会假设列名的 service。
2. （须串行，等第 1 步）`OverlayService`：add / patch / hide / clear、apply 到 occurrence 列表、field-wins、三档重复窗口。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要改 `formats/ical/merge.py` 的 Compat 清单；不要把 overlay 行插入 `calendar_occurrences`。

做完跑：overlay 领域单测（原文变更后补丁字段仍赢；hide 仍在列表且带标记；add 无原文 UID；`this` 不影响其它实例；`this_and_future` 不碰窗口前；`all` 打整条系列；clear 回到原文）。子代理不要 commit。

---

## Sidecar 表与模型

- **目标：** 每用户在每本只读日历上能存「新增 / 字段补丁 / 隐藏」，按 UID + 重复窗口索引；原文同步或 Highlights 硬删后仍能靠 UID 重绑。
- **位置：** 下一号 Alembic（计划写作 0024，落地时以 head 为准）；`src/meridian/db/models/` 新模块并登记 `__init__.py`。样板：`0021_time_records.py`（sidecar、`ON DELETE SET NULL` 可选资源 FK）。
- **思路：**
  - 键：`user_id` + `collection_id` + `uid` + 重复范围（`recurrence_id` 和/或 `this_and_future` 起点）。`resource_id` 可空缓存。
  - `kind`：`add` | `patch` | `hide`。补丁用 JSON（只含改过的字段），不要整份替换原文 ICS。
  - `add` 自己有 UID（新事件），挂在该 `collection_id` 上，**不**插入 `dav_resources`。
  - 版本列（`updated_at` 或单调 `overlay_rev`）给合成 ETag 用。
  - 不要第四种 `source_type`，不要 `is_readonly`。
  - 本批不要改 `dav_credentials` / `mcp_tokens`（03）。

---

## OverlayService：apply 与写入原语

- **目标：** 其它批次只调这一处：给定原文 occurrence / 解析后的主组件 + 覆盖行 → 合成结果；写入不碰 `ResourceService.put`。
- **位置：** 新包 `src/meridian/domain/overlay/`（`schemas.py` / `repository.py` / `service.py`）。调用方可先不接线 `list_occurrences`（那是 04）。
- **思路：**
  - `apply_occurrences(...)`：输入投影行（或等价 DTO），输出带 `overlay: none|patch|hide|add`、合成后的摘要字段、合成 etag 材料。隐藏实例 **留在列表**，标 hide，不要过滤掉。
  - `apply_component(...)`：字段级叠在 parse 后的 master/override 上，供 05 合成 ICS。
  - `upsert_patch` / `hide` / `add` / `clear`：写 sidecar；`publish` live `events`/`tasks`（与工时 sidecar 一样不要走 `HistoryService.append`）。
  - 重复：`this` 打单个 `recurrence_id`；`all` 打 UID 且 recurrence 空；`this_and_future` 存起点，apply 时对 `instance_start >= 起点`（或 recurrence 顺序）生效。禁止 `split_this_and_future`。
  - 原文被 sync 整份覆盖后：按 UID 找到 overlay，只把补丁字段再叠上去。
  - 不要放宽 `CollectionService.assert_writable`。不要登记进 `calendar_occurrences`（`reindex` 会清掉）。
