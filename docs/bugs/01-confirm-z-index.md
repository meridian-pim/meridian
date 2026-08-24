# 01 · 弹窗层级：放弃无效 + 确认被挡

状态：已完成

范围：**小**（同一 z-index 根因 + guard 逻辑排查）。本批 2 条。

主要文件：`frontend/src/components/common/ConfirmDialog.vue`、`frontend/src/styles/main.css`、`frontend/src/composables/useUnsavedGuard.ts`、`frontend/src/composables/useConfirm.ts`。

不要顺手改：`HistoryDrawer.vue` 业务逻辑；`RecurrenceScopeDialog.vue`；`ResponsiveDetailPanel.vue`；`TasksView.vue`/`ContactsView.vue` 的 guard（除验证修复效果）；`CalendarView.vue`（只在验证 guard 时读，不要顺手改 toolbar/filter）。

## 怎么修

同一根因（`ConfirmDialog` 与父 Dialog/Panel 同级 `z-overlay`），**不必拆子代理**。主会话先修 z-index，再验证放弃流程。

1. `main.css` 加 `--z-confirm: 55`（`DevWatermark` 已有 `z-[55]` 先例）。
2. `ConfirmDialog.vue` 两个 `AlertDialogContent`/`AlertDialogOverlay` 从 `z-overlay` 改为 `z-[var(--z-confirm)]`（或等价 Tailwind 55）。
3. 验证：历史窗口回滚确认能点击；编辑日程放弃两步都能穿透侧栏。
4. 若放弃仍不走：排查 `useUnsavedGuard.confirmLeave` discard → 第二步 `confirm()` 是否因 resolve 时序丢失返回值 → 路由 guard 拿不到 `true`。

修完跑：手动验证日程编辑放弃 + 历史回滚；若有相关单测也跑。子代理不要 commit。

---

## 编辑日程时切到别的页面提示是否保存时，点击放弃更改无效

- **现象：** 侧栏编辑日程 dirty 时切路由弹三按钮框（保存/放弃/取消）。设计上放弃是**两步**：第一步 `resolveUnsaved('discard')` 后再弹二次确认，第二步点「确定放弃」才 `confirmLeave() → true` 放行路由。若第二步确认框被侧栏/Panel 的 `z-overlay` 挡住（DOM 顺序在前），用户点不到——看起来「放弃无效」。也可能 `onUnsavedOpenChange(false)` 未带 resolve 时等价 cancel，导致关遮罩就取消。
- **位置：** `useUnsavedGuard.ts`（`onBeforeRouteLeave` 挂 `confirmLeave`）；`useConfirm.ts`（`confirmUnsaved`/`confirm`/`resolveUnsaved`/`resolveConfirm`）；`ConfirmDialog.vue`（两个 `AlertDialog`，`z-overlay`）；`CalendarView.vue` L165–174（`useUnsavedGuard`）；`CalendarView.vue` L1247 注释（同层 `z-overlay` 互挡）。
- **思路：** 抬高 `ConfirmDialog` z-index 到 55（盖住所有 overlay=50 的 Dialog/Panel）。若抬层后第二步仍不走，查 `confirmLeave` discard 分支是否正确 resolve(true) + 路由 guard 收到后放行。不要第二套 dialog，不要为每个调用方单独写 z-index。

## 项目历史记录窗口点击回滚时，确认窗口弹在历史记录窗口下层导致无法点击确认

- **现象：** `HistoryDrawer` 是 `Dialog`（`z-overlay`=50），点恢复调全局 `confirm()` → `ConfirmDialog` 的 `AlertDialog` 也是 `z-overlay`=50。确认框 DOM 在历史窗口之前挂载，层叠在下方，按钮被历史窗口内容遮盖。
- **位置：** `HistoryDrawer.vue` L159–168（`onRestore` → `confirm()`）；`ConfirmDialog.vue` L48（`AlertDialogContent class="z-overlay"`）；`DialogContent.vue` L41、`AlertDialogContent.vue` L29/36、`DialogOverlay.vue` L19 全部硬编码 `z-50`。
- **思路：** 与上一条同一修复：`ConfirmDialog` 整体抬到 z-55。这会同时修复所有「在 Dialog 内再 `confirm()`」的嵌套场景（历史窗、编辑器放弃、RecurrenceScope 等），正外部性。不要在 `HistoryDrawer` 内联 AlertDialog，不要回滚前先关历史窗。
