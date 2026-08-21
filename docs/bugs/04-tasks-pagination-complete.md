# 04 · 待办列表假空与完成即消失

范围：**大**（后端 today 窗口 + 前端分页过滤 + 完成态分组）。本批只 3 条。

主要文件：`src/meridian/api/v1/tasks.py`、`TasksView.vue`、`TaskList.vue`、`grouping.ts`、`complete.ts`。

不要顺手改：快速添加文案与日历选择（[12](12-tasks-edit-and-quickadd.md)）、行上逾期样式（[16](16-tasks-remaining.md)）、`RefreshingFrame`（[07](07-refreshing-frame.md)）。

---

## 「今天 / 全部」首页被旧任务占满，空状态藏掉「加载更多」

- **现象：** 用了一段时间后打开「今天」显示「今天没有待办」；「全部」顶部是一年前的条目。符合条件的项卡在后面页。
- **位置：** 前端 today/all/overdue 把 `start` 设成 365 天前；后端按 `instance_start` 升序每页 50。`groupTasks` 再滤掉非今日。`TaskList` 在 `groups.length === 0` 时只渲染 `EmptyState`，「加载更多」在 `v-else`。
- **思路：** 游标分页后不要再在客户端 `.filter()` 掉整页（docs/11 11.4c）。today 窗口在服务端就包含逾期 + 今天，排序「逾期在前、再按今天」。全部不要靠把 start 拉到一年前再滤。空列表但 `hasMore` 时仍要能加载更多，或自动连拉直到有可见项 / 没有更多。补 API 与前端测试。

## 无日期或远期截止的快速添加，成功但看不见

- **现象：** 默认在「今天」敲标题回车，Toast 成功，列表仍空。到期选明年同理。
- **位置：** 无日期只在 `all`/`completed` 返回；today/upcoming 的 `applyView` 不收无日期。`upcoming` 90 天，`all` 的 end 仍是 now+180d。
- **思路：** 无日期策略选一个并写进空态说明：(a) 今日底部「没有截止日期」组，today API `include_undated`；或 (b) 添加成功后若当前视图看不见，跳到「全部」并打开该条。远期 due 要么放宽 all 的 end，要么添加后跳到能看见的视图。不要只 toast。

## 勾选完成像删除，也没有撤销

- **现象：** 「今天」勾掉逾期待办行直接没了；「将至」也不留已完成。没有完成 Toast / 撤销。文案 `app.tasks.toast.completed` 从未调用。
- **位置：** `today` 完成后不再把逾期算进窗口；`upcoming` 丢掉已完成；completed 组默认折叠。
- **思路：** 当前视图里完成先留在原位（透明度变化，§8.4），给带撤销的 Toast，几秒后再按视图规则消失或进折叠组。「将至」明确不展示已完成的话，Toast 必须能撤销。乐观更新失败要回滚到原行。
