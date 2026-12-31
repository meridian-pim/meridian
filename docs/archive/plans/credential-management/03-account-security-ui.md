# 03 · 账户与安全页面

> 历史记录。本批已完成，当前操作见[管理设备凭据](../../../public/credentials.md)。

状态：已完成

范围：**中**（改造现有设置页并重整管理员凭据视图，涉及多类凭据状态和权限反馈）。本批 1 条。

主要文件：`frontend/src/views/app/SettingsView.vue`、`frontend/src/router/app.routes.ts`、`frontend/src/components/settings/`、`frontend/src/views/admin/UsersView.vue`、`frontend/src/components/admin/CredentialsPanel.vue`、`frontend/src/components/admin/PluginApiTokensPanel.vue`、`frontend/src/components/admin/SecretOnceDialog.vue`、对应中英文 locale 与 UI/API 测试。

不要顺手改：后端接口必须来自[02](02-credential-api.md)；领域状态和过期判断来自[01](01-access-lifecycle.md)。不改外部 CalDAV 同步面板、ICS 订阅 UI、插件业务设置、Widget URL 机制和视觉基础设施。

## 怎么做

必须在批次 02 API 契约稳定后串行迁移 UI。主会话实现并验证。复用现有设置导航、表单、DataTable、确认框、Toast 与一次性秘密对话框；不新增组件库或第三种管理模式。保留 `/app/settings/account` 路由，通过更新导航文案成为“账户与安全”，避免破坏现有深链接。

做完验证：普通用户只看到本人凭据与类型特有能力，并可操作当前允许修改的特有选项；DAV 默认永久，其他 Token 默认 90 天，选择其他期限或永久有效有清楚状态；明文关闭对话框后前端状态清空且列表无法再次取回；管理员跨用户列表不显示任何一次性明文，仅能强制撤销；改密与登出所有会话仍走原会话机制。

---

## 把本人访问凭据管理放到账户与安全页

- **目标：** 将用户资料、修改登录密码、会话操作以及本人 DAV、MCP、Widget、Plugin API 凭据放在现有账户设置路由下，页面名称为“账户与安全”。DAV 应用密码默认永久有效，其他 Token 默认 90 天；四类均可自定义期限。管理员的用户与凭据界面仅承担跨用户审计和强制撤销，不再有代用户签发控件。
- **位置：** `frontend/src/views/app/SettingsView.vue` 当前 `account` 区域、`frontend/src/components/settings/SettingsPasswordForm.vue`、用户凭据管理组件、`frontend/src/views/admin/UsersView.vue`、两个管理员 Token 面板、`SecretOnceDialog.vue` 与 locale。
- **思路：** 复用现有密码表单、`DataTable`、`confirm` 和 `SecretOnceDialog`。统一显示名称、类型、权限、创建/最近使用、到期、撤销状态；DAV 显示 overlay 选项、Widget 显示 CIDR、Plugin API 显示 scopes，MCP 保留工具访问说明。所有可变的特有选项只由所有者调整。创建弹窗按凭据类型预设 DAV 永久、其他 Token 90 天，并允许设置其他期限或永久有效。秘密仅在签发成功后由所属用户看到一次，关闭即清空。页面只提供基于 `session_epoch` 的现有登出/登出全部会话行为，不声称可以列出或撤销单设备会话。

## 验收记录

- 现有 `/app/settings/account` 页面显示为“账户与安全”，包含本人四类凭据创建、列表、期限、类型特有选项、撤销及一次性明文展示。
- DAV 默认永久，其余 Token 默认 90 天；四类支持任意正整数天数的自定义期限或永久有效。
- 管理页面保留跨用户列表与强制撤销，删除代签和修改选项控件；Widget Playwright 预置凭据改用本人 API。
- `npm run typecheck`、`npm run lint:check` 和 `frontend/src/components/admin/__tests__/secrets.spec.ts` 通过。未运行完整 Playwright E2E。
