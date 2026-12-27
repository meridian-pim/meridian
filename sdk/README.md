# Meridian SDK v2

这是供可信目录插件使用的 Python 3.13+ 开发包，当前为未发布的本地候选版。无第三方运行依赖。安装后 IDE 使用插件自己的虚拟环境，标准 Python 源码、类型注解、docstring 和 `py.typed` 都在 wheel 中。

## 离线体验

在 Meridian 仓库根目录执行。需要已就绪的项目开发环境、uv 和本机已缓存的构建后端。示例只在给定的全新目录中创建环境，不启动宿主或访问外部服务。

```sh
uv build --offline --wheel sdk --out-dir tmp/sdk-dist
mkdir -p tmp/sdk-example
cp -R sdk/examples/agenda tmp/sdk-example/agenda
uv venv --offline --python .venv/bin/python tmp/sdk-example/agenda/.venv
uv pip install --offline --no-deps --python tmp/sdk-example/agenda/.venv/bin/python tmp/sdk-dist/meridian_sdk-2.0.0-py3-none-any.whl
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
