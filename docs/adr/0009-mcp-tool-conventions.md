# 0009 · MCP 工具约定

- 状态：已采纳
- 日期：2026-08-18

## 背景

Phase 7 要把日历、待办、联系人交给 Hermes 等 Agent。工具一旦发出去，
`description` 就是 Agent 的唯一说明书；时间格式、返回体积、错误能不能
自己纠正，都会直接决定联调痛不痛苦。

[产品定义](../00-product.md) 第二十二节和 [phase-07-mcp.md](../archive/plans/phase-07-mcp.md)
已经列了工具名，但原则散落在计划里，没有一条可引用的约定。本条把
Phase 7.2 的原则写成决定，并给出 26 个工具的清单。鉴权、限流、写开关
见 [0008](0008-mcp-token-auth.md)，本条不重复。

## 决策

1. **命名。** 工具名 `<域>_<动作>`，与
   [02-project-structure.md](../02-project-structure.md)、
   [04-url-namespace.md](../04-url-namespace.md) 已有约定一致
   （如 `event_search`）。清单见文末。

2. **时间输入。** 同时接受 ISO 8601 与相对短语：`today` / `tomorrow` /
   `this week` / `next 7 days` / `next N days`（`N` 为正整数）。解析发生在
   **MCP adapter**，不进领域层，时区用当前用户的 `default_tzid`。
   议程式窗口（「今天有什么安排」）走 `EventService.list_occurrences`；
   关键词搜索走 `SearchService.search`。领域服务只吃绝对区间。

3. **时间输出。** 始终带时区偏移，另附一份按 `default_tzid` 格式化的
   人类可读形式。禁止 naive datetime。默认摘要里**不**带 `raw_ical`。

4. **返回值。** 默认只给摘要字段；`detail=true` 才返回完整载荷。
   Agent 的 context 很贵，完整 iCalendar / vCard 只在明确要细节时出现。

5. **错误。** 自然语言解释 + 稳定 `code`。`code` 来自
   `meridian.core.errors.MeridianError` 子类（一旦发布不改）。写工具在
   adapter 入口先看 `mcp.write_enabled`，关则返回 MCP 专用
   `mcp_write_disabled`，不进领域层。

   | 类 | code | 说明 |
   |---|---|---|
   | `NotFoundError` | `not_found` | 资源或集合不存在 |
   | `ReadOnlyCollectionError` | `read_only_collection` | 写入 external / generated 集合。**消息必须告诉 Agent 改用可写日历（`source_type=local`）** |
   | `InvalidPayloadError` | `invalid_payload` | 参数或内容不合法 |
   | `RateLimitedError` | `rate_limited` | 触发 `mcp.rate_limit_per_minute` |
   | `PermissionDeniedError` | `permission_denied` | 无权操作该资源 |
   | `AuthenticationError` | `authentication_failed` | Bearer 缺失、格式错、核验失败或已吊销 |
   | `ConflictError` | `conflict` | 唯一性冲突（如集合内 UID 重复） |
   | `PreconditionFailedError` | `precondition_failed` | 并发前置条件失败 |
   | （MCP adapter） | `mcp_write_disabled` | `mcp.write_enabled=false`，拒绝本次写调用 |

6. **创建幂等。** `event_create` / `todo_create` / `contact_create` 接受
   可选 `client_token`。写入 `idempotency_keys`，唯一约束
   `(user_id, scope, client_token)` → `resource_id`。`scope` 为工具名
   （如 `event_create`），避免跨类资源撞 token。同一用户同一 scope 再带
   同一 token，返回原先那条资源，不新建。

7. **`description` 是 Agent 的唯一说明书。** 每个工具必须写清何时用它、
   参数语义（含相对时间、`detail`、`client_token`、`limit` 钳制）。
   不要假设 Agent 会读本 ADR 或 REST 文档。

8. **MCP 是 L1 adapter。** `src/meridian/mcp/` 下禁止 `sqlalchemy`、
   禁止 `meridian.db`。所有操作走与 REST 相同的领域服务。历史版本
   `source='mcp'`、`actor_type='agent'`。**每次**工具调用写 `audit_log`，
   包括只读查询与被拒绝的写。

9. **本阶段不做。** 经 MCP 创建 / 删除日历、批量导入、需要长时间运行的
   操作（外部同步触发可以入队，但工具不等待结果）。

## 工具清单

共 26 个，与 [phase-07-mcp.md](../archive/plans/phase-07-mcp.md) 一致。

**日历（8）**

| 工具 | 用途 |
|---|---|
| `calendar_list` | 列出日历：是否只读、颜色、类型 |
| `event_search` | `query` / `start` / `end` / `calendars` / `tags_any` / `tags_all` / `status` / `source` / `limit` |
| `event_get` | 按 id 取一条事件 |
| `event_create` | 创建事件；可选 `client_token` |
| `event_update` | 更新；`scope` 为 `this` / `this_and_future` / `all` |
| `event_delete` | 删除事件 |
| `event_restore` | 从历史恢复 |
| `event_history` | 该事件的版本列表 |

**待办（8）**

| 工具 | 用途 |
|---|---|
| `todo_search` | 搜索待办；预设 `Today` / `Upcoming` / `Overdue` |
| `todo_get` | 按 id 取一条待办 |
| `todo_create` | 创建待办；可选 `client_token` |
| `todo_update` | 更新待办 |
| `todo_complete` | 标记完成 |
| `todo_delete` | 删除待办 |
| `todo_restore` | 从历史恢复 |
| `todo_history` | 该待办的版本列表 |

**联系人（7）**

| 工具 | 用途 |
|---|---|
| `contact_search` | 搜索联系人 |
| `contact_get` | 按 id 取一条联系人 |
| `contact_create` | 创建联系人；可选 `client_token` |
| `contact_update` | 更新联系人 |
| `contact_delete` | 删除联系人 |
| `contact_restore` | 从历史恢复 |
| `contact_history` | 该联系人的版本列表 |

**其它（3）**

| 工具 | 用途 |
|---|---|
| `highlights` | 未来 N 天的派生事件（生日、纪念日等） |
| `search` | 跨 event / task / contact 的统一搜索，参数与 Search Service 对齐 |
| `tag_list` | 现有标签，避免 Agent 自造标签名 |

## 否决的方案

**A. 相对时间在领域服务里解析**
REST 与 DAV 会被迫认识 `today` 这种短语，领域层不再是绝对时间。
解析留在 MCP adapter。否决。

**B. 默认返回完整载荷 / `raw_ical`**
实现省事，但会把 Agent context 塞满。默认摘要、`detail=true` 才展开。
否决。

**C. MCP 直接查库**
省掉一层 service，但会复制写入管线、绕开投影与历史。L1 禁止
`sqlalchemy` / `meridian.db`。否决。

**D. 创建不去重，靠 Agent 自己避免重复调用**
网络重试会造出重复事件。可选 `client_token` + 唯一约束。否决。

## 后果

**好的：**

- 工具形态稳定，联调时改的是 description 而不是领域 API。
- 只读集合的写失败能把 Agent 导向 `source_type=local`。
- 与 REST 共用领域服务，历史与审计口径一致。

**代价：**

- adapter 要维护相对时间解析、摘要/详情两套序列化、幂等表。
- `description` 成为契约，改参数语义等于发新协议。
- 日历 CRUD、批量导入、长任务仍只能走 REST / CLI / 管理界面。

实现清单见 [phase-07-mcp.md](../archive/plans/phase-07-mcp.md)。
