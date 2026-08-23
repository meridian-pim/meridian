# 12 · Widget 今日看板 UI 契约

本文是 `/widget` 的**实现契约**。写 `layouts/WidgetLayout.vue`、
`views/widget/**`、`components/widget/**` 之前先读完。尺寸、颜色、动效、
鉴权 UX、嵌入 URL 都在这里拍死，不要凭感觉改，也不要去「对齐」冻结产品文档
里那张 400×300 堆叠 ASCII。

取舍理由见 [ADR 0011](adr/0011-widget-dashboard-and-url-token.md)。颜色与
间距的真值仍在 [11-ui-design.md](11-ui-design.md) 第 4 节；本文只写 widget
相对 `/app` 的差异和看板自己的规则。`/app` `/admin` 的外壳、表单、日历网格
继续只看 11。

---

## 1. 设计目标

`/widget` 是一块**一眼能看完今天**的信息板，给已经知道 Meridian 里有什么的人
用，不是给第一次打开产品的人用。

四条可验证的目标：

1. **Glance。** 走进房间或扫一眼桌面角落，就能读出：现在几点、下一件是什么、
   今天还剩哪些事、近几天有谁过生日。密度参考 Glance 的多列信息墙：小标题 +
   紧凑行，不是卡片堆，不是仪表盘图表墙。
2. **静。** 没有应用外壳，没有导航，没有 FAB，没有命令面板。不抢戏的灰色
   `⋯` 是唯一常驻控件。没有渐变、没有玻璃拟态、没有装饰插画。
3. **快。** 首屏就是内容；刷新走 stale-while-revalidate，失败不清空。勾选
   （仅可写模式）立刻变，不等网络。
4. **能嵌。** 同一条路由覆盖 kiosk、电视、iframe、OBS Browser Source、以及
   400×300 小窗。容器变宽就改列数，不要做两套页面。

**「舒服」在 widget 上的含义与 `/app` 不同：** `/app` 要能完成增删改；
widget 要能在 3 秒内读完，并且在不能登录的环境里也能读。

---

## 2. 不是什么

下列形态一律不做。做了就是错的，不必讨论「要不要加个开关」。

| 不是 | 原因 |
|---|---|
| 缩小的 `/app` | 侧栏、顶栏、FullCalendar、命令面板在小窗里不可读，主包也进不了 kiosk |
| Trello / kanban | 没有列状态、没有拖卡片；widget 回答「现在 / 下一件 / 今天还剩什么」 |
| 第二套组件库皮肤 | Naive / Element / Ant 会再引入一套 token 与暗色，见 ADR 0011 |
| 登录墙 | 未认证时**不准**跳 `/login`；kiosk 没有人点登录 |
| 新建 / 编辑事件 | 勾选完成待办是唯一写操作，且仅会话可写 |
| 实时推送 | 不做 WebSocket / SSE；5 分钟轮询足够 |

产品文档第二十六节的竖向 ASCII 是早期示意。实现以 ADR 0011 与本文为准。

---

## 3. 设计 token

复用 `frontend/src/styles/main.css` 里的 Meridian OKLCH，**不要**为 widget
另写一套 `--widget-*` 色盘。

### 3.1 用哪些色

| 用途 | token | 说明 |
|---|---|---|
| 底 | `surface` | `.widget-root` 铺满 |
| 主文字 | `content` | 标题、未过期行 |
| 次要文字、区块名、时钟秒以外的说明 | `content-muted` | 已结束的日程也走这条 + 略降不透明度 |
| 分隔 | `border-subtle` | 1px，不要阴影当分隔 |
| 下一项、今天、焦点环、选中 | `brand` | **仅这四处**（下一项算「今天标记」的同类） |
| 逾期待办 | `warning` | 文字或左侧记号，不要整行铺品牌色 |
| 破坏性 / 错误 | `danger` | 极少用；不要做「删除」按钮 |
| 已完成勾选 | `success` 或 `content-muted` | 一行淡掉即可 |

不要用 `surface-raised` 把每个区块做成卡片。看板是平面列表，靠细线和区块
标题分组，不靠投影分层。遮罩模糊、玻璃拟态禁止。

### 3.2 字号

行正文 `text-sm`（14px）。区块标题 `text-xs`（12px）。不要再比 `/app` 小一档，
也不要行 12px / 标题 11px。

| 用途 | 建议 | 约束 |
|---|---|---|
| 窄档时钟 | `text-2xl`，`font-medium`，**`tabular-nums`** | 必须等宽数字，避免 11:11 → 12:00 时宽度跳动 |
| 宽档时钟 | `text-5xl`，同样 `tabular-nums` | 英雄区；不要做翻牌 / 滚动数字 |
| 日期 | 窄 `text-base`，宽 `text-lg`；不要 muted 到看不清 | |
| 下一项标签 | 至少 `text-xs` | |
| 下一项时间 / 标题 | `text-sm` 或 `text-base` | |
| 事件 / 待办 / 日期行 | `text-sm`，时间列 `tabular-nums` | 标题 `truncate` |
| `⋯` | `text-xs`（约 12px），`text-content-muted`，hover `text-content` | 见第 8 节 |

字重仍只有 `normal` / `medium` / `semibold`。行高偏紧（`leading-tight` /
`leading-snug`），这是 Glance 密度的来源，不是把字再缩小一号。

### 3.3 间距与滚动

沿用 11 的 4px 刻度，整体再收一档：

- 根容器内边距 `p-2` / `p-3`，不要 `p-8`；
- 行内时间与标题 `gap-2`；
- 区块标题与首行 `mt-1` 量级，不要卡片那种 `p-4`。

滚动条 4px（`main.css` 已有 `.widget-root` 规则）。超出在**区块内部**滚，
不要整页只留一个大滚动条把时钟顶走。窄档 400×300 允许列表滚，时钟和下一项
留在上面；不要再堆三块大写标题。

---

## 4. 布局：容器查询

`.widget-root` 设 `container-type: size`（或 Tailwind `@container`）。
**断点看这块容器的宽，不看外层显示器。** 400×300 的 iframe 里就是窄档；
把同一页放到 1920 宽的电视上就是宽档。

| 档 | 容器宽 | 结构 |
|---|---|---|
| 窄 | `<480px` | 上：时钟 + 下一项；下：**一条列表**（events 再 tasks）。不要三块大写标题墙 |
| 中 | `480–900px` | 上：时钟与下一项横贯；下：两列（默认 events \| tasks，无 dates 列） |
| 宽 | `≥900px` | 多列：左英雄（大时钟 + 下一项），中日程，右待办。默认无 dates 列 |

中档两列如何切：左列日程（可含全天），右列待办。不要在中档再做第三列。
`?sections=dates` 时才把日期栏叠在待办下面。断点继续走容器查询
（`@min-[480px]` / `@min-[900px]`），禁止 `md:` 视口断点。

宽档左列以时钟为主视觉，下一项贴在时钟下面，不要把下一项藏进日程列表才找
得到——列表里仍要标记「下一项 / 进行中」，但英雄区是主入口。

### 4.1 窄档 ASCII（含 400×300）

```text
┌──────────────────────────┐
│ 10:45                    │
│ Mon 17 Aug  🎂           │
│ NEXT  13:30  Meeting     │
├──────────────────────────┤
│ all-day  Conference      │
│ 09:00  Math              │
│ 13:30  Meeting           │
│ □ Finish AMC practice    │
│ ☑ Backup SSD             │
└──────────────────────────┘
```

400×300 是**最低可读档**：时钟 + 下一项 + 一条列表可读，无横向滚动。不要再
要求三块标题同时露出。这是 M4 验收，不是「只做这一种尺寸」。

### 4.2 宽档 ASCII

```text
┌──────────────┬───────────────────┬───────────────────┐
│              │ EVENTS            │ TASKS             │
│    10:45     │ all-day  Conf     │ □ Finish AMC      │
│  Mon 17 Aug  │ 09:00  Math       │ ☑ Backup SSD      │
│              │ 13:30  Meeting ●  │                   │
│ NEXT         │ 17:00  Exercise   │                   │
│ 13:30 Meeting│                   │                   │
└──────────────┴───────────────────┴───────────────────┘
```

`●` 表示进行中或下一项的行内标记，实现可以是左侧 2–3px `brand` 条，不要 emoji。

### 4.3 `?sections=` 与空列

默认 sections = `events,tasks`（**dates 不默认开栏**）。URL 没有
`?sections=` 时只画日程与待办；关掉的区块不占列。`?sections=dates` 可强制
打开旧的重要日期栏。只开一块时，宽档不要强留三列空壳——内容列吃掉剩余宽度，
时钟英雄区仍在。无 query 时 API **仍要拉 dates**（日期旁图标要用）；query
显式写出时按字面取舍。

---

## 5. 三个区块

数据来自一次 `GET /api/v1/widget/today`（见
[04-url-namespace.md](04-url-namespace.md)），前端按 `sections` 取舍，不要
再发三条列表请求。

### 5.1 日程（events）

- 只展示**用户时区下的今天**（`users.default_tzid`，不是浏览器时区）。
- **全天事件单独成组**，放在有时刻的事件之上，不占时间轴、不写 `00:00`。
- 有时刻的事件按开始时间排序。时间列 `tabular-nums`，标题 `truncate`。
- **已结束**（结束时刻已过）置灰：`text-content-muted`，可加 `opacity-70`。
  全天事件到当天结束前都不算「已结束」。
- **进行中**（开始已过、结束未到）：行内标记 + 不置灰。
- **下一项**：下一件尚未开始的有时刻事件。英雄区用 `brand` 强调；列表里同一
  条也要能认出来。没有下一项时英雄区写一句安静的空文案（见第 11 节），不要
  画假的占位条。
- 跨午夜的事件按 occurrence 落在「今天」的那一段展示，不要因为 DTEND 在明天
  就把整条藏起来。

### 5.2 待办（tasks）

- 范围：今天到期、已经逾期、以及「今天要做」的无时刻待办（与 `/app` 今日
  待办同一语义，不要自己发明一套）。
- **未完成在前**，已完成在后（已完成可更淡）。
- **逾期**用 `warning`，不要用 `danger`（没人在 widget 里删除）。
- 勾选框**仅可写模式**出现（第 8 节）。只读模式显示静态方框或纯文字状态，
  点了不能发请求。

### 5.3 重要日期（dates）

- 默认**不占栏**。当天（`boardDate` / 用户 tzid）的 dates 按
  `generated_kind` 在**日期文字后面**画小图标，可多个；没有则什么都不画。
  `occurrenceDueKey` 判断是不是今天。其它 kind 忽略。
  - `birthday` → Cake
  - `anniversary` → Heart
  - `custom_date` → CalendarHeart
- `?sections=dates` 仍打开旧栏（联系人显示名 + 相对日）。
- 数据源是 **Highlights 派生日历**（生日、纪念日等），窗口默认未来 `days`
  天（query `days`，默认 7，合理钳制比如 1–31）。
- 这里的「Highlight」是日历名，不是视觉高亮。视觉强调留给下一项日程。

---

## 6. 两个不得混用的「highlight」

英文里很容易把两件事都叫 highlight。中文文档与代码注释必须分开说：

| 词 | 指什么 | 出现在 |
|---|---|---|
| **Highlights** | 系统生成的只读派生日历（生日、纪念日） | `dates` 区块、集合 slug `highlights` |
| **下一项强调** | 下一项 / 进行中日程的 `brand` 视觉 | 英雄区、events 行 |
| **`#` / `@` 芯片** | 标题里的标签与提及的可视化 | 行内 chip，**不要**叫 highlight chip |

不要把 `#tag` 画成 Highlights 日历那种纪念日样式，也不要把生日行做成 `#tag`
芯片。代码里芯片组件不要命名为 `HighlightChip`。

---

## 7. `#tag` / `@mention` 芯片

解析必须与 `/app` **同一套共享 lib**（从 `LinkedText.vue` 抽纯函数，放到
`frontend/src/lib/`）。Widget **不准** import `LinkedText.vue`：那个组件
内部 `RouterLink` 到 `/app`，并且会打 tags 列表查询。

渲染规则：

- 识别出的 `#tag`、`@mention` 画成小芯片：`rounded-sm`、略深的底
  （`bg-brand/10` 或 `surface-sunken`）、字号与行内文字一致。未知 `#tag`
  可以不着色，但仍是芯片形态，不要当普通字符串切开一半。
- **token / widget cookie 模式：芯片不是链接。** `<span>`，没有
  `RouterLink`，没有 `href="/app/..."`。kiosk 点了会跳进要登录的 `/app`，
  或者把 token 页换成登录页。
- **会话模式：可以**把芯片链到 `/app` 对应列表或详情，但这是可选项，不是
  验收必须。即使做了，也要用普通 `RouterLink` / `<a>`，不要为了这一点把
  `LinkedText` 整颗拖进来。
- 芯片只是可视化。标签的权威存储仍是 `CATEGORIES`，提及仍是正文里的
  `@name (kind.id.id)` 语法；widget 不提供编辑。

---

## 8. 交互

默认是**展示**。能点的东西越少越好。

### 8.1 没有 chrome 按钮

没有「今天 / 刷新 / 主题 / 新建 / 打开应用」工具栏。主题走 query（见第 10
节），刷新走轮询与 `visibilitychange`。

### 8.2 `⋯` 菜单

- 位置：根容器右上角，不占据独立顶栏高度（叠在内容上或贴在英雄区角落）。
- 视觉：`text-xs`（约 12px），`text-content-muted`，hover / focus
  `text-content`。不要 40% 透明当「静」。不是品牌色、不是汉堡、不是齿轮。
- 点击打开一个**极小**的本地菜单（widget 自己写，不要 import 完整
  DropdownMenu 重件；如果用 Reka 原语，也只准这一处，且不得连带 Dialog）。
- 菜单里只放不影响「一眼看完」的次要项，例如：手动刷新、在 `/app` 打开
  （仅会话模式）、关于/只读提示。不要放新建。
- **`?chrome=0`：不渲染这颗按钮，也不要留下占位。** OBS、电视、截图用。

### 8.3 勾选待办

仅当 **可写** 时渲染真正的 checkbox：

可写 = 当前是 `meridian_session` 会话 **且** query `interactive` 不是 `0`。

只读（widget Bearer、`meridian_widget` cookie、或 `?interactive=0`）不发
写请求。乐观更新规则与 `/app` 相同（失败回滚）；写接口用既有
`POST /api/v1/tasks/{id}/complete`，不要在 widget API 上再开一个写入口。

### 8.4 点击事件行

第一版**不要**打开编辑抽屉。会话模式下点击跳 `/app` 日历对应事件是可选项；
token 模式点击无效果（`cursor-default`）。不要为预览去 import
`EventPreview` / `Dialog`。

### 8.5 键盘与焦点

kiosk 往往没有键盘。不要注册 `/app` 那套全局快捷键（`c` 新建、`/` 命令面板
等）。可写模式下 checkbox 自身可聚焦即可。`⋯` 要能键盘打开。焦点环用
`brand`。

---

## 9. 动效

时长与曲线沿用 11 的三档：`120 / 180 / 240ms`，`--ease-out` / `--ease-in`。

| 允许 | 不允许 |
|---|---|
| 勾选颜色过渡（120ms） | 列表项入场、交错飞入 |
| `⋯` 菜单淡入（180ms） | 时钟数字翻牌、滚动计数 |
| 下一项条**可选**的缓慢呼吸（见下） | 玻璃、模糊、视差、shimmer 扫光 |
| 离线点出现/消失的透明度 | 超过 240ms 的位移；阻塞输入的动画 |

**下一项呼吸：** 英雄区那一条可以用 ~3s 周期、极低幅度的透明度或
`brand` 背景呼吸，让墙上的屏幕「还活着」。默认可以开；
`prefers-reduced-motion: reduce` 下**必须关掉**，只留静态 `brand` 强调。
不要让整列列表一起呼吸。

减弱动效与 `/app` 同一条全局 CSS，不要在 widget 组件里各写各的。

---

## 10. Query string 与 hash

SPA 读取，**不要**把这些参数原样转给 API（`days` 除外，它可以作为
`GET /api/v1/widget/today` 的查询参数）。

| 参数 | 值 | 默认 | 说明 |
|---|---|---|---|
| `theme` | `dark` \| `light` \| `auto` | `auto` | 只影响 `.widget-root` 所属文档的 `.dark`，不要改用户在 `/app` 的持久偏好 |
| `sections` | `events,tasks,dates` 的子集，逗号分隔 | `events,tasks`（dates 不默认开） | 未知名忽略；`?sections=dates` 可强制开栏 |
| `days` | 正整数 | `7` | 重要日期窗口；前端与 API 都要钳制 |
| `chrome` | `0` 隐藏 `⋯` | 显示 | 其它值当显示 |
| `interactive` | `0` 强制只读 | 跟鉴权走 | 会话可写也被关掉勾选 |
| `token` | `wdg_…` | 无 | **优先放 hash**：`/widget?chrome=0&theme=dark#token=wdg_…` |

Token 处理顺序：

1. 先读 `location.hash` 里的 `token=`；没有再读 `?token=`。
2. 若来自 query：`replaceState` 删掉 search 中的 `token`，建议写回 hash，
   以免刷新丢失，同时让后续导航的 `Referer` 带不上它。
3. 把明文放进内存，请求 widget API 时带 `Authorization: Bearer`；同源可再
   `POST /api/v1/widget/session` 换 `meridian_widget` cookie。
4. **API 侧忽略一切 query/hash token。** 这是安全边界，不是风格问题。

其它 query（`theme` `sections` `days` `chrome` `interactive`）保留在
地址栏，方便 OBS / KDE 把整段 URL 存成配置。

---

## 11. 鉴权 UX

`/widget` 路由必须是公开页（不要 `requiresAuth`）。**永远不要**把未登录
用户送去 `/login`——OBS 会停在登录表单上，而操作者不一定看得到那个源。

| 状态 | 界面 |
|---|---|
| 有会话或有效 widget 凭据 | 正常看板 |
| 完全未认证（无 cookie、无 token） | **安静的缺 token 态**：一句说明需要会话或 `#token=`，不要大按钮「去登录」，不要 Setup 式插画 |
| token 无效 / 已吊销 | 同样安静，文案改成凭据无效；不要 401 弹 Toast 连环炸 |
| 实例尚未 `/setup` | 跟现有全局守卫即可（没有用户就没有可展示的数据） |

缺 token 态仍然使用 `surface` + `content-muted`，居中或靠上的一行字，
与空状态同一气质。

可写 / 只读不要用横幅大字「只读模式」——缺勾选框本身就是说明。`⋯` 里给一句
提示即可。

---

## 12. 刷新

不做 WebSocket，不做 SSE。

1. **可见时每 5 分钟**拉一次 `GET /api/v1/widget/today`（`refetchInterval`，
   `document.visibilityState === 'visible'` 才跑）。
2. **`visibilitychange` 变为 visible** 时立刻拉一次。
3. **用户时区的午夜**切到新的一天：用 `users.default_tzid` 算下一次本地
   0:00，到点刷新（并让时钟日期跟着变）。不要用浏览器时区凑合。
4. 时钟本身每分钟跳一次即可，对齐到下一分钟，**不要**秒级定时器。
5. 请求失败：**保留上一份数据**，在角落显示一颗 4px 左右的离线点
   （`content-muted` 或 `warning`），不要清空、不要整页 ErrorState、不要
   盖全屏遮罩。恢复成功后点消失。
6. 首次加载可以做与行高一致的短骨架；有缓存后的后台刷新用「就地淡化」
   （11 的 7.6），不要每次轮询都拆 DOM。

---

## 13. 空状态

每个空区块**一句**安静的话，例如「今天没有安排」「没有待办」「近几天没有
生日或纪念日」。

- 不要主按钮「新建事件 / 添加任务」——widget 不能创建。
- 不要 `EmptyState.vue` 那套图标 + 按钮 + `<Kbd>`（那是 `/app` 的）。
- 三个区块都空时，时钟和下一项（无下一项就那句空文案）仍在，不要换成一张
  插画。

---

## 14. 隔离规则

硬约束，code review 按这个拒：

1. `components/widget/**`、`views/widget/**`、`layouts/WidgetLayout.vue`
   **不得** import `components/{calendar,tasks,contacts,shell,history,admin}/**`。
2. **不得** import `components/ui/` 的 Dialog、Command、Data Table，以及
   会把 FullCalendar / 命令面板拖进来的任何东西。Checkbox 若用 shadcn，只准
   勾选这一处；更稳妥是 widget 本地 20 行的框。
3. **不得** import `LinkedText.vue`、`EventPreview.vue`、`TaskEditPanel.vue`
   这类带路由或编辑器的 `/app` 组件。`#` / `@` 解析走 `src/lib/*` 纯函数。
4. **不得**为 widget 安装 Naive UI、Element Plus、Ant Design Vue、第二套
   图标库或第二套 CSS 变量。图标若需要，继续 `@lucide/vue`，且少用。
5. 允许：Vue、vue-query、Pinia（主题）、`src/api/` 里 widget 自己的客户端、
   `src/lib/` 纯函数、`src/styles/main.css` 的 token、`vue-i18n`。
6. 构建上 widget 路由必须能单独瘦身：不要在 `WidgetLayout` 静态 import
   `AppLayout` 或日历引擎。

`/app` 可以继续 import `components/ui/**`；这条隔离是单向的。

---

## 15. 反模式

写 widget 时对照。出现任一条就是实现错了：

- 把 `/app` 的 `AppShell` / 侧栏 / FAB 藏起来冒充小窗
- 用 viewport `sm:` / `md:` 代替 `.widget-root` 的 container query
- 只做 400×300、宽屏上仍是一条细清单（宽档没有大时钟）
- 未认证 `router.push('/login')`
- API 从 query string 读 `token`
- 把 `mrd_…` MCP token 当 widget 凭据
- 未认证或 token 鉴权下出现可点的完成勾选
- 空状态带「新建」
- 列表 enter 动画、时钟翻牌、玻璃拟态、整页 loading 遮罩
- 芯片组件名叫 `HighlightChip`，或把生日行画成 `#tag`
- import `LinkedText` 好让芯片能点
- 为 widget 单开 Element / Naive
- 失败刷新把列表清空
- 秒级时钟定时器
- 发明 WebSocket 「顺便做掉」

---

## 16. 嵌入配方

以下 URL 里的 `https://meridian.example` 换成实例的 `server.base_url`。
token 用 `meridian widget-token issue` 得到的 `wdg_…`。**发给不能登录的
环境时必须用 hash，不要 `?token=`。**

### 16.1 KDE（Plasma）网页小部件

1. 桌面右键 → 添加部件 → 找 Web Browser / 网页（名称随发行版不同）。
2. URL 填已登录会话能用的同源地址，例如
   `https://meridian.example/widget?theme=auto`；
   或填只读地址
   `https://meridian.example/widget?theme=dark&chrome=0#token=wdg_…`。
3. 把部件拉到约 400×300 做最低档验收；再拉大，确认列数跟着变。
4. 会话方案依赖桌面浏览器把 `meridian_session` 带上；带不上就改用 hash
   token。

### 16.2 Chrome / Chromium 应用窗口

```text
chromium --app=https://meridian.example/widget?theme=auto
```

已登录 profile 会带会话 cookie，可勾选待办。无头机或专用 profile 用：

```text
chromium --app=https://meridian.example/widget?theme=dark&chrome=0#token=wdg_…
```

窗口缩到 400×300 与放到显示器一侧都应可读。不要指望 `--app` 里再弹出登录
页能被好好操作。

### 16.3 OBS Browser Source

1. 来源 → 浏览器。
2. URL：

   ```text
   https://meridian.example/widget?chrome=0&theme=dark#token=wdg_…
   ```

3. 宽度 / 高度按场景：小窗用 400×300；片头背景用 1920×1080，应走到宽档三列。
4. 勾选「当不可见时关闭源」（可选）；重新可见时 SPA 会走 `visibilitychange`
   立即刷新。
5. 不要把 `wdg_…` 写在 `?token=` 里——OBS 日志、场景 JSON、浏览器源属性都
   可能被复制；hash 仍然会出现在场景文件里，所以 token 按只读、可吊销来
   管理，泄露就 `widget-token revoke`。

`widget.frame_ancestors` 控制谁能 iframe 嵌 `/widget`（CSP
`frame-ancestors`，默认 `'self'`）。OBS 多数不是 iframe，是独立 CEF；KDE
部件则可能是嵌入视图，需要把对应 origin 写进该键。改完下一请求生效，见
[09-settings.md](09-settings.md)。

---

## 17. 组件库边界

[ADR 0010](adr/0010-frontend-component-library.md) 给 `/app` 与 `/admin`
选定了 shadcn-vue。本条**不推翻** 0010：

- token（OKLCH、间距、时长）继续共用；
- widget **不**再引入另一套库；
- widget **不**把 Dialog / Command / Data Table / Sidebar / FullCalendar
  拉进自己的图；
- 需要的控件（行、区块标题、芯片、可选 checkbox、`⋯` 菜单）放在
  `frontend/src/components/widget/`，前缀清晰，例如 `WidgetChip.vue`、
  `WidgetOverflowMenu.vue`。

第三次出现再抽组件的规则（11 的 6.3）对 widget 仍然适用。不要提前造
`WidgetDesignSystem`。
