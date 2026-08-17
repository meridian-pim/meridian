# Phase 4 · Important Dates

**里程碑 M2 —— 联系人可用。**

## 目标

联系人的生日、纪念日、自定义重要日期自动出现在一个只读的、系统生成的
`Important Dates` 日历里，并通过 CalDAV 同步到所有客户端。
联系人日期变更时更新同一个事件，绝不重复生成。

这是本项目"日历 + 联系人统一数据层"最直接的体现：数据只填一次，两个视图都能用。

## 前置

Phase 3 全部完成。

## 任务

### 4.1 生成规则

- [ ] `domain/important_dates/service.py`：从 `contact_dates` 派生日历事件
- [ ] 确定性 UID，保证幂等：

```text
birthday-{contact_uid}
anniversary-{contact_uid}
customdate-{contact_uid}-{slug(label)}
```

- [ ] 事件内容：
      - [ ] `SUMMARY` 带前缀：`🎂 Alice Birthday` / `💍 Alice Anniversary` / `📌 {label}`
      - [ ] 全天事件（`DTSTART;VALUE=DATE`），排他 `DTEND`
      - [ ] `RRULE:FREQ=YEARLY`
      - [ ] `CATEGORIES` 继承联系人标签 + 一个固定的类型标签
      - [ ] `X-MERIDIAN-CONTACT-UID` 指回联系人，便于 UI 跳转
      - [ ] 有年份时在 `DESCRIPTION` 里写出"生于 1998（今年 28 岁）"这类信息
- [ ] 无年份日期（vCard `--MMDD`）：用一个占位年份 + `RRULE:FREQ=YEARLY`，
      不在 `DESCRIPTION` 里编造年龄
- [ ] 2 月 29 日的处理策略明确写入代码注释（`RRULE` 按 `BYMONTHDAY=29` 会跳过非闰年，
      这是可接受行为，需在测试里锁定）

### 4.2 集合与只读约束

- [ ] 用户初始化时创建 `important-dates` 集合，
      `source_type = 'generated'`，`supported_components = {VEVENT}`
- [ ] 该集合在 DAV / REST / MCP / Web UI 全部只读；
      `PUT` / `DELETE` / `PROPPATCH`（除 color/order）→ `403`
- [ ] `current-user-privilege-set` 只含读权限
- [ ] 生成的资源 `source_type = 'generated'`，
      `generated_from_id` 指向联系人资源，`generated_kind` 记录类型

### 4.3 增量重算

- [ ] `ResourceService` 写入联系人成功后，登记"重算该联系人的 important dates"副作用
      （事务提交后执行，避免长事务）
- [ ] 重算逻辑：
      - [ ] 目标日期集合 vs 现有生成资源集合做差集
      - [ ] 新增 → `put`（走完整管线，有历史与同步日志）
      - [ ] 变更 → `put`（内容不变则幂等短路，不推高 sync-token）
      - [ ] 消失 → `delete`（软删除）
- [ ] 联系人被删除 → 其派生事件一并软删除
- [ ] 联系人被恢复 → 派生事件重新生成
- [ ] `jobs/tasks/important_dates.py`：每日全量对账一次，兜底修复漂移
- [ ] `meridian reindex --important-dates` 可手动重建

### 4.4 测试

- [ ] 幂等：连续重算 5 次，`sync_seq` 只在第一次变化
- [ ] 改联系人生日 → 同一个事件被更新（UID 不变），不产生第二个事件
- [ ] 删除联系人生日字段 → 事件被软删除
- [ ] 改联系人姓名 → 事件 `SUMMARY` 更新
- [ ] 无年份生日正确生成年度重复事件
- [ ] 只读约束：任何入口写入 generated 集合都被拒绝
- [ ] 真机：iPhone 上能看到 `Important Dates` 日历且无法编辑

## 交付物

```text
src/meridian/domain/important_dates/**
src/meridian/jobs/tasks/important_dates.py
tests/integration/test_important_dates.py
```

## 验收标准

1. 在 Apple Contacts 里给联系人填生日 → 几秒内 iPhone 日历出现 `🎂` 事件。
2. 修改该生日 → 事件更新，日历里仍只有一个该联系人的生日事件。
3. 删除生日 → 事件消失。
4. `Important Dates` 日历在所有客户端表现为只读，尝试编辑被拒绝。
5. 重复执行对账任务不产生任何同步事件（幂等）。
6. 100 个联系人的重算在 2 秒内完成。

## 不做

农历生日、提前 N 天提醒（VALARM 可作为可选配置项，但不作为验收条件）、
Web UI 展示（Phase 8/10）。
