# 05 · 插件任务的时刻和间隔来自设置

状态：已完成

范围：**中**（调度器读插件 admin 设置 + PATCH 后 reschedule）。本批 2 条。

主要文件：`src/meridian/core/job_registry.py`、`src/meridian/jobs/scheduler.py`、`src/meridian/domain/jobs/schedule.py`、`src/meridian/domain/plugin_settings/service.py`、`src/meridian/domain/app_settings/actions.py`、`src/meridian/plugins/example/__init__.py`（仅若需要示范描述符，不要改 kitchen-sink 行为）。

不要顺手改：一等 `jobs.*` 键、`JobSettings` dataclass、[03](03-collection-setting.md)/[04](04-credential-settings.md) 已落地的类型与加密、插件 handler 业务。

## 怎么做

**先描述符指向设置键 + 调度器读值，再保存后重排。** 须串行。

1. （须串行）`JobDescriptor` 能指出 hour/minute 或 interval 对应哪几个插件 admin 设置键；`_cron_hour_minute` / `_interval_seconds` 对 `plugin.` 任务读这些设置，缺省回落 `default_cron` / `default_interval_seconds`。完成前不要改 PATCH。
2. （须串行，等第 1 步）插件 admin 设置保存后，若改到了调度相关键（`on_change=RESCHEDULE_JOBS`），走已有 `OnChange.RESCHEDULE_JOBS` 重排**本进程**调度器。
3. 子代理 `model`：**`kimi-k2.7-code`**。不要为插件再做一套 APScheduler。不要把插件键写进主 `REGISTRY`。

做完：测「改 interval/hour 设置后 scheduler 用新值」（可 mock 本进程 `_active`）；测「未声明键的插件 job 仍用 default_cron」。**不在本地跑测试。** 子代理不要 commit。

---

## 间隔或 hour/minute 来自该插件的设置

- **目标：** 写死在 `default_cron` / `default_interval_seconds` 里仍能跑；插件也可以登记 admin int 设置（hour 0–23、minute 0–59、或 interval 秒），调度器读**该插件当前 admin 值**，不必改代码再重启。
- **位置：** `jobs/scheduler.py` `_cron_hour_minute` / `_interval_seconds`：一旦 `plugin_id_from_job_name` 非空，今天只读 `descriptor.default_cron` / `default_interval_seconds`。`domain/jobs/schedule.py` 的 `next_run_at` 同样。`JobDescriptor` 现有 `settings_prefix`（一等 `jobs` 用）；插件通道键是 `plugin.<id>.<name>`，不要硬塞进 `RuntimeSettings.jobs`。`03-jobs-rest-mcp.md` 写过「开关和时刻走插件 admin 描述符」，实现没接上。
- **思路：** 给 `JobDescriptor` 三个可选字段：`schedule_hour_key` / `schedule_minute_key` / `schedule_interval_key`（插件 admin 设置的 **name**，不是带 `plugin.id` 前缀的存储键）。调度器按 `storage_key(plugin_id, name)` 读 `app_settings`，没有覆盖则用 default。cron 任务用 hour+minute；interval 任务用 interval 键。不要同时设 cron 与 interval。一等任务路径一行都不要改语义。

---

## 保存后重排本进程调度器

- **目标：** 改这些设置并保存后，本进程 APScheduler 用新时刻/间隔；不必重启。多 worker 时只作用于本进程（与现有 `RESCHEDULE_JOBS` 注释一致）。
- **位置：** 一等设置 PATCH 已有 `OnChange.RESCHEDULE_JOBS` → `app_settings/actions.py`。插件 `ENABLED_DESCRIPTOR.on_change` 是 `NONE`；插件 admin 描述符可以设 `on_change=RESCHEDULE_JOBS`。`PluginSettingsService.patch_admin` 今天不 dispatch `OnChange`。`reschedule_from_runtime` / `rebuild_from_bound_deps` 已在 `scheduler.py`。
- **思路：** `patch_admin` 成功后对涉及到的描述符 `on_change` 去重并走现有 `dispatch`（至少 `RESCHEDULE_JOBS`）。插件 hour/minute/interval 描述符登记时标 `RESCHEDULE_JOBS`。不要每次改无关设置都 rebuild 整个调度器。不要引入跨进程广播。
