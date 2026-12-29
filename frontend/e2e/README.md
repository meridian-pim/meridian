# E2E 测试

Playwright，跑在**真实后端**上，不 mock 网络。

## 前置

```bash
make db-up          # PostgreSQL
make migrate
uv run meridian create-user --username e2e --password e2e-password --admin
make dev-api        # 后端跑在 8000
```

前端由 `playwright.config.ts` 的 `webServer` 自动拉起（`npm run dev`，5173）。
若前端已经在跑，设 `E2E_NO_SERVER=1` 跳过。

首次使用需要装浏览器：

```bash
cd frontend && npx playwright install chromium
```

手机 project 用 Chromium 套 iPhone 15 视口（不另装 WebKit）。
GitHub CI 的浏览器任务使用专用数据库，并在启动服务前将该数据库的
`auth.rate_limit_per_minute` 设为 6000；浏览器及 API 辅助请求均来自同一个 CI IP，
默认额度可能被整批测试耗尽。生产默认值不变，本地运行沿用本地配置。
需要跨浏览器验证时另装 `npx playwright install firefox webkit`。默认运行仅包含
`chromium` 和 `mobile`；设置 `E2E_ALL_BROWSERS=1` 启用四个项目，随后可使用
`--project=firefox` 或 `--project=webkit` 单独选择。

## 运行

```bash
make e2e                    # 全部
cd frontend && npm run test:e2e -- --project=chromium
cd frontend && E2E_NO_SERVER=1 npx playwright test --project=chromium
cd frontend && E2E_NO_SERVER=1 npx playwright test --project=mobile
cd frontend && E2E_ALL_BROWSERS=1 E2E_NO_SERVER=1 npx playwright test --project=firefox
cd frontend && E2E_ALL_BROWSERS=1 E2E_NO_SERVER=1 npx playwright test --project=webkit
cd frontend && npm run test:e2e:ui
```

## 约定

- 每个用例自带前置数据，跑完自己清干净。不依赖其它用例留下的状态
  （`fullyParallel: false` + `workers: 1`，但仍不要互相依赖）。
- 断言用**用户可见的东西**：可访问名、文本、URL。不要用 CSS class 选择器
  —— 那是实现细节，改样式就红。需要稳定钩子时加 `data-testid`。
- 登录走 UI。后续清理可用 `page.request` + CSRF cookie（见 `e2e/helpers/`）。
- 手机 project（iPhone 15 视口，Chromium）至少覆盖：登录、待办添加、日历能打开。
  管理端宽表 / 签发 DAV 密码 / 日历创建 / 重复范围 / 联系人编辑只在桌面项目跑。

## Playwright 覆盖

| spec                         | 覆盖                                                                                                                                                                                                                 |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `auth.spec.ts`               | 未登录 `/app` → `/login`；e2e 账号登录进 `/app`                                                                                                                                                                      |
| `time.spec.ts`               | 当天新建计时、顶栏与菜单逐帧同秒、暂停后刷新续计、专注进出与焦点返回、结束后核对停顿留白和两段工时。使用独立、无进行中计时的测试账号，按本例创建的编号清理。                                                         |
| `offline.spec.ts`            | 生产构建中断网重开页面、读取已下载待办，并在重连后恢复；应使用专用测试账号。                                                                                                                                         |
| `calendar.spec.ts`           | 周视图能打开并新建事件；重复事件编辑覆盖「仅此次」「此次及以后」「全部」，刷新后读回实例；「此次及以后」分别覆盖全天和定时事件。未写 FullCalendar 拖拽。                                                             |
| `tasks.spec.ts`              | `/app/tasks?view=all` 无日期待办立刻可见；勾选后出现在「已完成」                                                                                                                                                     |
| `contacts.spec.ts`           | 只填姓名可保存；自定义字段改姓名后仍在（UI 自定义字段，不是完整 `X-APPLE-*`）                                                                                                                                        |
| `readonly.spec.ts`           | 独立新用户的侧栏 Highlights 只读标记；未测只读事件编辑和拖拽。                                                                                                                                                       |
| `admin-dav-password.spec.ts` | 用户在 `/app/settings/security` 自助创建、查看一次性 DAV 密码并吊销。                                                                                                                                                |
| `admin-forbidden.spec.ts`    | 非管理员使用个人数据与同步、访问后台被拒、同浏览器切号                                                                                                                                                               |
| `admin-smoke.spec.ts`        | 管理员进 `/admin`、`/admin/users`、`/admin/dav`；客户端表与个人集合分离，Highlights 无删除                                                                                                                           |
| `widget.spec.ts`             | 未登录不跳登录；400×300 / 500×400 / 320×480 / 1280×720 / 1920×1080 无横滚；`theme=dark`+`chrome=0`；iframe；20 条日程区内滚动；空看板无新建；`#tag` chip 与 `interactive=0` 只读；`#token=` 无登录只读；`?sections=` |

刻意不覆盖（真机 / 外部服务）：

- 拖拽改时间后经 iPhone 显示一致（FullCalendar 拖拽在 Playwright 里不稳定，未写 flaky drag）
- iPhone 的 `X-APPLE-*` / 复杂 VALARM 往返
- 用 DAV URL 在 iPhone 上添加账户
- 外部同步首次同步（开发库没有同步源）
- 412 冲突提示（需双客户端并发写）

## 环境变量

| 变量                     | 默认                    | 说明                                                                    |
| ------------------------ | ----------------------- | ----------------------------------------------------------------------- |
| `E2E_BASE_URL`           | `http://localhost:5173` | 被测地址（用 `localhost`，见 playwright.config.ts 注释）                |
| `E2E_NO_SERVER`          | 未设置                  | 设了就不自动拉起 dev server                                             |
| `E2E_USERNAME`           | `e2e`                   | 测试账号                                                                |
| `E2E_PASSWORD`           | `e2e-password`          | 测试账号密码                                                            |
| `E2E_OFFLINE_PRODUCTION` | 未设置                  | 设为 `1` 时运行离线测试；后端须托管生产构建，并设置 `E2E_NO_SERVER=1`。 |
| `E2E_ALL_BROWSERS`       | 未设置                  | 设为 `1` 时默认运行额外的 Firefox 和 WebKit 项目。                      |

## SDK v2 示例

`plugin-sdk.spec.ts` 默认跳过。只在独立测试库中启用，账号和服务均沿用上面的测试配置。按 [SDK 开发说明](../../sdk/README.md) 在目标路径安装 `agenda` 示例及其独立虚拟环境。将 `MERIDIAN_PLUGINS_DIR` 指向示例目录的父目录后启动后端，确保未设置示例的分发范围和个人启用策略。

```sh
E2E_SDK_AGENDA=1 npm run test:e2e -- e2e/plugin-sdk.spec.ts --project=chromium
```

用例临时把示例强制分发给新建普通用户，验证用户在自己的页面授权并选择日历、重复同步和撤权，最后清理策略和测试用户。请勿对使用中的实例运行。
