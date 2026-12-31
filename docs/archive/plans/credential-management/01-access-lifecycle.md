# 01 · 生命周期与数据兼容

> 历史记录。本批已完成，当前操作见[管理设备凭据](../../../public/credentials.md)。

状态：已完成

范围：**中**（跨四类凭据的到期、撤销和账号状态须在事务及鉴权边界一致）。本批 1 条。

主要文件：`src/meridian/db/models/user.py`、`src/meridian/db/models/mcp_token.py`、`src/meridian/db/models/widget_token.py`、`src/meridian/db/models/plugin_api_token.py`、`src/meridian/domain/users/service.py`、`src/meridian/domain/mcp_tokens/service.py`、`src/meridian/domain/widget_tokens/service.py`、`src/meridian/domain/plugin_api_tokens/service.py`、`src/meridian/db/migrations/versions/`。

不要顺手改：用户路由与授权见[02](02-credential-api.md)；账户页面见[03](03-account-security-ui.md)；APP_SECRET 轮换见[04](04-encryption-rotation.md)。登录密码哈希、REST 会话实现、`show_original` 语义、CIDR 校验、Plugin API scopes 和 DAV Basic 格式不在本批重做范围。

## 怎么做

主会话一次完成数据迁移、共享访问凭据元数据/生命周期协调和四类领域服务接入。DAV/MCP/Widget/Plugin API 保持各自表与协议校验；可共享的只限通用元数据及到期、撤销、用户状态判断。不要引入多态凭据表或新服务基础设施。修改迁移后在隔离 PostgreSQL 验证升级、既有行兼容和回滚；不连接生产数据库。

做完验证：覆盖 DAV 创建默认永久有效、MCP/Widget/Plugin API 创建默认 90 天、各类型显式期限和永久有效；过期后拒绝认证；单项撤销和账号停用后跨请求/跨进程拒绝；停用事务失败不留下部分吊销；旧 token 字符串与现存 Plugin API 到期行为不变。

## 验收记录

- 新迁移 `0040` 只为旧 DAV、MCP 和 Widget 表增加可空期限字段；隔离 PostgreSQL 升级/降级/再升级验证保留全部凭据摘要，回迁后的新期限均为 NULL。
- 领域层验证覆盖 DAV 默认永久、其余三类默认 90 天、自定义期限、永久期限、过期拒绝、账号停用后四类凭据吊销和重新启用不复活。
- 单独回归测试在账号停用和四类凭据撤销后回滚事务，确认用户状态及全部撤销时间均未部分持久化。
- 任务专用 PostgreSQL 定向测试在 `tests/integration/test_access_credential_lifecycle.py`、`test_mcp_token_service.py`、`test_widget_token_service.py` 与 `test_api_widget.py` 通过。

---

## 统一访问凭据生命周期与旧记录兼容

- **目标：** 统一四类访问凭据的所有者、标签、创建/最近使用、有效期与撤销状态。新签发 DAV 应用密码默认永久有效，MCP、Widget、Plugin API Token 默认 90 天；用户可为四类指定其他期限或永久有效。既有 DAV/MCP/Widget 凭据不被强制设期，既有 Plugin API `expires_at` 保持不变。过期、撤销、用户停用与软删除在所有认证入口按同一语义检查。重新启用账号不恢复先前凭据。
- **位置：** `src/meridian/db/models/{user,mcp_token,widget_token,plugin_api_token}.py`、`src/meridian/db/migrations/versions/`、四类凭据领域服务、`tests/unit/` 与 `tests/integration/` 中的凭据和用户生命周期测试。
- **思路：** 为 DAV/MCP/Widget 增加可空 `expires_at`，NULL 仅代表原有无期限凭据或用户明确选择永久有效；不得变更现存 Token 格式或摘要。为四种凭据定义共同的元数据/生命周期契约，由薄协调层委托现有领域服务，保留 DAV 的 Basic/Argon2id、MCP 的工具边界、Widget 的只读/CIDR、Plugin API 的 SHA-256/scope。数据库状态检查必须跨实例及时反映，缓存不得跳过到期、撤销和账号有效状态；不新建 Redis 或泛型存储。停用和软删除时同事务撤销全部四类凭据；撤销后重启或重新启用不能使它们恢复。
