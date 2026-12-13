# 01 · 搜索命令面板

范围：**大**（命令面板架构 + 搜索 API + 导航）。本批只 2 条。

主要文件：`CommandPalette.vue`、`AppTopbar.vue`、`AppShell.vue`、`nav.ts`、搜索 locale。

不要顺手改：搜索页筛选芯片（[03](03-overview-search-chips.md)）、`SmartTextInput` 的 `@` 补全（[09](09-smart-text-tag-input.md)）。

---

## 顶栏和 `/` 打开的面板搜不到内容

- **现象：** 中间搜索框写着「搜索事件、待办、联系人」，按 `/` 或 `⌘K` 只能筛导航 / 新建 / 主题。
- **位置：** `AppTopbar` 只调 `openCommandPalette()`；`CommandPalette` 没有 `fetchSearch`。
- **思路：** 按 [11-ui-design.md](../../../11-ui-design.md) §5.1 / §12.1：假输入框打开的就是「搜索 + 导航 + 动作」。输入非空时调 `GET /api/v1/search`，结果按事件 / 待办 / 联系人分组，点中走现有 `hitTo` 深链。导航与动作组保留在空查询或结果下方。 debounce、错误、空结果回显关键词。最后一项「查看全部结果」进 `/app/search?q=`。

## 搜索页从主导航消失

- **现象：** 侧栏、底栏、命令面板都没有搜索。完整筛选页只能手输 URL 或点 `#标签`。
- **位置：** `APP_PRIMARY_NAV` / `APP_FOOTER_NAV` / `MOBILE_TAB_NAV` 都没有 `app-search`。
- **思路：** 不把搜索塞进四项主 Tab。命令面板有结果后提供「打开搜索页」；脚部导航或面板空态加一项「搜索」即可。手机「更多」Sheet 里也能进。不要和今日抢主 Tab。
