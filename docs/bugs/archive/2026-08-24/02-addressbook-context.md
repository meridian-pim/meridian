# 02 · 通讯录选择列表右键

状态：已完成

范围：**中**（抄日历 nav 已有菜单，不新后端）。本批 1 条。

主要文件：`frontend/src/components/contacts/AddressbookCollectionNav.vue`、`frontend/src/components/contacts/__tests__/addressbookCollectionNav.spec.ts`。

不要顺手改：待办**条目**右键（[01](01-task-context-delete.md)）；联系人行（[06](06-contacts-row.md)）；`CalendarCollectionNav.vue` 已有的改名/改色/详情，除非要给日历菜单加「显示/隐藏」；`CollectionDetail.vue`（只懂事件+待办）；脚部「通讯录管理」链接。

## 怎么修

同文件，**不必拆子代理**。照抄 `CalendarCollectionNav` 的 ContextMenu 三项模式，动作换成 `patchAddressbook`。

日历选择列表**已经有**重命名、改颜色、查看详情（归档 10）。本批缺口几乎全在通讯录侧栏。

修完跑：`addressbookCollectionNav.spec.ts`（对齐 `calendarCollectionNav.spec.ts` 的 `openMenu` + rename / color）。子代理不要 commit。

---

## 左侧日历 / 通讯录选择列表支持右键快捷操作

- **现象：** 侧栏「我的日历」每项已有右键：重命名、改颜色、查看详情（只读集合藏改名/改色）。侧栏「我的通讯录」只有勾选显示/隐藏，**没有** ContextMenu。改名/改色/删除只在 `/app/addressbooks` 管理页。
- **位置：** `AddressbookCollectionNav.vue`：Checkbox + 色点 + 名。`AppLayout.vue` 在联系人路由挂这份 nav，**没有** `@details`。API 已有 `patchAddressbook({ name, color })`；`CalendarRenameDialog` 在 `row.type === 'addressbook'` 时已走通讯录 patch；`CalendarColorPicker`、`canRename` 可复用。没有集合级「设为默认」API（`is_default` 是待办排序预设，别用）。
- **思路：** 复制 `CalendarCollectionNav` 里那约 40 行菜单，不要抽第三套 `CollectionContextMenu`，不要用 `ItemContextMenu`（那是资源菜单）。只读用同一个 `isReadonlyCollection` 藏改名/改色。Dialog 复用 `CalendarRenameDialog`（`:show-timezone="false"`）和 `CalendarColorPicker`。显示/隐藏继续靠勾选；右键加「显示/隐藏」可选，与 Checkbox 同一 `useAddressbookFilterStore`。删除不进菜单（管理页已有）。**不要做「设为默认」。** 详情：本批最小刀可以只做改名+改色；若做详情，给 `AppLayout` 接 `@details`，**新**一个薄面板（名/色/来源/`resource_count` + `fetchContacts({ addressbooks: [id], limit: 8 })`），不要把通讯录塞进 `CollectionDetail`（它会打 `/events`、`/tasks`）。
