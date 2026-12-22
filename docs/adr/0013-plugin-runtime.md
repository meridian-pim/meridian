# 0013 · 插件运行时：启动加载、重启换代码、设置分两套入口

- 状态：已采纳
- 日期：2026-09-17

## 背景

配置注册表（[0004](0004-two-tier-settings.md)、[phase-04a](../archive/plans/phase-04a-settings-registry.md)）把
「每个模块 `settings.py` + 显式 import」写成将来的插件接缝，但仓库里没有加载器、
没有插件身份、也没有启用开关。GitLab #17 要求检查并完善插件支持：先不考虑
第三方代码安全；热重装优先，必须重启也可以，部分热、部分重启也可以。

本条补充 0004 / 0006 / 0007 / 0012，不推翻：一等模块仍然显式 import、禁止扫
`src/meridian/**/settings.py`；jobs 仍是同一条 PG 队列；能热生效的不要假装必须
重启；日历互操作数据仍走 `raw_data`，WebUI 私有数据仍走 sidecar。

## 决策

1. **插件是启动时导入的 Python 包。**
   每个插件实现 `register(ctx: PluginContext) -> None`。身份 `id` 等于目录名，
   必须匹配 `^[a-z][a-z0-9_]*$`。可选模块级 `PLUGIN_NAME` / `PLUGIN_VERSION`。
   插件可声明 `PLUGIN_API_VERSION = 1`。兼容性版本独立于 Meridian 和插件自身的版本号。
   遗留插件省略该字段时按 API v1 处理。宿主导入模块后、调用 `register` 前检查声明。
   `register` 里只把能力 append 到 Context（管理/用户描述符、jobs、router、
   MCP 工具、search kind、live kind）。真正挂到 FastAPI / 调度器 / MCP 是后续
   装配步骤，不是第二种注册表。

2. **两个来源，都不扫一等树。**
   - 一等：`src/meridian/plugins/<id>/`（只看该包下一层子目录）。
   - 第三方：bootstrap env `MERIDIAN_PLUGINS_DIR` 下一层子目录各一个包。
   第三方用 `importlib` 从路径加载，不进 `meridian.plugins` 的 import 图。
   默认严格模式下，发现、兼容性、导入或登记失败均中止启动。装配成功后统一公布注册表。
   恢复启动可以整批略过外部目录，也可以在单个外部插件发生可归属的加载失败时跳过该包。
   动态设置工厂及全局装配失败仍中止启动。详见[插件启动与恢复](../deployment-operations.md#插件启动与恢复)。

3. **代码必须重启，启用旗标热生效。**
   新装、删除、改插件源码要换进程，复用 [0007](0007-hot-reload-and-restart.md)
   的 `system.restart` / `RESTART_STRATEGY`。`enabled` 存在插件管理侧设置里
   （`app_settings` 表、键 `plugin.<id>.enabled`），下一请求 / 下一 tick 读取：
   禁用则该插件 REST 404、MCP 不暴露、jobs 跳过，代码仍留在进程里。
   **不**在进程内 unload 模块。

4. **设置分两套入口，都不进主 `REGISTRY`。**
   管理侧值写入已有 `app_settings` 表，键允许三节 `plugin.<id>.<name>`，由插件
   通道读写，**不** `register()` 进 `core/settings_registry.py`，**不**进入
   `RuntimeSettings`。用户侧写入 `user_plugin_settings`（`user_id` + `plugin_id`
   + `key`）。页面由宿主按描述符渲染；插件不交 Vue。`/app` 的插件入口不是
   System 注册表的复刻。

5. **同步数据走现有领域，不建 EAV。**
   插件可通过宿主 SDK 建只读（`source_type=generated`）或可写（`local`）
   collection，CRUD 走现有 service。WebUI 私有数据用自己的 typed sidecar 表。
   `resource_plugin_data` 仍按 [0012](0012-sidecar-webui-domains.md) **现在不建**。
   插件不扩展 CalDAV/CardDAV 方法或属性。

6. **命名空间。**
   REST：`/api/v1/plugins/{id}/...`。MCP 工具名：`plugin_<id>_<name>`（snake_case，
   与 [0009](0009-mcp-tool-conventions.md) 一致）。jobs 名：`plugin.<id>.<job>`。
   搜索 / live kind：`plugin_<id>_...`。

## 否决的方案

**A. Python entry points（`pip` 包声明 `meridian.plugins`）**
本轮没有安装故事，也没有签名。否决；以后要再写一条。

**B. 隐式扫描 `src/meridian/**/settings.py`**
4A 明确禁止，会把一等模块和插件混成一套发现机制。否决。

**C. 应用挂 `docker.sock` 自己重启容器**
0007 已否决。插件换代码同样走优雅 SIGTERM。否决。

**D. 进程内 unload / 热加载新 `.py`**
描述符、router、MCP 工具、job handler 都没有 unregister；第一版单 worker
也撑不起可靠的模块卸载。否决。用重启换代码，用 `enabled` 热关。

**E. 沙箱 / 第三方代码安全**
#17 本轮不做。否决（推迟）。

**F. 通用 `resource_plugin_data` EAV**
0012 已否决到「插件真出现且需要挂在现有 resource 上」之前。本轮示例不需要。否决。

**G. 插件扩展 DAV 方法或把插件字段写进 `raw_data`**
破坏协议适配器和 0001。否决。日历可见性用 generated collection。

## 后果

**好的：**

- 一等显式 import 列表保持封闭；插件有单独目录和单独 Context。
- 改插件配置不必重启；改插件代码的重启路径与一等 `pending_restart` 相同。
- System 注册表页不会被插件键污染。

**代价：**

- 启动路径多一次扫目录和 `register()`。严格模式下有加载失败时需要先修复插件或启用恢复启动。
- `RuntimeSettings` / 主 `REGISTRY` 不再是「所有键」的全集，插件键走旁路。
- 第三方目录里的代码与宿主同进程、同权限，本轮不隔离。
- `enabled` 的进程内缓存与 jobs 热重排一样：多 worker 时 PATCH 只更新处理该请求的进程；其它 worker 仍用启动时 hydrate 的值，直到各自收到请求并再 hydrate，或进程重启。单进程部署下下一请求即生效。
