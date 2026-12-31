# 开发第一个目录插件

简体中文 · [English](en/plugins.md) · [开发索引](../README.md)

## 在本地运行测试

按[开发环境说明](../07-development-setup.md)准备 Python 和 uv，在仓库根目录运行 [SDK 离线示例](../../sdk/README.md#离线体验)。选择 [agenda](../../sdk/examples/agenda/plugin.py)，打开同目录的 [meridian.toml](../../sdk/examples/agenda/meridian.toml)，对照清单读一次 `sync`。

1. 清单声明用户作用域和 `tasks.write`。用户在设置中填标题、授权并选定可写日历。
2. `sync(ctx)` 从 `ctx.settings["title"]` 取标题，调用 `ctx.import_task("demo-1", ...)`。修改标题后仍使用原来源编号，这样第二次同步可以找到同一条待办。
3. 在 `status` 里读回最近导入的编号。把业务错误抛给宿主，确保本轮失败时能回滚。对外写入还要另存操作号和回执。

## 在测试实例导入待办

部署到隔离测试实例时，把审核过的插件放在 `MERIDIAN_PLUGINS_DIR/agenda/`。在最终路径按[安装说明](../plugin-sdk-v2.md#安装与兼容性)准备插件专属虚拟环境。重启服务后查看管理端加载状态。用合成账号授权，手动同步两次，检查同一日历里只有一条示例待办。子进程可以访问运行账号能读的文件和网络，只部署审核过的代码。

## 选择扩展入口

[项目页](../plugin-sdk-v2.md#声明式项目页-v1)由宿主渲染。参考[总览](../../sdk/examples/project_digest/meridian.toml)、[看板](../../sdk/examples/project_board/meridian.toml)和[时间线](../../sdk/examples/project_timeline/meridian.toml)。分别申请查看明细、切换状态和编辑里程碑的权限。

接入设备时，客户端持有专用 PAT。按[身份自查](../plugin-sdk-v2.md#设备-pat-身份自查)核对来源，再读[待办](../plugin-sdk-v2.md#设备待办交换-v1)、[目录](../plugin-sdk-v2.md#待办项目与标签交换-v1)和[计时](../plugin-sdk-v2.md#设备联动计时)。离线队列、外部协议和外部账号确认由客户端处理。写前按字符串编号[复核项目或标签](../../sdk/examples/task_catalog/README.md)，保留原绑定和版本供确认。
