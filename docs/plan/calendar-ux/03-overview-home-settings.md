# 03 · 今日页可配置

状态：已完成

范围：**大**（新偏好模型 + 设置 UI + Overview 消费）。本批 3 条。

主要文件：新建或扩展的 overview 偏好 store（建议 `frontend/src/stores/overviewPrefs.ts` 或并入 `ui.ts` 若仍小）、`frontend/src/views/app/SettingsView.vue`、`frontend/src/views/app/OverviewView.vue`、`frontend/src/components/overview/*`、`locales`、`docs/11-ui-design.md`（补今日偏好一句）、overview 相关单测。

不要顺手改：[02](02-sidebar-select-all-persist.md) 的侧栏 `hiddenIds`（今日「显示哪些日历」是**独立**多选，默认全选，不跟侧栏显隐绑死）；[04](04-create-event-ux.md)；Widget `TodayView` / `/api/v1/widget/today`（本轮 Web 今日页用现有 list API）。

## 怎么做

**先偏好模型与文档，再设置页与 Overview 可并行。**

1. （须串行）定 prefs 形状 + localStorage + 默认值（见下）+ `docs/11` 补一句；完成前不要开 Settings/Overview 大改。
2. （可并行，最多 2 路）设置页区块；Overview 按 prefs 拉数/显隐。创建后必须等齐；不要两路同时改同一 store 文件。
3. 子代理不指定 `model`。不要同时改 `calendarFilter.ts`。

做完跑：overview / settings 相关单测；手动：改设置 → 回今日页生效；三块全关则隐藏今日视图（路由仍可进空态或占位，产品表述：隐藏今日内容区）。子代理不要 commit。

**默认值（已定）：**

| 区块 | 范围默认 | 含已完成 | 日历 |
|---|---|---|---|
| 日程 | 今天 | 否 | 全选（空列表=全选语义） |
| 待办 | 今天 | 否 | 全选 |
| 重要日期 | 近 7 天 | （无完成态则忽略） | — |
| 区块开关 | 三块都开；全关则今日内容区隐藏 | | |

「近 x 天」：数字 **1–30**，默认 **7**。另有选项「今天」「近 x 天」「未来全部（不含已完成）」；仅「今天」「近 x」可勾选是否含已完成。

---

## overview 偏好模型（localStorage）

- [x] **目标：** 可读写上述默认与用户覆盖；刷新保留；跟账号无关。
- **位置：** 新 store 或 `ui.ts` 旁支；key 常量与 `ui.ts` 同风格；`docs/11` §11.1 表增一行。
- **思路：** 不要走 admin 设置注册表或新 REST。校验 x∈[1,30]。日历多选存 id 列表；空=全选（与待办 URL `calendar` 空义可对齐，但本 prefs 独立）。

---

## 设置页：今日视图区块

- [x] **目标：** `/app/settings`（或现有用户设置页）增加「今日」分区：三块各自范围、近 x 输入、是否含已完成、日程/待办日历多选、三块显隐。
- **位置：** `SettingsView.vue` + 必要时 `components/settings/OverviewPrefsForm.vue`；i18n `app.settings.*`。
- **思路：** 复用现有 Checkbox / Input / 多选模式（可看待办 `TaskFilters` 或集合勾选），不新开设置框架。保存即写 store（无「应用」二步，除非现页已有显式保存模式则跟齐）。

---

## Overview 消费 prefs

- [x] **目标：** `OverviewView` 按 prefs 决定窗口、过滤日历、是否请求/渲染各 Panel；全关时不展示三块（空态说明去设置打开）。
- **位置：** `OverviewView.vue`、`recentTasks.ts` / `window.ts` 等纯函数（窗口与「含已完成」过滤尽量下沉可测函数）。
- **思路：** 继续用现有 `fetchEventOccurrences` / `fetchTasks` / `fetchHighlights`；不要接 Widget API。生成类日历是否排除：保持现状（现有 `generatedIds` 逻辑），本批不重新定义 Highlights 产品语义。侧栏隐藏的日历**不**自动同步到本多选。
