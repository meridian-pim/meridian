# 03 · 令牌视图旗标

状态：已完成

范围：**中**（列 + 签发/更新 + 请求上下文；真正合成在 04/05/06）。本批 2 条。

主要文件：`src/meridian/db/migrations/versions/0025_*.py`（必须 **0024 之后**）、`src/meridian/db/models/user.py`（`DavCredential`）、`src/meridian/db/models/mcp_token.py`、`src/meridian/domain/users/service.py`、`src/meridian/domain/mcp_tokens/`、`src/meridian/dav/deps.py`、`src/meridian/dav/auth.py`、`src/meridian/mcp/context.py`、`src/meridian/mcp/auth.py`、`src/meridian/mcp/settings.py`、`src/meridian/api/v1/admin.py`、`src/meridian/api/schemas/admin.py`、`src/meridian/cli.py`、`frontend/src/components/admin/CredentialsPanel.vue`、`src/meridian/domain/app_settings/runtime.py`。

不要顺手改：[02](02-overlay-store.md) 的 overlay 表、[05](05-caldav-synthetic.md) 的 REPORT/PUT、[06](06-mcp-overlay-tools.md) 的工具清单、[08](08-calendar-ui.md) 的日历页。不要把 per-token 旗标写进 `app_settings`。

## 怎么做

**先串行迁移+模型+principal，再并行签发面（CLI / admin API / CredentialsPanel / 设置键可同一消息最多 4 路，但 `admin.py` 与 `CredentialsPanel` 不要两路同时改同一表单契约）。**

1. （须串行）令牌列 + `authenticate_dav` 把 credential 挂到 `request.state` + `McpPrincipal` 带 `show_original`；改旗标必须失效 MCP 60s 校验缓存。完成前 05/06 不要假设 state 里有 id。
2. （可并行，等第 1 步：CLI 改 `cli.py`；admin schema+`admin.py`；`CredentialsPanel.vue`；`mcp/settings.py` 描述符。）创建时带开关，创建后可 PATCH，默认 `show_original=false`。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `admin.py` 里无关的 jobs/widget 大段。

做完跑：令牌签发/校验单测（默认 false；PATCH 后 verify 看到新值；DAV `request.state` 能取到 credential id）。前端 CredentialsPanel 组件测或 e2e 不必本批强求。子代理不要 commit。

---

## DAV / MCP 凭据列与请求身份

- **目标：** 每个 DAV 应用密码、每个 MCP 令牌都有「是否显示覆盖前原文」；默认否。请求期间能读到这列，而不是只有 `user_id`。
- **位置：** `DavCredential`、`McpToken`；`UserService.authenticate_dav`（已返回 `(User, DavCredential)`，`dav/deps.py:current_user` 今天丢掉了 credential）；`VerifiedMcpToken` / `McpPrincipal`；`McpTokenService` 增加 update，改 hash 缓存失效与吊销同一路径。
- **思路：**
  - 列名贴 issue：`show_original BOOLEAN NOT NULL DEFAULT false`（true=原文，false=覆盖后）。不要和未来自动化的 `ignore_overlay` 混用。
  - 样板：`widget_tokens.allowed_cidrs` 那种「令牌表加列」。
  - widget token **本轮不加** 这列。
  - REST 会话无此旗标（始终覆盖后）。
  - 不要新 token 表、不要改 `mrd_` / 不透明 DAV 密码格式。

---

## 签发、PATCH、MCP 工具开关

- **目标：** 创建时能选，创建后能改；全局 `mcp.overlay_tools_enabled` 默认 true（关则不暴露 `overlay_*`，06 才接线）。
- **位置：** `cli.py` 的 `create-dav-password` / `mcp-token issue`（及对称 update 若已有子命令，没有就加）；`AdminDavCredentialCreateIn` / `AdminMcpTokenCreateIn` + 新 PATCH；`CredentialsPanel.vue` 表单（DAV/MCP 增加开关；widget 表单不动）。`mcp/settings.py` 的 `DESCRIPTORS` → `McpSettings` → `runtime.py` 显式 import 列表。`docs/09-settings.md` 项数若 01 已改，实现时对齐，不要再另发明键名。
- **思路：**
  - `extra=forbid` 的 admin schema 必须加字段，然后 `make gen-types`。
  - PATCH 吊销以外的更新：只改 `show_original`（和 label 若已有更新口）。
  - 设置键两段名：`mcp.overlay_tools_enabled`。抄 `mcp.write_enabled`：下一请求生效，不要重启。
  - 本批只登记开关，不要注册 `overlay_*` 工具（06）。
