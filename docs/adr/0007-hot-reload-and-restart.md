# 0007 · 热重载优先，少数键重启生效

- 状态：被 0008 补充
- 日期：2026-08-17

## 背景

[0004](0004-two-tier-settings.md) 按**消费时机**把配置切成两层：启动时
一次性消费的留 `.env`，每个请求 / 每个 job tick 可重读的进 `app_settings`。
判据没有错，但切完之后，连接池、日志、对外 URL、HTTPS、CSP、调度器时区
仍全部算「一次性消费」。结果是：

- 改 `BASE_URL` 或日志级别仍要 SSH 改 `.env` 再重启；
- Phase 9 管理界面落地后，这些旋钮还是没有应用内入口；
- 其中好几项其实**可以**在进程内重配（structlog、APScheduler、下一请求
  才读的 URL / CSP），把它们留在 env 是图省事，不是做不到。

使用者要的是：能在应用里改；剩下那几个真正换不了的，用一次优雅重启，
不必 SSH。能热重载的，不要假装必须重启。

## 决策

0004 的判据仍然成立，本条只补充：原先算一次性消费的键里，把**其实能
热重载的**迁进注册表；只有鸡生蛋的留 env；换连接池做不到热切，就诚实
标 `restart_required`。三层如下。

1. **Tier 0 / bootstrap env**
   `DATABASE_URL`、`APP_SECRET`、`MCP_SECRET`、`AUTO_MIGRATE`、
   `RESTART_STRATEGY`。读 `app_settings` 之前必须先有 DSN，这是鸡生蛋，
   不进库。`MCP_SECRET` 留空仍强制关闭 MCP（空密钥必须关路由，属启动期
   安全不变量）。`RESTART_STRATEGY` 取值 `exit` | `touch` | `disabled`，
   声明「需要重启的键被改了之后进程怎么退出」；默认 `exit`：优雅 SIGTERM，
   让 compose `restart: unless-stopped` 拉起来。

2. **Tier 1.5 注册表 + `restart_required`**
   `db.pool_size` / `db.max_overflow` / `db.echo`。引擎已经按启动时的池
   建好，飞行中换池是自欺。值进 `app_settings`，启动时记下指纹；当前
   进程与库不一致的键列为 `pending_restart`，出现在 `GET /ready`，日后
   也出现在 `meridian status`。重启 = 优雅 SIGTERM，**不**从应用里挂
   `docker.sock`。真正在应用里点「重启」做成 job 是 Stage 3
   （`system.restart`），本条只定诚实标注与退出策略。

3. **Tier 2 热重载**
   0004 的 28 项，再加上：
   - `logging.level` / `logging.format`（`on_change=reconfigure_logging`）；
   - `scheduler.enabled` / `scheduler.tzid`（`on_change=rebuild_scheduler`）；
   - `server.base_url` / `server.dav_base_url`；
   - `security.require_https`；
   - `widget.frame_ancestors`；
   - `mcp.enabled`。

进程旗标 `SCHEDULER_ENABLED` 可以留在 bootstrap `Settings`（或日后的
`BootSettings`）上，让某个 worker 拒绝跑 job；测试用这个。它不是产品
旋钮，也不进 `.env.example`。产品开关是注册表的 `scheduler.enabled`。

清单与默认值见 [09-settings.md](../09-settings.md)。

## 否决的方案

**A. DSN / 密钥进数据库**
0004 已经否决过。读 `app_settings` 之前必须先有连接串；密钥进库等于
把「打开库的钥匙」锁进库里。否决。

**B. 应用挂 `docker.sock` 自己重启容器**
能做到「不必 SSH」，但把宿主机编排权塞进业务进程，权限面过大。
重启交给 compose / systemd 对 SIGTERM 的既有策略即可。否决。

**C. Redis 做配置推送**
多 worker 热更新的常见做法。第一阶段明确不引入 Redis，第一版单 worker，
用不上。否决。

## 后果

**好的：**

- 多数旋钮可以 `meridian config set`（以后 `/admin`）改完即用，不必 SSH。
- 必须重启才诚实的键被标出来，探针能看见，不会改了池还以为已经换了。
- 0004 的「按消费时机切」没有被推翻，只是把切错的那几刀收回来。

**代价：**

- 描述符变多，注册表从 28 项扩到约 40 项。
- 启动路径变长：lifespan 先用 `NullPool`（或等价的一次性连接）读
  `app_settings`，再按 `db.*` 建真正的池。
- structlog 必须允许重配：`cache_logger_on_first_use` 设为 `False`，
  否则 `reconfigure_logging` 改不了已经缓存的 logger。
- 多 worker 时 `rebuild_scheduler` / `reconfigure_logging` 仍只作用于
  本进程；第一版单 worker，文档写明。
