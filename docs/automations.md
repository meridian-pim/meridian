# 自动化 API（已实现，待移除）

> **生命周期状态：待移除。** 当前 REST API、用户侧 Web UI、webhook 和 worker 仍可运行。本项目已决定不把自动化脚本作为长期扩展机制；未来扩展优先走 Plugin SDK、REST API 和 MCP。移除代码和数据表属于后续代码阶段，本次仅更新文档。脚本目前在宿主进程内执行，与服务进程拥有相同操作系统权限，没有安全沙箱。

自动化提供 REST API 和基础用户侧 Web UI。首版按单用户部署设计；规则仍绑定创建它的账户，资源触发只查询该账户规则。
实现复用 PostgreSQL `job_queue` / `job_runs`，不需要 Redis、Celery 或独立 worker。

## 安全边界

脚本必须定义 `async def run(event, api)`，由应用 worker 进程执行。脚本与 Meridian 服务进程具有相同操作系统权限；此版本**没有沙盒隔离**，不要运行不可信脚本。解释器只显式提供常用基础类型/函数，没有注入数据库 session、ORM、文件、shell 或网络客户端；Python 同进程执行仍不能作为安全边界。脚本只应使用 `api.event`、`api.log()`、`await api.create_task(calendar_id, fields)` 和 `await api.create_event(calendar_id, fields)`。写入通过现有领域服务完成，并标记为 job 来源，避免自动化写入再次触发 on-change。

自动化执行点暂时使用 `# nosemgrep: bandit.B102` 隐藏 GitLab SAST 的预期告警。这只是扫描器抑制，不会限制脚本权限或提供沙盒。

在执行隔离或可信操作者边界落实前，只运行可信脚本，不要向不可信或多用户环境开放脚本管理 API。其他已确认的误报也只在对应代码行按规则 ID 抑制，没有全局关闭这些规则。

脚本应保持异步且在循环中主动 `await`。worker 对 handler 设置 30 秒超时并复用 job 重试/错误记录；取消是协作式的，不能强行终止阻塞事件循环或 CPU 密集脚本，所以不要执行长时间或无界工作。脚本应避免输出个人数据、凭据或长文本；`api.log()` 每条截断为 1000 字符。

## 规则 API

管理规则的端点使用普通 Meridian 登录和 CSRF：

- `GET /api/v1/automations`、`POST /api/v1/automations`
- `GET /api/v1/automations/{id}`、`PUT /api/v1/automations/{id}`、`DELETE /api/v1/automations/{id}`
- `POST /api/v1/automations/{id}/run`：异步手动触发，返回 202
- `GET /api/v1/automations/runs?rule_id={id}&limit=100`：查询最近队列状态、尝试次数、错误与 job_runs 状态
- `POST /api/v1/automations/webhooks/{id}`：Bearer 凭据认证的 webhook，JSON 请求体上限 64 KiB，返回 202

规则创建字段：`name`、`enabled`、`trigger_type`、`trigger_config`、`match`、`script`。`PUT` 原子替换配置并增加版本。删除或停用不撤销已开始的工作；执行前已停用或删除的规则会被跳过。webhook 密钥在创建响应中只返回一次，数据库只保存 SHA-256 摘要。Webhook 使用 IP 限流；请求正文、密钥不会写入普通日志。

### 触发格式

- `manual`：通过 `/{id}/run`。
- `webhook`：`trigger_config` 留空；请求头 `Authorization: Bearer <webhook_secret>`。
- `on_change`：统一资源写管线提交 VEVENT/VTODO 时，在同一个 PostgreSQL 事务中匹配并写入 jobs 队列。可选 `trigger_config.components`，仅允许 `VEVENT` / `VTODO`，默认两者。提交或入队失败都会回滚该事务。job 来源的写入不会再次触发。
- `interval`：`trigger_config: {"seconds": 300}`，范围 60–31536000 秒。
- `cron`：五字段 cron 表达式与 IANA 时区，例如 `{"expression":"0 9 * * 1-5","timezone":"Asia/Shanghai"}`。统一调度器每分钟扫描到期规则；停机期间错过的间隔不会逐次补跑，重启后按下一次计划继续。夏令时细节遵循 APScheduler CronTrigger 的时区规则。

`match` 是 JSON 字段比较，不接受 SQL 或表达式。字符串值按不区分大小写的子串匹配，其他类型要求相等。on-change 事件当前提供 `user_id`、`resource_id`、`component`、`etag`、`change_type`。例如 `{"component":"VEVENT","change_type":"create"}`。

## 脚本示例

```python
async def run(event, api):
    api.log(f"resource {event.get('resource_id')} changed")
    if event.get("component") == "VTODO" and event.get("change_type") == "create":
        await api.create_task(
            1,
            {"summary": "Follow up", "due": "2026-12-01"},
        )
```

`create_task` / `create_event` 接受现有结构化字段；日期用 ISO 8601 日期或日期时间字符串，写入仍受当前账户集合权限和领域校验约束。Webhook body 会作为 `event` 传入。

## 幂等、失败与排查

资源触发的去重键包含规则、资源和 etag；webhook 去重键包含规则版本及规范化 JSON 的 SHA-256；定时键包含规则和计划时刻。既有 jobs worker 记录每次执行、错误和重试，最多 3 次并按现有 30/120/600 秒退避。查看 `GET /api/v1/automations/runs?rule_id=...` 的 `state`、`status`、`attempt` 和 `error`；重复的活动任务由 PostgreSQL 部分唯一索引去重。

用户侧“更多 → 自动化”页面支持规则的创建、编辑、启停、删除、手动运行和最近执行记录；首次进入会要求确认风险，用户侧、管理侧和 Widget 外壳顶部持续显示安全提醒。Webhook 密钥只在创建响应中显示一次。

首版不支持联系人触发、多用户权限隔离、任意网络 API 或沙盒。
