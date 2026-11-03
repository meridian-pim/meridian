---
name: review
description: >-
  提供代码审查类型选择入口，可选择 Bugbot 或安全审查。仅由用户显式调用。
disable-model-invocation: true
---
# Review

Commit-and-push / 提交并推送不要走这份；去 `.agents/skills/pre-push-review/SKILL.md`（调用 `review-security-scope`）。

Ask the user which review to run with the AskQuestion tool. If the AskQuestion tool is not available, ask the user directly. Provide exactly one single-select question with two options:

- `bugbot`: Bugbot (`/review-bugbot`)
- `security`: Security Review (`/review-security`)

After the user chooses, run the matching review once, then print the skill's 审查摘要 in chat:

- Bugbot: follow `.agents/skills/review-bugbot/SKILL.md`
- Security Review: follow `.agents/skills/review-security/SKILL.md`
