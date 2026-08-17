# Phase 2 · CalDAV 完整同步能力

**里程碑 M1 —— 日历可用。** 本阶段结束后即把日常日历从旧的 PHP 方案迁过来自用。

## 目标

增量同步、重复事件、时区、提醒、历史回滚、回收站全部可用；
Full DAV 与 Compat DAV 双视图框架落地。达到"可以信任它保管我的日程"的程度。

## 前置

Phase 1 全部完成。

## 任务

### 2.1 sync-collection

- [x] `sync-token` 编解码（URI 形式），非法 / 过期 token → `403 valid-sync-token`
- [x] `sync-collection` REPORT：
      - [x] `sync-level 1`
      - [x] 初始同步（空 token）返回全量 + 当前 token
      - [x] 增量返回 `seq > token` 的变更
      - [x] 同一 href 多次变更只返回最终状态（`DISTINCT ON (href) ORDER BY href, seq DESC`）
      - [x] delete 变更返回 `404` status（tombstone）
      - [x] `limit` 支持：部分结果 + `number-of-matches-within-limits`
- [x] `getctag` 返回 `sync_seq`，供不支持 sync-collection 的客户端轮询
- [x] 测试：
      - [x] 增量序列正确性（create → update → delete 同一 href）
      - [x] 离线客户端重新上线能收到删除通知
      - [x] 幂等 PUT 不推高 token
      - [x] 超期 token 得到 `valid-sync-token` 并能全量恢复

### 2.2 calendar-query 完整实现

- [x] 嵌套 `comp-filter`（VCALENDAR → VEVENT → VALARM）
- [x] `prop-filter` + `text-match`（含 `negate-condition`、`collation`）
- [x] `param-filter`
- [x] `is-not-defined`
- [x] `time-range` 对重复事件正确匹配（用 `calendar_occurrences` 的
      `instance_range && tstzrange(...)`；窗口外回落实时展开）
- [x] `time-range` 对 VTODO 的特殊语义（`DUE` / `DTSTART` / `COMPLETED` 组合）
- [x] `calendar-data` 的 `expand`：把重复事件展开成多个实例返回
- [x] `calendar-data` 的 `comp` / `prop` 部分检索（客户端只要部分属性）
- [x] `limit-recurrence-set` / `limit-freebusy-set`
- [x] 测试：按 RFC 4791 §7.8 的示例逐条构造用例

### 2.3 重复事件端到端

- [x] `PUT` 含 `RRULE` 的事件 → occurrence 正确展开进窗口
- [x] 客户端"只改这一次"（新增带 `RECURRENCE-ID` 的 override）→
      资源不拆分，occurrence 标 `is_exception`
- [x] 客户端"只删这一次"（新增 `EXDATE`）→ 对应 occurrence 消失
- [x] `STATUS:CANCELLED` 的 override → `is_cancelled`，REPORT 中正确表现
- [x] override 被移到窗口外时，master 在原时刻的实例被移除
- [x] occurrence 窗口滚动 job（`jobs/tasks/occurrence_window.py`）
- [x] 无限重复事件（无 `UNTIL`/`COUNT`）查询正确
- [x] 展开数量上限触发时返回明确错误而不是打爆数据库

### 2.4 时区与全天事件

- [x] `VTIMEZONE` 原样保留；输出时按 Client Profile 决定是否内联
- [x] 集合级 `calendar-timezone` 属性可读写（`PROPPATCH`）
- [x] 非 IANA `TZID`（Outlook 风格）回退解析内嵌 `VTIMEZONE`
- [x] 全天事件排他 `DTEND` 往返字节等价
- [x] 跨 DST 的重复事件展开正确（本地时区递推）
- [x] floating 时间在 `time-range` 查询中按用户默认时区解释
- [x] 测试矩阵：4 种 `time_type` × {单次, 重复} × {跨 DST, 不跨}

### 2.5 VALARM

- [x] `VALARM` 组件完整保留（`TRIGGER` 相对/绝对、`ACTION`、`REPEAT`、`DURATION`、
      `X-APPLE-*` 扩展）
- [x] `has_alarms` 投影
- [x] `calendar-query` 的 `comp-filter VALARM` + `time-range` 支持
- [x] 测试：Apple 与 KOrganizer 产出的 VALARM 样本往返等价

### 2.6 历史、软删除、恢复的 DAV 侧表现

- [x] tombstone 不出现在 `PROPFIND Depth: 1` 与 `calendar-query` 结果里
- [x] tombstone 出现在 `sync-collection` 的 `404` 项里
- [x] 同 href 重建资源复用原行，历史版本链连续
- [x] `jobs/tasks/cleanup.py`：超期 tombstone 与 `collection_changes` 清理，
      清理时抬高 `min_valid_seq`
- [x] 测试：清理后旧 token 得到 `valid-sync-token`

### 2.7 Full DAV 与 Compat DAV 框架

- [x] `/compat/` 路由挂载，与 `/dav/` 共用同一套 handler，仅注入不同的 View 策略
- [x] `dav/compat/projection.py`：输出投影（只暴露保守字段集）
- [x] `dav/compat/merge.py`：`PUT` 走 `formats/ical/merge.py` 的字段级合并
- [x] `dav/compat/profiles.py`：按 `User-Agent` 匹配
      `apple` / `korganizer` / `android_generic` / `legacy` / `default`
- [x] Profile 只影响输出投影与请求容错，**不影响存储内容**（用测试断言）
- [x] 测试：
      - [x] 经 Compat 视图 `PUT` 后，`CATEGORIES` 与 `X-*` 未丢失
      - [x] Compat 视图 `PUT` 反复往返（模拟客户端多次同步）不逐步蚕食数据
      - [x] Full 视图 `PUT` 缺字段就是真删除

### 2.8 自用准备

- [x] PostgreSQL 定时备份跑起来（`pg_dump` + 保留策略）
- [x] 旧系统数据导出 `.ics`，用 `scripts/` 里的临时导入脚本灌入（Import API 在 Phase 5）
- [ ] 观察一周：日志无异常、客户端无反复全量同步、无数据丢失

## 交付物

```text
src/meridian/dav/caldav/report.py（完整）
src/meridian/dav/compat/**
src/meridian/jobs/scheduler.py / tasks/occurrence_window.py / tasks/cleanup.py
tests/dav/**（大幅扩充）
scripts/backup.sh
```

## 验收标准

[产品定义](../00-product.md) 第四十节「CalDAV」全部满足：

1. iPhone / iPad / macOS 可以正常添加账户。
2. Calendar 正常增删改查；VTODO 可以同步。
3. VALARM 正常；重复事件正常；全天事件正常；时区正常。
4. sync-token 增量同步正常 —— 客户端进入稳态后，无变更时的同步请求
   只返回空的变更集，不再拉全量。
5. ETag 并发控制正常 —— 多客户端同时修改，冲突方收到 `412`。
6. 每条数据均有历史版本；删除可恢复。
7. Compat 视图往返 20 次后，`CATEGORIES` 与 `X-*` 属性零丢失。
8. 迁入真实数据后连续自用一周无事故。

## 不做

CardDAV、Important Dates、REST、Web UI、外部同步、CalDAV Scheduling
（`free-busy-query` 可选实现，`inbox`/`outbox` 返回空集合即可）。
