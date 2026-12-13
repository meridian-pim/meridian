# 06 · MCP 合成与 overlay_* 工具

状态：已完成

范围：**中**（主工具跟令牌走；额外工具只在覆盖后视图出现）。本批 2 条。

主要文件：`src/meridian/mcp/tools/events.py`、`todos.py`、`calendars.py`、`src/meridian/mcp/tools/__init__.py`、`src/meridian/mcp/auth.py`（`WRITE_TOOLS`）、`src/meridian/mcp/errors.py`、`src/meridian/mcp/serialize.py`、`src/meridian/mcp/context.py`。

不要顺手改：一等 26 个工具的**名字**与现有参数契约；[03](03-token-flags.md) 的令牌表；[05](05-caldav-synthetic.md)；不要新 HTTP 路由。

## 怎么做

**可同一批内两路，但不要同时改 `tools/__init__.py` 与 `auth.py` 的 WRITE_TOOLS 而不等对方的工具名。建议主会话：先接线主工具合成，再加 overlay_*。**

1. （须串行）`event_search` / `event_get` / `todo_*` 读路径按 `McpPrincipal.show_original` 调 `list_occurrences(apply_overlay=...)`。写工具在只读集合上走 04 的 overlay 分叉。`READ_ONLY_HINT` 改为可提示覆盖层（覆盖后令牌）或改用 local（原文令牌）。
2. （须串行，等第 1 步）注册 `overlay_*`：看原文结果、覆盖状态、改/清覆盖层。仅当 `show_original=false` **且** `mcp.overlay_tools_enabled` 时出现在 list。写入仍受 `mcp.write_enabled` 约束（算写工具）。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要把工具打到 `/mcp/overlay`。

做完跑：MCP 工具单测或集成：同一只读事件，原文令牌 search ≠ 覆盖后令牌 search；覆盖后令牌能列出 overlay 工具，原文令牌不能；关 `mcp.overlay_tools_enabled` 后工具消失；`mcp.write_enabled=false` 时 overlay mutate 拒绝。子代理不要 commit。

---

## 主工具按令牌合成

- **目标：** 默认 MCP 令牌的 `event_search` / `todo_search` 已是覆盖后；选「显示原文」的令牌主查询就是原文，因此不需要再给一套「看原文」工具。
- **位置：** `mcp/tools/events.py`、`todos.py`；`occurrence_summary` 增加 overlay 标记（覆盖后视图）。`calendar_list` 的 `writable`：覆盖后令牌对只读日历可报「经覆盖层可写」，原文令牌仍 `writable=false`（与 05 特权对称，避免 Agent 去 event_update 原文令牌还 403）。
- **思路：** 读走 04 的 `apply_overlay` 开关。写走 04 分叉。不要改 26 个工具名。插件工具命名约定不动。

---

## overlay_* 额外工具

- **目标：** 覆盖后令牌能取未覆盖结果、看某 UID 的覆盖状态、修改或清除覆盖层（issue 的「额外端点」= 工具，不是第二 HTTP）。
- **位置：** 新模块例如 `mcp/tools/overlay.py`，`register_all` 挂上。建议名（可微调但要 `<域>_<动作>`）：`overlay_status`、`overlay_search_original`、`overlay_upsert`、`overlay_clear`。
- **思路：**
  - 工具内部调 OverlayService / 已有 EventService，L1 禁止 sqlalchemy。
  - 未暴露时 `tools/list` 没有它们；直接调应走现有「未知工具」错误，不要 404 整个 `/mcp`。
  - `overlay_search_original` 等于 `apply_overlay=False` 的 search，避免 Agent 改用 REST。
  - 幂等：MCP `client_token` + `idempotency_keys`，scope=工具名。
  - `docs/00-product.md` 工具清单若 01 只写了占位，本批补准确名字。
