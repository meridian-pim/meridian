# 01 · 待办列表对比度与默认视图

状态：已完成

范围：**小**（两处独立小改，无新能力面）。本批 2 条。

主要文件：`frontend/src/components/tasks/urlState.ts`、`frontend/src/components/tasks/TaskRow.vue`、相关 `locales`、单测 `taskRow.spec.ts` / urlState 测。

不要顺手改：[02](02-sidebar-select-all-persist.md) 的侧栏；[03](03-overview-home-settings.md) 的今日页；[04](04-create-event-ux.md) 的日历创建；不要全局改 `components/ui/checkbox/Checkbox.vue` 除非行级方案证明确实不够。

## 怎么做

**同主题、文件少，不必拆。** 主会话一次做完两条。

1. （主会话）改默认 `view` + 着色行 Checkbox 对比度；补/改单测。
2. 子代理不指定 `model`（除非用户点名）。不要同时改 Overview 行样式当「顺手」。

做完跑：`frontend` 里 `taskRow` / `urlState` 相关单测；目视深色模式下逾期行复选框。子代理不要 commit。

---

## 待办列表默认「全部」

- [x] **目标：** 打开待办页且 URL 无 `view` 时，默认是「全部」，不再是「今天」。带 `?view=today` 等显式参数仍尊重 URL。
- **位置：** `frontend/src/components/tasks/urlState.ts` 的 `parseTaskSearch`（当前缺省 `'today'`）；`TasksView.vue` 若有别处写死默认一并核对；i18n 滤片文案不用为默认值改文案。
- **思路：** 只改缺省解析；不要改各视图的筛选语义或 API `view` 取值。补单测覆盖「无 view → all」。

---

## 深色着色行完成复选框对比度

- [x] **目标：** 深色模式下，列表里已着色（今日强调或逾期 `bg-warning/15` 等）的行上，完成 Checkbox 边框/未选态仍清晰可辨。
- **位置：** `frontend/src/components/tasks/TaskRow.vue`（`bg-warning/15` + `Checkbox`）；若议程/其它列表复用同一 Checkbox 且同病，只在本批触及的行组件加 class 或 token，不扩到无关页。核对 `docs/11` 的 warning / border token。
- **思路：** 优先行内给 Checkbox 更高对比的 `border-*` / `bg-*`（相对着色底）；避免改全局 Checkbox 默认。复用现有语义色，不新建主题。补/改 `taskRow.spec.ts` 能断言的 class 即可，不强行截图测。
