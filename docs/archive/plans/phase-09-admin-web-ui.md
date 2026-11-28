# Phase 9 · 管理 Web UI

## 目标

`/admin` 提供运维视角：系统状态、用户与凭证、DAV 集合、外部同步、
全局历史、后台任务、配置注册表、以及开发期的 DAV 调试。

第一版只有一个使用者。`/app` 与 `/admin` 分开只是为了日常使用和运维不搅在一起，
不是多租户权限模型。配置注册表是全局一份；不要在本阶段把某些项做成「该用户的偏好」。
数据模型里已有 `user_id` / `is_admin`，够用；不必为多用户再拆一层。

即使只有一个用户，也保留 `/admin` 的完整结构 —— [产品定义](../../00-product.md) 第二十五节。

## 前置

Phase 6（外部同步）与 Phase 8（前端基础设施）完成。

## 任务

### 9.1 System

- [ ] 应用版本、构建时间、Git commit
- [ ] 数据库连接状态、PostgreSQL 版本、连接池使用情况
- [ ] Alembic 当前 revision 与是否有未应用迁移
- [ ] 数据统计：各类资源数量、tombstone 数量、历史版本总量、数据库占用
- [ ] 后台任务状态：读 `job_runs`（上次执行、耗时、成功/失败），不要反射
      APScheduler 内存态；下次 cron 从描述符 + 注册表 hour/minute 计算
- [ ] `pending_restart` 横幅：读 `GET /ready` 的 `pending_restart`（与指纹不一致的键）；
      没有则为空，不横幅
- [ ] 重启按钮：入队 `system.restart`（Phase 9 HTTP；机制见 [10-jobs.md](../../10-jobs.md)）
- [ ] 配置注册表：列出全部 key / 当前值 / 默认值 / on_change；
      编辑后询问是否立即 `apply`（见 [`docs/09-settings.md`](../../09-settings.md)）

### 9.2 Users 与凭证

- [ ] 用户列表、创建、编辑（显示名、邮箱、时区、周起始日、管理员标记）、停用
- [ ] 重置密码
- [ ] DAV 应用密码管理：
      - [ ] 列表（标签、创建时间、最后使用时间、最后使用的 User-Agent）
      - [ ] 签发新密码（明文只显示一次）
      - [ ] 吊销
- [ ] MCP token 管理（同上）
- [ ] 登录失败与限流记录

### 9.3 DAV

- [ ] Calendar Collections 与 Address Books 列表：
      名称、slug、类型、`source_type`、资源数、`sync_seq`、创建时间
- [ ] 每个集合展示完整 DAV URL（Full 与 Compat 两个）并可复制
- [x] 集合的创建、改名改色、软删除、恢复
- [ ] 客户端访问情况：按 User-Agent 聚合的请求量、最后访问时间、
      匹配到的 Client Profile
- [x] 单个资源查看器：`raw_ical` / `raw_vcard` 原文 + ETag + 版本数
- [ ] 手动触发 `reindex`：入队 `system.reindex`（全量或单集合），不要在 HTTP
      请求里同步跑完。同步 CLI `meridian reindex` 仍保留给运维。

### 9.4 External Sync

- [ ] 同步源列表：名称、类型、上次同步、上次成功、连续失败次数、状态
- [ ] 添加同步源：URL + 凭证，保存前先做连接测试
- [ ] 编辑同步周期、启用/停用
- [ ] 远端集合列表，单个集合可独立开关
- [ ] 手动触发同步，展示进度与结果
- [ ] 错误详情（含最后一次的错误信息与时间）
- [x] 同步历史记录（每次同步的新增/更新/删除计数）

### 9.5 History 与 Audit

- [ ] 全局修改记录：时间、资源、类型、来源（dav / compat / rest / mcp / sync / job）、
      操作者、client_info
- [ ] 按来源、类型、时间范围、操作者筛选
- [ ] 删除记录单独视图（等价于全局回收站）
- [ ] 从这里直接恢复任意资源的任意版本
- [ ] `audit_log` 浏览（登录、鉴权失败、凭证签发吊销等安全事件）

### 9.6 Debug（可关闭）

- [ ] DAV Request Log：方法、路径、`Depth`、状态码、耗时、User-Agent
- [ ] 单条请求详情：完整请求 XML 与响应 XML，格式化展示
- [ ] REPORT 请求的解析结果（服务器理解成了什么条件）
- [ ] ETag 与 sync-token 当前值
- [ ] raw ICS / raw vCard 查看
- [ ] 一键把某条请求导出为 `tests/fixtures/dav_requests/` 的样本文件
- [ ] `DAV_DEBUG_LOG=false` 时整个 Debug 区域不可访问；
      默认关闭，并在 UI 上警示"会记录日程与联系人全文"

### 9.7 后端支撑

- [x] `dav_request_log` 表 + 记录中间件（仅在开关打开时写）
- [x] 日志表的大小上限与自动清理
- [ ] `api/v1/admin/*` 端点，全部要求 `is_admin`
- [ ] 管理操作全部写 `audit_log`

## 交付物

```text
frontend/src/views/admin/**
src/meridian/api/v1/admin.py
src/meridian/db/models/dav_request_log.py + 迁移
```

## 验收标准

1. 能在 `/admin` 完成：创建用户、签发 DAV 应用密码、看到 DAV URL 并用它在
   iPhone 上成功添加账户 —— 全程不碰命令行。
2. 能添加一个外部同步源并看到首次同步结果。
3. 能在全局历史里找到"iPad 在某时刻改了某个事件"并恢复到上一版本。
4. Debug 关闭时无法访问任何请求内容；打开时能看到完整 XML。
5. 后台任务状态反映 `job_queue` / `job_runs`。`pending_restart` 横幅来自 `GET /ready`。
6. 非管理员用户访问 `/admin` 与 `/api/v1/admin/*` 被拒绝。

## 不做

多租户管理、细粒度 ACL、把注册表拆成「每用户一份」、
图表化监控（Prometheus 指标可作为后续增强）、在线执行 SQL。
