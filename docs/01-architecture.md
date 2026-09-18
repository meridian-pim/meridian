# 01 · 整体架构

## 0. 当前阶段

第一版按**单用户**做完：一个人用、一份数据、一份产品配置。

`/app`、`/admin`、`/widget` 是三个前端布局，分开是为了日常使用和运维页面不搅在一起，
**不是**多租户权限模型，也不是两套配置。管理区里出现的旋钮（保留天数、Highlights 窗口、
对账时刻……）现在就是这个使用者的设置，进全局 `app_settings`。不要预先拆
「实例配置 vs 用户偏好」，也不要为「将来每人一份」加 `user_settings`。

数据行上保留 `user_id` / `is_admin`，DAV 路径继续校验 `{user}` 等于当前主体
（见 [`04-url-namespace.md`](04-url-namespace.md)）—— 这是适配层不变量，防止凭据串号，
不是在做多人产品。真要多人再用。

## 1. 分层与依赖方向

Meridian 采用严格单向依赖的四层结构。箭头方向即允许的 import 方向，反向 import 一律禁止。

```text
┌─────────────────────────────────────────────────────────────────────┐
│  L1  Interface Adapters  （协议 / 传输层）                            │
│                                                                     │
│   dav/webdav   dav/caldav   dav/carddav   dav/compat                │
│   api/v1       mcp/         web/                                    │
│                                                                     │
│   职责：认证、协议解析（XML / JSON）、状态码、序列化                     │
│   禁止：SQL、ORM 模型、业务规则                                        │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ 只调用 service 的公开方法
                                ▼
┌─────────────────────────────────────────────────────────────────────┐
│  L2  Domain Layer  （业务规则唯一所在地）                              │
│                                                                     │
│   domain/resources      ← 统一写入管线，全系统最核心的模块              │
│   domain/collections    domain/calendars   domain/events            │
│   domain/tasks          domain/contacts    domain/tags              │
│   domain/history        domain/search      domain/highlights        │
│   domain/sync_journal   domain/app_settings   domain/jobs           │
│                                                                     │
│   职责：事务边界、不变量、权限、编排                                    │
│   禁止：import fastapi / lxml / starlette，禁止感知 HTTP               │
└──────────────┬────────────────────────────────┬─────────────────────┘
               │                                │
               ▼                                ▼
┌──────────────────────────────┐  ┌──────────────────────────────────┐
│  L3a  Format Layer           │  │  L3b  Repository Layer           │
│                              │  │                                  │
│   formats/ical               │  │   domain/*/repository.py         │
│   formats/vcard              │  │                                  │
│                              │  │   职责：SQL / ORM 查询            │
│   纯函数：bytes ⇄ 领域对象     │  │   禁止：业务规则、提交事务         │
│   零 IO、零数据库、可完全单测   │  │                                  │
└──────────────────────────────┘  └────────────────┬─────────────────┘
                                                   ▼
                            ┌──────────────────────────────────────┐
                            │  L4  Persistence                     │
                            │   db/models   db/session   Alembic   │
                            │            PostgreSQL                │
                            └──────────────────────────────────────┘
```

`core/`（配置、日志、异常、时钟、密码哈希）是横切模块，任何层都可以 import，
但它自己不允许 import 其它任何层。

### 依赖规则（由 lint 与 code review 强制）

| 规则 | 理由 |
|---|---|
| L1 不得出现 `from meridian.db` | 任何入口绕过领域层就会产生"不同入口不同行为"，这是现有 PHP 方案最大的问题 |
| L2 不得出现 `fastapi` / `starlette` / `lxml` | 领域服务必须能在没有 HTTP 的情况下被 MCP、后台任务、测试直接调用 |
| L3a 不得出现 `sqlalchemy` / `httpx` | 解析层是纯函数，必须做到给一段 `.ics` 就能断言输出 |
| 跨领域调用只能 `service → service` | 禁止 A 领域直接读 B 领域的 repository，否则不变量会被绕过 |
| 只有 L2 能开启 / 提交事务 | 事务边界必须与业务操作边界一致 |

> `ban-relative-imports = "all"` 已在 `pyproject.toml` 的 ruff 配置里打开，
> 所有 import 均为绝对路径，便于用 grep 审计上述规则。

## 2. 统一写入管线（Unified Write Pipeline）

这是整个系统最重要的设计。**所有**写操作 —— 无论来自 iPad 的 CalDAV `PUT`、Web UI 的
REST 调用、Hermes 的 MCP 工具，还是外部日历同步任务 —— 都必须走同一条管线，
实现在 `domain/resources/service.py` 中。
本管线只覆盖日历 / 联系人互操作资源；WebUI 专属功能走 sidecar 领域，见
[ADR 0012](adr/0012-sidecar-webui-domains.md)。

```text
入口:  CalDAV PUT │ CardDAV PUT │ REST │ MCP │ External Sync │ Highlights Job
                  └──────────────┴──────┴─────┴──────────────┴────────┘
                                        │
                                        ▼
              ResourceService.put() / delete() / restore()
                                        │
   ┌────────────────────────────────────┴────────────────────────────────┐
   │  单个数据库事务                                                       │
   │                                                                     │
   │   1. 加载 collection，校验可写性（external / generated 为只读；派生任务可走系统通道） │
   │   2. 加载现有 resource（含 tombstone），行级锁 FOR UPDATE             │
   │   3. 校验前置条件：If-Match / If-None-Match → 412 / 428              │
   │   4. 解析原始数据（formats 层），结构校验 → 400 / 415                 │
   │   5. Compat 合并：把客户端未回传的高级字段从旧版本合并回来              │
   │   6. 计算 content_hash = SHA-256(canonical bytes)                    │
   │      · 若与当前版本一致 → 幂等短路，只更新 etag 不写历史                │
   │   7. UPSERT dav_resources（raw_data 为权威数据）                     │
   │   8. 重建投影：calendar_index / calendar_occurrences /                │
   │      contact_index / contact_* / resource_tags                      │
   │   9. 追加 resource_versions（历史版本，version_no += 1）              │
   │  10. 追加 collection_changes（同步日志，collection.sync_seq += 1）    │
   │  11. 登记派生副作用（重算 Highlights 等），事务提交后执行               │
   │                                                                     │
   └─────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
                          返回 etag + sync_seq + 投影结果
```

由此得到的性质：

- 历史版本与同步日志**不可能**遗漏，因为它们和数据写入在同一事务里；
- 幂等：客户端重传同一份内容不会污染历史，也不会推高 sync-token 造成全体客户端重新同步；
- 任何新入口只要调用 `ResourceService`，就自动获得 ETag、历史、软删除、同步日志、投影五项能力；
- 只读日历覆盖层 **不** 走 `ResourceService.put`，见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。

### 读路径

读路径可以直接查投影表以获得性能，但有一条硬约束：

> **原文视图返回给 DAV 客户端的字节，必须来自 `dav_resources.raw_data`，绝不允许由投影表反向拼装。**
> **覆盖后视图**（DAV 凭据 `show_original=false`）返回 `raw_data` + sidecar 覆盖层的合成 ICS，
> 合成结果不得写回存储。见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。

投影表只服务于 Web UI、REST、MCP 和搜索。覆盖层是另一张 sidecar 表，不进投影、不能靠 `reindex` 重建。

## 3. 三个数据来源

`source_type` 贯穿 collection 与 resource 两级，是权限与只读判定的唯一依据：

| source_type | 含义 | 可写入口 | 例子 |
|---|---|---|---|
| `local` | 用户自己的数据 | 全部 | 主日历 `Calendar`、通讯录 |
| `external` | 外部 CalDAV 单向镜像 | 仅同步任务 | `External - School` |
| `generated` | 系统按规则派生 | 仅派生任务 | `Highlights` |

`external` 与 `generated` 的 collection **原文** 在 CalDAV、REST、MCP、Web UI 中一律只读
（`ResourceService` 用户通道仍 `assert_writable`）。用户改显示走 sidecar 覆盖层
（[ADR 0014](adr/0014-readonly-calendar-overlay.md)），不写 `raw_data`、不推高原集合 `sync_seq`。
「复制到我的日历」仍可用：复制后生成新的本地 UID，与来源彻底解耦。

## 4. Full DAV 与 Compat DAV

两套 DAV 视图操作同一份底层数据，区别只在**投影与合并策略**：

```text
                        dav_resources.raw_data
                                  │
                 ┌────────────────┴────────────────┐
                 │                                 │
         /dav/  Full View                  /compat/  Compat View
                 │                                 │
      原样输出，保留全部字段            输出保守子集（SUMMARY / DTSTART /
      CATEGORIES / X-* / VALARM        DTEND / DUE / STATUS / 基础 RRULE …）
      RECURRENCE-ID / VTIMEZONE                    │
                 │                                 │
        PUT 直接采纳                    PUT 时把未回传的高级字段
                 │                      从旧版本合并回来（不删除）
                 │                                 │
        Apple / KDE / Thunderbird          能力较弱或行为异常的客户端
```

核心实现点在管线第 5 步：Compat 视图的 `PUT` 走 **field-level merge**，而不是整体替换。
因此 Compat DAV 是"受控的兼容投影"，不是第二份数据。

具体客户端差异通过 Client Profile（`apple` / `korganizer` / `android_generic` / `legacy`）
按 `User-Agent` 匹配，Profile 只允许影响输出投影和请求容错，**不允许影响存储内容**。

## 5. 进程内组成

第一阶段单容器、单 uvicorn worker：

```text
┌──────────────────────── meridian container ────────────────────────┐
│                                                                    │
│   uvicorn (1 worker)                                               │
│   ├── FastAPI app                                                  │
│   │   ├── /dav/*      Full DAV router                              │
│   │   ├── /compat/*   Compat DAV router                            │
│   │   ├── /api/v1/*   REST                                         │
│   │   ├── /mcp        MCP (Streamable HTTP)                        │
│   │   └── /app /admin /widget   三个布局；第一版同一使用者都进     │
│   │                                                                │
│   ├── APScheduler（同进程 asyncio）：cron tick 只入队               │
│   └── 进程内 worker：FOR UPDATE SKIP LOCKED 从 job_queue 领取      │
└────────────────────────────────┬───────────────────────────────────┘
                                 │ TCP (asyncpg)
                                 ▼
                    PostgreSQL（权威数据 + 任务队列 job_queue / job_runs）
```

队列就是 PostgreSQL 表，不另起 Redis / Celery。cron、CLI、`on_change` 都只入队；
执行统一由 worker 领取。详见 [10-jobs.md](10-jobs.md) 与
[ADR 0006](adr/0006-jobs-platform.md)。

单 worker 是第一版部署形态。多进程领取靠 `FOR UPDATE SKIP LOCKED`；
`reschedule_jobs` 仍只改本进程 APScheduler。不要引入 Redis 或 Celery。
产品旋钮不进 env：每个 HTTP 请求与每个 job tick 从 `RuntimeSettings` 取当前快照，
见 [09-settings.md](09-settings.md)。

第一阶段明确不引入：Redis、Elasticsearch、Celery、独立消息队列、微服务。

## 6. 技术选型与用途

| 组件 | 选型 | 在本项目中的用途 |
|---|---|---|
| Web 框架 | FastAPI + Starlette | REST / DAV 路由；DAV 的非标准方法用自定义 route class 注册 |
| ASGI | uvicorn[standard] | 单 worker 运行 |
| ORM | SQLAlchemy 2.x（async） | 模型与查询，全异步 |
| 驱动 | asyncpg | PostgreSQL 异步驱动 |
| 迁移 | Alembic | 版本化 schema |
| 配置 | pydantic-settings + `app_settings` 注册表 | 环境/密钥走 env；产品行为走数据库，见 [ADR 0004](adr/0004-two-tier-settings.md) |
| iCalendar | icalendar + python-dateutil | 解析 / 序列化 / RRULE 展开 |
| vCard | vobject | vCard 3.0 与 4.0 |
| XML | lxml | WebDAV multistatus 构造与 REPORT 请求解析（命名空间处理必需） |
| HTTP 客户端 | httpx | 外部 CalDAV 同步 |
| 密码 | argon2-cffi | 用户与 DAV 应用密码哈希 |
| 日志 | structlog | 结构化日志，DAV 请求可完整留痕 |
| 调度 | APScheduler + PostgreSQL 队列 | cron 只入队；进程内 worker 执行。见 [ADR 0006](adr/0006-jobs-platform.md) |
| MCP | 官方 `mcp` SDK | 作为独立 Adapter 挂在 `/mcp` |
| 搜索 | PostgreSQL FTS + GIN + pg_trgm | 不引入外部搜索引擎 |
| 前端 | Vue 3 + TS + Vite + Tailwind + Pinia | 单项目三布局 |

## 7. 关键架构风险与对策

| 风险 | 表现 | 对策 |
|---|---|---|
| Apple 客户端对 PROPFIND 响应极度敏感 | 账户能添加但日历不显示，或反复重新同步 | 尽早拿真机测试；`tests/fixtures/dav_requests/` 保存真实抓包做回归 |
| 重复事件语义复杂 | 修改单个实例后整条 RRULE 被破坏 | 严格坚持 1 UID = 1 DAV Resource（master + overrides），occurrence 表只做索引 |
| 投影与原始数据漂移 | Web UI 显示与客户端不一致 | 投影必须可从 `raw_data` 幂等重建；提供 `meridian reindex` 命令并在 CI 中断言重建结果一致 |
| sync-token 序号出现空洞 | 客户端漏掉变更 | 用 collection 级计数器在事务内 `sync_seq + 1`，不用全局 sequence |
| 时区处理错误 | 全天事件偏移一天、跨时区会议错位 | 时间模型显式区分 date / floating / zoned / utc，禁止裸 `datetime.now()`（ruff `DTZ` 规则已开启） |
| Compat 合并把数据吃掉 | 客户端一次同步后 CATEGORIES 全丢 | 合并逻辑纯函数化并覆盖单测；历史版本兜底可回滚 |
