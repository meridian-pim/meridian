# 集成测试：本机无 PostgreSQL / Docker

- 计划：04、05、07（以及 02 留下的同类限制）
- 情况：`make db-up` 连不上 `unix:///var/run/docker.sock`，`localhost:5432` 拒绝连接。
- 已跳过：
  - `tests/integration/test_plugin_sdk.py`（04）未能在本机跑绿。
  - `tests/integration/test_plugin_search.py`（05）未能在本机跑绿。
  - `tests/integration/test_plugin_settings.py`（02；07 改了禁用 probe 后用户列表断言，因 in-tree `example` 也有用户侧设置）未能在本机跑绿。
  - `tests/integration/test_plugin_example.py`（07）未能在本机跑绿。
- 已做：
  - 04：`tests/unit/test_plugin_sdk.py` 通过；集成测文件已写好，有库后应跑：只读 generated 日历 `put` VEVENT、`as_writable` 拒绝、可写通讯录、工时 CRUD。
  - 05：`tests/unit/test_plugin_search.py` 等单测已绿；集成测文件已写好，有库后应跑：登录后 `GET /api/v1/search/kinds` 含 `plugin_probe_ping`；`GET /api/v1/search?kinds=plugin_probe_ping` 返回 `plugin_hits` 且一等四类为空；禁用插件后该 kind 从 kinds 消失、再搜该 kind 为 400、不带 kinds 的搜索 `plugin_hits` 为空。
  - 07：`tests/unit/test_plugin_example.py` 8 项通过（默认 in-tree 加载、settings 两通道且不进 76、`plugin.example.tick`、REST 200/404、MCP `plugin_example_ping`、search kind、live publish、OpenAPI）。有库后应跑：管理/用户设置读写、`GET /api/v1/admin/jobs` 含 `plugin.example.tick`、登录后 `GET /api/v1/plugins/example/status`、`GET /api/v1/search?kinds=plugin_example_ping&q=plugin_example_ping` 有固定命中、MCP `tools/list` 含 `plugin_example_ping`、禁用后 status 404。
