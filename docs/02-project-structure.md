# 02 · 项目结构

## 1. 仓库顶层

```text
Meridian/
├── README.md                  快速开始（配置、启动、测试）
├── docs/                      产品定义、工程文档与开发计划
├── pyproject.toml             Python 项目定义 + ruff / mypy / pytest 配置
├── uv.lock                    锁定的依赖版本（提交进仓库）
├── .python-version            3.13
├── .env.example               全部环境变量的示例与说明
├── .gitignore
├── .pre-commit-config.yaml
├── Makefile                   开发常用命令入口（含 `make start`）
├── alembic.ini
├── Dockerfile                 多阶段：前端构建 → Python 运行时
├── docker-compose.yml         生产部署（连接外部 PostgreSQL）
├── docker-compose.dev.yml     本地开发用的一次性 PostgreSQL
├── docker-compose.local.yml   本地一键 overlay：应用连 Compose 内的 postgres
├── src/meridian/              后端应用
├── frontend/                  Vue 3 单项目（三布局）
├── tests/                     后端测试
├── deploy/                    部署相关配置样例（反向代理等）
└── scripts/                   运维与开发脚本
```

采用 `src/` 布局：测试永远针对已安装的包运行，避免"本地能跑、装进容器就报 ImportError"。

## 2. 后端 `src/meridian/`

```text
src/meridian/
├── __init__.py
├── __main__.py                python -m meridian
├── cli.py                     serve / migrate / reindex / create-user / create-dav-password / mcp-token / config / jobs / external rekey / status / restart
├── main.py                    create_app()：装配路由、中间件、生命周期
│
├── core/                      横切关注点（不依赖其它层）
│   ├── config.py              Settings（pydantic-settings，Tier 1：env）
│   ├── settings_registry.py   SettingDescriptor 与中央注册表
│   ├── job_registry.py        JobDescriptor 与任务注册表（不含执行）
│   ├── logging.py             structlog 配置 + request_id
│   ├── errors.py              领域异常基类（PreconditionFailed / NotFound / ReadOnly …）
│   ├── clock.py               可注入时钟，禁止散落 datetime.now()
│   ├── hashing.py             content_hash / etag 计算
│   ├── passwords.py           argon2 哈希与校验
│   └── ids.py                 UID / href / slug 生成
│
├── db/
│   ├── base.py                DeclarativeBase + 命名约定 + 通用 Mixin
│   ├── session.py             async engine、sessionmaker、事务上下文管理器
│   ├── bootstrap.py           启动预检：空库 migrate，不完整则退出
│   ├── migrate.py             Alembic upgrade / downgrade 封装
│   ├── types.py               自定义类型（ICalTimeType 枚举等）
│   ├── models/                ORM 模型，一个文件一组表
│   │   ├── user.py
│   │   ├── collection.py      dav_collections
│   │   ├── resource.py        dav_resources
│   │   ├── calendar_index.py  calendar_index / calendar_occurrences
│   │   ├── contact_index.py   contact_index / emails / phones / dates
│   │   ├── tag.py             tags / resource_tags
│   │   ├── version.py         resource_versions
│   │   ├── sync.py            collection_changes
│   │   ├── external.py        external_sources / external_collections
│   │   ├── audit.py           audit_log
│   │   ├── app_settings.py    运行时配置覆盖（Phase 4A）
│   │   ├── jobs.py            job_queue / job_runs（Phase 4C）
│   │   ├── mcp_token.py       mcp_tokens（Phase 7）
│   │   └── idempotency.py     idempotency_keys（Phase 7）
│   └── migrations/            Alembic（env.py 为 async 版本）
│       └── versions/          0001–0019
│
├── formats/                   纯函数解析层：bytes ⇄ 领域对象，零 IO
│   ├── ical/
│   │   ├── parse.py           raw_ical → ParsedCalendarObject
│   │   ├── serialize.py       写回时的规范化输出
│   │   ├── timemodel.py       DATE / FLOATING / ZONED / UTC 判定与归一化
│   │   ├── recurrence.py      RRULE / RDATE / EXDATE 展开
│   │   ├── merge.py           Compat 视图的字段级合并
│   │   ├── canonical.py       用于 content_hash 的规范化字节
│   │   └── build.py           从结构化字段构造 VCALENDAR（Highlights 等）
│   └── vcard/
│       ├── parse.py           raw_vcard → ParsedContact（含未知 X-* 保留）
│       ├── serialize.py
│       ├── version.py         vCard 3.0 ⇄ 4.0 转换
│       └── merge.py
│
├── domain/                    业务规则唯一所在地
│   ├── resources/             ★ 统一写入管线（put / delete / restore）
│   ├── collections/           collection CRUD、发现、默认集初始化
│   ├── calendars/             日历级策略（默认日历、颜色、supported-component）
│   ├── events/                VEVENT 视图与查询
│   ├── tasks/                 VTODO 视图与查询
│   ├── contacts/              联系人模型、自定义字段
│   ├── tags/                  CATEGORIES ⇄ tags 双向映射、#tag 语法解析
│   ├── history/               版本列表与回滚
│   ├── search/                统一 Search Service（Web UI 与 MCP 共用）
│   ├── highlights/            系统派生日历（生日 / 纪念日等）
│   ├── external_sources/      外部 CalDAV 源 CRUD、退避、集合对账
│   ├── dav_import/            一次性 CalDAV → 本地可写导入（凭据不落库）
│   ├── app_settings/          运行时配置读写与 on_change
│   ├── jobs/                  JobService（入队 / 领取 / 心跳 / 取消）
│   ├── mcp_tokens/            MCP Bearer token 签发 / 校验 / 吊销
│   ├── idempotency/           client_token 幂等认领
│   └── sync_journal/          collection_changes 与 sync-token 编解码
│
├── dav/
│   ├── router.py              /dav 与 /compat 的路由装配
│   ├── methods.py             注册 PROPFIND / REPORT / MKCALENDAR 等非标准方法
│   ├── auth.py                DAV 独立认证（Basic over HTTPS + 应用密码）
│   ├── errors.py              领域异常 → DAV 状态码与错误 XML
│   ├── webdav/                XML 命名空间、multistatus 构造、属性注册表、principal
│   ├── caldav/                discovery / query / multiget / sync-collection / MKCALENDAR
│   ├── carddav/               addressbook 版本
│   └── compat/                Compat 视图与 Client Profile
│
├── api/
│   ├── deps.py                FastAPI 依赖（当前用户、session、service 工厂）
│   └── v1/                    setup / auth / calendars / events / tasks / contacts / tags /
│                              search / highlights / widget / history / external_sources /
│                              dav_import / import_export / plugins / admin_plugins / admin
│
├── mcp/
│   ├── server.py              MCPServer + Streamable HTTP，挂到 /mcp
│   ├── auth.py                Bearer 守卫、限速、写闸、审计
│   ├── context.py             principal ContextVar 与 session
│   ├── errors.py              领域异常 → ToolError
│   ├── timeparse.py           today / ISO → 带时区绝对区间
│   ├── serialize.py           摘要 / detail 两档输出
│   ├── limits.py              default_limit / max_limit 钳制
│   ├── settings.py            mcp.* 注册表键
│   └── tools/
│       ├── calendars.py       calendar_list
│       ├── events.py          event_*（search / get / create / update / delete / restore / history）
│       ├── todos.py           todo_*（含 complete）
│       ├── contacts.py        contact_*
│       └── misc.py            highlights / search / tag_list
│
├── sync/
│   ├── client.py              最小 CalDAV 客户端（httpx）
│   ├── multistatus.py         207 Multi-Status 解析
│   ├── discovery.py           远端 principal / home-set 发现
│   ├── engine.py              sync-token 增量 + ETag fallback
│   ├── credentials.py         外部凭证加解密（HKDF + AES-GCM）
│   └── settings.py            sync.* 描述符
│
├── jobs/
│   ├── scheduler.py           APScheduler cron / interval 只入队
│   ├── runtime.py             进程内 worker（SKIP LOCKED 领取）
│   ├── context.py             JobContext
│   ├── handlers.py            可执行体登记（与 JobDescriptor 分开）
│   ├── lock.py                cron / interval tick 的 advisory lock（防重复入队）
│   ├── restart.py             RESTART_STRATEGY：SIGTERM / touch / disabled
│   ├── settings.py            jobs.* / scheduler.* 描述符
│   └── tasks/                 cleanup、occurrence_window、highlights、restart、reindex、external_sync
│
├── plugins/
│   ├── loader.py              一等目录 + MERIDIAN_PLUGINS_DIR；id = 子目录名
│   ├── context.py             PluginContext 只收集登记，不挂 FastAPI / MCP
│   ├── mount.py               把 jobs / REST / MCP 接到宿主
│   ├── search.py              search / live kind
│   ├── sdk.py                 宿主 SDK（内置 example 不调用）
│   └── example/               内置 kitchen-sink（id=`example`）
│
└── web/
    ├── static.py              Vue 构建产物挂载与 SPA fallback
    └── dist/                  构建产物（.gitignore，由 Dockerfile 生成）
```

### 领域模块的标准内部结构

每个 `domain/<name>/` 目录通常是四个文件，便于定位与审计：

```text
domain/<name>/
├── __init__.py
├── schemas.py        DTO / 值对象（dataclass 或 pydantic，不是 ORM 模型）
├── repository.py     该领域的 SQL / ORM 查询，不含业务规则
└── service.py        业务规则、事务边界，唯一对外接口
```

没有 `settings.py` 的包，`__init__.py` 仍只 re-export `service` 与 `schemas`，
让「L1 不许碰 repository」在 import 层面有摩擦力。

有 `settings.py` 的包（以及 `jobs`）的 `__init__.py` **只留模块文档，禁止再导出
service**。描述符在导入期 `register()`，若 `__init__` 再拉 `service`，会和
`settings.py` / `runtime` 互相拖进循环。调用方写
`from meridian.domain.<name>.service import ...`。

## 3. 前端 `frontend/`

单个 Vite 项目，三个布局共享组件、状态与 API 客户端，构建为一份产物。

```text
frontend/
├── package.json
├── vite.config.ts             dev proxy → 后端；构建输出到 ../src/meridian/web/dist
├── tsconfig.json
├── index.html
└── src/
    ├── main.ts
    ├── router/
    │   ├── index.ts           /login · /setup · /app · /admin · /widget
    │   ├── app.routes.ts
    │   ├── admin.routes.ts
    │   └── widget.routes.ts
    ├── layouts/
    │   ├── AppLayout.vue      用户侧：侧边栏 + 顶栏 + 全局搜索
    │   ├── AdminLayout.vue    管理侧
    │   └── WidgetLayout.vue   响应式今日看板外壳（容器查询），无侧边栏 / 无顶栏导航
    ├── views/
    │   ├── LoginView.vue
    │   ├── SetupView.vue      首次向导（一页两段）
    │   ├── ForbiddenView.vue
    │   ├── app/               calendar / tasks / contacts / search / trash
    │   ├── admin/             system / users / dav / external-sync / history / debug
    │   └── widget/            TodayView.vue
    ├── components/
    │   ├── calendar/          MonthGrid / WeekGrid / DayView / AgendaList / EventDialog
    │   ├── tasks/
    │   ├── contacts/
    │   ├── history/           VersionTimeline / DiffView
    │   ├── ui/                基础组件
    │   └── widget/            仅 Widget 用（禁止 import /app 组件与重 UI）
    ├── stores/                Pinia：auth / calendars / events / tasks / contacts / tags / ui
    ├── api/                   REST 客户端（按 /api/v1 资源分文件）+ 生成的类型
    ├── composables/
    └── styles/
```

`/widget` 是独立布局与独立视图，**不是把用户侧 UI 缩放**，也不是只服务 400×300。
实现以 [ADR 0011](adr/0011-widget-dashboard-and-url-token.md) 与
[12-widget-ui.md](12-widget-ui.md) 为准（产品文档第二十六节 ASCII 已由该 ADR
取代，产品文件本身冻结）。
`/app` 与 `/admin` 同样是布局分区：第一版同一使用者两边都进，不要做成多租户两套后台。

## 4. 测试 `tests/`

```text
tests/
├── conftest.py            全局 fixture：settings、db、事务回滚、http client
├── factories.py           测试数据构造
├── unit/                  纯逻辑：formats、时间模型、recurrence、merge、tag 解析、etag
├── integration/           需要 PostgreSQL：repository、写入管线、REST、MCP、外部同步
├── dav/                   协议一致性：discovery / PROPFIND / REPORT / sync-collection / ETag
└── fixtures/
    ├── ics/               真实客户端产出的 .ics 样本
    ├── vcf/               真实客户端产出的 .vcf 样本
    └── dav_requests/      真机抓包的请求 / 响应 XML，用于回归
```

测试分层与 `pyproject.toml` 中的 pytest marker（`unit` / `integration` / `dav` / `slow`）一致，
本地可以只跑 `unit` 快速反馈。

`tests/fixtures/` 会随项目推进不断变厚，它是 Apple 兼容性的主要资产：
每修一个真机上发现的兼容问题，就在这里留一份样本，防止回归。

## 5. 其它目录

```text
scripts/
├── backup.sh              pg_dump 备份
├── check-coverage.py      覆盖率门槛
├── dump-openapi.py        从应用对象导出 OpenAPI（不连库）
├── gen-api-types.sh       生成 frontend/src/api/generated/schema.d.ts
├── import_ics.py          导入 ICS
└── seed.py                灌入演示数据（不是新实例默认账号）

deploy/
├── caddy/Caddyfile        反向代理样例（含 /.well-known 重定向）
└── nginx/meridian.conf    同上

docs/
├── 00-product.md          产品定义与总计划书
├── 01..11-*.md            工程文档（含 09-settings、10-jobs、11-ui-design）
├── plan/                  阶段任务清单
└── adr/                   架构决策记录
```

## 6. 命名约定速查

| 对象 | 约定 | 示例 |
|---|---|---|
| Python 包 / 模块 | `snake_case` | `highlights` |
| 数据库表 | 复数 `snake_case` | `dav_resources` |
| 数据库索引 | `ix_<表>_<列>` | `ix_dav_resources_collection_id` |
| 唯一约束 | `uq_<表>_<列>` | `uq_dav_resources_collection_href` |
| Alembic 版本 | `<序号>_<简述>` | `0003_add_calendar_occurrences` |
| 领域异常 | `<名词>Error` | `PreconditionFailedError` |
| Vue 组件 | `PascalCase.vue` | `EventDialog.vue` |
| Pinia store | `use<名>Store` | `useCalendarsStore` |
| REST 路径 | 复数、kebab-case | `/api/v1/external-sources` |
| MCP 工具 | `<域>_<动作>` | `event_search` |
