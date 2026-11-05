# 13 · UI 风格与前端技术栈

本文从 Meridian 当前 Web UI 中提炼可跨页面复用的视觉基线、交互约定和前端技术栈，供新增界面与评估技术选择时参考。它概括通用规则；`[11-ui-design.md](11-ui-design.md)` 继续约束 `/app`、`/admin` 等页面的详细行为，`[12-widget-ui.md](12-widget-ui.md)` 约束 Widget 专属布局。

文中的视觉取值以 `frontend/src/styles/main.css` 为准，依赖与版本范围以 `frontend/package.json` 为准。需要精确实现时，应核对这些源文件及详细 UI 契约。

## 1. 设计基调

Meridian 是日历、待办和联系人等个人信息的工作工具。界面应安静、紧凑、内容优先：

- 让日历、列表和表格成为视觉主体，顶栏、侧栏和按钮保持克制；
- 优先满足信息密度和操作效率，避免装饰性渐变、玻璃效果和大面积空白；
- 主要操作应有清晰状态反馈，内容更新及时，页面切换避免明显等待；
- 控件和文案使用用户熟悉的概念；默认流程简短，高级选项按需展开；
- 重要限制、只读状态和操作失败原因应直接可见，不静默隐藏或吞掉错误。

## 2. 视觉基线

### 颜色与主题

颜色使用 OKLCH，并通过语义 token 表达用途。业务组件优先使用 Meridian token；`components/ui/` 中的 shadcn-vue 组件使用兼容别名：

| 语义 | Meridian token | 用途 |
| --- | --- | --- |
| 页面、凹陷区、浮层 | `surface`、`surface-sunken`、`surface-raised` | 页面底色、侧栏/表头、卡片/弹层 |
| 文字、边框 | `content`、`content-muted`、`border-subtle` | 正文、辅助说明、控件与分隔线 |
| 品牌色 | `brand`、`brand-contrast` | 主操作、焦点、选中和当前日期 |
| 状态色 | `danger`、`success`、`warning`、`readonly` | 危险、成功、警告和只读状态 |

品牌色只用于需要强调的操作或状态，不用来装饰大块容器。暗色主题通过 `.dark` 覆盖 Meridian 语义 token，shadcn 别名随之变化；不要在组件中另设一套颜色真值。

### 排版、间距与形状

- 界面正文基准为 `text-sm`（14px）；页面标题通常为 20px，区块标题 16px，说明和密集数据 12px。
- 字重以 normal、medium、semibold 为主。图标默认使用 Lucide 线性图标，常规尺寸为 16px。
- 间距基于 Tailwind 的 4px 刻度，常用 4、8、12、16、24、32px；优先复用刻度，避免散落任意像素值。
- 基础圆角为 8px，控件略小，卡片和弹层使用基础圆角；不通过大量圆角和阴影营造消费品式观感。
- 层次分为平面、抬升、覆盖三级。平面靠细边框分隔；卡片、下拉和浮层使用轻阴影；对话框和抽屉使用遮罩与覆盖层阴影。遮罩不加背景模糊。

### 布局与响应式

布局让内容占满可用空间，并由各面板管理自己的滚动。当前应用外壳可作为参考：顶栏 52px、工具栏 48px、桌面侧栏 240px，折叠图标栏 56px；手机端使用 56px 底部导航。

- `<768px`：单栏，侧栏改为 Sheet，主要导航放到底部，编辑界面使用适合触摸的抽屉。
- `768–1279px`：侧栏可折叠，主内容保持单栏。
- `≥1280px`：侧栏常驻；空间足够时，详情可在右侧分屏呈现。
- 详情、编辑和筛选应按屏幕空间选择 Popover、Drawer 或 Dialog，避免遮挡主要内容。

这些尺寸是 Meridian 当前布局的默认值。新增页面应先复用现有 shell 和响应式组件，再根据内容验证是否需要例外。

### 动效与层级

动效仅用于解释状态变化，不应成为注意力焦点。当前基准时长为快速 120ms、常规 180ms、慢速 240ms；进出场使用统一缓动曲线。层级使用集中定义的 z-index token，避免在组件中随手增加字面量。必须响应 `prefers-reduced-motion`，减少位移、缩放和非必要动画。

## 3. 组件与交互约定

- 优先使用仓库内的 shadcn-vue 组件和 Reka UI 原语，复用其键盘操作、焦点管理和 ARIA 行为。
- `components/ui/` 只放生成并维护的基础 UI 组件；跨领域组件放 `common/` 或 `form/`，业务组件放对应领域目录。
- 相同结构重复到第三处时再抽通用组件；新增依赖前先检查现有组件、Reka UI 和 VueUse 是否已有能力。
- 关键操作不能只在 hover 时出现；桌面端常用操作提供快捷键提示或 Tooltip，常见确认流程支持键盘操作。
- 弹层保持浅层嵌套，避免超过两层。破坏性操作说明影响并要求明确确认。
- 所有异步操作提供进行中、成功或失败反馈；错误展示具体原因。乐观更新只用于可回滚且用户预期即时生效的操作。
- 加载骨架与最终内容保持相同几何尺寸，避免加载完成后页面跳动；空状态和错误状态说明下一步可做什么。
- 表单提供可读标签、明确校验信息和键盘焦点反馈；图标按钮应有可访问名称，焦点环在键盘导航时清晰可见。

## 4. 当前前端技术栈

下表版本为 `frontend/package.json` 声明的范围，不代表锁文件解析出的精确安装版本。增加依赖前先确认现有方案确实无法满足需求。

| 用途 | 当前方案 | 项目内职责 |
| --- | --- | --- |
| UI 框架与语言 | Vue 3、TypeScript、Vue SFC Composition API | 页面与组件；以 `<script setup lang="ts">` 为主 |
| 开发与构建 | Vite、`@vitejs/plugin-vue`、`@tailwindcss/vite` | 开发服务、路由代码分割和生产构建 |
| 样式 | Tailwind CSS v4、CSS-first | `frontend/src/styles/main.css` 定义 token 与主题 |
| 组件 | shadcn-vue（New York 风格）、Reka UI | shadcn 组件源码放在 `frontend/src/components/ui/` |
| 图标 | `@lucide/vue` | 统一使用 Lucide 图标 |
| 路由与本地状态 | Vue Router、Pinia | URL 保存可分享视图状态；Pinia 保存 UI 偏好和登录身份 |
| 服务端状态 | `@tanstack/vue-query` | API 数据缓存、请求状态、刷新和乐观更新 |
| 国际化 | `vue-i18n` | 用户界面文本与语言切换 |
| 日历 | `@fullcalendar/vue3` 7、`temporal-polyfill` | 日历交互；日历引擎路由级动态导入 |
| 日期时间 | `@internationalized/date`、原生 `Intl` | 日期和时区处理，不引入 Moment 或 Day.js |
| 表格 | `@tanstack/vue-table` | 管理界面的数据表格 |
| Markdown | Vditor | 描述与备注编辑；资源按需加载并自托管 |
| 样式工具 | `class-variance-authority`、`clsx`、`tailwind-merge` | 组件变体与 class 合并 |
| 组件动效 | `tw-animate-css`、Reka UI `data-state`、`motion-v` | 常规状态过渡；`motion-v` 仅用于时间记录条淡入，见 `components/time/TimeRecordBlock.vue` |
| 单元测试与浏览器测试 | Vitest、`@vue/test-utils`、Playwright | 组件/逻辑测试及端到端场景 |

当前 Node.js 引擎范围见 `frontend/package.json`。生产前端由 Vite 构建，作为静态资源随 Meridian 服务提供；开发代理也在 `frontend/vite.config.ts` 中配置。

## 5. 实现入口

| 关注内容 | 源文件或文档 |
| --- | --- |
| 颜色、阴影、圆角、z-index、动效与布局 token | [`frontend/src/styles/main.css`](../frontend/src/styles/main.css) |
| 依赖版本范围与脚本 | [`frontend/package.json`](../frontend/package.json) |
| Tailwind、Vue 插件、构建和开发代理 | [`frontend/vite.config.ts`](../frontend/vite.config.ts) |
| shadcn-vue 生成器配置 | [`frontend/components.json`](../frontend/components.json) |
| Meridian 页面详细视觉与交互契约 | [`11-ui-design.md`](11-ui-design.md) |
| Widget 专属布局与嵌入规则 | [`12-widget-ui.md`](12-widget-ui.md) |

如果要改变视觉 token、组件体系或全局交互规则，应同时核对实现与详细契约，并更新相关文档；页面特有需求则留在对应页面契约中。
