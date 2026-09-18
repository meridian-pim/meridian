# 03 集成测试未跑（环境）

- 计划：`03-token-flags.md`
- 条目：签发/校验单测（默认 false；PATCH 后 verify 看到新值；DAV `request.state` 能取到 credential id）

## 不确定什么

本机 Docker 镜像拉取 `postgres:17-alpine` 反复失败（`tls: bad record MAC`），localhost:5432 无 Postgres。单元测试已跑过（admin schema / OpenAPI PATCH / settings 77 / overlay_tools 默认 true）。依赖库的集成与 DAV 用例已写进：

- `tests/integration/test_mcp_token_service.py`（`test_update_show_original_invalidates_verify_cache`）
- `tests/integration/test_admin_users.py`（签发默认 false、PATCH、创建 `show_original=true`）
- `tests/dav/test_auth.py`（`dav_credential_id` / `dav_show_original`）

## 已跳过什么

未在本环境执行上述集成/DAV 测试。实现本身已完成，计划文件标已完成。有库后应补跑。
