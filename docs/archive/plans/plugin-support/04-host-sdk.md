# 04 · 宿主 SDK（日历 / 联系人 / 工时）

状态：已完成

范围：**大**（穿过 collection 创建、写入管线和 sidecar，但只做法门面）。本批 2 条。

主要文件：`src/meridian/plugins/sdk.py`（或 `plugins/host_services.py`）、测试 `tests/integration/test_plugin_sdk.py`。只**调用**现有 service，不改协议语义。

不要顺手改：[05](05-search-live.md)、[07](07-example-plugin.md) 示例不要在本批开始调用 SDK、Highlights 对账逻辑、DAV 方法、`ResourceService` 11 步除了走现有公开 `put`/`delete`、`time_records` 表结构。

## 怎么做

**先只读/可写 collection 门面，再 CRUD 门面。** 可同一子代理连续做；不要拆两路同时改 `sdk.py`。

1. （须串行）collection 创建：只读 generated vs 可写 local。完成前不要写事件/联系人封装。
2. （须串行，等第 1 步）事件 / 日历元数据 / 联系人 / 工时的 CRUD 门面 + 集成测。示例插件（07）禁止本批引用。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要新建 `resource_plugin_data`。不要从 `plugins/` import `meridian.db`（L1 约定：走 domain service）。

做完跑：集成测用测试夹具插件或直接调 SDK（无 07 也要绿）：建只读日历并 `put` 一条 VEVENT；建可写通讯录并写联系人；写/改/删一条工时；只读 collection 拒绝来自 SDK 的「当可写改」若这是门面保证。子代理不要 commit。

---

## 插件可建只读或可写日历 / 通讯录

- **目标：** 同步类插件能向宿主申请一条日历或通讯录：只读（`source_type=generated`，DAV 客户端能看见但不能当本地可写集）或可写（`source_type=local`，走统一写入管线）。
- **位置：** 复用 `CollectionService.create` / `create_with_slug`（已接受 `source_type`）。门面参数：`plugin_id`、display name、kind（calendar|addressbook）、`writable: bool`。所有权要能事后认出是哪个插件的（slug 约定 `plugin-<id>-...` 或 collection 上已有字段；**不要**为此改 DAV 协议）。删除/停用策略：禁用插件不自动删 collection（避免 DAV 客户端大面积消失）；是否提供 `sdk.collections.delete` 本批做明确函数，默认谨慎。
- **思路：** 只读写入仍走 `ResourceService` 的 system/generated 通道（对照 Highlights / ADR 0005），不要把 sidecar 行投影进 `raw_data`。可写就是普通 local collection，插件用和 REST 相同的 service，受同一套权限/用户。不要发明第二套 ETag/sync_seq。

---

## 事件 / 联系人 / 工时 CRUD 门面

- **目标：** 插件在进程内增删改查事件、日历对象、联系人、工时，方便同步类；本批用测试证明，kitchen-sink 示例不调用。
- **位置：** 门面包装 `EventService` / `ResourceService` / `Contact` 领域 / `TimeRecordService` 已有方法。查询走现有 list/get，不要 SDK 直接 SQL。工时是 sidecar（ADR 0012），不要 `ResourceService.put` 工时。任务（VTODO）若与事件同管线可一并露出，但不要新开任务产品面。
- **思路：** `PluginContext` 在 01 留 `sdk` 或 `services` 注入点，本批填上。每次请求/job 用当前 session，不要在 Context 上长期持有 service 实例。写成功后走现有 `queue_live_notify`（一等 kind：`events`/`contacts`/`time`/`collections`），这样没做 05 时前端仍能刷新一等页面。插件私有 live kind 留给 05。
