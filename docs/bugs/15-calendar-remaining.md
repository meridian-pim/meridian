# 15 · 其余日历问题

范围：**小**（日历模块收口，可一次做完或再拆）。前序批次未覆盖的中低项。

主要文件：`CalendarView.vue`、`CalendarEngine.vue`、`CalendarToolbar.vue`、`EventDetails.vue`、`EventPreview.vue`、`deepLink.ts`、`hitTo.ts`、`RecurrenceEditor.vue`。

---

## 搜索 / 深链用 UTC 日期前缀当「哪一天」

- **现象：** `instance_start` 为 UTC 晚上时，上海用户格子上是第二天，搜索带的是 UTC 那天，日视图空。
- **位置：** `hitTo.ts` / `occurrenceOnAnchorDate`：`slice(0, 10)`。
- **思路：** 锚点日用用户 `default_tzid` 格式化（与 `eventDayKey` / 今日页 `openEvent` 相同）。全天 DATE 值不要经时区换算。补非 UTC 夹具。

## 全天 `instance_start` 在西时区提前一天

- **现象：** 全天若是 UTC 午夜，洛杉矶画在前一天。
- **位置：** `isoToDateInput` / 网格 `allDay: true` 直接把 ISO 交给 FullCalendar。
- **思路：** 全天只传 `YYYY-MM-DD`，不要带时刻的 ISO。与 [05](05-calendar-allday-reminder.md) 的 DTEND 开闭区间一起测。

## 点空白格建事件时详情面板还开着

- **现象：** 快捷创建叠在分屏详情上。点另一条事件会关掉详情改成预览。
- **位置：** `onSelect` 只关 `previewOpen`；`onEventClick` 关 `detailOpen`。
- **思路：** 开始选区时关详情（清 URL id）。点事件：已在看这一条则只开预览或保持详情，不要关了再开导致闪（预览闪烁见下）。

## 「查看详情」不能删、不能复制，也看不到重复/提醒

- **现象：** 要删只能关掉详情再点预览。状态显示 `CONFIRMED`。
- **位置：** `EventDetails`；§7.1 预览才是「详情 / 编辑 / 删除」。
- **思路：** 详情补删除 / 复制（只读日历隐藏写操作）。展示 rrule、提醒、时区。状态走编辑器同一套 i18n。

## 分屏门槛是内容区 1200px，笔记本基本走抽屉

- **现象：** 侧栏展开后 1366/1440 仍是全高抽屉盖住日历。
- **位置：** `layoutWidth >= 1200` 量内容列。
- **思路：** 阈值按设计就是内容宽 1200，不要私自改。若实在难用，单独立项改 §4.7，不在本批改数字。本批只避免开关时 `aside` ⇄ `Drawer` 闪一下（根因在 [08](08-responsive-detail-panel.md)）。

## Agenda 空状态画在日历下面

- **现象：** 空态不是 `absolute inset-0`，被 `overflow-hidden` 裁掉。月/周/日算出空文案但不上屏。
- **思路：** Agenda 空态叠在引擎上（与 ErrorState 一样定位）。侧栏全关时月/周/日给一句「筛选把日历藏起来了」。

## 周/日视图固定滚到 08:00

- **现象：** 晚上打开先看到上午。
- **位置：** `scrollTime: '08:00:00'`。
- **思路：** 打开「今天」时滚到 now 附近；看别的天仍 08:00。主题切换不要整份 `calendarOptions` 重算把滚动弹回（低优）。

## 工具栏再点当前视图四个按钮全灭；窄屏标题被挤没

- **现象：** 再点「周」高亮全没，实际还是周。加载中工具栏因 `v-if="engineRef"` 是空的。
- **思路：** ToggleGroup 不可为空。引擎加载中也渲染工具栏，网格用与月/周同几何的骨架（不要 `sr-only`）。窄屏标题换行或进菜单，不要和四个视图抢同一行。

## 请求失败盖住整张日历

- **现象：** 翻月失败半透明错误层挡住旧数据。
- **思路：** 已有网格时顶部条 + 重试，不要 `absolute inset-0`。无数据才用整页 ErrorState。

## 集合未加载时只读事件暂时能拖；触屏看不出只读

- **思路：** 集合未知时当只读（`startEditable: false`），不要拖了再弹回。触屏锁图标常显，不要只 `group-hover`。

## 撤销删除只有 5 秒；「仅此次」没有撤销

- **思路：** §7.3 可进回收站的删除用 Undo Toast。实例删除若不能整条恢复，Toast 要说清楚；能恢复则与 `scope=all` 同样给撤销。默认范围是「仅此次」，这条更要能撤。

## 重复规则没有「每 n 周」；空星期等于隐含 DTSTART

- **思路：** locale 已有 interval，补控件。每周 0 个 weekday 时不要生成光秃 `FREQ=WEEKLY`，或明确显示「每周的开始日」。复杂 RRULE 只读 +「此规则由其它客户端设置」。

## 时区/日历/标签 Popover 与 modal 同 z-50

- **思路：** Dialog 内的 Popover 设 `modal` 或提高 z-index，避免点选项被当成点对话框外。

## 拖拽重复事件先问范围，成功无 Toast

- **思路：** 按 §7.4 可以先乐观。取消必须弹回。成功给短 Toast 或不动（选定一种）。只读在 `startEditable: false` 时不要开拖。

## 历史版本叠在编辑器上

- **思路：** 开历史时关编辑器，或历史作为编辑器内抽屉。恢复后按 dirty 规则重置表单（[10](10-calendar-draft-timezone.md)），不要 watch 乱盖。

## 其它低优

- 预览长标题无折行；复制对话框 title/description 同一 key。
- 无标题事件格子是空的，预览才写「无标题」；`aria-label` 在 title 空时也要设。
- 详情锁无 aria 名称。
- 校验失败用「添加标题」当错误文案；结束早于开始无前端校验。
- 预览点同一条先关再开会闪：点事件条不要当 Popover 外点击。
- URL 无 `date` 时 setup 用当时时区算一次「今天」，auth 到达后应校正。
- 快捷键在按钮聚焦时仍翻日历：`shouldIgnoreHotkey` 把 Dialog 内非输入焦点也算在内，或编辑器打开时不注册日历快捷键。
