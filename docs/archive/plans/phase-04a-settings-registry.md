# Phase 4A · 配置注册表

功能性配置进数据库、运行时可改；`.env` 只留环境、密钥与进程级开关。
为 [Phase 4B](phase-04b-highlights.md) 的生成窗口、对账时刻，以及
[Phase 9](phase-09-admin-web-ui.md) 的管理界面备好后端。

## 目标

阶段结束时：

- 保留策略、展开窗口、限流、默认集合名称、定时任务时刻等**产品行为**
  存在 `app_settings` 里，改完不必重启进程即可被下一个请求 / 下一个 job tick 读到；
- `.env` / `Settings` 只剩部署不变量（DSN、密钥、日志、连接池、是否启动调度器）；
- 每个配置项有声明式描述符（类型、默认值、说明、变更后动作），模块自己登记；
- 写入后可以选择立即执行 `on_change`（重排 cron、重建投影、跑清理……）
  或留给每日任务自然收敛；
- `meridian config list / get / set` 可在管理界面落地前操作；
- [`docs/09-settings.md`](../../09-settings.md) 列出全部键，供 Phase 9 对照实现。

## 前置

Phase 0 完成（`Settings`、Alembic、领域服务约定）。不依赖 Phase 3/4B。

## 分层判据

按**消费时机**切，不按"听起来像不像产品配置"：

| 层 | 放哪里 | 判据 |
|---|---|---|
| Tier 1 | `.env` / `core/config.py` | 启动时一次性消费：建引擎、配日志、读密钥、决定本进程是否挂调度器。改了必须重启才有意义。 |
| Tier 2 | `app_settings` + 描述符默认值 | 每个请求或每个 job tick 都可以重新读。管理员会在 Web UI 里改。 |

因此：

- `scheduler_enabled` 留 env（多 worker 部署不变量）；
- `default_tzid` **拆开**：调度器时区留 env（`SCHEDULER_TZID`），
  新建用户的默认时区进注册表（`users.default_tzid`）；
- `mcp_enabled` / `mcp_secret` 留 env（空密钥必须关路由，属于启动期安全不变量）；
  `mcp_write_enabled` 进注册表（运行时写开关）；
- `widget_frame_ancestors`、`require_https` 留 env（安全头 / TLS 策略）。

未出现在 `app_settings` 里的键回落到描述符的 `default`。
升级新增配置项**不需要数据迁移**。

落地后的分层以 [ADR 0007](../../adr/0007-hot-reload-and-restart.md) 为准；上表与
「因此」列表保留 0004 原文。见下方 4A.10。

## 单用户，界面分区不是权限模型

第一版只服务一个使用者。`/app` 与 `/admin` 分开，是为了日常使用和运维页面不搅在一起，
**不是**为多租户预留两套配置。

因此本阶段：

- 产品旋钮（Highlights 窗口、展开窗口、对账时刻、保留天数、默认可视名……）
  全部进**一份**全局 `app_settings`，由这个使用者改（CLI 现在，`/admin` 以后）。
- **不要**做 `user_settings` 表、不要给描述符加 `user_id`、不要预先分类
  「这是实例配置 / 那是用户偏好」。多用户以后，今天放在管理区的某些项
  可能变成某个人的自定义，到那时候再拆；现在拆只会把 4A 做复杂。
- 已经在 `users` 行上的字段（`default_tzid`、`week_start`）保持原样，
  主题继续浏览器 `localStorage`。不要为了「看起来一致」把它们再搬进注册表。
- 注册表里的 `users.default_tzid` 只表示**新建用户时的缺省值**；
  当前这个使用者自己的时区仍读 `users.default_tzid` 列。

## 任务

### 4A.0 基线

- [x] 修 `tests/unit/test_props.py`：`NS_CARDDAV` 从 `meridian.dav.webdav.xml` 导入
      （`props` 未显式再导出，mypy strict 因此红）。`make check` 必须先全绿。

### 4A.1 表与模型

- [x] 迁移 `0010_app_settings`：

```sql
CREATE TABLE app_settings (
    key         TEXT        PRIMARY KEY,
    value       JSONB       NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by  BIGINT      REFERENCES users(id)
);
```

- [x] 只存**被显式改过**的键。删行 = 恢复默认。
- [x] ORM 模型 `db/models/app_settings.py`，从 `db/models/__init__.py` 导出。
- [x] [`03-data-model.md`](../../03-data-model.md) 总览增加第六组「运行时配置」，
      并写上这条表。保留策略表加一行：`app_settings` 永久保留（行数 = 被改过的键）。

### 4A.2 声明式注册表

- [x] `core/settings_registry.py`：

```text
SettingType     = bool | int | str | json
OnChange        = none | reschedule_jobs | reset_rate_limiter
                  | reindex_occurrences | run_cleanup | regenerate_highlights
SettingDescriptor(key, type, default, description, on_change=none, constraints=…)
```

- [x] `register(descriptor)`；重复 key 在导入时失败。
- [x] 每个**拥有配置的模块**放 `settings.py`，模块 import 时登记。
      中央注册表在应用启动时 import 这些模块（显式列表，禁止隐式扫盘）。
      这是模块化接缝：将来插件自带描述符即可。
- [x] `regenerate_highlights` 本阶段只登记动作名，处理函数由 4B 挂上；
      4B 未落地时 `set(..., apply=True)` 对该动作记一条 warning 日志并跳过。
- [x] 校验：类型、取值范围、跨键约束
      （`retention.tombstone_days >= retention.sync_journal_days`，
      从 `Settings` 的 model_validator 搬过来）。
- [x] 未知 key、只读/Tier 1 key、类型错误 → 领域异常，不写库。

### 4A.3 RuntimeSettings

热重载的障碍不是存储，是四处**长期持有** `Settings` 的地方：
`get_settings()` 的 `lru_cache`、`app.state.settings`、
APScheduler `_make_tick` 闭包、`AuthRateLimiter` 进程单例
（首次认证把数值抄走，之后改什么都没用）。

- [x] `domain/app_settings/service.py`：`get_snapshot(session) -> RuntimeSettings`
      - 进程内缓存 + `generation` 计数器
      - 写路径 bump generation，下次 get 重新读库
      - 未覆盖的键用描述符 default
- [x] HTTP 与 job tick **每次从访问器读**，禁止把 `RuntimeSettings` 存进
      `ResourceService` / `EventService` 的长期字段（构造时可注入，但 job
      必须在 `_tick` 内重新取）。
- [x] `_make_tick` 不再 close-over 整份 `Settings` 去读 Tier 2 字段；
      tick 内 `get_snapshot(session)`。
- [x] `get_limiter(settings)` 改为每次认证读 snapshot，或 `reset_limiter()`
      挂到 `on_change=reset_rate_limiter`。
      实现是 `get_limiter(runtime)` 在原单例上 `reconfigure`（不拆掉重建）；
      `--apply` 仍可 `reset_limiter()` 清锁定状态。
- [x] `session_scope` / DAV `get_session` 不必为配置单独加 hook；
      配置写入走 `AppSettingsService.set`，由调用方决定是否 `apply`。

### 4A.4 迁出 Settings（一次切干净）

从 `core/config.py` 与 `.env.example` **删除**下列字段，改为描述符。
调用点改为 `runtime.<key>`（点号路径或扁平 key，实现时统一一种，文档与代码一致）。

**从 Settings 搬走：**

| 原字段 | 建议 key | 默认 | on_change |
|---|---|---|---|
| `dav_max_resource_size` | `dav.max_resource_size` | 10485760 | none（下个请求生效；反代 10MB 仍须手工对齐） |
| `dav_debug_log` | `dav.debug_log` | false | none |
| `dav_debug_log_retention_days` | `dav.debug_log_retention_days` | 7 | none（表尚未建，Phase 9 才用） |
| `mcp_write_enabled` | `mcp.write_enabled` | true | none |
| （新用户默认时区） | `users.default_tzid` | `"UTC"` | none |
| `occurrence_past_window_days` | `occurrence.past_window_days` | 365 | reindex_occurrences |
| `occurrence_future_window_days` | `occurrence.future_window_days` | 730 | reindex_occurrences |
| `occurrence_max_per_resource` | `occurrence.max_per_resource` | 10000 | reindex_occurrences |
| `sync_journal_retention_days` | `retention.sync_journal_days` | 90 | run_cleanup |
| `tombstone_retention_days` | `retention.tombstone_days` | 90 | run_cleanup |
| `audit_log_retention_days` | `retention.audit_log_days` | 180 | run_cleanup |
| `version_retention_count` | `retention.version_count` | 0 | run_cleanup |
| `external_sync_default_interval` | `sync.default_interval_seconds` | 3600 | none（只影响**新**源；已有源看 `external_sources.sync_interval_seconds`） |
| `external_sync_max_failures` | `sync.max_failures` | 10 | none |
| `login_max_attempts` | `auth.login_max_attempts` | 10 | reset_rate_limiter |
| `login_lockout_seconds` | `auth.login_lockout_seconds` | 900 | reset_rate_limiter |
| `rate_limit_per_minute` | `auth.rate_limit_per_minute` | 600 | reset_rate_limiter |
| `session_max_age` | `auth.session_max_age` | 2592000 | none |

**从硬编码搬进注册表：**

| 现状 | 建议 key | 默认 | on_change |
|---|---|---|---|
| `scheduler.py` hour=3, minute=17 | `jobs.occurrence_window.hour` / `.minute` | 3 / 17 | reschedule_jobs |
| `scheduler.py` hour=4, minute=17 | `jobs.cleanup.hour` / `.minute` | 4 / 17 | reschedule_jobs |
| `DEFAULT_CALENDAR_SLUG` / name `"Calendar"` | `collections.default_calendar_slug` / `_name` | `calendar` / `Calendar` | none（只影响**新**用户） |
| `DEFAULT_CONTACTS_SLUG` / name `"Contacts"` | `collections.default_contacts_slug` / `_name` | `contacts` / `Contacts` | none |
| `props.py` `_DEFAULT_CALENDAR_COLOR` | `collections.default_calendar_color` | `#3178C6` | none（只影响 color 为 NULL 的展示） |
| `MIN_PHONE_SUFFIX_DIGITS = 8` | `contacts.phone_suffix_digits` | 8 | none |

实现把 cron 键拍成两段：`jobs.occurrence_window_hour` / `_minute`、
`jobs.cleanup_hour` / `_minute`（不是计划里的 `jobs.occurrence_window.hour`）。

**留在 env（Tier 1），`.env.example` 只保留这些：**

`DATABASE_URL`、`APP_SECRET`、`BASE_URL`、`DAV_BASE_URL`、
`MCP_ENABLED`、`MCP_SECRET`、`WIDGET_FRAME_ANCESTORS`、
`SCHEDULER_TZID`（从原 `DEFAULT_TZID` 的调度器职责拆出，默认 `UTC`）、
`SCHEDULER_ENABLED`、`REQUIRE_HTTPS`、`LOG_LEVEL`、`LOG_FORMAT`、
`AUTO_MIGRATE`、`DB_POOL_SIZE`、`DB_MAX_OVERFLOW`、`DB_ECHO`。
备份脚本的 `BACKUP_DIR` / `BACKUP_KEEP_DAYS` 继续只属于 `scripts/backup.sh`。

- [x] `DEFAULT_TZID` 从 Settings 删除；调度器用 `SCHEDULER_TZID`，
      新建用户用 `users.default_tzid`。所有 `or "UTC"` 的散落兜底改为读 snapshot。
- [x] `.env.example` 重写为只含 Tier 1，文首说明功能性配置在数据库、
      用 `meridian config` 查看。
- [x] [`06-conventions.md`](../../06-conventions.md) 第 5 节改为两层配置约定。
- [x] [`01-architecture.md`](../../01-architecture.md) 技术选型：配置 = env + 注册表。

### 4A.5 收掉重复真相源

这些字面量与 Settings/注册表默认值重复，改了注册表也不生效。必须删掉默认值、
改为调用方传入或读 snapshot：

- [x] `dav/webdav/props.py` `PropContext.max_resource_size = 10 * 1024 * 1024`
- [x] `dav/methods.py` `_DEFAULT_BODY_LIMIT = 10 * 1024 * 1024`
- [x] `formats/ical/recurrence.py` `max_instances: int = 10_000` 与 `_UNTIL_EXPAND_CAP`
      （调用方传入 `occurrence.max_per_resource`；纯函数层仍可保留「未传入时」的安全上限，
      但默认必须与描述符相同且在注释里指向注册表 key）
- [x] `UserService.create_user(tzid: str = "UTC")` 改为调用方传入 snapshot 值
- [x] `dav/caldav/report.py`、`domain/events/service.py`、`domain/tasks/service.py`
      改为用户 tzid → snapshot `users.default_tzid`
- [x] `formats/ical/parse.py`：计划写有 `or "UTC"`，实际只有形参默认值，没有散落兜底；保持形参，调用方传入用户 tzid / snapshot。

RFC 硬性常量**不要**进注册表：折行 75 字节、privilege 名、`DAV_ROOT`、ETag 长度、
argon2 参数、sync-token 前缀。

### 4A.6 变更动作

- [x] `AppSettingsService.set(session, key, value, *, actor_id, apply: bool)`
      - `apply=False`（默认）：只写库 + bump generation，动作留给对应每日任务
      - `apply=True`：写库后在**本进程**执行 `on_change`
- [x] `reschedule_jobs`：按 snapshot 里的 hour/minute `remove_job` + `add_job`。
      调度器时区仍是 env 的 `SCHEDULER_TZID`，改它必须重启。
- [x] `reset_rate_limiter`：清掉 `AuthRateLimiter` 单例。
- [x] `reindex_occurrences`：调用已有 `run_occurrence_window`。
      落地后改为入队到 4C 任务平台（`occurrence_window`），不再本进程内联执行。
- [x] `run_cleanup`：调用已有 `run_cleanup`。
      同样改为入队 `cleanup`，与 cron 共用一条执行路径。
- [x] 多 worker：advisory lock 已在 job 上；`reschedule_jobs` 只改**本进程**
      的 APScheduler。文档写明：多 worker 时改 cron 需重启或接受「下一轮
      misfire 后各进程各自重读」（第一版单 worker，不在本阶段做跨进程通知）。
- [x] 写 `audit_log`：`action=settings.set`，`detail` 含 key / 旧值 / 新值 / apply。
      密钥类不会进注册表，无需脱敏。

### 4A.7 CLI

- [x] `meridian config list`：全部描述符 + 当前值 + 是否被覆盖 + on_change
- [x] `meridian config get KEY`
- [x] `meridian config set KEY VALUE [--apply]`
- [x] `meridian config unset KEY`：删行，恢复默认
- [x] 帮助文本指向 `docs/09-settings.md`

### 4A.8 面向 Web UI 的清单

- [x] 新建 [`docs/09-settings.md`](../../09-settings.md)：每个 key 一行表格
      （key、类型、默认、on_change、说明、是否立即生效、改了会怎样）。
      Phase 9 对照此表做编辑页，不在本阶段做 HTTP。
- [x] [`docs/README.md`](../../README.md) 阅读顺序表加入该文档。
- [x] [Phase 9](phase-09-admin-web-ui.md) 9.1「关键配置只读展示」改为
      「注册表可编辑 + 保存时询问是否立即 `apply`」。

### 4A.9 测试

- [x] `tests/unit/test_settings_registry.py`：登记、重复 key、类型/范围校验、
      跨键约束、未知 key、默认回落、snapshot 合并。
- [x] `tests/integration/test_app_settings.py`：
      - 写库后同进程下一拍读到新值（不重启）
      - `unset` 回到 default
      - `apply=True` 触发 limiter reset / 调度器 hour 变更（可用假 clock + 检查 job 定义）
      - `apply=False` 不跑动作但 generation 已变
      - CLI `set` / `get` / `list` / `unset`
- [x] 原读取 `settings.occurrence_*` / `settings.dav_max_resource_size` 的测试改为 snapshot。
- [x] 现有 `make check` 全绿（迁移 0010 进测试库）。

### 4A.10 落地扩展（ADR 0007）

原计划把日志、连接池、对外 URL、HTTPS、CSP、调度器时区全部留 env。实现按
[ADR 0007](../../adr/0007-hot-reload-and-restart.md) 把能热重载的收回注册表：

- [x] **Tier 0**（仅 env）：`DATABASE_URL`、`APP_SECRET`、`MCP_SECRET`、
      `AUTO_MIGRATE`、`RESTART_STRATEGY`。进程旗标 `SCHEDULER_ENABLED` 可留在
      bootstrap `Settings` 上（测试用，不进 `.env.example`）。
- [x] **Tier 1.5** `restart_required`：`db.pool_size` / `db.max_overflow` / `db.echo`。
- [x] **热重载**：`logging.level` / `logging.format`，`scheduler.enabled` /
      `scheduler.tzid`，`server.base_url` / `server.dav_base_url`，
      `security.require_https`，`widget.frame_ancestors`，`mcp.enabled`。
- [x] `GET /ready` 返回 `pending_restart`（当前值与启动指纹不同的
      `restart_required` 键）。
- [x] [ADR 0007](../../adr/0007-hot-reload-and-restart.md) 已采纳。
- [x] 启动：先用 `NullPool` 短命引擎读快照，再按 `db.pool_*` 建真正的引擎。
- [x] `AuthRateLimiter.get_limiter(runtime)` 在原单例上 `reconfigure`，不拆掉重建。

## 交付物

```text
src/meridian/core/settings_registry.py
src/meridian/domain/app_settings/**
src/meridian/db/models/app_settings.py
src/meridian/db/migrations/0010_app_settings.py
src/meridian/{dav,domain,jobs,formats}/settings.py   各模块描述符
docs/09-settings.md
docs/adr/0004-two-tier-settings.md
tests/unit/test_settings_registry.py
tests/integration/test_app_settings.py
```

`.env.example`、`core/config.py`、`06-conventions.md` 第 5 节、`03-data-model.md`、
`jobs/scheduler.py`、`dav/auth.py` 为变更而非新增。

## 验收标准

1. `.env.example` 里不再出现 `OCCURRENCE_*`、`*_RETENTION_*`、`LOGIN_*`、
   `DAV_MAX_RESOURCE_SIZE` 等 Tier 2 变量；应用在只有 Tier 1 env 的情况下能启动。
2. `meridian config set occurrence.past_window_days 180` 后，下一个
   `occurrence_window` tick（或 `--apply`）使用 180，无需重启进程。
3. 从未 `set` 过的键，行为与搬迁前的代码默认值一致。
4. `tombstone_days < sync_journal_days` 被拒绝。
5. 改 `auth.login_max_attempts` 并 `--apply` 后，新阈值立即作用于下一次失败登录。
6. `make check` 全绿。

## 不做

- HTTP `/api/v1/admin/settings`（Phase 9）
- Highlights 的窗口/对账键（4B 登记描述符；本阶段只预留 `regenerate_highlights` 动作名）
- 跨进程配置推送、多 worker 热更新 cron
- 把 `BACKUP_DIR` 收进应用
- 按用户或按集合覆盖（`user_settings`、某个日历自己的展开窗口）
- 为多用户提前区分「实例配置 vs 用户偏好」