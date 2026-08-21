# 08 · 开发路线图

14 个阶段（Phase 4 拆成 4A / 4B / 4C），5 个里程碑。每个阶段的逐项任务与验收标准在 [`plan/`](plan/) 下。

## 1. 阶段总览

| 阶段 | 名称 | 规模 | 状态 | 计划文档 |
|---|---|---|---|---|
| Phase 0 | 架构与数据模型 | L | 完成 | [phase-00-foundation.md](plan/phase-00-foundation.md) |
| Phase 1 | WebDAV + CalDAV Core | L | 1.1–1.5 完成，1.6 待真机验证 | [phase-01-caldav-core.md](plan/phase-01-caldav-core.md) |
| Phase 2 | CalDAV 完整同步能力 | XL | 代码完成，2.8 观察周待人工 | [phase-02-caldav-sync.md](plan/phase-02-caldav-sync.md) |
| Phase 3 | CardDAV | M | 3.1–3.6 代码完成，3.7 真机待人工 | [phase-03-carddav.md](plan/phase-03-carddav.md) |
| Phase 4A | 配置注册表 | M | 完成 | [phase-04a-settings-registry.md](plan/phase-04a-settings-registry.md) |
| Phase 4B | Highlights 派生日历 | S | 代码完成，真机待人工 | [phase-04b-highlights.md](plan/phase-04b-highlights.md) |
| Phase 4C | 统一任务平台 | M | 完成 | [phase-04c-jobs-platform.md](plan/phase-04c-jobs-platform.md) |
| Phase 5 | REST + Search | L | 代码完成，真机联调与旧系统 Import 迁移待人工 | [phase-05-rest-search.md](plan/phase-05-rest-search.md) |
| Phase 6 | External CalDAV Sync | M | 代码完成，真机/联调待人工 | [phase-06-external-sync.md](plan/phase-06-external-sync.md) |
| Phase 7 | MCP | M | 代码完成，真实 Hermes 联调待人工 | [phase-07-mcp.md](plan/phase-07-mcp.md) |
| Phase 8 | 用户 Web UI | XL | 代码完成；iPhone 往返与复杂 VALARM 保真待真机 | [phase-08-user-web-ui.md](plan/phase-08-user-web-ui.md) |
| Phase 9 | 管理 Web UI | M | 代码完成；用 DAV URL 在 iPhone 加账户、外部同步源联调待人工 | [phase-09-admin-web-ui.md](plan/phase-09-admin-web-ui.md) |
| Phase 10 | Widget | S | 代码完成；投屏 / OBS / 真机小窗待人工 | [phase-10-widget.md](plan/phase-10-widget.md) |
| Phase 11 | 兼容性测试与发布 | L | 未开始 | [phase-11-compatibility.md](plan/phase-11-compatibility.md) |

规模是相对复杂度，不是工期承诺：S ≈ 几天，M ≈ 一到两周，L ≈ 两到四周，XL ≈ 一个月以上（单人业余节奏）。

第一版按单用户做完。`/app` 与 `/admin` 是界面分区，不是多租户；产品配置全局一份。
不要为「将来每人一份」提前拆设置模型。数据行上的 `user_id` 够用。

## 2. 依赖关系

```mermaid
graph LR
    P0[Phase 0<br/>架构与数据模型] --> P1[Phase 1<br/>CalDAV Core]
    P1 --> P2[Phase 2<br/>CalDAV 完整同步]
    P2 --> P3[Phase 3<br/>CardDAV]
    P3 --> P4A[Phase 4A<br/>配置注册表]
    P4A --> P4C[Phase 4C<br/>统一任务平台]
    P4A --> P4B[Phase 4B<br/>Highlights]
    P4C --> P4B
    P2 --> P5[Phase 5<br/>REST + Search]
    P3 --> P5
    P4A --> P5
    P2 --> P6[Phase 6<br/>External Sync]
    P4C --> P6
    P5 --> P7[Phase 7<br/>MCP]
    P5 --> P8[Phase 8<br/>用户 Web UI]
    P6 --> P9[Phase 9<br/>管理 Web UI]
    P8 --> P9
    P4A --> P9
    P4C --> P9
    P8 --> P10[Phase 10<br/>Widget]
    P4B --> P10
    P9 --> P11[Phase 11<br/>兼容性测试]
    P10 --> P11
```

关键路径是 `P0 → P1 → P2 → P5 → P8 → P9 → P11`。

可以并行的部分：

- Phase 6（外部同步）依赖 Phase 2 的同步语义，任务执行走 Phase 4C 平台；
  协议层可与 Phase 3/4A/4B/5 并行，job 本体等 4C；
- Phase 7（MCP）在 Phase 5 完成后即可开工，不必等 Web UI；
- Phase 8 的前端脚手架与静态页面可以在 Phase 5 期间提前搭，
  但真实数据联调必须等 REST 完成。

## 3. 里程碑

### M1 — 日历可用（Phase 2 结束）

**判据**：iPhone / iPad / macOS Calendar 能添加账户，日程与待办双向同步稳定，
增量同步与并发控制正确，删除可恢复。

达成后即可把日常日历从旧的 PHP 方案迁过来，此后每一个阶段都在"已经在用的系统"上做增量。
这是整个路线图最重要的一个点 —— 尽早让系统进入自用状态，兼容性问题才会暴露。

### M2 — 联系人可用（Phase 4B 结束）

**判据**：Apple Contacts 能添加账户，联系人增删改查正常，自定义未知 vCard 字段不被洗掉，
生日与纪念日自动出现在只读的 Highlights 日历里。

代码侧已就绪，真机待人工。

### M3 — Agent 可用（Phase 7 结束）

**判据**：Hermes 能通过 MCP 完成"查今天日程 / 查近期待办 / 创建日程 / 修改待办 /
搜索联系人 / 查询生日 / 查看历史版本"。

代码侧已就绪（进程内 MCP 场景测试覆盖上述流程），真实 Hermes 联调待人工。

### M4 — 脱离原生客户端（Phase 10 结束）

**判据**：不装任何客户端，只用浏览器就能舒服地管理日历、待办、联系人；
手机与桌面都可用；Widget 在 400×300 可读，并能铺成大屏信息看板。

代码侧已就绪（看板布局、聚合 API、URL token 与 Playwright 多尺寸覆盖）；
投屏 / OBS / 真机小窗待人工。

### M5 — 第一版发布（Phase 11 结束）

**判据**：[产品定义](00-product.md) 第四十节"第一版成功标准"全部满足，
客户端测试矩阵通过，部署文档与备份方案就绪。

## 4. 全程贯穿的工作

这些不属于任何单一阶段，从 Phase 0 开始就要持续做：

| 事项 | 做法 |
|---|---|
| 测试资产积累 | 每遇到一个真机兼容问题，先在 `tests/fixtures/` 留样本 + 回归测试，再改代码 |
| ADR | 每次推翻既有设计决策，在 `docs/adr/` 留一条记录 |
| 安全清单 | [产品定义](00-product.md) 第三十四节的每一项，在引入对应功能的阶段一并完成，不留到最后 |
| 备份 | Phase 2 达成 M1 开始自用时，PostgreSQL 定时备份必须已经跑起来 |
| 迁移 | 旧系统数据通过 Phase 5 的 Import API 导入，不直接操作数据库 |

## 5. 明确不做的事（第一版）

来自[产品定义](00-product.md) 第三十九节，此处作为排期纪律重申：

CalDAV Scheduling、服务端会议邀请、ATTENDEE 邮件调度、企业级 ACL、复杂共享日历、
多用户切换、把配置拆成「每用户一份」、Elasticsearch、Redis、消息队列、微服务、
Bonds 双向同步、Exchange/Outlook 原生协议、Google Calendar API 双向同步。

架构不阻止后续加入它们，但第一版一行都不写。任何"顺手也做了吧"的想法，
先写成 ADR 走一遍，再决定要不要进当前阶段。
