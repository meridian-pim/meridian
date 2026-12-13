# 06 · 集合设置：只选可写，以及随另一项显隐

状态：已完成

范围：**中**（描述符两面旗标 + 设置 UI；不改插件业务）。本批 2 条。

主要文件：`src/meridian/core/settings_registry.py`、`src/meridian/domain/plugin_settings/service.py`、`src/meridian/api/schemas/plugins.py`、`frontend/src/components/admin/SettingRow.vue`、`frontend/src/components/form/CollectionPicker.vue`、插件设置表单相关 ts。

不要顺手改：[03](03-collection-setting.md) 已落地的 kind 校验、[04](04-credential-settings.md) 加密、一等 `REGISTRY`、插件自己建 generated 日历的 SDK（`PluginCollections.create(writable=…)` 已有）。

## 怎么做

**先可写过滤，再显隐。** 须串行，抢同一套设置描述符和 `SettingRow`。

1. （须串行）`COLLECTION` 描述符能声明「只许选当前用户的可写集合」；PATCH 拒绝 generated / 只读；picker 列表不含它们。完成前不要做显隐。
2. （须串行，等第 1 步）用户设置项能声明依赖另一项（同插件 name）：例如某 bool 为真才渲染 COLLECTION，为假才渲染 STR。
3. 子代理 `model`：**`kimi-k2.7-code`**。不要给插件单独做 Vue 页。不要把插件键写进主 `REGISTRY`。

做完：测「writable_only 时别人的 generated id 拒绝、本用户 local 接受」；测 picker 不出现 `source_type=generated`。测依赖项切换后面几项显示/隐藏。**不在本地跑测试。** 子代理不要 commit。

---

## COLLECTION 只许选可写（local）日历 / 通讯录

- **目标：** 同步进「用户自己改」的日历时，下拉**不能**出现 generated / 只读集合；PATCH 同样拒绝。03 当时为了同步目标列出 generated，那条路径仍要能用（默认不过滤）。插件用描述符旗标二选一。
- **位置：** `SettingDescriptor`；`PluginSettingEntry` / OpenAPI 透出给前端。`CollectionPicker` / `SettingRow` 对集合类型。`PluginSettingsService.patch_user` 已有 `get_owned`，还要看 `source_type == local`（或宿主现有 `writable` 语义，与日历页「可写」一致，不要自创第三套）。
- **思路：** 加可选字段，例如 `collection_writable_only: bool = False`。`True` 时列表与 PATCH 都只要可写。`False` 保持 03 行为（可含 generated）。不要改 `PluginHost.events` 写入通道。插件「填名字 → 自己 `create(writable=False)`」不走 picker，不在本条做。

---

## 设置项随同插件另一项显隐（或换控件）

- **目标：** 用户打开「写入可写日历」时看到三个日历选择器（可写过滤）；关掉时看到三个名字输入（空名字 = 该类型不同步）。宿主按描述符渲染，插件不交 Vue。
- **位置：** `SettingDescriptor` 可选依赖，例如 `visible_when_key` + `visible_when_equals`（bool/str/int 与当前**已保存或表单中**的同插件用户设置比较）。`SettingRow` / 插件设置表按 GET 回来的描述符决定画不画。PATCH 对隐藏项：保持原值或按产品只改可见项（不要把隐藏的 COLLECTION 清成非法值除非用户显式清空）。
- **思路：** 只做「显示/不显示」，不要做任意表达式引擎。依赖的键必须是同一插件已登记的用户设置。管理侧若也要用，同样规则。空 STR / COLLECTION 默认 `0` 表示「这类不同步」是插件约定，宿主只要允许空/0。不要在 PATCH 里替插件建日历。
