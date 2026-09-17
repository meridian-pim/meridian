# 06 · 管理侧与用户侧插件设置页

状态：已完成

范围：**中**（新导航和两套页面，表单复用现有行组件，插件不交 Vue）。本批 2 条。

主要文件：`frontend/src/router/admin.routes.ts`、`frontend/src/router/app.routes.ts`、`frontend/src/components/shell/nav.ts`、`frontend/src/locales/{zh-CN,en-US}/`、`frontend/src/views/admin/`、`frontend/src/views/app/`、`frontend/src/api/`（插件 client）、`frontend/src/components/admin/SettingRow.vue`（复用，尽量不改）。

不要顺手改：[05](05-search-live.md) 搜索页、`SettingsView.vue` 的主题/密码/资料表单逻辑、System 页注册表、FullCalendar、Command Palette 大改（侧栏有了即可；调色板要加的话只加 admin 插件入口）。

## 怎么做

**须串行：先抽共用描述符表单并做 /admin，再做 /app。** 共用组件不要两路同时写。

1. （须串行）`PluginSettingsForm`（或等价）+ `/admin/plugins` 列表 + `/admin/plugins/:id` 设置页 + 侧栏「插件」模块。完成前不要改 `/app/settings`。
2. （须串行，等第 1 步）`/app/settings` 增加独立插件入口；点开进入该插件用户侧配置（同一表单组件，数据走用户 API）。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `nav.ts` 和三套 layout 的其它信息架构。

做完跑：`frontend` 里 admin/app 相关 vitest（列表空态、启用开关、保存、禁用插件从用户入口消失）。用浏览器走一遍：admin 侧栏 → 插件 → 保存一项；app 设置 → 插件入口 → 保存用户项（后端示例可到 07 再齐，本批可用 mock）。子代理不要 commit。

---

## /admin 侧栏插件模块

- **目标：** 管理侧边栏有「插件」；展开或进入后看到各已发现插件；点开是该插件的管理侧设置页（描述符表单 + 启用开关）。无自定义业务页。
- **位置：** `ADMIN_PRIMARY_NAV` 增加项；`admin.routes.ts` 增加 `admin-plugins`、`admin-plugin-settings`。页面套 `AdminPage`。启用开关走 `PATCH /api/v1/admin/plugins`。设置行复用 `SettingRow.vue` / `settings.ts` 的 parse/override 逻辑；没有 `on_change` 就不要弹出一等「是否立即应用？」。`pending_restart` 横幅仍只反映一等 `restart_required`，插件代码更新靠既有重启，不在本页做第二套重启。
- **思路：** 侧栏「展开各个插件」优先实现为插件列表页（每行一个插件，点进设置）。若要真的在 `AppSidebar` 里 nested children，保持和现有 nav 数据结构兼容，不要为这一项重写整个 sidebar。i18n 中英都加。空描述符的插件仍要能进页（只显示启用开关和版本）。

---

## /app 设置里的插件入口

- **目标：** 用户设置页有独立「插件」入口（按钮/一节），点开列出有用户侧描述符且已启用的插件，再点进表单。不是把 System 注册表搬到 /app。
- **位置：** `SettingsView.vue` 加入口，路由例如 `app-plugin-settings`（`/app/settings/plugins` 与 `/app/settings/plugins/:id`）。API：`GET /api/v1/plugins`、`GET/PATCH /api/v1/plugins/{id}/settings`。复用第 1 条的表单组件。
- **思路：** 不要在 `/app/settings` 展示 `dav.*` / `jobs.*` 等实例键。禁用或未加载的插件从入口消失。v1 单用户：用户侧值与管理侧值不是同一行（02 的两张/两通道），页面上不要做成「同一键两处改」。
