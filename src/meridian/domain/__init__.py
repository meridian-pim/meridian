"""领域层：业务规则的唯一所在地。

CalDAV、CardDAV、REST、MCP、Web UI、外部同步六个入口共用这里的服务，
不允许任何入口绕过领域层直接写 SQL。

本层禁止 import ``fastapi`` / ``starlette`` / ``lxml`` —— 领域服务必须能在
没有 HTTP 的情况下被 MCP、后台任务和测试直接调用。

最核心的模块是 ``domain.resources``：所有写操作的统一管线，
见 docs/01-architecture.md 第 2 节。
"""
