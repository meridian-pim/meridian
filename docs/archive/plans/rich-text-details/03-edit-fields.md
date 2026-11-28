# 03 · 三个详情输入换上编辑器

状态：已完成

范围：**中**（三个表单文件不重叠，外加联系人 NOTE 停剥 `#tag`）。本批 4 条。

主要文件：`frontend/src/components/calendar/EventEditorFields.vue`、`frontend/src/components/tasks/TaskEditForm.vue`、`frontend/src/components/contacts/ContactForm.vue`、`src/meridian/domain/contacts/write.py`、相关 `__tests__` 与 `docs/05` 已在 01 改过的契约。

不要顺手改：[02](02-vditor-wrapper.md) 的封装实现、[04](04-view-render.md) 的查看组件、标题/姓名上的 `SmartTextInput`、`EventQuickAdd` / `TaskQuickAdd`、工时 `TimeRecordEditor.vue`、overlay 徽章与只读锁、冲突 stash 区（描述冲突继续展示源码字符串即可）。

## 怎么做

**四路并行**（文件不重叠）。创建后必须等齐；有在跑的子代理则先等待。子代理 `model`：**`cursor-grok-4.6-xhigh`**。

1. （可并行）`EventEditorFields.vue`：描述从 `SmartTextInput` `multiline` 换成 `MarkdownEditor`。
2. （可并行）`TaskEditForm.vue`：同上。
3. （可并行）`ContactForm.vue`：备注换成 `MarkdownEditor`，去掉备注上的 `selected-tags`。
4. （可并行）`prepare_contact_fields`：不再对 `notes` 调 `extract_hashtags`；FN 保持原样。

不要同时改 `LinkedText.vue`。若与 [04](04-view-render.md) 同一轮：本批四路先做完再开 04。

做完跑：`eventEditorFields`、`taskEditForm`、`contactEditor` 相关 Vitest；联系人写入/标签单测（`extract_hashtags` / `prepare_contact_fields`）。子代理不要 commit。

---

## 事件描述用 MarkdownEditor

- **目标：** 事件编辑「更多选项」里的描述是 Vditor（默认所见即所得，可切源码）；标题仍是 `SmartTextInput`。保存仍写 `description` 字符串。
- **位置：** `EventEditorFields.vue`；draft `EventEditorDraft.description`（`eventForm.ts`）形状不变；`eventEditorFields.spec.ts`。
- **思路：** 只换描述控件。`selected-tags` 不要再绑在描述上。`@` 回调接到现有搜索（与 `SmartTextInput` 同一套 `/api/v1/search`，禁止搜集合）。只读/overlay 的 `disabled` 跟现在走。不要改 `EventDetails.vue`（那是 04）。

---

## 待办描述用 MarkdownEditor

- **目标：** 待办编辑折叠区描述同上；标题仍智能文本。
- **位置：** `TaskEditForm.vue`、`patch.ts` 的 `description` 仍是 string；`taskEditForm.spec.ts`。
- **思路：** 与事件同一控件。不要改 `TaskDetailSummary.vue`、不要改快捷添加。

---

## 联系人备注用 MarkdownEditor

- **目标：** 备注可视化+源码编辑；姓名仍 `SmartTextInput` 抽 `#tag`。备注不再提供标签补全。
- **位置：** `ContactForm.vue`、`fields.ts` 的 `notes`；`contactEditor.spec.ts`。
- **思路：** 去掉备注 `selected-tags`。`@` 仍可插入。不要改 `ContactDetail.vue`、自定义字段、其它信息只读区。

---

## 联系人 NOTE 不再剥 #tag

- **目标：** 备注里的 `# 标题` / `#tag` 原样进 vCard `NOTE`；标签只从 FN 末尾和显式 `categories`/`tags` 来。
- **位置：** `src/meridian/domain/contacts/write.py` `prepare_contact_fields`；对应 unit tests（搜 `prepare_contact_fields` / notes hashtag）。REST/MCP `notes: str` 不变。
- **思路：** `if notes is not None: extract_hashtags(notes)` 删掉。不要改事件 DESCRIPTION（本来就不剥）。不要改 overlay `patch.description` 形状。不要动 CardDAV merge 的 `NOTE` 可写集。
