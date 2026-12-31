# 02 · 用户 API 与管理员边界

> 历史记录。本批已完成，当前操作见[管理设备凭据](../../../public/credentials.md)。

状态：已完成

范围：**中**（切换四种凭据的所有权 API，并保留管理员跨用户审计与强制撤销）。本批 1 条。

主要文件：`src/meridian/api/v1/auth.py`、`src/meridian/api/v1/admin.py`、`src/meridian/api/schemas/`、`src/meridian/domain/audit/`、`frontend/src/api/` 生成类型契约、API 权限与领域集成测试。

不要顺手改：生命周期与迁移先完成[01](01-access-lifecycle.md)；页面见[03](03-account-security-ui.md)。外部源 API、Plugin Settings API、登录/CSRF 流程、MCP/Widget/Plugin 路由授权业务不在本批扩展。

## 怎么做

必须在批次 01 完成后串行实施。主会话一次完成普通用户与管理员两个授权面，并更新 OpenAPI 生成类型。普通用户的对象归属从当前认证 principal 派生，不能接受请求体的 `user_id`；管理员列表允许跨用户只读，强制撤销必须留下目标与操作者审计。不要为兼容旧管理 UI 继续保留管理员代签。

做完验证：普通用户只能读取、签发、撤销及修改本人允许修改的类型特有选项；伪造/替换 ID 或用户字段不能越权；管理员可以跨用户读元数据并强制撤销，但不能签发、修改或获取明文；签发明文只在本人成功创建响应返回一次；审计事件不含明文、摘要、密文或完整凭据值。

---

## 本人凭据 API 与管理员审计/强制撤销

- **目标：** 为四类访问凭据建立一致的本人管理 API；只允许资源所有者列出、签发、撤销及修改当前支持的类型特有选项。管理员保留跨用户元数据审计与强制撤销，移除管理员代他人签发、修改及接收明文的权限。DAV 应用密码默认永久有效，其他 Token 默认 90 天；用户可显式设置其他有效期或永久有效。
- **位置：** `src/meridian/api/v1/auth.py` 中当前账户资源入口，`src/meridian/api/v1/admin.py` 现有凭据端点，`src/meridian/api/schemas/admin.py` / 相关 schema，`frontend/src/api/admin.ts` 与 `frontend/src/api/me.ts`。可以按类型保持明确的请求/响应字段，不另建通用 API 框架。
- **思路：** 将普通用户身份从 `ApiUser` 取得，忽略或拒绝任何客户端提供的所有者 ID。共享响应元数据包含凭据类型、标签、创建、最近使用、过期和撤销状态；DAV `show_original` 等可变选项仅向所有者开放，Widget CIDR 和 Plugin API scopes 保留各自签发约束。旧管理员列表可迁移为只读跨用户清单；管理员 DELETE 仅执行审计过的强制撤销，所有 POST 签发转到本人接口并由本用户接收一次性秘密，管理员 PATCH 不再修改用户凭据。写清废弃/移除旧管理员创建 API 的兼容影响，不记录完整凭据。

## 验收记录

- `/api/v1/me/{dav-credentials,mcp-tokens,widget-tokens,plugin-api-tokens}` 由当前 principal 限定所有者；新增与修改接口不接受 `user_id`，跨用户 ID 操作返回未找到。
- 管理员签发和 PATCH 接口已从 OpenAPI 和 schema 中移除；管理员 GET 只返回元数据，DELETE 执行审计过的跨用户强制撤销。
- OpenAPI、自助签发、默认/自定义期限、密钥只在本人创建响应返回一次、管理员权限边界和审计相关测试通过；重新生成 `frontend/src/api/generated/schema.d.ts` 与新接口一致。
