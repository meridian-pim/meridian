# 02 · 插件设置存储与 API

状态：已完成

范围：**中**（一张新表 + 一条插件设置通道，不碰冻结的 `RuntimeSettings`）。本批 2 条。

主要文件：`src/meridian/db/models/`、Alembic 新版本、`src/meridian/domain/` 插件设置服务、`src/meridian/api/v1/` 插件列表与设置路由、`src/meridian/api/schemas/`、`docs/03-data-model.md`（只补本表，不顺手补 time_records 文档债）。

不要顺手改：[03](03-jobs-rest-mcp.md) 的挂载、[06](06-plugin-settings-ui.md) 的 Vue、主 `REGISTRY` / `SettingDescriptor.key` 两段正则、`SettingsRegistry.vue` 的编辑器逻辑（只允许把插件键从 System 列表**滤掉**——若它们从未进 `REGISTRY` 则 System 页不用改）。

## 怎么做

**同领域，须串行：先表和领域服务，再 HTTP。** 不要两路同时改 `api/v1/__init__.py`。

1. （须串行）迁移 + model + 领域服务。完成前不要写路由。
2. （须串行，等第 1 步）Admin / 用户 HTTP + `enabled`。把新 router 放进 `api/v1/__init__.py` 的 `_routers`（本批独占该元组的插件项）。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要把插件键 `register()` 进 `core/settings_registry.py`。

做完跑：设置读写集成测（管理侧写 `app_settings`、用户侧写新表、禁用插件后用户 API 行为、未知插件 404、单用户 `user_id`）。子代理不要 commit。

---

## 用户侧表与两套描述符持久化

- **目标：** 每个插件可声明管理侧 / 用户侧 `SettingDescriptor`；管理侧值进已有 `app_settings` 表；用户侧值进新表 `user_plugin_settings`（为以后多用户准备，v1 仍按当前用户写）。
- **位置：** 新 migration；`db/models/` 导出供 Alembic `env.py` 看见。领域服务不要放进 `AppSettingsService` 里搅和一等键。键：管理侧 `plugin.<id>.<name>`（允许三节，**只走插件通道**）；用户侧表列 `user_id` + `plugin_id` + `key` + `value`，唯一约束三者。描述符来自 01 的 Context（插件 `register` 时登记），校验复用 `SettingType` / min/max/choices，不要第二套类型系统。
- **思路：** `AppSettingsService.set` 继续只认主 `REGISTRY`（未知键仍拒绝）。插件管理侧另开 `PluginSettingsService`，读写同一张 `app_settings` 表但按前缀/白名单（已加载插件的 admin 描述符）。**不要**给 `RuntimeSettings` 加 `plugin` group。`enabled` 是宿主字段（每个已发现插件都有），默认 true，存在 `plugin.<id>.enabled`。改 `enabled` 热生效（下一请求 / 下一 tick 读快照），不必 `restart_required`。不要建 `resource_plugin_data`。

---

## 插件列表与设置 HTTP

- **目标：** 管理侧能列出插件、读写该插件管理侧设置、切换启用；用户侧能列出「有用户描述符且已启用」的插件并读写自己的值。
- **位置：** `GET/PATCH /api/v1/admin/plugins`、`GET/PATCH /api/v1/admin/plugins/{id}/settings`（须 admin）。用户：`GET /api/v1/plugins`、`GET/PATCH /api/v1/plugins/{id}/settings`（须登录；禁用或无用户描述符 → 404，不要 403 泄露）。OpenAPI 字段对齐现有 `AdminSettingOut` 能复用的部分（type、default、choices、secret），没有的不要硬造 `on_change` 到一等 `OnChange` 枚举。`scripts/dump-openapi.py` / `make gen-types` 随本批 API 走。
- **思路：** 列表项至少：`id`、`name`、`version`、`enabled`、`origin`（in-tree | dir）、`has_user_settings` / `has_admin_settings`。PATCH 设置体模仿 `AdminSettingsPatchIn` 的 `items`，但不要走 `apply`/`on_change` 那套一等动作（插件设置默认下一请求生效）。过滤：System 的 `GET /api/v1/admin/settings` 继续只返回主 `REGISTRY`，插件键不会出现在那里。
