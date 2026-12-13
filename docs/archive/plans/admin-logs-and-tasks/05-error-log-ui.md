状态：已完成

# 05 · 错误日志后台页

范围：**中**（新 admin 页 + 列表筛选）。本批 2 条。

主要文件：新 `LogsView.vue`（或同等命名）、`components/admin/*ErrorLog*`、`router/admin.routes.ts`、`nav.ts` / `AppShell.vue`、`api/admin.ts`、`queryKeys.ts`、`locales/*/admin.ts`。

不要顺手改：`JobsPanel.vue`（[04](04-jobs-ui.md)）；不要把 DAV body 查看器硬塞进错误日志。

## 怎么做

**依赖 [02](02-error-log-backend.md)。** 与 [04](04-jobs-ui.md) 可同一轮并行；共享文件冲突时见 04「怎么做」。

1. （可并行；文件：新 View/Panel + logs API 客户端 + 路由/nav/文案）列表页 + 筛选 + 无限滚动。
2. （同批）行详情：轻量 Dialog 看 message / 结构化字段即可（无需单独 GET，除非 02 只做了 list——若 list 已含全文则不要多造端点）。
3. 子代理不指定 `model`（除非用户点名）。

做完跑：前端单测若有筛选 serialize；`make gen-types` 若 02 未跑则本批补。子代理不要 commit。

---

## 列表与筛选 UI

- **目标：** `/admin/logs` 可浏览入库错误日志；可按 level、source（system/plugin）、plugin_id、时间范围筛选；cursor「加载更多」。
- **位置：** 新 View + Panel；`queryKeys.admin` 下新分支；侧栏文案（中/英）；仅 admin。
- **思路：** 复用 Users/Audit/DAV 的 `useInfiniteQuery` + `cursorPagination` + `DataTable` 模式。筛选可先本地 state（与 SyncRuns 类似）；若需要可分享链接再学 DAV 的 URL query。**不要**在此页混入 audit 或 DAV 请求行；**不要**默认拉 DEBUG。

---

## 导航与权限呈现

- **目标：** 管理员能从侧栏进入；无权限/非 admin 不可见或与其它 admin 一致。
- **位置：** `ADMIN_PRIMARY_NAV`、`admin.routes.ts`、locale `admin.nav.logs`。
- **思路：** 不像 DAV debug 依赖设置开关才显示——错误日志页常驻（无数据时 EmptyState）。设置项 `logging.error_log_level` / `retention.error_log_days` 走现有 System/设置 UI 注册即可（若设置页自动捡 registry，本批只确认键名与文案）。**不要**做第二套设置表单框架。
