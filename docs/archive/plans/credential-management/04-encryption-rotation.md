# 04 · 加密凭据轮换

> 历史记录。本批已完成，当前操作见[管理设备凭据](../../../public/credentials.md)。

状态：已完成

范围：**中**（覆盖多种密文格式与存储位置，需保证失败零部分写入）。本批 1 条。

主要文件：`src/meridian/sync/credentials.py`、`src/meridian/cli.py`、`src/meridian/domain/plugin_settings/service.py`、`src/meridian/db/models/external.py`、`src/meridian/db/models/app_settings.py`、`src/meridian/db/models/user_plugin_setting.py`、`tests/unit/test_sync_credentials.py`、`tests/integration/test_external_rekey.py`、`tests/integration/test_plugin_settings.py`、`tests/integration/test_external_sources.py`。

不要顺手改：用户访问 Token 生命周期和自助管理分别见[01](01-access-lifecycle.md)至[03](03-account-security-ui.md)。登录密码哈希、会话签名、`APP_SECRET` 配置位置、外部源 UI、插件设置数据模型和插件信任边界不在本批重构。

## 怎么做

与批次 01–03 文件范围独立，可由主会话单独完成，也可与批次 01 同轮实施；执行前确认没有其他代理正在编辑 `credentials.py`、`cli.py` 或 plugin settings。保持外部源与插件凭据的 HKDF 域分离，不接生产库、不输出真实密钥或密文。数据库集成验证使用隔离 PostgreSQL。

做完验证：旧密钥正确时外部 CalDAV、ICS、插件全局和用户级密文均可重加密并由新密钥解密；错误旧密钥、损坏/未知密文、旧插件明文或任一存量无法转换时不得提交任何部分更新；成功后旧密钥无法解密新密文；命令可安全重跑，日志仅含类型、记录标识与汇总数。

---

## 覆盖全部可逆凭据的 APP_SECRET 轮换与脱敏

- **目标：** 统一使用现有加密实现管理外部 CalDAV 密码、ICS 完整订阅 URL、插件全局和用户级 Secret 的加密、脱敏与重加密。轮换前完整预检；全部成功才在同一数据库事务中提交。登录密码、Bearer Token、会话签名和服务器根密钥的存储机制不变。
- **位置：** `src/meridian/sync/credentials.py`、当前 `meridian external rekey --old-secret` 命令与 CLI 文档、`PluginSettingsService` 的存取/脱敏路径，以及已有 credentials、external rekey、plugin settings 单元和隔离数据库集成测试。
- **思路：** 复用 AES-GCM、HKDF 和已有用途域分离，不把外部源与插件 Secret 改为共用派生上下文。轮换扫描 `external_sources.encrypted_credentials`、`external_sources.encrypted_url`、带密文标记的插件全局与用户级设置，并按已注册 secret 描述符识别旧明文插件凭据；无法确定或解密的值一律预检失败而不写入。让所有外部/插件 API 始终返回脱敏值，不在日志、审计或错误中记录输入值。轮换命令保留现有操作兼容并明确说明需在切换部署端 `APP_SECRET` 前运行；先备份，再预检、事务内重加密、验证新密钥，最后切换密钥并重启。不得为此新增管理 UI、数据表或密钥托管系统。

## 验收记录

- `external rekey` 覆盖外部 CalDAV 凭据、ICS 完整订阅 URL、插件全局 Secret 和用户级 Secret；先收集全部替换值，全部通过旧密钥解密/描述符识别后才统一 flush，失败时零写入。
- 隔离 PostgreSQL 回归测试覆盖成功轮换、坏密文预检失败、ICS 和插件全局/用户级密文及旧明文；单元测试覆盖用途域和可逆性。
- `tests/unit/test_sync_credentials.py` 和 `tests/integration/test_external_rekey.py` 定向测试通过。旧明文插件 Secret 识别依赖对应插件已安装并能加载其 Secret 描述符。
