# 日历 / 今日 / 侧栏 UX（GitLab #35 #37 #38 #39）

拖选创建可改时间并可选事件或待办；待办列表默认「全部」且深色着色行复选框可读；今日页可在设置里配置范围与区块；侧栏「我的日历 / 通讯录」可全选并把可见性存本地。

对照：[GitLab #35](https://code.everpast.cn/hexianglong/Meridian/-/work_items/35)、[#37](https://code.everpast.cn/hexianglong/Meridian/-/work_items/37)、[#38](https://code.everpast.cn/hexianglong/Meridian/-/work_items/38)、[#39](https://code.everpast.cn/hexianglong/Meridian/-/work_items/39)、[11-ui-design](../../11-ui-design.md) §11、[00-product](../../00-product.md)、现有 `frontend/src/stores/calendarFilter.ts` / `addressbookFilter.ts` / `ui.ts`、`OverviewView.vue`、`CalendarView.vue`、`SettingsView.vue`。

## 怎么做

一次只做一批。做完再开下一批。

- 子代理模型：无额外要求时不指定 `model`（走自动/继承）；用户点名再用指定模型
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小改多条捆在一起。复杂项一批只做一两个。

## 批次

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-task-list-contrast-default.md) | 小 | 2 | 对比度与默认视图独立、改动面小，先清掉 #37 |
| [02](02-sidebar-select-all-persist.md) | 中 | 3 | 侧栏全选 + localStorage；并改 docs/11「不持久」表述，供 #38 沿用同一套 UI 偏好写法 |
| [03](03-overview-home-settings.md) | 大 | 3 | 今日页可配置；接 02 的「UI 偏好可持久」约定 |
| [04](04-create-event-ux.md) | 大 | 4 | 创建事件/待办交互；与今日设置文件不重叠，但自身复杂，单独一批 |

默认一次只做一批。文件不重叠时：

- **01 与 02 可同一轮**（待办列表 vs 侧栏 filter / AppSidebar）。
- **03 须等 02**：都动 `docs/11-ui-design.md`；03 的 overview 偏好写法对齐 02 改完的「可持久 UI 偏好」。
- **04 可与 03 同一轮**（`CalendarView` / `EventEditor*` vs `OverviewView` / `SettingsView`，文件不重叠）。若同一轮：先开 03 最多 4 路等齐，再开 04；不要和 03 同时改 `docs/11`（04 若需补一句创建交互，等 03 的 docs 段落地后再改，或并进 04 串行 docs 步）。
- 不要和任意批同时改 `frontend/src/components/ui/checkbox/Checkbox.vue` 全局样式时又改 TaskRow 专用 class 而不约定优先级——对比度优先在行级 / 语义 token，避免全局 Checkbox 破坏其它页。

没写「并行」的项，执行时当串行或主会话做。

## 需求 / 决策落在哪一批

| 原句 / 决策 | 批 |
|---|---|
| #37 深色着色行完成复选框对比度 | 01 |
| #37 待办列表默认「全部」视图 | 01 |
| #39 侧栏标题旁全选 / 全不选 | 02 |
| #39 可见范围持久化（localStorage + Pinia） | 02 |
| #39 通讯录与日历同款 | 02 |
| #38 今日页设置：范围 / 日历多选 / 区块显隐 | 03 |
| #38 「近 x 天」数字 1–30，默认 7 | 03 |
| #38 默认：日程·待办=今天、重要日期=近 7 天；不含已完成；日历全选；三块都显示 | 03 |
| #35 拖选后编辑器可改时间，日历实时更新 | 04 |
| #35 点新建时日历上显示可拖待建选区 | 04 |
| #35 拖完短菜单选事件或待办 | 04 |
| #35 切全天保留日期部分 | 04 |
| 偏好存 localStorage + Pinia，不走云端设置注册表 | 02、03 |

## 本轮明确不做

- 云端用户 prefs / 设置注册表存侧栏或今日配置。
- 改 Widget `/widget/today` 的服务端契约（今日 Web 页用现有 events/tasks/highlights 查询即可）。
- 重写 FullCalendar 引擎或新建第二套日历。
- 重写 `docs/plan/phase-*.md`；重写已采纳 ADR 正文。
- 为对比度引入新组件库或换掉 shadcn Checkbox 根组件（除非行级 token 不够再评估）。
