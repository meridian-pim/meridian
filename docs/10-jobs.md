# 10 · 后台任务

- 日期：2026-08-18
- 描述符：各任务在 `src/meridian/jobs/tasks/*.py` 里 `register(JobDescriptor(...))`；
  汇总在 `JOBS`（`core/job_registry.py`）。注册表模块禁止 import domain / db / 具体任务。

定时、手动、配置 `--apply`、提交后钩子走**同一条执行路径**。
队列就是 PostgreSQL 表，不另起 Redis / Celery。决策见
[ADR 0006](adr/0006-jobs-platform.md)；重启策略见
[ADR 0007](adr/0007-hot-reload-and-restart.md)。旋钮清单见
[09-settings.md](09-settings.md)。

HTTP `/api/v1/admin/jobs` 与 `/admin/jobs` 供管理页使用；详情见 §11。
运维亦可 `meridian jobs`。
现在运维走 CLI。

## 1. 一条执行路径

```text
cron tick / meridian jobs run / config set --apply / queue_after_commit
        │
        ▼ 只入队
   job_queue（pending / waiting）
        │
        ▼  worker：FOR UPDATE SKIP LOCKED 领取
   job_runs（running → succeeded / failed / …）
```

APScheduler 的 cron tick **只负责入队**，不再直接跑 `occurrence_window` /
`cleanup` / `highlights`。真正执行统一由进程内 worker 领取。失败按描述符 `backoff_seconds`
把同一队列项改回 `pending` 并推迟 `run_after`；超过 `max_attempts` 变 `failed`。

## 2. 进程内 worker

第一版单容器、**单个 uvicorn worker**，调度器与执行循环都在同一进程。
`job_queue` 的设计不阻碍以后拆成独立 `meridian worker`，本轮不做。

- 领取：`JobService.claim` 用 `FOR UPDATE SKIP LOCKED`，按 `priority DESC`、
  `run_after`、`id`。
- 轮询间隔 / 并发 / 心跳超时 / 停机宽限 / reaper 间隔 / 锁重试走注册表
  worker 配置（见第 6 节）。不必 `--apply`，下一拍 poll / reaper 即用新值。
- cron tick 仍抢 PostgreSQL advisory lock（`jobs/lock.py` 的
  `pg_try_advisory_lock`），避免多进程 **重复入队**；领取本身靠 SKIP LOCKED。
- 执行期 advisory lock 通过不使用连接池的专用连接持有，避免提交事务后锁换到另一条连接，
  也不占用任务 handler 的应用连接池；专用连接数量最多等于 `jobs.worker_concurrency`。
- 描述符默认允许与其他任务并行（`parallel=True`），但同一任务类型默认最多
  同时执行 1 个（`max_concurrent_runs=1`）。超出任务自身并发上限的队列项进入
  `waiting`；名额释放后转为 `pending`，再由 worker 领取。`parallel=False` 的任务
  使用全局互斥，因其他任务正在运行而受阻时进入 `waiting`；其他任务结束后转为
  `pending`。它运行时阻止其他任务并行执行。
- 执行期间仍持有 `concurrency_key` 锁（缺省按任务名，可按 payload 派生），用于
  同一业务资源互斥。资源锁冲突仍记录 `skipped` 并将队列项延迟放回 `pending`，不
  消耗任务尝试次数；延迟由 `jobs.lock_retry_seconds` 控制。
- handler 的超时由 `asyncio.timeout` 实现，是协作式取消：超时时会请求 coroutine
  取消，但不能强杀不响应取消的代码或阻塞线程。遇到这类代码时，任务可能继续占用
  worker 槽位和数据库资源；若所有 worker 都被占住，其他任务也无法开始。
- 本次只调整宿主后台任务平台，不包含 ClassIsland 插件的提醒 SSE 端点，因此不修复
  该端点长连接导致的数据库事务/连接占用问题。
- 启动时跑一次 reaper，之后按 `jobs.reaper_interval_seconds`（默认 30）周期跑。
  传入本进程 `exclude_worker_id` 时，回收 **所有** `worker_id` 为空或不等于本进程的
  running 行，**不看心跳**（SIGKILL 后立刻重启也能清掉旧进程的在飞行）。
  不传 `exclude_worker_id` 时仍只按心跳超时收割。
- `stop()`：停领取 → `request_cancel` → 等宽限 → 取消仍在飞的 execute →
  剩余标 interrupted → 停心跳 / reaper。
- 进程旗标 `SCHEDULER_ENABLED`（bootstrap，不进 `.env.example`）可让某个
  worker 拒绝挂调度器，测试用。产品开关是 `scheduler.enabled`。

不要引入 Redis、Celery、独立消息队列。

## 3. 表

迁移 `0011_jobs` 建表；`0012_job_claim_index` 重建领取索引。列以迁移为准，不要在文档里加字段。

### job_queue

| 状态 | 含义 |
|---|---|
| `pending` | 等到 `run_after` 即可被领取 |
| `waiting` | 同类任务达到并发上限，或全局互斥条件暂不可运行；条件释放后转为 `pending` |
| `running` | 已被某个 worker 锁住 |
| `done` | 成功结束 |
| `failed` | 超过 `max_attempts`，不再回队 |
| `cancelled` | 被取消（pending / waiting 立即；running 协作落地后） |

`dedupe_key` 在活动队列项（`pending` / `waiting` / `running`）上有部分唯一索引
（`uq_job_queue_dedupe_active`）。`NULL` 不参与 unique。同一业务键不会排两趟：
后一次入队拿到已有那一行（幂等）。cron 用 `cron:<name>`；CLI 手动跑默认
`manual:<name>`。

领取索引：`ix_job_queue_claim`（`state, priority DESC, run_after, id`，
`WHERE state = pending`）。0011 曾是 `run_after` 优先；0012 改为 priority 优先。

### job_runs

一次领取写一行。`queue_id` 指向队列项，队列行删除时 `ON DELETE SET NULL`。

| `trigger` | 谁入的队 |
|---|---|
| `cron` | APScheduler tick |
| `manual` | `meridian jobs run` / `meridian restart` |
| `on_change` | `config set --apply`（如 `reindex_occurrences` / `run_cleanup` / `regenerate_highlights`） |
| `hook` | 提交后钩子 |
| `retry` | 预留 |
| `startup` | 预留 |
| `after` | 前置任务到达终态后自动接力入队 |

| `status` | 含义 |
|---|---|
| `running` | 正在跑；心跳写 `heartbeat_at` |
| `succeeded` | 正常结束 |
| `failed` | 本次尝试失败（队列项可能已回队） |
| `interrupted` | 心跳超时或停机被收割 |
| `cancelled` | 协作取消落地 |
| `skipped` | 执行期资源锁未抢到；队列项延迟回到 `pending`，attempts 未消耗 |

进度、断点、统计在 `progress` / `checkpoint` / `stats`（JSONB）。
`actor_id` 可空，指向 `users`。

保留：`job_runs` **可以**按时间清，本阶段 **没有**自动清理
（`cleanup` 任务还不删这两张表）。`job_queue` 终态行可留作历史，或日后另清。

## 4. JobDescriptor

```text
JobDescriptor(
    name, title, description,
    default_cron=None,                 # 有则 APScheduler 按注册表 hour/minute 入队
    default_interval_seconds=None,     # 有则按间隔入队；不能与 default_cron 同时设
    parallel=True,                     # 是否允许与其他任务类型并行
    max_concurrent_runs=1,             # 同一任务类型最多同时运行数，受 worker 上限约束
    timeout_seconds=None,              # 未设时：parallel 用无超时；exclusive 用全局默认超时
    after=None,                        # 可选的单个前置任务名称
    after_condition="always",          # always / success / failure
    max_attempts=3,
    backoff_seconds=(30, 120, 600),
    concurrency_key=None,              # 缺省 = name
    concurrency_key_payload_fields=(), # 与 payload 字段拼成 per-source 锁
    resumable=False,
    hidden=False,
    settings_prefix=None,
)
```

`timeout_seconds` 显式设置时优先使用该值；未设置时，并行任务默认不设超时，
`parallel=False` 的任务使用 `jobs.default_timeout_seconds`（默认 3600 秒）。这项
超时是 `asyncio` 协作式取消，不是进程级强制终止；不会响应取消的 coroutine 或阻塞
代码可能继续占用 worker。

`parallel=True` 允许该任务与其他任务类型并行，不会自动提高同类并发数；要提高同类
并发，需设置 `max_concurrent_runs`，其有效上限是 `jobs.worker_concurrency`。设为
`parallel=False` 后，该任务与所有其他任务全局互斥。

`after` 每个描述符只能指定一个前置任务。前置任务的每个队列项只在最终到达终态时
触发一次下游入队：成功条件对应 `done`，失败条件对应重试耗尽后的 `failed`；中间
失败重试不会提前触发。`after_condition="always"` 对成功、最终失败和取消都触发；
`success` / `failure` 分别只匹配成功 / 最终失败，取消不匹配这两种条件。

`name` 允许 `cleanup` 与 `system.restart`（分段 `[a-z][a-z0-9_.]*`）。
未知 name → `UnknownJobError`（`code=unknown_job`）。

`JOBS.descriptors()` 默认排除 `hidden=True`；`JOBS.scheduled()` 仍包含 hidden 的
cron 任务。`JOBS.interval_scheduled()` 列出有 `default_interval_seconds` 的任务。
执行期锁名由 `resolve_concurrency_key(descriptor, payload)` 计算：基底是
`concurrency_key` 或 `name`，再按 `concurrency_key_payload_fields` 把 payload
值用 `:` 接上（例如 `external_sync:42`）。tick 入队仍只锁描述符上的静态 key。

**不要在 `job_registry` 里登记具体任务。** 各文件在 import 时
`register` + `register_handler`。handler 签名：`async def run(ctx: JobContext)`。
描述符与可执行体分开：`core/job_registry.py` vs `jobs/handlers.py`。

定时任务的产品旋钮由 `cron_job_descriptors(name, hour=, minute=, ..., settings_prefix="jobs")`
生成四键：`<prefix>.<flat>_enabled` / `_hour` / `_minute` / `_max_attempts`。
间隔任务由 `interval_job_descriptors(name, interval_seconds=, ...)` 生成三键：
`<prefix>.<flat>_enabled` / `_interval_seconds` / `_max_attempts`。
`settings_prefix` 默认 `jobs`。`flat` 把 name 里的 `.` 换成 `_`，满足「每个 key 恰好两段」。
cron 的 `_hour` / `_minute` 与间隔任务的 `_interval_seconds` 的 `on_change` 是
`reschedule_jobs`。

## 5. 内置任务

都在 `jobs/tasks/`，import `meridian.jobs.tasks` 即登记。

| name | 调度 | 可续跑 | 做什么 |
|---|---|---|---|
| `occurrence_window` | 每天 03:17 | 是 | 按当前窗口重建重复事件投影；按资源 `after_id` 续跑 |
| `cleanup` | 每天 04:17 | 否 | 清同步日志、tombstone、可选历史版本、审计日志 |
| `highlights` | 每天 02:17 | 否 | 按窗口重算联系人派生的 Highlights 事件；payload 可带 `contact_resource_id` 只重算一人 |
| `external_sync.dispatch` | 每 60 秒 | 否 | 列出到期的外部源，按源入队 `external_sync`（`dedupe_key=external_sync:{id}`）；从未同步过的源按 `source_id % sync.startup_stagger_seconds` 错开 |
| `external_sync` | 无（由 dispatch / REST / CLI 入队） | 否 | 对单个 `source_id` 跑 `SyncEngine.sync_source`；`concurrency_key` 拼 payload；`more_pending` 时立即再入队。远端错误记 `last_error`，不让 job 失败 |
| `system.restart` | 无（只手动） | 否 | 见第 9 节 |
| `system.reindex` | 无（只手动） | 是 | 从 `raw_data` 重建投影；断点 `{collection_id, after_id, done}` |
| `tags.rewrite` | 无（REST 入队） | 否 | 重命名 / 合并 / 删除标签：每块约 50 条存活资源重写 CATEGORIES，再改 `tags` 行。进度见 `GET /api/v1/tags/operations/{id}` |

`occurrence_window` / `cleanup` 会 `report` 进度并查 `should_cancel`。
cleanup purge 在删掉过期审计行之后写一条 `AuditLog`（`action=jobs.cleanup`）。

`system.reindex` 的 payload：`collection_id` 指定单个集合；`slug` 重建该 slug 下
所有用户的活集合；`slug` + `user_id` 限定该用户；都不给则全部活资源；单独
`user_id` 非法。同步 CLI `meridian reindex --collection slug` 同样重建该 slug
下每一份活集合。

`jobs.<name>_enabled=false` 时 cron / interval tick **不入队**；已在队列里的项不受影响。

插件任务名是 `plugin.<id>.<job>`（内置示例 `plugin.example.tick`），登记进同一个
`JOBS` 与同一条 PostgreSQL 队列，不另起 broker。`GET /api/v1/admin/jobs` 能列到。
插件禁用则 `job_enabled` 为假、`next_run_at` 为 `None`，下一拍不入队。示例默认
`default_cron=None`（只可手动入队）。任务级并行、超时和 `after` 规则也适用于通过
宿主 `JobDescriptor` 注册的插件任务。见 [ADR 0013](adr/0013-plugin-runtime.md)。

手动跑单个外部源：`meridian jobs run external_sync --payload '{"source_id": 1}'`，
或 `POST /api/v1/external-sources/{id}/sync`。凭证轮换：`meridian external rekey --old-secret`。

`meridian reindex` **仍是同步命令**，当场重建投影。异步路径是
`meridian jobs run system.reindex`。
`meridian reindex --highlights`（旧名 `--important-dates` 仍是 alias）在同一 CLI
会话里跑 `reconcile_all`，当场对账，不经队列；与 `meridian jobs run highlights`
（入队、由 worker 执行）不是同一条路径。

## 6. 配置旋钮

完整表见 [09-settings.md](09-settings.md)。与任务平台直接相关的：

| 键 | 默认 | 作用 |
|---|---|---|
| `jobs.<name>_enabled` | `true` | 是否定时入队 |
| `jobs.<name>_hour` / `_minute` | 见上表 | cron 入队时刻（`scheduler.tzid`） |
| `jobs.<name>_interval_seconds` | 见上表 | 间隔任务的入队周期 |
| `jobs.<name>_max_attempts` | `3` | 写入队列项的尝试上限 |
| `jobs.worker_poll_seconds` | `2` | 领取循环休眠 |
| `jobs.worker_concurrency` | `4` | 本进程同时执行的任务数上限（1–4），也是单个任务类型并发数的上限 |
| `jobs.default_timeout_seconds` | `3600` | 未声明超时的非并行任务使用的全局超时；未声明超时的并行任务不设超时 |
| `jobs.heartbeat_stale_seconds` | `60` | 超过此时长未心跳视为僵尸 |
| `jobs.shutdown_grace_seconds` | `30` | 停机等待在飞任务的宽限 |
| `jobs.reaper_interval_seconds` | `30` | 周期 reaper 间隔 |
| `jobs.lock_retry_seconds` | `5` | 执行期 `concurrency_key` 资源锁未抢到时，队列项回到 `pending` 的延迟 |

`on_change=reschedule_jobs` 挂在 cron 的 `_hour` / `_minute` **以及**间隔任务的
`_interval_seconds`。改了并 `--apply` 才重排**本进程** APScheduler；不 `--apply`
则下一拍快照已是新时刻，tick 仍按旧周期触发。`_enabled` / `_max_attempts` 与
worker 配置都是 `none`：下一拍即用；已在队列里的项仍用入队时写进
`job_queue.max_attempts` 的值。

`scheduler.enabled` / `scheduler.tzid` 走 `rebuild_scheduler`，不是
`reschedule_jobs`。

## 7. 续跑

`JobContext.checkpoint({...})` 用**独立短事务**写 `job_runs.checkpoint`。
主工作 session 回滚也丢不掉断点。`report(done, total, msg)` 同样独立写进度。

心跳超时：不传 `exclude_worker_id` 时，`reap_stale` 只把 `heartbeat_at` 过期且仍
`running` 的 run 标 `interrupted`。传入本进程 id 时见第 2 节（不看心跳）。
`attempts < max_attempts` 则队列项改回 `pending` 并按退避推迟。
**仅当** `descriptor.resumable` 且该 run 有 checkpoint，才把 `_resume` 拷进
新一轮 `payload`（打断与失败重试都如此）。handler 从 `ctx.resume_from` 读
（`payload["_resume"]`）。

`system.reindex` 按集合 + 资源 id 断点（`{collection_id, after_id, done}`）。
`occurrence_window` 按资源 `after_id` 续跑。`cleanup` / `highlights` /
`system.restart` 仍是 `resumable=False`，被打断也是整趟重来。

`JobContext.runtime` 每次访问仍是 `cached_snapshot()`；reaper / 心跳用
`get_snapshot` 刷新进程缓存，避免一直读到启动时的旧值。不要在 handler 入口
闭包一份。

## 8. 取消

`meridian jobs cancel ID` 的 ID 是**队列项** id。

- `pending`：立即标 `cancelled`，不会被领取。
- `waiting`：立即标 `cancelled`，不会等待并发名额。
- `running`：只打 `cancel_requested_at`。handler 必须在 checkpoint 处
  `await ctx.should_cancel()`；为真则退出，worker 把 run 与队列项都标
  `cancelled`。不在 checkpoint 合作的长任务，取消要等到它自己结束或被收割。
- 已是终态：原样返回。

## 9. 重启

`meridian restart` **入队** `system.restart`（`dedupe_key=system.restart`），
不在 CLI 进程里杀服务。

handler 必须先把本次 run 标 `succeeded` 并 **commit**，再按启动期
`RESTART_STRATEGY` 动作：

| 策略 | 行为 |
|---|---|
| `exit`（默认） | 对本进程 SIGTERM，让 uvicorn lifespan 跑完（停 worker / 调度器、dispose 引擎） |
| `touch` | 碰包目录下 `.reload`，给 `meridian serve --reload` 用；只读镜像写不进去 |
| `disabled` | 只打日志，不发信号 |

compose 用 `restart: unless-stopped` 拉起新进程。应用**不**挂 `docker.sock`，
也不 `os._exit`。详见 [ADR 0007](adr/0007-hot-reload-and-restart.md)。

`exit` 且当前不像受托管进程时，CLI 会警告：入队后服务端 SIGTERM，可能无人拉起。

Phase 9 的管理页重启按钮走同一条任务（HTTP 入队，不是再发明一套）。

## 10. CLI

```text
uv run meridian jobs list [--state STATE] [--job NAME] [--all]
uv run meridian jobs runs [--job NAME] [--limit N]
uv run meridian jobs show ID
uv run meridian jobs run NAME [--payload JSON] [--dedupe-key KEY]
uv run meridian jobs cancel ID
uv run meridian jobs retry ID
uv run meridian status
uv run meridian restart
```

- `list`：队列项（新的在前），不是描述符目录。默认隐藏 `hidden=True` 任务的
  队列项；`--all` 才列出
- `runs`：`job_runs` 历史
- `show`：先当 run id；没有再当队列项 id
- `run`：入队，打印 `queue_id`；默认 `dedupe_key=manual:<name>`
- `cancel` / `retry`：队列项 id。`retry` 把 `failed` / `cancelled` / `done`
  重置为 `pending`；仍在 pending/waiting/running 则报错
- `status`：版本、`base_url`、数据库、`pending_restart`、`restart_strategy`、
  是否像受托管、调度器进程旗标、`queue_pending` / `queue_waiting` / `queue_running`，以及
  `running job=NAME run_id=ID` 行
- `restart`：入队 `system.restart`

`meridian reindex` 保持同步，不经队列。

## 11. HTTP 与探针

管理端任务：

| 方法 | 路径 | 作用 |
|---|---|---|
| `GET` | `/api/v1/admin/jobs` | 描述符 + 队列页 + runs 页；筛选 `job` / `state` / `status` / `include_hidden`；游标 `cursor` / `runs_cursor` |
| `POST` | `/api/v1/admin/jobs` | 入队 |
| `POST` | `/api/v1/admin/jobs/{queue_id}/cancel` | 取消 |
| `POST` | `/api/v1/admin/jobs/{queue_id}/retry` | 重试终态项 |
| `GET` | `/api/v1/admin/jobs/runs/{run_id}` | 单次运行详情（完整 `error`、`progress`、`checkpoint`、`stats`）；语义对齐 CLI `jobs show` 命中 run；`?include_hidden=` |
| `GET` | `/api/v1/admin/jobs/queue/{queue_id}` | 队列项详情（完整 `last_error`、`payload`）；对齐 CLI 命中 queue；`?include_hidden=` |

SPA：`/admin/jobs` 用 Dialog 看详情（先 GET 再展示）。hidden 描述符是否可见与列表
`include_hidden` 一致：详情默认对 hidden job 返回 404，除非 `include_hidden=true`。
任务描述符响应的 `timeout_seconds` 现为 nullable；`null` 表示采用 parallel 对应的默认规则。
队列项新增 `waiting_reason` 与 `after_queue_id`，队列计数新增 `waiting`。

`GET /ready` 数据库可达时 200，JSON 含：

```json
{
  "status": "ok",
  "database": "ok",
  "base_url": "http://localhost:8000",
  "pending_restart": [],
  "restart_strategy": "exit"
}
```

`pending_restart` 是当前进程与库不一致的 `restart_required` 键列表
（没有则为空列表）。改了 `db.pool_size` 这类键之后会出现，直到优雅重启后
新进程按新指纹建引擎。`/health` 仍只表示进程活着，不含这些字段。
