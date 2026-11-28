# 0011 · Widget 做成 Glance 风格信息看板，并用 URL 长效 token 鉴权

- 状态：已采纳
- 日期：2026-08-21

## 背景

[产品定义](../00-product.md) 第二十六节把 `/widget` 定成专为 `400×300` /
`500×400`、桌面角落、iframe、WebView 准备的小窗口，并给了一张竖向堆叠的
ASCII。工程计划 [phase-10-widget.md](../archive/plans/phase-10-widget.md) 原先按这张图
落地：日期 + 时钟顶栏，下面三段列表。

实际用法不是「永远钉在 400×300」。同一条 `/widget` 会进：

- 桌面小窗（含 400×300，KDE / Chrome `--app`）；
- 墙上的平板、客厅电视、浏览器全屏；
- OBS Browser Source、iframe 嵌入。

把完整 `/app` 缩小做不到「一眼看完今天」；把小窗 ASCII 当唯一尺寸，大屏上又只是
一条细细的清单。需要的是 Glance 那种**按容器宽度改列数的信息墙**：窄时堆叠、
宽时多列，时钟和下一项日程在大屏上成为主视觉。

鉴权是另一道硬约束。原计划写「widget token 只走 `Authorization: Bearer`，
**不要** `?token=`，以免进 Referer / 历史 / 访问日志」。对已登录的浏览器窗口
这没问题。对 kiosk / OBS / 不能交互登录的 WebView，没有地方去点登录、也没有
机会先发一遍 `Authorization` 头——它们能配的只有一个 URL。没有 URL 里的长效
token，这条路走不通。产品文档与旧计划都没写「公开未认证接口」，所以要的是
**scoped、可吊销、只读**的 widget token，由 SPA 从 URL 读出再放到 API 头里，
而不是让 REST 自己去读 query。

`docs/00-product.md` 冻结，第二十六节 ASCII 不改。本条是实现真相源。

## 决策

### 1. `/widget` 是响应式信息看板，不是缩小的 `/app`，也不是 Trello

路径仍是 `/widget`（不改名、不加 `/board`）。它展示「今天我需要看见的东西」：
时钟、下一项日程、今日事件、未完成待办、即将到来的生日与纪念日。

它**不是**：

- 把 `/app` 的侧栏、顶栏、命令面板、日历网格缩进小窗；
- Trello / kanban（没有列状态、没有拖卡片、没有看板工作流）。

密度与分列参考 [Glance](https://github.com/glanceapp/glance) 的信息墙，不复制
它的组件或视觉皮肤。完整 UI 契约见 [12-widget-ui.md](../12-widget-ui.md)。

### 2. 容器查询，而不是把 400×300 当成唯一画布

断点打在 `.widget-root` 的 **container queries** 上（iframe / 小窗的视口就是
这块容器；不要用外层浏览器的 viewport 媒体查询去猜）。

| 容器宽度 | 布局 |
|---|---|
| **窄** `<480`（含 400×300） | 时钟 + 下一项在上，然后日程 / 待办 / 日期竖向堆叠 |
| **中** `480–900` | 时钟 + 下一项横贯顶部，下面两列 |
| **宽** `≥900` | 三列：左侧大时钟 + 下一项英雄区，右侧两列内容 |

400×300 下每个区块至少 2 行可读、无横向滚动，仍是 **M4 最低验收**，不是唯一
尺寸。大屏必须把时钟和下一项放大，不能只是把小窗清单拉宽。

窄：

```text
┌──────────────────────────┐
│ 10:45                    │
│ Mon 17 Aug               │
│ NEXT  13:30  Meeting     │
├──────────────────────────┤
│ EVENTS                   │
│ 09:00  Math              │
│ 13:30  Meeting           │
├──────────────────────────┤
│ TASKS                    │
│ □ Finish AMC practice    │
├──────────────────────────┤
│ DATES                    │
│ Alice · Tomorrow         │
└──────────────────────────┘
```

宽：

```text
┌──────────────┬───────────────────┬───────────────────┐
│              │ EVENTS            │ TASKS             │
│    10:45     │ 09:00  Math       │ □ Finish AMC      │
│  Mon 17 Aug  │ 13:30  Meeting ●  │ ☑ Backup SSD      │
│              │ 17:00  Exercise   │                   │
│ NEXT         │                   │ DATES             │
│ 13:30 Meeting│                   │ Alice · Tomorrow  │
└──────────────┴───────────────────┴───────────────────┘
```

### 3. 鉴权：会话可写；widget token / widget cookie 只读；URL 只给 SPA

`/api/v1/widget/*` 必须认证，未认证 401，**不得**做成公开接口。三种凭据，
互不混用 MCP、也不把 widget 凭据拿去调其它 REST：

| 凭据 | 寿命 | 能力 | 谁用 |
|---|---|---|---|
| 会话 cookie `meridian_session` | 30 天（`auth.session_max_age`） | **可写**（勾选完成待办，走既有 `POST /api/v1/tasks/{id}/complete` + CSRF） | 已登录的浏览器窗口 |
| `Authorization: Bearer wdg_…` | 直到吊销 | **只读** | kiosk / OBS / iframe；SPA 从 URL 读出后放入头 |
| `meridian_widget` HttpOnly cookie | 默认 180 天（`widget.session_max_age` = `15552000`） | **只读** | `POST /api/v1/widget/session` 用 Bearer 换 cookie 之后的同源请求 |

规则：

1. **明文格式** `wdg_<token_id_crockford_base32>_<secret>`，独立表
   `widget_tokens`，**不要**复用 `mcp_tokens` / `mrd_…`。库里只存 argon2id
   哈希；签发时明文只展示一次；可多条、可单独吊销、记 `last_used_at`。
   校验路径与 [0008](0008-mcp-token-auth.md) 相同：前缀不对直接拒 → 解码 id →
   按主键取行 → verify；已吊销 / 不存在 / 核验失败走同一条失败路径。
2. **SPA 接受 `?token=` 和 `#token=`，优先 hash。** 若 token 出现在 query，
   立刻 `history.replaceState` 去掉该参数（可把值写进 hash，避免刷新丢失），
   再用于 `Authorization` 或换 cookie。Hash 不会进请求 URL、访问日志、通常
   也不进 `Referer`。
3. **API 永远不接受 query / hash 里的 token。** `GET /api/v1/widget/today?token=`
   必须当没看见，只认会话 cookie、`meridian_widget` cookie 或 `Authorization`。
4. **`/widget` 文档响应设 `Referrer-Policy: no-referrer`**，防止尚未剥掉的
   `?token=` 经子资源 `Referer` 漏出。
5. 同时存在会话 cookie 与 widget 凭据时，**会话优先**（可写）。
   `?interactive=0` 仍强制只读（连会话也不出勾选框）。
6. widget Bearer 与 `meridian_widget` **只**在 `/api/v1/widget/*` 有效。拿去
   调 `/api/v1/events` 等其它 REST 必须当未认证。这是第四套 scoped 鉴权，
   与 DAV Basic、REST 会话、MCP Bearer 并列，不串用。
7. 跨站 iframe 往往带不上 `SameSite=Lax` 的 cookie：SPA 必须在内存里保留
   Bearer，每个 widget API 请求带 `Authorization`。同源小窗换 cookie 之后
   可以不把 token 留在地址栏。

CLI 本阶段即可：`meridian widget-token issue|list|revoke`。管理界面签发可后做。

### 4. UI：展示优先；同一套 OKLCH；widget 本地组件

- 没有 `/app` 那套 chrome 按钮。唯一常驻控件是右上角 **10–12px、灰色**的 `⋯`；
  `?chrome=0` 整颗不渲染（OBS / 电视）。
- `#tag` / `@mention` 用**视觉芯片**，解析走与 `/app` 同一套共享 lib；
  token 模式的渲染器**不准**挂 `RouterLink`（点了会进要登录的 `/app`）。
  会话模式可以选择性链到 `/app`。
- **不引入第二套组件库**（Naive / Element / Ant 都不许为 widget 单开）。
  颜色与间距仍用 [11-ui-design.md](../11-ui-design.md) 的 Meridian OKLCH；
  控件在 `components/widget/` 本地写。
- **隔离：** `components/widget/**` 与 `views/widget/**` 不得 import `/app`
  组件（`calendar` / `tasks` / `contacts` / `shell` / `history` / `admin` /
  `form` / `common` 里绑了路由的那些），也不得 import `components/ui/` 里
  Dialog / Command / Data Table 这类重件。

品牌色 `--color-brand` 在 widget 里只用于：下一项日程、今天标记、焦点环、
选中态。其它地方出现品牌色就是错的。

## 否决的方案

**A. 把 `/app` 缩小当 widget**

侧栏、命令面板、FullCalendar 进小窗既看不清，又把主包拖进 kiosk。产品定义
已经否决。本条重申。

**B. 为 widget 引入 Naive UI / Element Plus / 另一套皮肤**

和 [0010](0010-frontend-component-library.md) 选 shadcn-vue + 现有 OKLCH 的
理由相同：两套 token、两套暗色、kiosk 还要多一份运行时。否决。Widget 连
shadcn 重件都不进，只复用 token。

**C. 复用 MCP token 调 REST**

MCP Bearer 的受众是 Agent，权限面是工具集（含写）。Widget 只要读今日三块
数据。混用等于 kiosk URL 泄露即 Agent 写入口泄露。独立 `widget_tokens` +
`wdg_` 前缀。否决复用。

**D. token 只放 `Authorization`、URL 里完全不出现**

浏览器窗口可以。OBS Browser Source、多数 kiosk WebView、不能交互登录的
iframe **配不了请求头**，只能配 URL。否决「没有 URL 通路」的纯头方案。
折中见决策第 3 点：URL 只给 SPA，API 仍然只认头或 cookie。

**E. Trello 式 kanban**

Widget 要回答「现在几点、下一件是什么、今天还剩什么」，不要回答「卡片在哪
一列」。否决。

**F. 公开未认证的 `GET /api/v1/widget/today`**

省掉 token，电视就能看。任何能猜到 URL 的人也能看日程和待办。否决。

## 后果

**好的：**

- 同一条 `/widget` 覆盖小窗、大屏、iframe、OBS，不再为每个尺寸做一套页。
- kiosk 有可吊销的只读入口；已登录窗口仍用会话，勾选待办的路径不变。
- `/app` 的组件库与包体不被 widget 拖进展示页。

**代价：**

- [00-product.md](../00-product.md) 第二十六节的 ASCII 与「专为 400×300」的
  措辞仍然印在冻结的产品文档里。**实现以本条与
  [12-widget-ui.md](../12-widget-ui.md) 为准**，产品文件不改。
- 多一张 `widget_tokens` 表、一套 CLI、一个 `meridian_widget` cookie、
  两个注册表键（`widget.session_max_age`、`widget.rate_limit_per_minute`）。
- URL 里出现过 `?token=` 的窗口，历史记录里可能留下明文。应用层能做的是
  优先 hash、剥 query、`no-referrer`；不能改浏览器历史。文档必须写清「发给
  OBS 的 URL 用 `#token=`」。
- 跨站 iframe 仍要靠内存里的 Bearer；cookie 帮不上。

实现清单见 [phase-10-widget.md](../archive/plans/phase-10-widget.md)。UI 细节以
[12-widget-ui.md](../12-widget-ui.md) 为验收契约。
