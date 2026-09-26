---
name: commit-and-push
description: >-
  先按范围调用 review-security-scope 做提交前审查，再按本会话改动提交并推送。
  不在本地跑测试；push 后等云端 CI。用户声明不需要审查、或本会话审查已收口（如 plan-executor 第 5 步）则跳过提交前审查。
  只处理本会话改过的文件；本会话未改或第一条消息就触发则提交全部。多项独立更改审查后各做一次 commit。
  在用户调用 commit-and-push、commit and push、提交并推送，
  或出现 Execute the selected diff-tab commit-and-push action 时使用。
  消息含独立词 auto 时不询问、满 3 轮仍有问题或仅剩跳过项则跳过并提交。
---

# Commit and Push

先判定提交范围。满足下面任一则**跳过** [pre-push-review](../pre-push-review/SKILL.md)，直接提交并推送：

- 用户已声明不需要审查（见下「触发」）
- **本会话审查已收口**：同一会话里调用方（典型是 [plan-executor](../plan-executor/SKILL.md) 第 4–5 步）已经跑完回顾 + Bugbot + Security，问题已修干净或用户已对剩余项明确放行。不要再开一轮提交前 `review-security-scope`。

否则读并执行 pre-push-review（内部调用 [review-security-scope](../review-security-scope/SKILL.md)）。审查未通过前禁止 `git commit`、`git push`。

**禁止**用本地测试当门槛：不要跑 pytest / vitest / `make test` / 同类套件来决定能不能提交。测试只交给云端 CI。

## 触发

- 用户点名 `commit-and-push` / `commit and push` / `提交并推送`
- Diff 面板：`Execute the selected diff-tab commit-and-push action`
- 独立词 `auto`：走 pre-push-review 的自动修复循环；满 3 轮仍有问题或仅剩跳过项时默认跳过并提交
- 用户声明不需要审查（如「不需要审查」「跳过审查」「无需审查」「不用审查」「不要审查」「skip review」「no review」）：不跑审查，直接按范围提交并推送。不要把 `review` 当成普通英文词误匹配

## 提交范围

只处理本会话改动，不管其他会话或用户手动改的内容。

先列出本会话里 Agent 实际写过、改过、删过的路径（Write / StrReplace / EditNotebook / Delete，或本会话 Shell 改过的文件）。只读过的文件不算。

用**全部未提交改动**的情况（二选一即成立）：

- 本会话还没改过任何文件
- `commit-and-push` 出现在本会话第一条用户消息里（含 Diff 面板那句）

否则只暂存、审查、提交上面列出的本会话路径。其他脏文件原样留在工作区。

同一文件里既有本会话 hunk、又有其他来源 hunk 时：用非交互补丁只暂存本会话部分（例如滤出 hunk 后 `git apply --cached`）。不要用 `git add -p` / `git add -i`。分不开就 AskQuestion：`session` 只提交能分开的本会话部分 / `file` 整文件 / `skip` 跳过该文件。

## 顺序

1. 按上面判定范围；并行查看 `git status`、范围内的 `git diff`、`git log`
2. 把范围内的改动按相对独立的项分组（不同模块、不同功能、互不依赖的修复各算一项）
3. 未跳过审查：执行 pre-push-review，只审范围内的路径
4. 提交前处理临时文件（见下）。不要跑本地测试。
5. 审查通过或已跳过审查 / 已选跳过并提交后，每项独立更改单独一次 commit。说明用 Angular、中文、侧重 why。**审查有未修复项但用户强制提交**（`skip_commit`、满 3 轮后默认跳过、或用户声明跳过审查以外的强制放行）：在 **body** 里加一两行未修复摘要，例如 `未修复：切屏计数仍信客户端；入口票据仍接受 query。` 不要把 TMP 文件路径写进提交说明充数。
6. 每次 commit 用 HEREDOC，然后 `git status` 确认无关改动仍未暂存
7. 用户要求推送或这是 commit-and-push / Diff 面板动作时再 `git push`
8. **等云端 CI**（见下）
9. 收口：输出审查摘要（见 pre-push-review；本会话已收口而跳过提交前审查时，写明跳过原因）；若仍留着**有实质内容**的 `TMP_*UNFIXED*.md`，列路径并告诉用户；不要把它们提交上去。无实质内容的 TMP 应已删除。

## 等云端 CI

`git push` 之后必须等到这次推送对应的云端流水线结束，再结束本技能。不要用本地测试代替。

- 用 `glab ci status`（或当前远程等价命令）盯这次 SHA，直到 success / failed / canceled。
- 本仓库 `test` job 只在 **MR pipeline** 跑：推到功能分支后若没有 test 流水线，复用已有 MR 或建一个指向默认分支的 MR，再等那条 pipeline。不要为此在本地跑测试。
- CI 失败：修、再 commit、再 push、再等；不要改成在本地复跑同一套测试当验收。
- 纯文档、确认不会触发 test job 的改动：看一眼 pipeline 规则后若确实没 job，在收口里写明「无 CI job」，不要空等。

## 临时文件

审查或修复若在仓库里写了临时文件：规则见 [pre-push-review](../pre-push-review/SKILL.md)「临时文件」。无实质内容不要生成、已有则删；有实质内容才保留且不要 `git add`。永远不要把 `TMP_*UNFIXED*.md`、`.env`、`credentials.json` 纳入本次提交。

## 提交约束

- 不要改 git config；不要 `--force`、hard reset、`--no-verify`、`--no-gpg-sign`
- 不要 `git commit --amend`，除非用户明确要求且符合仓库 amend 条件
- 不要 `git rebase -i` / `git add -i`
- 不要提交 `.env`、`credentials.json` 等密钥
- 空变更不要空提交

```bash
git commit -m "$(cat <<'EOF'
<type>(<scope>): <subject>

<body>

未修复：<仅当审查未修完却强制提交时；一两句摘要>
EOF
)"
```
