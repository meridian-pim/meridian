# 0005 · Highlights 逐年物化，取代一条 YEARLY RRULE

- 状态：已采纳
- 日期：2026-08-17

## 背景

原 Phase 4 计划把每个联系人日期变成一条 `RRULE:FREQ=YEARLY` 的全天事件，
放进只读集合 `Important Dates`，`DESCRIPTION` 写「生于 1998（今年 28 岁）」。

两条问题：

1. **一条重复事件只有一个 body**，但年龄是每次发生才成立的信息。
   翻到 2027 年那次仍写着 28，是错的。若每年重写 DESCRIPTION，又会给
   每个有年份的联系人推高一次 sync-token。
2. **集合名字写死「生日」**。系统之后还会有别的派生条目，不应再开一个日历。

备选的「虚拟集合、PROPFIND 时现算」会绕开已有的 ETag、`collection_changes`、
occurrence 索引，等于重写一套同步。

## 决策

1. 集合改名为 **Highlights**（slug `highlights`），作为所有 `source_type=generated`
   内容的容器，`supported_components = {VEVENT, VTODO}`。
2. **每年一条独立 VEVENT**，年龄写进当年 `SUMMARY`（`🎂 Alice 15 岁生日`）。
   无年份不写年龄。UID 带年份：`birthday-{contact_uid}-{year}`。
3. 生成窗口可配（默认过去 1 年 + 未来 5 年），对账求差集：缺失则 put，
   滑出窗口则**硬删除**并写 `collection_changes(delete)`。派生数据只读可重算，
   不保留墓碑。
4. 2 月 29 日在非闰年落到 2 月 28 日。
5. 无年份占位年用 Apple 的 **1604**；解析必须认 `X-APPLE-OMIT-YEAR`。

派生写入仍走 `ResourceService.put/delete`，仅系统通道
（`actor_type=system` + `source=job`）可写 generated 集合。

## 否决的方案

**A. 一条 YEARLY RRULE + DESCRIPTION 写年龄**
年龄与重复体矛盾；每年重写破坏幂等。否决。

**B. YEARLY RRULE，SUMMARY/DESCRIPTION 都不写年龄**
实现更简单且内容永久稳定，但 iPhone 月视图看不到「15 岁」——
日历客户端不会去 join 通讯录。否决。

**C. 虚拟集合，不落 `.ics`**
时间范围查询、sync-collection、ctag 都要另写。改个电话号码还会让
整本生日日历的 ctag 变化。否决。

**D. 软删除滑出窗口的事件**
集合会堆 tombstone；派生数据没有「用户修改」需要保留。硬删除 + 同步日志足够。

## 后果

**好的：**

- 每条事件内容不再随时间漂移，稳态对账是 0 次写入。
- 不需要 RRULE 展开；窗口内每条事件对应一行 `calendar_occurrences`。
- 2 月 29 日策略由我们显式决定，不交给 dateutil。

**代价：**

- 窗口之外看不到生日（默认未来 5 年；可在注册表加宽）。
- 每年窗口前移会产生「删一年、加一年」两次同步事件，量级可忽略。
- href 必须从 UID 做确定性哈希，不能用 UUID。

实现清单见 [phase-04b-highlights.md](../archive/plans/phase-04b-highlights.md)。
