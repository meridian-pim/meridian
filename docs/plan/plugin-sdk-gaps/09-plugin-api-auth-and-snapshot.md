# 09 · 插件 API 统一鉴权与覆盖后快照

状态：已实施（时间窗边界见下）

范围：**大**（宿主客户端 API Token 与插件路由授权、SDK 只读数据门面、ClassIsland 服务端和客户端迁移；涉及宿主数据结构及用户侧管理界面）。

## 现状与缺口

- 宿主已有插件路由注册：插件通过 `ctx.register_router()` 登记 `APIRouter`，宿主将其挂到 `/api/v1/plugins/{id}/...`，并检查插件是否启用、绑定插件请求日志上下文。路由分发不需要重做。
- 当前插件路由由各插件自行声明认证依赖，没有统一的路由权限登记和宿主级授权检查。ClassIsland 目前使用 `ApiWidgetUser`，客户端则用 Widget Token 调用插件路由和通用 `GET /api/v1/widget/today`。
- Widget API 会应用覆盖层，但为 Meridian UI 保留 `overlay_hidden=true` 项和原字段；ClassIsland 数据模型忽略该标记，隐藏项可能继续显示或写入 ClassIsland。
- Plugin SDK 有事件与待办的单资源 CRUD 门面，但没有按当前用户、集合和时间窗口列出覆盖后展开实例的公开门面。插件直接调用领域服务会依赖宿主内部实现。
- Widget Token 同时承担 Widget 前端凭据和外部客户端凭据，不适合作为未来插件级权限分配的基础。

## 目标

- 为程序化客户端提供独立于 Widget Token 的用户级 API Token。Token 绑定用户和客户端标识，可撤销、可设置有效期；数据库只保存摘要，原始值仅在签发时展示。
- 插件为其对外路由声明带命名空间的权限项，例如 `classisland.sync.read`。宿主提供权限登记和授权管理；用户为具体客户端 Token 授予所需权限。
- 宿主在插件处理器执行前统一校验 Token、所属用户、插件启用状态和路由所需权限。缺少权限声明的外部路由默认拒绝或导致插件注册失败。
- 宿主向已授权的插件处理器注入可信的请求上下文，包括用户 ID、凭据 ID、授权权限、数据库 session 和 runtime。插件不得从请求参数接收或覆盖当前用户 ID。
- Widget Token 只用于 Widget / kiosk 前端路由；浏览器管理页面继续使用宿主会话。程序化插件客户端使用单独的 API Token。
- ClassIsland 远程地址使用 HTTPS 传输 Bearer Token；仅本机回环地址允许 HTTP。
- Plugin SDK 提供按用户、集合和时间窗口读取 VEVENT / VTODO 展开实例的只读方法，默认应用覆盖层，返回合并字段和明确的 `none / patch / hide / add` 状态。
- ClassIsland 使用自己的插件 API 响应协议；快照省略 `hide`，保留修改和新增项。未来插件复用宿主鉴权和 SDK 数据门面，但自行维护路由、字段和协议。
- 通用 `/api/v1/widget/today` 保持 Widget 前端所需的覆盖层语义，不承担插件客户端协议。

## 范围

- 宿主增加 API Token 签发、撤销、过期检查和管理端权限分配入口；Token 按用户和客户端分别签发，不使用所有客户端共享的管理员密钥。
- 为插件路由登记权限元数据，并在宿主路由接入处统一执行认证和授权。初期按插件及读写操作划分权限，权限标识使用插件命名空间；接口保留扩展到更细子权限的空间。
- 将用户身份和权限检查集中在宿主。插件负责业务处理，不解析 bearer token、不自行判断 Token 是否有效；插件仍须通过带用户范围的 SDK 门面访问数据。
- 在 `PluginEvents` / `PluginTasks` 或共同只读门面增加展开实例列表方法。查询必须验证集合归属并强制按当前用户过滤；输出不包含 `raw_data`。
- ClassIsland 在现有 `/api/v1/plugins/classisland/...` 路径下提供自己的同步快照 API，并为配置、实时状态、同步数据项、SSE 和提醒确认等客户端路由登记所需权限。
- ClassIsland 客户端改为使用新 API Token 和插件快照 API；删除对通用 Widget 快照的依赖。Widget Token 不再被 ClassIsland 客户端插件 API 接受。
- 不实现 OAuth/OIDC、插件代码沙箱或第三方插件隔离；插件仍运行在 Meridian 进程内。

## 兼容性与发行说明

本批允许破坏性变更，不保留旧 Widget Token 调用插件路由的双栈兼容。升级后，ClassIsland 客户端需要配置新签发的 API Token。发行说明简要说明凭据和快照路由变更及重新配置步骤。

## 验收

1. API Token 绑定唯一用户和客户端；宿主只存储摘要，能撤销并拒绝过期 Token。
2. 插件外部路由在调用处理器前由宿主统一鉴权；无效 Token、未授权权限、已禁用插件均被拒绝。客户端不能通过请求参数切换用户。
3. 插件路由所需权限在注册信息中可审查、可授权；未声明权限的外部路由不会无保护地开放。
4. SDK 读取接口只能返回当前用户有权读取集合中的数据，且不暴露 `raw_data`；结果包含覆盖后的字段和明确的覆盖状态。
5. ClassIsland 快照 API 默认省略覆盖层隐藏的事件和待办，保留 patch 与 add；原生课表、组件和当前日程视图使用同一快照。
6. ClassIsland 客户端用新 API Token 请求插件路由；Widget Token 只留给 Widget / kiosk 前端路由。
7. 后续插件可复用路由注册、权限登记、宿主鉴权和 SDK 读取门面，同时定义自己的响应协议。
8. 补充 Token 生命周期、路由授权、用户隔离、覆盖层过滤和 ClassIsland 迁移测试；按仓库约定由云端 CI 运行，不在本地跑测试。

## 评审边界

Plugin SDK 复用宿主现有 occurrence 查询：先按原始索引时间筛选实例，再叠加覆盖层。若 patch 改变 DTSTART / DUE，返回字段会反映修改值，但被移入窗口的原始实例不会额外补查；被移出窗口的原始实例仍可能返回。按覆盖后有效时间完整重算窗口需要扩展宿主重复规则查询，留待单独设计。
