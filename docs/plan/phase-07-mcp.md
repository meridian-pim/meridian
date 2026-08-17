# Phase 7 · MCP 接口

**里程碑 M3 —— Agent 可用。**

## 目标

Hermes 等 Agent 通过 MCP 直接操作日历、待办、联系人。
MCP 是独立的 Domain Layer Adapter —— **不允许直接访问 PostgreSQL**，
所有操作必须经过与 Web UI 相同的领域服务。

## 前置

Phase 5 完成（领域服务与 Search Service 已就绪）。

## 任务

### 7.1 端点与鉴权

- [ ] `mcp/server.py`：用官方 `mcp` SDK 挂载 Streamable HTTP transport 到 `/mcp`
- [ ] `MCP_ENABLED=false` 时**不注册路由**（而不是返回 403）
- [ ] `mcp/auth.py`：`Authorization: Bearer <token>` 校验
- [ ] token 存储：哈希后存表，可签发多个、可单独吊销、记录 `last_used_at`
- [ ] 所有 MCP 操作写 `audit_log`，历史版本 `source='mcp'`、`actor_type='agent'`
- [ ] 文档明确：不允许公网匿名访问；建议绑内网或反代加 IP 白名单

### 7.2 工具设计原则

在写第一个工具之前先定下来，否则 Agent 用起来会很痛苦：

- [ ] **时间输入宽容**：接受 ISO 8601，也接受 `today` / `tomorrow` /
      `this week` / `next 7 days` 这类相对表达，在 adapter 层解析成绝对区间
- [ ] **时间输出明确**：始终带时区偏移与人类可读形式，
      不返回裸 naive datetime
- [ ] **返回值精简**：默认返回摘要字段，`detail=true` 才返回完整内容。
      Agent 的 context 很贵，不要默认塞 `raw_ical`
- [ ] **错误可读**：返回自然语言解释 + 结构化 code，
      让 Agent 能自己纠正（如"这个日历是只读的，请改用 Calendar"）
- [ ] **写操作幂等友好**：创建时可传 `client_token`，重复调用不产生重复事件
- [ ] 每个工具的 description 写清楚适用场景与参数语义 —— 这是 Agent 唯一的说明书

### 7.3 Calendar 工具

- [ ] `calendar_list` — 列出所有日历，含是否只读、颜色、类型
- [ ] `event_search` — 参数 `query` / `start` / `end` / `calendars` /
      `tags_any` / `tags_all` / `status` / `source` / `limit`
- [ ] `event_get`
- [ ] `event_create`
- [ ] `event_update`（支持 `scope`: `this` / `this_and_future` / `all`）
- [ ] `event_delete`
- [ ] `event_restore`
- [ ] `event_history`

### 7.4 Todo 工具

- [ ] `todo_search`（含 `Today` / `Upcoming` / `Overdue` 预设）
- [ ] `todo_get`
- [ ] `todo_create`
- [ ] `todo_update`
- [ ] `todo_complete`
- [ ] `todo_delete`
- [ ] `todo_restore`
- [ ] `todo_history`

### 7.5 Contacts 工具

- [ ] `contact_search`
- [ ] `contact_get`
- [ ] `contact_create`
- [ ] `contact_update`
- [ ] `contact_delete`
- [ ] `contact_restore`
- [ ] `contact_history`

### 7.6 其它工具

- [ ] `highlights` — 未来 N 天的派生事件（生日、纪念日等）
- [ ] `search` — 跨 event / task / contact 的统一搜索
      （参数与 Search Service 对齐：`query` / `start` / `end` / `calendars` /
      `tags_any` / `tags_all` / `status` / `source`）
- [ ] `tag_list` — 现有标签，帮 Agent 用对标签名而不是自己造

### 7.7 安全边界

- [ ] MCP 写操作可配置为需要确认（`MCP_WRITE_ENABLED`），默认开启但可关
- [ ] 只读集合（external / generated）的写调用返回明确的可读错误
- [ ] 单次调用返回条数上限，防止把整个数据库拖进 Agent context
- [ ] 速率限制

### 7.8 与 Hermes 联调

- [ ] 验证以下自然语言请求端到端可用：
      - [ ] 我今天有什么安排？
      - [ ] 下周有哪些考试？
      - [ ] 找一下所有 `#AMC` 的待办
      - [ ] 张三生日是什么时候？
      - [ ] 帮我明天下午三点加一个牙医预约
      - [ ] 把"整理笔记"这个待办标记完成
      - [ ] 这个事件我昨天改过什么？
- [ ] 记录联调中发现的工具描述问题并优化 description

## 交付物

```text
src/meridian/mcp/**
tests/integration/test_mcp_*.py
docs/adr/xxxx-mcp-tool-conventions.md
```

## 验收标准

[产品定义](../00-product.md) 第四十节「Agent」全部满足：Hermes 能完成查今天日程、查近期待办、
创建日程、修改待办、搜索联系人、查询生日、查看历史版本。

另外：

1. 代码审计确认 `src/meridian/mcp/` 下**没有任何** `sqlalchemy` 或 `db.models` 的 import。
2. MCP 创建的事件在 iPhone 上正常显示，历史版本的 `source` 为 `mcp`。
3. 对只读日历的写调用返回可读错误，Agent 能据此改用可写日历。
4. `MCP_ENABLED=false` 时 `/mcp` 返回 404。
5. 重复调用带同一 `client_token` 的 `event_create` 不产生重复事件。

## 不做

MCP 侧的日历管理（创建/删除日历）、批量导入、
需要长时间运行的操作（外部同步触发可放，但不等待结果）。
