# 04 · URL 命名空间

URL 布局必须在 Phase 0 一次定好。DAV 客户端会把发现到的 URL 长期缓存，
上线后改动路径等于让所有客户端重新配置账户。

## 1. 全局分区

```text
/                          → 302 /app/
/.well-known/caldav        → 301 /dav/                    (RFC 6764)
/.well-known/carddav       → 301 /dav/
/health                    → 存活探针，无需认证
/ready                     → 就绪探针（数据库；JSON 含 pending_restart / restart_strategy / base_url）
/version                   → 版本信息（含 git_commit；`DEV_WATERMARK=true` 时另含系统信息）
/api/get-version-info      → 运行版本探针（version / commit_id / commit_offset；源码读 git，镜像用构建戳）

/dav/                      → Full DAV      ← 主要目标客户端
/compat/                   → Compat DAV    ← 能力较弱的客户端
/api/v1/                   → REST API      ← Web UI 共用
/mcp                       → MCP endpoint  ← Hermes 等 Agent
/login                     → 登录（SPA 精确路径）
/setup                     → 首次向导（SPA 精确路径；库里还没有用户时）
/forbidden                 → 已登录但无权进 /admin（SPA 精确路径）
/app/                      → 用户 Web UI (SPA)
/admin/                    → 管理 Web UI (SPA)
/widget/                   → 响应式今日看板 (SPA)
/assets/                   → Vue 构建产物静态资源（含自托管 Vditor `dist`：`/assets/vditor/dist/`）
```

`/.well-known/*` 用 **301** 而不是 302：部分客户端只在 301 时才更新缓存的 base URL。
必须支持 `PROPFIND` 方法本身被重定向 —— Apple 客户端会直接对 `/.well-known/caldav`
发 `PROPFIND`，因此重定向要对所有 HTTP 方法生效，不只是 GET。

`GET /ready` 数据库可达时 200，JSON 含 `status`、`database`、`base_url`、
`pending_restart`（与启动指纹不一致的 `restart_required` 键；没有则为空列表）、
`restart_strategy`。`/health` 只表示进程活着。详见 [10-jobs.md](10-jobs.md)。

## 2. DAV 命名空间

`/dav/` 与 `/compat/` 结构完全相同，只是投影策略不同。以下用 `{root}` 代表两者之一。

```text
{root}/                                         DAV 根，PROPFIND 返回 current-user-principal
│
├── principals/
│   └── {user}/                                 principal 资源
│                                               ├─ calendar-home-set     → {root}/calendars/{user}/
│                                               ├─ addressbook-home-set  → {root}/addressbooks/{user}/
│                                               └─ calendar-user-address-set
│
├── calendars/
│   └── {user}/                                 calendar-home-set
│       ├── {collection-slug}/                  calendar collection
│       │   ├── {resource}.ics                  单个 VEVENT / VTODO 资源
│       │   └── ...
│       ├── inbox/                              预留（Scheduling，第一版返回空集合）
│       └── outbox/                             预留
│
└── addressbooks/
    └── {user}/                                 addressbook-home-set
        └── {collection-slug}/
            ├── {resource}.vcf
            └── ...
```

具体例子：

```text
/dav/principals/loong/
/dav/calendars/loong/calendar/                  默认主日历（可写）
/dav/calendars/loong/calendar/8f2c1a90.ics
/dav/calendars/loong/highlights/                系统生成，只读
/dav/calendars/loong/external-school/           外部镜像，只读
/dav/addressbooks/loong/contacts/
/dav/addressbooks/loong/contacts/3d7b52e1.vcf
```

### 各层支持的方法

| 路径 | 方法 |
|---|---|
| `{root}/` | `OPTIONS` `PROPFIND` |
| `{root}/principals/{user}/` | `OPTIONS` `PROPFIND` `REPORT`(principal-search 可选) |
| `{root}/calendars/{user}/` | `OPTIONS` `PROPFIND` `MKCALENDAR`(子集合) |
| `{root}/calendars/{user}/{slug}/` | `OPTIONS` `PROPFIND` `PROPPATCH` `REPORT` `MKCALENDAR` `DELETE` |
| `{root}/calendars/{user}/{slug}/{res}.ics` | `OPTIONS` `GET` `HEAD` `PUT` `DELETE` `PROPFIND` |
| `{root}/addressbooks/...` | 同上，`MKCOL` 替代 `MKCALENDAR` |

`REPORT` 支持的报告类型：`calendar-query`、`calendar-multiget`、`sync-collection`、
`addressbook-query`、`addressbook-multiget`、`free-busy-query`（可选）。

### 租户绑定（硬性不变量）

路径里的 `{user}` 必须等于**当前认证主体**，REST/MCP 的 `{id}` 查找必须带
`user_id` 过滤。DAV 只验证 `dav_credentials` 有效是不够的：凭据属于用户 A
时，访问 `/dav/calendars/B/` 必须 403。

这是多账号下的硬隔离，不是共享模型。不要把它理解成「所以实例设置也要按人拆」。共享日历与 ACL 明确不做。

### 资源 href 规则

- 文件名由服务器生成还是客户端指定？**客户端指定优先**。CalDAV 客户端 `PUT` 到
  自己选的 URL，服务器必须接受，不能改写。
- 服务器自己创建资源（REST / MCP）时，href = `{uuid4-hex-前16位}.ics`。
- 派生资源（Highlights）用确定性 href：`sha256(uid).hexdigest()[:32] + ".ics"`，
  以便同一 UID 始终落到同一路径。
- href 大小写敏感，按字节比较。
- URL 中的 `%` 编码在路由层解码一次，存储的是解码后的文件名。

## 3. REST API

```text
/api/v1/setup                   GET     是否需要首次向导 + 默认 tzid / week_start / base_url
/api/v1/setup                   POST    创建第一个管理员并签发会话 cookie（已有用户则 409）

/api/v1/auth/login              POST    登录，签发会话 cookie
/api/v1/auth/logout             POST
/api/v1/auth/me                 GET     当前用户 + csrf_token，并刷新两个 cookie

/api/v1/me                      PATCH   改 display_name / email / default_tzid / week_start / calendar_overlap_mode
/api/v1/me/collections          GET     本人集合，include_deleted=true 可查已软删集合
/api/v1/me/collections/{id}     DELETE
/api/v1/me/collections/{id}/restore POST
/api/v1/me/history              GET     跨本人集合的版本记录
/api/v1/me/history/{resource_id}/{version_no}/restore POST
/api/v1/me/resources/{id}       GET     本人资源原文、ETag、版本数
/api/v1/me/password             POST    改密码，作废其它会话并重签当前 cookie
/api/v1/me/dav-credentials      GET POST   本人 DAV 应用密码；`/{id}` 支持 PATCH show_original / DELETE
/api/v1/me/mcp-tokens           GET POST   本人 MCP Token；`/{id}` 支持 PATCH show_original / DELETE
/api/v1/me/widget-tokens        GET POST   本人 Widget Token；`/{id}` DELETE
/api/v1/me/plugin-api-permissions GET    当前可选 scope
/api/v1/me/plugin-api-tokens    GET POST   本人 PAT；`/{id}` DELETE
/api/v1/me/dav-credentials/{id}/rotate POST  轮换本人的有效 DAV 应用密码
/api/v1/me/mcp-tokens/{id}/rotate POST  轮换本人的有效 MCP 令牌
/api/v1/me/widget-tokens/{id}/rotate POST  轮换本人的有效小组件令牌
/api/v1/me/plugin-api-tokens/{id}/rotate POST  轮换本人的有效 PAT
/api/v1/me/plugin-api-tokens/{id}/usage GET    本人 PAT 最近 20 次调用

/api/v1/calendars               GET POST
/api/v1/calendars/{id}          GET PATCH DELETE
/api/v1/events                  GET POST            列表支持 start/end/tags/q/calendars
/api/v1/events/{id}             GET PATCH DELETE
/api/v1/events/{id}/occurrences GET
/api/v1/events/{id}/copy        POST    ?to={calendar_id}  复制到本地日历（新 UID）
/api/v1/events/{id}/overlay/clear POST  清除该资源上的覆盖层（含取消隐藏）
/api/v1/tasks                   GET POST
/api/v1/tasks/{id}              GET PATCH DELETE
/api/v1/tasks/{id}/complete     POST
/api/v1/tasks/{id}/overlay/clear POST  清除该资源上的覆盖层（含取消隐藏）

`GET /api/v1/tasks` 支持 `view`、`start`、`end` 等筛选；可传 `include_undated=false`
只查询有日期且落在时间窗内的待办 occurrence。省略该参数时沿用对应 `view` 的既有无日期待办规则。

只读集合（`source_type != local`）上的 `POST/PATCH/DELETE /events`、`PATCH /tasks`、
`POST /tasks/{id}/complete` 写 sidecar 覆盖层，不改 `raw_data`。列表/详情默认已叠覆盖层。
本人资源原文接口仍返回原文。见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。

/api/v1/addressbooks            GET POST
/api/v1/contacts                GET POST
/api/v1/contacts/{id}           GET PATCH DELETE
/api/v1/contacts/{id}/photo     GET PUT DELETE

/api/v1/tags                    GET
/api/v1/tags/operations/{id}    GET                 标签改写任务进度
/api/v1/tags/{name}             PATCH DELETE        改色（200）/ 重命名或删除（202）
/api/v1/search                  GET                 跨 event / task / contact
/api/v1/highlights              GET                 窗口内的派生事件（生日、纪念日等）

/api/v1/widget/today            GET                 今日看板聚合（日程 / 待办 / 重要日期）
/api/v1/widget/session          POST                用 widget Bearer 签发 meridian_widget cookie

/api/v1/history/{type}/{id}                 GET     版本列表
/api/v1/history/{type}/{id}/{version}       GET     单个版本内容
/api/v1/history/{type}/{id}/{version}/restore POST  回滚

/api/v1/trash                   GET                 回收站
/api/v1/trash/{type}/{id}/restore POST

/api/v1/external-sources        GET POST
/api/v1/external-sources/test-connection POST      先验证再保存
/api/v1/external-sources/{id}   GET PATCH DELETE
/api/v1/external-sources/{id}/runs        GET       本人的 CalDAV 或 ICS 同步历史及错误
/api/v1/external-sources/{id}/sync        POST      手动触发入队
/api/v1/external-sources/{id}/collections GET
/api/v1/external-sources/{id}/collections/{cid} PATCH  单集合开关

/api/v1/import                  POST                上传 .ics / .vcf
/api/v1/export/calendars/{id}   GET                 导出 ICS
/api/v1/export/addressbooks/{id} GET                导出 VCF

/api/v1/admin/system            GET
/api/v1/admin/users             GET POST
/api/v1/admin/users/{id}        GET PATCH DELETE
/api/v1/admin/dav-credentials   GET     跨用户凭据元数据；`/{id}` DELETE 为强制撤销
/api/v1/admin/mcp-tokens        GET     跨用户凭据元数据；`/{id}` DELETE 为强制撤销
/api/v1/admin/widget-tokens     GET     跨用户凭据元数据；`/{id}` DELETE 为强制撤销
/api/v1/admin/plugin-api-tokens GET     跨用户凭据元数据；`/{id}` DELETE 为强制撤销
/api/v1/admin/jobs              GET                 ?job=&state=&status=&include_hidden=&limit=&cursor=&runs_cursor=
/api/v1/admin/jobs              POST                入队
/api/v1/admin/jobs/{queue_id}/cancel POST
/api/v1/admin/jobs/{queue_id}/retry  POST
/api/v1/admin/jobs/runs/{run_id}     GET            单次运行详情（个人外部同步隐藏 error）；?include_hidden=
/api/v1/admin/jobs/queue/{queue_id}  GET            队列项详情（个人外部同步隐藏 last_error）；?include_hidden=
/api/v1/admin/crash-reports     GET                 本机崩溃记录摘要及记录功能状态，?limit=&cursor=
/api/v1/admin/crash-reports/{report_id} GET        单次运行的脱敏详情，report_id 为 UUID
/api/v1/admin/error-logs        GET                 进程错误日志；?level=&source=&plugin_id=&since=&until=&q=&limit=&cursor=
/api/v1/admin/history           GET                 兼容入口，限本人
/api/v1/admin/collections       GET                 兼容入口，限本人
/api/v1/admin/collections/{id}  DELETE
/api/v1/admin/collections/{id}/restore POST
/api/v1/admin/resources/{id}    GET                 原文 + ETag + 版本数
/api/v1/admin/sync-runs         GET                 ?source_id=&outcome=
/api/v1/admin/dav-requests      GET                 Debug，``dav.debug_log`` 关闭时 403
/api/v1/admin/dav-clients       GET                 按 UA 聚合的请求量 / 最后访问 / Client Profile
/api/v1/admin/rate-limit-locks  GET                 本进程当前锁定的 identity

/api/v1/admin/plugins           GET                 已加载插件（含禁用）
/api/v1/admin/plugins/{id}      PATCH               启用 / 禁用
/api/v1/admin/plugins/{id}/settings GET PATCH       管理侧设置（app_settings，键 plugin.<id>.<name>）
/api/v1/plugins                 GET                 当前用户可见且有用户侧设置的已启用插件
/api/v1/plugins/{id}/settings   GET PATCH           用户侧设置（user_plugin_settings）
/api/v1/plugins/example/status  GET                 内置 example：id / version / enabled；禁用则 404
```

约定：

- 路径用复数、kebab-case。
- `/auth/*` 是**会话生命周期**（登录、注销、拿当前会话与 CSRF token）；
  `/me` 是**当前用户这个资源**的写入口。`GET /auth/me` 留在 auth 下是因为它
  除了返回用户还会重签 session 与 CSRF cookie，属于会话动作而非资源读取。
- `{id}` 对内是 `dav_resources.id`；同时接受 `uid:` 前缀按 UID 查找，方便 MCP 与脚本。
- 列表统一游标分页：`?limit=&cursor=`，响应含 `next_cursor`。
- 写操作统一支持 `If-Match`（值为资源 ETag），Web UI 借此获得与 DAV 同一套并发控制。
- 错误体统一：`{"error": {"code": "precondition_failed", "message": "...", "detail": {...}}}`。
  参数校验失败（422）也套同一层：`code` 为 `validation_error`，
  `detail.fields` 是压平后的字段路径（`body.summary` → `summary`），供表单定位。
- 版本前缀 `/api/v1` 固定；不兼容变更走 `/api/v2`，不在 v1 里悄悄改语义。

崩溃记录只接受管理员 Web 会话。列表的 `available` 表示当前服务是否已启用本机记录，详情才返回 `stack`。对于 `startup` 和 `runtime`，`recorded_at` 是捕获时间。对于 `unknown`，它是下次启动的发现时间，`last_confirmed_at` 是上次确认运行的时间，`exception_type` 为空且 `stack` 为空数组。见[崩溃记录的部署要求](deployment-operations.md#服务端崩溃记录)。

管理后台任务与错误日志路由（`/api/v1/admin/jobs*`、`/api/v1/admin/error-logs`、
`/admin/jobs`、`/admin/logs`）见上文；契约见 [10-jobs.md](10-jobs.md) 与
[ADR 0016](adr/0016-error-log-store.md)。运维 CLI（`meridian jobs` / `status` /
`restart`）仍可用。

## 4. MCP

```text
/mcp        Streamable HTTP transport（POST + SSE）
```

- 单一端点，鉴权用 `Authorization: Bearer <token>`，token 来自
  `mcp_tokens` 表（`meridian mcp-token issue`，见 [ADR 0008](adr/0008-mcp-token-auth.md)）。
  令牌列 `show_original` 默认 false：主工具返回覆盖后视图。
- 额外 `overlay_*` 工具（原文结果 / 覆盖状态 / 改覆盖层）仅覆盖后令牌、且
  `mcp.overlay_tools_enabled` 时出现。不新开 `/mcp` 路径。
- 注册表 `mcp.enabled=false` 时该路由仍挂载，守卫返回与未注册一致的 404，
  不是 403。这样 `mcp.enabled` 可以热重载。
- 不允许公网匿名访问；建议只绑内网或经反向代理加 IP 白名单。

工具命名 `<域>_<动作>`，完整列表见[产品定义](00-product.md)第二十二节。

### 多账号接口兼容性

- 个人数据接口使用本人 Web 会话，写操作沿用 CSRF 校验。旧 `/admin/history`、`/admin/collections` 和 `/admin/resources` 系列仍要求管理员身份，结果限本人。列表指定其他所有者返回空页，跨账号读写单个对象返回 404。调用方迁到上面的 `/me` 路径，不能通过指定用户编号操作别人的数据。
- 创建账号可设置初始时区与周起始日。管理员更新账号时移除 `default_tzid` 和 `week_start` 字段，否则返回 422。用户通过 `PATCH /api/v1/me` 修改这两项。
- 管理员保留跨用户账号维护、密码重置、凭据元数据与强制撤销权限。实例审计隐藏非本人的详情，DAV 调试日志只显示本人的请求和响应正文。路径、操作时间、来源编号等运维元数据仍可见。具有数据库、服务器或受信任插件代码访问权的运维人员不受 Web 端归属检查约束。
- 全局同步记录保留结果与计数，错误明细在个人源历史中查看。管理任务接口拒绝直接入队或重试单个 `external_sync`，改用个人同步操作。停用或软删除账号后，内置同步跳过后续调度和已排队的执行，落库前重新核验账号。已发出的远端请求可能完成，已提交的批次保留。
- 无需数据库迁移。浏览器中无法确认归属的旧个人偏好保留在原键，登录账号从默认值开始，首次使用时重新设置。

## 5. 前端 SPA 路由

三个布局各自独立挂载，服务端对 `/app` `/admin` `/widget` 做前缀 SPA fallback
（未匹配的子路径返回 `index.html`）。`/login` `/setup` `/forbidden` 是根上的精确路径，
刷新或收藏必须也能拿到 `index.html`，不能只靠客户端从 `/app` 跳过去。

```text
/login                    登录
/setup                    首次向导（无未软删用户时；已初始化则前端送到 /login）
/forbidden                已登录但非管理员

/app/                     今日总览
/app/calendar             月 / 周 / 日 / Agenda（视图与日期走 query string）
/app/tasks                Today / Upcoming / All / Completed
/app/contacts             列表 + 详情 Drawer（详情用 /app/contacts/{id}，关闭抽屉清除 id）
/app/search               全局搜索结果
/app/trash                回收站
/app/settings
/app/settings/data        我的集合、历史记录与原文
/app/settings/external-sync  外部 CalDAV、ICS 管理入口和个人同步历史
/app/settings/plugins
/app/settings/plugins/{id}

/admin/                   系统状态
/admin/users
/admin/dav                DAV 客户端访问汇总
/admin/external-sync      实例同步运行摘要
/admin/history            审计日志
/admin/jobs
/admin/logs               错误日志与崩溃记录
/admin/plugins
/admin/plugins/{id}
/admin/debug

/widget/                  响应式今日看板（时钟 / 下一项 / 日程 / 待办 / 重要日期）
```

Widget 需要能被 iframe 嵌入，因此它的响应头与 `/app` 不同：
`X-Frame-Options` 不设置，改用 `Content-Security-Policy: frame-ancestors`，
允许来源由注册表 `widget.frame_ancestors` 配置。`/widget` 文档响应另加
`Referrer-Policy: no-referrer`，避免 SPA 尚未剥掉的 `?token=` 经 `Referer`
漏出（token 优先放 `#token=`，见 [ADR 0011](adr/0011-widget-dashboard-and-url-token.md)）。

`GET /api/v1/widget/today` 一次返回看板三块数据；`POST /api/v1/widget/session`
用只读 widget Bearer 换 HttpOnly cookie `meridian_widget`（默认 180 天）。
这两条路由的鉴权见第 6 节：widget Bearer 是**第四套** scoped 凭据，**只**打在
`/api/v1/widget/*` 上，不与 MCP 混用。看板 UI 契约见
[12-widget-ui.md](12-widget-ui.md)。

## 6. 路由实现注意事项

1. **非标准 HTTP 方法。** `PROPFIND` / `PROPPATCH` / `REPORT` / `MKCALENDAR` / `MKCOL` /
   `COPY` / `MOVE` 不在 FastAPI 的 `@app.get` 之列，需要用
   `APIRouter.add_api_route(..., methods=["PROPFIND"])` 或自定义 `APIRoute`。
   Phase 1 的第一件事就是把这套注册机制封装到 `dav/methods.py`。

2. **末尾斜杠语义是强制的。** 集合 URL 必须以 `/` 结尾，资源 URL 必须不以 `/` 结尾。
   访问集合时漏了斜杠要 301 到带斜杠版本。Starlette 默认的 `redirect_slashes`
   行为需要显式核对，不能想当然。

3. **`Depth` 头。** `PROPFIND` 必须正确处理 `Depth: 0` / `1` / `infinity`；
   对 `infinity` 可以返回 `403` + `DAV:propfind-finite-depth`，这是被允许的。

4. **`OPTIONS` 的 `DAV` 头。** 必须在集合与资源上都返回，内容至少包含
   `1, 2, 3, calendar-access, addressbook, extended-mkcol`。
   Apple 客户端依赖这个头判断服务器能力，缺了就直接不认。

5. **认证域分离。** `/dav/` 与 `/compat/` 用 HTTP Basic（校验 `dav_credentials`），
   `/api/v1/` 用会话 cookie `meridian_session`，`/mcp` 用 MCP Bearer（`mrd_…`）。
   **第四套**只打在 `/api/v1/widget/*`：widget Bearer `wdg_…`（`widget_tokens`
   表）或 `meridian_widget` cookie，一律只读，禁止拿去调其它 REST，也禁止与
   MCP token 互换。API **不**从 query string 读 token；SPA 才解析 `?token=` /
   `#token=`。四套认证互不复用，避免 CSRF 或 kiosk URL 从一个入口跨到另一个。

### 本人访问凭据的轮换和撤销

0050 为四类个人凭据增加整数 `key_version`，从 1 开始。先升级全部服务进程，再使用新界面。只要存在已轮换记录就拒绝降级，以免旧版忽略密钥版本。管理员代管入口保持原状。个人操作只接受本人有效网页会话和 CSRF，轮换与撤销均按完整类别、本人、记录编号及版本加锁复核。列表返回的 `public_id` 是数据库记录号的十进制字符串，左侧补零至至少四位，与密钥材料无关。保留旧数字 id 兼容既有客户端，网页用完整字符串构造路径，避免长 ID 舍入。

在「设置 → 密码与凭证」中点轮换，核对名称和编号后确认一次。轮换 POST 无需请求体，和撤销 DELETE 一样发送列表版本，例如 `If-Match: "2"`。旧客户端未发此头只匹配版本 1。不可用或版本变化返回 404，请刷新后重新确认。成功返回 201 和一次性 password 或 token，旧密钥及来源小组件 Cookie 立即失效，名称、配置、授权、到期日、设备和使用记录不变。立即保存并更新客户端。响应丢失时先刷新核对版本，无法再读取原结果，必要时重新轮换。

撤销先核对类别、名称、公开编号和失效影响，点击「继续撤销」。再输入界面高亮的公开编号末四位，例如编号 9007199254740993 需输入 0993。保留前导零，支持全角数字和首尾空白。最后主动点击或键盘激活「确认撤销」。两步均可取消。输入只防误触，不发送给服务端。成功返回 204。撤销后新建会获得独立编号，不继承旧设备绑定。
