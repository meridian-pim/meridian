# 13 · 联系人列表与表单主路径

范围：**中**（ContactsView + Form + Detail，不碰重复创建）。本批 8 条。

主要文件：`ContactsView.vue`、`ContactForm.vue`、`ContactDetail.vue`、`DateField.vue`、`fields.ts`。

不要顺手改：重复创建（[06](06-contacts-duplicate-create.md)）、头像 HEIC / 字母索引（[17](17-contacts-remaining.md)）。

---

## 带年份的生日跳到出生年

- **现象：** 「1990-03-15 生日」打开 1990-03-15，Highlights 窗口里是空的。链接不带事件 id。
- **位置：** `ContactDetail.calendarDate`：`year = item.year ?? 今年`。
- **思路：** 跳**今年**（若今年已过则明年）的月日，`view=day`。有 Highlights 事件则带 `id` 并勾上 Highlights 日历（§9 深链：只勾上目标、不动其它，见 [10](10-calendar-draft-timezone.md)）。不要用出生年。

## 搜索/筛选时整份列表被骨架替换

- **现象：** 每改一次搜索、标签、通讯录，列表先消失再闪 8 行骨架。
- **位置：** `listQuery` 无 `placeholderData`；`v-if="listPending"` 走 `ListSkeleton`。
- **思路：** 与待办一样 `keepPreviousData` + `RefreshingFrame` 就地淡化（用户换筛选才淡化，见 [07](07-refreshing-frame.md)）。首次无数据才骨架。

## 收起「更多信息」后，再编辑时邮箱等被藏住

- **现象：** 会话里点过收起，再打开有邮箱的联系人，默认只有姓名+电话+标签，以为丢了。
- **位置：** `ui.expandedFormSections['contact.more'] ?? defaultMoreOpen`，存了 `false` 盖掉「有值应展开」。
- **思路：** §10.1：有值的分区**每次打开该联系人时**默认展开。会话记忆只用于「这个草稿里用户刚点的收起」，换 contact id / 进 create 按有值重算。对照事件编辑器，但不要用 getter 锁死（[11](11-calendar-quick-create.md) 同类）。

## 不完整日期保存时被静默丢掉

- **现象：** 填了月忘了日（或 2 月 31 日），保存成功，日期消失，无报错。新建默认勾「不写年份」。
- **位置：** `datePayload`：`month == null || day == null` 就 `continue`。
- **思路：** 未填完的日期行阻止保存并标字段错误。非法月日同理。新建日期默认带今年，勾选才去掉年份。

## 切换联系人时详情闪成列表骨架

- **现象：** 从 A 点到 B，右侧先变成 8 行小列表骨架，再变成大头像。
- **位置：** `detailQuery` 无 placeholder；骨架几何是列表不是详情。
- **思路：** `placeholderData` 留着上一个人直到新的到达，或详情专用骨架（大头像 + 几行）。§7.6：骨架几何必须接近真内容。

## 只有职位、没有公司时职位不显示

- **现象：** 编辑里填了职位，详情姓名下是空的。
- **位置：** `v-if="contact.organization"` 才渲染 `job_title · organization`。
- **思路：** 有职或有公司就显示，缺的那一侧省略。

## 桌面编辑器保存栏跟着表单滚走

- **现象：** 展开更多后要滚过整张长表才看到保存；右上角关闭也可能一起滚走。
- **位置：** `DialogContent` `overflow-y-auto` 包着 Header、表单、Footer。
- **思路：** 与手机 Drawer 一样：只有表单滚，Header/Footer 固定。对照事件编辑器。

## 详情里点标签会关掉详情并丢掉其它筛选

- **现象：** 点 `#工作`，详情关上，URL 只剩 `?tag=`。工具栏点同一标签却保留 `/:id`。
- **位置：** `RouterLink` `{ name: 'app-contacts', query: { tag } }` 不带 params.id。
- **思路：** 合并当前 query + `tag`，保留 `params.id`。与工具栏同一条 `replace` 函数。
