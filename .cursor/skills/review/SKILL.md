---
name: review
description: Review code changes with the Bugbot or Security Review subagent. Commit-and-push uses review-security-scope instead of this picker.
disable-model-invocation: true
---
# Review

Commit-and-push / 提交并推送不要走这份；去 `.cursor/skills/pre-push-review/SKILL.md`（调用 `review-security-scope`）。

Ask the user which review to run with the AskQuestion tool. If the AskQuestion tool is not available, ask the user directly. Provide exactly one single-select question with two options:

- `bugbot`: Bugbot (`/review-bugbot`)
- `security`: Security Review (`/review-security`)

After the user chooses, run the matching review once, then print the skill's 审查摘要 in chat:

- Bugbot: follow `.cursor/skills/review-bugbot/SKILL.md`
- Security Review: follow `.cursor/skills/review-security/SKILL.md`
