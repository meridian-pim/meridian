# 17 · 其余联系人问题

范围：**小**。前序 [06](06-contacts-duplicate-create.md) / [13](13-contacts-list-and-form.md) 未覆盖的中低项。

主要文件：`ContactsList.vue`、`ContactPhoto.vue`、`AvatarCropper.vue`、`MultiValueField.vue`、`OtherInfoSection.vue`、`grouping.ts`、`fields.ts`。

---

## 改过头像后列表仍是旧图

- **现象：** 详情对了（`?v=etag`），列表 `contactPhotoPath(id)` 无 cache buster。
- **思路：** 列表同样带 etag 或更新时间。保存成功 invalidate 列表 query。

## 字母索引只覆盖已加载的一页，中文挤爆

- **现象：** 超过 50 人时点「Z」可能没有。中文姓各成一组，`w-4` 无滚动。
- **思路：** 索引按当前已加载项生成并标明「仅已加载」；或按 `sort_name` 做服务端字母游标。中文按拼音首字母归入 A–Z（若已有 sort_name 规则），不要一个字一组。索引列可滚动。

## 头像裁剪叠在编辑 Dialog 里；HEIC 直接拒绝

- **现象：** 两层 overlay 同 z；相册默认 HEIC Toast 失败；文案写滚轮。
- **思路：** 裁剪替换编辑层内容或关掉外层滚动。`accept` 加 HEIC，上传前转 JPEG（浏览器能解码才转，否则说明「请用 JPG/PNG」）。触屏文案不要写滚轮。

## 电话/邮箱类型是 96px 文本框，不是下拉

- **现象：** 选项藏在 datalist，手机看不出能选「手机/工作」。
- **位置：** §10.3 写的是「类型下拉」。
- **思路：** 换成 `Select`，允许「自定义」再出输入框。

## 通讯录选择藏在「更多」里；没有可写本时错误打在姓名上

- **思路：** 多本通讯录时 create 短表单也要能看见存在哪本。`noWritableAddressbook` 不要赋给 `fnError`。没有可写本时禁用保存并在集合处说明。

## 「其它信息」挤占默认短表单且不折叠

- **思路：** 未知 `X-*` 放进折叠分区（§8.4 / 计划 8.4）。长值 `break-all`。不要出现在姓名/电话/标签和「添加更多」之间的主路径上。

## 宽屏一点选列表突然变窄；深链不滚到那一项

- **思路：** 分屏占位或过渡见 [08](08-responsive-detail-panel.md)。`selectContact` 后 `scrollIntoView`；不在当前页则先按 id 拉详情（已有）并在列表加载到该项后滚动。locale 的 `selectPrompt` 未选中时用上。

## 别人改过同一条时未保存编辑被覆盖；冲突摘录缺字段

- **思路：** 与日历 [10](10-calendar-draft-timezone.md) 相同：dirty 时不因 etag watch 重置。stash 含地址、日期、标签、姓名分项。

## 常用（preferred）电话/邮箱在界面上不存在

- **思路：** locale 已有 `preferred`。多值行加星标；详情把 preferred 放第一或标「常用」。保存已往返该字段，接上 UI 即可。

## 按通讯录筛空时像「还没有联系人」

- **思路：** 区分「这本是空的」和「还没有任何联系人」。空态添加应写到**当前筛选的那本**（可写时）。`clearFilters` 也清 addressbook。

## 其它低优

- 详情顶栏窄屏：返回 + 历史 + 编辑 + 删除换行或历史进菜单。
- 姓名下 `show-selected-tags` 与下面 `TagInput` 重复：表单里关其中一处（[09](09-smart-text-tag-input.md) 修完徽章可删后，这里只留 TagInput）。
- 列表和详情标所属通讯录名称（「全部」视图下重名可区分）。
