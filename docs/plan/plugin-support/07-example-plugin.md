# 07 · kitchen-sink 示例与文档收口

状态：已完成

范围：**中**（把 01–06 的钩子全部登记一遍，证明能挂上；不模拟同步）。本批 2 条。

主要文件：`src/meridian/plugins/example/`（或 ADR 里定的 id）、对应测试、`docs/09-settings.md`、`docs/10-jobs.md`、`docs/02-project-structure.md`、`docs/04-url-namespace.md`、`docs/plan/README.md`（若 01 未加链接则本批补）、根 `docs/plan/plugin-support/README.md` 不在本批改批次表。

不要顺手改：04 的 SDK 实现、一等模块、把示例改成真同步、给示例建 sidecar 表、`resource_plugin_data`。

## 怎么做

**须串行：先示例插件（代码+测试），再文档。** 文档要按已落地的符号写，不要并行臆造路径。

1. （须串行）内置 `example` 插件登记全部钩子 + 测试。完成前不要改 09/10 长文。
2. （须串行，等第 1 步）文档：结构、URL、设置/jobs 各加一小节「插件」。主会话收口跑测试。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改示例和 SDK 门面「顺便演示同步」。

做完跑：加载 example 的单测/集成测（settings 两通道、job 名出现在 admin jobs、REST ping、MCP tool、search kind 空/固定命中、live 发布后前端 key 失效若有测）。一等回归：settings registry 76 键计数若仍写死须按一等实际更新，**不要**把插件键算进 76。子代理不要 commit。

---

## 内置示例插件挂上所有钩子

- **目标：** 仓库内 `src/meridian/plugins/example/` 在启动时被 01 加载；展示管理侧设置、用户侧设置、一个 job、一条 REST、一个 MCP 工具、一个搜索 kind、一次 live 发布。**不**建日历、**不**调 04 SDK、**不**写真实同步。
- **位置：** `register(ctx)` 内：admin 描述符至少 bool + str；user 描述符至少一项；`JobDescriptor` 名称 `plugin.example.tick`（或 ADR 前缀规则）默认 disabled 或低频；`GET /api/v1/plugins/example/status` 返回 id/version/enabled；MCP `plugin_example_ping`（名称以 03 为准）；search kind `plugin_example_ping` 可返回 0 条或一条固定命中；设置保存成功后 `publish` 插件 live kind。
- **思路：** 示例必须无外部网络、无密钥也能启动。测试可把 `MERIDIAN_PLUGINS_DIR` 指到 `tests/fixtures/plugins/` 再覆盖「第三方目录」路径（若 01 已测第三方加载，本批只保证 in-tree example）。不要在示例里 `include_router` 到 `/api/v1/calendars`。

---

## 文档与契约对齐

- **目标：** 读文档的人能知道插件从哪来、设置存在哪、URL 是什么、和 4A「禁止扫盘」不冲突。
- **位置：** `docs/02-project-structure.md` 补 `src/meridian/plugins/`。`docs/04-url-namespace.md` 补 `/api/v1/admin/plugins*`、`/api/v1/plugins*`、`/admin/plugins`、`/app/settings/plugins`。`docs/09-settings.md` 写清：插件键不进主注册表、管理侧仍用 `app_settings` 表、用户侧新表、`MERIDIAN_PLUGINS_DIR` 是 env。`docs/10-jobs.md` 写插件 job 命名与「仍是同一队列」。`docs/03-data-model.md` 只补 `user_plugin_settings`（02 若已写则本批核对）。ADR 0013 状态应为已采纳。
- **思路：** 不要重写 `docs/plan/README.md` 的 Phase 0–11 表；只保留指向 `plugin-support/` 的一行链。不要把 Outlook/FullCalendar「插件」写进本节。
