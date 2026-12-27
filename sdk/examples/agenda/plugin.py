"""无网络示例，宿主负责个人授权、定时执行和原子提交。"""

from meridian_sdk import QueryContext, UserContext


def sync(ctx: UserContext) -> dict[str, int]:
    """演示稳定外部标识与扩展数据关联。"""
    task = ctx.import_task("demo-1", str(ctx.settings["title"]))
    ctx.set("last_task", task)
    return {"processed": 1}


def status(ctx: QueryContext, payload: dict[str, object]) -> dict[str, object]:
    """使用单独的设备令牌权限读取插件自己的状态。"""
    return {"task": ctx.get("last_task")}
