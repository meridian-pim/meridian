# 13 · 待办排序、预设、widget 默认

范围：**大**。本批 1 条。Widget 看板皮肤是 [14](14-widget.md)，本批只让 widget **用同一套排序**。

主要文件：`TasksView.vue`、`grouping.ts`、新建 preset API + 表、`frontend` localStorage、`src/meridian/api/v1/widget.py`（任务排序）。

不要顺手改：widget 字号和三点菜单（14）、完成度控件（[08](08-progress-priority.md)）。

## 怎么修

**必须串行：**

1. 比较函数 + 浏览器里的当前排序配置（localStorage）。待办页能选键、能叠多键（优先级 → 开始 → 结束）。
2. 账号预设 CRUD（自己的表，不要塞进 `app_settings`，也不要违反「不做 user_settings 万金油」——一张 `task_sort_presets` 即可）。默认预设标记给 widget。
3. Widget `GET /widget/today` 的 tasks 按**账号默认预设**排；没有默认就维持现在的 due 排序。

1 做完再开 2，2 的 OpenAPI 生成后再开 3。子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 待办可排序、可高级多键、预设跟账号、当前配置跟浏览器

- **现象：** 待办按日期分组，组内没有用户可选的排序。Widget 任务顺序写死。
- **位置：** `grouping.ts` / `TasksView`；`widget.py` 的 `sort_key`。
- **思路：**
  - **排序配置（正在用的键列表、升/降、选中的预设 id）** → `localStorage`，跟浏览器。
  - **预设（名字 + 键列表）** → 跟账号。可新建、保存、选用。
  - **默认预设** → 跟账号，**给 widget 用**，不是给这台电脑的待办页强行覆盖（待办页仍用浏览器里那份配置；用户可以「选用」默认预设）。
  - 高级例：先优先级，同级开始时间，开始相同或空则结束时间。空值排最后（或最先，选定一种写进比较函数）。
  - 比较函数前后端各写一份会漂，抽一份规则 JSON：`[{field, dir}, …]`，TS 和 Python 按同一字段名解释。
  - 列表视图的「今天 / 逾期」分组先留着，规则作用在组内。
