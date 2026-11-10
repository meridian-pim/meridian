# Meridian 文档索引

Meridian 是一套自托管的个人信息管理服务器（Personal Information Server），以**日历、待办、联系人**为核心，
对外同时提供 CalDAV / CardDAV / REST / MCP / Web UI 五种入口。

产品定义与总计划书见 [00-product.md](00-product.md)。本地配置、启动与测试见仓库根目录
[`README.md`](../README.md)。本目录其余文档把产品意图落到可执行的工程约定上。

## 阅读顺序

| 文档 | 内容 | 什么时候看 |
|---|---|---|
| [00-product.md](00-product.md) | 产品定义、需求与总计划书 | 了解「要做成什么样」 |
| [01-architecture.md](01-architecture.md) | 分层架构、依赖方向、统一写入管线 | 动手写第一行代码之前 |
| [02-project-structure.md](02-project-structure.md) | 目录结构与每个包的职责边界 | 不确定新代码该放哪里时 |
| [03-data-model.md](03-data-model.md) | 数据库表设计、索引、迁移约定 | 写模型或迁移之前 |
| [04-url-namespace.md](04-url-namespace.md) | URL 命名空间与路由划分 | 新增任何对外端点之前 |
| [05-core-mechanisms.md](05-core-mechanisms.md) | ETag / sync-token / 时间模型 / 重复日程 / 历史版本 | 实现 DAV 与领域层时 |
| [06-conventions.md](06-conventions.md) | 编码规范、测试分层、Git 与提交约定 | 一次，然后当参考 |
| [07-development-setup.md](07-development-setup.md) | 本地开发环境、常用命令 | 第一次配环境时 |
| [08-roadmap.md](08-roadmap.md) | 阶段总览、里程碑与依赖关系 | 规划与排期 |
| [09-settings.md](09-settings.md) | 运行时配置清单（注册表 key） | 改产品旋钮或写管理界面时 |
| [10-jobs.md](10-jobs.md) | 后台任务：队列、worker、CLI、重启 | 改定时任务、运维队列或写管理任务页时 |
| [11-ui-design.md](11-ui-design.md) | Web UI 设计 token、布局、交互模式、动效、状态约定 | 写任何前端页面之前 |
| [12-widget-ui.md](12-widget-ui.md) | `/widget` 今日看板契约（容器查询、嵌入、鉴权 UX） | 写 Widget 或改 `/widget` 之前 |
| [13-ui-foundation.md](13-ui-foundation.md) | 通用 UI 风格、交互规范与当前前端技术栈 | 快速了解界面基线或评估前端技术时 |
| [14-plugin-api.md](14-plugin-api.md) | 插件 API scope、客户端 Token 与覆盖后 SDK 视图 | 开发插件客户端 API 时 |
| [plan/](plan/) | 每个阶段拆到可勾选的任务清单 + 验收标准 | 每天干活时 |
| [adr/](adr/) | 架构决策记录（Architecture Decision Record） | 想推翻某个既有决定时 |
| [bugs/](bugs/) | 用户侧 Web UI 缺陷批次与修复思路（旧 01–18 在 `bugs/archive/`） | 修 `/app` / `/widget` 体验问题时按编号做 |
| [plan/plugin-sdk-gaps/](plan/plugin-sdk-gaps/) | 插件宿主通用能力（待办门面、外部标识、集合设置、凭据、调度间隔） | 补插件 SDK，或写同步 / 导入类插件时 |

## 项目状态

**Phase 0–10 代码完成**（含用户 Web UI `/app`、管理 Web UI `/admin`、
今日看板 `/widget`）；
4B / 1.6 / 3.7 真机、Phase 2.8 观察一周、学校日历与 Hermes 联调、
Phase 8/9 的 iPhone 往返、以及看板投屏 / OBS / 真机小窗仍待人工。
`/widget` 契约见 [12-widget-ui.md](12-widget-ui.md) 与
[ADR 0011](adr/0011-widget-dashboard-and-url-token.md)。下一阶段是
[Phase 11](plan/phase-11-compatibility.md)。

实例用 Compose 一键启动（`make start` 或生产 `docker compose up --build`）：空库会建表，
首次打开 Web UI 走 `/setup` 创建管理员。改代码仍用 `make dev`。

进度总览见 [08-roadmap.md](08-roadmap.md)。

## 三条不可妥协的原则

这三条在 [产品定义](00-product.md) 中已经确立，此处重申，因为它们会在几乎每一个实现决策里被引用：

1. **原始协议数据是最终事实来源。** 数据库里的 `raw_ical` / `raw_vcard` 是权威数据，
   所有结构化列都只是**投影（projection）**，可以随时从原始数据重建。
   服务器永远不因为"不认识某个字段"而丢弃它。
2. **单一 Domain Layer。** CalDAV、CardDAV、REST、MCP、Web UI、外部同步六个入口
   共用同一套领域服务，不允许任何入口绕过领域层直接写 SQL。
3. **标准协议优先。** 与 RFC 冲突时改我们的实现，不改协议；只在明确的
   Client Profile 里为特定客户端做让步。

## 当前阶段

多账号隔离已支持（管理员开通用户；REST / DAV / MCP 按 `user_id` 与路径 `{user}` 隔离）。
`/app` 与 `/admin` 分开只为页面不乱。产品旋钮仍进全局注册表，不为每人复制一份。
日历共享与 ACL 未做。详见 [01-architecture.md](01-architecture.md) 第 0 节。
