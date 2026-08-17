# Phase 0 · 架构与数据模型

> [产品定义](../00-product.md) 要求："此阶段优先完成单元测试，不急于开发 UI。"

## 目标

搭出可运行的应用骨架与完整数据库 schema，把 iCalendar / vCard 解析层和统一写入管线
写完并测透。阶段结束时，**还没有任何 DAV 端点**，但通过 Python 调用领域服务
就能完成"创建日历 → 写入一个带 RRULE 的事件 → 查询展开实例 → 修改 → 看历史 →
删除 → 从回收站恢复"的完整闭环，且全程有单元与集成测试覆盖。

Phase 0 做扎实，Phase 1/2 就只是"把 XML 接上去"。反之，这里偷懒会在 Apple 兼容性
调试阶段以最痛苦的方式还回来。

## 前置

无。

## 任务

### 0.1 工程脚手架

- [x] `uv` 初始化项目，`src/` 布局，Python 3.13
- [x] 添加运行时与开发依赖，提交 `uv.lock`
- [x] `pyproject.toml` 配置 ruff / mypy(strict) / pytest / coverage
- [x] 建立完整目录骨架
- [x] `.gitignore` / `.env.example` / `Makefile` / `.pre-commit-config.yaml`
- [x] `Dockerfile`（多阶段）与 `docker-compose.yml` / `docker-compose.dev.yml`
- [x] CI（lint + types + unit + integration），PR 必须全绿

### 0.2 core 横切模块

- [x] `core/config.py`：`Settings`，覆盖 `.env.example` 全部变量；`APP_SECRET` 缺失时拒绝启动
- [x] `core/logging.py`：structlog，JSON 输出，注入 `request_id`
- [x] `core/errors.py`：领域异常体系
      （`NotFoundError` / `ConflictError` / `PreconditionFailedError` /
      `ReadOnlyCollectionError` / `InvalidPayloadError` / `QuotaExceededError`）
- [x] `core/clock.py`：可注入时钟，测试可冻结时间
- [x] `core/hashing.py`：`content_hash()` / `etag_for()`
- [x] `core/passwords.py`：argon2id 哈希与校验
- [x] `core/ids.py`：UID、href、collection slug 生成与校验

### 0.3 数据库层

- [x] `db/base.py`：`DeclarativeBase` + 索引/约束命名约定 + `TimestampMixin` / `SoftDeleteMixin`
- [x] `db/session.py`：async engine、`expire_on_commit=False`、事务上下文管理器
- [x] `db/models/*`：按 [`03-data-model.md`](../03-data-model.md) 定义全部 ORM 模型
- [x] Alembic 异步 `env.py`
- [x] 迁移 `0001_extensions`：`pg_trgm` / `btree_gin`
- [x] 迁移 `0002_identity`：`users` / `dav_credentials`
- [x] 迁移 `0003_dav_core`：`dav_collections` / `dav_resources`
- [x] 迁移 `0004_calendar_projection`：`calendar_index` / `calendar_occurrences`
- [x] 迁移 `0005_contact_projection`：`contact_index` / emails / phones / addresses / dates
- [x] 迁移 `0006_tags`：`tags` / `resource_tags`
- [x] 迁移 `0007_history_sync`：`resource_versions` / `collection_changes`
- [x] 迁移 `0008_external`：`external_sources` / `external_collections`
- [x] 迁移 `0009_audit`：`audit_log`
- [x] 验证 `upgrade head` → `downgrade base` → `upgrade head` 可反复执行

### 0.4 formats/ical —— 纯函数解析层

- [x] `timemodel.py`：`DATE` / `FLOATING` / `ZONED` / `UTC` 判定；
      `TZID` → IANA 解析（失败时回退内嵌 `VTIMEZONE`）；`DTEND` 缺失推导；
      全天事件排他 `DTEND` 处理
- [x] `parse.py`：`raw_ical` → `ParsedCalendarObject`
      （master + overrides + 全部原始属性保留 + 未识别 `X-*` 保留）
- [x] `recurrence.py`：`RRULE` / `RDATE` / `EXDATE` / `RECURRENCE-ID` 展开；
      窗口参数；DST 边界正确；展开数量上限
- [x] `canonical.py`：用于 `content_hash` 的规范化字节（只统一换行与折行，不重排不删字段）
- [x] `serialize.py`：写回时的输出，保持属性顺序稳定
- [x] `merge.py`：Compat 字段级合并纯函数
- [x] 单测：全天事件往返字节等价、floating 与 zoned 区分、
      DST 跨越、EXDATE 值类型匹配、override 取代与移出窗口、
      未知 `X-*` 保留、`CATEGORIES` 解析、10000 实例上限

### 0.5 formats/vcard

- [x] `parse.py`：`raw_vcard` → `ParsedContact`；多值字段（TEL / EMAIL / ADR / 自定义日期）；
      未知 `X-*` 与 `item1.X-ABLabel` 风格分组保留
- [x] `version.py`：vCard 3.0 ⇄ 4.0 关键差异处理（`BDAY` 格式、`ANNIVERSARY`、`KIND`）
- [x] `serialize.py` / `merge.py` / canonical
- [x] 单测：Apple Contacts 导出的样本往返等价、无年份生日 `--MMDD`、
      带 PHOTO 的大 vCard、`item1.X-ABDATE` 自定义日期

### 0.6 domain —— 统一写入管线

- [x] `domain/collections`：collection CRUD、slug 分配、只读判定、默认集初始化
      （一个 `Calendar` + 一个 `Contacts`）
- [x] `domain/sync_journal`：`sync_seq` 事务内递增、`collection_changes` 追加、
      sync-token 编解码
- [x] `domain/history`：版本追加、版本列表、按版本取内容、restore
- [x] `domain/tags`：`CATEGORIES` ⇄ `tags`/`resource_tags` 同步、`#tag` 语法解析
- [x] `domain/resources`：**`ResourceService.put/delete/restore`**，
      严格按 [`01-architecture.md`](../01-architecture.md) 第 2 节 11 步实现，
      单事务、幂等短路、投影重建
- [x] `domain/events` / `domain/tasks`：投影构建 + 范围查询 + occurrence 查询
      （窗口内查表，窗口外实时展开）
- [x] `domain/contacts`：投影构建 + 查询
- [x] `reindex`：清空并从 `raw_data` 重建全部投影
- [x] 集成测试（不变量）：
      - [x] 相同内容重复 PUT：无新版本、`sync_seq` 不变
      - [x] `collection_changes.seq` 严格递增无空洞（含并发写入）
      - [x] `If-Match` 不匹配 → `PreconditionFailedError`
      - [x] 软删除后投影清空、`raw_data` 仍在、可 restore
      - [x] restore 产生新版本而非修改历史
      - [x] `reindex` 前后投影逐字段一致
      - [x] 只读 collection 的任何写入被拒绝

### 0.7 CLI 与应用装配

- [x] `main.py`：`create_app()`，装配中间件（request_id、日志、错误处理）、lifespan
- [x] `/health` `/ready` `/version` 三个端点
- [x] `cli.py`：`serve` / `migrate` / `reindex` / `create-user` / `create-dav-password`
- [x] `uv run meridian serve` 可启动，`/health` 返回 200

### 0.8 文档收口

- [x] `docs/01`–`08` 写就
- [x] ADR 0001：原始协议数据为事实来源
- [x] ADR 0002：sync_seq 用 collection 级计数器而非数据库 sequence
- [x] ADR 0003：Compat DAV 采用字段级合并而非标题标签还原

## 交付物

```text
pyproject.toml / uv.lock / Makefile / Dockerfile / .env.example
src/meridian/core/*
src/meridian/db/**            含 9 个 Alembic 迁移
src/meridian/formats/**
src/meridian/domain/**
src/meridian/main.py / cli.py
tests/unit/**  tests/integration/**
docs/**
```

## 验收标准

1. `make check`（lint + mypy strict + 全部测试）全绿。
2. `uv run alembic upgrade head` 在空库上一次成功；`downgrade base` 后可再次 upgrade。
3. `uv run meridian serve` 启动，`/health` 与 `/ready` 返回 200。
4. 一段 Python 脚本（`scripts/seed.py`）能完成：创建用户 → 初始化默认日历 →
   写入含 `RRULE` + `VALARM` + `CATEGORIES` + `X-` 自定义属性的事件 →
   查询下个月的展开实例 → 改标题 → 列出 2 个历史版本 → 删除 → 恢复，
   全程无需 HTTP。
5. 单测覆盖 `formats/` 不低于 90%；`domain/resources` 不低于 85%。
6. `reindex` 幂等性测试通过。
7. Apple Calendar / Contacts 导出的至少 3 个真实 `.ics` 与 2 个真实 `.vcf`
   已进入 `tests/fixtures/` 并有往返等价测试。

## 不做

DAV 端点、REST、MCP、前端、外部同步、Important Dates。
