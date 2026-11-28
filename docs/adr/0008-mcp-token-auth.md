# 0008 · MCP 用哈希 token 表鉴权，删除 MCP_SECRET

- 状态：已采纳
- 日期：2026-08-18

## 背景

[0007](0007-hot-reload-and-restart.md) 把 `MCP_SECRET` 放进 Tier 0
bootstrap env：空密钥强制关掉 MCP 路由，当作启动期安全不变量。产品文档
[`docs/00-product.md`](../00-product.md) 第四十节也列着同一个环境变量。

Phase 7 要把 `/mcp` 交给 Hermes 等 Agent。单一共享密钥对不上用法：

- 没法按客户端签发、单独吊销；泄露一次就要改 `.env` 再重启；
- `create_app()` 读不到注册表的活值，却又拿空密钥当「关路由」开关，
  和 `mcp.enabled` 的热重载打架；
- Agent 流量还要独立限流、结果条数上限、DNS rebinding 白名单，这些
  旋钮不属于 bootstrap。

本条**补充** 0007，不推翻它的三层切法。0007 正文冻结（Tier 0 清单里
仍写着 `MCP_SECRET`），状态改为「被 0008 补充」。`docs/00-product.md`
同样冻结、仍列 `MCP_SECRET`；偏差以本条为真相源，不改产品文档。

## 决策

1. **删除环境变量 `MCP_SECRET`。** MCP 不再有 bootstrap 密钥。Tier 0
   只剩 `DATABASE_URL`、`APP_SECRET`、`AUTO_MIGRATE`、`RESTART_STRATEGY`。
   空密钥不再是关闭开关。要关 MCP：把注册表 `mcp.enabled` 设为 false，
   或吊销全部 token。

2. **专用 `mcp_tokens` 表。** 明文只在签发时展示一次；库里只存
   argon2id 哈希，走既有 `meridian.core.passwords`。每用户可有多条，
   `revoked_at` 单独吊销，记录 `last_used_at`。本阶段 CLI：
   `meridian mcp-token issue|list|revoke`。管理界面留给 Phase 9。

   ```sql
   CREATE TABLE mcp_tokens (
       id            BIGSERIAL PRIMARY KEY,
       user_id       BIGINT      NOT NULL REFERENCES users(id),
       label         TEXT        NOT NULL,
       secret_hash   TEXT        NOT NULL,
       last_used_at  TIMESTAMPTZ,
       revoked_at    TIMESTAMPTZ,
       created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
   );
   ```

3. **明文格式** `mrd_<token_id_crockford_base32>_<secret>`。中间段是
   行 `id` 的 Crockford Base32。校验：前缀不对直接拒 → 解码 id →
   按主键取行 → argon2 核验 secret。已吊销或不存在与核验失败同一条
   失败路径。**不要**像 DAV 应用密码那样扫该用户全部未吊销行逐条
   `verify`（DAV 的 Basic 里没有凭据 id，才不得不扫）。进程内缓存
   TTL 60 秒，键为 `sha256(完整明文)`，不缓存明文。

4. **`mcp.enabled` 仍在注册表（默认 true）。** `create_app()` 看不到
   活的注册表值，因此 `/mcp` **始终挂载**。`mcp.enabled=false` 时由
   守卫返回与未注册路径相同的 404 体 `{"detail":"Not Found"}`，永不
   403。这样改 `mcp.enabled` 仍可热重载，也不用 403 暴露「这里有 MCP」。

5. **限流。** 新键 `mcp.rate_limit_per_minute`（默认 300）。复用
   `AuthRateLimiter`，不要另写滑动窗口。键为 `mcp|{ip}` 与
   `mcp-token|{token_id}`。

6. **结果条数上限。** `mcp.default_limit`（50）/ `mcp.max_limit`（200）。
   列表类工具缺省用 default，调用方传入的 `limit` 钳到 max，避免一次
   把整库拖进 Agent context。

7. **DNS rebinding。** SDK
   `MCPServer.streamable_http_app(host="127.0.0.1")` 会自动打开只允许
   localhost 的保护。新键 `mcp.allowed_hosts` / `mcp.allowed_origins`：
   空字符串 = 关掉 DNS-rebinding 检查，好让反代工作；非空 = 逗号分隔
   允许列表。

8. **不用 SDK 的 OAuth `AuthSettings`。** 它要求 `issuer_url` /
   `resource_server_url`，自托管单用户用不上。自定义 Bearer 包装，
   可选接 SDK `TokenVerifier`。

9. **写操作**仍由已有注册表键 `mcp.write_enabled` 门控（默认 true）。
   关则写工具失败，不拆路由。错误码见
   [0009](0009-mcp-tool-conventions.md) 的 `mcp_write_disabled`。

## 否决的方案

**A. 保留 `MCP_SECRET` 作总 Bearer**
实现最快，但无法按客户端吊销，泄露即全盘作废，还要 SSH 改 env。
使用者已否决。

**B. `MCP_SECRET` 只当启用开关，鉴权另走表**
两套开关（空密钥 + `mcp.enabled`）语义重叠；空密钥又把「关 MCP」
打回启动期，热重载失效。使用者选择只走表。否决。

**C. 进程启动时按当时的 `mcp.enabled` 决定是否挂载 `/mcp`**
`create_app()` 读不到活注册表；一旦没挂上，改 `mcp.enabled` 也要
重启才生效，违背 0007。否决。守卫返回与未注册路径同形的 404。

## 后果

**好的：**

- MCP 与 DAV 一样可签发多凭据、可单独吊销，查找是主键而不是扫表。
- `mcp.enabled` 继续热重载；关入口返回 404，不泄露能力面。
- 限流、条数上限、DNS rebinding、写开关都在注册表，不必再加 env。

**代价：**

- 0007 正文与冻结的 `docs/00-product.md` 仍写着 `MCP_SECRET`，以本条
  为准，那些正文不改。
- 多一张表、一套 CLI；argon2 校验走 `asyncio.to_thread`。
- 进程内 60s 缓存：吊销后最多一分钟仍能用，可接受。
- `/mcp` 始终在路由表里，禁用时靠守卫装成 404。

实现清单见 [phase-07-mcp.md](../archive/plans/phase-07-mcp.md)。
