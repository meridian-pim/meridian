# Phase 3 · CardDAV

## 目标

Apple Contacts、KAddressBook、Android DAV 工具能添加账户并同步联系人；
自定义未知 vCard 字段不被洗掉；联系人标签与自定义字段的投影可用。

CardDAV 在结构上是 CalDAV 的同构问题，Phase 1/2 打好的 WebDAV 基础
（属性注册表、multistatus、sync-collection、写入管线）可以直接复用。
本阶段的真正难点在 vCard 本身的方言差异。

## 前置

Phase 2 全部完成。

## 任务

### 3.1 Address Book 集合

- [x] `addressbook-home-set` 发现（`PROPFIND /dav/principals/{user}/`）
- [x] `PROPFIND /dav/addressbooks/{user}/` `Depth: 1` 列出通讯录
- [x] 集合属性：`resourcetype`（`collection` + `addressbook`）、`displayname`、
      `addressbook-description`、`supported-address-data`、
      `max-resource-size`、`getctag`、`sync-token`
- [x] `MKCOL` + `extended-mkcol` 创建通讯录
- [x] `PROPPATCH` 支持 `displayname` / `addressbook-description`
- [x] 默认通讯录 `Contacts` 在用户初始化时创建

### 3.2 资源读写

- [x] `GET {res}.vcf` → 存储的 `raw_vcard`（可经版本转换 / Compat 投影），
      `Content-Type: text/vcard; charset=utf-8; version=3.0|4.0`
      （按 `address-data@version` / `Accept` / Apple profile / 存储 VERSION；不以 4.0 写死）
- [x] `PUT` 走 `ResourceService.put()`，复用全部前置条件与幂等逻辑
- [x] `PUT` 校验：`Content-Type`、单一 vCard、`UID` 存在、大小上限
- [x] `DELETE` 软删除
- [x] 大 vCard（含 base64 PHOTO，可能数百 KB）不触发大小上限；
      `max-resource-size` 默认 10 MiB，`.env.example` 注明头像不要把上限设太小

### 3.3 REPORT

- [x] `addressbook-multiget`
- [x] `addressbook-query`：`prop-filter` + `text-match` + `param-filter` +
      `is-not-defined`、`allof`/`anyof` 语义、`limit` + `nresults`
- [x] `address-data` 的 `prop` 部分检索（Apple 首次同步只要 `UID`/`FN`/`REV`，
      这条不做会导致首次同步拉取全部 PHOTO，非常慢）
- [x] `sync-collection` 复用 Phase 2 实现（无需重写）

### 3.4 vCard 方言处理

- [x] vCard 3.0 与 4.0 同时支持；按 `supported-address-data` 与客户端声明选择输出版本
- [x] `BDAY`：3.0 的 `YYYY-MM-DD` 与 4.0 的 `--MMDD`（无年份）都要正确解析
- [x] `ANNIVERSARY`（4.0）与 `X-ANNIVERSARY`（3.0 / Apple）互通
- [x] Apple 的 `item1.TEL` + `item1.X-ABLabel:_$!<Home>!$_` 分组标签解析与保留
- [x] Apple 的 `X-ABDATE` 自定义日期 → `contact_dates(kind='custom')`
- [x] 未识别的 `X-*` 属性与未知参数完整保留在 `raw_vcard`
- [x] `PHOTO` 内联 base64 与 URI 两种形式都保留；只投影 `has_photo` + `photo_hash`

### 3.5 联系人投影与自定义字段

- [x] `contact_index` 投影：姓名各部件、`sort_name`、组织、职位、备注
- [x] `contact_emails` / `contact_phones` / `contact_addresses` 投影，含 label 与 preferred
- [x] `contact_phones.value_digits` 归一化（去掉非数字），支持"后 8 位"匹配
- [x] `contact_dates` 投影（birthday / anniversary / custom，年份可空）
- [x] 自定义字段 → `custom_fields JSONB`
      （映射规则：非标准 `X-*` 与带自定义 `X-ABLabel` 的字段）
- [x] 联系人 `CATEGORIES` → `tags` / `resource_tags`（复用 Phase 0 的 tags 领域）
- [x] 联系人全文搜索的 `search_vector` 与 trgm 索引可用

### 3.6 Compat 视图

- [x] `/compat/addressbooks/...` 输出保守字段集
- [x] `formats/vcard/merge.py` 字段级合并；未暴露字段不丢失
- [x] 测试：Compat 往返后 `CATEGORIES`、自定义字段、PHOTO 均保留

### 3.7 真机联调

协议序列（发现、CRUD、query 部分检索、sync 删除、Compat 往返）由
`tests/dav/test_carddav_*.py` 覆盖。抓包命名约定见
`tests/fixtures/dav_requests/carddav/README.md`。下列真机项待人工，不标完成。

- [ ] macOS Contacts：添加账户、增删改查、分组标签、生日、自定义字段（真机待人工）
- [ ] iPhone / iPad 通讯录（真机待人工）
- [ ] KDE KAddressBook（真机待人工）
- [ ] Android DAV 工具（真机待人工）
- [ ] 抓包存入 `tests/fixtures/dav_requests/`，每个问题写回归测试（目录与命名已就绪；尚无真机样本）

## 交付物

```text
src/meridian/dav/carddav/**
src/meridian/domain/contacts/**（完整）
src/meridian/formats/vcard/**（完整）
tests/dav/test_carddav_*.py
tests/fixtures/vcf/**
```

## 验收标准

[产品定义](../00-product.md) 第四十节「CardDAV」全部满足：

1. Apple Contacts 可以添加账户。
2. 联系人正常增删改查。
3. 电话、邮箱、备注、生日正常。
4. 标签（`CATEGORIES`）不丢失。
5. 自定义未知 vCard 字段不会被服务器洗掉 —— 用一个含 10 个陌生 `X-*` 属性的 vCard
   经过"客户端同步 → 客户端修改姓名 → 回传"后，10 个属性全部还在。
6. 含 500 KB PHOTO 的联系人能同步。
7. 首次同步不会因为拉取全部 PHOTO 而超时（`address-data` 部分检索生效）。
8. `sync-collection` 在通讯录上正确工作（增量、删除通知）。

## 不做

Important Dates 生成（Phase 4）、联系人 Web UI（Phase 8）、
联系人去重与合并、CardDAV 分组作为独立集合（Apple 的 group vCard 只需保留原样）。
