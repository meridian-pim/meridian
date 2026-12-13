# Git 历史身份统一方案

**状态：已确认统一为 `Loong <hello.hexianglong@gmail.com>`；隔离副本已重写并验证，尚未授权远端推送。**

## 范围

2026-12-04 本地可见全部 refs（含本地分支、远端跟踪分支、标签和 Codex 检查点）共有 517 个可达提交，五组 Author/Committer 身份的提交数分别为 289、105、69、28、26；每个提交的 Author 与 Committer 相同。用户确认五组均来自本人开发环境，已在隔离副本统一为上述身份。`git ls-remote` 可见 3 个远端分支和 9 个标签；服务端隐藏 MR refs 等不保证在该列表中。执行前须重新盘点可获取 refs 和服务端记录，并将旧身份映射存于仓库外受限文件。

提交说明含 258 条 `Co-authored-by: Cursor <cursoragent@cursor.com>` 声明。重写必须原样保留所有 commit message，包括这些 trailer，不把它们替换为新身份或删掉。

## 方案比较与推荐

| 方案 | GitHub 显示 | 哈希与签名 | GitLab/克隆影响 | 适用场景 |
|---|---|---|---|---|
| `.mailmap` | GitHub 不保证按仓库 mailmap 统一贡献图；只影响读取 mailmap 的客户端统计和归属展示 | 不改任何 commit、tag 对象、引用或签名 | 不改远端和克隆；原邮箱仍保留在原始对象中 | 快速改善支持 mailmap 的本地归属统计，保留可回退映射 |
| 完整历史重写 | 新提交邮箱关联到 GitHub 账户后，新的贡献图可合并身份；旧提交贡献可能从原时间线消失并按新时间重算 | 所有被改写提交及其后代 SHA 改变；annotated tag 指向新对象且 tag SHA 改变；旧 commit/tag 签名失效，需重新签署标签 | 所有远端分支/tag 引用需更新；MR、Issue、Release、CI 和现有 clone 可能引用旧 SHA，协作成本高 | 在首次公开发布前统一公开贡献图/身份；对已公开仓库要安排维护窗口 |

隔离副本已完成一次性重写，远端同步仍须获得单独授权；`.mailmap` 只能影响支持它的展示，且会公开映射中的旧邮箱。历史重写无法从任何外部 clone、备份或 GitLab 保留对象中即时抹去旧邮箱，因此不能把它视为隐私擦除。

## 预期平台影响

- GitLab Issue/MR 正文中手写的旧 SHA 和提交链接不会自动改写。MR 的 source/target branch 需要指向新 refs；diff、pipeline、approval 与讨论的关联可能继续指向旧 SHA，部分 GitLab 记录由服务端数据库维护，不能假设重写 Git refs 会迁移它们。
- GitLab Release 通常以 tag 为准；annotated tag 对象会改变，发布记录、下载资产、签名与 tag 保护规则须逐个核验。不要删除或重建 Release 资产，除非先确认其保留和校验策略。
- 所有本地克隆、CI cache、镜像仓库和第三方 fork 都可能保留旧图。参与者需要重新克隆，或在确认无本地独有提交后按 ref 映射重置；不能直接 pull/merge 新旧历史，否则会形成两条分叉历史。
- GitLab 对旧对象的保留及垃圾回收由实例策略决定；MR refs 等隐藏引用可能继续保留对象。历史重写不等于服务端数据擦除。

## 备份、验证、推送和回滚流程

1. **授权与冻结**：用户确认最终姓名及邮箱，确认邮箱已验证并绑定预期 GitHub/GitLab 账户；另行确认允许重写并推送。建立维护窗口，暂停合并和 release 操作，通知所有贡献者。
2. **建立不可变备份**：在独立受限目录克隆 GitLab 全 refs 的 bare mirror；额外生成 `git bundle --all`、分支/tag/隐藏 MR refs 清单、refs 到 SHA 的映射、`git fsck --full` 结果和备份校验和。备份只读保留，直到平台引用与恢复演练验收完成。
3. **在离线 mirror 重写**：固定 Git 与 `git-filter-repo` 版本、脚本、映射文件校验和。仅改 Author/Committer 名称与邮箱，不改时间戳、message、tree、parent 顺序或提交内容；默认保留所有 refs 和 tag 名称。保留并验证 258 个现有 Co-authored-by trailer。对签名 commits 不伪造原签名；记录旧签名已失效的数量。annotated tag 的 tagger 元数据、message 和 tagger date 应保留，需重新签署的发布标签列出清单。
4. **结构验收**：为每个旧 commit 建立旧 SHA → 新 SHA 映射；逐提交验证 tree hash、author/committer 时间戳、message 字节与 parent 映射相同，仅身份字段变化。验证 refs 集合、分支拓扑、tag 名称及 peeled target 的映射一致；运行 `git fsck --full`，确认 Co-authored-by 数量与原文逐条一致。对分支合并提交及空提交重点检查。
5. **试运行 GitLab**：首选临时自托管项目验证 mirror push 行为、保护分支/tag、MR refs、Release/tag 对象及 CI。正式推送前导出受影响 MR、Release、pipeline 与 refs 清单，确保旧 SHA 仍可通过备份和迁移映射查找。
6. **正式推送**：在冻结期经用户明确授权后，先推送全部新分支和 tags 并核对远端 refs，再清理旧分支/tag refs。若 GitLab 接受原子 `--atomic` 更新且目标 refs 支持，则使用；否则按有序阶段推送并在每阶段读取回远端 refs。不得使用 `--mirror` 无差别删除 GitLab 隐藏 refs。重新检查 MR 源分支、目标分支、保护规则、Release、签名、CI 和 GitHub 同步目标。
7. **验证与开放**：参与者完成克隆迁移，CI 使用新 SHA，Issue/MR 旧链接仍能由迁移映射定位。达到约定观察期且至少有一份可恢复备份前，不清理备份。
8. **回滚**：若 ref 拓扑、tag 或 MR 状态不符，停止进一步写入，使用备份中的 ref 清单把正式 refs 恢复至重写前 SHA，并验证 GitLab 服务对象。记录重写期间新增提交；先将这些提交通过明确映射 cherry-pick/重新基于旧历史恢复，再恢复协作，不得简单强推覆盖未备份的新提交。

## 执行前检查清单

- [ ] 用户确认显示姓名和邮箱；平台邮箱验证状态仍需确认。
- [ ] 用户确认可执行历史重写及 GitLab 推送（当前仍未授权）。
- [ ] 从 GitLab 重新盘点全部 refs、MR、Issue 引用、Release、保护规则和 CI 状态。
- [ ] 备份及校验和已在仓库外安全保存，且恢复流程已试演。
- [ ] GitHub 账户邮箱绑定、GitLab 账户身份、未来本地 Git author/committer 设置已确认一致。
- [ ] 重写预演证明 tree、时间、消息、parent 拓扑、refs 与 Co-authored-by 均符合本方案。
