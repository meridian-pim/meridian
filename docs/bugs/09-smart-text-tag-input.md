# 09 · 智能输入与标签

范围：**中**（事件 / 待办 / 联系人标题都用）。本批 4 条。

主要文件：`SmartTextInput.vue`、`TagInput.vue`。

不要顺手改：待办快速添加占位符「明天」（[12](12-tasks-edit-and-quickadd.md)，日期不进智能语法，见 [18](18-by-design.md)）；`@显示名 (type.id.id)` 的存储格式（按设计，见 [18](18-by-design.md)）。

---

## `@` / `#` 建议失焦不关闭，且被滚动容器裁切

- **现象：** 点别处列表还在；描述框在抽屉底部时被 `overflow-y-auto` 裁掉。
- **位置：** `SmartTextInput` 无 blur 关闭；列表 `absolute` 未 portal。
- **思路：** 失焦 / Esc / 点外面关闭。下拉 portal 到 body，z-index 高于 Dialog（§6.2）。键盘：`role="listbox"`、`aria-activedescendant`（§10.2a）。

## 选中的标签徽章不能去掉

- **现象：** `#` 选了之后输入框下出现徽章，没有 ×。快捷添加没有 `TagInput`。
- **位置：** `showSelectedTags` 只渲染文字。
- **思路：** 徽章带删除；删掉从 `extractedTags` / 表单 tags 移除。快捷层与完整表单共用同一套「已选标签」。

## 标签输入框点一下建议就关上

- **现象：** 鼠标点进输入框，Popover 闪一下关掉。
- **位置：** `Input` 既是 `PopoverTrigger`（click toggle）又 `@focus="open = true"`。
- **思路：** 打开只跟 focus / 有草稿走，不要用 Trigger 的 click toggle。或 `modal={false}` + 手动 `open`，去掉 Trigger 的默认 toggle。

## 标签建议只能鼠标点

- **现象：** 方向键 / Enter 选不了建议。
- **位置：** 焦点在真正的 `<Input>` 上，旁边 Command 列表没有 `CommandInput`。
- **思路：** 不要套会抢焦点的 Command。普通 listbox：上下移动、Enter 选中、过滤用当前草稿。与 `SmartTextInput` 的 `#` 补全键盘行为对齐。
