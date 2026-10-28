# 06 · 日程重叠布局选项

状态：已完成

范围：**大**（设置保存、账号状态联动与 FullCalendar 事件布局共同影响多种视图）。本批 2 条。

主要文件：frontend/src/views/app/SettingsView.vue、frontend/src/views/app/CalendarView.vue、frontend/src/components/calendar/CalendarEngine.vue、frontend/src/components/calendar/CalendarEventBar.vue、frontend/src/locales/zh-CN.ts、frontend/src/locales/en-US.ts、frontend/src/locales/zh-CN/calendar.ts、frontend/src/locales/en-US/calendar.ts、docs/11-ui-design.md。

不要顺手改：[07](07-related-calendar-items.md) 的详情关联查询；不要改日历创建/拖拽、时间记录时间轴或只读覆盖层；不要用 localStorage 保存账号同步模式。

## 怎么做

**先串行更新显示契约，再 2 路并行设置与布局；两路必须等 05 完成后启动。**

1. （须串行 / 主会话）更新 docs/11-ui-design.md：说明日程显示模式属于跨设备同步的用户资料偏好，布局仍在现有 FullCalendar 封装内完成。完成前不要开前端并行工作。
2. （可并行，2 路）设置一路：SettingsView.vue、根级中英文 locale、settings.spec.ts；布局一路：CalendarView.vue、CalendarEngine.vue、CalendarEventBar.vue、calendar 子目录中英文 locale、engine.spec.ts / calendarView.spec.ts / calendarEventBar.spec.ts。设置路用现有 updateMe() 与 auth.applySession()；布局路读取 auth.user 的已保存模式。不要两路同时改相同文件，也不要修改 05 已定的 API schema。
3. 主会话等两路全部完成后收口；确认三种值贯通 UI、账号响应与日历引擎，再执行本批验证。

做完跑：frontend/src/components/settings/**tests**/settings.spec.ts、frontend/src/components/calendar/**tests**/engine.spec.ts、calendarView.spec.ts、calendarEventBar.spec.ts。手动切换三种模式并刷新/换设备登录，确认选择同步且布局即时生效。子代理不指定 model（除非用户点名），创建后必须等齐；有在跑的子代理则先等待。子代理不要 commit。

---

## 设置中选择并同步显示模式

- [x] **目标：** 在现有设置「外观」区提供三个清楚的选项：「直接叠加」「全部分开」「避免文字遮挡」；首个是默认值，修改后保存到当前账号并立即更新页面，刷新或跨设备登录仍保持。
- **位置：** SettingsView.vue 的 appearance 区、现有 updateMe()、useAuthStore.applySession()、设置页中英文文案及 settings.spec.ts。
- **思路：** 复用 /me 与 AuthSession 更新流程及现有 shadcn-vue 单选控件；不要增加新路由、设置框架、localStorage key、插件设置或第二个偏好 store。保存成功后以服务端 AuthSession 为准。

## 日历引擎消费三种重叠模式

- [x] **目标：** overlay 保持当前直接叠加；separate 将重叠日程全部分开；readable 仅在事件条现有文字会被相邻条遮挡或裁切时分开，其余仍叠加。模式适用于现有日历视图中会发生重叠布局的区域。
- **位置：** CalendarView.vue 到 CalendarEngine.vue 的模式传递、CalendarEngine.vue 的 FullCalendar options / eventContent、CalendarEventBar.vue 的文字可读布局，以及现有 calendar 测试。
- **思路：** 先核对 FullCalendar v7 已用配置能表达哪些布局；全部分开优先复用引擎的布局选项。文字避让以当前事件条文字在可用宽度内是否会被遮挡/裁切为准，只在现有事件渲染路径和日历组件内补足必要逻辑。复用已有事件数据与自绘条，不重写 FullCalendar、不新建第二个日历引擎或独立布局子系统。

本批已完成。readable 模式仅对 TimeGrid 中的定时事件启用选择性重排；FullCalendar v7 没有单个重叠组的公开布局接口，因此重排依赖事件节点的父定位包装层。尺寸变化、模式变化、事件重绘时会重新测量或恢复原布局；升级 FullCalendar 时需复核包装层定位行为。通过前端类型检查和 Prettier 检查；按计划执行约定未运行本地测试套件。

手工验收状态：跳过（见 [needs-human/01-manual-acceptance.md](needs-human/01-manual-acceptance.md)）。
