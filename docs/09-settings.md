# 09 · 运行时配置清单

本表供 [Phase 9 管理界面](plan/phase-09-admin-web-ui.md) 对照实现，
也是 `meridian config list` 的人类可读版本。

**尚未落地。** 键名、默认值与 `on_change` 以
[Phase 4A 任务清单](plan/phase-04a-settings-registry.md) 第 4A.4 节为准；
4A 实现结束时把完整表格填到这里，并与描述符源码保持同步。

分层约定见 [ADR 0004](adr/0004-two-tier-settings.md)：

| 层 | 存放 | 谁改 |
|---|---|---|
| Tier 1 | `.env` | 部署时改，改完重启 |
| Tier 2 | `app_settings` 表 | 这个实例的使用者改（现在 `meridian config`，以后 `/admin`）。全局一份，不为每个用户复制。 |

Highlights 专用键（窗口、对账时刻）由 [Phase 4B](plan/phase-04b-highlights.md) 登记。
