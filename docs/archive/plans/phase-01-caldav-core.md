# Phase 1 · WebDAV + CalDAV Core

## 目标

Apple 与 KDE 客户端能添加账户、看到日历、完成日程与待办的增删改查。
本阶段只做**基础同步**（客户端每次拉全量），增量同步留到 Phase 2。

先让"账户能加上、事件能来回"跑通，这一步的信息量远大于继续在本地写测试。

## 前置

Phase 0 全部完成。

## 任务

### 1.1 DAV 基础设施

- [x] `dav/methods.py`：注册非标准 HTTP 方法
      （`PROPFIND` / `PROPPATCH` / `REPORT` / `MKCALENDAR` / `MKCOL` / `COPY` / `MOVE`）
- [x] `dav/webdav/xml.py`：命名空间注册表
      （`DAV:`、`urn:ietf:params:xml:ns:caldav`、`http://apple.com/ns/ical/`、
      `http://calendarserver.org/ns/`）+ lxml 构造与解析辅助
- [x] `dav/webdav/multistatus.py`：`207 Multi-Status` 构造器，正确分组 `200`/`404` propstat
- [x] `dav/webdav/props.py`：属性注册表 —— 每个属性登记
      名称、适用资源类型、是否可写、取值函数
- [x] `dav/webdav/depth.py`：`Depth` 头解析；`infinity` 返回
      `403 + DAV:propfind-finite-depth`
- [x] `dav/errors.py`：领域异常 → DAV 状态码 + 错误 XML
- [x] `dav/auth.py`：HTTP Basic 校验 `dav_credentials`；
      失败计数与限流；成功时更新 `last_used_at` / `last_user_agent`
- [x] 中间件：记录方法、路径、`Depth`、`User-Agent`、状态码、耗时到结构化日志

### 1.2 服务发现

- [x] `/.well-known/caldav` 与 `/.well-known/carddav` → **301** `/dav/`，
      **对所有 HTTP 方法生效**（Apple 会直接 PROPFIND 它）
- [x] `OPTIONS` 在根、集合、资源上都返回
      `DAV: 1, 2, 3, calendar-access, extended-mkcol` 与完整 `Allow`
- [x] `PROPFIND /dav/` → `current-user-principal`、`principal-URL`、`resourcetype`
- [x] `PROPFIND /dav/principals/{user}/` → `calendar-home-set`、
      `addressbook-home-set`、`calendar-user-address-set`、`displayname`、
      `principal-URL`、`supported-report-set`
- [x] `PROPFIND /dav/calendars/{user}/` `Depth: 1` → 列出所有 calendar collection
- [x] 完整发现链路的端到端测试：`/.well-known/caldav` → principal → home-set → collections

### 1.3 集合属性

- [x] `PROPFIND` 集合返回：`resourcetype`（`collection` + `calendar`）、
      `displayname`、`calendar-description`、`supported-calendar-component-set`、
      `supported-calendar-data`、`getctag`、`sync-token`（值先给当前 seq）、
      `current-user-privilege-set`、`owner`、`calendar-color`、`calendar-order`、
      `max-resource-size`
- [x] 只读集合（`external` / `generated`）的 `current-user-privilege-set`
      只含 `read` 类权限
- [x] `PROPPATCH`：`displayname` / `calendar-description` / `calendar-color` /
      `calendar-order` 可写；其它属性返回 `403 cannot-modify-protected-property`
- [x] `MKCALENDAR`（含 `extended-mkcol` 形式）创建集合；重复创建 → `405`
- [x] `DELETE` 集合 → 软删除集合及其全部资源，逐条写同步日志

### 1.4 资源读写

- [x] `GET {res}.ics` → 返回 `raw_data`，带 `ETag` 与
      `Content-Type: text/calendar; charset=utf-8; component=VEVENT`
- [x] `HEAD` 与 `GET` 头部一致
- [x] `GET` 支持 `If-None-Match` → `304`
- [x] `PUT` 走 `ResourceService.put()`，
      正确实现 `If-Match` / `If-None-Match` 前置条件（见
      [`05-core-mechanisms.md`](../../05-core-mechanisms.md) 第 1 节的表）
- [x] `PUT` 校验：`Content-Type`、单一 UID、组件类型在
      `supported-calendar-component-set` 内、大小上限 →
      `415` / `400` / `403 supported-calendar-data` / `507`
- [x] `PUT` 到只读集合 → `403`
- [x] `PUT` 响应带新 `ETag`；创建返回 `201`，更新返回 `204`
- [x] `DELETE` 走软删除，支持 `If-Match`
- [x] `PROPFIND` 资源返回 `getetag` / `getcontenttype` / `getcontentlength` /
      `getlastmodified` / `resourcetype`（空）
- [x] `PROPFIND` 集合 `Depth: 1` 列出全部存活资源（tombstone 不出现）

### 1.5 基础 REPORT

- [x] `calendar-multiget`：按 `D:href` 列表返回，缺失的 href 给 `404` propstat
- [x] `calendar-query` 最小可用版本：`comp-filter` VCALENDAR/VEVENT/VTODO +
      `time-range`（不含重复事件展开，Phase 2 补）
- [x] `calendar-data` 元素支持整体返回（`expand` / 部分检索留到 Phase 2）
- [x] 未支持的 REPORT → `403 supported-report`

### 1.6 真机联调

需真机与 HTTPS，待人工执行；1.1–1.5 的代码与协议测试不阻塞于此。

- [ ] HTTPS 可用（Caddy / Tailscale）
- [ ] macOS Calendar：添加账户、看到日历、建/改/删事件、建/改/删提醒事项
- [ ] iPhone / iPad：同上
- [ ] KDE KOrganizer：同上
- [ ] 抓取每个客户端的首次同步请求序列，存入 `tests/fixtures/dav_requests/`
- [ ] 为每个真机上发现的问题写回归测试

## 交付物

```text
src/meridian/dav/methods.py / auth.py / errors.py / router.py
src/meridian/dav/webdav/**
src/meridian/dav/caldav/**   discovery / collection / resource / report
tests/dav/**
tests/fixtures/dav_requests/**
```

## 已知缺口（不阻塞 1.1–1.5 合入）

- `COPY` / `MOVE` / 独立 `MKCOL` 方法名已登记，日历 URL 上尚未挂处理器；建集合走 `MKCALENDAR`（请求体也可为 `D:mkcol` XML）。
- `PUT` 取第一个 master UID，尚未拒绝同一 ICS 里多个 master。
- 验收标准 8（真机抓包回归）依赖 1.6，`tests/fixtures/dav_requests/` 目前只有 `.gitkeep`。

## 验收标准

1. macOS Calendar、iPhone、iPad、KOrganizer 四个客户端都能添加账户并看到默认日历。
2. 在客户端创建事件 → 服务器 `dav_resources` 有对应行，历史版本 = 1。
3. 在客户端修改事件 → 历史版本 = 2，ETag 变化。
4. 在客户端删除事件 → `deleted_at` 有值，客户端列表不再显示。
5. 客户端创建的提醒事项（VTODO）能同步。
6. 两个客户端同时改同一事件，后者收到 `412`（而不是静默覆盖）。
7. 客户端创建的事件里的 `X-APPLE-*` 属性在 `raw_data` 中完整保留。
8. `tests/dav` 全部通过，且至少包含 3 个来自真机抓包的回归用例。

## 不做

sync-collection / 增量同步、重复事件展开（`expand`）、`free-busy-query`、
Compat DAV、CardDAV、VALARM 的 UI 侧处理。
