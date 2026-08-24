# 01 · 待办右键删除对比度

状态：已完成

范围：**小**（一个 token 用错）。本批 1 条。

主要文件：`frontend/src/components/ui/context-menu/ContextMenuItem.vue`。

不要顺手改：[05](05-list-tags-hover.md) 的待办行芯片/描边；[02](02-addressbook-context.md) 的集合菜单；实心 `Button variant="destructive"` 的 `--destructive-foreground`。

## 怎么修

同文件，**不必拆子代理**。主会话改 `ContextMenuItem` 的 destructive 文字色。

修完跑：待办行右键相关单测（`taskRow.spec.ts` / `itemContextMenu` 若有）；深浅主题各看一眼删除项。子代理不要 commit。

---

## 待办列表右键删除过浅且像点不了

- **现象：** 待办行走 `ItemContextMenu` 的 Reka `ContextMenu`，删除项 `variant="destructive"`。浅色几乎白字白底，深色近黑压在 raised 菜单上，对比极低，看起来像禁用。点了有时会先走未保存再 `requestDelete()`，没有确认框。日历/工时那条 Teleport 菜单已经用 `text-destructive`，所以只有 Reka 这条发虚。
- **位置：** `ContextMenuItem.vue`：`data-[variant=destructive]:text-destructive-foreground`。`--destructive-foreground` = `--color-brand-contrast`（浅=白、深=近黑），那是给实心危险按钮用的反色字。`ItemContextMenu.vue` 删除项 `variant="destructive"`。对照：`DropdownMenuItem` 用 `text-destructive`（`--color-danger`）。
- **思路：** 对齐 `DropdownMenuItem`：菜单里 destructive **用 `text-destructive`**，不要 `text-destructive-foreground`。不要改全局 `--destructive-foreground`（会伤实心 Button）。不要为「点不了」加透明层修补。只读时 `canDelete` 仍禁用。联系人右键删除会一起变好，这是同一组件，允许。
