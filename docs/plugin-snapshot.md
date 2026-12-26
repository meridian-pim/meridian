# 插件快照对账

`meridian.plugins.snapshot.plan_snapshot` 根据 UID 计算创建、更新、删除计划，本身不读取或修改数据库。调用方负责拉取源数据、验证分页和字段、映射资源、查询已有数据，并在同一个事务中执行计划；任何一步失败时回滚，不应用部分计划。

`SnapshotScope` 包含插件 ID、用户 ID、目标集合 ID、数据流和源范围。分别从当前拉取结果和现有记录的可靠元数据构造两个范围；不能把未经核实的同一个范围赋给两边。源范围应区分账号、查询条件和覆盖窗口等会影响数据集合的因素，使用不含秘密的稳定标识。范围变化时先明确迁移或重新建立对账基线，不能将局部窗口当成全量来源删除窗口外记录。SDK 比较范围标识，不能自行证明远端确实返回了该范围的数据。

传入完整的 UID 可迭代对象，保留重复项供校验，不要先转成 `set` 或字典。源和现有 UID 必须属于指定的插件及数据流前缀，且两边各自不得重复；现有记录的读取还必须限定到授权用户和集合。插件负责保证前缀互不重叠并校验目标权限。

```python
from meridian.plugins.snapshot import SnapshotScope, plan_snapshot

scope = SnapshotScope(
    plugin_id="example",
    user_id=user_id,
    collection_id=collection_id,
    stream="tasks",
    source="account-1:all",
)
plan = plan_snapshot(
    source_uids,
    existing_uids,
    source_scope=scope,
    existing_scope=stored_scope,
    uid_prefix="example-task-",
    mode="full",
    complete=True,
)
# 按 plan.create、plan.update、plan.delete 调用宿主写入服务；统一提交。
```

仅当分页、响应、范围、字段映射等已全部验证时，才能标记 `complete=True` 并使用 `mode="full"`。完整模式默认拒绝空源；确定空源可信且允许删除时须显式传 `empty_source="allow"`。删除默认同时受数量上限 100 和已有记录比例上限 0.5 约束；每次调用可按业务调整 `max_delete_count` 和 `max_delete_fraction`。允许空源不自动放宽删除限额，预期清空时需同时明确设置限额。任何限额失败都会拒绝整个计划。

`mode="incremental"` 可接收不完整源，仅创建或更新，不删除缺失项；空增量是无操作。显式失效或删除事件需要由插件根据自身协议单独处理。该接口不负责并发锁、数据版本控制或拉取远端快照的原子性：调用方应防止旧计划覆盖较新的同步，并避免跨请求数据变动导致错误删除。不要在错误日志中记录源内容或凭据。
