# 04 · 凭据设置

状态：已完成

范围：**中**（描述符旗标 + 读写加解密，不改插件登录协议）。本批 2 条。

主要文件：`src/meridian/core/settings_registry.py`、`src/meridian/domain/plugin_settings/service.py`、`src/meridian/domain/app_settings/redact.py`、`src/meridian/sync/credentials.py`、`src/meridian/api/v1/admin_plugins.py`、`frontend/src/components/admin/SettingRow.vue`（密码框已看 `secret`）。

不要顺手改：[05](05-job-schedule-from-settings.md)、插件自己的 OAuth/登录/续签、外部源凭证表结构、主系统设置加密（系统设置现在也不是这样存的）。

## 怎么做

**同文件链，不必拆。** 单个子代理连续做完。

1. （须串行）描述符 `secret=True`；写时加密、读时解密；GET `_setting_out` 仍把 value/default 打成 `null`。完成前不要发明新 REST 资源。
2. 子代理 `model`：**`kimi-k2.7-code`**。复用 `encrypt_secret` / `decrypt_secret`，用不同 HKDF info，不要复制一套 AES。

做完：测「描述符声明的键，即使名字不含 password，GET 也是 null」；测「库里不是明文」；测「插件进程内读设置能拿到明文」（job/handler 要用）。**不在本地跑测试。** 子代理不要 commit。

---

## 描述符能声明凭据；响应不回明文

- **目标：** 是否当凭据，不只能靠键名包含 `password` / `secret` / `token` / `credential` / `api_key` / `private_key`。描述符可 `secret=True`。`is_secret_setting_key` 当额外兜底（旧键名仍遮）。HTTP GET 的 `value`/`default` 为 `null`，界面继续走 `SettingRow` 的密码框。空 PATCH 不要把已存凭据清掉（保持现有 secret 写入惯例：不送或送空表示不改，除非显式 unset）。
- **位置：** `SettingDescriptor` 加 `secret: bool = False`。`PluginSettingEntry.secret` 现只在 `_entry()` 里用 `is_secret_setting_key(descriptor.key)`（`plugin_settings/service.py`）。`_setting_out`（`api/v1/admin_plugins.py`）已按 `entry.secret` 打 null。
- **思路：** 旗标 OR 键名启发式。不要新 `SettingType.CREDENTIAL`（str + secret 够了）。不要在 OpenAPI 示例里放真实密钥。

---

## 入库加密

- **目标：** 凭据在 `app_settings` / `user_plugin_settings` 的 JSONB 里不是明文。插件 handler 经 `PluginSettingsService`（或 Context 已有的读设置）拿到的是解密后的明文，才能登录/续签。扩展往这个键里写值即可，加解密是宿主的事。
- **位置：** `src/meridian/sync/credentials.py` 的 AES-GCM + HKDF（`APP_SECRET`）。给插件凭据换一组 HKDF salt/info（例如 `meridian.plugin-credentials.v1`），不要和外部源密文混用同一 info。`patch_admin` / `patch_user` 写 secret 键时加密；list/get 给 HTTP 的路径解密后再红acted；给内部调用的路径解密后返回明文。
- **思路：** JSONB 里存可识别的密文字符串（带版本前缀），以便旧明文行读到时当明文、下次写入再加密（ponytail：一次性兼容，不写迁移）。密文和明文都不要进日志。不要为凭据新建表。不要在前端做加密。
