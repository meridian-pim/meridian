# Meridian SDK v2

[中文入门](../docs/developers/plugins.md) · [English tutorial](../docs/developers/en/plugins.md)

这是供可信目录插件使用的 Python 3.13+ 开发包，当前为未发布的本地候选版。无第三方运行依赖。安装后 IDE 使用插件自己的虚拟环境，标准 Python 源码、类型注解、docstring 和 `py.typed` 都在 wheel 中。

支持具名计时写入的宿主可复用 `QueryContext` 解析设备意图。见[设备联动计时的授权、回执与冲突协议](../docs/plugin-sdk-v2.md#设备联动计时)。

## 离线体验

在 Meridian 仓库根目录执行。需要已就绪的项目开发环境、uv 和本机已缓存的构建后端。示例只在给定的全新目录中创建环境，不启动宿主或访问外部服务。

```sh
uv build --offline --wheel sdk --out-dir tmp/sdk-dist
mkdir -p tmp/sdk-example
for id in agenda reading; do
    dest="tmp/sdk-example/$id"
    test ! -e "$dest" || exit 1
    cp -R "sdk/examples/$id" "$dest" || exit 1
    uv venv --offline --python .venv/bin/python "$dest/.venv" || exit 1
    uv pip install --offline --no-deps --python "$dest/.venv/bin/python" tmp/sdk-dist/meridian_sdk-2.1.0-py3-none-any.whl || exit 1
    "$dest/.venv/bin/python" -m unittest discover -s "$dest" || exit 1
    MYPYPATH="$dest" .venv/bin/mypy --strict --python-executable "$dest/.venv/bin/python" "$dest/plugin.py" "$dest"/test_*.py || exit 1
done
```

`meridian_sdk.testing.user_context` 提供按公开签名限定的测试替身。测试明确指定需要的调用和返回值。真实权限、事务和故障恢复由宿主集成测试验证。

## 最小插件

目录名是插件标识，使用小写字母开头，后续可用小写字母、数字和下划线，最多 48 个字符。发布插件时打包 `meridian.toml`、`plugin.py`、业务模块和锁定的依赖清单，在目标运行环境重建每个插件的虚拟环境。不要分发虚拟环境或任何凭据。可从示例生成源码包。

```sh
tar -C sdk/examples -czf tmp/sdk-dist/agenda.tar.gz agenda/meridian.toml agenda/plugin.py
```

`meridian.toml` 选择公开能力。稳定版本使用三段数字，SDK 范围使用含下界、不含上界的格式。

```toml
name = "日程导入"
version = "1.0.0"
sdk = ">=2.0.0,<3.0.0"
scopes = ["user"]
permissions = ["tasks.write"]

[[settings]]
key = "title"
description = "待办标题"
default = "检查日程"
```

`plugin.py` 的同步入口只处理当前用户。宿主在用户授权并选择可写日历后绑定上下文，完成时提交。相同来源标识重复导入只返回已关联的编号。

```python
from meridian_sdk import UserContext


def sync(ctx: UserContext) -> dict[str, int]:
    task_id = ctx.import_task("demo-1", str(ctx.settings["title"]))
    ctx.set("last_task", task_id)
    return {"processed": 1}
```

## 可选声明

下列片段可以加在上面的清单末尾。连接默认属于当前用户。声明 `shared = true` 的连接由管理员配置，使用者需主动选用。自定义认证可独立使用秘密设置。只有已授权的可信业务入口收到所属配置，插件切勿把凭据写进私有 JSON、异常文本或返回值。

```toml
[[connections]]
name = "school"
description = "校务系统"
shared = false

[[settings]]
key = "access_token"
description = "自定义协议凭据"
secret = true

[[routes]]
name = "status"
description = "读取最近一次导入的待办编号"
```

声明连接后通过 `ctx.connections.get("school")` 判断是否启用，导入时指定 `connection="school"`。每个槽提供地址、账号和凭据。协议通信由可信插件执行，宿主不会自动请求连接地址。设备查询入口签名为 `status(ctx: QueryContext, payload: dict[str, object]) -> dict[str, object]`，只能用 `ctx.get` 读取当前用户的非秘密插件数据。

单条导入与设备查询见 [agenda](examples/agenda)，宿主契约和限制见 [SDK v2 说明](../docs/plugin-sdk-v2.md)。

## 从单条导入切换到完整清单

[reading](examples/reading) 用 2.1.0 的待办快照同步一份离线阅读清单。需要借助远端编号找回同一条待办时用 `import_task`。如果上游对整个范围负责，并且缺失意味着删除，再考虑快照。请用独立测试账号和空日历演练。

1. 在[清单](examples/reading/meridian.toml)中查找 `books`。它需要 `tasks.write` 和 `tasks.delete`，目标键按流名派生为 `calendar_books` 与 `calendar_books_name`。可写模式选本人日历，只读模式填写独立名称。示例留空时返回 `skipped`。
2. [同步入口](examples/reading/plugin.py)使用固定合成数据。替换数据源时先取完所有分页并检查总数、终止游标、编号与必填字段，再调用 `publish`。用稳定的来源账号摘要替换演示摘要，冒号后标识范围。UID 由声明前缀和稳定外部编号组成。标题可改，编号须保留。
3. 调用一次 `apply_snapshot` 就提交一路。返回值是冲突数，示例的 `processed` 是提交给宿主的条数。来源缺页、重复或异常为空时在提交前中止。已确认的空清单也可能删除上一次同范围内的自有资源，示例保守拒绝所有空集。冲突时保留用户改动，核对来源与归属后再同步。

[离线测试](examples/reading/test_reading.py)显式替换 `apply_snapshot` 并检查参数、返回计数和零提交路径。两个示例都叫 `plugin.py`，要在独立解释器内分别运行。离线测试后可把复制好的 `reading` 目录放在本地测试宿主的插件根目录下，在最终目录重新建立独立环境并安装同一 wheel。按[安装与授权步骤](../docs/plugin-sdk-v2.md#安装与兼容性)重启测试宿主，启用、授权、选日历并手动同步两次。预期只有一条“阅读第一章”。随后手工更改标题再同步，核对本地编辑保留且宿主返回冲突。排查清单、授权和同步报错时参见[宿主检查表](../docs/plugin-sdk-v2.md#开发时排查)。

## 2.1.0 新入口

新插件声明 `sdk = ">=2.1.0,<3.0.0"`。只提供提醒或设备读取的插件应设 `sync = false`，避免登记手动同步。宿主根据清单注册能力，仍须用户启用并授权。

- `[reminder]` 指定 `name`、`title`、`description`。默认调用 `send_reminder(ctx: UserContext, message: Reminder)`，仅提供本人的设置和提醒，失败抛出异常交由 outbox 处理。可选 `priorities = true` 登记每种提醒的整型优先级。秘密设置可以用 `bound_to = ["server_url"]` 绑定默认值为空的个人字符串字段，地址变更同时重填秘密。
- `[[snapshots]]` 声明 `stream`、`prefix` 和 `kind`（`events` 或 `tasks`），申请对应写入和删除权限。声明布尔设置 `writable_calendars`、可写日历设置 `calendar_<stream>` 与名称设置 `calendar_<stream>_name`。先验证数据完整性和 UID 唯一性，再用 `ctx.apply_snapshot(stream, source, rows)` 独立提交一路。来源以稳定账号摘要开头，用冒号分隔后续范围，行是 UID 到 `EventFields` 或 `TaskFields` 的映射。返回冲突数。具体保护见[迁移说明](../docs/plugin-sdk-v2.md)。
- `device_sync = true` 使用固定的[设备读取协议](../docs/14-plugin-api.md)。`device(ctx: DeviceContext)` 按操作返回 JSON 对象。宿主过滤数据并维护 SSE 连接。提醒 `transport = "sse"` 由宿主直接投递并等待 ACK，不执行自定义发送回调。

## 声明式业务页

[项目页 v1 示例](examples/project_digest/meridian.toml) 使用 SDK 2.1.0 的目录环境和支持页面协议 v1 的宿主。通过清单选择个人只读能力、统计口径和栏目，宿主完成授权、查询、渲染和原生跳转。见[页面契约与接续步骤](../docs/plugin-sdk-v2.md#声明式项目页-v1)。

[项目看板示例](examples/project_board/meridian.toml) 为同一页面协议添加可选的 `projects.board.read` 和 `projects.task_status.write`。先升级宿主，再由本人重新确认授权和写入日历。详见[项目看板扩展](../docs/plugin-sdk-v2.md#项目看板扩展)。

[项目排期示例](examples/project_timeline/meridian.toml) 在项目页 v1 中声明 `projects.timeline.read` 和可选的 `projects.milestones.write`，均须本人显式授权。接入顺序、日期语义及兼容性见[时间线契约](../docs/plugin-sdk-v2.md#项目时间线与里程碑扩展)。

[设备待办交换示例](examples/task_bridge/meridian.toml) 使用支持 `task_sync` 的宿主和 SDK 2.1.0。本人选择单个本地日历，分别授权待办读取和写入。设备通过 [v1 协议](../docs/plugin-sdk-v2.md#设备待办交换-v1) 自查、预览、确认关联、增量拉取和提交单项变更，无需计时权限。

[待办项目与标签示例](examples/task_catalog/meridian.toml) 在待办交换基础上声明 `task_catalog = true`。须使用支持[目录交换 v1](../docs/plugin-sdk-v2.md#待办项目与标签交换-v1) 的宿主。本人分别授权两类对象的读取、写入、单条关联，创建和改名需本人网页核准。SDK 运行环境仍为 2.1.0。

## 声明 MCP 工具

[日历示例](examples/calendar_tools/meridian.toml) 适用于支持此声明的宿主和 SDK 2.1.0。按上面的目录安装步骤加载示例。本人启用并授权后，在「密码与凭证」创建 MCP 令牌，同时勾选日历列表读取与插件读取。调用 `plugin_calendar_tools_calendars`，传入 `{"limit": 1}`，应只得到本人日历的编号和名称。

`[[mcp_tools]]` 仅用于个人作用域。宿主按 `calendar.list` 生成只读工具，参数固定为 `limit`，整数 1 至 100，默认 20。输出从 `id`、`name`、`color` 中选取。权限契约变化时递增 `authorization_version`。声明参与个人授权和令牌范围校验。写动作、额外参数、回调和 URL 均拒绝。插件代码无法通过此声明获取数据或密钥。

旧进程内注册仅供可信代码使用，插件作者须在行为或依赖变化时更新版本。宿主能在事务提交前阻止越权写入，插件自行提交的事务及外部副作用由插件负责。
