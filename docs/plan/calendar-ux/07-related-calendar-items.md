# 07 · 事件详情中的相近日程与待办

状态：已完成

范围：**中**（把现有事件与待办 occurrence 查询接到事件详情，并处理时区窗口和侧栏可见日历筛选）。本批 1 条。

主要文件：frontend/src/views/app/CalendarView.vue、frontend/src/components/calendar/EventDetails.vue、frontend/src/api/events.ts、frontend/src/api/tasks.ts、frontend/src/stores/calendarFilter.ts、docs/11-ui-design.md。

不要顺手改：[06](06-overlap-layout-modes.md) 的 FullCalendar 布局与设置；不要改待办详情、时间记录关联、搜索结果或日历筛选语义；不新建后端关联 API / 新子模块，除非确认现有查询无法表达所需范围。

## 怎么做

**须等 06 完成后由主会话一次做完。** 本批与 06 共用 CalendarView.vue 及 docs/11-ui-design.md，不能并行。先明确现有事件 / 待办 occurrence 查询可按窗口取数，再接详情数据与底部区块；不要在 CalendarView.vue 同时启动第二路修改。

1. 沿用日历页已有 fetchEventOccurrences / fetchTasks 查询，只为当前详情补足目标窗口数据，避免依赖当前网格视窗是否刚好覆盖。
2. 将已过滤的关联项传给 EventDetails 或由其复用现有数据接口；沿用当前事件 / 待办详情入口打开被选条目。
3. 补说明和测试：窗口边界、全天日期、隐藏日历、当前事件自身排除、空结果与待办显示开关独立。

做完跑：frontend/src/components/calendar/**tests**/calendarView.spec.ts、frontend/src/components/calendar/**tests**/occurrence.spec.ts、frontend/src/api/**tests**/tasks.spec.ts；在现有 calendar 测试覆盖详情区块的渲染与点击。手动核对时间事件前后各 1 小时、全天同一天、侧栏隐藏日历不出现、关联项点击打开对应详情。子代理不要 commit。

---

## 重叠事件详情底部展示关联项

- [x] **目标：** 点击并打开至少与另一条日程或待办时间重叠的事件详情时，在现有详情内容最下方显示其它已启用日历中的相近日程和待办；不重叠的事件不显示此分区。关联项排除当前事件，点击后进入对应事件或待办的现有详情。
- **位置：** CalendarView.vue 的事件详情打开状态与 occurrence 查询；EventDetails.vue 的详情末尾；calendarFilter.isVisible(collection_id)；现有 fetchEventOccurrences / fetchTasks；docs/11-ui-design.md §7.1 / §9。
- **思路：** 定时事件按 [start - 1 小时, end + 1 小时] 取候选，全天事件按当前用户日历时区的同一日期取候选；仅保留侧栏当前勾选日历中的 occurrence，并沿用现有任务 / 事件数据模型。候选事件或待办只要有一项与当前事件实际重叠，就显示关联区。此区块的任务查询独立于日历网格「显示待办」开关。复用现有列表查询和详情导航，不新增服务端关联 API、专属抽屉或时间记录关联。

本批已完成。前端类型检查、Prettier 检查和 `git diff --check` 均通过；按仓库约定未运行本地测试套件，未进行依赖真实服务数据的手工交互验收。

手工验收状态：跳过（见 [needs-human/01-manual-acceptance.md](needs-human/01-manual-acceptance.md)）。

回顾修正：全天关联查询仍按当前事件开始日取候选，实际重叠判断使用全天 occurrence 的完整左闭右开日期区间，因此跨日项目覆盖该日时会被识别。关联待办请求 `/tasks` 时显式排除无日期项；新参数省略时仍遵循原 `view` 规则，日历网格的「全部」查询保持兼容。
