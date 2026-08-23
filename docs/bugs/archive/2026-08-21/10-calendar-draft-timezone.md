# 10 · 日历编辑草稿与时区

范围：**大**（编辑器 watch、时刻换算、集合筛选 watch）。本批 4 条。

主要文件：`EventEditor.vue`、`EventEditorFields.vue`、`CalendarView.vue`、`eventTime.ts`。

不要顺手改：全天 DTEND（[05](05-calendar-allday-reminder.md)）、快捷预设（[11](11-calendar-quick-create.md)）。

---

## 编辑中 refetch 会盖掉未保存内容

- **现象：** 改到一半切走再回来，表单回到服务器版本，没有确认。冲突「重新载入」也走同一条路。
- **位置：** `watch([open, mode, resourceId, loaded])` 一变就 `applyDraft` 并重写 `baseline`。
- **思路：** 有 dirty 时不要用服务器数据盖表单。只在打开、换资源、用户点「重新载入」时重置。etag 变了可以 Toast「数据已在其它设备修改」+ 重载按钮，不要静默覆盖。`conflictDraft` 要在重置后仍能展示。

## 墙上时间和时区字段不是同一套时区

- **现象：** 事件在纽约、用户在上海时，开始/结束按用户时区显示，选择器却是事件 tzid。一改时间再保存被按事件时区重新解释，挪出几个小时。
- **位置：** `isoToDateTimeLocal(..., props.timeZone)`，合并时强制 `tzid: fromEvent.tzid`。保存 `dateTimeLocalToIso(form.start, form.tzid)`。
- **思路：** 表单里的数字和 tzid 必须同一套。推荐：datetime-local 按 **事件 tzid** 显示（选择器是什么区，框里就是那个区的墙钟）。用户默认时区只用于「新建」的初始 tzid。换 tzid 时转换墙钟而不是保持 ISO 瞬间再误读。补跨时区往返测试。

## `?calendar=` 会关掉所有其它日历，刷新再关一次

- **现象：** 详情点 `@关联日程`，侧栏只剩那一个。日历列表再请求，勾选又被清掉。
- **位置：** `watch([route.query.calendar, collections])` 对每个集合 `setVisible(id === target)`，`immediate: true`。
- **思路：** 按 §9 深链：「只把那一个日历重新勾上并提示，不动其它」。依赖不要包含整个 `collections` 数组每次刷新；只在 `query.calendar` 变化时执行一次，然后从 URL 摘掉该参数（与 `id` 高亮相同）。

## 冲突恢复只展示标题一行

- **现象：** 412 后点重新载入，表单回服务器版本；「你的修改」折叠里只有 summary。
- **位置：** `EventEditorFields` 冲突折叠；`handleConflict`。
- **思路：** stash 至少包含时间、地点、描述、标签、日历、rrule、提醒。提供「用我的修改填回」而不是只能看一眼。有 dirty 时的静默覆盖先按本批第一条修。
