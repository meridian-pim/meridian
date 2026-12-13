# Phase 5 · REST API + 搜索

## 目标

提供完整的 REST API 与统一 Search Service，为 Web UI 和 MCP 打好基础。
搜索全部用 PostgreSQL 实现，覆盖日历、待办、联系人三类对象的关键词、标签、
时间范围、状态组合查询。

**Web UI 与 MCP 必须共用同一个 Search Service**，这是[产品定义](../../00-product.md) 第十九节的明确要求。

## 前置

Phase 3 完成（联系人投影可用）；Phase 2 完成（日历投影可用）。
`GET /api/v1/highlights` 依赖 [Phase 4B](phase-04b-highlights.md)；4B 未完成时可先留空列表。
限流 / 会话时长等产品配置依赖 [Phase 4A](phase-04a-settings-registry.md) 的注册表。

## 任务

### 5.1 认证与会话

- [x] `POST /api/v1/auth/login`：用户名 + 密码 → 签名会话 cookie
      （`HttpOnly` / `Secure` / `SameSite=Lax`）
- [x] `POST /api/v1/auth/logout`
- [x] `GET /api/v1/auth/me`
- [x] CSRF 防护：双提交 cookie 或自定义头校验
- [x] 登录失败限流 + 写 `audit_log`
- [x] `api/deps.py`：`current_user` / `db_session` / service 工厂依赖

### 5.2 资源 CRUD

- [x] `calendars` / `addressbooks`：列表、创建、改名改色、删除
- [x] `events`：
      - [x] 列表（`start` / `end` / `calendars` / `tags_any` / `tags_all` /
            `tags_not` / `q` / `status`），返回**展开后的实例**
      - [x] 创建（结构化字段 → iCalendar，经 `formats/ical/serialize.py`）
      - [x] 更新（`PATCH` 语义：只改传入字段，其余从 `raw_data` 保留）
      - [x] 删除（软删除）
      - [x] `GET /events/{id}/occurrences`
      - [x] 重复事件的三种编辑范围：`this` / `this_and_future` / `all`
- [x] `tasks`：列表（`Today` / `Upcoming` / `All` / `Completed` 预设视图）、
      创建、更新、`POST /tasks/{id}/complete`、删除
- [x] `contacts`：列表、详情、创建、更新（含自定义字段）、删除、
      `GET/PUT/DELETE /contacts/{id}/photo`
- [x] `GET /api/v1/highlights`：窗口内派生事件（生日、纪念日等），
      参数 `start` / `end` / `limit`
- [x] 所有写接口支持 `If-Match`（资源 ETag），走同一套并发控制
- [x] 所有写操作透传 `source='rest'` 与 `actor_id` 到历史版本

### 5.3 标签

- [x] `GET /api/v1/tags`：列表 + 每个标签的使用计数（按 event/task/contact 分类）
- [x] `PATCH /api/v1/tags/{name}`：改色、重命名
      （重命名会重写所有相关资源的 `CATEGORIES`，走完整管线）
- [x] `DELETE /api/v1/tags/{name}`
- [x] `#tag` 输入语法在创建/更新接口生效（`domain/tags` 的解析器）

### 5.4 统一 Search Service

- [x] `domain/search/service.py`：单一入口

```text
search(
    query: str | None,
    kinds: {event, task, contact},
    start / end,
    calendars / addressbooks,
    tags_any / tags_all / tags_not,
    status, priority, source,
    limit, cursor,
) -> SearchResult
```

- [x] 关键词实现：`tsvector @@ websearch_to_tsquery` **或** `pg_trgm` 相似度，
      两路结果合并去重（中文主要靠 trgm）
- [x] 相关性排序：`ts_rank` + 时间接近度 + 类型权重，公式写进注释
- [x] 标签三语义：`any` → `IN`；`all` → `GROUP BY HAVING count = n`；
      `not` → `NOT EXISTS`
- [x] 时间范围对重复事件走 `calendar_occurrences`
- [x] 联系人搜索覆盖姓名、电话（含 `value_digits` 后缀匹配）、邮箱、公司、
      备注、自定义字段（JSONB）
- [x] `GET /api/v1/search`：跨类型聚合结果，按类型分组返回
- [x] `EXPLAIN ANALYZE` 核对每条查询都命中索引，无全表扫描
- [x] 性能测试：1 万事件 + 2 千联系人下，搜索 P95 < 200 ms
      （`tests/integration/test_search_perf.py`，`MERIDIAN_SEARCH_PERF=1`）

### 5.5 历史与回收站

- [x] `GET /api/v1/history/{type}/{id}`：版本列表（含 `source` / `actor` / `client_info`）
- [x] `GET /api/v1/history/{type}/{id}/{version}`：单版本内容（原始 + 解析后）
- [x] `POST /api/v1/history/{type}/{id}/{version}/restore`
- [x] `GET /api/v1/trash`：跨类型的已删除资源列表
- [x] `POST /api/v1/trash/{type}/{id}/restore`
- [x] 版本间差异计算（服务端返回结构化 diff，供 UI 展示）

### 5.6 导入导出与迁移

- [x] `POST /api/v1/import`：上传 `.ics` / `.vcf`（支持多组件文件），
      逐条走写入管线，返回成功/跳过/失败统计
- [x] 导入的 UID 冲突策略：`skip` / `overwrite` / `duplicate`（新 UID），由参数指定
- [x] `GET /api/v1/export/calendars/{id}` → 单文件 ICS
- [x] `GET /api/v1/export/addressbooks/{id}` → 单文件 VCF
- [ ] 用 Import API 完成旧 PHP / SQLite 系统的正式迁移（不直接 INSERT 数据库）

### 5.7 API 质量

- [x] OpenAPI 文档完整（每个端点有 summary、示例、错误码）
- [x] 统一错误体 `{"error": {"code", "message", "detail"}}`
- [x] 游标分页统一实现
- [x] 请求频率限制中间件
- [x] `scripts/gen-api-types.sh`：从 OpenAPI 生成前端 TypeScript 类型

## 交付物

```text
src/meridian/api/**
src/meridian/domain/search/**
tests/integration/test_api_*.py
tests/integration/test_search.py
scripts/gen-api-types.sh
```

## 验收标准

1. OpenAPI 文档可访问，覆盖 [`04-url-namespace.md`](../../04-url-namespace.md) 列出的全部端点。
2. 通过 REST 创建的事件立刻能在 iPhone 上看到（同一套管线，同步日志正确）。
3. 通过 REST 修改 iPhone 创建的事件，`X-APPLE-*` 属性不丢失（`PATCH` 语义正确）。
4. 搜索："下周有哪些考试"类查询（时间范围 + 标签 + 关键词组合）返回正确结果。
5. 联系人搜索输入手机号后 8 位能命中。
6. 所有搜索查询 `EXPLAIN ANALYZE` 无全表扫描；1 万事件下 P95 < 200 ms。
7. 版本列表能区分出 `dav` / `rest` / `mcp` 三种来源。
8. 旧系统数据已通过 Import API 完整迁入。

## 不做

前端界面（Phase 8）、MCP（Phase 7）、多用户共享与 ACL、
WebSocket / SSE 实时推送（Widget 第一版用轮询）。
