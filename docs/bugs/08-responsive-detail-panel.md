# 08 · 详情分屏生命周期

范围：**大**（三页共用 `ResponsiveDetailPanel` + 全局 Esc）。本批 4 条。

主要文件：`ResponsiveDetailPanel.vue`、`useHotkeys.ts`、`AppShell.vue`、日历 / 待办 / 联系人 View 的 `layoutWidth >= 1200`。

不要顺手改：待办面板里缺「完成」按钮（[12](12-tasks-edit-and-quickadd.md)）、联系人详情顶栏挤（[17](17-contacts-remaining.md)）。

---

## 拖过约 1200px 时面板整棵卸掉，未保存内容丢失

- **现象：** 窗口拖过内容宽 1200px（或旋转平板），抽屉 ⇄ 分屏，正在改的待办表单被卸掉。
- **位置：** `v-if="split && open"` 走 `<aside>`，`v-else` 走 `<Drawer>`，互斥重挂。
- **思路：** 根节点不要 `v-if` 两套。同一棵 slot 树，只用 CSS / 是否包 Drawer 外壳切换。至少用 `v-show` 或把表单状态提到 View，不随面板类型销毁。§4.7 的 1200 阈值不用改。

## Esc 关不掉分屏详情；全局仍 `preventDefault`

- **现象：** 宽屏右侧分屏打开事件/联系人，Esc 没反应。命令面板没开时全局仍拦 Esc。
- **位置：** AppShell 的 `escape` 只关命令面板和新建菜单。分屏是普通 aside。`useHotkeys` 匹配到 handler 就 `preventDefault`。
- **思路：** §12.1：Esc = 关闭最上层弹层。栈：命令面板 → 新建菜单 → Dialog/Drawer → 分屏详情。分屏 Esc 要清 URL 里的详情 id（§7.1）。没有可关层时不要 `preventDefault`。日历/联系人补上与待办相同的页面级 Esc；有未保存草稿先确认（待办现在 Esc 不走确认，见 [12](12-tasks-edit-and-quickadd.md)）。

## 分屏没有焦点陷阱、没有点遮罩关闭

- **现象：** Tab 仍能跑到左边列表。没有遮罩。联系人抽屉 header 还是 `sr-only`。
- **位置：** split 分支只是 `aside`。
- **思路：** 分屏按设计就是两侧都可操作（§7.1），**不要**加模态遮罩和焦点陷阱。要补的是：打开时把焦点移进面板；关闭回触发行；关闭按钮可见（不要 `sr-only` 掉整行 header）。本条只修可达性，不要改成模态。

## 手机待办是全高右侧抽屉，事件编辑却是底部 sheet

- **现象：** 待办 `!h-dvh` 盖住顶栏；事件/联系人**编辑**走底部 `max-h-[80dvh]`。
- **位置：** `ResponsiveDetailPanel` 的 Drawer vs 各 Editor 自己的 Drawer。
- **思路：** §5.2 / §7.1：手机编辑/详情一律右侧 Drawer，不要底部。详情走 `ResponsiveDetailPanel`；编辑 Dialog/Drawer 与它对齐（右侧、高度不超过内容区，不要 `!h-dvh` 盖顶栏）。本批只把详情面板的 Drawer 改到不盖顶栏；各 Editor 若仍是底部，在对应模块批次改，避免一次动三套编辑器。
