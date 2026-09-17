# 05 · 搜索 kind 与 live

状态：已完成

范围：**中**（要打开若干封闭 Literal，但只做加法、不拆现有四类结果）。本批 2 条。

主要文件：`src/meridian/domain/search/`、`src/meridian/api/schemas/misc.py`、`src/meridian/api/v1/search.py`、`src/meridian/core/live.py`、`src/meridian/mcp/serialize.py`、`frontend/src/components/search/urlState.ts`、`frontend/src/composables/useLiveInvalidation.ts`。

不要顺手改：[04](04-host-sdk.md)、搜索排序权重大改、[06](06-plugin-settings-ui.md) 设置页、DAV、把 `SearchResult` 改成纯 map 而丢掉 `events/tasks/contacts/time_records` 字段。

## 怎么做

**后端先于前端；前端两项（search kinds / live）文件不重叠，后端完成后再并行。**

1. （须串行）后端：插件登记 search kind + 查询回调；`SearchOut` **加法** `plugin_hits`；live 允许插件 kind 字符串。完成前不要改 Vue。
2. （可并行，最多 2 路，等第 1 步；文件：`urlState.ts` vs `useLiveInvalidation.ts`）前端动态识别插件 kind；未知一等 kind 仍忽略。创建后必须等齐。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `SearchRegistry` 式新框架和 `urlState.ts` 的 URL 兼容。

做完跑：搜索集成测带一个测试回调 kind；MCP `search_result_body` 带上 `plugin_hits`（或明确文档化 MCP 本轮仍只返回一等四类——若省略须在本批写进「不做」并保持前后端一致）；前端单测 kinds 解析。子代理不要 commit。

---

## 后端：插件可登记搜索与 live

- **目标：** 插件 `register_search_kind(kind, query)` 后，`GET /api/v1/search?kinds=` 能搜到；插件可 `publish` 自己的 live kind，SSE 不丢。
- **位置：** 01 的 Context 列表由本批消费。`SEARCH_KINDS` / `ResourceKind` 对一等仍封闭；插件 kind 必须带前缀 `plugin_<id>_` 以免撞 `event`。`SearchOut` 增加 `plugin_hits: list[{plugin_id, kind, id, title, ...}]`，**保留**现有 `events`/`tasks`/`contacts`/`time_records`。`core/live.py` 的 `Kind` 从封闭 Literal 放宽为 `str`（或 `Kind | PluginKind`），`publish` 接受插件 kind。`mcp/serialize.py` 的 `search_result_body` 今天漏了 `time_records`——本批**不要**顺手修文档债，除非加 `plugin_hits` 时用同一加法，避免只修一半。
- **思路：** 查询回调拿已经解析好的 search query + session，返回 DTO，不要在插件里写 SQL 进 `meridian.db`。禁用插件 = 不并入搜索、不登记 live。不要新建搜索引擎。

---

## 前端：动态 kinds 与 live 失效

- **目标：** 搜索 URL / chip 能带上服务端宣告的插件 kind；SSE 收到 `plugin_...` 时失效插件相关查询（设置列表即可），不要静默丢弃。
- **位置：** `frontend/src/components/search/urlState.ts` 的 `SEARCH_KINDS` 不要写死到只能四类：启动或进搜索页拉一次 kind 清单（可来自 `GET /api/v1/search` 的元数据或插件列表）。`useLiveInvalidation.ts` 的 `KEYS`：一等 map 保留；前缀匹配 `plugin_` → `queryKeys` 下插件相关 key（02/06 的 settings 查询）。
- **思路：** 没有插件自定义结果卡片：插件命中用通用一行（标题 + 指向插件设置或 SDK 写成的一等资源链接）。不要为插件做第四套搜索信息架构。`make gen-types` 跟 `plugin_hits`。

## 本批不做

- MCP `search_result_body` 本轮仍只返回一等 `events` / `tasks` / `contacts`，**不加** `plugin_hits`，也**不补**已漏的 `time_records`。REST `SearchOut` 与前端搜索页带 `plugin_hits`。
- 不实现 [06](06-plugin-settings-ui.md) 设置页、[07](07-example-plugin.md) 示例插件。插件命中无站内 `href` 时链到 `/app/settings?plugin=`。
- 不改搜索排序权重；一等 `SEARCH_KINDS` / `ResourceKind` 保持封闭。
