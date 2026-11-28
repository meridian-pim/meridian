# 插件支持（GitLab #17）

检查并完善插件支持：做成**插件运行时**（发现、启用/禁用、重启加载代码）加一个最小内置示例；第三方代码安全本轮不做。

对照：[ADR 0004](../../../adr/0004-two-tier-settings.md)、[0006](../../../adr/0006-jobs-platform.md)、[0007](../../../adr/0007-hot-reload-and-restart.md)、[0009](../../../adr/0009-mcp-tool-conventions.md)、[0012](../../../adr/0012-sidecar-webui-domains.md)、[09-settings](../../../09-settings.md)、[10-jobs](../../../10-jobs.md)、[11-ui-design](../../../11-ui-design.md) §5 / §14.4、[phase-04a](../phase-04a-settings-registry.md)（「插件自带描述符」接缝）。本轮新 ADR 在 [01](01-adr-and-loader.md)。

## 怎么做

一次只做一批。做完再开下一批。

- 子代理 `model`：**`cursor-grok-4.6-xhigh`**
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小改多条捆在一起。复杂项一批只做一两个。

## 批次

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-adr-and-loader.md) | 中 | 2 | 契约和加载器，后面全部挂在 Context 上 |
| [02](02-plugin-settings.md) | 中 | 2 | 管理侧/用户侧两套存储和 API，UI 的前置 |
| [03](03-jobs-rest-mcp.md) | 大 | 2 | 把 jobs / REST / MCP 接到 Context；打开调度器硬编码 |
| [04](04-host-sdk.md) | 大 | 2 | 同步类要用的日历/联系人/工时 SDK，示例不调用、测试证明 |
| [05](05-search-live.md) | 中 | 2 | 插件可登记搜索 kind 和 live；前端动态消费 |
| [06](06-plugin-settings-ui.md) | 中 | 2 | /admin 插件模块 + /app 插件入口，宿主渲染描述符表单 |
| [07](07-example-plugin.md) | 中 | 2 | kitchen-sink 示例挂上所有钩子，文档收口 |

默认一次只做一批。文件不重叠时：

- **01 完成后**：02 / 03 / 04 / 05 彼此文件基本不重叠，**可同一轮**（仍建议 02 先于 06；03 内部两条须串行）。
- **02 完成后** 即可做 06（不等 03–05）。
- **04 与 05 可同一轮**。
- **07 必须等 01–06 全部完成**。

没写「并行」的项，执行时当串行或主会话做。

## 需求 / 决策落在哪一批

| 原句 / 决策 | 批 |
|---|---|
| GitLab #17 完善插件支持 | 全部 |
| 运行时（发现、启用/禁用）+ 最小内置示例 | 01、07 |
| 一等插件 `src/meridian/plugins/<id>/`；第三方 `MERIDIAN_PLUGINS_DIR`；新代码必须重启 | 01 |
| 配置描述符、jobs、REST、MCP | 02、03 |
| 管理侧走 `app_settings`；用户侧新建 `user_plugin_settings` | 02 |
| 宿主按描述符生成表单；插件不交 Vue | 06 |
| /admin 侧栏插件模块，点开每插件管理侧设置 | 06 |
| /app 设置里独立插件入口，点开用户侧配置 | 06 |
| 宿主 SDK：可建只读或可写日历/通讯录；CRUD 事件/日历/联系人/工时 | 04 |
| 示例 kitchen-sink：登记钩子，不模拟同步、不建日历 | 07 |
| 搜索 kind + live SSE | 05 |
| 配置值热重载；加载/卸载代码必须重启（ADR 0007） | 01、02、03 |
| **不做**：第三方代码沙箱、`resource_plugin_data` EAV、扩展 DAV 协议、进程内卸载插件代码 | — |

## 本轮明确不做

- 第三方插件代码安全 / 沙箱 / 签名 / 市场。
- `resource_plugin_data` 通用 EAV（ADR 0012；插件私有数据用自己的 typed sidecar 表，本轮示例也不建表）。
- 插件扩展 CalDAV/CardDAV 方法或属性。
- 进程内 load/unload 插件 **代码**（启用旗标可热生效，见 01）。
- 扫描 `src/meridian/**/settings.py`（4A 禁止的那种扫盘）。
- 把插件键登记进主 `REGISTRY` / `RuntimeSettings`（会冲冻结的 group 和 System 注册表页）。
- 插件自己的 Vue 页面或运行时加载前端组件。
- 在 `/app/settings` 再做一套与核心 `app_settings` 平行的**系统**配置页（插件用户侧配置是新表，不是复制 System 注册表）。
