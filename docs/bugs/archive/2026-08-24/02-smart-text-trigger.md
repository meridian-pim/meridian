# 02 · 标题里 `#` / `@` 中间打不出来

范围：**中**（一个输入组件）。本批 1 条。

主要文件：`SmartTextInput.vue`、`SmartTextInput.spec.ts`。

不要顺手改：`#` 选中后从正文移除（[18 归档 · 按设计](archive/2026-08-21/18-by-design.md)）、`@显示名 (type.id.id)` 存储格式。TimerBar 自己那套 `#` 过滤不要在这批重写。

## 怎么修

单文件，**不必拆子代理**。补三个失败夹具再改 `detectTrigger` / `dismissedTriggerKey`。

---

## 井号和艾特只在开头稳，中间和取消后再打会挂

- **现象：** `#` / `@` 基本只能当第一个字用；夹在句子中间有时没有建议。输入 `#` 后按右方向键（设计里叫 ArrowRight，用户说的「右键」）取消，再输入建议不再出现。`@` 同样。
- **位置：** `detectTrigger`：`/(?:^|\s)#([^\s#@]*)$/u` 和同样的 `@`。必须行首或空白后面。中文「会议#标签」没有空格就不触发。ArrowRight 只写 `dismissedTriggerKey`（`kind:start`），**从未清掉**；`suggestions` 在 key 相同时空列表。Esc / 关 Popover 只 `active=null`，不清 dismissed。同一 `start` 再打 `#`/`@` 一直没列表，直到组件重挂。
- **思路：** 光标前最近一段以 `#` / `@` 开头就触发，不要强制空白。ArrowRight 仍表示「这次当原文」（§10.2a）。**`detectTrigger` 为 null 时清掉 `dismissedTriggerKey`**。夹具：CJK 中间 `#`、ArrowRight 后再打、删掉重打同一位置。现有 spec 只测了空串开头。
