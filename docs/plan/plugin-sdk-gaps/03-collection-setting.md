# 03 · 设置项能引用当前用户的集合

状态：已完成

范围：**中**（描述符类型 + 一行 UI，不新建集合服务）。本批 2 条。

主要文件：`src/meridian/core/settings_registry.py`、`src/meridian/domain/plugin_settings/service.py`、`src/meridian/api/schemas/plugins.py`、`src/meridian/api/v1/admin_plugins.py`、`frontend/src/components/admin/SettingRow.vue`、`frontend/src/components/plugins/pluginSettings.ts`、`frontend/src/components/form/CollectionPicker.vue`（复用，尽量不改）、`frontend/src/api/collections.ts`。

不要顺手改：[04](04-credential-settings.md) 加密、[05](05-job-schedule-from-settings.md) 调度、主 `REGISTRY` 里的系统设置项、新的 collection REST。

## 怎么做

**先后端类型，再前端选择+新建。** 可同一子代理连续做；不要拆两路同时改 `SettingDescriptor`。

1. （须串行）`SettingType` 增加集合类型 + 描述符 `collection_kind`；PATCH 校验当前用户拥有该 id。完成前不要改 Vue。
2. （须串行，等第 1 步）`SettingRow` 对集合类型用 `CollectionPicker`；旁边新建，建完把返回的 id 写进这项。
3. 子代理 `model`：**`kimi-k2.7-code`**。不要新建第二套设置注册表。不要新 collection API。改了 OpenAPI 就 `make gen-types`（或仓库里同等命令）。

做完：写设置服务测（别人的 collection id 拒绝；本用户的接受）。前端测或组件测能选、能新建回填。**不在本地跑测试。** 子代理不要 commit。

---

## 描述符类型：当前用户的日历 / 通讯录

- **目标：** 插件用户设置可以声明「这是当前用户的一个日历」或「一个通讯录」。存的是 collection id（int）。GET 带上 kind，前端才知道渲染下拉而不是数字框。手填仍可以，但 PATCH 必须校验该 id 属于当前用户且 kind 匹配。
- **位置：** `SettingType` 现有 `bool/int/str/json`。`SettingDescriptor` 加可选 `collection_kind: Literal["calendar","addressbook"] | None`（仅集合类型有值）。`PluginSettingEntry` / `PluginSettingOut` 把 kind 透出。`PluginSettingsService.patch_user`（管理侧一般不选「当前用户集合」；若 admin 描述符也用此类型，按操作用户校验）。`CollectionService.get_owned` / `list_calendars` / `list_addressbooks` 已有。
- **思路：** 值仍是 int，不要存 slug。不要把集合类型加进主系统 `REGISTRY` 的产品旋钮。coerce 时 kind 缺失或类型不匹配导入期/登记期就炸。

---

## 旁边能新建，建完回填 id

- **目标：** 选目标集合的插件不用先去日历页建好再回来手填 id。设置行里能选已有集合，也能新建一个，创建成功后 id 写入该项并保存。
- **位置：** `SettingRow.vue` 现只做 bool / choices / 文本。`CollectionPicker.vue` 已按 kind 拉 `fetchCalendars` / `fetchAddressbooks`，`v-model` 是 collection id。新建对话框模式抄 `CalendarsView.vue` / `AddressbooksView.vue` 的 `createCalendar` / `createAddressbook`。`PluginSettingsForm.vue` / `usePluginSettings.ts` 已负责 PATCH。
- **思路：** 复用 picker + 已有 POST `/calendars`、`/addressbooks`。同步目标经常是插件自己建的 generated 日历，picker 要能列出只读/generated（`mode=filter` 或 `allowReadonlyCalendars`），不要只给 local 可写。不要在 PATCH 里由后端偷偷建集合。不要改 picker 的事件/联系人编辑用途，除非加可选 prop。
