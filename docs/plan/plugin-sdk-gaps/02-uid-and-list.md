# 02 · 按外部标识更新，并列出集合里的现存资源

状态：已完成

范围：**中**（门面参数 + 一层 list，不改 UID 全局唯一约束）。本批 2 条。

主要文件：`src/meridian/plugins/sdk.py`、`src/meridian/domain/tasks/write.py`、`src/meridian/domain/events/write.py`、`src/meridian/domain/resources/service.py`、`tests/unit/test_plugin_sdk.py`、`tests/integration/test_plugin_sdk.py`。

不要顺手改：[03](03-collection-setting.md) 起的设置类型、`resource_plugin_data`、UID 跨集合唯一这条产品规则、DAV href 生成算法。

## 怎么做

**同批须串行（都碰 sdk / write）。** 单个子代理连续做完。

1. （须串行）create 接受调用方 UID；put 暴露 `external_href` / `external_etag`。完成前不要做 list。
2. （须串行，等第 1 步）`list_live`：某用户某集合的存活资源。
3. 子代理 `model`：**`kimi-k2.7-code`**。不要新建映射表。不要让 `get_owned_by_uid` 变成「跨集合不唯一」。

做完：测「同一 UID 更新 generated 待办/事件」；测「列出集合内资源后能删掉源里已消失的条目」。**不在本地跑测试。** 子代理不要 commit。

---

## 创建时接受调用方 UID（或外部 href）

- **目标：** 插件同步能用源侧稳定 UID 创建，下次用同一个 UID 找到并更新/删除。`PluginEvents.create` / `PluginTasks.create` / `PluginContacts.create`（contacts 的 generated 路径已有 `fields.uid`）接受可选 `uid`；缺省仍 `new_uid()`。系统 `put` 把已有的 `external_href` / `external_etag` 从门面传下去。更新仍以宿主 `resource_id` 为主；按 UID 查找复用 `ResourceService.get_owned_by_uid`（UID 在该用户全部集合里仍必须唯一，冲突仍 `ConflictError`）。
- **位置：** `sdk.py` 的三个 create；local 路径要让 `EventWriteService.create` / `TaskWriteService.create` 能吃可选 UID（现在写死 `new_uid()`）。`ResourceService.put` 已有 `external_href` / `external_etag`，门面加可选参数往下传即可。
- **思路：** 可选参数，默认行为不变。不要为插件建 `resource_plugin_data` 或旁路映射表。不要改 `new_rest_href()` 的 href 策略（UID 进 iCal，href 仍宿主生成，除非调用方显式给 `external_href` 当同步锚点存在 `put` 列上）。

---

## 按集合列出存活资源

- **目标：** 同步对账能拿到某集合里现在还活着的资源（uid / resource_id / href / component_type 够用），才能删掉源里已经消失的条目。按时间窗口列实例不够。
- **位置：** `ResourceRepository.list_live(session, collection_id=)` 已有，DAV / imex / reindex 在用。`ResourceService` 和 `PluginHost.resources`（现在就是 `ResourceService`）没有「校验所有权后列出该集合」的公开方法。
- **思路：** 在 `ResourceService` 加薄封装：先 `CollectionService.get_owned`，再 `list_live`。不要 SDK 直接 SQL。不要返回已软删行。不要为了插件把 `list_live` 改成跨用户扫描。
