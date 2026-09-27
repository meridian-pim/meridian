# 01 · 放弃更改后仍停在编辑页

状态：已完成

范围：**中**（共用确认框时序，不是各业务页各写一套）。本批 1 条。GitLab **#28**。

主要文件：`frontend/src/components/common/ConfirmDialog.vue`、`frontend/src/composables/useConfirm.ts`、可选 `useUnsavedGuard.ts`、`frontend/src/composables/__tests__/useUnsavedGuard.spec.ts`。视情况补 `eventEditor.spec.ts` / `taskEditPanel.spec.ts` / `contactEditor.spec.ts` 的 discard 成功路径。

不要顺手改：[02](02-dark-markdown.md) 的 `MarkdownEditor` / `MarkdownBody` / `vditor-theme.css` / `frontend/src/lib/markdown/*`；`EventEditorFields.vue` / `TaskEditForm.vue` / `ContactForm.vue`；`HistoryDrawer.vue`；`RecurrenceScopeDialog.vue`（只当参考）；为「回查看态」去改 `TaskEditPanel.editing` 或事件保存后的 `detailOpen`；设置页 `SettingsProfileForm`。

## 怎么修

**同确认框，不必拆。** 主会话一次做完。不要并行改 `ConfirmDialog.vue` 和 `useConfirm.ts`。

1. **（须串行 · 主会话）** 第二步「确定放弃」不要被 Reka `AlertDialogAction`「先关层再 @click」打成取消。复用 `RecurrenceScopeDialog.onOpenChange` 的 `queueMicrotask`（关层时若 resolve 还在才当取消），或把确定钮改成普通 `Button`（第一步「放弃」和待办范围框已是这样）。
2. **（须串行 · 同上）** 查 `useConfirm.confirm()` 开头的 `if (unsavedState.resolve) finishUnsaved('cancel')`：关第一步的同一拍里开第二步时，不要把新 Promise 直接打成 `false`。必要时把第二步延到 unsaved 关完（`useUnsavedPrompt` 里 `await confirmUnsaved` 之后再 `confirm()`）。
3. **（不必拆）** 补测：DOM 点「放弃」→「确定放弃」→ `confirmLeave === true`。现有 spec 点完放弃后立刻 `resolveConfirm(false)`，没覆盖这条。修好后若仍停在编辑页，再查调用方；当前 `onDismiss` / `maybeClose` / 路由 guard **都有** `if (await confirmLeave())` 再关，先不要改各 View。
4. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改 markdown 封装。

修完跑：`pnpm test -- useUnsavedGuard`；相关 `eventEditor` / `taskEditPanel` / `contactEditor`。手工：脏编辑 → 关/Esc → 放弃 → 确定放弃 → 离开编辑（契约是关整栏，不是回详情）。子代理不要 commit。

---

## 编辑内容时点击放弃更改后未能离开编辑页面

- **现象：** 没有独立 `/edit` 路由。事件 / 待办 / 联系人（含只读日历 overlay）都在 `ResponsiveDetailPanel`：脏了关编辑会弹两步（「有未保存的修改」→「确定放弃？」）。点「放弃」第一步能 resolve `'discard'`；点「确定放弃」后 `confirmLeave()` 经常仍是 `false`，调用方按契约停住，人还在编辑表单上。归档 `archive/2026-09-18/01-confirm-z-index.md` 的 z-index（`--z-confirm: 55`）已落地，侧栏不再挡住第二步；本条是 Action 先关层、`onOpenChange` 把关层当成取消。
- **位置：** `ConfirmDialog.vue` 的 `onOpenChange` 同步 `resolveConfirm(false)` + 第二步 `AlertDialogAction`；`useConfirm.ts` 的 `confirm()` / `finish`；`useUnsavedGuard.ts` 的 `useUnsavedPrompt`（脏 → `confirmUnsaved` → `'discard'` 再 `confirm()`）。调用方在 true 之后会关：`EventEditor.requestClose` → `CalendarView.closeEntirePanel`；`TaskEditPanel.maybeClose`；`ContactEditor` → `ContactsView.closePanel`。契约：`docs/11-ui-design.md` §10.6；`archive/2026-08-24/03-sidebar-unsaved.md`（放弃关整栏）。locale `app.tasks.discard` 等已废弃，真文案是 `common.unsaved.*`。
- **思路：** 修共用确认框时序，复用 `RecurrenceScopeDialog` 的 microtask 或普通 Button。不要第二套 Dialog，不要给各 View 单独写 z-index。不要为「回查看」加 `editing=false`。`TaskEditPanel.openHistory` 丢弃后不关编辑是相邻债，本批别动。
