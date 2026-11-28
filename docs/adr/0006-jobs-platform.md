# 0006 · 统一任务平台：PostgreSQL 队列 + 进程内 worker

- 状态：已采纳
- 日期：2026-08-17

## 背景

背景描述的是采纳前的状态；落地后 tick 只入队。

后台任务今天挂在进程内 APScheduler 上：cron tick **直接执行**
`occurrence_window` / `cleanup`，靠 `pg_try_advisory_lock` 互斥。没有队列表、
没有运行历史、没有重试、没有心跳。手动触发、配置 `on_change`、启动补跑
若再各写一套，就会出现两套超时、两套失败语义。

产品文档已经禁止 Redis / Celery / 独立消息队列。Phase 9 的管理页要展示
「上次执行、耗时、成功/失败」，不能只反射 APScheduler 内存态。
[0007](0007-hot-reload-and-restart.md) 还要求不挂 `docker.sock`、用一次优雅
退出完成重启 —— 这必须是一个可审计的任务，而不是 CLI 对服务进程发信号。

## 决策

**一条执行路径。** cron tick **只负责入队**；真正执行统一由 worker 用
`FOR UPDATE SKIP LOCKED` 领取。定时、CLI、`settings set --apply`、
`queue_after_commit` 钩子都进同一张 `job_queue`，共用重试、历史、断点、
取消、进度。

队列就是 PostgreSQL 表 `job_queue` + `job_runs`，不另起 broker。
`dedupe_key` 在 `pending` / `running` 上做部分唯一索引，同一业务键不会排两趟。

Worker **留在本进程**（单 uvicorn worker / 同一个 compose 服务）。
`job_queue` 的设计不阻碍以后拆成独立 `meridian worker`，本轮不做。

平台能力：按描述符退避重试、心跳、僵尸回收、协作取消、checkpoint 续跑。
任务旋钮（`enabled` / `hour` / `minute` / `max_attempts`）走既有
`SettingDescriptor`，由 `cron_job_descriptors` 批量生成，不另搞一套配置。

不必 SSH 的重启：`system.restart` 先把本次 run 标成功并 **commit**，再向
本进程发 SIGTERM；compose `restart: unless-stopped` 拉起新进程。不挂
`docker.sock`。HTTP `/admin` 任务页留给 Phase 9；本阶段 CLI + 机制。

实现清单见 [phase-04c-jobs-platform.md](../archive/plans/phase-04c-jobs-platform.md)。

## 否决的方案

**A. Celery / RQ / Redis**
产品文档已禁止额外消息队列。个人实例的任务量撑不住再引入一套 broker 的
运维面。否决。

**B. 本轮拆独立 `meridian worker` 进程**
能隔离 CPU，但多一个要保活的进程，compose 与本地开发都变复杂。
队列已经在库里，以后要拆只换领取方。否决（延后，不是永远不做）。

**C. LISTEN/NOTIFY 推配置、推任务**
跨进程热更新的常见做法。第一版单 worker，TTL + 入队足够；NOTIFY 还要处理
重连与丢失。否决。

**D. 继续让 APScheduler tick 自己跑任务**
实现成本最低，但手动跑、`on_change`、启动补跑各自一套语义，历史与重试
只能事后补。否决。

## 后果

**好的：**

- 定时与手动同一条管线，失败、重试、取消、进度只有一种解释。
- 运行历史在库里，Phase 9 与 `meridian jobs` 读同一张表。
- 重启是普通任务：有 run 记录、有成功提交点，不必把编排权塞进业务进程。

**代价：**

- 多两张表、一个领取循环；现有 cron 任务要改成 `JobContext` 签名。
- 第一版仍是单 worker；多进程领取靠 SKIP LOCKED，但 `reschedule_jobs`
  仍只改本进程 APScheduler。
- 长任务必须在 checkpoint 处看 `should_cancel`、写心跳，否则僵尸回收与
  取消都不成立。

## 补充：执行期互斥与周期 reaper

- 日期：2026-08-18

领取顺序是 `priority DESC, run_after, id`。迁移 `0012_job_claim_index` 把
`ix_job_queue_claim` 改成 `(state, priority DESC, run_after, id) WHERE state = 'pending'`，
与 ORDER BY 对齐。

Worker 启动时 reap 一次，之后按 `jobs.reaper_interval_seconds` 周期 reap。
传入 `exclude_worker_id` 时回收所有 `worker_id` 为空或不等于本进程的 running，
**不看心跳**：SIGKILL 后立刻拉起的新进程即使心跳还新鲜，也要把他进程的僵尸
收掉；本 worker 自己的在飞 run 不会被回收。

执行期对 `concurrency_key`（缺省 = 任务名）拿 session 级 `pg_try_advisory_lock`。
未抢到则本次 run 记 `skipped`、队列项回 pending，`attempts` 不消耗，按
`jobs.lock_retry_seconds` 推迟。原先挂在 tick 上的互斥挪到真正执行的那段；
Phase 6 外部同步按源设不同 `concurrency_key`，同一源就不会并发。

回队写 `payload._resume` 只发生在描述符 `resumable=True` 且 run 有 checkpoint
时；非可恢复任务会清掉残留的 `_resume`。

## 补充：间隔调度与按 payload 派生互斥键

- 日期：2026-08-18

Phase 6 外部同步需要分钟级到期检查，而不是每天一次的 cron。平台因此增加
`JobDescriptor.default_interval_seconds`：`JOBS.interval_scheduled()` 的任务由
APScheduler `IntervalTrigger` 入队，旋钮由 `interval_job_descriptors` 生成
`enabled` / `interval_seconds` / `max_attempts`。cron 与 interval 不能写在同一
描述符上。tick 仍然**只入队**，不跑同步本体。

同一外部源不能并发。`concurrency_key` 仍是描述符上的静态前缀；执行期锁名改为
`resolve_concurrency_key(descriptor, payload)`，按
`concurrency_key_payload_fields`（Phase 6 为 `source_id`）拼成
`external_sync:{id}`。tick 没有 per-source payload，继续锁静态 key。

## 补充：任务并行策略、时限与自动接力

- 日期：2026-11-03

`JobDescriptor` 增加任务级并行策略、同类并发上限、可选超时和单个前置任务：

- `parallel=True` 默认允许与其他任务类型同时执行；`max_concurrent_runs=1` 默认仍将
  同一任务类型限制为单个运行实例，可配置提高但不超过全局 worker 并发上限。默认
  `jobs.worker_concurrency` 调整为 4。
- `parallel=False` 任务全局互斥。显式 `timeout_seconds` 优先；没有显式时，并行任务
  不设超时，非并行任务使用 `jobs.default_timeout_seconds`（默认 3600 秒）。
- 达到并发限制的队列项处于 `waiting`，可运行后转为 `pending`。自动接力任务只在
  前置队列项最终结束时入队一次；中间重试不触发。单个 `after` 前置任务支持
  `always` / `success` / `failure` 条件，取消只匹配 `always`。
- `concurrency_key` 资源锁仍按 `jobs.lock_retry_seconds` 延迟后回到 `pending`；`waiting`
  用于全局互斥和同类任务并发容量冲突。

超时通过 `asyncio` 取消请求实现，是协作式取消，不能强杀阻塞代码或不响应取消的
coroutine。它能限制合作良好的任务占用时间，但不能替代进程隔离。该任务平台改造也
不包含 ClassIsland 插件的提醒 SSE 路由；因此不会修复该插件 SSE 长连接相关问题。
