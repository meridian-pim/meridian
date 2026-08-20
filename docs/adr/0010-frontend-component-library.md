# 0010 · Web UI 采用现成组件库，不自己攒一套

- 状态：已采纳
- 日期：2026-08-19

## 背景

[06-conventions.md](../06-conventions.md) 第 4 节写着「Tailwind 优先；只有真正复用
的样式才抽成组件，**不预先造设计系统**」。这条在 Phase 0–7 是对的：那时前端只有一个
脚手架，任何组件抽象都是凭空猜测。

进入 Phase 8 / 9，情况反过来了。把两份任务清单摊开数一下要用到的交互控件：

- 对话框、抽屉、侧滑面板、气泡卡片、下拉菜单、右键菜单、命令面板、
  组合框、选择器、日期选择器、标签输入、开关、复选框、单选组、滑块、
  分隔线、折叠面板、标签页、滚动容器、可调分栏、表格、分页、
  骨架屏、空状态、进度条、提示气泡、Toast、面包屑、侧边栏……

`/app` 与 `/admin` 加起来大约 30 种控件、60 多个视图与组件。每一种都要处理焦点陷阱、
键盘导航、ARIA 属性、点击外部关闭、滚动锁定、层级管理、进出场动画。自己写等于把
Phase 8 的工期花在重新发明 Radix，而且必然写不对无障碍——Phase 8.6 明确要求
「键盘可完整操作主要流程」「主要交互元素有 aria label」。

同时，日历视图本身（月/周/日/Agenda + 拖拽移动 + 拖边缘改时长 + 拖空白建事件 +
重叠事件并排布局 + 跨天事件条 + 「+N」折叠 + 当前时间线 + 触摸拖拽 + DST）是一个
独立的、有大量边界情况的子问题。

原来那条约定要的是「不要在没有复用证据时提前抽象」，不是「什么都自己写」。用现成
组件库恰恰是**不造**设计系统。但字面上它确实与新做法冲突，按约定第 3 节，推翻既有
设计要先有 ADR。

## 决策

Web UI 采用三个现成方案，并在 [`docs/11-ui-design.md`](../11-ui-design.md) 里把视觉与
交互契约固定下来。

### 1. 组件库：shadcn-vue（Reka UI + Tailwind v4）

`/app` 与 `/admin` **共用同一套**。理由：

- **源码进仓库**，不是 npm 依赖。`npx shadcn-vue add button` 把组件写进
  `frontend/src/components/ui/`，之后它就是我们的代码，可以随意改。不存在
  「库不支持某个行为只能 hack」的死角，也不存在大版本升级被迫跟着走的问题。
- **Tailwind v4 原生**。现有 `frontend/src/styles/main.css` 里那套 OKLCH 语义 token
  可以直接被复用——把 shadcn 期望的 `--background` / `--primary` 等名字
  **别名**到现有的 `--color-surface` / `--color-brand`，两套命名同时可用，
  暗色仍只在现有 `.dark` 一处覆盖。不需要推倒重来。
- **Reka UI 负责无障碍**。焦点管理、键盘交互、ARIA、`data-state` 状态属性都由
  它处理，我们只写视觉层。Phase 8.6 的可访问性要求靠这一层兜底。
- 组件目录齐全，包括 `Sidebar`（`/app` 与 `/admin` 的外壳直接用）和
  `Data Table`（管理端的历史、审计、DAV 日志表格）。

代价：`components/ui/**` 是生成物，会被 `vue/multi-word-component-names` 规则打，
需要在 lint 配置里单独放行；升级组件要重新 `add` 并手工比对 diff。

### 2. 日历引擎：FullCalendar Standard

`daygrid` / `timegrid` / `list` / `interaction` 四个插件全部是 MIT。Premium 只涉及
resource / timeline 视图，个人日历用不到。

它一次性覆盖 Phase 8.2 里最贵的那些条目：月/周/日视图、重叠事件并排布局、跨天事件条、
「+N」折叠与弹层、当前时间线、全天区、拖拽移动、拖边缘改时长、拖空白选时段、触摸长按
拖拽、DST 处理。

**时区是选它的关键理由**：Meridian 的用户有 `default_tzid`，而浏览器时区未必一致。
FullCalendar v7 原生支持 IANA 命名时区（`timeZone: 'Asia/Shanghai'`），把
「后端返回 UTC ISO → 按用户配置的时区上屏」这件事变成一个配置项。

代价：v7 是 2026-07 才发布的大版本，主题体系从 `--fc-*` 变量改成「主题插件 + 调色板
CSS」，暗色默认走 `[data-color-scheme=dark]` 而非我们的 `.dark`（需要 fork 一份调色板
文件）。落地前先做 spike 验证「周视图 + 拖拽 + 命名时区 + `.dark` + 自建工具栏」，
不通就退回 v6.1 + `@fullcalendar/luxon3`。

**Spike 结论（2026-08-19）：走 v7，退路不启用。** 五项在真实 Chromium 里逐条验证
通过（浏览器时区特意设成 `America/New_York`，避免命名时区被系统时区蒙混过关）：

- `timeZone: 'Asia/Shanghai'` 下 `2026-08-19T01:00:00Z` 画在 **09:00**，
  既不是 01:00 也不是纽约的 21:00 —— 这正是选 v7 的理由；
- `interaction` 的拖拽与 resize 无水印、无授权告警，`startEditable: false` 能挡住只读事件；
- 调色板 fork 到 `frontend/src/styles/fullcalendar-theme.css` 后，暗色只认 `.dark`，
  `data-color-scheme` 保持未设置；
- `headerToolbar: false` + `useCalendarController()` 能用 shadcn 按钮完全接管工具栏。

版本锁定：`@fullcalendar/vue3@7.0.2`，插件是它的**子路径**（`daygrid` / `timegrid` /
`list` / `interaction` / `themes/classic`）而不是独立包；`temporal-polyfill@1.0.4` 是
必须的 peer，走 tree-shakeable 的 `temporal-polyfill/fns/*`，不装全局 polyfill。
日历引擎必须**路由级动态导入**（`loadCalendarEngine()`），实测独立分包
319 kB / 93.7 kB gzip + 19.5 kB CSS，主包无残留。

### 3. 服务端状态：`@tanstack/vue-query`

Phase 8.1 要求「乐观更新 + 失败回滚；`412` 冲突时提示并提供重载」。这正是 vue-query
的 `onMutate` / `onError` 回滚模型。附带请求去重、stale-while-revalidate、
以及 Phase 8「不做实时推送，用轮询」所需的 `refetchInterval`。

它**不违反** [02-project-structure.md](../02-project-structure.md) 的「Pinia 只存 UI
偏好，不缓存业务数据」——那条讲的是**持久化**（localStorage）。vue-query 的缓存是
纯内存的、有 TTL 的、随刷新丢弃的。分工反而更清晰：

- vue-query：一切来自 `/api/v1` 的数据；
- Pinia：主题、侧栏折叠、当前登录身份这类 UI 与会话状态。

## 否决的方案

**A. PrimeVue 4**

组件最全，`DataTable` 开箱带过滤、虚拟滚动、列宽调整，管理端确实省事。否决原因：

1. 要么接受 Aura/Lara 预设主题（推翻现有 OKLCH token 体系，风格偏企业后台），
   要么用 unstyled + pass-through 逐组件注入 Tailwind 类——后者的工作量不比
   shadcn-vue 少，还多一层 CSS layer 优先级配置。
2. 它的 `Paginator` 是页码模型，而 Meridian 全线是游标分页，用不上最省事的那部分。
3. 组件是 npm 依赖，行为不符合预期时只能靠 pass-through 绕。

**B. `/app` 用 shadcn-vue、`/admin` 用 PrimeVue**

两套设计语言、两份运行时、两倍认知负担，换来的只是管理端表格少写一点。
本项目第一版只有一个使用者，两边天天来回切，风格割裂的代价比省下的工时大。否决。

**C. Naive UI / Element Plus / Ant Design Vue**

组件齐全、中文生态好。但都不是 Tailwind 原生：主题走 JS 配置对象或 Less 变量，
和现有 `@theme` token 体系要做桥接层，暗色也要维护两套真值。
Element Plus / Ant Design Vue 的默认视觉是「企业中后台」，与产品定义里
「参考 Google Calendar / Tasks / Contacts，保持简洁」的目标不符。否决。

**D. Schedule-X 做日历**

默认样式好看、API 现代。但**拖拽与 resize 是商业授权插件**，而这两项是
Phase 8.2 的硬需求（验收标准第 3 条要求拖拽改时间正确写回 iCalendar）。
免费档做不到。否决。

**E. 手写 MonthGrid / WeekGrid / DayGrid**

视觉可以做到与 Google Calendar 像素级一致，没有第三方 CSS 要对抗。否决原因是
风险与工期：重叠事件的并排布局算法、跨天事件条的行分配、DST 当天的 23/25 小时、
触摸设备的长按拖拽与滚动冲突、拖拽时的实时吸附与镜像——每一项都是几天的调试，
且都是会反复回归的地方。把 Phase 8 的预算压在这上面，Calendar 之外的
Tasks / Contacts / 搜索 / 回收站会做不完。

保留退路：日历组件被包在 `components/calendar/` 内部，视图切换、数据加载、
编辑对话框都是我们自己的代码，将来真要换引擎，替换面是有限的。

**F. 不引任何库，继续裸 Tailwind**

即维持原约定。否决理由见「背景」：30 种控件 × 无障碍与键盘交互，不是
「不预先抽象」能省下的成本，而是必须付的成本，问题只是付给自己还是付给 Reka UI。

## 后果

**好的：**

- Phase 8 / 9 的工期集中在业务逻辑与数据正确性上，不花在重写对话框和日历网格上。
- 无障碍与键盘交互由 Reka UI 兜底，Phase 8.6 的验收有实现基础。
- `/app` 与 `/admin` 视觉统一，共用同一批组件与同一套 token。
- 组件源码在仓库里，没有「库不支持」的死胡同。

**代价：**

- 前端依赖从 3 个涨到约 15 个。所有新增依赖的理由记在
  [11-ui-design.md](../11-ui-design.md) 第 2 节，不允许无理由再加。
- `frontend/src/components/ui/**` 是生成物，lint 规则需单独放行，
  升级需手工比对。这个目录的边界写进设计文档，不允许把自研组件混进去。
- FullCalendar 的 DOM 与类名不归我们管，深度定制受限于它暴露的 class 钩子与
  内容插槽。「+N」弹层、拖拽镜像这类内部件只能改样式，不能改结构。
- `docs/06-conventions.md` 第 4 节的「不预先造设计系统」一句改为指向本 ADR 与
  设计文档：**不自造设计系统，但要遵守选定库的约定**。
