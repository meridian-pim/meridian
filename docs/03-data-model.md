# 03 · 数据模型

## 1. 总览

数据库分为八组表，职责严格分离：

```text
┌─ 身份 ───────────────────────────────────────────────────────────┐
│  users                用户                                       │
│  dav_credentials      DAV 应用密码（与登录密码分离）                │
└──────────────────────────────────────────────────────────────────┘

┌─ 权威数据（source of truth） ─────────────────────────────────────┐
│  dav_collections      日历 / 通讯录集合                            │
│  dav_resources        raw_ical / raw_vcard —— 唯一权威数据          │
└──────────────────────────────────────────────────────────────────┘

┌─ 投影（可从权威数据完整重建） ──────────────────────────────────────┐
│  calendar_index           VEVENT / VTODO 索引                     │
│  calendar_occurrences     重复日程展开实例                          │
│  contact_index            联系人索引                              │
│  contact_emails / contact_phones                                 │
│  contact_addresses / contact_dates                               │
│  tags / resource_tags     标签                                    │
└──────────────────────────────────────────────────────────────────┘

┌─ 审计与同步（只追加，不修改） ──────────────────────────────────────┐
│  resource_versions    历史版本（面向"恢复到过去某个版本"）            │
│  collection_changes   同步日志（面向 CalDAV sync-token）            │
│  audit_log            操作审计                                    │
│  error_log            进程错误日志（阈值等级以上；见 ADR 0016）      │
└──────────────────────────────────────────────────────────────────┘

┌─ 外部同步 ────────────────────────────────────────────────────────┐
│  external_sources      外部账户                                   │
│  external_collections  远端集合 ↔ 本地集合映射                     │
│  external_sync_runs    每次同步的计数与结果                        │
└──────────────────────────────────────────────────────────────────┘

┌─ 运行时配置 ──────────────────────────────────────────────────────┐
│  app_settings         被显式改过的产品旋钮；未出现的键用描述符默认值 │
│  user_plugin_settings 插件用户侧配置（user_id + plugin_id + key）   │
└──────────────────────────────────────────────────────────────────┘

┌─ 后台任务 ────────────────────────────────────────────────────────┐
│  job_queue            待执行 / 在飞 / 终态队列项                    │
│  job_runs             每次领取的运行历史（心跳、进度、断点）         │
└──────────────────────────────────────────────────────────────────┘

┌─ 只读日历覆盖层（sidecar，不可从 raw_data 重建） ────────────────────┐
│  calendar_overlays    对只读日历的增 / 字段补丁 / 隐藏               │
└──────────────────────────────────────────────────────────────────┘

┌─ 工时（sidecar，不可从 raw_data 重建） ──────────────────────────────┐
│  time_records         WebUI 工时；可选目标时长与展示极性             │
└──────────────────────────────────────────────────────────────────┘

┌─ 资源评论（sidecar，不可从 raw_data 重建） ──────────────────────────┐
│  resource_comments    事件 / 待办 / 联系人 / overlay-add 的评论       │
└──────────────────────────────────────────────────────────────────┘
```

### 两条贯穿全局的不变量

1. **投影可重建。** 删掉所有投影表的内容，遍历 `dav_resources.raw_data` 重新解析一遍，
   必须得到完全相同的结果。`meridian reindex` 实现这个操作，CI 里断言重建前后一致。
2. **历史与同步日志分离。** `resource_versions` 回答"这条数据过去是什么样"，
   `collection_changes` 回答"客户端上次同步之后有哪些变化"。两者用途、生命周期、
   清理策略都不同，绝不合并成一张表。

## 2. 身份

```sql
CREATE TABLE users (
    id              BIGSERIAL PRIMARY KEY,
    username        TEXT        NOT NULL,
    display_name    TEXT        NOT NULL,
    email           TEXT,
    password_hash   TEXT        NOT NULL,          -- argon2id
    is_admin        BOOLEAN     NOT NULL DEFAULT FALSE,
    is_active       BOOLEAN     NOT NULL DEFAULT TRUE,

    -- floating time 与"今天"的解释基准，也是 Highlights 的生成时区
    default_tzid    TEXT        NOT NULL DEFAULT 'UTC',
    week_start      SMALLINT    NOT NULL DEFAULT 1,  -- ISO：1 = 周一
    calendar_overlap_mode TEXT        NOT NULL DEFAULT 'overlay',

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at      TIMESTAMPTZ
);
CREATE UNIQUE INDEX uq_users_username ON users (lower(username)) WHERE deleted_at IS NULL;
```

第一版只有一个使用者，通常也是管理员。`user_id` / `is_admin` 留在行上，
适配层按用户隔离数据；**不要**据此再做通用 `user_settings` 或把产品旋钮按人拆开。
时区、周起始日属于这一行。日历重叠显示模式因明确要求随账号跨设备同步，作为
users.calendar_overlap_mode 类型化资料字段；除此类明确的逐用户需求外，其余产品行为
进全局 app_settings（见第 11 节）。

DAV 客户端（尤其 Apple）会长期保存明文凭证，因此 DAV 认证使用独立的应用密码，
被泄露时可以单独吊销，不影响 Web 登录：

```sql
CREATE TABLE dav_credentials (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT      NOT NULL REFERENCES users(id),
    label           TEXT        NOT NULL,          -- "iPhone" / "KOrganizer"
    password_hash   TEXT        NOT NULL,
    show_original   BOOLEAN     NOT NULL DEFAULT FALSE,  -- true=DAV 原文；false=覆盖后
    last_used_at    TIMESTAMPTZ,
    last_user_agent TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at      TIMESTAMPTZ
);
```

MCP 令牌表同样有 `show_original`（默认 false）。列在签发/PATCH 时改，不要做成全局
`app_settings`。见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。

## 3. 权威数据

### dav_collections

```sql
CREATE TABLE dav_collections (
    id                   BIGSERIAL PRIMARY KEY,
    user_id              BIGINT      NOT NULL REFERENCES users(id),

    type                 TEXT        NOT NULL,   -- calendar | addressbook
    slug                 TEXT        NOT NULL,   -- URL 段，稳定不变
    name                 TEXT        NOT NULL,   -- displayname，可改
    description          TEXT,
    color                TEXT,                   -- #RRGGBB
    display_order        INTEGER     NOT NULL DEFAULT 0,

    source_type          TEXT        NOT NULL DEFAULT 'local',
                                                 -- local | external | generated
    supported_components TEXT[]      NOT NULL DEFAULT '{VEVENT,VTODO}',
    calendar_timezone    TEXT,                   -- 原始 VTIMEZONE 文本

    -- 同步游标：仅在事务内 +1，保证 collection_changes.seq 无空洞
    sync_seq             BIGINT      NOT NULL DEFAULT 0,
    -- 同步日志清理后抬高，过期 token 返回 valid-sync-token
    min_valid_seq        BIGINT      NOT NULL DEFAULT 0,

    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at           TIMESTAMPTZ,

    CONSTRAINT ck_dav_collections_type
        CHECK (type IN ('calendar', 'addressbook')),
    CONSTRAINT ck_dav_collections_source_type
        CHECK (source_type IN ('local', 'external', 'generated'))
);
CREATE UNIQUE INDEX uq_dav_collections_slug
    ON dav_collections (user_id, type, slug) WHERE deleted_at IS NULL;
```

`slug` 与 `name` 分开：客户端把 collection URL 当作稳定标识，用户改显示名不能让 URL 变化，
否则所有客户端会把整个日历当作删除后重建。

`source_type != 'local'` 即 **原文** 只读，这是**唯一**的只读判定依据，不再另设 `is_readonly` 列，
避免两个字段不一致。覆盖层（`calendar_overlays`）允许用户改显示，但不改变 `source_type`、
也不写该集合的 `raw_data`。

### dav_resources

```sql
CREATE TABLE dav_resources (
    id                  BIGSERIAL PRIMARY KEY,
    collection_id       BIGINT      NOT NULL REFERENCES dav_collections(id),

    href                TEXT        NOT NULL,   -- 集合内文件名，如 abc123.ics
    uid                 TEXT,                   -- iCalendar UID / vCard UID
    component_type      TEXT        NOT NULL,   -- VEVENT | VTODO | VJOURNAL | VCARD

    raw_data            TEXT        NOT NULL,   -- ★ 唯一权威数据
    content_type        TEXT        NOT NULL,   -- text/calendar | text/vcard
    etag                TEXT        NOT NULL,   -- strong etag，含引号
    content_hash        TEXT        NOT NULL,   -- SHA-256(canonical bytes)
    size_bytes          INTEGER     NOT NULL,

    source_type         TEXT        NOT NULL DEFAULT 'local',
    external_source_id  BIGINT      REFERENCES external_sources(id),
    external_href       TEXT,
    external_etag       TEXT,

    -- generated 资源指回派生来源（联系人），便于级联更新与清理
    generated_from_id   BIGINT      REFERENCES dav_resources(id),
    generated_kind      TEXT,                   -- birthday | anniversary | custom_date

    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ             -- 软删除 = 同步 tombstone
);

-- href 唯一性覆盖 tombstone：同名资源重建复用同一行，历史得以延续
CREATE UNIQUE INDEX uq_dav_resources_href
    ON dav_resources (collection_id, href);

-- CalDAV 要求集合内 UID 唯一（仅对存活资源）
CREATE UNIQUE INDEX uq_dav_resources_uid
    ON dav_resources (collection_id, uid) WHERE deleted_at IS NULL AND uid IS NOT NULL;

CREATE INDEX ix_dav_resources_live
    ON dav_resources (collection_id, component_type) WHERE deleted_at IS NULL;
CREATE INDEX ix_dav_resources_generated_from
    ON dav_resources (generated_from_id) WHERE generated_from_id IS NOT NULL;
```

关键点：`href` 的唯一索引**不排除**已删除行。软删除的资源保留为 tombstone，
离线客户端重新上线时仍能通过 `sync-collection` 得知它已被删除；
同一个 href 被重新创建时复用该行，历史版本链因此连续。

Highlights / `source_type=generated` 窗口滑出或来源消失时走**硬删除**（物理删
`dav_resources` 行）并仍写 `collection_changes(change_type=delete)`。
`collection_changes.resource_id` 无 FK，journal 行靠 `href` 让客户端看到 delete。
派生数据可重算，不写 `resource_versions`，也不留 tombstone。
`uq_dav_resources_href` 包含墓碑，所以必须物理删才能释放同一 UID 的 href。

## 4. 日历投影

```sql
CREATE TABLE calendar_index (
    resource_id       BIGINT PRIMARY KEY REFERENCES dav_resources(id) ON DELETE CASCADE,
    collection_id     BIGINT      NOT NULL REFERENCES dav_collections(id),
    component_type    TEXT        NOT NULL,

    summary           TEXT,
    description       TEXT,
    location          TEXT,

    -- 时间模型：详见 05-core-mechanisms.md
    time_type         TEXT        NOT NULL,   -- date | floating | zoned | utc
    tzid              TEXT,
    dtstart_utc       TIMESTAMPTZ,            -- 归一化后，供范围查询
    dtend_utc         TIMESTAMPTZ,
    dtstart_local     TIMESTAMP,              -- 原始墙上时间，供 UI 与 floating 语义
    dtend_local       TIMESTAMP,
    is_all_day        BOOLEAN     NOT NULL DEFAULT FALSE,

    -- VTODO
    due_utc           TIMESTAMPTZ,
    completed_utc     TIMESTAMPTZ,
    percent_complete  SMALLINT,

    status            TEXT,                   -- CONFIRMED / NEEDS-ACTION / COMPLETED …
    priority          SMALLINT,
    classification    TEXT,                   -- PUBLIC / PRIVATE / CONFIDENTIAL
    sequence          INTEGER     NOT NULL DEFAULT 0,

    is_recurring      BOOLEAN     NOT NULL DEFAULT FALSE,
    recurrence_until  TIMESTAMPTZ,            -- NULL 表示无限重复
    has_alarms        BOOLEAN     NOT NULL DEFAULT FALSE,

    search_vector     tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('simple', coalesce(summary, '')),     'A') ||
        setweight(to_tsvector('simple', coalesce(location, '')),    'B') ||
        setweight(to_tsvector('simple', coalesce(description, '')), 'C')
    ) STORED
);

CREATE INDEX ix_calendar_index_range   ON calendar_index (collection_id, dtstart_utc, dtend_utc);
CREATE INDEX ix_calendar_index_due     ON calendar_index (collection_id, due_utc);
CREATE INDEX ix_calendar_index_search  ON calendar_index USING GIN (search_vector);
CREATE INDEX ix_calendar_index_summary ON calendar_index USING GIN (summary gin_trgm_ops);
```

全文检索配置用 `simple`：中文没有内置词典分词，主要靠 `pg_trgm` 做子串匹配，
`tsvector` 负责英文与数字词元。这个组合对个人数据量（万级）完全够用。

### calendar_occurrences

重复日程展开索引。**它只是索引**，RRULE 始终是最终数据来源。

```sql
CREATE TABLE calendar_occurrences (
    id             BIGSERIAL PRIMARY KEY,
    resource_id    BIGINT      NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    collection_id  BIGINT      NOT NULL REFERENCES dav_collections(id),

    recurrence_id  TEXT,                    -- NULL = 非重复或 master 自身
    instance_start TIMESTAMPTZ NOT NULL,
    instance_end   TIMESTAMPTZ NOT NULL,
    instance_start_local TIMESTAMP NOT NULL,
    is_exception   BOOLEAN     NOT NULL DEFAULT FALSE,  -- 来自 RECURRENCE-ID override
    is_cancelled   BOOLEAN     NOT NULL DEFAULT FALSE,

    instance_range tstzrange GENERATED ALWAYS AS
        (tstzrange(instance_start, instance_end, '[)')) STORED
);

CREATE UNIQUE INDEX uq_calendar_occurrences
    ON calendar_occurrences (resource_id, instance_start);
CREATE INDEX ix_calendar_occurrences_overlap
    ON calendar_occurrences USING GIST (collection_id, instance_range);
```

用 `tstzrange` + GiST 索引，日期范围查询（CalDAV `time-range`、Web UI 月视图）
直接写成区间相交 `instance_range && tstzrange(:start, :end)`，比 `start/end` 双列比较更准也更快
（正确处理零长度事件与跨月事件）。

## 5. 联系人投影

```sql
CREATE TABLE contact_index (
    resource_id     BIGINT PRIMARY KEY REFERENCES dav_resources(id) ON DELETE CASCADE,
    collection_id   BIGINT      NOT NULL REFERENCES dav_collections(id),

    display_name    TEXT,
    sort_name       TEXT,
    family_name     TEXT,
    given_name      TEXT,
    additional_name TEXT,
    name_prefix     TEXT,
    name_suffix     TEXT,
    nickname        TEXT,

    organization    TEXT,
    job_title       TEXT,
    notes           TEXT,

    has_photo       BOOLEAN     NOT NULL DEFAULT FALSE,
    photo_hash      TEXT,

    -- 低频自定义字段：{"github": "...", "school": "..."}
    custom_fields   JSONB       NOT NULL DEFAULT '{}',

    search_vector   tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('simple', coalesce(display_name, '')), 'A') ||
        setweight(to_tsvector('simple', coalesce(organization, '')), 'B') ||
        setweight(to_tsvector('simple', coalesce(nickname, '')),     'B') ||
        setweight(to_tsvector('simple', coalesce(notes, '')),        'C')
    ) STORED
);

CREATE INDEX ix_contact_index_search ON contact_index USING GIN (search_vector);
CREATE INDEX ix_contact_index_name   ON contact_index USING GIN (display_name gin_trgm_ops);
CREATE INDEX ix_contact_index_custom ON contact_index USING GIN (custom_fields jsonb_path_ops);
CREATE INDEX ix_contact_index_sort   ON contact_index (collection_id, sort_name);
```

高频多值字段结构化，低频字段进 JSONB —— 这正是[产品定义](00-product.md)第十二节要求的
"少量固定基础字段 + 任意自定义字段"。

```sql
CREATE TABLE contact_emails (
    id           BIGSERIAL PRIMARY KEY,
    resource_id  BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    value        TEXT     NOT NULL,
    label        TEXT,                       -- home / work / 自定义
    is_preferred BOOLEAN  NOT NULL DEFAULT FALSE,
    position     SMALLINT NOT NULL DEFAULT 0
);
CREATE INDEX ix_contact_emails_value ON contact_emails (lower(value));

CREATE TABLE contact_phones (
    id            BIGSERIAL PRIMARY KEY,
    resource_id   BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    value         TEXT     NOT NULL,
    value_digits  TEXT     NOT NULL,         -- 仅数字，供"后 8 位"模糊匹配
    label         TEXT,
    is_preferred  BOOLEAN  NOT NULL DEFAULT FALSE,
    position      SMALLINT NOT NULL DEFAULT 0
);
CREATE INDEX ix_contact_phones_digits ON contact_phones USING GIN (value_digits gin_trgm_ops);

CREATE TABLE contact_addresses (
    id          BIGSERIAL PRIMARY KEY,
    resource_id BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    label       TEXT,
    street      TEXT, locality TEXT, region TEXT,
    postal_code TEXT, country  TEXT,
    formatted   TEXT,
    position    SMALLINT NOT NULL DEFAULT 0
);

-- 生日 / 纪念日 / 自定义日期。vCard 允许省略年份（--MMDD），故拆列存储
CREATE TABLE contact_dates (
    id          BIGSERIAL PRIMARY KEY,
    resource_id BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    kind        TEXT     NOT NULL,           -- birthday | anniversary | custom
    label       TEXT,
    year        SMALLINT,                    -- NULL = 未提供年份
    month       SMALLINT NOT NULL,
    day         SMALLINT NOT NULL,
    position    SMALLINT NOT NULL DEFAULT 0
);
CREATE INDEX ix_contact_dates_md ON contact_dates (month, day);
```

`(month, day)` 索引让"未来 30 天有哪些生日"成为一次索引扫描，不需要按年份逐条计算。

Highlights 写入派生资源时：`contact_dates.kind = custom` 映射为
`dav_resources.generated_kind = custom_date`（`birthday` / `anniversary` 同名直通）。

## 6. 标签

标签的权威存储是 iCalendar / vCard 的 `CATEGORIES`；下面两张表是可重建的索引。

```sql
CREATE TABLE tags (
    id           BIGSERIAL PRIMARY KEY,
    user_id      BIGINT      NOT NULL REFERENCES users(id),
    name         TEXT        NOT NULL,       -- 归一化：小写、去空格
    display_name TEXT        NOT NULL,       -- 首次出现时的原始写法
    color        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX uq_tags_name ON tags (user_id, name);

CREATE TABLE resource_tags (
    resource_id BIGINT NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    tag_id      BIGINT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (resource_id, tag_id)
);
CREATE INDEX ix_resource_tags_tag ON resource_tags (tag_id, resource_id);
```

多标签 AND / OR / 排除三种语义分别落到：`HAVING count(*) = n` / `IN` / `NOT EXISTS`。

## 7. 历史版本

```sql
CREATE TABLE resource_versions (
    id            BIGSERIAL PRIMARY KEY,
    resource_id   BIGINT      NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
    version_no    INTEGER     NOT NULL,

    raw_data      TEXT,                      -- DELETE 时为 NULL
    etag          TEXT,
    content_hash  TEXT,

    change_type   TEXT        NOT NULL,      -- create | update | delete | restore
    actor_type    TEXT        NOT NULL,      -- user | system | agent | external
    actor_id      BIGINT,
    source        TEXT        NOT NULL,      -- dav | compat | rest | mcp | sync | job | import
    client_info   TEXT,                      -- User-Agent 摘要
    restored_from INTEGER,                   -- restore 时指向被恢复的 version_no

    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX uq_resource_versions ON resource_versions (resource_id, version_no);
CREATE INDEX ix_resource_versions_time ON resource_versions (created_at DESC);
```

回滚**生成新版本**，不修改历史行：`restore` 会写入一条 `change_type = 'restore'` 的新版本，
`raw_data` 是被恢复的内容，`restored_from` 记录来源版本号。历史永远只追加。

`source` 列使得[产品定义](00-product.md)里那个场景可以直接查出来：

```text
10:32  Web UI 修改     source = rest
10:48  iPad 修改       source = dav,   client_info = "iOS/18 dataaccessd"
11:05  Hermes 修改     source = mcp
```

## 8. 同步日志

```sql
CREATE TABLE collection_changes (
    id            BIGSERIAL PRIMARY KEY,
    collection_id BIGINT      NOT NULL REFERENCES dav_collections(id) ON DELETE CASCADE,
    seq           BIGINT      NOT NULL,      -- 来自 dav_collections.sync_seq，无空洞
    resource_id   BIGINT,
    href          TEXT        NOT NULL,
    change_type   TEXT        NOT NULL,      -- create | update | delete
    etag          TEXT,
    changed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX uq_collection_changes_seq ON collection_changes (collection_id, seq);
CREATE INDEX ix_collection_changes_scan ON collection_changes (collection_id, seq DESC);
```

`seq` 必须来自 `UPDATE dav_collections SET sync_seq = sync_seq + 1 ... RETURNING sync_seq`
（在写入事务内），而不是数据库 sequence —— sequence 在事务回滚时会留下空洞，
客户端会因此错误判断"我已经拿到最新了"。

## 9. 外部同步

```sql
CREATE TABLE external_sources (
    id                    BIGSERIAL PRIMARY KEY,
    user_id               BIGINT      NOT NULL REFERENCES users(id),
    name                  TEXT        NOT NULL,
    kind                  TEXT        NOT NULL,   -- caldav | carddav
    base_url              TEXT        NOT NULL,
    username              TEXT,
    encrypted_credentials BYTEA,                  -- 用 APP_SECRET 派生密钥加密

    sync_interval_seconds INTEGER     NOT NULL DEFAULT 3600,
    enabled               BOOLEAN     NOT NULL DEFAULT TRUE,

    last_sync_at          TIMESTAMPTZ,
    last_success_at       TIMESTAMPTZ,
    last_error            TEXT,
    consecutive_failures  INTEGER     NOT NULL DEFAULT 0,

    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at            TIMESTAMPTZ
);

CREATE TABLE external_collections (
    id                  BIGSERIAL PRIMARY KEY,
    source_id           BIGINT  NOT NULL REFERENCES external_sources(id) ON DELETE CASCADE,
    remote_href         TEXT    NOT NULL,
    remote_display_name TEXT,
    remote_sync_token   TEXT,                    -- 远端支持 RFC 6578 时使用
    remote_ctag         TEXT,                    -- fallback：变化检测
    local_collection_id BIGINT  REFERENCES dav_collections(id),
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    last_sync_at        TIMESTAMPTZ,
    last_error          TEXT
);
CREATE UNIQUE INDEX uq_external_collections ON external_collections (source_id, remote_href);

CREATE TABLE external_sync_runs (
    id             BIGSERIAL PRIMARY KEY,
    source_id      BIGINT      NOT NULL REFERENCES external_sources(id) ON DELETE CASCADE,
    started_at     TIMESTAMPTZ NOT NULL,
    finished_at    TIMESTAMPTZ NOT NULL,
    outcome        TEXT        NOT NULL,   -- success | failure | incomplete
    created_count  INTEGER     NOT NULL DEFAULT 0,
    updated_count  INTEGER     NOT NULL DEFAULT 0,
    deleted_count  INTEGER     NOT NULL DEFAULT 0,
    error          TEXT
);
CREATE INDEX ix_external_sync_runs_source_started
    ON external_sync_runs (source_id, started_at DESC, id DESC);
CREATE INDEX ix_external_sync_runs_started_at ON external_sync_runs (started_at);
```

## 10. 审计

```sql
CREATE TABLE audit_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT,
    actor_type  TEXT        NOT NULL,
    action      TEXT        NOT NULL,        -- login.failed / resource.delete / …
    target_type TEXT,
    target_id   BIGINT,
    source      TEXT,
    ip          INET,
    user_agent  TEXT,
    detail      JSONB       NOT NULL DEFAULT '{}',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_audit_log_time ON audit_log (created_at DESC);
CREATE INDEX ix_audit_log_user ON audit_log (user_id, created_at DESC);
```

## 10a. DAV 调试请求日志

仅在注册表 ``dav.debug_log`` 为真时由中间件追加。``user_id`` 可空（未认证尝试最值得看）。
不存 ``Authorization`` / Cookie；请求与响应体各截断到 64 KiB。

```sql
CREATE TABLE dav_request_log (
    id            BIGSERIAL PRIMARY KEY,
    user_id       BIGINT,
    method        TEXT        NOT NULL,
    path          TEXT        NOT NULL,
    depth         TEXT,
    status_code   INTEGER     NOT NULL,
    duration_ms   INTEGER     NOT NULL,
    request_body  TEXT        NOT NULL DEFAULT '',
    response_body TEXT        NOT NULL DEFAULT '',
    user_agent    TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_dav_request_log_created_at ON dav_request_log (created_at DESC);
CREATE INDEX ix_dav_request_log_user_id ON dav_request_log (user_id);
```

## 10b. DAV 客户端访问聚合

始终记录。进程内按 User-Agent 累加，周期性刷入；**不是** ``dav_request_log``
（那张表只在 ``dav.debug_log`` 开启时写）。User-Agent 截断到 256 字符，
不同 UA 最多 512 行，超出并入 ``[other]``。Client Profile 不入库，读取时用
现有 ``match_profile``。

```sql
CREATE TABLE dav_client_stats (
    user_agent    TEXT        PRIMARY KEY,
    request_count BIGINT      NOT NULL DEFAULT 0,
    last_seen_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX ix_dav_client_stats_last_seen
    ON dav_client_stats (last_seen_at DESC, user_agent DESC);
```

## 10c. 进程错误日志

仅收达到 ``logging.error_log_level``（默认 ``ERROR``）的进程 structlog 事件；
stdout 仍照常输出。``source`` 为 ``system`` 或 ``plugin``；插件事件可带
``plugin_id``。可选 ``request_id`` / ``job_name`` / ``run_id``（有则写）。
**不**替代 ``job_runs.error`` / ``audit_log`` / ``dav_request_log``（见
[ADR 0016](adr/0016-error-log-store.md)）。

```sql
CREATE TABLE error_log (
    id          BIGSERIAL PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    level       TEXT        NOT NULL,           -- DEBUG/INFO/WARNING/ERROR/CRITICAL
    logger_name TEXT        NOT NULL DEFAULT '',
    event       TEXT        NOT NULL DEFAULT '',
    message     TEXT        NOT NULL DEFAULT '',
    source      TEXT        NOT NULL,           -- system | plugin
    plugin_id   TEXT,
    request_id  TEXT,
    job_name    TEXT,
    run_id      BIGINT,
    fields      JSONB       NOT NULL DEFAULT '{}'
);
CREATE INDEX ix_error_log_created_at ON error_log (created_at DESC);
CREATE INDEX ix_error_log_source_created ON error_log (source, created_at DESC);
CREATE INDEX ix_error_log_plugin_created ON error_log (plugin_id, created_at DESC)
    WHERE plugin_id IS NOT NULL;
```

## 11. 运行时配置

产品行为（保留天数、展开窗口、限流、默认可视名、定时任务时刻）存在这里，
不进 `.env`。表上只有被改过的键；删行 = 恢复描述符默认值。
全局一份，没有 `user_id`。键清单见 [09-settings.md](09-settings.md)。

```sql
CREATE TABLE app_settings (
    key         TEXT        PRIMARY KEY,
    value       JSONB       NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by  BIGINT      REFERENCES users(id)
);
```

升级新增配置项不需要数据迁移：描述符带默认值，库里没有该行就用默认。

插件管理侧覆盖也写在 `app_settings`，键为三节 `plugin.<id>.<name>`（含宿主
`plugin.<id>.enabled`），不进主配置注册表。用户侧走独立表：

```sql
CREATE TABLE user_plugin_settings (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT      NOT NULL REFERENCES users(id),
    plugin_id   TEXT        NOT NULL,
    key         TEXT        NOT NULL,
    value       JSONB       NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, plugin_id, key)
);
```

见 [ADR 0013](adr/0013-plugin-runtime.md)。不要把这些键混进 System 注册表页。

## 12. 后台任务

队列就是这两张表，不另起 broker。cron / CLI / `on_change` 只入队；worker 用
`FOR UPDATE SKIP LOCKED` 领取。说明见 [10-jobs.md](10-jobs.md)。迁移
`0011_jobs` 建表；`0012_job_claim_index` 把领取索引改成
`(state, priority DESC, run_after, id) WHERE state = 'pending'`。

```sql
CREATE TABLE job_queue (
    id                   BIGSERIAL PRIMARY KEY,
    job_name             TEXT        NOT NULL,
    payload              JSONB       NOT NULL DEFAULT '{}',
    dedupe_key           TEXT,
    after_queue_id       BIGINT REFERENCES job_queue(id) ON DELETE SET NULL,
    state                TEXT        NOT NULL DEFAULT 'pending',
    priority             INTEGER     NOT NULL DEFAULT 0,
    run_after            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    attempts             INTEGER     NOT NULL DEFAULT 0,
    max_attempts         INTEGER     NOT NULL DEFAULT 3,
    locked_by            TEXT,
    locked_at            TIMESTAMPTZ,
    cancel_requested_at  TIMESTAMPTZ,
    waiting_reason       TEXT,
    waiting_key          TEXT,
    last_error           TEXT,
    enqueued_by          TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_job_queue_state
        CHECK (state IN ('pending','waiting','running','done','failed','cancelled'))
);

-- 同一 dedupe_key 在 pending/waiting/running 时只允许一条（NULL 不参与 unique）
CREATE UNIQUE INDEX uq_job_queue_dedupe_active
    ON job_queue (dedupe_key)
    WHERE dedupe_key IS NOT NULL AND state IN ('pending', 'waiting', 'running');

-- 每个父队列项对同一任务只触发一个 After 子项，包括子项终态后。
CREATE UNIQUE INDEX uq_job_queue_after_dependency
    ON job_queue (after_queue_id, job_name)
    WHERE after_queue_id IS NOT NULL;

CREATE INDEX ix_job_queue_claim
    ON job_queue (state, priority DESC, run_after, id)
    WHERE state = 'pending';

CREATE INDEX ix_job_queue_waiting
    ON job_queue (state, priority DESC, run_after, id)
    WHERE state = 'waiting';

CREATE TABLE job_runs (
    id             BIGSERIAL PRIMARY KEY,
    job_name       TEXT        NOT NULL,
    queue_id       BIGINT      REFERENCES job_queue(id) ON DELETE SET NULL,
    trigger        TEXT        NOT NULL,
    status         TEXT        NOT NULL,
    attempt        INTEGER     NOT NULL DEFAULT 1,
    started_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at    TIMESTAMPTZ,
    duration_ms    INTEGER,
    heartbeat_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    progress       JSONB       NOT NULL DEFAULT '{}',
    checkpoint     JSONB,
    stats          JSONB       NOT NULL DEFAULT '{}',
    error          TEXT,
    actor_id       BIGINT      REFERENCES users(id),
    worker_id      TEXT,
    CONSTRAINT ck_job_runs_trigger
        CHECK (trigger IN ('cron','manual','on_change','hook','retry','startup','after')),
    CONSTRAINT ck_job_runs_status
        CHECK (status IN ('running','succeeded','failed','interrupted','cancelled','skipped'))
);

CREATE INDEX ix_job_runs_job_started ON job_runs (job_name, started_at DESC);
CREATE INDEX ix_job_runs_running ON job_runs (status) WHERE status = 'running';
```

`state` / `trigger` / `status` 用 TEXT + CHECK，不用 PostgreSQL ENUM，避免改枚举要重写类型。

`job_runs.status = skipped`：执行期资源锁冲突会延迟回到 `pending`；全局互斥或同类
并发上限冲突会进入 `waiting`。两种情况都不消耗 `attempts`。

## 12a. 只读日历覆盖层

sidecar，**不能**从 `raw_data` 重建，也不进 `resource_versions` / 原集合 `sync_seq`。
见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。表形状由实现批次钉死，意图如下：

- 键：`user_id` + `collection_id` + `uid` + 重复窗口（`recurrence_id` 和/或 `this_and_future` 起点）。
- `resource_id` 可空缓存；generated 硬删后靠 UID 重绑。
- `kind`：`add` | `patch` | `hide`。`patch` 只存改过的字段；原文更新后这些字段仍赢。
- `add` 自有 UID，挂在原只读 `collection_id`，不插入 `dav_resources`。
- 覆盖层变更用自己的代数 / `updated_at` 参与合成 ETag，不推高原集合 `sync_seq`。

## 12b. 工时记录

sidecar，**不进** `raw_data` / `resource_versions`，写操作只 `queue_live_notify(..., "time")`，不推 `sync_seq`。
见 [ADR 0012](adr/0012-sidecar-webui-domains.md)。

```sql
CREATE TABLE time_records (
    id                    BIGSERIAL PRIMARY KEY,
    user_id               BIGINT NOT NULL REFERENCES users(id),
    description           TEXT NOT NULL DEFAULT '',          -- 可含 #tag
    started_at            TIMESTAMPTZ NOT NULL,
    ended_at              TIMESTAMPTZ,                      -- NULL = 进行中
    linked_resource_id    BIGINT REFERENCES dav_resources(id) ON DELETE SET NULL,
    linked_component_type TEXT,                             -- VEVENT / VTODO 快照
    linked_summary        TEXT,
    planned_end_at        TIMESTAMPTZ,                      -- 关联事项结束/due 快照
    goal_polarity         TEXT,                             -- longer | shorter | NULL
    target_ended_at       TIMESTAMPTZ,                      -- 倒计时目标绝对结束（多端对齐）
    reminded_at           TIMESTAMPTZ,
    overrun_reminded_at   TIMESTAMPTZ,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (ended_at IS NULL OR ended_at >= started_at),
    CHECK (goal_polarity IS NULL OR goal_polarity IN ('longer', 'shorter'))
);
```

## 12c. 资源评论

评论是 WebUI、REST API、MCP 访问的独立 sidecar，不进 `raw_data`、`resource_versions`、DAV 导出或集合 `sync_seq`。见 [ADR 0017](adr/0017-resource-comments.md)。

- 普通事件、待办和联系人按 `dav_resources.id` 关联；只读日历的 overlay-add 按 `calendar_overlays.id` 关联，两种目标互斥。
- 领域服务校验资源归属与 VEVENT / VTODO / VCARD 类型；overlay 只允许 `kind=add`。重复事件 occurrence 共用系列资源评论。
- 正文保存 Markdown 源码；编辑更新时间不改变创建时间，按创建时间和评论 ID 稳定排序。
- 资源软删除保留评论，硬删除级联清理；overlay-add 清除或所属集合删除时级联清理。

- REST Create/Patch 可传 `target_duration_ms`（便捷字段），服务端换算为 `target_ended_at = started_at + duration`。
- 浏览器提醒优先级：`target_ended_at` → 否则 `planned_end_at`。用户级提前提醒分钟数在 `users.time_reminder_lead_minutes`。

## 13. 需要的 PostgreSQL 扩展

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- 模糊匹配、中文子串搜索
CREATE EXTENSION IF NOT EXISTS btree_gin;  -- GIN 复合索引中混用标量列
```

`pgcrypto` 不需要：哈希在应用层用 argon2 与 hashlib 完成，外部凭证加密同样在应用层，
这样密钥不进数据库。

## 14. 迁移约定

- 每个迁移只做一件事，文件名 `NNNN_简短描述.py`，序号连续。
- 所有 DDL 必须写在 Alembic 迁移里，**禁止**用 `create_all()` 建表（包括测试）。
- 新增非空列必须分三步：加可空列 → 回填 → 加约束，避免锁表。
- 生产索引用 `CREATE INDEX CONCURRENTLY`（Alembic 中需 `autocommit_block()`）。
- 每个迁移都要能 `downgrade`；无法回退的（如删列）必须在 docstring 里写明原因。
- 投影表的迁移若改变解析规则，必须同时提供 `meridian reindex` 的调用说明。

## 15. 保留策略

| 表 | 策略 | 理由 |
|---|---|---|
| `resource_versions` | 永久保留（个人数据量不大）；可选按资源保留最近 N 个 + 全部 delete 记录 | 这是"能回滚"的核心资产 |
| `collection_changes` | 保留最近 90 天；清理后把 collection 的 `min_valid_seq` 抬高，旧 token 返回 `403 valid-sync-token` 迫使客户端全量重同步 | 无限增长没有意义 |
| `dav_resources` tombstone | 保留 90 天后物理删除（连带历史） | 与同步日志窗口保持一致，否则会出现"有历史没日志"的空档 |
| generated Highlights 行 | **例外**：不走 90 天 tombstone；对账时立即硬删 | 派生数据可重算；须物理删才能释放同一 UID 的 href（见第 3 节） |
| `audit_log` | 保留 180 天 | 安全审计 |
| `error_log` | 保留 90 天（``retention.error_log_days``） | 进程错误事件；默认只收 ERROR+（ADR 0016） |
| `dav_request_log` | 保留 7 天（``dav.debug_log_retention_days``） | 含日程与联系人全文，只为排查问题 |
| `dav_client_stats` | 保留 90 天（``dav.client_stats_retention_days``） | 按 UA 聚合的请求量；不含请求体 |
| `external_sync_runs` | 保留 90 天（``sync.run_history_retention_days``） | 每源每轮一条，只含计数与错误摘要 |
| `app_settings` | 永久保留（行数 = 被改过的键） | 未改过的键不占行；删行即恢复默认 |
| `job_runs` | 可按时间清；**本阶段未做自动清理** | 运行历史给 CLI / 日后管理页看；量不大 |
| `job_queue` | 终态行可留作历史，或日后另清 | pending/waiting/running 是活队列；done/failed/cancelled 不是投影，不必跟 tombstone 窗口绑在一起 |

清理由 `jobs/tasks/cleanup.py` 执行，窗口长度走注册表 `retention.*`、
`dav.debug_log_retention_days`、`dav.client_stats_retention_days` 与
`sync.run_history_retention_days`
（见 [09-settings.md](09-settings.md)）。
它现在清同步日志、tombstone、可选历史版本、审计日志、进程错误日志、DAV 调试日志、
外部同步运行历史，**还不删** `job_queue` / `job_runs`。
