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
| [plan/](plan/) | 每个阶段拆到可勾选的任务清单 + 验收标准 | 每天干活时 |
| [adr/](adr/) | 架构决策记录（Architecture Decision Record） | 想推翻某个既有决定时 |

## 项目状态

当前处于 **Phase 3 代码已完成**（CardDAV：发现、集合、`.vcf` CRUD、REPORT、vCard 方言、Compat）。
3.7 真机联调、Phase 2.8 观察一周与 Phase 1.6 真机仍待人工。
[Phase 4A 配置注册表](plan/phase-04a-settings-registry.md) 与
[Phase 4C 统一任务平台](plan/phase-04c-jobs-platform.md) 已落地；下一步
[Phase 4B Highlights](plan/phase-04b-highlights.md)，或 1.6 / 3.7 真机。

Phase 8 的 Vue 脚手架（`/app` `/admin` `/widget` 三布局与 REST 客户端底座）已提前落地，业务页面仍是占位。

进度总览见 [08-roadmap.md](08-roadmap.md)，Phase 3 任务见 [plan/phase-03-carddav.md](plan/phase-03-carddav.md)。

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

第一版单用户。`/app` 与 `/admin` 分开只为页面不乱，不是两套用户或两套配置。
产品旋钮进全局注册表；数据行保留 `user_id`，DAV 仍校验路径属于当前主体。
真要多人再用，现在不为那件事拆设置模型。详见 [01-architecture.md](01-architecture.md) 第 0 节。
