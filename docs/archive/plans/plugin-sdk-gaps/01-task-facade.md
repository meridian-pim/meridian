# 01 · 待办写入门面

状态：已完成

范围：**中**（仿 `PluginEvents`，不改写入管线语义）。本批 1 条。

主要文件：`src/meridian/plugins/sdk.py`、`tests/unit/test_plugin_sdk.py`、`tests/integration/test_plugin_sdk.py`。

不要顺手改：[02](02-uid-and-list.md) 的调用方 UID / `list_live`、[03](03-collection-setting.md) 设置类型、事件/联系人 create 签名、`TaskWriteService` 的 overlay 语义、`resource_plugin_data`。

## 怎么做

**同文件，不必拆。** 单个子代理连续做完。

1. （须串行 / 主会话或 1 路子代理）按 `PluginEvents` 加 `PluginTasks`，挂到 `PluginHost.tasks`。完成前不要改 create 的 UID 参数。
2. 子代理 `model`：**`kimi-k2.7-code`**。不要同时改 `TaskWriteService` 的 overlay 路径。不要新建映射表。

做完：写/补 SDK 测（generated 日历 `put` 一条 VTODO，DAV/待办能看见 raw；local 走 `TaskWriteService`）。**不在本地跑测试。** 子代理不要 commit。

---

## 与 PluginEvents 同形的待办门面

- **目标：** 同步类插件能把 VTODO 写进宿主日历。`generated` 走系统通道 `ResourceService.put`（写入 `raw_data`，DAV 和待办页能看见正文）；`local` 走 `TaskWriteService`。`PluginHost.tasks` 与 `.events` 同形：`get` / `create` / `update` / `delete`，`as_writable` 语义一致。
- **位置：** `src/meridian/plugins/sdk.py` 的 `PluginEvents`（约 150–256 行）是模板。`PluginHost.__init__` 现有 `.events` / `.contacts` / `.resources`。字段用已有 `TaskFields` / `PartialTaskFields`；生成 iCal 用 `from_task_fields`；系统通道 meta 用已有 `_SYSTEM_JOB`。`TaskWriteService`（`domain/tasks/write.py`）只用于 **local**。generated 上 `TaskWriteService.create` 会走 `OverlayService`（用户覆盖，不写 `raw_data`），**不要**拿来当同步写入。
- **思路：** 复制 `PluginEvents` 的 local/generated 分支，把 VEVENT 换成 VTODO。create 本批仍内部 `new_uid()`（02 再加调用方 UID）。不要改 REST/MCP 待办 API。不要让插件 `import meridian.db`。kitchen-sink 示例本批不要开始调用。
