# Phase 6 · 外部 CalDAV 单向同步

## 目标

把学校日历、其他 CalDAV 服务中的日程自动聚合进本系统，作为只读日历，
在 Web UI 与所有客户端中叠加显示。第一阶段只做 `External → Local` 单向。

## 前置

Phase 2 完成。可与 Phase 3/4/5 并行。

## 任务

### 6.1 最小 CalDAV 客户端

- [x] `sync/client.py`：基于 httpx 的 DAV 客户端
      （`OPTIONS` / `PROPFIND` / `REPORT` / `GET`），支持 Basic 与 Digest 认证
- [x] 超时、重试（指数退避）、`User-Agent` 标识
- [x] 响应 XML 解析复用 `dav/webdav/xml.py` 的命名空间处理
- [x] `sync/discovery.py`：`/.well-known/caldav` → principal →
      `calendar-home-set` → 枚举 collection（含 `displayname`、
      `supported-calendar-component-set`、`getctag`、`sync-token` 能力探测）
- [x] 对不规范的远端（缺 `.well-known`、直接给 collection URL）做容错

### 6.2 凭证管理

- [x] `sync/credentials.py`：用 `APP_SECRET` 派生密钥（HKDF）+ AES-GCM 加密存储
- [x] 密钥轮换路径明确（重新加密而非明文落盘）
- [x] 凭证永不出现在日志、API 响应、错误信息里
- [x] `external_sources` 的 API 响应只返回 `username`，不返回密码字段

### 6.3 同步引擎

- [x] `sync/engine.py` 主流程：

```text
1. 加载 external_source（enabled 且到期）
2. 发现远端 collections，与 external_collections 对账
3. 为新的远端 collection 创建本地 collection
   （source_type = 'external'，slug = external-{source}-{n}）
4. 逐 collection 同步：
   a. 远端支持 sync-collection → 用 remote_sync_token 增量
   b. 否则 → PROPFIND Depth:1 取全部 href + getetag，与本地 external_etag 比对
   c. 变化的资源用 calendar-multiget 批量 GET（分批，避免超大请求）
   d. 逐条走 ResourceService.put(source='sync')
   e. 远端已消失的 href → ResourceService.delete(source='sync')
5. 更新 remote_sync_token / remote_ctag / last_sync_at / last_success_at
```

- [x] 首次全量同步与后续增量走同一段代码（token 为空即全量）
- [x] 远端返回 `valid-sync-token` 错误 → 自动降级为全量
- [x] 单次同步的资源数与总字节数上限，超限则分批跨轮次完成
- [x] 失败处理：记录 `last_error` + `consecutive_failures`；
      连续失败按退避延长 `sync_interval`；达到阈值后停用并告警（日志 + 管理页）
- [x] 整个同步过程不阻塞事件循环中的 HTTP 请求（分批提交，不开长事务）

### 6.4 只读约束

- [x] `source_type = 'external'` 的 collection 与 resource 在
      DAV / Compat / REST / MCP / Web UI 全部只读
- [x] "复制到我的日历"：`POST /api/v1/events/{id}/copy?to={calendar_id}`
      → 生成**新的本地 UID**，与远端资源彻底解耦
- [x] 用户可以删除整个外部 collection（等于取消订阅），
      但不能删除其中单条资源

### 6.5 调度

平台已落地：cron tick 只入队，worker 用 `FOR UPDATE SKIP LOCKED` 领取，
`concurrency_key` 与 advisory lock 都在任务平台里（见 [10-jobs.md](../../10-jobs.md)、
[ADR 0006](../../adr/0006-jobs-platform.md)）。本阶段不要再写一套领取或互斥。

- [x] 为每个外部源入队一条任务，`concurrency_key` 按源区分（同一源不并发）；
      worker 执行 `jobs/tasks/external_sync.py`
- [x] 按 `sync_interval_seconds` 到期后入队，不要让 APScheduler 直接跑同步
- [x] 手动触发：`POST /api/v1/external-sources/{id}/sync` 入队；返回 queue / run id
      留给 Phase 9 管理 API。现在运维可走 `meridian jobs run`
- [x] 应用启动时不立即同步全部源，错开首次入队时间

### 6.6 管理接口

- [x] `external_sources` 的 CRUD API
- [x] `GET /api/v1/external-sources/{id}/collections`：远端集合列表 + 是否启用
- [x] 单个远端集合可单独开关（不必整源同步）
- [x] 连接测试端点：填完 URL 与凭证后先验证再保存

### 6.7 测试

- [x] 用 `respx` mock 远端 DAV 响应，覆盖：
      - [x] 支持 sync-collection 的远端（增量路径）
      - [x] 不支持 sync-collection 的远端（ETag fallback 路径）
      - [x] 远端返回 `valid-sync-token` → 降级全量
      - [x] 远端资源被删除 → 本地软删除
      - [x] 远端 401 / 500 / 超时 → 记录错误不破坏已有数据
      - [x] 远端返回畸形 iCalendar → 跳过该条并记录，不中断整源同步
- [x] 集成测试：本系统的 `/dav/` 作为"远端"自我同步（端到端闭环验证）
- [ ] 真实外部源（学校日历）联调

## 交付物

```text
src/meridian/sync/**
src/meridian/jobs/scheduler.py / tasks/external_sync.py
src/meridian/api/v1/external_sources.py
tests/integration/test_external_sync.py
```

## 验收标准

[产品定义](../../00-product.md) 第四十节「外部同步」全部满足：

1. 可以配置一个外部 CalDAV 源并成功完成首次全量同步。
2. 自动定时增量同步生效（远端支持 sync-token 时走增量，日志可见）。
3. 不支持 sync-token 的远端能通过 ETag 比对正确同步。
4. 外部日历在 iPhone 与 Web UI 中都能看到，且表现为只读。
5. Web UI 可以把外部日历与本地日历叠加显示。
6. 远端凭证在数据库中是加密的，且不出现在任何日志或 API 响应里。
7. 远端不可用时，本地已同步数据不受影响，错误在管理页可见。
8. "复制到我的日历"后得到一个可编辑的本地事件，UID 与远端不同。

代码可验证的 1、2、3、6、7、8 已完成。4（iPhone 只读）、5（Web UI 叠加）、
学校日历联调待人工（同 Phase 1.6 / 2.8 / 3.7 先例）。

## 不做

反向写入远端、Google Calendar API、iCal 订阅（`webcal://` 纯 ICS URL 可作为
后续增强，本阶段只做 CalDAV）、外部 CardDAV（结构相同，需要时再开）。

> 注：一次性把远端日历拷进**本地可写**集合见 `/api/v1/dav-import`（不经过
> external_sources / jobs），与本阶段持续只读镜像不同。
