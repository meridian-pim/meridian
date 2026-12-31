# 个人访问令牌与插件客户端 API

外部脚本和插件客户端共用个人访问令牌（PAT）。每个插件仍拥有自己的
`/api/v1/plugins/{plugin_id}/...` 路径、请求模型与响应协议。

[SDK v2](plugin-sdk-v2.md) 通过清单登记设备查询，复用下述 PAT。文中的 `register(ctx)` 和直接访问宿主 Python 对象的例子适用于旧版插件。

## 签发与使用

打开[设置 → 密码与凭证](public/credentials.md)，为每个设备单独签发 PAT。选择插件、权限和有效期。默认 90 天，也可自定义或长期有效。数据库只保存随机密钥的 SHA-256 摘要。创建或轮换时只显示一次密钥。设备在 HTTPS 请求中发送 `Authorization: Bearer <PAT>`。请把完整令牌连同前缀一起保存。管理员跨账号操作仅限查看元数据和强制撤销。设备自查与原位轮换见[设备 PAT 身份自查](plugin-sdk-v2.md#设备-pat-身份自查)。

ClassIsland 客户端仅对本机回环地址使用 HTTP；远程服务地址必须使用 HTTPS，以保护 Bearer Token。

比如只想让脚本查询正在计时的记录，勾选「读取工时」（`host:time.read`），复制令牌到客户端的秘密存储。下面的例子从环境变量读取令牌。

```sh
printf 'Authorization: Bearer %s\n' "$MERIDIAN_PAT" |
  curl --fail --header @- \
    "$MERIDIAN_URL/api/v1/time-records/running"
```

每个客户端单独签发一枚令牌，方便按设备撤销。通用宿主权限按操作划分。设备待办交换还会核对本人选择的日历和对象范围。只调用插件查询时，签发对应插件的只读权限即可。

**轮换成功后旧密钥立即失效。** 同一记录保留设备身份、标签、权限和原到期时间。需要延长期限、调整权限或让两个客户端短期并行时，先另行签发，替换客户端配置后再撤销旧令牌。若错过新令牌的明文显示，只能再次轮换或重新签发。

使用记录按实例的审计日志保留策略清理，最多展示最近 20 次已记录的调用，包括时间、客户端 IP、User-Agent、HTTP 方法和路由模板。记录随请求事务提交，不包含请求正文或查询参数。认证失败和回滚的请求不会出现在这份列表里。

联动设备可用[设备 PAT 身份自查](plugin-sdk-v2.md#设备-pat-身份自查)核对本人和当前授权。该接口不写使用记录，不刷新最近使用时间。原位轮换递增 key_version。客户端需更新 PAT 并复核完整绑定。撤销后新建以及旧版轮换导致编号变化时，隔离旧队列，禁止猜测迁移。

Token 绑定单一用户。插件路由的用户身份来自 Token，不接受请求参数切换用户。每次请求都
检查 Token、过期时间、用户有效状态、插件启用状态和路由 scope。Widget Token 仅用于
`/api/v1/widget/...` 看板路由，不是插件客户端凭据。

## 宿主 REST 权限

宿主权限以 `host:` 开头，插件权限使用 `插件 ID.权限键`。每个宿主分组可分别勾选 `read`、`write` 和 `delete`，例如 `host:tasks.write`。写入和删除不会自动包含列表读取权限。写接口可能返回写入结果和更新后的记录。

| 分组 | 主要接口 | 授权范围 |
|---|---|---|
| `calendar` | `/api/v1/events` | 日程与重复实例。复制需要读和写，移动还要有删除权限。 |
| `tasks` | `/api/v1/tasks` | 待办和完成操作。移动需要写和删除权限。 |
| `contacts` | `/api/v1/contacts` | 联系人及照片。读取通讯录目录也需要此组的读取权限。 |
| `time` | `/api/v1/time-records` | 工时、计时和汇总。修改已有记录需要同时授予读取和写入权限。查看或指定关联数据时还会检查对应资源的读取权限。 |

日历总览读取 `GET /api/v1/time-records/calendar` 时，同时需要 `host:time.read`、`host:calendar.read` 和 `host:tasks.read`。用 `start` 和 `end` 指定带时区的半开时间窗，游标按工时分页。关联工时的 `linked_collection_id` 来自当前账号有效的来源，独立工时返回空值。显式传 `include_hidden=true` 可查看已隐藏来源并按 `linked_hidden` 标注。工时没有重复实例键，系列存在局部隐藏时默认保守过滤对应关联。失效、无权限或无法核验的关联不进入总览。过滤后空页可能仍有下一页。原有工时列表与汇总沿用原契约。

`GET /api/v1/tasks?view=all` 默认忽略已完成项。日历按时间窗指定 `include_completed=true&include_undated=false` 读取带日期的完整状态。

日历目录可能同时包含日程和待办，读取 `/api/v1/calendars` 需要同时授予 `host:calendar.read` 和 `host:tasks.read`。访问联系人派生的日程还需要 `host:contacts.read`。PAT 只写入本地可写日历，不能用来删除整本日历或通讯录。账号管理、签发凭据、实例管理和未明确开放的宿主接口仍需 Web 会话。请求宿主 REST 接口时请单独发送 Bearer 令牌，不要附带 Web 会话或 Widget Cookie。

## 权限登记与路由保护

SDK v2 通过 `[[routes]]` 声明查询入口。例如 [agenda 示例](../sdk/examples/agenda/meridian.toml) 登记了 `status`。用户启用并亲自授权后，为设备签发带 `agenda.status` 的 PAT，用该令牌向 `POST /api/v1/plugins/agenda/query/status` 提交 `{}`，即可查询自己的同步结果。宿主向查询入口提供只读的 `QueryContext`，回调可以读取该插件为当前用户保存的状态。请只把适合设备查询的字段放进响应，凭据使用秘密设置。

2.1.0 的 `device_sync = true` 登记 `sync.read`。相对插件前缀，GET 路径为 `sync/config`、`sync/snapshot`、`sync/live-status`、`sync/items`、`sync/stream`。POST `sync/items/snapshots` 仅接受已启用的自定义项。宿主核验日历归属和分区开关，`device(ctx: DeviceContext)` 生成短请求响应。提醒声明 `transport = "sse"` 时，GET `reminders/stream` 和 POST `reminders/{notification_id}/ack` 分别要求 `reminders.read` 和 `reminders.ack`。同一收件人对已发提醒的重复确认在进程内缓存有效时返回 204。停用插件或撤销授权后，流在下一条消息或心跳时终止。

旧版插件在 `register(ctx)` 中登记权限，并在每条 FastAPI 路由上声明所需权限：

```python
from fastapi import APIRouter, Depends

from meridian.api.deps import require_plugin_scope
from meridian.plugins.context import PluginContext


def register(ctx: PluginContext) -> None:
    ctx.register_api_permission(
        key="schedule.read",
        title="读取日程",
        description="读取插件生成的日程快照。",
    )
    router = APIRouter()

    @router.get("/snapshot", dependencies=[Depends(require_plugin_scope("schedule.read"))])
    async def snapshot() -> dict[str, str]:
        return {"status": "ready"}

    ctx.register_router(router)
```

完整 scope 由宿主生成，例如 `classisland.schedule.read`。宿主启动装配时校验路由是否
声明至少一个已登记 scope；缺少或引用未知 scope 会让插件装配失败，避免开放无保护路由。
客户端 Token 可以只授予所需插件及操作权限。

## 用户与 SDK 数据

SDK v2 的 `sync(ctx)` 使用宿主绑定的单用户上下文，用户在个人设置中授权并选择日历。事件和待办读取权限及实例字段见 [SDK v2 数据契约](plugin-sdk-v2.md#事务和数据)。

旧版插件的路由通过 `ApiPluginPrincipal` 获得 Token 绑定的 `user_id`、`token_id`、`scopes`、
`default_tzid` 和语言偏好。查询插件数据时仍需走宿主 SDK，并传入当前用户 ID；集合归属
会由宿主确认。长连接可每次心跳调用 `principal.is_active()`，让 Token 吊销、过期和用户停用
在连接期间生效；该方法用独立短 session 检查，不会占住原请求的数据库连接。

`PluginEvents.list_occurrence_views(...)` 和 `PluginTasks.list_occurrences(...)` 返回
`PluginOccurrenceView`，字段包含展开后的起止时间、待办截止时间、状态、优先级、完成百分比
和覆盖状态。时间使用与 Widget occurrence 响应一致的 ISO 表示。视图应用覆盖层并且不含
`raw_data`；`overlay_hidden` 仍会明确标记被隐藏实例，插件对外快照应省略该实例。
时间窗口目前按原始 occurrence 索引筛选，之后才应用覆盖层；若 patch 改变 DTSTART / DUE，窗口外移入的实例不会补查，窗口内移出的实例仍可能返回。完整按覆盖后时间重算窗口需另行扩展宿主重复规则查询。

## 插件信任边界

旧版插件由 Meridian 通过 `importlib` 加载，可直接访问宿主进程内的 Python 对象。SDK v2 为每个插件使用独立虚拟环境，每次调用启动一个子进程，宿主保留数据库会话并复验权限。PAT 的 scope 限定设备可调用的接口。两种运行方式都沿用服务的操作系统权限，管理员应在安装或升级前审查来源和依赖。详见[插件权限与运行边界](plugin-permissions-and-rpc.md)。

ClassIsland 示例路由为 `/api/v1/plugins/classisland/sync/snapshot`，使用 `sync.read`
读取自身协议快照；其 SSE 提醒流和 ACK 分别使用 `reminders.read` 与 `reminders.ack`。

## 升级影响

原有 `mra_` 插件令牌可继续使用，保留原插件权限和期限，不会自动获得任何宿主权限。原凭据管理 API 路径仍使用 `plugin-api-tokens`，管理操作需要 Web 登录会话。DAV、MCP 和 Widget 各自使用独立凭据。

## 旧版插件的个人同步回调

在插件入口声明 `PLUGIN_API_VERSION = 1`。现有插件未声明版本时仍按 v1 加载。新插件若需要用户先授权，在注册时调用 `ctx.set_user_enabled_default(False)`。现有插件默认沿用实例启用状态，用户可在插件页单独关闭。更改默认值会影响从未保存过个人开关的用户。

下面的回调只演示如何记录用户自己的同步游标。替换为真实数据源时，请先阅读[快照对账](plugin-snapshot.md)。

```python
from meridian.plugins.operations import PluginUserOperations
from meridian.plugins.public import PluginContext

PLUGIN_API_VERSION = 1


async def sync(session, user, runtime):
    storage = PluginUserOperations(user).storage
    cursor = await storage.get(session, "cursor", 0)
    await storage.set(session, "cursor", cursor + 1)
    return {"runs": 1}


def register(ctx: PluginContext):
    ctx.set_user_enabled_default(False)
    ctx.register_user_sync(sync)
```

宿主在插件页提供「立即同步」，通过当前登录会话调用 `POST /api/v1/plugins/{plugin_id}/sync`。个人开关使用 `PATCH /api/v1/plugins/{plugin_id}/enabled`。这两个入口由宿主管理，插件自定义路由请避开它们。同步返回的 `run_state.error_code` 非空表示执行失败。同一插件与用户已有同步在运行时返回 HTTP 409。

定时任务用 `JobContext.session()` 打开短事务，通过 `host.list_enabled_user_ids(session, before_id=...)` 按 ID 降序分页，下一页传上页末尾 ID。每位用户各用一个事务，调用 `PluginUserOperations(host.for_user(user_id)).run_sync(session, runtime, sync)` 复用同一回调、并发锁与运行摘要。插件还应检查该用户是否已经配置数据源。

回调不要提交传入的会话。默认情况下回调失败会回滚本次业务写入。若多个数据源需要各自提交，可在回调中用 `async with plugin_session(session) as stage:` 打开独立事务（从 `meridian.plugins.operations` 导入）。已提交阶段不会随之后的失败回滚，避免在外层和独立事务中写同一行。

实例状态使用 `PluginInstanceStorage(plugin_id)`，用户状态使用上例的 `storage`。每个值最多 64 KiB，按明文 JSON 保存。密码、令牌等凭据请使用秘密设置。安装第三方插件前请了解[同进程权限边界](plugin-permissions-and-rpc.md)。
