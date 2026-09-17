# 01 · ADR 与加载器

状态：已完成

范围：**中**（新契约 + 启动路径，后续批次都依赖 Context 形状）。本批 2 条。

主要文件：`docs/adr/0013-plugin-runtime.md`、`docs/adr/README.md`、`src/meridian/plugins/`（新）、`src/meridian/main.py`、`src/meridian/core/config.py`、`.env.example`。

不要顺手改：[02](02-plugin-settings.md) 的表与 HTTP、[03](03-jobs-rest-mcp.md) 的挂载实现、[04](04-host-sdk.md) 的领域门面、[06](06-plugin-settings-ui.md) 的 Vue、[07](07-example-plugin.md) 的示例插件正文（本批可留空包或只暴露 `register(ctx)` 空实现占位，完整示例放 07）。

## 怎么做

**须串行：先 ADR，再加载器。** 同决策文件不要并行改。

1. （须串行 / 主会话或一路子代理）写 ADR 0013 并挂进 `docs/adr/README.md`。完成前不要写加载器，避免实现和契约拧着。
2. （须串行，等第 1 步）实现 Manifest / Context 收集器 / 双来源加载 / lifespan 调用。`main.py` 本批只 `load_plugins()`，不要在这里 `include_router` / `register_handler`（那是 03）。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `runtime.py` 的一等模块 import 列表去「顺便扫盘」。

做完跑：加载器单测（内置目录 + 临时第三方目录；非法 id；重复 id；缺 `__init__`）。子代理不要 commit。

---

## 写 ADR：插件运行时

- **目标：** 三个月后不必争论「插件是什么、从哪来、热不热、设置存在哪」。
- **位置：** `docs/adr/0013-plugin-runtime.md`（序号接 0012）；索引 `docs/adr/README.md`。补充而非推翻 0004 / 0006 / 0007 / 0012。
- **思路：** 写清并否决备选。要点：
  - 插件 = 启动时导入的 Python 包，实现 `register(ctx: PluginContext) -> None`；身份 `id` 匹配 `^[a-z][a-z0-9_]*$`。
  - 一等：`src/meridian/plugins/<id>/`。第三方：env `MERIDIAN_PLUGINS_DIR` 下每个子目录一个包（**只扫这一层，不扫** `src/meridian/**/settings.py`）。
  - 新/删/改插件**代码**必须进程重启（复用 `system.restart` / `RESTART_STRATEGY`）。`enabled` 旗标热生效：禁用则 REST 404、MCP 不暴露、jobs 跳过 tick，代码仍留在进程里。
  - 管理侧值进 `app_settings` 表但**不进**主 `REGISTRY` / `RuntimeSettings`；用户侧进 `user_plugin_settings`（02 落地）。
  - 日历可见数据走现有 collection + `ResourceService`；WebUI 私有数据走 sidecar 表，**现在不建** `resource_plugin_data`。
  - 页面由宿主按描述符渲染，插件不交 Vue。
  - 否决：pip entry points（本轮）、隐式扫一等树、应用挂 `docker.sock`、进程内 unload、沙箱、通用 EAV、插件扩展 DAV 方法。

---

## 加载器与 PluginContext 收集器

- **目标：** 启动能从两个来源装入插件，得到一份进程内清单；Context 提供「登记」API 的**列表收集**（jobs/REST/MCP/search/live/描述符），本批不必真正挂到 FastAPI/MCP/调度器。
- **位置：** 新包 `src/meridian/plugins/`（`manifest.py` / `context.py` / `loader.py` / `__init__.py`）。`Settings` 增加 `meridian_plugins_dir: Path | None`（Tier 0 env，鸡生蛋，不进注册表）。`lifespan` 在 import `meridian.jobs.tasks` 之后、`create_scheduler` 之前调用 `load_plugins`。`GET /ready` 可带已加载插件 id 列表（可选，便于探针）。
- **思路：** `PluginContext` 本批只 `append`：`admin_settings`、`user_settings`、`jobs`、`routers`、`mcp_tools`、`search_kinds`、`live_kinds`，外加 `enabled` 读取占位（真正读库在 02）。重复 id、非法 id、register 抛错 → 启动失败（fail-fast，不要静默跳过）。第三方用 `importlib` 从路径加载，不要把第三方包写进 `meridian.plugins` 的 import 图。不要改 `domain/app_settings/runtime.py` 的显式 settings 模块列表。
