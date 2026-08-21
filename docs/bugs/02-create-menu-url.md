# 02 · 新建菜单与 `new=1`

范围：**中**（顶栏 + FAB + 命令面板 + 三个目标页的 query 合并）。本批只 2 条。

主要文件：`CreateFab.vue`、`AppTopbar.vue`、`CommandPalette.vue`、日历 / 待办 / 联系人 View 对 `query.new` 的消费。

不要顺手改：FAB 挡恢复按钮（[14](14-shell-layout-chrome.md)）、各页新建默认时刻（[11](11-calendar-quick-create.md) / [12](12-tasks-edit-and-quickadd.md)）。

---

## 桌面「新建」和 `c` 弹出两套菜单

- **现象：** 宽屏点顶栏新建或按 `c`，底栏附近再冒出一份同样的菜单。FAB 按钮 `md:hidden`，菜单经 Portal 仍受 `ui.createMenuOpen` 控制。
- **位置：** `CreateFab` 与 `AppTopbar` 两个 `DropdownMenu` 都绑 `ui.createMenuOpen`。
- **思路：** 只留一个受控菜单。桌面只用顶栏；手机只用 FAB。`c` 在日历 / 待办 / 联系人页应直接新建当前类型（§12.1「按当前页决定建什么」），不要再开菜单；其它页才开菜单。两个触发器不要共享同一个 `open`。

## `new=1` 冲掉当前视图、日期和筛选

- **现象：** 九月月视图点「新建 → 事件」回到默认周视图 + 今天；待办「将至」+ 标签变成无筛选的「今天」。
- **位置：** `goNew` 一律 `router.push({ name, query: { new: '1' } })`，整份 query 被替换。
- **思路：** 合并 query：`{ ...route.query, new: '1' }`。已在目标页则 `replace` 只加 `new`。消费后只删 `new`，不要 `replaceState({})` 把 view / date / tag 清掉。跨页时保留目标页自己的默认 query，不要把搜索页的 `q` 带到日历（`t` 快捷键的同类问题见 [14](14-shell-layout-chrome.md)）。
