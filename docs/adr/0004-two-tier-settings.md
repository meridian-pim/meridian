# 0004 · 功能性配置进数据库注册表

- 状态：被 0007 补充
- 日期：2026-08-17

## 背景

`core/config.py` 的 32 个字段全部走环境变量。其中大约一半是部署不变量
（DSN、密钥、连接池、日志），另一半是产品行为（保留天数、展开窗口、限流、
默认可视名称、定时任务时刻）。后者被写进 `.env` 之后：

- 改一次要重启进程；
- 管理界面（Phase 9）没有地方可改，只能 SSH；
- 同一默认值还在代码里重复硬编码（10 MiB、10000 实例、`"UTC"`），
  改 env 也不生效。

Phase 4B 还要增加生成窗口、对账时刻 —— 再塞进 `.env` 会把问题放大。

## 决策

配置分两层，按**消费时机**而不是按「像不像产品」：

1. **Tier 1** 留在 `.env` / `Settings`：启动时一次性消费的东西
   （引擎、日志、密钥、本进程是否挂调度器、调度器时区、HTTPS、CSP）。
2. **Tier 2** 进 `app_settings(key, value JSONB)`：每个请求或每个 job tick
   都可以重新读。表里只存被显式改过的键，未出现的回落到模块描述符的 `default`。

每个模块在自己的 `settings.py` 声明 `SettingDescriptor`（类型、默认、说明、
`on_change`）。写入时可选择立即执行动作（重排 cron、重置限流器、重建投影）
或留给每日任务收敛。管理界面落地前用 `meridian config`。

`get_settings()` / `app.state.settings` / scheduler 闭包 / `AuthRateLimiter`
单例不再持有 Tier 2 快照；HTTP 与 tick 每次从 `RuntimeSettings` 访问器读。

## 否决的方案

**A. 继续全部放 `.env`**
实现成本为零，但 Phase 9 无法提供「改窗口并询问是否重算」，
也和「功能性配置不是环境配置」冲突。否决。

**B. 只用数据库、取消 `.env`**
密钥和 DSN 进库会变成先有鸡还是先有蛋；多环境部署也失去 12-factor 的基本面。否决。

**C. 远程配置中心 / 功能开关 SaaS**
单用户自托管系统不需要。否决。

## 后果

**好的：**

- 管理员改保留策略不必重启、不必碰服务器文件系统。
- 新增配置项只需加描述符，不必写数据迁移。
- 重复字面量有了唯一真相源。

**代价：**

- 调用点从 `settings.foo` 换成 snapshot，有一次机械搬迁。
- 多 worker 时 `reschedule_jobs` 只改本进程；第一版单 worker，文档写明。
- 测试必须提供 snapshot fixture，不能假设 env 里什么都有。

实现清单见 [phase-04a-settings-registry.md](../archive/plans/phase-04a-settings-registry.md)。
