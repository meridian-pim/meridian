# 05 · 账号同步的日历显示模式契约

状态：已完成

范围：**中**（给现有用户资料 API 增加一个类型化字段和迁移，供前端后续消费）。本批 2 条。

主要文件：src/meridian/db/models/user.py、users migration、src/meridian/domain/users/service.py、src/meridian/api/schemas/auth.py、src/meridian/api/v1/auth.py、frontend/src/api/generated/schema.d.ts、docs/03-data-model.md、docs/04-url-namespace.md、docs/09-settings.md。

不要顺手改：全局设置注册表、user_plugin_settings、管理侧用户编辑表单、其它账号资料字段或日历查询接口；不创建通用 user_settings 表。

## 怎么做

**主会话按依赖串行完成；本批不要并行。** 先增加 users 的类型化字段及默认值迁移，再贯通用户服务、GET /api/v1/auth/me 和 PATCH /api/v1/me，最后生成并核对前端 API 类型与文档。此批完成前不要开始 06。

1. 为模式值定义稳定的契约：overlay、separate、readable；数据库缺省与现有行为一致，设为 overlay。
2. 更新 User、UserService、UserOut、MeUpdateIn、user_out 与 patch_me 的字段读写；沿用当前 profile.updated 审计行为。
3. 更新 docs/03-data-model.md、docs/04-url-namespace.md、docs/09-settings.md 和生成的前端 schema；明确这是用户明确要求的单个类型化偏好例外，不推广为通用 user_settings。

做完跑：tests/unit/test_auth_schemas.py、tests/integration/test_api_auth.py；核对旧用户迁移后默认 overlay，GET /auth/me 返回值及 PATCH /me 写入后返回新值。子代理不要 commit。

---

## 用户资料持久化日历显示模式

- **目标：** 模式随当前账号跨设备同步。新用户和已有用户默认 overlay；只允许 overlay、separate、readable 三个值，非法值由请求校验拒绝。
- **位置：** User 与 Alembic migration；UserService.update_profile；auth.UserOut / MeUpdateIn、auth.user_out / patch_me；前端生成 schema；docs/03-data-model.md、docs/04-url-namespace.md、docs/09-settings.md。
- **思路：** 复用现有 users 行和 /auth/me、/me typed profile contract；通过新的类型化列保存该明确需求，不用 localStorage、app_settings、user_plugin_settings 或新建 user_settings 表。响应字段为增量兼容；旧记录由数据库缺省值迁移到 overlay。

## 用户资料更新的兼容性与审计

- **目标：** 更新日历显示模式时与现有 profile 字段一样做字段级 PATCH，并在成功响应中回传完整 AuthSessionOut；审计详情包含更新字段名，不包含日历或事件正文。
- **位置：** src/meridian/api/v1/auth.py 的 patch_me / user_out、src/meridian/domain/users/service.py 的 update_profile、tests/integration/test_api_auth.py。
- **思路：** 沿用现有 UNSET 与 exclude_unset 语义，不改变现有字段的更新规则、认证路径或 API 路由。新增响应属性不移除既有字段；不扩展管理员用户写入流程。
