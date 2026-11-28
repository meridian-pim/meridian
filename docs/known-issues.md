# 后续代码与架构审查事项

本清单记录源码审查发现的风险和需要确认的设计约束，不表示这些事项都已被验证为可利用漏洞。后续处理应单独复现、评估影响并建立变更计划；本次仅整理文档。

| 优先级 | 事项 | 当前证据 | 后续核查方向 |
|---|---|---|---|
| 高 | 自动化脚本与服务进程同权限执行 | `src/meridian/jobs/tasks/automation.py` 在 worker 中 `exec(compile(...))`；模块 docstring 也说明 OS 权限相同。内置 `__builtins__` 白名单不是安全隔离。 | 按已决定的方向移除规则执行器、API、UI、job 与数据表；列出升级迁移、存量规则导出/删除和发行说明。代码改动另阶段处理。 |
| 中 | 认证限流器是进程内状态 | `src/meridian/core/rate_limit.py` 明确仅供单 uvicorn worker 的 asyncio loop 使用；不同进程不会共享失败计数和锁定状态。 | 部署若扩展为多 worker / 多实例，应验证限流和锁定策略是否仍满足预期，再决定共享存储或拓扑约束。 |
| 中 | Widget token 验证缓存是进程内且 TTL 为 60 秒 | `src/meridian/domain/widget_tokens/service.py` 使用本地 `_verify_cache`；本地撤销会清缓存，但其他进程无法收到该失效。 | 多进程部署下验证撤销窗口；明确是否接受最多一个缓存 TTL 的旧验证结果，或采用集中失效机制。 |
| 中 | ICS 抓取策略允许一般私网和 IPv6 ULA | `src/meridian/sync/ics_feed.py` 拒绝 loopback、link-local、unspecified、multicast 和特定云元数据地址，注释明确允许一般私网与 ULA。 | 结合部署网络边界评估订阅 URL 指向内部服务的风险；保持现有用户决策，若要改变策略需单独评估兼容性。 |
| 中 | 插件在 Meridian 进程内运行且无第三方代码隔离 | 插件加载器和 Plugin SDK 在宿主进程中执行插件代码；当前文档明确本轮未实现沙箱。 | 开源前明确插件信任模型、安装者责任、升级权限和插件来源验证；不要把进程内 SDK 描述为沙箱。 |
| 低 | DAV 调试记录可保存截断后的请求与响应正文 | `src/meridian/dav/middleware.py` 的调试中间件记录请求/响应体；`DavRequestLogService` 将正文截断到 64 KiB，并要求调用方先处理敏感信息。 | 核查各 DAV 请求路径的脱敏覆盖、默认开关、后台访问权限和保留期；明确原始日历/通讯录内容可能包含个人数据。 |

## 已从缺陷记录确认的历史问题

只读日历覆盖层二次编辑曾触发 HTTP 500。`tests/integration/test_api_events.py` 中的 `test_readonly_second_patch_merges_overlay` 覆盖再次 PATCH；历史记录注明修复后 GitLab MR pipeline #368 成功。Issue 关闭状态和手工客户端复核状态尚未从仓库资料确认，见 [`bugs/archive/2026-11-28/`](bugs/archive/2026-11-28)。
