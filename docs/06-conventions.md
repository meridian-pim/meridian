# 06 · 开发约定

## 1. Python 代码

- Python 3.13，全异步。同步阻塞调用（文件 IO、`requests`、CPU 密集解析）
  必须用 `asyncio.to_thread` 包起来，不允许直接在事件循环里跑。
- 全量类型标注，mypy `strict` 必须通过。第三方库缺 stub 的在 `pyproject.toml`
  的 `[[tool.mypy.overrides]]` 里单独放行，不用 `# type: ignore` 散落各处。
- 绝对导入，ruff 已禁用相对导入。
- 禁止 `print`（ruff `T20`）；日志一律走 `structlog`。不要并行再搞一套
  logger（loguru、应用内文件轮转等）；进程错误入库也挂在同一管道上
  （[ADR 0016](adr/0016-error-log-store.md)）。
- 禁止裸 `datetime.now()`（ruff `DTZ`）；用 `core/clock.py`。
- 异常：领域层抛 `core/errors.py` 中的领域异常，由各 adapter 翻译成
  HTTP 状态码 / DAV 错误 XML / MCP 错误。领域层不许 `raise HTTPException`。
- 每个 `domain/*/service.py` 的公开方法都要写 docstring，说明**事务边界**与
  **会触发哪些副作用**（历史、同步日志、派生任务）。

### 数据库访问

- 一个 HTTP 请求 = 一个 session = 一个事务。session 由 `api/deps.py`
  或 `dav` 的等价依赖提供。
- Service 方法接收 session，不自己创建。事务的 commit 由最外层的依赖完成，
  service 内部只用 `flush()` 与嵌套 `begin_nested()`。
- 禁止在 service 里做 N+1 查询；跨表加载用 `selectinload`。
- 禁止 `sessionmaker(expire_on_commit=True)` 默认行为带来的隐式刷新，
  统一设 `expire_on_commit=False`。

## 2. 测试

| 层 | marker | 依赖 | 目标 |
|---|---|---|---|
| `tests/unit` | `unit` | 无 | formats 解析、时间模型、recurrence、merge、etag、tag 语法 |
| `tests/integration` | `integration` | PostgreSQL | 写入管线不变量、repository、REST、MCP、外部同步 |
| `tests/dav` | `dav` | PostgreSQL | 协议一致性，按 RFC 条款组织 |

规则：

- **Phase 0–2 期间，测试先行。** [产品定义](00-product.md)明确要求"此阶段优先完成单元测试，
  不急于开发 UI"。DAV 的正确性无法靠手点验证。
- 每个真机上发现的兼容问题，必须在 `tests/fixtures/` 留一份抓包样本 +
  一个回归测试，然后才允许修代码。
- 集成测试用真实 PostgreSQL（`docker-compose.dev.yml` 提供），
  **不用** SQLite 替身 —— 我们重度依赖 `tsvector`、`tstzrange`、`JSONB`、
  部分唯一索引，SQLite 上通过的测试没有意义。
- 每个测试在独立事务里跑并在结束时回滚，schema 由 Alembic 迁移建立一次。
- 关键不变量必须有专门的测试：
  - `reindex` 幂等（重建投影前后完全一致）；
  - `collection_changes.seq` 无空洞且严格递增；
  - 相同内容重复 PUT 不产生新版本、不推高 sync_seq；
  - Compat 合并不丢失任何未暴露字段；
  - 全天事件往返 `PUT` → `GET` 后字节等价。

## 3. 提交与分支

- 分支：`main` 保持可运行。功能分支 `feat/<phase>-<简述>`，如 `feat/p1-propfind`。
- 提交信息用 Conventional Commits：

```text
feat(caldav): implement sync-collection REPORT
fix(ical): keep exclusive DTEND semantics for all-day events
docs(plan): split phase 2 into checkable tasks
chore(deps): bump icalendar to 7.2.2
test(dav): add iOS 18 PROPFIND regression fixture
```

- scope 用模块名：`caldav` `carddav` `webdav` `ical` `vcard` `domain` `rest` `mcp`
  `sync` `web` `db` `deps` `plan`。
- 当前执行阶段完成后更新 `docs/08-roadmap.md` 和对应计划。已归档的历史计划不再作为当前状态清单；需要恢复旧工作时先核对源码、测试和配置。
- 推翻既有设计决策时，在 `docs/adr/` 新增一条 ADR，不要直接改旧文档正文
  —— 要留下"为什么改"的痕迹。

## 4. 前端

视觉与交互的完整规范见 [11-ui-design.md](11-ui-design.md)，选型理由见
[ADR 0010](adr/0010-frontend-component-library.md)。写页面前先读那两份。

- Vue 3 `<script setup lang="ts">`，Composition API，不用 Options API。
- Pinia store 一个领域一个文件，命名 `use<名>Store`。Pinia 只放 UI 偏好与
  登录身份；服务端数据走 `@tanstack/vue-query`，不进 Pinia、不进 localStorage。
- 所有服务端交互经 `src/api/`，组件里不出现 `fetch` / `axios`。
- REST 的 TypeScript 类型从后端 OpenAPI 生成（`make gen-types`），不手写。
- **不自造设计系统**：控件用 shadcn-vue（源码落在 `src/components/ui/`，
  只由 CLI 生成），日历用 FullCalendar。自研组件按领域放
  `components/{shell,common,form,calendar,tasks,contacts,history,admin,widget}/`，
  不要混进 `components/ui/`。Tailwind 仍然优先于自定义 CSS。
- 设计 token 集中在 `src/styles/main.css`，组件里不写魔法数字与任意值
  （`p-[13px]`、`z-[9999]` 之类）。
- 组件里不出现裸中文字符串，一律走 `vue-i18n` 的 `t()`。
- `/widget` 的组件不允许 import `/app` 的组件 —— 它必须能独立瘦身。
  看板契约与隔离细则见 [12-widget-ui.md](12-widget-ui.md)。
- `/app` 与 `/admin` 只是布局分区。第一版同一使用者两边都进；
  不要在 `/app` 再做一套与 `app_settings` 平行的「用户配置」。

## 5. 配置

分层按**消费时机**，不按「像不像产品」。[ADR 0004](adr/0004-two-tier-settings.md)
定了 env vs 注册表；[ADR 0007](adr/0007-hot-reload-and-restart.md) 补充：
原先一次性消费的键里，能热重载的进注册表，只有鸡生蛋的留 env，换连接池的
标 `restart_required`。清单见 [09-settings.md](09-settings.md)。

- **Tier 0**（bootstrap）：`DATABASE_URL`、`APP_SECRET`、
  `AUTO_MIGRATE`、`RESTART_STRATEGY`、可选 `DEV_WATERMARK`，经
  `core/config.py` 加载。改完必须重启。清单与注释见 `.env.example`。
  [ADR 0008](adr/0008-mcp-token-auth.md) 把 `MCP_SECRET` 从本层拿掉，
  MCP 鉴权改走哈希 token 表。
- **Tier 1.5**（注册表 + `restart_required`）：连接池。写库后当前进程仍按
  启动指纹跑，`GET /ready` 列出 `pending_restart`；优雅 SIGTERM 后由
  compose `restart: unless-stopped` 拉起才换引擎。
- **Tier 2**（热重载）：`app_settings` + 各模块描述符，每个请求 / 每个
  job tick 重新读。部分键带 `on_change`（`--apply` 才立刻跑动作）。
- 进程旗标 `SCHEDULER_ENABLED` 可留在 bootstrap `Settings` 上（测试用，
  让某个 worker 拒绝跑 job），不是产品旋钮，不进 `.env.example`。
- 新增 Tier 0 项必须同时更新 `.env.example`；新增注册表项必须加描述符
  并更新 `docs/09-settings.md`。
- 实例注册表全局一份，不为每个用户复制。不要给 `app_settings` 加 `user_id`，
  也不要把管理区里的实例项预先分类成「用户偏好」。用户时区等继续在 `users` 行。
- 代码里不允许出现除 `Settings` 之外的 `os.environ` 读取。
- 密钥不进镜像、不进仓库；`APP_SECRET` 缺失时应用应拒绝启动而不是用默认值。
  MCP 鉴权不走环境变量，见 [ADR 0008](adr/0008-mcp-token-auth.md)。

## 6. 文档

- `docs/00-product.md` 保存产品定义与较早的整体方案，其中部分阶段、设置和接口细节已被后续实现或 ADR 更新。涉及当前功能状态时以 `docs/current-state.md`、源码和测试为准；修改产品边界或架构决定时更新产品文档并保留 ADR 沿革。
- 仓库根目录 `README.md` 是配置、启动与测试的入口，随当前阶段更新。
- `docs/01`–`07` 是工程约定，随实现演进但要保持准确。
- `docs/plan/` 只放当前活跃计划。已完成计划移入 `docs/archive/plans/`，保留为实施历史并更新索引。
