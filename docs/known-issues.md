# 已知问题与维护风险

本页区分已修复问题、仍成立的部署限制和可选质量改进。P1 表示发布前应阻断，P2 表示需要结合部署条件处理，P3 表示收益明确时再安排。条目只记录已由当前代码或测试确认的行为。

## 本轮已修复

| 问题 | 修复 | 回归验证 |
| --- | --- | --- |
| CalDAV 跨源重定向可能转发源站凭据 | 认证请求拒绝跨 origin 和 HTTPS 降级，保留初始私网地址及同源重定向。 | Basic、Digest、同源与 HTTPS 降级测试；`tests/unit/test_sync_client.py` 14 项通过。 |
| 离线查询可能把缓存窗口外范围当成完整数据 | 事件和待办查询先验证持久化快照覆盖整个请求范围。 | 缓存内、部分相交、窗口外及无界任务查询；`offlineRead.spec.ts` 6 项通过。 |
| 含资源的插件生成集合级联删除 / 恢复失败 | 级联写入使用系统任务身份，并恢复资源内容和同步状态。 | `tests/integration/test_collections.py` 覆盖资源墓碑、恢复、历史和同步变更。 |
| CI lint 的 autofix 可能掩盖提交问题 | CI 改用只读 `lint:check`；开发者修复命令仍独立可用。 | 人工构造可修复违规，检查失败且未改写文件；干净前端 lint 与 typecheck 通过。 |
| 并发创建相同 slug 可能返回未处理数据库异常 | 仅将 `uq_dav_collections_slug` 冲突映射为领域冲突，其他数据库错误继续抛出。 | PostgreSQL 集成测试模拟预查竞态，确认仅一条活动集合且事务保持可用。 |

## 潜在风险与部署限制

### P2 · CalDAV 和 ICS URL 由 Meridian 服务端访问

- **位置：** `src/meridian/domain/external_sources/service.py`、`src/meridian/sync/client.py`、`src/meridian/sync/ics_feed.py`。
- **依据：** 已认证用户可配置自己的外部源；服务端按配置连接地址。CalDAV 允许初始 URL 指向私网，ICS 抓取也允许一般私网与 IPv6 ULA，且 CalDAV 只拒绝跨源认证重定向，不做 DNS/IP egress 过滤。
- **影响：** 在允许不受信任用户自行配置源的托管部署中，用户可能借此访问 Meridian 网络可达的服务。此能力也支持自托管用户连接家庭或企业内网中的 CalDAV 服务。
- **处理决定：** 保留私网访问和跨源无凭据重定向能力，不做通用内网地址封禁。账号管理员应只向可信用户开放源配置；托管环境应通过网络出站策略限制服务端可达范围。部署网络若允许访问云元数据等敏感服务，需在网络层阻断。
- **验收边界：** 私网 CalDAV / ICS 保持可用；带凭据的跨源重定向不得携带凭据。对不可信用户开放 URL 配置的部署必须具备 egress 限制。本仓库不承诺防 DNS 重绑定或提供按租户的 SSRF 隔离。

### P2 · 提交后副作用没有持久化重试

- **位置：** `src/meridian/api/deps.py`、`src/meridian/domain/resources/service.py`、DAV / MCP 提交入口。
- **依据：** 数据库先提交，再运行进程内 after-commit hooks；队列会在执行前清空，首个 hook 异常会停止后续 hook。资源写入的 hook 当前主要发布进程内实时刷新通知，数据仍以数据库为准；设置 hook 还会更新运行时服务状态。
- **影响：** hook 抛错时请求可能报错但数据已提交。刷新通知丢失会延迟客户端更新；设置运行时 hook 失败可能使持久化设置与当前进程状态暂时不一致。数据库事务不会因此回滚。
- **处理决定：** 暂不引入通用 outbox，以免为可恢复的实时提示扩大架构范围。需要可靠最终执行的副作用应在对应功能中单独定义持久化重试策略；调用方遇到提交后错误时应先重读状态，不能假定操作未生效。
- **验收边界：** 当前不承诺 after-commit hook 的持久化投递或自动重试；核心数据写入仍由事务保证。

### P2 · 限流和 Widget 吊销缓存为进程内状态

- **位置：** `src/meridian/core/rate_limit.py`、`src/meridian/domain/widget_tokens/service.py`。
- **依据：** 登录限流器只支持单 uvicorn worker / asyncio event loop；Widget 验证缓存 TTL 为 60 秒，吊销只清除当前进程缓存。
- **影响：** 多 worker 或多实例会分散登录计数；其他进程最多可能在缓存过期前 60 秒接受已吊销的 Widget Token。
- **处理决定：** 保持现有单 worker 部署约束，不引入共享状态服务。多实例部署需在反向代理或平台层限制入口，且接受最多 60 秒的 Widget 撤销传播窗口；需要更强语义时再设计共享状态。
- **验收边界：** 部署文档须说明 worker 限制和撤销窗口；多 worker 下不承诺全局限流一致性。

### P2 · DAV 调试日志在显式开启时会保存个人数据正文

- **位置：** `src/meridian/dav/middleware.py`、`src/meridian/domain/dav_debug/service.py`、`docs/09-settings.md`。
- **依据：** 设置默认关闭；开启后记录请求和响应正文，单体截断上限 64 KiB。中间件只记录白名单头，不记录 Authorization / Cookie。接口使用管理员权限，且设置关闭时拒绝读取；每日清理按默认 7 天保留配置运行。现有单元测试覆盖关闭路径、截断和敏感头排除。
- **影响：** 开启调试时，日历与联系人内容可能进入数据库调试日志。
- **处理决定：** 作为 opt-in 运维能力保留，不进一步脱敏协议正文；排障完成后关闭，并按需要缩短保留期或立即清理。
- **验收边界：** 默认关闭、管理员可读、请求体截断、敏感头不落库；管理员需把正文视为个人数据处理。

### P2 · 插件代码在 Meridian 进程内运行

- **位置：** `src/meridian/plugins/loader.py`、[ADR 0013](adr/0013-plugin-runtime.md)。
- **依据：** 插件通过 importlib 导入并调用 `register()`；Plugin SDK scope 限制宿主 API 路由操作，不隔离插件 Python 代码的操作系统或进程权限。
- **影响：** 已安装插件代码拥有 Meridian 进程可访问的数据和操作系统权限。
- **处理决定：** 当前插件机制面向管理员主动安装的可信代码，不实现第三方不可信插件沙箱。来源核验与升级由实例管理员负责；若将来支持不可信插件，应另行设计隔离架构。
- **验收边界：** 插件 API 文档明确 SDK scope 不是沙箱，安装前应信任插件代码。

## 可选优化

### P3 · 覆盖率门禁未覆盖 API、同步和任务模块

- **位置：** `pyproject.toml`、`scripts/check-coverage.py`、`.gitlab-ci.yml`。
- **依据：** Coverage 排除了 `api/`、`sync/`、`jobs/`；门禁只对格式解析和资源写入模块设置阈值。
- **影响：** 这些模块的覆盖率变化不会触发阈值失败，但不能据此推断模块没有测试。
- **建议：** 后续优先为认证授权、同步失败恢复和任务生命周期等关键路径补充测试，再逐步纳入可维护的目录级阈值。
- **验收：** 被纳入模块的关键路径有可执行测试和明确阈值；排除项有可追溯理由。

## 已从缺陷记录确认的历史问题

只读日历覆盖层二次编辑曾触发 HTTP 500。`tests/integration/test_api_events.py` 中的 `test_readonly_second_patch_merges_overlay` 覆盖再次 PATCH；历史记录注明修复后 GitLab MR pipeline #368 成功。Issue 关闭状态和手工客户端复核状态尚未从仓库资料确认，见 [`bugs/archive/2026-11-28/`](bugs/archive/2026-11-28)。

本轮集合集成测试（18 项）及 `test_alembic_upgrade_downgrade_upgrade` 在临时 PostgreSQL 容器中通过，覆盖迁移完整升级、降级和再次升级；未连接生产数据库。
