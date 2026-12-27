# 11 · Web UI 设计与实现规范

本文是 `/app`、`/admin`、`/widget` 三段界面，以及公开页 `/login` `/setup` `/forbidden`
的**契约**。写新页面前先读这里，不要凭感觉定尺寸、颜色、动画时长和交互模式。

技术选型的取舍理由见 [ADR 0010](adr/0010-frontend-component-library.md)，本文只讲
「怎么做」。产品需求见 [00-product.md](00-product.md) 第二十三至二十六节，
任务清单见 [plan/phase-08-user-web-ui.md](archive/plans/phase-08-user-web-ui.md) 与
[plan/phase-09-admin-web-ui.md](archive/plans/phase-09-admin-web-ui.md)。
通用的视觉基线、交互约定和当前前端技术栈见 [13-ui-foundation.md](13-ui-foundation.md)；
本文进一步规定 Meridian 各页面的具体布局和业务交互。
`/widget` 的看板布局、嵌入与鉴权 UX 以 [12-widget-ui.md](12-widget-ui.md) 为准
（本文 5.4 只定隔离）；取舍见 [ADR 0011](adr/0011-widget-dashboard-and-url-token.md)。

---

## 1. 设计目标与判据

Phase 8 只有一条判据：

> 不依赖原生客户端，仅使用 Web UI 也足够舒服地日常使用。

**「舒服」拆成四条可验证的东西：**

1. **快。** 视图切换感觉不到等待；日历翻月不白屏；勾一个待办立刻变灰，不等网络。
2. **静。** 界面不抢戏。日历网格和列表是主角，chrome 越少越好。没有渐变、
   没有玻璃拟态、没有装饰性插画、没有会跳动的东西。
3. **准。** 拖一下就是拖一下，写回去的 iCalendar 必须对；不能编辑的东西要一眼看出
   不能编辑；别人客户端设的复杂字段绝不被我们弄坏。
4. **短。** 建一个事件、加一个联系人，默认表单短到不想逃。高级字段按需展开。

**反过来说，以下东西一律不做：**

- 需要"欣赏"的动画；
- 悬停才出现的关键操作（触摸设备够不到）；
- 超过两层的嵌套弹层；
- 为了好看牺牲信息密度的留白；
- 加载时先显示一个尺寸不同的骨架、加载完跳一下版。

---

## 2. 技术栈与依赖

| 用途          | 方案                                                                 | 备注                                                     |
| ------------- | -------------------------------------------------------------------- | -------------------------------------------------------- |
| 框架          | Vue 3.5 + TypeScript + Vite                                          | 脚手架已有                                               |
| 样式          | Tailwind CSS v4（CSS-first，无配置文件）                             | token 见第 4 节                                          |
| 组件          | shadcn-vue（Reka UI 底层），源码进 `components/ui/`                  | ADR 0010                                                 |
| 图标          | `@lucide/vue`                                                        | 线性图标，`size-4` 为默认                                |
| 日历          | `@fullcalendar/vue3@7`（插件是它的子路径）+ `temporal-polyfill` peer | 第 9 节，必须动态导入                                    |
| 服务端状态    | `@tanstack/vue-query`                                                | 第 11 节                                                 |
| 客户端状态    | Pinia（仅 UI 偏好与登录身份）                                        | 不缓存业务数据                                           |
| 表格          | `@tanstack/vue-table`（经 shadcn Data Table）                        | 仅 `/admin`                                              |
| Toast         | `vue-sonner`                                                         | shadcn 的 Toast 已废弃                                   |
| 动效          | `tw-animate-css` + Reka `data-state`                                 | `motion-v` 仅用于时间记录块，见 8.4                      |
| 日期时间      | `@internationalized/date` + 原生 `Intl`                              | 不引 moment / dayjs                                      |
| i18n          | `vue-i18n`                                                           | 第 13 节                                                 |
| 测试          | Vitest + `@vue/test-utils`；Playwright                               |                                                          |
| 详情 Markdown | `vditor`（MIT）                                                      | 第 10.2a 节；必须动态导入；自托管 `dist`，禁止运行时 CDN |

**新增依赖需要理由。** 加任何一个包之前先确认：shadcn-vue 没有对应组件、
Reka UI 没有对应原语、`@vueuse/core` 没有对应 composable。三者都没有才允许加，
并在本表补一行。

---

## 3. 设计原则

### 3.1 内容优先

界面元素分两类：**内容**（日历网格、事件条、任务行、联系人卡、表格数据）
和 **chrome**（顶栏、侧栏、工具栏、按钮）。

- chrome 用中性色，不用品牌色填充；
- chrome 的尺寸能小就小（顶栏 52px、工具栏 48px，不是 64px）；
- 内容区永远铺满剩余空间，不给"呼吸感"预留大片空白；
- 内容里的颜色来自数据（日历颜色、标签颜色、状态），不是设计师配的。

### 3.2 安静

- 品牌色 `--color-brand` **只用于**四处：主操作按钮、今天标记、焦点环、选中态。
  别处出现品牌色就是错的。
- 阴影只有三级（见 4.4），没有第四级。
- 不用渐变做背景。唯一允许的渐变是日历"+N"折叠处的渐隐遮罩。
- 分隔用 1px `--color-border-subtle`，不用阴影，不用双线。

### 3.3 快

- 路由级懒加载；FullCalendar 只在 `/app/calendar` 动态导入，不进主包。
- 骨架屏几何必须与最终内容一致（见 7.6）。
- 能乐观更新的操作一律乐观更新（见 11.3）。
- 列表虚拟化的门槛：超过 200 行才考虑；管理端表格用游标"加载更多"而非一次拉全量。

### 3.4 绝不破坏数据

这条来自 [ADR 0001](adr/0001-raw-data-as-source-of-truth.md)，在 UI 上的落地：

- UI 编辑不了的字段（复杂 VALARM、未知 `X-*`、Apple 专有属性）
  **必须可见且只读**，不能隐藏，更不能在保存时抹掉；
- 后端拒绝的破坏性写入，UI 要把拒绝理由如实显示，不要吞掉；
- 只读集合（`source_type` 为 `external` / `generated`）原文不可经写入管线改
  `raw_data`。UI 上斜纹 + 锁表示「源只读」；编辑 / 删除 / 完成 / 拖时间走覆盖层
  （[ADR 0014](adr/0014-readonly-calendar-overlay.md)），不要靠点了以后 403 来兜底，
  也不要把集合伪装成 local。

---

## 4. 设计 token

全部定义在 `frontend/src/styles/main.css`。**不要在组件里写魔法数字**——
需要一个新尺寸时，先问它能不能落到现有刻度上。

### 4.1 颜色

两套命名并存，指向同一批真值：

- **Meridian 语义名**（`--color-surface` / `--color-content` / `--color-brand` …），
  我们自己的代码优先用这套：`bg-surface`、`text-content-muted`、`text-brand`。
- **shadcn 名**（`--background` / `--foreground` / `--primary` …），
  由 `:root` 别名到上面那批，再经 `@theme inline` 暴露。
  `components/ui/**` 里的生成组件用这套，不要去改它们。

语义清单：

| Meridian token   | shadcn 别名                                  | 用途                       |
| ---------------- | -------------------------------------------- | -------------------------- |
| `surface`        | `background`                                 | 页面底色                   |
| `surface-sunken` | `secondary` / `muted` / `accent` / `sidebar` | 侧栏、表头、凹陷区         |
| `surface-raised` | `card` / `popover`                           | 卡片、浮层、对话框         |
| `border-subtle`  | `border` / `input`                           | 所有分隔线与输入框边框     |
| `content`        | `foreground`                                 | 主文字                     |
| `content-muted`  | `muted-foreground`                           | 次要文字、占位符、说明     |
| `brand`          | `primary` / `ring`                           | 主操作、今天、焦点环、选中 |
| `brand-contrast` | `primary-foreground`                         | 品牌色上的文字             |
| `danger`         | `destructive`                                | 破坏性操作、错误           |
| `success`        | —                                            | 成功、已完成               |
| `warning`        | —                                            | 警告、待重启、逾期         |
| `readonly`       | —                                            | 只读集合的标识色           |

暗色只在 `.dark` 里覆盖 `--color-*`，别名会自动跟随。
**不要**在 `.dark` 里再写一遍 shadcn 名。

`danger` / `success` / `warning` / `readonly` 目前在暗色下没有单独覆盖，
若对比度不足再补，补的时候仍然只改 `--color-*`。

### 4.2 间距

用 Tailwind 默认的 4px 刻度。常用值收敛到：

- `1`（4px）图标与文字的缝
- `2`（8px）紧凑元素之间
- `3`（12px）表单控件之间
- `4`（16px）区块内边距、卡片内边距
- `6`（24px）区块之间
- `8`（32px）页面级留白上限

**不用** `5` / `7` / `9` 这类中间值，也不用任意值 `p-[13px]`。

### 4.3 圆角

`--radius: 0.5rem`（8px）。比 shadcn 默认的 0.625rem 锐一点——这是工具不是消费品。

- `rounded-sm`（≈5px）：标签、徽章、日历事件条
- `rounded-md`（≈6px）：按钮、输入框
- `rounded-lg`（8px）：卡片、弹层、对话框
- `rounded-full`：头像、圆点、开关

### 4.4 层次与阴影

只有三级，不许有第四级：

| 级别 | 用法                       | 实现                            |
| ---- | -------------------------- | ------------------------------- |
| 平面 | 页面、列表行、日历格       | 无阴影，靠 `border-subtle` 分隔 |
| 抬升 | 卡片、浮层、下拉、气泡卡片 | `--shadow-raised` + 1px 边框    |
| 覆盖 | 对话框、抽屉、侧滑面板     | `--shadow-overlay` + 遮罩       |

遮罩：`bg-black/40`，**不加背景模糊**（模糊在低端设备上掉帧，且会让下层内容
变成装饰品，违反"内容优先"）。

### 4.5 z-index

集中在 token 里，组件不许写字面量：

```
--z-base: 0          内容
--z-sticky: 10       粘性表头、日历工具栏
--z-sidebar: 20      侧栏
--z-topbar: 30       顶栏
--z-dropdown: 40     非 portal 的抬升层（少用）
--z-overlay: 50      对话框、抽屉、以及 **portal 出去的** Select / Popover / Dropdown
--z-toast: 60        Toast（永远在最上）
```

shadcn 的 `SelectContent` / `PopoverContent` / `DropdownMenuContent` 默认已是 `z-50`
（与 overlay 同级）。它们经 Portal 挂到 `body`，后挂载的压过先挂载的，所以对话框里的
下拉能点。

**不要**再给这些 Content 盖 `z-dropdown`。`--z-dropdown` 是 40，盖上去会沉到
对话框遮罩（50）下面——看起来选项在列表里，点下去却点到遮罩。

两个同为 overlay 的对话框谁在上，看模板里的**兄弟顺序**。
`RecurrenceScopeDialog` 必须写在 `EventEditor` 后面，否则范围框被编辑器挡住。

### 4.6 字号与行高

界面基准 **14px**（`text-sm`），不是 16px。日历里更小。

| 用途                | 类                      | 大小 |
| ------------------- | ----------------------- | ---- |
| 页面标题            | `text-xl font-semibold` | 20px |
| 区块标题            | `text-base font-medium` | 16px |
| 正文 / 控件         | `text-sm`               | 14px |
| 次要说明 / 表格单元 | `text-xs`               | 12px |
| 日历事件条          | `text-xs leading-tight` | 12px |

字重只用 `normal` / `medium` / `semibold` 三档，不用 `bold`。

### 4.7 断点

沿用 Tailwind 默认，验收档位对应：

- **手机** `< 768px`（`md` 以下）：单栏，侧栏变 Sheet，底部标签栏，最小支持 375px
- **平板** `768–1279px`：侧栏可折叠为图标栏，主区单栏
- **桌面** `≥ 1280px`（`xl`）：侧栏常驻 240px；详情在可用空间不足时从右侧 Drawer 打开
- **宽屏**：主内容区实际可用宽度 `≥ 1200px` 时，事件、待办、联系人详情自动成为右侧分屏，
  不遮挡也不锁住左侧内容；判断依据不是固定设备名或浏览器外框宽度

### 4.8 动效

用户设置的「外观」提供三档动效，默认「均衡」。档位调整动效时长与进场幅度；系统
`prefers-reduced-motion: reduce` 优先级最高，覆盖用户所选档位。基准值如下：

```
干脆（几乎没有）：fast 60ms / base 90ms / slow 120ms，自定义菜单不位移、缩放 1
均衡（默认）：    fast 120ms / base 180ms / slow 240ms，自定义菜单位移 4px、缩放 0.98
华丽：            fast 160ms / base 230ms / slow 290ms，自定义菜单位移 8px、缩放 0.96

--ease-out: cubic-bezier(0.2, 0, 0, 1)      进场
--ease-in:  cubic-bezier(0.4, 0, 1, 1)      出场
```

`fast` 用于悬停、勾选和按钮按下；`base` 用于轻量浮层与折叠内容；`slow` 用于
Dialog、Sheet 和 Drawer。详见第 8 节。动效只提供反馈，不得延迟操作或阻塞输入。

---

## 5. 布局规范

### 5.1 `/app` 外壳（桌面 ≥1280）

```
┌────────────────────────────────────────────────────────┐
│ [☰] Meridian     [ 搜索 …            / ]  [+ 新建] [☾][●] │ 52px
├──────────┬─────────────────────────────────────────────┤
│          │ [< ] [今天] [ >]  2026 年 8 月   [月][周][日][列表] │ 48px
│ 今日      ├─────────────────────────────────────────────┤
│ 日历      │                                             │
│ 待办      │                                             │
│ 联系人    │              内容区（铺满）                    │
│ ───────  │                                             │
│ 我的日历  │                                             │
│ ● 个人    │                                             │
│ ● 生日 🔒 │                                             │
│ ○ 学校 🔒 │                                             │
│ ───────  │                                             │
│ 回收站    │                                             │
│ 设置      │                                             │
└──────────┴─────────────────────────────────────────────┘
   240px
```

- 顶栏 **52px**：折叠按钮、品牌、搜索框（占中间，最大 480px）、新建按钮、
  主题切换、用户菜单。搜索框是个"假输入框"，点击或按 `/` 打开命令面板。
- 侧栏 **240px**，折叠后 **56px** 图标栏（⌘B / Ctrl+B 切换，状态存 localStorage）。
- 内容工具栏 **48px**，粘在内容区顶部（`sticky`），不属于顶栏。
- 侧栏底部固定放回收站与设置，与主导航之间有分隔线。
- `html` / `body` / `#app` 不产生整页滚动；侧栏、主内容区和弹层各自管理滚动，
  避免滚动正文时顶栏或侧栏发生错位。

### 5.2 `/app` 外壳（手机 <768）

- 顶栏保留，折叠按钮打开 Sheet 形式的侧栏；
- 底部标签栏 **56px**：今日 / 日历 / 待办 / 联系人 / 更多；
- 右下角悬浮新建按钮（FAB），距边 16px；
- 编辑一律用 Drawer（从下滑出）而非 Dialog。

### 5.3 `/admin` 外壳

结构与 `/app` 完全相同，差别只有三处：

1. 侧栏导航换成系统状态 / 站点信息 / 用户与凭证 / DAV 访问 / 同步历史 / 审计日志 /
   后台任务 / 错误日志 / 插件 / DAV 调试；
2. 顶栏下方可能出现 **`pending_restart` 横幅**（`warning` 色，48px，可展开看是哪些键，
   带"重启"按钮）。没有待重启项时整条不渲染，不占位；
3. 顶栏左侧品牌旁加一个 `管理` 徽章，避免误操作。

`/admin` 与 `/app` **共用** `components/ui/**` 和 `components/shell/**`，
只是传入不同的导航配置。

### 5.4 `/widget`

`/widget` 是响应式今日信息看板（Glance 式分列），**不是缩小版的 `/app`**，
也不是 Trello。布局、容器查询断点（480 / 900）、区块、嵌入 URL 与鉴权 UX
以 [12-widget-ui.md](12-widget-ui.md) 为契约；400×300 仍是最低可读档，不是
唯一尺寸。取舍见 [ADR 0011](adr/0011-widget-dashboard-and-url-token.md)。

本文只定隔离（与 `docs/06-conventions.md` 一致，实现时不可放松）：

- `components/widget/**` **不允许 import** `/app` 的组件，
  也不允许 import `components/ui/` 里体积大的那些（Dialog / Command / Data Table）；
- 不引入第二套组件库；控件在 `components/widget/` 本地实现，颜色仍用第 4 节
  的 OKLCH（`surface` / `content`；`brand` 只用于下一项 / 今天 / 焦点 / 选中）；
- 字号比 `/app` 小一档，滚动条 4px（`main.css` 已有 `.widget-root` 规则）。

### 5.5 公开页：`/login` `/setup` `/forbidden`

没有应用外壳。居中一张 `max-w-md` 的 Card，背景 `bg-surface`，与登录页同一套短表单。

- `/setup` **一页两段**（账号 + 实例：时区 / 周起始 / 对外 URL），不要多步进度条。
- 时区默认 `Intl.DateTimeFormat().resolvedOptions().timeZone`，对外 URL 预填
  `window.location.origin`。
- 守卫：`GET /api/v1/setup` 若 `needs_setup`，除 `/setup` 外一律重定向到向导；
  已经有用户再打开 `/setup` 则去 `/login`。探测失败不当成需要向导，避免把已有实例锁死。

生产静态挂载必须给这三条精确路径返回 `index.html`（见 [04-url-namespace.md](04-url-namespace.md)）。

---

## 6. 组件约定

### 6.1 目录

```
frontend/src/components/
├── ui/          shadcn-vue 生成物。不手写、不混入自研组件。
├── shell/       顶栏、侧栏、命令面板、快捷键、布局骨架
├── common/      跨领域自研组件（EmptyState / ErrorState / DataTable 包装 …）
├── form/        跨领域表单原语（重复规则、提醒、标签输入、时区选择 …）
├── calendar/    仅日历用
├── tasks/       仅待办用
├── contacts/    仅联系人用
├── history/     历史版本抽屉与 diff
├── admin/       管理组件和个人设置复用的数据表与查看器
└── widget/      仅 Widget 用（隔离，见 5.4 与 [12-widget-ui.md](12-widget-ui.md)）
```

### 6.2 `components/ui/**` 是生成物

- 只通过 `npx shadcn-vue@latest add <name>` 生成；
- 允许改（源码是我们的），但改动要有注释说明为什么；
- **不要**把自研组件放进去——想放的时候，它应该去 `common/` 或 `form/`；
- lint 对这个目录关闭 `vue/multi-word-component-names`。

### 6.3 什么时候抽自己的组件

**第三次**出现同样的结构时才抽。前两次复制粘贴是允许的。
例外：跨领域的表单原语（第 10 节列的那些）一开始就抽，因为它们注定被三条线共用。
事件/待办描述与联系人备注共用 `form/MarkdownEditor.vue` 与 `common/MarkdownBody.vue`
（[ADR 0015](adr/0015-markdown-details.md)），不要在三条线各包一次 Vditor。

### 6.4 命名

- 组件文件 `PascalCase.vue`，与默认导出同名；
- composable `useXxx.ts`，放 `composables/`；
- Pinia store `useXxxStore`，一个领域一个文件；
- 事件名 `kebab-case`，props `camelCase`；
- 所有服务端交互走 `src/api/`，组件里不出现 `fetch`。

### 6.5 组件写法

`<script setup lang="ts">`，Composition API。props 用 `defineProps<T>()` 泛型形式，
不用运行时对象。对外暴露的组件必须标注 props 与 emits 的类型。

---

## 7. 交互模式库

同一件事在全应用只有一种做法。以下模式是穷举，不要发明第八种。

### 7.1 查看 → 编辑：Popover 预览，响应式详情面板

| 场景           | 主内容可用宽度 ≥1200px                          | 其它宽度        |
| -------------- | ----------------------------------------------- | --------------- |
| 点日历上的事件 | Popover 预览（320px），点「查看详情」开右侧分屏 | 标准右侧 Drawer |
| 点任务行       | 右侧分屏                                        | 标准右侧 Drawer |
| 点联系人       | 右侧分屏                                        | 标准右侧 Drawer |

Popover 预览里只放**只读信息 + 三个动作**（查看详情、编辑、删除）。
不要在 Popover 里做表单。

事件、待办、联系人详情统一使用 `ResponsiveDetailPanel`：空间足够时作为主内容区内的右侧
`aside`，真实压缩左侧区域且两侧都保持可操作；空间不足时使用从右侧进入的 Drawer，
包括手机在内都不改成底部抽屉。关闭详情必须同步清除 URL 中的详情 id。

打开与另一条可见日程或待办时间重叠的事件详情时，在详情末尾列出当前侧栏勾选日历中的相近日程和待办；
定时事件查询开始前与结束后各一小时，全天事件只取当前用户日历时区的同一民用日。
待办关联查询不受日历网格「显示待办」开关影响，点击关联项沿用事件详情或待办侧栏入口。

### 7.2 新建：内联优先

- **快速添加**（任务、事件标题）永远是内联输入框，回车即存，绝不弹模态；
- 日历上**拖空白选时段** → 松手后原地弹出快速添加 Popover，填标题回车即存；
- 需要填完整字段时，Popover 里有"更多选项"打开 Dialog，已填的内容带过去；
- 顶栏的"+ 新建"按钮是下拉菜单（事件 / 任务 / 联系人），选完直接开 Dialog。

### 7.3 破坏性操作：AlertDialog

删除、吊销凭证、清空、重启进程等，一律 `AlertDialog`：

- 标题直接说做什么：「删除这个事件？」而不是「确认」；
- 正文说明后果与可逆性（"可以从回收站恢复" / "此操作不可撤销"）；
- 确认按钮用 `danger` 色，文案是动词（「删除」），不是「确定」；
- 取消按钮在左，确认在右；`Esc` 等于取消。

**例外：** 可以撤销的删除（事件、任务、联系人进回收站）不弹确认，
直接删并给一个带「撤销」的 Toast。真正需要确认的是不可逆的操作。

### 7.4 重复事件的编辑范围

改动落在重复事件上时，保存前弹 `AlertDialog` 三选一：仅此次 / 此次及以后 / 全部。

- **永远询问**，不提供"记住我的选择"；
- 默认选中"仅此次"；
- 拖拽产生的改动也要问——先乐观移动，选完范围再发请求，用户取消则回弹。

### 7.5 空状态

`components/common/EmptyState.vue`，三个要素，缺一不可：

1. 一句说明为什么是空的（「这一周没有安排」而不是「无数据」）；
2. 一个主操作按钮（「新建事件」）；
3. 如果有快捷键，在按钮下方用 `<Kbd>` 提示。

不用插画。图标最多一个，`size-8`，`text-content-muted`。

搜索无结果是特殊空状态：要回显搜索词，并提示可用的搜索语法。

### 7.6 加载状态

三种，按场景选：

- **骨架屏**：首次加载一个区域。几何必须与真实内容一致——同样的行高、
  同样的行数（按上次结果数或一个合理默认）、同样的间距。加载完不能跳版。
- **就地淡化**：已有数据、正在刷新（翻月、换筛选）。内容 `opacity-60` +
  `pointer-events-none`，**不卸载**已有 DOM，不显示骨架。日历必须用这种，
  否则每次翻月都在重建 FullCalendar 实例。
- **按钮内联 Spinner**：提交中。按钮禁用，文字换成 Spinner + 原文字，宽度不变。

**不用**全屏 loading 遮罩。**不用**顶部进度条。

### 7.7 错误状态

- **表单字段级**：错误文字贴在字段下方，`text-danger text-xs`，同时字段边框变红；
- **区域级**：`components/common/ErrorState.vue`，说明 + 「重试」按钮；
- **瞬时/全局**：Sonner Toast，`danger` 变体，5 秒；
- **412 冲突**：见 11.4，单独处理。

错误文案用后端返回的 `error.message`（后端已经是中文）。
只有在 `error.code` 是我们能给出更好上下文的少数几个时才覆写。

### 7.8 拖拽

- 拖拽中：被拖元素 `opacity-50`，跟随鼠标的镜像 `shadow-overlay`；
- 落点用 1px `brand` 色线提示，不用大块高亮；
- 只读元素完全不可拖，鼠标 `cursor-default`，不给"拖了但弹回"的假动作；
- 触摸设备长按 **400ms** 激活（FullCalendar 默认 1000ms 太钝）；
- 拖拽失败（网络错误、412）必须回弹到原位并给 Toast。

---

## 8. 动效规范

### 8.1 时长与曲线

使用 4.8 定义的用户档位与 token。下表的效果以「均衡」档为准；「干脆」收回位移和
缩放，「华丽」只在本表允许的范围内增加幅度与时长。

| 元素                             | 时长         | 效果                                         |
| -------------------------------- | ------------ | -------------------------------------------- |
| 按钮/行悬停、勾选框              | `fast` 120ms | 颜色过渡                                     |
| Tooltip                          | `fast` 120ms | 淡入                                         |
| Popover / Dropdown / ContextMenu | `base` 180ms | 淡入 + 轻微缩放 + 从触发侧位移最多 8px       |
| Toast                            | `base` 180ms | 淡入并轻移，时长遵循所选档位                 |
| 日历分页                         | `base` 180ms | 视图区淡入并按翻页方向轻移，位移不超过 8px   |
| 列表与表格加载状态               | `base` 180ms | 骨架和已加载内容整体淡入并轻移，不逐行延迟   |
| Dialog                           | `slow` 240ms | 遮罩淡入；面板淡入 + `zoom-95`               |
| Sheet / Drawer                   | `slow` 240ms | 侧滑 / 下滑                                  |
| 折叠内容                         | `base` 180ms | 高度过渡                                     |
| 时间记录块的运行进度             | `base` 180ms | 高度和位置轻微跟随时间；拖动或调整时立即跟手 |

进场 `--ease-out`，出场 `--ease-in`。出场可以比进场快一档。

### 8.2 必须删掉的默认动画

shadcn-vue 生成的 Dialog 默认带 `slide-in-from-left-1/2` +
`slide-in-from-top-[48%]`，会产生**对角线滑入**——很晃眼，不符合"安静"。
生成后手动删掉这四个 slide 类，只留 `fade` + `zoom-95`。

### 8.3 什么不该动

- **列表项和日历数据变化不做逐项入场或重排动画**。列表加载状态只对骨架或内容容器整体淡入。
- **日历翻页只对视图区整体淡入并沿翻页方向轻移**；切换日历视图不做翻页动画。
- **路由切换不做页面过渡**。
- **拖拽、调整大小和指针跟随不做动画**。直接反馈实际位置，不能增加操作滞后。
- **数字不做滚动计数**。
- **不做视差、不做骨架的 shimmer 扫光**（用 `animate-pulse` 的透明度呼吸即可）。
- 任何**阻塞输入**的动画都不允许——动画期间控件必须已经可交互。

本次允许增加的动画限于：

- **专注模式进出**：以短促淡入淡出表达状态变化，不移动或缩放主要内容。
- **折叠内容**：仅过渡展开/收起的高度，并继续使用现有折叠组件。
- **自定义菜单**：菜单和遮罩淡入淡出；可用轻微位移或缩放，但遵守当前动效档位。
- **日历分页**：视图区整体淡入并按翻页方向轻移；切换日历视图不做翻页动画。
- **列表加载**：加载骨架和已加载内容容器整体淡入，不逐行进入或重排。

### 8.4 `motion-v` 的使用边界

`motion-v` 已安装，目前仅在 `TimeRecordBlock.vue` 中表达时间记录块的淡入与透明度状态；
时长遵循用户档位。运行中的时间记录块以相同档位轻微跟随时间更新；用户拖动或调整时
关闭布局过渡，避免操作滞后。本次新增的专注模式、折叠内容和自定义菜单动画使用现有
Vue / CSS / `tw-animate-css` 能力；FullCalendar 的日历分页通过 Web Animations API 动效，
不扩展 `motion-v` 的使用范围。

「干脆」档将加载旋转、骨架呼吸等装饰动效停在静态状态；信息与操作反馈仍然可见。

**不要**把 `motion-v` 加在 Reka UI 已经用 `data-state` 驱动的节点上，
两套动画会打架。

### 8.5 减弱动效

操作系统开启减少动态效果时，系统偏好覆盖用户选择的动效档位。所有动效都必须遵守
以下全局规则；用户切换到「华丽」也不能绕过它：

```css
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

这不是可选项。CSS 动画与过渡由 `main.css` 统一覆盖；JavaScript 驱动的动画也必须
读取减弱动效偏好，并关闭不必要的进场和持续变化。组件不要各自堆叠 `motion-reduce`
类；`TimeRecordBlock` 是处理 JS 动画和持续提示的参考。

---

## 9. 日历视觉规范

### 9.1 FullCalendar 的改造边界

FullCalendar 负责：网格、时间轴、重叠布局、跨天条、「+N」、拖拽、触摸。
我们负责：工具栏、事件条内容、颜色、边框、字体、交互后的业务逻辑。

重叠布局模式读取当前用户资料：overlay 保持现状，separate 将重叠日程全部分开，
readable 检测事件条标题的裁切与遮挡，只分开受影响的重叠组。此排布沿用 CalendarEngine
事件挂载路径，FullCalendar v7 没有单组定位 API，因此通过事件节点的 TimeGrid 定位包装层
完成分栏。模式由 /api/v1/auth/me 与 /api/v1/me 同步，不写入浏览器本地偏好。

事件详情关联项仅纳入侧栏当前勾选的日历。当前事件与另一条可见日程或待办实际重叠时才显示关联区；隐藏日历不作为重叠判定或关联结果；显示待办开关只控制网格，不控制详情中的关联待办。

**自建工具栏**（`headerToolbar: false`），因为它的默认按钮组无法做到与
shadcn 按钮一致。用 `useCalendarController()` 拿导航能力。

事件条内容用 `eventContent` 插槽自渲染，不接受默认渲染。

### 9.2 主题接入

FullCalendar v7 的调色板 CSS 默认用 `[data-color-scheme=dark]` 切暗色，
而我们用 `.dark`。做法：把选中的调色板文件 fork 到
`frontend/src/styles/fullcalendar-theme.css`，把选择器改成 `.dark`，
并把它的颜色变量指向我们的 token：

```css
:root {
  --fc-<theme>-background: var(--color-surface);
  --fc-<theme>-foreground: var(--color-content);
  --fc-<theme>-border: var(--color-border-subtle);
  --fc-<theme>-muted-foreground: var(--color-content-muted);
  --fc-<theme>-primary: var(--color-brand);
  --fc-<theme>-now: var(--color-danger);
  /* … */
}
```

这样暗色仍然只有 `.dark` 一个开关。

### 9.3 事件条

```
┌─┬──────────────────────────┐
│▌│ 09:00  项目周会            │   ← 左侧 3px 色条 = 所属日历
└─┴──────────────────────────┘
```

- 高度：周/日视图最小 22px（低于这个高度只显示标题不显示时间）；
  月视图固定 20px。
- 结构：3px 左色条 + 时间（`text-xs tabular-nums`）+ 标题（`truncate`）。
  全天事件不显示时间。
- 背景：日历颜色的 **12% 透明度**版本；文字用 `content`。
  不用实心色块——实心块在一屏十几个事件时非常吵。
  唯一例外是被选中的事件，用实心 `brand`。
- 有提醒的事件在标题后加一个 `size-3` 的铃铛图标。
- 状态：`CANCELLED` 加删除线并降到 50% 不透明度；已过去的事件降到 70%。

### 9.4 日历颜色归一

外部 DAV 客户端可以写任意 hex，直接用会导致一屏花花绿绿、暗色下有的看不见。

**规则：** 存储保留原值；**上屏前**把颜色转到 OKLCH，把明度 `L` 和彩度 `C`
夹到当前主题的可用带内：

- 浅色主题：`L ∈ [0.45, 0.62]`，`C ≤ 0.16`
- 深色主题：`L ∈ [0.62, 0.78]`，`C ≤ 0.14`

色相 `H` **不动**——用户选的"蓝色"仍然是蓝色，只是不刺眼。
取色器里显示和编辑的是原值。

集合没有颜色时按 `collection_id` 从一个 12 色相的固定序列里取，保证稳定。

### 9.5 只读日历

`source_type` 为 `external` 或 `generated`（Highlights）时：

- 事件条左色条改成 **2px 斜纹**（`repeating-linear-gradient`），
  用集合颜色与 `--color-readonly` 交替；源只读身份始终可见；
- 悬停时标题右侧出现 `size-3` 锁图标；
- 有覆盖层的事件另加覆盖标记（class / 角标），不要拆掉斜纹；
- 覆盖层隐藏的事件和待办不出现在日历的月、周、日和列表视图中；通过工具栏「已隐藏项目」恢复或撤销恢复；
- 编辑 / 删除 / 完成 / 拖时间写入覆盖层（可 `startEditable`）；保存走 overlay API；
- 预览保留「复制到我的日历」（新 UID、切断联系）和「清除覆盖」；
- 侧栏该日历名字后跟一个锁图标。

### 9.6 网格

- 网格线 1px `border-subtle`；周末列底色用 `surface-sunken`；
- 今天：日期数字用 `brand` 实心圆底 + `brand-contrast` 文字；
  **整列不加背景色**（Google 的做法太抢眼）；
- 当前时间线：1px `danger` 横线，左端一个 `size-2` 实心圆；
- 时间轴标签 `text-xs text-content-muted tabular-nums`，右对齐；
- 默认 `slotDuration: 30min`，`snapDuration: 15min`；
- 月视图 `dayMaxEvents: true`（按行高自动算），「+N」链接用 `text-xs text-brand`。

### 9.7 视图与 URL

视图与日期写进 query string，刷新与分享保持：

```
/app/calendar?view=week&date=2026-08-19
```

`view` 取值 `month` | `week` | `day` | `agenda`。缺省时用 `week`。
`date` 是 `YYYY-MM-DD`。改视图或翻页用 `router.replace`，不往历史里塞记录。

**`date` 的确切语义：它是「锚点日」，不是「区间起点」。** 这条必须写死，因为
FullCalendar 的 `getDate()` 在翻页后返回的是**当前区间的起点**（周视图翻一页后
拿到的是那一周的周一），直接回写 query string 会让「周视图切到日视图」跳到周一
而不是用户正在看的那天。

- 写 URL 时用 `calendarApi.getDate()`，但**切换视图时不重新取**，而是沿用 URL 里
  已有的 `date`；
- 读 URL 时把 `date` 交给 `gotoDate()`，由 FullCalendar 自己算出该日期所属的
  周/月区间；
- 因此「周视图停在 8/19 → 切日视图」得到 8/19，而不是 8/17。

统一放在 `components/calendar/date.ts`，视图组件不自己拼 query string。

#### 深链到单个事件：`id`

全局搜索的事件结果要「直达并高亮」（plan 8.5），所以日历多认一个 `id`：

```
/app/calendar?view=day&date=2026-08-19&id=42
```

`id` 是**资源 id**（正整数），与任务页的 `?id=` 同形。解析同样走
`parseCalendarQuery`，非法值（`0`、`1.5`、`01`、非数字）当作没传。

三条容易「打开却什么都没有」的路径必须显式处理，不能默认不管：

- **目标日历被叠加筛选关掉了**：只把那一个日历重新勾上并提示，不动其它日历。
  搜到一个事件就是想看它，落到空白天等于没实现这条需求。
- **目标不在已取回的区间内**：等 FullCalendar 的当前区间真的覆盖了锚点日再解析，
  否则 `keepPreviousData` 留下的上一段数据会造成假性「找不到」。
- **id 解析不到**（已删除、无权限）：退回普通日视图并提示，不要空屏或转圈。

重复事件的 hit 给的是**资源 id**，而网格里渲染的是**实例**。因此匹配条件是
`occ.id === id` **且** 实例开始日的 `YYYY-MM-DD` 等于锚点日 —— 只命中那一天的
实例，而不是整个系列，也不是一个都不命中。

高亮是**瞬时态**：解析完就把 `id` 从 URL 摘掉（`router.replace`），避免它在后续
无关的重渲染里反复触发。摘掉后 query 监听器不会再次装载，不存在回环。
这与任务页不同 —— 任务页的 `?id=` 打开的是一个常驻编辑面板，属于视图状态，要留。

---

## 10. 表单规范

### 10.1 默认极短

产品定义要求「真正愿意填写」。落地成硬规则：

- **联系人**：默认只显示 姓名 + 一个电话 + 标签。其余全部折在
  「添加更多信息」后面。
- **事件**：默认显示 标题 + 时间 + 日历。地点、描述、重复、提醒、标签、状态
  折在「更多选项」后面。有值的分区默认展开。
- **任务**：默认显示 标题 + 截止日期。其余折叠。
- **首次向导**（`/setup`）：一页两段，不要拆成多步。账号（用户名 / 密码 / 显示名）+
  实例（时区 / 周起始 / 对外 URL）。提交按钮一直可点。

折叠区一旦展开，**在当前会话内记住**（存 Pinia，不持久化到 localStorage）。

### 10.2 字段顺序

从"最可能填"到"最不可能填"，不按数据模型顺序。事件：
标题 → 全天开关 → 开始/结束 → 时区 → 日历 → 重复 → 提醒 → 地点 → 标签 → 描述 → 状态。

### 10.2a 智能文本输入

事件、待办的**标题**以及联系人的**姓名**共用 `SmartTextInput`：

- `#` 查询全局标签；允许选择已有标签或快速新建。`Enter` 选择后从正文移除该片段，
  写入资源独立的 `CATEGORIES` 字段；
- `@` 调用 `/api/v1/search`，同时搜索事件、待办、联系人，禁止把日历集合本身当候选；
- 关联项以纯文本保存：`@显示名称 (event.<collection_id>.<resource_id>)`、
  `task.…` 或 `contact.…`。显示名称供人阅读，括号内稳定标识负责消歧与跳转；
- `Enter` 应用当前候选；`ArrowRight` 表示用户要保留原文，关闭本次识别且不提取；
- 下拉必须使用 `role="listbox"`、键盘选中态与 `aria-activedescendant`，并展示资源类型和稳定标识。

事件、待办的**描述**以及联系人的**备注**走 `MarkdownEditor`（Vditor，默认所见即所得，
可切源码/纯文本）与 `MarkdownBody`（查看渲染 GFM），见 [ADR 0015](adr/0015-markdown-details.md)。
描述/备注里的 `#` 是 Markdown，**不做**标签补全。`@` 仍按上一段的纯文本格式插入原字段。

日期与时间不属于智能文本语法：标题、描述、姓名和备注里的“明天”“下午三点”等内容
始终按正文保存，不推断、不删除。事件使用明确的 `date` / `datetime-local` 选择器，并提供
“今天 09:00 / 今天 14:00 / 明天 09:00 / 明天 14:00”等一小时常用时段；待办截止日期
使用 `date` 选择器，并提供“今天 / 明天 / 后天 / 下周”预设和清除操作。联系人的重要日期
继续通过独立的 `DateField` 维护。

标题/姓名详情渲染时，已存在的 `#标签` 使用特殊样式并链接到该资源类型的标签筛选；
合法的 `@… (type.collection.id)` 链接到对应响应式详情面板。未知标签或不合法引用按普通文本显示。

描述/备注详情渲染时按 GFM 输出消毒后的 HTML；合法 `@` 同样链到详情面板。不要把用户
HTML 裸插入 DOM。图片只渲染 URL，不提供上传。

### 10.3 多值字段

电话、邮箱、地址、纪念日等：

- 每行是 `[类型下拉] [值输入] [×]`；
- 最后一行下方是 `+ 添加`，不是一开始就给三个空行；
- 删除最后一行不留空行；
- 类型下拉的选项来自 vCard 常见值 + 允许自由输入（对应 `X-ABLABEL`）。

### 10.4 自定义字段

`+ 添加字段` 展开成 `[字段名] [内容]` 两个输入框。字段名允许中文。
提交后由后端映射到 `X-MERIDIAN-CUSTOM-<SLUG>`。已存在的自定义字段显示存储的
属性名（如 `X-MERIDIAN-CUSTOM-SCHOOL`）不好看，显示时去掉前缀并转回可读形式。

**注意一个会导致字段显示两遍的坑：** 后端的 vCard 解析把**所有** `X-*`
都塞进了 `custom_fields`，而 `unstructured_properties` 里也会有同一批
非 Meridian 的 `X-*`。照单全收就会让 `X-SOCIALPROFILE` 既出现在可编辑的
自定义字段里、又出现在只读的「其它信息」里。

分工按前缀切，不要按哪个字段里有：

- **可编辑的自定义字段** = `custom_fields` 里**仅** `X-MERIDIAN-CUSTOM-*` 的项；
- **只读的「其它信息」** = `unstructured_properties` 全部；
- `custom_fields` 里其它前缀的项**不渲染**（它们已经在「其它信息」里了）。

### 10.5 只读的"其它信息"分区

这是 Phase 8 验收标准第 7 条的实现。联系人详情底部固定一个折叠分区
**「其它信息（只读）」**：

- 内容来自 `raw_vcard` 里我们没有结构化解析的属性；
- 每行 `属性名: 值`，等宽字体，`text-xs text-content-muted`；
- 分区顶部一句说明：「以下字段由其它客户端写入，Meridian 会完整保留但不提供编辑」；
- 分区为空时整块不渲染。

### 10.5a 提醒选择器的确切契约

事件与待办的详情返回两个字段：

| 字段               | 取值          | 含义                                                   |
| ------------------ | ------------- | ------------------------------------------------------ |
| `alarm_complexity` | `none`        | 没有 VALARM，可自由设置                                |
|                    | `simple`      | 恰好一条我们能表达的提醒，`reminder_minutes` 有值      |
|                    | `complex`     | 其它客户端设置的复杂闹钟，**只读**                     |
| `reminder_minutes` | `int \| null` | 仅 `simple` 时有值。`0` = 「准时提醒」，不是「无提醒」 |

`simple` 的判定很严：单条 `VALARM`、`ACTION:DISPLAY`、相对 `TRIGGER`、
不晚于开始时间、整分钟、除 `ACTION`/`TRIGGER`/`DESCRIPTION` 外无其它属性。
多条闹钟、`AUDIO`/`EMAIL`、绝对时间触发、`REPEAT`、`ATTACH`、`X-*`
全部算 `complex`。

UI 规则：

- `complex` 时提醒控件整个 `disabled`，下方显示
  「此提醒由其它客户端设置，Meridian 不会修改它」；
- **`complex` 时连「清除提醒」也不要给**。后端对 `complex` 状态下写
  `reminder_minutes`（无论给数字还是 `null`）一律返回 400，
  消息是「此提醒由其它客户端设置为复杂闹钟，无法通过简单提醒修改或删除」。
  给一个必然失败的按钮比不给更糟。
- 编辑其它字段（标题、时间等）不受影响，复杂闹钟会原样保留 —— 这是
  Phase 8 验收标准第 4 条，不要在提交时把 `reminder_minutes` 一起发上去。
  **只在用户真的动过提醒控件时才把这个字段放进 PATCH body。**
- `0` 要显示成「准时提醒」，不要显示成「无提醒」或空。

`reminder_minutes` 只对 master 有效；重复事件的单个实例不单独设提醒。

### 10.6 校验与提交

- 校验在**失焦**时触发，不在每次按键时；
- 提交按钮永远可点（不用禁用来表达"表单无效"），点了才显示错误并聚焦第一个错误字段；
- `Cmd/Ctrl + Enter` 提交，`Esc` 关闭（有未保存改动时先弹确认）。

---

## 11. 数据与状态

### 11.1 分工

| 层        | 存什么                | 例子                                                                                                                                                         |
| --------- | --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| vue-query | 一切 `/api/v1` 的数据 | 事件列表、联系人、集合、设置项                                                                                                                               |
| Pinia     | UI 偏好 + 登录身份    | 主题、侧栏折叠、当前用户、侧栏勾选了哪些日历/通讯录（`calendarFilter` / `addressbookFilter`，localStorage）、今日页区块偏好（`overviewPrefs`，localStorage） |
| URL       | 可分享的视图状态      | 日历视图与日期、搜索词、筛选条件                                                                                                                             |
| 组件内    | 纯局部状态            | 折叠展开、输入框草稿                                                                                                                                         |

**localStorage 只存 UI 偏好**，永远不缓存业务数据（[02-project-structure.md](02-project-structure.md)）。

日历重叠显示模式是明确要求跨设备同步的用户资料字段，由认证会话中的当前用户承载；
不要存进 localStorage 或全局 app_settings。

### 11.2 query key 约定

```ts
["events", { calendars, start, end }][("event", id)][
  ("tasks", { view, filters })
][("contacts", { addressbooks, q })][("collections", "calendar")][
  ("history", kind, id)
][("admin", "settings")];
```

第一段是资源名，第二段是 id 或参数对象。写操作成功后按第一段失效
（`invalidateQueries({ queryKey: ['events'] })`）。

### 11.3 乐观更新的边界

**做乐观更新**（改动小、失败可回滚、用户期待即时反馈）：

- 勾选/取消勾选任务完成
- 拖拽移动事件、拖边缘改时长
- 切换标签
- 侧栏勾选日历 / 通讯录显隐（纯本地偏好，持久化到 localStorage）

**不做乐观更新**（需要服务端生成 id 或做复杂计算）：

- 新建任何资源
- 重复事件的「此次及以后」（服务端会拆成两条资源）
- 导入、恢复版本

统一走 `composables/useOptimisticMutation.ts`：`onMutate` 里取消在途查询、
快照旧值、写入新值；`onError` 回滚快照 + Toast；`onSettled` 失效重取。

### 11.4 412 冲突

后端写操作带 `If-Match`。返回 412 时**不要**只报错：

1. Sonner Toast，`warning` 变体，不自动消失；
2. 文案：「这条数据已被其它设备修改」；
3. 带一个「重新载入」动作按钮，点了就 `invalidateQueries` 并重开编辑器，
   把用户刚才填的内容保留在一个"你的修改"折叠区里，不要直接丢掉。

ETag 从响应体的 `etag` 字段拿（后端不设 HTTP `ETag` 头），
存在 vue-query 的缓存数据里，写的时候取出来放进 `If-Match`。

**只有资源（事件 / 待办 / 联系人）有 `etag`。集合没有。** 日历与通讯录的写操作
不校验 `If-Match`，它们的变更令牌是 `sync_seq`。`CollectionOut` 里**没有** `etag`
字段，别去找，更不要拼一个 `If-Match: null` 出来。

### 11.4a 后端约定里三个容易踩的坑

写日历和设置页之前必须知道这三条，它们都不会报错，只会算错。

**1. `week_start` 是 ISO 1–7，FullCalendar 的 `firstDay` 是 0–6。**

后端 `users.week_start` 沿用 ISO：**1 = 周一 … 7 = 周日**（见
`docs/03-data-model.md` 的表定义，MCP 的 `timeparse.py` 也是这套）。
FullCalendar 的 `firstDay` 是 **0 = 周日 … 6 = 周六**。直接传会把
「周日开始」变成「周一开始」，而且只在用户选了周日时才看得出来。

```ts
const firstDay = user.week_start === 7 ? 0 : user.week_start;
```

写一个 `weekStartToFirstDay()` 放在共享工具里，不要在组件里就地转换。

**2. 403 同时表示「不是管理员」和「CSRF 校验失败」。**

后端 `assert_csrf` 与 `require_admin` 都抛 `PermissionDeniedError`，
错误码同为 `permission_denied`。所以 403 不能一律当成「权限不足」显示。

处理方式：写操作收到 403 时，先 `GET /api/v1/auth/me`（它会重签 CSRF cookie）
并**重试一次**；仍然 403 才按权限不足提示。401 才是掉登录，才跳登录页。

**3. `/me` 的读写不在同一个前缀。**

读是 `GET /api/v1/auth/me`，写是 `PATCH /api/v1/me` 与
`POST /api/v1/me/password`。原因见 `docs/04-url-namespace.md`。
两个写接口都返回和 `GET /auth/me` 相同的 `AuthSessionOut`，
保存成功后直接用响应刷新 auth store，不要再发一次读请求。

改密码会 bump `session_epoch`（其它设备的会话立刻失效）并重签当前 cookie，
所以**改密码后不需要重新登录**，也不要主动跳登录页。

### 11.4b 多值筛选参数是重复键

后端的多选筛选（`calendars`、`tags_any`、`tags_all`、`tags_not` 等）声明成
`list[int] | None = Query(default=None)`，只认**重复键**：

```
/api/v1/events?calendars=3&calendars=7&tags_any=work
```

逗号分隔（`calendars=3,7`）会被当成一个非法整数，直接 422。

`api.get()` 的 `query` 支持数组值，会自动展开成重复键；空数组等于不传该参数
（**不会**发出 `calendars=`）。所以侧栏勾选多个日历、按多个标签过滤直接传数组
即可，不要自己拼 query string，也不要退化成「只能选一个」。

URL 侧同理：多选筛选写成**可重复的 query key**，单值状态保持单键。任务页：

```
/app/tasks?view=all&overdue=1&calendar=3&calendar=7&tag=home&priority=high&priority=none
```

`view` / `overdue` / `id` / `rid` 单值，`calendar` / `tag` / `priority` 可重复。`rid`
只在打开重复待办的具体实例时出现。写入前去重
并稳定排序，分享出去的链接才不会因为勾选顺序不同而变。空选择直接不写这个键。

### 11.4c 优先级是档位，不是整数

`GET /tasks` 的 `priority` 收 `high` | `medium` | `low` | `none`，可重复，多值为 OR。

对应 iCalendar `PRIORITY`：`high` = 1–4，`medium` = 5，`low` = 6–9，
`none` = 字段为 NULL **或** 0（RFC 5545 的「未定义」）。前端的档位定义在
`components/tasks/priority.ts`，与后端一致，不要各写一份阈值。

之所以不是 `list[int]`：整数列表**表达不了「未设置」**。搜索与 MCP 的
`priority: int` 是精确匹配，`0` 只等于 0、匹配不到 NULL；而 UI 要的是
「没设过优先级的任务」这一整类。

UI 上「未设置」是一个**可勾选的档位**，不是「不筛选」。两者必须一眼能分：
不勾任何档位显示「全部优先级」并且 URL 里没有 `priority`；勾了「未设置」则
触发器显示「未设置」、URL 里有 `priority=none`。

**优先级必须服务端筛。** 取回后再 `.filter()` 在游标分页下是错的：第一页可能
只剩两行可见，而符合条件的项还躺在第三页没取，「加载更多」的行为也变得无法预期。
这条对任何「后端没有对应参数」的筛选都成立 —— 要么让后端支持，要么不要提供
这个筛选，不要在客户端假装有。

### 11.4d 无日期待办没有时间，不要编一个

VTODO 的 DTSTART / DUE 都是可选的。快速添加栏的日期也是可选的。
无日期待办**写得进库，但不会进入 `calendar_occurrences`**——投影对 undated
资源故意不展开实例（对 VEVENT 这是对的）。

因此 `GET /tasks` 不能只读 occurrence 表：

| `view`      | 无日期待办                                                      |
| ----------- | --------------------------------------------------------------- |
| `all`       | **包含**                                                        |
| `completed` | **包含**（仍受 `status=COMPLETED` 约束）                        |
| `today`     | **包含未完成**（列表底部「没有截止日期」组；`include_undated`） |
| `upcoming`  | **不含**                                                        |

其它筛选（`calendars`、标签、`q`、`status`、`priority`）对无日期行同样生效。

响应里 `TaskOccurrenceOut`（**不是** `EventOccurrenceOut`）为：

- `instance_start` / `instance_end`：`string \| null`，无日期时为 `null`
- `undated`：必填 `boolean`

**禁止**把 `null` 填成 epoch、`now` 或任意哨兵时间——逾期判断、分组、日历跳转
都会错。前端用 `item.undated` 决定：不显示日期、不算逾期、单独进「没有截止日期」组。
`EventOccurrenceOut.instance_start` 仍然是必填 `string`，不要为了待办去放宽事件。

排序与游标：有日期段在前（规则不变）；无日期段垫底，按 `resource_id`。
无日期游标是 `{u: true, r}`；旧的 `{t, r, i}` 仍然有效，且能跨过这段边界
（有日期键永远小于无日期键）。解析失败是 `非法 cursor`，不是 500。

### 11.5 分页

后端全线是**游标分页**（`{ items, next_cursor }`），没有总数也没有页码。

- 列表用 `useInfiniteQuery` + 「加载更多」按钮或滚动到底自动加载；
- **不要**做页码器；
- 管理端表格同理，用「加载更多」，不用 shadcn Data Table 自带的分页器。

### 11.6 刷新策略

写入提交后由 `GET /api/v1/live` SSE 推 kind，前端只 `invalidateQueries`，不推整表。

- `staleTime` 默认 30 秒；
- 窗口重新聚焦时重取（vue-query 默认行为，保留）；
- 隐藏标签页只记 dirty，回到前台再失效；
- 顶栏提供手动刷新按钮（`r` 快捷键）。

### 11.7 错误归一

`src/api/client.ts` 把两种错误体统一成 `ApiError`：

- 领域错误：`{ error: { code, message, detail } }`
- FastAPI 校验错误：`{ detail: [...] }`（422）

后者转成 `code: 'validation_error'`，`detail` 里保留字段路径，供表单定位。

---

## 12. 无障碍与键盘

### 12.1 全局快捷键

| 键                     | 行为                               |
| ---------------------- | ---------------------------------- |
| `/` 或 `⌘K` / `Ctrl+K` | 打开命令面板（搜索 + 导航 + 动作） |
| `c`                    | 新建（按当前页决定建什么）         |
| `t`                    | 跳到今天                           |
| `r`                    | 刷新当前视图                       |
| `Esc`                  | 关闭最上层弹层                     |
| `⌘B` / `Ctrl+B`        | 折叠/展开侧栏                      |
| `1` `2` `3` `4`        | 日历页切换 月/周/日/列表           |
| `←` `→`                | 日历页前后翻页                     |

输入框、文本域、`contenteditable` 聚焦时**除 `Esc` 外全部不触发**。
统一在 `composables/useHotkeys.ts` 里处理这个判断，不要每处各写各的。

### 12.2 焦点

- 所有可交互元素 `:focus-visible` 有 2px `brand` 外框（`main.css` 已有全局规则）；
- 弹层打开时焦点移入，关闭后**回到触发元素**（Reka UI 默认行为，不要覆盖）；
- 对话框内焦点陷阱由 Reka UI 处理；
- 跳过链接：顶栏第一个可聚焦元素是「跳到主内容」，视觉上隐藏，聚焦时出现。

### 12.3 语义

- 图标按钮必须有 `aria-label`；
- 日历事件条是 `<button>` 或带 `role="button"` + `tabindex="0"`；
- 列表用 `<ul>/<li>`，表格用真 `<table>`；
- 加载中的区域 `aria-busy="true"`；
- Toast 容器 `role="status"`（普通）/ `role="alert"`（错误）。

### 12.4 对比度

正文与背景对比度 ≥ 4.5:1，大字与非文字元素 ≥ 3:1。
`content-muted` 在两个主题下都要过 4.5:1——改 token 时必须复核。

复核不靠肉眼：`src/styles/__tests__/contrast.spec.ts` 直接解析 `main.css` 里的
OKLCH token，按 WCAG 算式核对每个正文色 × 每个背景色。改 `--color-*` 时跑它。

### 12.5 受控组件的绑定契约

`Checkbox` / `Switch` 底层是 Reka 的 `CheckboxRoot` / `SwitchRoot`，
只认 **`modelValue` + `update:modelValue`**。Reka 没有 `checked` 这个 prop，
也从不发 `update:checked`。

```vue
<!-- ✗ 控件永远停在非受控状态 -->
<Checkbox :checked="done" @update:checked="onToggle" />

<!-- ✓ -->
<Checkbox :model-value="done" @update:model-value="onToggle" />
```

写错**不会**报错：Vue 把认不出的 prop 和监听器当 fallthrough attribute 透传到根元素，
`vue-tsc` 也不拦。表现是勾选态与数据无关、点了没有任何回调。

`Checkbox` 的 `modelValue` 是 `boolean | 'indeterminate'`，回调里要先排除
`'indeterminate'` 再当布尔用。

守门：`src/components/ui/__tests__/toggle-contract.spec.ts` 扫描全部 `.vue`。

### 12.6 受控组件怎么测

测这类组件必须**触发真实交互**，不要手动 `$emit`：

```ts
// ✗ prop 名、事件名写错都测不出来，绿得毫无意义
await wrapper.findComponent(Checkbox).vm.$emit("update:checked", true);

// ✓ 走真实 DOM，绑定错了就红
await wrapper.get('[role="checkbox"]').trigger("click");
```

---

## 13. i18n

### 13.1 范围

使用 `vue-i18n`，locale 文件在 `src/locales/`：

- `zh-CN.ts`：完整，是唯一的真值来源；
- `en-US.ts`：键结构与中文保持一致，由 TypeScript 类型检查。

用户语言偏好保存在账号资料中：`auto` 跟随 `navigator.language`，也可固定为
`zh-CN` 或 `en-US`。浏览器语言不匹配时，`auto` 回落 `zh-CN`。已登录账号的偏好
应用于主界面、管理界面和小组件；修改后立即生效并同步到其他设备。

### 13.2 键命名

```
app.calendar.newEvent
app.calendar.view.month
app.tasks.filter.overdue
admin.system.pendingRestart
common.action.save
common.error.conflict
```

三到四段：区域（`app` / `admin` / `widget` / `common`）→ 模块 → 语义。
**不要**用中文原文当键。

### 13.3 硬规则

- 组件里**不允许出现裸中文字符串**（除注释）。一律 `t('...')`。
- 复数用 vue-i18n 的 `|` 语法；
- 日期、时间、数字用 `Intl.DateTimeFormat` / `Intl.NumberFormat`，
  不要手拼格式串；
- 后端返回的 `error.message` 已经是中文，直接显示，不进 locale 文件。

---

## 14. 管理端专属约定

### 14.1 表格

- 用 shadcn `Data Table`（TanStack Table v9）；
- 表头 `surface-sunken` + `sticky`；
- 行高 40px，`text-xs`；时间列用 `tabular-nums`；
- 每行右端一个 `⋯` 下拉放次要操作，主操作（如"恢复"）直接给按钮；
- 空表用 `EmptyState`，不显示空的表格骨架；
- 游标"加载更多"（11.5）。

### 14.2 危险操作

管理端的操作大多不可逆。除 7.3 的规则外，额外要求：

- 吊销凭证、删除用户、重启进程：`AlertDialog` 里必须**复述目标名字**
  （「吊销 iPhone 的 DAV 应用密码？」）；
- 明文密码只显示一次：用一个专门的 Dialog，带复制按钮，
  关闭前提示「关闭后无法再次查看」；
- 重启进程后前端进入"等待重连"状态：轮询 `/health`，恢复后自动刷新。

### 14.3 后台任务与错误日志

**后台任务** `/admin/jobs`：列表筛选项对齐 API（`job` / `state` / `status` /
`include_hidden`）；队列与 runs 游标「加载更多」须带着当前筛选。点行打开
Dialog：先 `GET /api/v1/admin/jobs/runs/{id}` 或
`GET /api/v1/admin/jobs/queue/{id}`，再展示完整报错（等宽、可复制）及
`progress` / `checkpoint` / `stats` / `payload`。不要用 app 侧
`ResponsiveDetailPanel`。

**错误日志** `/admin/logs`：常驻侧栏（不依赖设置开关）。
`GET /api/v1/admin/error-logs`，游标分页；筛选 `level`、`source`
（`system` | `plugin`）、`plugin_id`、`since` / `until`、可选 `q`。
默认只看入库阈值以上的事件（见 [ADR 0016](adr/0016-error-log-store.md)）。
**不要**在此页混入 audit 或 DAV 请求行。行详情用轻量 Dialog 看 message /
`fields` 即可。

### 14.4 Debug 区

`dav.debug_log` 为 `false` 时：

- 侧栏**不渲染** DAV 调试入口（不是禁用，是不存在）；
- 直接访问 `/admin/debug` 显示说明页，告知如何开启；
- 后端无论前端如何都要 403。

为 `true` 时，页面顶部常驻 `warning` 横幅：
「调试日志已开启，会记录日程与联系人全文。仅在排查问题时开启。」

列表走 `GET /api/v1/admin/dav-requests`，游标分页，`PageOut[DavRequestLogOut]`。
过滤参数：`user_id`、`method`、`status_code`、`path`（子串）、`since`、`until`
（`until` 取开区间且必须晚于 `since`，前端先拦一道，别让用户吃 422）。

两个坑：

- **开关关闭时这个接口对管理员也是 403**，不是空列表。所以调用方要带
  `skipForbiddenHandler`，否则会被全局 403 处理当成「不是管理员」踢去
  `/forbidden`。开关关着时压根不要发这个请求（`enabled` 门控）。
- 另一个标签页把开关关掉后，本页的设置数据可能还是「开着」。此时列表 403
  应当**回落到说明页**，而不是弹 `ErrorState`。

正文渲染要能降级：body 上限 64 KiB，超出由后端截断并追加 `\n[truncated]`，
UI 要**明确提示这份文档不完整**，不能默默显示半截。DAV 的 body 不保证是 XML
（PUT 上来的是裸 ICS / vCard），而且可能从中间被截断，所以不要用严格 XML 解析器
去解——解析失败要落回等宽纯文本，不能抛。空串显示成「（空）」，与「没有这个字段」
区分开。

这些正文是用户的日程与联系人全文：不许打日志、不许进 query key、不许存进
任何比「当前打开的详情面板」活得更久的地方。

### 14.5 配置注册表编辑

- 按 `group` 分组折叠；
- 每项显示：key、当前值、默认值、说明；
- 值 ≠ 默认值时给一个「已覆盖」徽章和「恢复默认」按钮；
- `restart_required` 的项加锁图标 + 「改后需重启」提示；
- `on_change` 非 `none` 的项，保存后弹询问「是否立即应用？」；
- 保存成功后如果出现新的 `pending_restart`，顶部横幅立刻出现。

### 14.6 个人数据与实例诊断

- 设置按账号与安全、日历与同步、显示偏好和扩展分组。宽屏左侧导航，窄屏用分组选择器。日历筛选、任务排序、今日页与专注偏好按浏览器内的账号分开，主题、品牌色、动效和侧栏折叠由当前浏览器共用。
- 本人集合软删和恢复走 `DELETE /api/v1/me/collections/{id}` 和
  `POST /api/v1/me/collections/{id}/restore`。删除必须确认，恢复遇到 slug 冲突时显示后端错误。
- 个人历史走 `GET /api/v1/me/history`。仅在打开查看器时请求
  `GET /api/v1/me/resources/{id}`，记录 `resources.view` 审计。原文按库内内容展示。
- 个人同步明细走 `GET /api/v1/external-sources/{id}/runs`，全局运行摘要走
  `GET /api/v1/admin/sync-runs`，均用游标加载更多。
- DAV 客户端访问 `GET /api/v1/admin/dav-clients` 独立面板；表格横向滚动，
  不折叠列。`client_profile` 是读时用 `match_profile()` 算的，不入库。空 UA
  是 `""`，溢出桶是 `"[other]"`。
- 限流：历史用 audit `login.failed` / `auth.rate_limited`；当前锁
  `GET /api/v1/admin/rate-limit-locks` 是**本进程内存**，UI 必须写明多 worker
  时不完整。

---

## 15. 反模式清单

写完一个页面，对照这张表自查。

- ✗ 组件里出现裸中文字符串
- ✗ 组件里直接 `fetch`
- ✗ 手写 REST 类型（应从 `src/api/generated/schema.d.ts` 取）
- ✗ 任意值 `p-[13px]` / `text-[15px]` / `z-[9999]`
- ✗ 品牌色用在主操作、今天、焦点、选中以外的地方
- ✗ 第四级阴影、渐变背景、玻璃拟态
- ✗ 超过「华丽」档 290ms 的动画；位移超过 8px 的进场动画
- ✗ 加载完成后布局跳动
- ✗ 全屏 loading 遮罩
- ✗ 页码分页器
- ✗ 游标分页的列表在取回后再按条件 `.filter()`（见 11.4c：符合条件的项会卡在
  后面的页里取不到，「加载更多」行为不可预期）
- ✗ 提供一个后端并不支持的筛选项（要么补后端，要么不要这个筛选）
- ✗ 给无日期待办编一个假的 `instance_start`（见 11.4d）
- ✗ 把 `due` / `instance_start` 为空当成逾期
- ✗ 给 portal 出去的 Select / Popover / Dropdown 盖 `z-dropdown`（见 4.5）
- ✗ `Checkbox` / `Switch` 上写 `:checked` / `@update:checked`（见 12.5）
- ✗ 用 `wrapper.vm.$emit('update:xxx')` 代替真实点击来测受控组件（见 12.6）
- ✗ 只读集合上出现改 `raw_data` 的编辑入口（覆盖层编辑除外）
- ✗ 保存时丢弃 UI 不认识的字段
- ✗ 悬停才出现的**唯一**操作入口
- ✗ 自研组件放进 `components/ui/`
- ✗ `/widget` 组件 import `/app` 组件，或 import Dialog / Command / Data Table
- ✗ 为 widget 引入第二套组件库（Naive / Element / Ant）
- ✗ 在 `/app` 里做一套与 `app_settings` 平行的用户配置页
