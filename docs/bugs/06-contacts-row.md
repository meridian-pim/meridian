# 06 · 联系人行：括号次要标识、备注、描边、悬停

状态：已完成

范围：**中**（同一 `ContactsList` + 一次加厚 list item）。本批 3 条。

主要文件：`frontend/src/components/contacts/ContactsList.vue`、`src/meridian/api/schemas/contacts.py`（`ContactListItemOut`）、`src/meridian/api/v1/contacts.py`（`_list_item` / `list_contacts`）、相关单测与生成的 `schema.d.ts`。

不要顺手改：`AddressbookCollectionNav.vue`（[02](02-addressbook-context.md)）；`ItemContextMenu.vue`；`ContactDetail` 姓名下的 `job · org`；`ContactForm`；字母索引 `grouping.ts`；新建时是否清掉上一行高亮。

## 怎么修

同文件 + 一次 API 加厚，**不必拆子代理**。括号、备注、浮窗共用加厚后的 list item，不要 hover 再 `GET /contacts/:id`。可与 [04](04-draft-and-selection.md)、[05](05-list-tags-hover.md) 同一轮。

子代理 `model`：**`cursor-grok-4.6-xhigh`**。

修完跑：`contacts` 列表相关单测 / `test_contacts_schemas.py`。子代理不要 commit。

---

## 人名后浅色括号次要标识；右侧备注第一行

- **现象：** 行上只画 `display_name`。人名后没有括号。右侧仅在多本通讯录时画通讯录名，**从不画备注**。`ContactListItemOut` 没有 `nickname` / `notes` / 邮箱。
- **位置：** `ContactsList.vue` 的 `displayName`、姓名 span、右侧 span。投影表 `ContactIndex` **已有** `nickname`、`organization`、`job_title`、`notes`（NOTE，已 unescape，含换行）。邮箱在子表 `contact_emails`。没有 phonetic 列。
- **思路：** 加厚 `_list_item`：带出 `nickname`、`notes`（浮窗再用 `job_title`）。邮箱本地部分对当前页 id 批查 `contact_emails`（preferred 优先），不要新表。前端 `secondaryLabel(item)` 优先级：
  1. `nickname` trim 非空且与 `display_name` 不全等（忽略大小写）
  2. 否则 `organization`（ORG 可只取 `;` 前第一段；等于 FN 则跳过）
  3. 否则首选邮箱 `@` 前本地部分（与主名相等则跳过）
  全部跳过则**不渲染括号**。括号 `text-content-muted`。备注：按 `\r?\n` 只取第一段，trim 空则整段不画；过长 `truncate`。右侧抢位：有备注优先备注；无备注仍画多本时的通讯录名（归档 17）。不要新组件。

## 选中查看详情或编辑时列表行加描边

- **现象：** 选中只有 `bg-surface-sunken text-brand`，没有 ring。详情和编辑都靠 `route.params.id` → `selectedId`。
- **位置：** `ContactsList.vue` 行 button 的 `:class="item.id === selectedId && 'bg-surface-sunken text-brand'"`。
- **思路：** 现有底色上加 inset ring（对齐 [04](04-draft-and-selection.md) / [05](05-list-tags-hover.md) 的 2px brand）。顺带 `aria-current="true"`。不要整行实心 brand。

## 联系人悬停浮窗信息增加并美化

- **现象：** 行没有 Tooltip/HoverCard。过长姓名直接 truncate。列表不带 tags（`list_contacts` 只在筛选时查 tag）。
- **位置：** `ContactsList.vue`；对照日历条 Tooltip。`HoverCard` 已装未用。点行仍走 `ResponsiveDetailPanel`，不要再做点击 Popover 预览。
- **思路：** 复用 `Tooltip`（或与 03 同一套美化后的浮窗）。内容：姓名、括号次要标识、公司/职位、电话/邮箱、备注截断、标签芯片（`Badge` + `tagBadgeStyle` + `useTagColors`）。同一轮 list item 加 tags（页级 `TagService.list_for_resources`，事件列表已这样）。过长 `line-clamp`。Tooltip 包在 `ItemContextMenu` **内部**，不要改共享菜单。不要改 `ContactDetail` 芯片配色。
