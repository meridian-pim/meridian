# Meridian SDK v2

这是供可信目录插件使用的 Python 3.13+ 开发包，当前为未发布的本地候选版。无第三方运行依赖。安装后 IDE 使用插件自己的虚拟环境，标准 Python 源码、类型注解、docstring 和 `py.typed` 都在 wheel 中。

## 离线体验

在 Meridian 仓库根目录执行。需要已就绪的项目开发环境、uv 和本机已缓存的构建后端。示例只在给定的全新目录中创建环境，不启动宿主或访问外部服务。

```sh
uv build --offline --wheel sdk --out-dir tmp/sdk-dist
mkdir -p tmp/sdk-example
cp -R sdk/examples/agenda tmp/sdk-example/agenda
uv venv --offline --python .venv/bin/python tmp/sdk-example/agenda/.venv
uv pip install --offline --no-deps --python tmp/sdk-example/agenda/.venv/bin/python tmp/sdk-dist/meridian_sdk-2.1.0-py3-none-any.whl
tmp/sdk-example/agenda/.venv/bin/python -m unittest discover -s tmp/sdk-example/agenda
.venv/bin/mypy --strict --python-executable tmp/sdk-example/agenda/.venv/bin/python tmp/sdk-example/agenda/plugin.py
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

完整示例见 [agenda](examples/agenda)，宿主契约和限制见 [SDK v2 说明](../docs/plugin-sdk-v2.md)。

## 2.1.0 新入口

新插件声明 `sdk = ">=2.1.0,<3.0.0"`。只提供提醒或设备读取的插件应设 `sync = false`，避免登记手动同步。宿主根据清单注册能力，仍须用户启用并授权。

- `[reminder]` 指定 `name`、`title`、`description`。默认调用 `send_reminder(ctx: UserContext, message: Reminder)`，仅提供本人的设置和提醒，失败抛出异常交由 outbox 处理。可选 `priorities = true` 登记每种提醒的整型优先级。秘密设置可以用 `bound_to = ["server_url"]` 绑定默认值为空的个人字符串字段，地址变更同时重填秘密。
- `[[snapshots]]` 声明 `stream`、`prefix` 和 `kind`（`events` 或 `tasks`），申请对应写入和删除权限。声明布尔设置 `writable_calendars`、可写日历设置 `calendar_<stream>` 与名称设置 `calendar_<stream>_name`。先验证数据完整性和 UID 唯一性，再用 `ctx.apply_snapshot(stream, source, rows)` 独立提交一路。来源以稳定账号摘要开头，用冒号分隔后续范围，行是 UID 到 `EventFields` 或 `TaskFields` 的映射。返回冲突数。具体保护见[迁移说明](../docs/plugin-sdk-v2.md)。
- `device_sync = true` 使用固定的[设备读取协议](../docs/14-plugin-api.md)。`device(ctx: DeviceContext)` 按操作返回 JSON 对象。宿主过滤数据并维护 SSE 连接。提醒 `transport = "sse"` 由宿主直接投递并等待 ACK，不执行自定义发送回调。
