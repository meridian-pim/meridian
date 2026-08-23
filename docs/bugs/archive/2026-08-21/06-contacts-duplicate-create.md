# 06 · 联系人重复创建

范围：**小**（基本都在 `ContactEditor.vue`）。本批 4 条。

主要文件：`ContactEditor.vue`、`ContactForm.vue`、`ContactsView.vue`。

不要顺手改：头像裁剪 / HEIC（[17](17-contacts-remaining.md)）、「更多信息」折叠（[13](13-contacts-list-and-form.md)）。

---

## 编辑未关就「新建」会复制出另一条

- **现象：** 正在改某人，再点新建 / 按 `c`，标题变「新建」，表单仍是刚才那个人。保存再创建一条。
- **位置：** `openCreate()` 只把 `editorMode` 设为 create。`watch(open)` 仅在 open 变为 true 时 `resetFromProps()`。编辑器已打开时 open 不变。
- **思路：** `watch([open, mode])`，进入 create 一律 `resetFromProps()` 成空白 draft。已打开且 dirty 时先走未保存确认，确认后再重置。对照事件编辑器对 `mode` 的 watch。

## 创建成功但头像失败后再保存会重复建档

- **现象：** 资料已建好，头像失败只出 Toast，编辑器仍是 create。再保存又一条同名。
- **位置：** `createContact` 成功后立刻 `uploadContactPhoto`；后者抛错进 `catch`，没有记下已创建 id。
- **思路：** 创建成功立即把 `mode` 切到 edit、记下 id/etag，再上传头像。头像失败只报头像错，保存按钮变成更新这条。不要把整次保存当失败。

## 保存中 Ctrl/Cmd+S 仍会再提交一次创建

- **现象：** 按钮会 disable，快捷键仍能在第一次请求进行中再触发 `save()`。
- **位置：** `save()` 开头没有 `if (submitting) return`；`submitting` 在校验之后才置位。
- **思路：** 一进 `save` 就拦。快捷键也看 `submitting`。创建请求走单飞，不要并行两个 `createContact`。

## 保存进行中点关闭，界面关了请求还在写

- **现象：** 转圈时点取消/遮罩，对话框马上关，过一会列表冒出刚「取消」的联系人。
- **位置：** `requestClose`：`if (!dirty || submitting) { open = false }`。
- **思路：** `submitting` 时关闭无效（或只取消尚未发出的请求）。已发出的创建不能装成取消。可关时若 dirty 仍走确认。
