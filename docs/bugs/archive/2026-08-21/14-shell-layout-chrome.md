# 14 · 外壳布局与快捷键

范围：**小**（壳层、设置、登录、共用表单提示）。本批 10 条。

主要文件：`CreateFab.vue`、`AppShell.vue`、`AppTopbar.vue`、`AppBreadcrumb.vue`、`MobileTabBar.vue`、`NaturalDateInput.vue`、`CollectionPicker.vue`、`SettingsView.vue`、`LoginView.vue`、`router/index.ts`。

不要顺手改：双新建菜单 / `new=1`（[02](02-create-menu-url.md)）、命令面板搜索（[01](01-search-command-palette.md)）。

---

## 手机 FAB 挡住列表右下角操作

- **现象：** 盖住回收站「恢复」、设置底部保存、列表末行；Toast 也在右下。
- **位置：** FAB `fixed ... size-12`；主内容没有对应 `padding-bottom`。Toaster `bottom-right`，`mobile-offset` 只避开底栏。
- **思路：** 主内容与 Toast 都加上 FAB 高度 + 安全区。或列表行操作改到左滑 / 不靠最右。恢复按钮不要和 `+` 重叠。

## 「今天 / 明天 / 下周」按浏览器时区

- **现象：** 资料时区是东京、电脑是上海时，点「今天」可能和日历「今天」差一天。
- **位置：** `NaturalDateInput.dateAfter` 用 `new Date()` 本地年月日。重复规则 until 同类。
- **思路：** 统一 `todayInZone(auth.user.default_tzid)`。原生 `type="date"` 的清除按钮与日历图标不要叠在 `right-7`。

## 集合选择器底下永远挂着只读说明

- **现象：** 全是可写日历时也显示「外部或系统生成的集合不能作为写入目标」。
- **位置：** `CollectionPicker` 提示无 `v-if`。
- **思路：** 仅当列表里出现只读项、或当前选中只读、或 filter 模式看到只读时才显示。

## 每页都显示「Meridian > 当前页」面包屑

- **现象：** 手机上标题出现三次。§5.1 外壳图没有面包屑。
- **位置：** `AppBreadcrumb` 在所有 `/app` 子路由渲染。
- **思路：** `/app` 用户侧去掉面包屑。管理端若需要再留。

## 手机底栏和侧栏主导航重复；次级页没有选中态

- **现象：** 「更多」里先看到底栏已有的四项。进搜索/回收站/设置时底栏无 `aria-current`。
- **位置：** `MOBILE_TAB_NAV = APP_PRIMARY_NAV`。
- **思路：** Sheet 里主导航可以保留（汉堡等价），但「更多」Tab 在次级页应呈选中。搜索进面板后「更多」高亮。不要从底栏再拆第五个搜索 Tab。

## 路由切换不重置 `#main-content` 的滚动

- **现象：** 设置里滚下去再进日历，新页从半截开始。
- **位置：** `scrollBehavior` 滚 window；真正滚动的是 `#main-content`。
- **思路：** 路由 afterEach 把 `#main-content` `scrollTop = 0`（有 savedPosition 的后退除外）。或子路由 onActivated 重置。

## 主题按钮用月亮表示「跟随系统」

- **现象：** `auto` 时顶栏永远是月亮；设置页是三选一。
- **位置：** `themeIcon = theme === 'light' ? Sun : Moon`。
- **思路：** auto 用单独图标（或 Monitor）。点击循环仍可，但要能看出现在是跟随。与设置三选一对齐即可，不要两套交互。

## 非日历页按 `t` 用浏览器本地今天，还会带上当前 query

- **现象：** 资料时区 ≠ 系统时区时可能差一天；搜索页的 `q` 会被带到日历。
- **位置：** `AppShell` `isoToday()`；日历页用 `todayInZone`。
- **思路：** 全局 `t` 与日历页同一天：`todayInZone(default_tzid)`，query 只设 `view`（可保留）+ `date`，不要 `...route.query`。

## 登录失败把用户名和密码一起标成无效

- **现象：** 密码错误时两个输入都 `aria-invalid`。
- **位置：** `usernameInvalid = errorMessage !== null` 绑在两个框上。
- **思路：** 认证失败标在密码上（或表单级一句话，不要两个框都红）。Setup 校验失败标具体字段。

## 设置页外观立即生效、资料必须保存；冲突稿不能填回

- **现象：** 改时区不点「保存资料」就离开会丢。412 后「你的修改」只是不能点的原文。用户名灰掉无说明。
- **位置：** `ui.setTheme` 立刻写 localStorage；profile 只在 submit。
- **思路：** 主题区块标明「立即生效」。资料区未保存离开要提示，或时区也即时保存（若 API 允许）。冲突提供填回。用户名旁一句「登录名不可改」。顶栏刷新按钮（§11.6）本批顺手：图标按钮 + `r`，不要只靠快捷键。
