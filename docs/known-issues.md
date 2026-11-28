# 后续代码与架构审查事项

本清单记录源码审查发现的风险和需要确认的设计约束，不表示这些事项都已被验证为可利用漏洞。后续处理应单独复现、评估影响并建立变更计划。

## 工程检查状态

- 2026-11-29 已修复严格 Mypy、前端类型检查、离线 E2E 文件语法和 Oxlint 发现的问题；Ruff、Mypy、Vue/TypeScript、Oxlint 与 ESLint 当前检查通过。
- `npm exec -- prettier --check src/ e2e/` 仍报告大量既有格式差异，涉及未修改文件和生成的 OpenAPI 类型。本次只格式化本次修改的文件，避免批量改写无关文件或改变生成物；该命令不属于当前 CI 检查步骤。
- 数据库迁移往返测试已增加 `0039` 的降级检查，但当前环境缺少 `DATABASE_URL` 与 `APP_SECRET`，迁移运行结果仍待具备测试数据库配置的 CI 环境验证。

| 优先级 | 事项 | 当前证据 | 后续核查方向 |
|---|---|---|---|
| 中 | 认证限流器是进程内状态 | `src/meridian/core/rate_limit.py` 明确仅供单 uvicorn worker 的 asyncio loop 使用；不同进程不会共享失败计数和锁定状态。 | 部署若扩展为多 worker / 多实例，应验证限流和锁定策略是否仍满足预期，再决定共享存储或拓扑约束。 |
| 中 | Widget token 验证缓存是进程内且 TTL 为 60 秒 | `src/meridian/domain/widget_tokens/service.py` 使用本地 `_verify_cache`；本地撤销会清缓存，但其他进程无法收到该失效。 | 多进程部署下验证撤销窗口；明确是否接受最多一个缓存 TTL 的旧验证结果，或采用集中失效机制。 |
| 中 | ICS 抓取策略允许一般私网和 IPv6 ULA | `src/meridian/sync/ics_feed.py` 拒绝 loopback、link-local、unspecified、multicast 和特定云元数据地址，注释明确允许一般私网与 ULA。 | 结合部署网络边界评估订阅 URL 指向内部服务的风险；保持现有用户决策，若要改变策略需单独评估兼容性。 |
| 中 | 插件在 Meridian 进程内运行且无第三方代码隔离 | 插件加载器和 Plugin SDK 在宿主进程中执行插件代码；当前文档明确本轮未实现沙箱。 | 开源前明确插件信任模型、安装者责任、升级权限和插件来源验证；不要把进程内 SDK 描述为沙箱。 |
| 低 | DAV 调试记录可保存截断后的请求与响应正文 | `src/meridian/dav/middleware.py` 的调试中间件记录请求/响应体；`DavRequestLogService` 将正文截断到 64 KiB，并要求调用方先处理敏感信息。 | 核查各 DAV 请求路径的脱敏覆盖、默认开关、后台访问权限和保留期；明确原始日历/通讯录内容可能包含个人数据。 |

## 已从缺陷记录确认的历史问题

只读日历覆盖层二次编辑曾触发 HTTP 500。`tests/integration/test_api_events.py` 中的 `test_readonly_second_patch_merges_overlay` 覆盖再次 PATCH；历史记录注明修复后 GitLab MR pipeline #368 成功。Issue 关闭状态和手工客户端复核状态尚未从仓库资料确认，见 [`bugs/archive/2026-11-28/`](bugs/archive/2026-11-28)。
