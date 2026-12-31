# 早期发布目标（历史记录）

当前工作见[兼容性验收](../../plan/phase-11-compatibility.md)。

### 11.7 发布

- [ ] 版本号 `v1.0.0`，打 tag
- [ ] CHANGELOG
- [ ] 镜像 `meridian:1.0.0` 与 `meridian:latest`
- [ ] 在正式环境部署并连续观察两周

## 交付物

```text
docs/compatibility.md
docs/deployment.md
docs/operations.md
deploy/**（最终版）
scripts/backup.sh / restore.sh / gen-test-data.py
Dockerfile / docker-compose.yml（最终版）
CHANGELOG.md
```
