---
name: review-bugbot-scope
description: >-
  用 Bugbot 子代理审查用户指定范围，而不只是 diff。
  在用户调用 /review-bugbot-scope，或要求分析指定文件、目录、模块、整个代码库，
  或要求强制覆盖默认审查规则时使用。范围有多项时并行开多个子代理。
---

# Review Bugbot（自定义范围）

`.cursor/skills/review-bugbot/SKILL.md` 只审 diff。这份允许用户强制指定审查范围与规则，并对多个范围并行开子代理。

## 何时用这份

- 用户点名 `/review-bugbot-scope`
- 用户指定了范围：具体文件、目录、模块、整个仓库
- 用户要求覆盖默认行为：全文件分析、指定 diff 模式、指定 base 分支、指定关注点

用户既没指定范围也没要求覆盖：按 `.cursor/skills/review-bugbot/SKILL.md` 走，不要自行扩大范围。

## 范围解析

1. 取用户列出的项，逐项校验路径存在（Glob 或 `ls`）。不存在就直接说明，不要猜
2. 用户列得合理就照用，一项 = 一个子代理。合理指：每项指向真实路径、彼此不重叠、单项不至于覆盖整个仓库
3. 不合理就按仓库模块自动归类，一类一个子代理：`api/`、`web/`、`admin-web/`、`desktop/`、`docs/`、根目录脚本与配置。不合理包括互相重叠、粒度过粗（如整仓一项）、表述含糊（如「后端」）
4. 自动归类时，先在回复里列出归类结果，再启动
5. 范围只有一项：只开一个子代理

## 覆盖规则

用户没说的沿用默认；说了就按用户说的：

- 默认 `Diff: branch changes`；用户只要未提交改动 → `uncommitted changes`
- 全文件分析（不只看改动）→ `Diff: natural language`，用 `Change Description` 列出范围内文件，并在 `Custom Instructions` 写明审查整份文件而非仅改动
- 用户指定对比基线 → 加 `Base Branch`
- 用户指定关注点（如只看并发、只看鉴权）→ 写进 `Custom Instructions`

## 体量警告

启动前粗估每个子代理的范围规模（文件数、总行数，例如 `git ls-files <path> | wc -l`、`wc -l`）。单个范围超过约 50 个文件或 5000 行时，在回复里给出数字并提醒可能漏审或耗时较长，然后继续。不要因体量停下，也不要擅自缩小范围。

## 并行启动

一条消息里同时发起，每个子代理：`run_in_background: false`、`description: "Bugbot"`、`subagent_type: "bugbot"`。

并行上限 4 个；超出分批，前一批全部返回后再发下一批。

每个子代理一份提示词，`Full Repository Path` 都是仓库根，范围写进 `Custom Instructions`：

```text
Full Repository Path: <absolute repository path>
Diff: <branch changes | uncommitted changes | natural language>
Base Branch: <仅在用户指定了对比基线时>
Change Description: <仅当 Diff 是 natural language>
Custom Instructions: Only review these paths; ignore everything else: <该子代理的范围>
```

全文件分析时，`Custom Instructions` 追加：`Review these files in full, not only the changed lines.`

`Change Description` 一个文件一块：`<path> (added|modified|deleted|renamed)` 或全文件分析时的 `<path> (full review)`，下面用要点写内容，行号可选：

```text
api/app/services/realtime_hub.py (full review):
- 常驻连接注册表与广播入口，关注并发与连接泄漏
- publish() (L40-90) 向订阅者扇出事件

api/app/api/ws/exam_monitor.py (full review):
- 监考 WebSocket 端点，关注鉴权与异常处理
```

## 失败重试

同 `.cursor/skills/review-bugbot/SKILL.md`：调用形状错 → 改正后立刻重试一次；算不出 diff → 换 `Diff: natural language` 加 `Change Description` 重试一次；其他失败 → 原提示词重试一次；仍失败则停止，说明简短错误，不要反复重试。

单个子代理失败不影响其他范围：照常汇总已完成的结果，并说明哪个范围没跑成。

## 汇总

- 每个范围一行状态，如 `api/：Bugbot found 3 findings` / `web/：Bugbot found no bugs`
- 有问题：所有范围合成一张表，按严重程度降序，列正好是 `Severity | Location (file:line) | Finding`，位置写成 `file:line`
- 全部范围都没问题：给一行总状态
- 某个范围无 diff 可审：一句话说明
- 开始前按 `.cursor/skills/pre-push-review/SKILL.md`「临时文件」处理 `TMP_*UNFIXED*.md`（无实质内容忽略；有未解决则问覆盖/追加/停止，`auto` 默认追加）
- 本轮结束在聊天写审查摘要（同 pre-push-review「审查摘要」），不要为此建文件。无实质跳过项则不要写 TMP

除用户明确要求，或 `.cursor/skills/review-scope-fix/SKILL.md` 正在驱动修复循环，否则不要动手修复、不要自动重跑。提交并推送不再调用本技能。
