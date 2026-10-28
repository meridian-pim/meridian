# 02 · 侧栏全选与可见性持久化

状态：已完成

范围：**中**（两个 filter store + 侧栏标题交互 + 文档）。本批 3 条。

主要文件：`frontend/src/stores/calendarFilter.ts`、`frontend/src/stores/addressbookFilter.ts`、`frontend/src/components/shell/AppSidebar.vue`、`frontend/src/layouts/AppLayout.vue`（若要把全选状态传入）、`CalendarCollectionNav.vue` / `AddressbookCollectionNav.vue`（可选暴露 id 列表）、`docs/11-ui-design.md` §11、相关 store / shell 单测。

不要顺手改：[03](03-overview-home-settings.md) 的今日页日历多选（那是另一套 overview 偏好）；[04](04-create-event-ux.md)；不要把显隐改成跟账号走的云端设置。

## 怎么做

**先文档与 store 契约，再 UI；日历与通讯录可并行。**

1. （须串行 / 主会话）改 `docs/11-ui-design.md`：侧栏集合显隐改为「可持久到 localStorage 的 UI 偏好」；与主题、侧栏折叠同类。完成前不要开冲突的 docs 编辑。
2. （可并行，最多 2 路）`calendarFilter` 持久化 + `addressbookFilter` 持久化（含 `setAllVisible` / 读盘）；各自单测。文件不重叠。创建后必须等齐。
3. （须串行，等 2）`AppSidebar` 标题旁全选 Checkbox（或 indeterminate）：需知道当前集合 id 列表——可由 slot props / 小 composable / 导航组件向上报告，避免复制两套列表逻辑。日历与通讯录同一交互。
4. 子代理不指定 `model`。不要同时改 `OverviewView`。

做完跑：`calendarFilter` / `addressbookFilter` / `shell` 相关单测；手动：勾选 → 刷新仍在；标题旁全选/全不选。子代理不要 commit。

---

## 文档：侧栏显隐可持久

- [x] **目标：** `docs/11` 不再写「侧栏勾选日历显隐不写 localStorage」；改为与其它 UI 偏好一致可持久，并点名 key 归属 Pinia store。
- **位置：** `docs/11-ui-design.md` §11.1 / §11.3 及任何「纯本地不持久」的侧栏句；`calendarFilter.ts` / `addressbookFilter.ts` 文件头注释与文档对齐。
- **思路：** 只改契约表述，不在本条写实现。为 03 的 overview 偏好铺同一叙述。

---

## calendarFilter / addressbookFilter 持久化与全选 API

- [x] **目标：** 隐藏 id 列表读写 localStorage；提供「全部可见 / 全部隐藏」；刷新后保持。日历与通讯录 key 分开（id 空间本就独立）。
- **位置：** `frontend/src/stores/calendarFilter.ts`、`addressbookFilter.ts`；可对照 `stores/ui.ts` 的读写模式；单测目录 `stores/__tests__/`。
- **思路：** 复用 `ui.ts` 的 localStorage 习惯（常量 key、读失败当默认全可见）。`hiddenIds` 为空 = 全选。增加 `setAllVisible(ids, visible)` 或 `hideAll(ids)` / `showAll()`，不要新建第三个 filter store。不把业务集合列表缓存进 localStorage。

---

## 侧栏标题旁全选 Checkbox

- [x] **目标：** 「我的日历」「我的通讯录」标题后有复选框：全选 / 全不选；部分选中时为 indeterminate。点单项仍用现有行内 Checkbox。
- **位置：** `AppSidebar.vue` 的 `SidebarGroupLabel` 一带；或 `AppLayout` + 两个 `*CollectionNav` 协作。i18n：`app.shell.calendars` / `addressbooks` 旁 `aria-label`。
- **思路：** 不要新建侧栏组件库；最小改动把「当前 ids + 全选控件」接上 store。折叠为 icon 模式时全选可隐藏或只留在 tooltip 可及处（与现有 label 行为一致即可，不新发明折叠 UX）。
