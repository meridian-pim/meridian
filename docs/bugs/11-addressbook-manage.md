# 11 · 通讯录管理（多本）

范围：**中**。本批 1 条。仿日历管理，不要发明第三套交互。

主要文件：`CalendarsView.vue`（模板）、新建 `AddressbooksView.vue`、`CalendarCollectionNav.vue`（模板）、新建 `AddressbookCollectionNav.vue`、`nav.ts`、`router/app.routes.ts`、`AppLayout.vue`、`api/collections.ts`（`fetchAddressbooks` / create / patch / delete 已有）。

不要顺手改：日历右键（[10](10-collection-context.md)）、联系人表单字段。

## 怎么修

**可并行**（不同文件）：

1. 页面：`AddressbooksView` 按 `CalendarsView` 抄（列表、新建、改名、颜色、删除）。路由 `/app/addressbooks`。
2. 选择器：`AddressbookCollectionNav` 只在联系人页挂进 `AppLayout` `#collections`。项上勾选过滤，**不要**在列表底再放「通讯录管理」（和 04 一样只留脚部）。
3. 脚部：`APP_FOOTER_NAV` 加在日历管理旁边，文案「通讯录管理」。

右键改名/颜色/详情可复用 10 的菜单模式；本批至少要有管理页 + 选择器 + 脚部入口，右键能抄 10 就抄，抢文件就下一刀再补。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 通讯录也可以有多本，管理和选择跟日历一样

- **现象：** API 已有多本 addressbook。联系人页只有下拉筛一本。没有管理页，侧栏没有「我的通讯录」，脚部没有入口。
- **位置：** `ContactsView` 的 addressbook `Select`；`fetchAddressbooks`。没有 `app-addressbooks` 路由。
- **思路：** 和日历对齐：侧栏选择器（联系人页）+ 脚部「通讯录管理」+ 管理页 CRUD。选择器不要再重复管理链接。联系人页顶上的下拉可以留着或改成与日历工具栏同一套，不要三处。
