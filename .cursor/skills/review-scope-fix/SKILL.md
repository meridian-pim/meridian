---
name: review-scope-fix
description: >-
  对用户指定范围先跑 Security Review 再跑 Bugbot，汇总报告并等待确认后，
  再分批并行修复、逐项提交。在用户调用 /review-scope-fix、引用本技能并指定范围，
  或要求「先审查再确认后修复」指定文件、目录、模块、整个仓库时使用。
  消息含独立词 auto 时：满 3 轮仍有问题或仅剩跳过项则默认跳过并结束，不再询问。
disable-model-invocation: true
---
# 分块审查后确认修复

用户引用本技能并指定范围后：自行或按用户要求拆成不同子代理、不同批次；
先走 `.cursor/skills/review-security-scope/SKILL.md`，再对**同一批范围**走
`.cursor/skills/review-bugbot-scope/SKILL.md`；列出报告；
**用户审查、确认后**再分别开多个子代理并行、分批修复这些问题；
修复不了的在独立临时文档中记录并跳过；后续扫描若再次出现相同项则忽略，不要反复修。修复后在子代理里提交，每个修复对应一个提交。

子代理全部使用 grok 4.6 extra hight fast（Task `model`: `cursor-grok-4.6-xhigh-fast`），
包括 `security-review`、`bugbot`、修复用的 `best-of-n-runner`。

未确认前禁止改代码、禁止 `git commit`。不要 push。消息含独立词 `auto` 时，第 4 步复查满 3 轮仍有新问题、或仅剩被跳过项：默认跳过并结束（保留已落到当前分支的 commit），不要问。

## 1. 拆范围

按 `review-security-scope` / `review-bugbot-scope` 的「范围解析」做，两轮审查用**同一套**范围：

1. 校验用户列出的路径存在。不存在就说明，不要猜
2. 列得合理：一项 = 一个子代理
3. 不合理（整仓一项、重叠、含糊如「后端」）：按 `api/`、`web/`、`admin-web/`、`desktop/`、`docs/`、根目录脚本与配置归类；先在回复里列出归类，再启动
4. 用户另给了拆法（例如只要 `api/app/services`）：照用户的拆，仍须真实、不重叠
5. 启动前粗估体量；单项超过约 50 文件或 5000 行时给出数字并提醒可能漏审，然后继续，不要擅自缩小

并行上限 4；超出分批，前一批全部返回后再发下一批。

## 2. 审查（先安全，后缺陷）

启动任何审查子代理前，先做 `.cursor/skills/pre-push-review/SKILL.md`「临时文件 / 开始前」。选 `stop` 则结束。

两轮都完整执行对应技能（提示词形状、重试、汇总表列）。额外要求：

- 每个审查子代理都加 `model: cursor-grok-4.6-xhigh-fast`
- 先跑完 **全部** Security Review 批次，再跑 Bugbot，不要交叉
- 本技能默认按**整文件**审用户指定范围（目录、模块、已完成部分），不要只靠相对 merge-base 的 diff。仅当用户明确只要未提交改动或只要分支 diff 时，才改用 `uncommitted changes` / 纯 `branch changes`。
  - Bugbot：必须 `Diff: natural language`，用 `Change Description` 列出范围内文件，并在 `Custom Instructions` 写明审查整份文件而非仅改动。
  - Security：子代理无 `natural language`，`Diff` 仍给 `branch changes` 或（用户只要未提交时）`uncommitted changes`；`Custom Instructions` 必须追加 `Review these files in full, not only the changed lines.`，并告诉用户这是接口限制。该范围相对 merge-base 无 diff、或子代理只回报「无 diff 可审」时：**该范围安全审查算未通过**，禁止写成 `found no issues`。仍须带着整文件指示跑完；报告里标明覆盖失败。没有用户对该范围明确 skip_commit 之前，不要把它当作已审完。

某一范围审查失败（含 Security「无 diff 可审」、子代理没产出结论）：按该技能重试一次；仍失败则在报告里标明该范围没跑成，继续其他范围。没跑成的范围不能当成通过。

## 3. 列出报告后停下

开始前按 `.cursor/skills/pre-push-review/SKILL.md` 的「临时文件 / 开始前」处理 `TMP_*UNFIXED*.md`：无实质内容则忽略（能删则删）；有实质内容则核对是否已解决，未解决则摘要并问覆盖 / 追加 / 停止（`auto` 默认追加）。选停止则本技能结束、不要改代码。已忽略集合与匹配规则同该节。

先安全、后缺陷，各给范围状态行。有**新**问题则各一张表，列正好是
`Severity | Location (file:line) | Finding`，按严重程度降序。
某范围 Security 为「无 diff 可审」或覆盖失败：状态写成未通过，不要与「无问题」混写。

两轮都有同一处问题时，在表下用一行注明「重复」，修复阶段只做一次。

每一轮审查结束按 pre-push-review「审查摘要」在聊天里写几行（不要为此建文件）。

然后**明确请用户审查并确认要修哪些**。没有「确认 / 修 / 按报告修 / 指定要修的条目」之前不要进入第 4 步。`auto` 且用户未另指定要修哪些：把表里的新问题都当作待修。

用户只确认一部分：只修那一部分；未确认的写入已忽略集合。

## 4. 确认后修复

分别开多个子代理并行、分批修复这些问题；修复不了的写入已忽略集合和临时文档并跳过，后续扫描再出现则忽略；
修复后在子代理里提交，每个修复对应一个提交。

### 拆修复任务

- 按**文件**分组：同一文件的多项 = 一个子代理、连续多次 commit
- 不同文件且无依赖：可并行
- 一项跨两个模块：两次 commit（每模块一次），仍由同一子代理按顺序做
- 并行上限 4；超出分批。下一批必须等上一批全部返回、该批 commit 已 cherry-pick 到主仓库当前分支、**且该批第 4 步复查与相关测试已通过或已选 skip_commit** 之后再发；不要与上一批交叉启动

### 子代理

- `subagent_type: best-of-n-runner`（独立 worktree + 分支，避免并行抢同一工作区）。每一批的 worktree 必须基于主仓库**当时已 pick 完的 HEAD** 创建，不要基于缺前批提交的旧基线
- `model: cursor-grok-4.6-xhigh-fast`
- `run_in_background: false`
- 禁止在主仓库当前分支（如 `dev`）上直接 commit；必须新分支
- 禁止 push、`--no-verify`、amend、改 git config
- 提交：Angular + 中文，HEREDOC；只暂存该修复相关文件
- 提示词写清：问题、文件、修法边界、测试命令、commit 标题；修不了则 `UNFIXED: 原因` 且不提交，不要臆造产品行为

### 主会话收口

1. 每一批子代理全部返回后，立刻把该批隔离分支的 commit **cherry-pick** 到用户当前分支，保持「一项一提交」。pick **之前**先记下当前分支 `HEAD` 为 `pre_pick`。确认该批都落到当前 HEAD 后，先做第 4 步复查；**复查通过或已选 skip_commit 之前，禁止启动下一批**。
   - 同一隔离分支上有多次 commit 时，按该分支 **从旧到新** 的提交顺序依次 pick，不要逆序。
   - 不同隔离分支可按批次返回顺序处理，但同一文件的修复必须先 pick 完该文件所属分支上更早的提交，再 pick 后续提交；不要把不同分支的同文件提交交错到依赖颠倒。
2. 同文件冲突由主会话解决：
   - 若 `git status` 仍显示 cherry-pick 进行中（存在 `.git/CHERRY_PICK_HEAD`）：解决冲突后只允许 `git cherry-pick --continue`，禁止另开一次 `git commit`。
   - 仅当已 `git cherry-pick --abort`、工作区不再处于 cherry-pick 状态时，才允许用新 commit 收口已手工合并的内容。
   - 不要 `--amend` 别人的提交。
3. worktree / 临时分支按**批次**删，不要等全部批次结束才一次性清，也不要在该批第 4 步完成前删。
   - 该批第 4 步复查与相关测试已通过或已选 skip_commit：可以立刻删**这一批**的 worktree 与临时分支。
   - 任一次 pick 失败、被跳过、冲突未解决、或复查未完成：保留该隔离分支与 worktree，不要删；在回复里写明哪几个 commit 还在哪条分支上。
   - 用户明确放弃某项修复后，才可删该项对应的 worktree / 临时分支。
   - 全部批次收口后，清掉仍留着的、已无用的隔离 worktree。
4. 每一批 cherry-pick 落到当前 HEAD 后、启动下一批或删除该批 worktree **之前**，必须再并行跑一轮 Security Review 与 Bugbot。
   - **区间只在这里取值，不要重记 `pre_pick`**：沿用第 1 步 pick 之前记下的 `pre_pick`；此刻的 `HEAD` 才是 `post_pick`。若漏记了 `pre_pick`，用 `git reflog` / 隔离分支 pick 前的父提交找回，禁止把当前 `HEAD` 当成 `pre_pick`。
   - 复查用 `git diff --name-only pre_pick..post_pick` 得到本批路径，以及 `git log --oneline pre_pick..post_pick` 得到**当前分支上的新 SHA**（不要用隔离分支上的旧 SHA）。`pre_pick..post_pick` 为空则本批复查未覆盖任何提交，算未通过。
   - 主会话 cherry-pick / `--continue` 同样禁止 `--no-verify`、`--no-gpg-sign`、amend。
   - Bugbot：`Diff: natural language`，`Change Description` 只列上述本批路径（按当前工作区文件内容），`Custom Instructions` 只审这些路径。
   - Security：无 `natural language`。`Diff` 用 `branch changes`；`Custom Instructions` 只列本批路径，追加整文件审，并写明只关注 `pre_pick..post_pick` 引入的改动。不要指望子代理按 SHA 过滤 diff。
   - 复查 finding 必须用 `git diff pre_pick..post_pick` 核对：Location 落在该 diff 内、且不在已忽略集合里的才进入本批修复循环。同路径但属于更早提交的 finding、或与已忽略集合匹配的项只汇报（可选），不自动修。
   - 不要用 `uncommitted changes` 做本步（工作区通常是干净的，会空 diff）。仅当本批路径上仍有未提交 hunk 时，才对那些 hunk 额外用 `uncommitted changes` 再审一次。
   - **fail-closed 与 §2 相同**：Security 回报「无 diff 可审」、没产出结论、或 `pre_pick..post_pick` 非空却写成 `found no issues`，该批复查算未通过，禁止当通过。按该技能重试一次；仍失败则停下来说明。
   - 有可行动的**新**问题（属于本批 diff）：按本节再开修复子代理 → cherry-pick → 再复查，最多 3 轮（含本轮首次复查）。仍有新问题，或已经有被跳过项：询问模式用 AskQuestion（`continue` 继续扫描 / `skip_commit` 跳过并结束 / `abort` 取消后续提交）；`auto` 默认 `skip_commit`。选 `continue` 再跑一轮后若仍有新问题或被跳过项，再问（`auto` 不再 continue）。
   - `skip_commit`：把剩余新问题写入已忽略集合，保留已落到当前分支的 commit，不要 push，该批收口完成。`abort`：停止后续修复与提交；已落到当前分支的 commit 保留，不要 push。
   - 两侧都无本批新问题（且未触发上面的 fail-closed）、或已选 `skip_commit` 后，在主工作区跑能跑的相关测试；测试失败则修合并问题，不要进入下一批、不要删该批 worktree。
   - 复查通过（或 skip_commit）且测试通过后，才算该批收口完成，才可启动下一批或删该批 worktree。

### 临时文档

按 `.cursor/skills/pre-push-review/SKILL.md` 的「临时文件」。无实质跳过/未修复项则不要创建、已有无实质内容的则删除。有实质项才写 `TMP_REVIEW_UNFIXED.md`，不要 git add。覆盖或追加听开始前用户的选择。

## 5. 收尾回复

先输出审查摘要（pre-push-review 那几行）。然后：

- 修了哪些（commit 主题 ↔ 原 finding）
- 跳过了哪些；仅当 TMP 仍有**实质内容**时列出路径（未提交）。无实质内容不要留文件
- 当前分支相对远端领先多少；**未 push**
- 第 4 节的 cherry-pick 后复查是必做步骤。收尾后不要再主动开一轮**整范围**审查，除非用户要求
