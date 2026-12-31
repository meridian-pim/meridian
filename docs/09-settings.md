# 09 · 运行时配置清单

- 日期：2026-08-18
- 描述符：各模块 `src/meridian/**/settings.py` 的 `DESCRIPTORS`；导入后汇总在 `REGISTRY`

本表供 [Phase 9 管理界面](archive/plans/phase-09-admin-web-ui.md) 对照实现，
也是 `meridian config list` 的人类可读版本。键名、类型、默认值、`on_change`、
`restart_required` 以描述符为准；本文与描述符不一致时改文档。

## 1. 三层配置

分层约定见 [ADR 0004](adr/0004-two-tier-settings.md) 与
[ADR 0007](adr/0007-hot-reload-and-restart.md)。按**消费时机**切，不按「像不像产品」。
0004 定了 env vs 注册表；0007 补充：原先一次性消费的键里，能热重载的进注册表，
只有鸡生蛋的留 env，换连接池的标 `restart_required`。

| 层 | 存放 | 谁改 | 何时生效 |
|---|---|---|---|
| Tier 0 | `.env` / bootstrap `Settings` | 部署时改 | 改完必须重启；读库之前就需要 |
| Tier 1.5 | `app_settings` + `restart_required` | 这个实例的使用者（`meridian config` 或 `/admin/settings`） | 写库后当前进程仍按启动指纹跑；等优雅重启 |
| Tier 2 | `app_settings` + 描述符默认值 | 同上 | 下一个 HTTP 请求 / 下一个 job tick；部分键要 `--apply` 才跑 `on_change` |

多账号下注册表仍全局一份，表上**没有** `user_id`，不为每个用户复制。
users 行上的时区、周起始日仍读那一行。日历重叠显示模式因明确要求随账号跨设备同步，
以 users.calendar_overlap_mode 类型化字段保存；不要因此另做通用 user_settings。
Highlights 另有专属的用户级窗口与模板配置，保存在 `users.highlight_settings`；
`highlights.past_window_years` / `highlights.future_window_years` 作为未覆盖用户的默认值。

`app_settings` 只存**被显式改过**的键。未出现的键回落到描述符的 `default`。
升级新增配置项不需要数据迁移。

进程旗标 `SCHEDULER_ENABLED` 可留在 bootstrap `Settings` 上，让某个 worker
拒绝跑 job（测试用）。它不是产品旋钮，也不进 `.env.example`；产品开关是
`scheduler.enabled`。

## 2. 键名

每个 key 恰好两段 `group.name`（中间一个点，两端都是 `[a-z][a-z0-9_]*`）。
计划文档里的 `jobs.occurrence_window.hour` 已拍成 `jobs.occurrence_window_hour`，
`jobs.cleanup.hour` 同理，避免三段键。`on_change=reschedule_jobs` 挂在
`*_hour` / `*_minute` 与间隔任务的 `*_interval_seconds`；`*_enabled` /
`*_max_attempts` 与 worker 旋钮都是 `none`。

插件键**不**进本注册表，因此也不占用两段形状：管理侧仍写 `app_settings`，
存储键是三节 `plugin.<id>.<name>`；用户侧走 `user_plugin_settings`。见第 8 节。

大小写不敏感；查找时会 lower-case，并把 `-` 换成 `_`。

## 3. 何时生效

描述符的 `takes_effect_immediately` 等价于 `on_change is none` 且
`restart_required` 为 false。`on_change` 不是 `none` 的键：写库后下一拍已经
读到新值；**`--apply` 才会立刻跑动作**，否则见下表。

`restart_required` 为 true 的键：值已经写进库，当前进程仍按启动指纹跑。
`GET /ready` 带 `pending_restart`（与指纹不一致的键列表；没有则为空列表），
`meridian status` 也会列出。重启走 `meridian restart`：入队 `system.restart`，
handler 先把本次 run 标成功并提交，再按 `RESTART_STRATEGY` 对本进程 SIGTERM
（或 `touch` / `disabled`）。compose `restart: unless-stopped` 拉起新进程才换引擎。
不挂 `docker.sock`。详见 [10-jobs.md](10-jobs.md) 与
[ADR 0007](adr/0007-hot-reload-and-restart.md)。

| `on_change` | 「立即生效？」列 | 不 `--apply` 时 |
|---|---|---|
| `none` | 是（若亦非 `restart_required`） | 没有额外动作，下一请求 / 下一 tick 即用新值 |
| `reindex_occurrences` | 否 | 等每日 `occurrence_window` 入队并由 worker 跑完 |
| `run_cleanup` | 否 | 等每日 `cleanup` 入队并由 worker 跑完 |
| `regenerate_highlights` | 否 | 等每日 `highlights` 入队并由 worker 跑完 |
| `reschedule_jobs` | 否 | 本进程 APScheduler 仍按旧时刻触发 |
| `reset_rate_limiter` | 否 | 新阈值下一请求会读到；已有失败计数与锁定要 `--apply` 才清 |
| `reconfigure_logging` | 否 | 本进程 structlog 仍按旧 level/format 输出 |
| `rebuild_scheduler` | 否 | 本进程 APScheduler 仍按旧 `tzid` / `enabled` 跑 |

`regenerate_highlights`：`--apply` 入队 `highlights`（`dedupe_key=on_change:highlights`）。

多 worker 时 `reschedule_jobs` / `rebuild_scheduler` / `reconfigure_logging`
只改**本进程**。第一版单 worker。调度器时区是注册表的 `scheduler.tzid`
（`rebuild_scheduler`），不再是 env。

## 4. CLI

```text
uv run meridian config list
uv run meridian config get KEY
uv run meridian config set KEY VALUE [--apply]
uv run meridian config unset KEY [--apply]
```

- `list`：全部描述符 + 当前值 + 是否被覆盖 + `on_change` + `restart_required`
- `get`：只打印当前有效值（覆盖或默认）
- `set`：写入一行。默认只写库；`--apply` 再在本进程执行 `on_change`
- `unset`：**删除该行**，恢复描述符默认值。也可带 `--apply`

未知 key、Tier 0 / bootstrap 键、类型或范围错误 → 领域异常，不写库。
跨键约束：`retention.tombstone_days` 必须 ≥ `retention.sync_journal_days`。

布尔接受 `true`/`false`、`1`/`0`、`yes`/`no`、`on`/`off`（大小写不敏感）。

管理员可在「系统配置」(`/admin/settings`) 批量保存设置或恢复默认。「系统状态」和「全站信息」均提供编辑入口。CLI 和网页共用实例配置，应用清理操作会把 `cleanup` 加入队列。回收站和错误日志默认显示用户时区最近七个自然日，可切换到全部或自定义日期。修改筛选只影响显示范围。

## 5. 注册表（78 项）

「说明」来自描述符 `description`；「改了会怎样」来自 `notes`，并补上生效方式。
范围约束写在说明里，供 Phase 9 做输入校验。

| key | type | default | on_change | restart_required | 立即生效? | 说明 | 改了会怎样 |
|---|---|---|---|---|---|---|---|
| `dav.max_resource_size` | int | `10485760` | none | false | 是 | 单个 DAV 资源的最大字节数（1024–268435456） | 下一请求的 PUT 即按新上限拒绝。反向代理的 body 上限仍须手工对齐 |
| `dav.debug_log` | bool | `false` | none | false | 是 | 是否记录 DAV 请求调试日志。开启后会记录完整请求与响应体，包括日程与联系人全文，仅在排查问题时打开。 | 下一请求即开关，无需重启。生产必须关 |
| `dav.debug_log_retention_days` | int | `7` | run_cleanup | false | 否 | DAV 调试日志保留天数（1–3650） | 下一拍读到新窗口。真正删行要 `--apply` 或等每日 cleanup |
| `dav.client_stats_retention_days` | int | `90` | run_cleanup | false | 否 | DAV 客户端访问聚合保留天数（1–3650） | 下一拍读到新窗口。真正删行要 `--apply` 或等每日 cleanup |
| `auth.login_max_attempts` | int | `10` | reset_rate_limiter | false | 否 | 登录失败多少次后锁定（1–1000） | 下一请求读到新阈值。`--apply` 会重置本进程限流器（清掉已有失败计数与锁定） |
| `auth.login_lockout_seconds` | int | `900` | reset_rate_limiter | false | 否 | 登录锁定持续秒数（1–86400） | 同上 |
| `auth.rate_limit_per_minute` | int | `600` | reset_rate_limiter | false | 否 | 每个会话每分钟请求上限（1–100000） | 同上 |
| `auth.session_max_age` | int | `2592000` | none | false | 是 | 会话最长有效秒数（60–31536000） | 新签发的会话用新寿命；已签发的仍按其原过期时间失效 |
| `mcp.write_enabled` | bool | `true` | none | false | 是 | 是否允许 MCP 工具写入 | 下一请求即开关。总开关是 `mcp.enabled` |
| `mcp.overlay_tools_enabled` | bool | `true` | none | false | 是 | 是否对覆盖后 MCP 令牌暴露 `overlay_*` 工具 | 下一请求即开关。关则 `tools/list` 不含这些工具。写入仍受 `mcp.write_enabled` 约束 |
| `users.default_tzid` | str | `UTC` | none | false | 是 | 新建用户的默认 IANA 时区 | 只是**新建用户**的缺省值；当前使用者自己的时区仍读 `users.default_tzid` 列 |
| `occurrence.past_window_days` | int | `365` | reindex_occurrences | false | 否 | 展开过去多少天的 occurrence（0–36500） | 下一拍读到新窗口。已有资源的投影要 `--apply` 才立刻重建，否则等每日 occurrence 窗口任务 |
| `occurrence.future_window_days` | int | `730` | reindex_occurrences | false | 否 | 展开未来多少天的 occurrence（1–36500） | 同上 |
| `occurrence.max_per_resource` | int | `10000` | reindex_occurrences | false | 否 | 单个资源最多展开多少条 occurrence（1–1000000） | 同上 |
| `highlights.past_window_years` | int | `1` | regenerate_highlights | false | 否 | 用户未覆盖时，生成过去多少年（0–50） | `--apply` 立即入队全量对账，否则下一轮每日对账 |
| `highlights.future_window_years` | int | `5` | regenerate_highlights | false | 否 | 用户未覆盖时，生成未来多少年（0–50） | 同上 |
| `retention.sync_journal_days` | int | `90` | run_cleanup | false | 否 | 同步日志保留天数（1–36500） | 下一拍读到新窗口。真正删行要 `--apply` 或等每日 cleanup |
| `retention.tombstone_days` | int | `90` | run_cleanup | false | 否 | 墓碑记录保留天数（1–36500） | 同上。必须 ≥ `sync_journal_days`，否则会出现「客户端还在问、日志已经没了」的空档 |
| `retention.audit_log_days` | int | `180` | run_cleanup | false | 否 | 审计日志保留天数（1–36500） | 同上 |
| `retention.error_log_days` | int | `90` | run_cleanup | false | 否 | 进程错误日志保留天数（1–36500） | 同上。见 [ADR 0016](adr/0016-error-log-store.md) |
| `retention.version_count` | int | `0` | run_cleanup | false | 否 | 每个资源保留的历史版本数（0–1000000） | `0` = 不限。改后需跑清理才会真正删行 |
| `sync.default_interval_seconds` | int | `3600` | none | false | 是 | 新建外部源的默认同步间隔（秒）（60–604800） | 只影响**新**建外部源；已有源看 `external_sources.sync_interval_seconds` |
| `sync.max_failures` | int | `10` | none | false | 是 | 外部源连续失败多少次后停止同步（1–1000） | 已停的源不会因改此项自动恢复 |
| `sync.request_timeout_seconds` | int | `30` | none | false | 是 | 远端 CalDAV 请求超时（秒）（1–300） | 下一轮同步即用 |
| `sync.multiget_batch_size` | int | `50` | none | false | 是 | calendar-multiget 每批 href 数（1–500） | 下一轮同步即用 |
| `sync.max_resources_per_run` | int | `500` | none | false | 是 | 单轮同步最多处理的资源数（1–100000） | 超限则本轮 `more_pending`，立即再入队；不推进 sync-token |
| `sync.max_bytes_per_run` | int | `10485760` | none | false | 是 | 单轮同步最多拉取的字节数（1024–1073741824） | 同上 |
| `sync.backoff_max_seconds` | int | `86400` | none | false | 是 | 连续失败后同步间隔上限（秒）（60–604800） | `min(interval * 2**failures, 本键)`；已停的源不会因改此项自动恢复 |
| `sync.startup_stagger_seconds` | int | `300` | none | false | 是 | 启动后错开首次入队的最大秒数（0–3600） | 从未同步过的源按 `source_id % 本键` 推迟；0 表示不错开 |
| `sync.run_history_retention_days` | int | `90` | run_cleanup | false | 否 | 外部同步运行历史保留天数（1–3650） | 下一拍读到新窗口。真正删行要 `--apply` 或等每日 cleanup |
| `jobs.occurrence_window_enabled` | bool | `true` | none | false | 是 | occurrence_window 是否启用定时入队 | 下一拍 cron 即按新值决定是否入队；不必 `--apply`。已在队列里的项不受影响 |
| `jobs.occurrence_window_hour` | int | `3` | reschedule_jobs | false | 否 | occurrence 窗口滚动任务的小时（0–23，调度器时区） | 快照下一拍已是新时刻；本进程 cron 要 `--apply` 才重排，否则仍按旧时刻触发。时刻按 `scheduler.tzid` 解释（改时区走该键的 `rebuild_scheduler`）。多 worker 时 reschedule 只作用于本进程 |
| `jobs.occurrence_window_minute` | int | `17` | reschedule_jobs | false | 否 | occurrence 窗口滚动任务的分钟（0–59，调度器时区） | 同上 |
| `jobs.occurrence_window_max_attempts` | int | `3` | none | false | 是 | occurrence_window 的最大尝试次数（1–20） | 下一趟入队用新上限；已在队列里的项仍用入队时写进 `job_queue.max_attempts` 的值 |
| `jobs.cleanup_enabled` | bool | `true` | none | false | 是 | cleanup 是否启用定时入队 | 下一拍 cron 即按新值决定是否入队；不必 `--apply`。已在队列里的项不受影响 |
| `jobs.cleanup_hour` | int | `4` | reschedule_jobs | false | 否 | 清理任务的小时（0–23，调度器时区） | 同 `jobs.occurrence_window_hour` |
| `jobs.cleanup_minute` | int | `17` | reschedule_jobs | false | 否 | 清理任务的分钟（0–59，调度器时区） | 同上 |
| `jobs.cleanup_max_attempts` | int | `3` | none | false | 是 | cleanup 的最大尝试次数（1–20） | 下一趟入队用新上限；已在队列里的项仍用入队时写进 `job_queue.max_attempts` 的值 |
| `jobs.highlights_enabled` | bool | `true` | none | false | 是 | highlights 是否启用定时入队 | 下一拍 cron 即按新值决定是否入队；不必 `--apply`。已在队列里的项不受影响 |
| `jobs.highlights_hour` | int | `2` | reschedule_jobs | false | 否 | Highlights 对账任务的小时（0–23，调度器时区） | 同 `jobs.occurrence_window_hour` |
| `jobs.highlights_minute` | int | `17` | reschedule_jobs | false | 否 | Highlights 对账任务的分钟（0–59，调度器时区） | 同上 |
| `jobs.highlights_max_attempts` | int | `3` | none | false | 是 | highlights 的最大尝试次数（1–20） | 下一趟入队用新上限；已在队列里的项仍用入队时写进 `job_queue.max_attempts` 的值 |
| `jobs.external_sync_dispatch_enabled` | bool | `true` | none | false | 是 | external_sync.dispatch 是否启用间隔入队 | 下一拍 interval tick 即按新值决定是否入队；不必 `--apply` |
| `jobs.external_sync_dispatch_interval_seconds` | int | `60` | reschedule_jobs | false | 否 | external_sync.dispatch 的入队间隔（秒）（1–86400） | `--apply` 才重排本进程 APScheduler；多 worker 时只改本进程 |
| `jobs.external_sync_dispatch_max_attempts` | int | `3` | none | false | 是 | external_sync.dispatch 的最大尝试次数（1–20） | 下一趟入队用新上限；已在队列里的项仍用入队时写进 `job_queue.max_attempts` 的值 |
| `jobs.worker_poll_seconds` | int | `2` | none | false | 是 | worker 领取循环的轮询间隔（秒）（1–60） | 下一拍 poll 即按新值休眠；不必 `--apply` |
| `jobs.worker_concurrency` | int | `4` | none | false | 是 | 本进程同时执行的任务数上限（1–4），并限制单个任务类型可配置的最大并发数 | 下一拍 poll 即按新值领取；旧配置若大于 4 会被视为无效并使用默认值 4 |
| `jobs.default_timeout_seconds` | int | `3600` | none | false | 是 | 未声明超时的非并行任务的默认超时（秒）（1–604800）；并行任务未声明超时时不设超时 | 下一轮执行按新值生效；超时通过 asyncio 协作式取消，不能强杀不响应取消的代码 |
| `jobs.heartbeat_stale_seconds` | int | `60` | none | false | 是 | 超过此时长未心跳的 running 视为僵尸（5–3600） | 启动 reaper 与心跳间隔都读此键；下一拍即生效 |
| `jobs.shutdown_grace_seconds` | int | `30` | none | false | 是 | 停机时等待在飞任务结束的宽限（秒）（1–600） | 下次 `stop()` 读快照；不必 `--apply` |
| `jobs.reaper_interval_seconds` | int | `30` | none | false | 是 | 周期回收他进程僵尸 run 的间隔（秒）（1–3600） | 下一拍 reaper 即按新值休眠；启动时也会 reap。不必 `--apply` |
| `jobs.lock_retry_seconds` | int | `5` | none | false | 是 | 执行期 `concurrency_key` 资源锁冲突后回到 `pending` 的延迟（秒）（1–600） | 资源锁未抢到则 run 记 skipped、attempts 不消耗；全局互斥或同类并发上限冲突使用 `waiting` |
| `collections.default_calendar_slug` | str | `calendar` | none | false | 是 | 新用户默认日历集合的 URL slug | slug/name 只影响**新**用户 |
| `collections.default_calendar_name` | str | `Calendar` | none | false | 是 | 新用户默认日历集合的显示名 | 同上 |
| `collections.default_contacts_slug` | str | `contacts` | none | false | 是 | 新用户默认联系人集合的 URL slug | 同上 |
| `collections.default_contacts_name` | str | `Contacts` | none | false | 是 | 新用户默认联系人集合的显示名 | 同上 |
| `collections.default_highlights_slug` | str | `highlights` | none | false | 是 | 新用户 Highlights URL slug | 只影响**新**用户；存量由每日对账 / `meridian reindex --highlights` 补建 |
| `collections.default_highlights_name` | str | `Highlights` | none | false | 是 | 新用户 Highlights 集合的显示名 | 同上 |
| `collections.default_calendar_color` | str | `#3178C6` | none | false | 是 | 日历集合缺省颜色（`#RRGGBB`） | 只影响 `color` 为 NULL 的展示 |
| `contacts.phone_suffix_digits` | int | `8` | none | false | 是 | 电话号码后缀匹配使用的位数（4–20） | 新写入按新位数切；已有索引不会因改此项自动重建 |
| `db.pool_size` | int | `5` | none | true | 否 | SQLAlchemy 连接池大小（1–100） | 写库后当前进程仍用启动时的池。`GET /ready` 的 `pending_restart` 会列出本键；优雅重启后新进程才按新值建引擎。飞行中换池做不到 |
| `db.max_overflow` | int | `5` | none | true | 否 | 连接池最大溢出连接数（0–100） | 同上 |
| `db.echo` | bool | `false` | none | true | 否 | 是否把 SQL 打到日志 | 同上。生产必须关 |
| `logging.level` | str | `INFO` | reconfigure_logging | false | 否 | 日志级别（`DEBUG` / `INFO` / `WARNING` / `ERROR`） | 下一拍读到新值。本进程 structlog 要 `--apply` 才重配，否则仍按旧级别输出。连库之前的启动期日志仍看可选的 `LOG_LEVEL`（bootstrap，不是本键） |
| `logging.format` | str | `json` | reconfigure_logging | false | 否 | 日志格式（`json` / `console`） | 同上。开发用 `console` 更易读 |
| `logging.error_log_level` | str | `ERROR` | reconfigure_logging | false | 否 | 写入 `error_log` 表的最低等级（`DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL`） | 同上。只影响入库阈值，不影响 stdout。默认只收 ERROR 及以上。见 [ADR 0016](adr/0016-error-log-store.md) |
| `scheduler.enabled` | bool | `true` | rebuild_scheduler | false | 否 | 是否在本进程启动 APScheduler | `--apply` 才按新值重建调度器。进程旗标 `SCHEDULER_ENABLED`（bootstrap，不进 `.env.example`）仍可让某个 worker 拒绝跑 job，测试用；它不是产品旋钮。多 worker 时只应有一个进程真正跑任务 |
| `scheduler.tzid` | str | `UTC` | rebuild_scheduler | false | 否 | APScheduler 的 IANA 时区 | `--apply` 才重建调度器；`jobs.*` 的时刻按此时区解释。不再是 env |
| `server.base_url` | str | `http://localhost:8000` | none | false | 是 | 对外访问地址（含协议，不带末尾斜杠） | 下一请求的 DAV 发现绝对 URL、会话 cookie domain 即按新值。已签发的 cookie 不会自动改 domain |
| `server.dav_base_url` | str | `""` | none | false | 是 | DAV 对外基址 | 空则与 `server.base_url` 相同。仅当 DAV 走独立域名或反代前缀时才需要单独设置。下一请求即用 |
| `security.require_https` | bool | `false` | none | false | 是 | 是否要求 HTTPS | 下一请求即开关（进程内缓存最多 5 秒）：cookie 加 Secure，且拒绝明文回退。是否 HTTPS 看 ASGI 的 scheme，不直接信客户端的 `X-Forwarded-Proto`；uvicorn 只对 `FORWARDED_ALLOW_IPS` 内的来源改写转发头。生产必须为 true。compose 把 8000 只绑本机，由宿主反代终止 TLS |
| `widget.frame_ancestors` | str | `'self'` | none | false | 是 | `/widget` 允许被哪些来源 iframe 嵌入（CSP `frame-ancestors`） | 下一请求的 CSP 即按新值 |
| `widget.session_max_age` | int | `15552000` | none | false | 是 | `meridian_widget` cookie 最长有效秒数（60–31536000） | 新签发的 widget cookie 用新寿命；已签发的仍按其原过期时间失效。默认 180 天。只读看板会话，不是可写的 `meridian_session` |
| `widget.rate_limit_per_minute` | int | `300` | reset_rate_limiter | false | 否 | 每个 widget token / IP 每分钟请求上限（1–100000） | 下一请求读到新阈值。`--apply` 会重置本进程限流器（与 `mcp.rate_limit_per_minute` 相同） |
| `mcp.enabled` | bool | `true` | none | false | 是 | 是否启用 MCP | 下一请求即开关（关则 `/mcp` 返回 404，而非 403）。鉴权走 `mcp_tokens`，见 [ADR 0008](adr/0008-mcp-token-auth.md) |
| `mcp.default_limit` | int | `50` | none | false | 是 | MCP 工具默认返回条数（1–1000） | 未传 `limit` 时使用。必须 ≤ `mcp.max_limit` |
| `mcp.max_limit` | int | `200` | none | false | 是 | MCP 工具单次返回条数上限（1–1000） | 超过则钳制到本值。必须 ≥ `mcp.default_limit` |
| `mcp.rate_limit_per_minute` | int | `300` | reset_rate_limiter | false | 否 | 每个 MCP token / IP 每分钟请求上限（1–100000） | 下一请求读到新阈值。`--apply` 会重置本进程限流器 |
| `mcp.allowed_hosts` | str | `""` | none | false | 是 | MCP Streamable HTTP 允许的 Host 头（逗号分隔） | 空则关闭 DNS rebinding 校验（反代场景）。下一请求即用 |
| `mcp.allowed_origins` | str | `""` | none | false | 是 | MCP Streamable HTTP 允许的 Origin 头（逗号分隔） | 空则关闭 Origin 校验。下一请求即用 |

任务平台说明见 [10-jobs.md](10-jobs.md)。

### 用户级 Highlights 设置

每位用户可在「设置 → 重要日期」单独配置 Highlights 生成过去 / 未来 0–50 年的窗口，
并分别编辑生日、纪念日和自定义日期的标题与详情模板。用户未保存过设置时，年份窗口
采用上方 `highlights.*` 默认值。保存后会立即排入该用户的完整日历对账任务。

模板使用受限的 Jinja 语法，支持条件语句和安全过滤器；可用变量由
`HIGHLIGHT_TEMPLATE_VARIABLES` 提供。默认标题为「姓名 日期名称 [周年数]」，未知或为零的周年数会省略。

## 6. 不进注册表的常量

RFC / 协议硬性常量**不要**做成可配项：iCalendar / vCard 折行 75 字节（`FOLD_OCTETS`）、
DAV 路径根 `DAV_ROOT` / `COMPAT_ROOT`、WebDAV privilege 名、ETag 截断长度、
argon2id 参数、sync-token 前缀。改这些等于改协议行为，不是产品旋钮。

## 7. Tier 0（`.env`）

下列变量留在 `.env.example`，经 bootstrap `Settings` 加载，改完重启。完整注释见该文件。

`DATABASE_URL`、`APP_SECRET`、`AUTO_MIGRATE`、`RESTART_STRATEGY`
（`exit` | `touch` | `disabled`，默认 `exit`）。

第三方插件启动配置由环境变量提供。`MERIDIAN_PLUGINS_DIR` 指定加载目录。`MERIDIAN_PLUGINS_FAILURE_MODE` 默认为 `strict`，设为 `skip` 可跳过单个外部包的加载失败。`MERIDIAN_PLUGINS_SAFE_MODE=true` 会在启动时跳过整个外部目录。修改这些变量或插件代码后需要重启进程。见[插件启动与恢复](deployment-operations.md#插件启动与恢复)。

可选 `DEV_WATERMARK`（默认 `false`）：开了以后 `/version` 带 `dev_watermark`
以及 Python / 主机名，Web UI 所有页面右下角显示开发水印。生产不要开。

可选的 `LOG_LEVEL` / `LOG_FORMAT` 只覆盖**连上数据库之前**的启动期日志，
不是产品旋钮；运行时用 `meridian config set logging.level` /
`logging.format`。不要把它们写进 `.env.example` 的必填清单。

`APP_SECRET` 缺失或短于 32 个字符时应用拒绝启动，不提供默认值。
MCP 鉴权走 `mcp_tokens` 表与 `meridian mcp-token`，不再使用环境变量密钥
（[ADR 0008](adr/0008-mcp-token-auth.md)）。

进程旗标 `SCHEDULER_ENABLED` 可以出现在测试环境里，不进 `.env.example`，
也不是 `meridian config` 能改的键。

备份脚本的 `BACKUP_DIR` / `BACKUP_KEEP_DAYS` 只属于 `scripts/backup.sh`，
不是应用 `Settings`，也不进注册表。

## 8. 插件设置（不进主注册表）

第 5 节 78 项表是一等 `REGISTRY` / `RuntimeSettings`。插件描述符只挂在
`PluginContext` 上，**不要** `register()` 进主注册表，也**不要**算进 78。

| 通道 | 存哪 | 键 | 谁改 |
|---|---|---|---|
| 管理侧 | 已有 `app_settings` 表 | `plugin.<id>.<name>`（宿主另有 `plugin.<id>.enabled`） | `/admin/plugins` |
| 用户侧 | `user_plugin_settings`（`user_id` + `plugin_id` + `key`） | 单节 `name`，匹配 `^[a-z][a-z0-9_]*$` | `/app/settings/plugins` |

`enabled` 是宿主字段，插件不要登记同名管理侧键。配置值热重载；换插件**代码**必须重启（`MERIDIAN_PLUGINS_DIR` 与一等 `src/meridian/plugins/<id>/` 都一样）。

内置 example：管理侧 `verbose`（bool）+ `label`（str），用户侧 `show_badge`（bool）。见 [ADR 0013](adr/0013-plugin-runtime.md)。
