# Phase 4C · 统一任务平台

**状态**：完成（hardening 已落地：0012 claim 索引、执行期互斥、周期 reaper；`make check` 444 passed）。

cron tick 只入队；进程内 worker 用 PostgreSQL `job_queue` 领取并执行。
为 [Phase 6](phase-06-external-sync.md) 的外部同步、[Phase 4B](phase-04b-highlights.md)
的对账，以及 [Phase 9](phase-09-admin-web-ui.md) 的任务页备好后端。

决策见 [ADR 0006](../../adr/0006-jobs-platform.md)。重启任务与
[ADR 0007](../../adr/0007-hot-reload-and-restart.md) 对齐：不挂 `docker.sock`。

## 目标

阶段结束时：

- 定时、手动、`on_change`、提交后钩子、启动补跑 **共用一条执行路径**；
- 队列与运行历史在 PostgreSQL（`job_queue` / `job_runs`），不引入 Redis / Celery；
- worker 留在 uvicorn 进程内；领取用 `FOR UPDATE SKIP LOCKED`；
- 任务有描述符（超时、重试、是否可续跑）；旋钮走 `cron_job_descriptors`，
  不另搞一套配置；
- 现有 `occurrence_window` / `cleanup` 迁到平台；新增 `system.restart` /
  `system.reindex`；
- `meridian jobs` / `status` / `restart` 可在管理界面落地前操作。

## 前置

[Phase 4A](phase-04a-settings-registry.md) 完成（描述符、`RuntimeSettings`、
`on_change=reschedule_jobs`）。不依赖 Phase 4B / 6。

## 一条执行路径

```mermaid
flowchart LR
  cron[APScheduler cron tick] -->|enqueue| queue[(job_queue)]
  cli[meridian jobs run] -->|enqueue| queue
  onchange["settings set --apply"] -->|enqueue| queue
  hook[queue_after_commit] -->|enqueue| queue
  queue -->|"claim: FOR UPDATE SKIP LOCKED"| worker[in-process worker]
  worker --> run[(job_runs)]
  worker -->|heartbeat / progress / checkpoint| run
  worker -->|"fail: attempts+1, run_after=backoff"| queue
  worker -->|"lock busy: skipped, attempts 不烧"| queue
  boot[boot reaper] -->|"其他 worker -> interrupted"| run
  periodic[periodic reaper] -->|"其他 worker -> interrupted"| run
  boot -->|"resumable: 回队带 checkpoint"| queue
  periodic -->|"resumable: 回队带 checkpoint"| queue
```

## 任务

### 4C.1 任务注册表

- [x] `core/job_registry.py`：与 `settings_registry` 同构

```text
JobDescriptor(name, title, description, default_cron=None, timeout_seconds=3600,
              max_attempts=3, backoff_seconds=(30, 120, 600),
              concurrency_key=None, resumable=False, hidden=False,
              settings_prefix=None)
JobRegistry.register / get / descriptors / scheduled
JOBS 进程单例；register() 写单例
cron_job_descriptors(name, hour=, minute=, max_attempts=3, enabled=True)
  → jobs.<flat>_enabled / _hour / _minute / _max_attempts
```

- [x] name 允许 `cleanup` 与 `system.restart`（`[a-z][a-z0-9_.]*` 分段）。
- [x] 未知 name → `UnknownJobError`（`code=unknown_job`）。
- [x] 本模块禁止 import domain / db / jobs.tasks。**不要在注册表模块里登记具体任务**；
      由 `jobs/tasks/*.py` 在 import 时 `register`。

### 4C.2 表与模型

- [x] 迁移 `0011_jobs`：

```sql
CREATE TABLE job_queue (
    id                   BIGSERIAL PRIMARY KEY,
    job_name             TEXT        NOT NULL,
    payload              JSONB       NOT NULL DEFAULT '{}',
    dedupe_key           TEXT,
    state                TEXT        NOT NULL DEFAULT 'pending',
    priority             INTEGER     NOT NULL DEFAULT 0,
    run_after            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    attempts             INTEGER     NOT NULL DEFAULT 0,
    max_attempts         INTEGER     NOT NULL DEFAULT 3,
    locked_by            TEXT,
    locked_at            TIMESTAMPTZ,
    cancel_requested_at  TIMESTAMPTZ,
    last_error           TEXT,
    enqueued_by          TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_job_queue_state
        CHECK (state IN ('pending','running','done','failed','cancelled'))
);

CREATE UNIQUE INDEX uq_job_queue_dedupe_active
    ON job_queue (dedupe_key)
    WHERE dedupe_key IS NOT NULL AND state IN ('pending', 'running');

CREATE INDEX ix_job_queue_claim
    ON job_queue (state, run_after, priority DESC, id)
    WHERE state = 'pending';

CREATE TABLE job_runs (
    id             BIGSERIAL PRIMARY KEY,
    job_name       TEXT        NOT NULL,
    queue_id       BIGINT      REFERENCES job_queue(id) ON DELETE SET NULL,
    trigger        TEXT        NOT NULL,
    status         TEXT        NOT NULL,
    attempt        INTEGER     NOT NULL DEFAULT 1,
    started_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at    TIMESTAMPTZ,
    duration_ms    INTEGER,
    heartbeat_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    progress       JSONB       NOT NULL DEFAULT '{}',
    checkpoint     JSONB,
    stats          JSONB       NOT NULL DEFAULT '{}',
    error          TEXT,
    actor_id       BIGINT      REFERENCES users(id),
    worker_id      TEXT,
    CONSTRAINT ck_job_runs_trigger
        CHECK (trigger IN ('cron','manual','on_change','hook','retry','startup')),
    CONSTRAINT ck_job_runs_status
        CHECK (status IN ('running','succeeded','failed','interrupted','cancelled','skipped'))
);

CREATE INDEX ix_job_runs_job_started ON job_runs (job_name, started_at DESC);
CREATE INDEX ix_job_runs_running ON job_runs (status) WHERE status = 'running';
```

- [x] 迁移 `0012_job_claim_index`：`ix_job_queue_claim` 改为
      `(state, priority DESC, run_after, id)`，与 claim 顺序一致。

- [x] 枚举进 `db/types.py`：`JobState` / `JobRunStatus` / `JobTrigger`（TEXT + CHECK）。
- [x] ORM：`JobQueueItem`（表 `job_queue`）、`JobRun`（表 `job_runs`），
      从 `db/models/__init__.py` 按字母序导出。
- [x] [`03-data-model.md`](../../03-data-model.md) 增加任务队列一组。
      `job_runs` **尚未**按 `retention.audit_log_days` 自动清理（文档已写明可日后清）；
      `audit_log` 本身已由 cleanup 按该键删除。

### 4C.3 领域服务

- [x] `domain/jobs/service.py`：
      `enqueue` / `claim` / `heartbeat` / `save_progress` / `save_checkpoint` /
      `complete` / `fail` / `skip_busy` / `request_cancel` / `finish_cancelled` /
      `reap_stale` / `list_runs` / `list_queue`。
- [x] `claim`：`FOR UPDATE SKIP LOCKED`，按 `priority DESC`、`run_after`、`id`
      （方案 c）。索引见迁移 `0012_job_claim_index`。
- [x] 同一 `dedupe_key` 在 pending/running 已存在 → **幂等返回已有行**（产品规则
      「只留一条 pending」）。`JobConflictError` 留给 retry 撞上仍活跃的
      部分唯一索引；非法 payload → `InvalidJobError`。
- [x] 进度与 checkpoint 的独立短事务由 **JobContext**（`report` / `checkpoint` /
      `should_cancel`）保证；JobService 方法只 flush，提交由调用方 session 负责。
- [x] advisory lock 的 key 用描述符 `concurrency_key`（缺省 = `name`）：
      cron tick 入队时抢一把，worker 执行期再抢一把（见 4C.10）。
      为 Phase 6「同一外部源不并发」预留。

### 4C.4 JobContext 与 worker

- [x] `jobs/context.py`：`JobContext`
      - `report(done, total, msg)`
      - `checkpoint({...})`
      - `resume_from`
      - `should_cancel`
      - `runtime`（每拍重新取 `RuntimeSettings` 快照，禁止闭包一份）
- [x] `jobs/runtime.py`：领取循环（poll 间隔与并发来自注册表）、心跳、
      周期 reaper、优雅停止：停止领取 → 通知取消 → 等宽限期 →
      仍在飞的 execute task 被 cancel → 剩余标 `interrupted` 并回队。
      任务超时用 `asyncio.timeout`；只有 `timeout_cm.expired()` 才记
      「timed out」。handler 内部的其他 `TimeoutError` 仍走普通失败。
- [x] 启动 reaper 与周期 reaper 均传 `exclude_worker_id`：其他 worker 的
      running 一律回收（即使心跳还新鲜）；本 worker 自己的在飞 run 不碰。
      不传 `exclude_worker_id` 时仍按心跳超时回收。
      `attempts < max_attempts` 按 `backoff_seconds` 回队。
      `_resume` 只在 `resumable=True` 且有 checkpoint 时写入（`fail()` 重试
      回队同样走这道门）；非 resumable 会清掉残留 `_resume`。

### 4C.5 调度器只入队

- [x] 重写 `jobs/scheduler.py`：APScheduler cron **只 enqueue**，不再直接
      `run_occurrence_window` / `run_cleanup`。
- [x] `on_change=reschedule_jobs`：按 snapshot 的 hour/minute 调用
      `reschedule_job` + `CronTrigger`（仍是入队用的 cron，不是执行）。
      改 hour/minute 会覆盖；调度器里找不到对应 job 只打 warning，不重新 add。
- [x] `jobs.<flat>_enabled=false` 的任务：APScheduler job 仍在，tick 里
      no-op（不入队）。
- [x] 不在本阶段做跨进程 NOTIFY。

### 4C.6 迁现有任务

- [x] `jobs/tasks/occurrence_window.py`、`cleanup.py` 改为
      `async def run(ctx: JobContext)`，import 时 `register(JobDescriptor(...))`。
      `occurrence_window`：`resumable=True`，按资源写 checkpoint（`after_id`），
      每条之后 `report` / `should_cancel`。
- [x] 用 `cron_job_descriptors` 替换手写的 hour/minute 描述符，并补上
      `_enabled` / `_max_attempts`。
- [x] `CleanupService.purge` 补上 `retention.audit_log_days`（现在真的写审计行了）。
      删掉旧审计行之后再写一条 `AuditLog` `action=jobs.cleanup`。

### 4C.7 system.restart / system.reindex

- [x] `system.restart`：把本次 run 标 `succeeded` 并 **commit**，再按
      `RESTART_STRATEGY` 向本进程 SIGTERM（或 dev 的 `touch`）。不挂 docker.sock。
- [x] `system.reindex`：调用已有 `ResourceService.reindex`（平台路径按资源
      `reindex_one`）。payload：`slug` 表示**所有用户**带该 slug 的存活集合；
      可选 `user_id` 收窄到一个用户；也可直接 `collection_id`。
      checkpoint `{collection_id, after_id, done}`。
- [x] `/ready` 与日后 `meridian status` 能看到 `pending_restart`（0007 已定）。

### 4C.8 CLI

- [x] `meridian jobs list`：队列项（state / attempts / dedupe_key / run_after）。
      默认不含 hidden 任务；`--all` 才包含。
      描述符目录见 `JOBS` 与 `docs/10-jobs.md`，不在 list 里再打一份。
- [x] `meridian jobs runs [--job NAME]`
- [x] `meridian jobs show ID`
- [x] `meridian jobs run NAME [--payload JSON]`
- [x] `meridian jobs cancel ID`
- [x] `meridian jobs retry ID`
- [x] `meridian status`：进程、pending_restart、队列深度、在跑任务
      （`running job=` + `run_id=`）
- [x] `meridian restart`：入队 `system.restart`

### 4C.9 测试

- [x] `tests/unit/test_job_registry.py`：登记、get、重复 name、非法 name、
      hidden、`settings_prefix`、`cron_job_descriptors` 键名与 on_change。
      payload 校验见 `tests/unit/test_job_service_clock.py`。
- [x] `tests/integration/test_job_platform.py`：
      - cron tick helper 入队 `cron:cleanup`
      - 同一 `dedupe_key` 重复入队只留一条 pending（幂等，不抛）
      - 失败按 backoff 回队，超过 `max_attempts` 变 failed
      - 取消 pending 立即 cancelled；取消 running 在下一 checkpoint 退出
      - 心跳超时 → interrupted，resumable 从 checkpoint 续跑
      - worker 实跑：成功、超时、concurrency_key 未抢到 skipped、
        `stop()` 宽限后取消 leftover、启动 reaper 续跑
      - `system.restart` 的信号在 `tests/unit/test_restart_strategy.py` mock，
        不断掉测试进程
- [x] 现有 `tests/integration/test_jobs.py` 仍覆盖任务本体（`run_occurrence_window`
      直接调用）；cleanup 审计 `jobs.cleanup`；reindex slug 跨用户范围；
      平台「入队 + 执行」在 `test_job_platform.py`。
- [x] `tests/integration/test_job_cli.py`：list / `--all` / runs / show / run /
      cancel / retry；`status` 的 `running job=` 行。
- [x] `make check` 全绿（迁移 0011 与 0012 进测试库）。

### 4C.10 执行期并发互斥

- [x] worker 领取后、跑 handler 期间，对 `concurrency_key`（缺省 `name`）
      持有 session 级 advisory lock（`jobs/lock.py`）。
- [x] 未抢到锁：run 记 `skipped`，队列项回 pending，**不消耗 attempts**，
      `run_after += jobs.lock_retry_seconds`。
- [x] 旋钮：`jobs.reaper_interval_seconds`（周期 reaper）、
      `jobs.lock_retry_seconds`（锁冲突回队延迟）。

## 交付物

```text
src/meridian/core/job_registry.py
src/meridian/core/errors.py          UnknownJobError / JobConflictError / InvalidJobError
src/meridian/db/migrations/versions/0011_jobs.py
src/meridian/db/migrations/versions/0012_job_claim_index.py
src/meridian/db/models/jobs.py
src/meridian/domain/jobs/service.py
src/meridian/jobs/context.py
src/meridian/jobs/runtime.py
src/meridian/jobs/scheduler.py       重写为只入队
src/meridian/jobs/tasks/*.py         改签名并登记描述符
docs/adr/0006-jobs-platform.md
docs/plan/phase-04c-jobs-platform.md
docs/10-jobs.md                      W9 补人类可读说明
tests/unit/test_job_registry.py
tests/integration/test_job_platform.py
tests/integration/test_job_cli.py
```

`cli.py`、`jobs/settings.py`、`03-data-model.md`、`02-project-structure.md`、
Phase 6 / 4B / 9 计划对齐为变更而非本阶段一开始就新增。

## 验收标准

1. cron tick 与 `meridian jobs run occurrence_window` 走同一张 `job_queue`，
   跑完在 `job_runs` 留下 `succeeded`。
2. 执行中 `SIGKILL` 掉进程，重启后该 run 为 `interrupted`，队列项按退避重跑；
   `resumable` 任务从 checkpoint 继续。
3. 同一 `dedupe_key` 重复入队只留一条 pending。
4. 取消进行中的长任务，它在下一个 checkpoint 退出并记 `cancelled`。
5. `meridian restart` 入队 `system.restart`：run 先成功提交，再 SIGTERM；
   compose `restart: unless-stopped` 拉起后 `/ready` 不再报已处理的
   `pending_restart`。
6. 只有描述符、没有第二套 job 配置文件；改 `jobs.occurrence_window_hour`
   并 `--apply` 后，下次入队时刻已变。
7. `make check` 全绿。

## 不做

- HTTP `/api/v1/admin/jobs` 与 `/admin` 任务页（Phase 9）
- 独立 `meridian worker` 进程（队列设计不阻碍以后拆）
- Redis / Celery / 独立消息队列
- 跨进程配置推送、LISTEN/NOTIFY
- 让 APScheduler tick 继续直接执行任务（两套语义）
- Highlights 对账任务本体（4B 登记并挂上 `JobContext`）
- 外部同步任务本体（Phase 6）
