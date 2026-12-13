# Phase 10 · Widget 今日看板

**里程碑 M4 —— 脱离原生客户端。**

## 目标

`/widget` 提供一块 Glance 风格的**响应式今日信息看板**：时钟、下一项日程、
今日事件、待办、即将到来的生日与纪念日。同一条路由覆盖 400×300 小窗、桌面
角落、iframe、OBS、以及大屏 / 电视。

不是缩小的 `/app`，也不是 Trello kanban。取舍见
[ADR 0011](../../adr/0011-widget-dashboard-and-url-token.md)，UI 契约见
[12-widget-ui.md](../../12-widget-ui.md)。

> 产品文档第二十六节的堆叠 ASCII 仍印在冻结的 [00-product.md](../../00-product.md)
> 里；**实现以 ADR 0011 为准**。

窄档与宽档示意（容器查询，断点 480 / 900）：

```text
窄 <480（含 400×300）              宽 ≥900
┌──────────────────────────┐      ┌──────────────┬─────────────┬─────────────┐
│ 10:45                    │      │              │ EVENTS      │ TASKS       │
│ Mon 17 Aug               │      │    10:45     │ 09:00 Math  │ □ Finish AMC│
│ NEXT  13:30  Meeting     │      │  Mon 17 Aug  │ 13:30 Meet ●│ ☑ Backup SSD│
├──────────────────────────┤      │ NEXT         │             │ DATES       │
│ EVENTS                   │      │ 13:30 Meeting│             │ Alice · 明天 │
│ 09:00  Math              │      └──────────────┴─────────────┴─────────────┘
│ 13:30  Meeting           │
├──────────────────────────┤
│ TASKS                    │
│ □ Finish AMC practice    │
├──────────────────────────┤
│ DATES                    │
│ Alice · Tomorrow         │
└──────────────────────────┘
```

400×300 每个开启区块至少 2 行可读，仍是最低验收，不是唯一尺寸。

## 前置

Phase 8（前端基础）与 Phase 4B（Highlights）完成。契约文档：
ADR 0011、[12-widget-ui.md](../../12-widget-ui.md)。

## 任务

### 10.1 布局

- [x] `WidgetLayout.vue`：无侧边栏、无顶栏导航、极小内边距；时钟与下一项英雄区
      在 `TodayView` 里按容器查询排布
- [x] `.widget-root` 上启用 **container queries**；窄 `<480` / 中 `480–900` /
      宽 `≥900`。不要用外层 viewport 的 `md:` 去猜 iframe 宽度
- [x] 窄档：时钟 + 下一项在上，日程 / 待办 / 日期竖向堆叠
- [x] 中档：时钟 + 下一项横贯，下面两列
- [x] 宽档：三列，左侧大时钟 + 下一项英雄区（`tabular-nums`）
- [x] 独立组件放 `components/widget/**`，**不 import `/app` 下的组件**，
      也不 import `components/ui/` 的 Dialog / Command / Data Table
- [x] 字号比 `/app` 小一档；滚动条 4px；超出在区块内滚
- [x] 400×300 下每个开启区块至少 2 行；拉到大屏必须改列数，不能只把清单拉宽
- [x] `?sections=` 关掉的区块不占空列

### 10.2 内容

- [x] 今日日程：按时间排序，时间 + 标题；全天事件单独成组，不写 `00:00`
- [x] 已结束置灰；**下一项**在英雄区用 `brand` 强调；进行中另有行内标记
- [x] 今日待办：未完成优先，逾期走 `warning`
- [x] 待办勾选完成仅**会话可写**（乐观更新）；Bearer / widget cookie /
      `?interactive=0` 为只读，走既有 `POST /api/v1/tasks/{id}/complete`
- [x] 未来 N 天（默认 7，`?days=`）的生日与纪念日，数据来自 Highlights 日历
- [x] `#tag` / `@mention` 用共享 lib 解析，widget 本地芯片渲染；token 模式
      **不准** `RouterLink`。Highlights 日历与芯片不是同一件事
- [x] 空状态一句安静的话，**没有**「新建」CTA
- [x] 未认证：安静的缺 token 态，**永不**跳 `/login`

### 10.3 鉴权与 token

三种凭据，widget Bearer **只**作用在 `/api/v1/widget/*`，不与 MCP 混用：

| 凭据 | 能力 | 寿命 |
|---|---|---|
| `meridian_session` | 可写 | 30 天（`auth.session_max_age`） |
| `Authorization: Bearer wdg_…` | 只读 | 直到吊销 |
| `meridian_widget` HttpOnly cookie | 只读 | 默认 180 天（`widget.session_max_age` = 15552000） |

- [x] 独立表 `widget_tokens`（argon2id、可吊销、`last_used_at`），明文
      `wdg_<id_crockford>_<secret>`；**不要**复用 `mcp_tokens`
- [x] CLI：`meridian widget-token issue|list|revoke`
- [x] SPA 接受 `?token=` 与 `#token=`，**优先 hash**；query 里的 token 立刻
      `replaceState` 剥掉。API **永不**从 query 读 token
- [x] `/widget` 响应 `Referrer-Policy: no-referrer`
- [x] `POST /api/v1/widget/session`：用 widget Bearer 签发 `meridian_widget`
      cookie（只读，不是登录成可写会话）
- [x] 限流键 `widget.rate_limit_per_minute`（默认 300），`on_change` 为
      `reset_rate_limiter`，复用 `AuthRateLimiter`（`widget|{ip}` /
      `widget-token|{token_id}`）
- [x] 同时有会话与 widget 凭据时会话优先；未认证 401，不得公开

### 10.4 数据与刷新

- [x] 聚合端点 `GET /api/v1/widget/today`，一次返回日程 / 待办 / 重要日期
      （避免看板发三个请求）。必须带上表三种凭据之一
- [x] 页面**可见时** 5 分钟轮询；`visibilitychange` 变为可见时立刻刷新
- [x] 按 **用户时区**（`users.default_tzid`）跨过午夜后切到新的一天
- [x] 网络失败时保留上次数据 + 角落一颗离线点，不清空界面
- [x] 时钟每分钟更新，不用秒级定时器

### 10.5 嵌入支持

- [x] `/widget` 允许被 iframe 嵌入：不设 `X-Frame-Options`，改用
      `Content-Security-Policy: frame-ancestors`
- [x] 允许来源由注册表 **`widget.frame_ancestors`** 配置（默认 `'self'`；
      不是环境变量 `WIDGET_FRAME_ANCESTORS`）
- [x] 支持 query 定制：`theme=dark|light|auto`、`sections=`、`days=`、
      `chrome=0`、`interactive=0`；token 走 hash
- [x] 右上角 10–12px 灰色 `⋯`；`?chrome=0` 隐藏。无其它 chrome 按钮
- [x] 文档给出嵌入做法：KDE 网页部件、Chrome `--app` 窗口、OBS Browser
      Source（`#token=` + `chrome=0` + `theme=dark`），见
      [12-widget-ui.md](../../12-widget-ui.md) 第 16 节

### 10.6 测试

- [x] 400×300（最低档 ≥2 行/区块）/ 中档两列 / 宽档三列大时钟；另测 320×480
- [x] 深色与浅色（`?theme=`）
- [x] 无日程、无待办、无生日的空状态；完全未认证的缺 token 态（不跳登录）
- [x] 日程很多（20 条）时区块内滚动，时钟不被顶走
- [x] 跨午夜刷新（用户时区）
- [x] iframe 嵌入（`widget.frame_ancestors` 放行后）
- [x] hash token 可只读拉取；会话下可勾选；`?interactive=0` 关掉勾选
- [x] API 带 `?token=` 不能当成已认证

## 交付物

```text
frontend/src/layouts/WidgetLayout.vue
frontend/src/views/widget/TodayView.vue
frontend/src/components/widget/**
src/meridian/api/v1/widget.py
src/meridian/domain/widget_tokens/
docs/adr/0011-widget-dashboard-and-url-token.md
docs/12-widget-ui.md
```

## 验收标准

1. 400×300 窗口里开启的区块都可见且可读，无横向滚动，每块至少 2 行；把窗口
   拉到 ≥900 宽时变为三列，左侧是大时钟 + 下一项，而不是一条被拉宽的清单。
2. 显示今日日程、下一项（英雄区强调）、进行中标记、今日待办、即将到来的
   生日/纪念日。
3. 已登录会话可以勾选完成待办并同步到 iPhone；widget token / widget cookie
   以及 `?interactive=0` 为只读。
4. 可见时 5 分钟自动刷新；窗口重新可见时立即刷新；用户时区午夜后换天。
5. 能成功嵌入 iframe（配置 `widget.frame_ancestors` 后）；OBS 用
   `#token=` + `chrome=0` + `theme=dark` 能只读展示。
6. 未认证停留在安静的缺 token 态，不跳 `/login`。
7. `GET /api/v1/widget/today?token=` 不能代替 `Authorization` 或 cookie。

## 不做

WebSocket / SSE 实时推送（后期升级项）、桌面原生 widget、在 widget 内创建 /
编辑事件（勾选待办除外）、Trello kanban、把 `/app` 缩小、为 widget 引入
Naive / Element、复用 MCP token 调 REST、公开未认证 API、数字翻牌时钟。
