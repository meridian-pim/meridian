# 依赖许可证审查

审查基于当前 `uv.lock`、`frontend/package-lock.json`、安装包许可证文件及实际发行流程。机器可读清单分别记录完整锁定图、依赖分类、许可证标识和许可证文件路径：[`python-dependency-licenses.json`](python-dependency-licenses.json) 与 [`npm-dependency-licenses.json`](npm-dependency-licenses.json)。前端清单由 Vite 构建插件再按生产静态依赖生成到发行物 `assets/third-party/THIRD-PARTY-NOTICES.json`。

## 范围和分类

- Python 锁文件共 91 个分发项：64 个运行依赖项（包括 Meridian 自身），27 个开发或构建依赖项。当前 Python 3.13 Linux 环境选择了 88 项；3 个平台条件分发项（`colorama`、`httpx2-jsfetch`、`pywin32`）不进入该 Linux 运行镜像，清单记录了 PyPI 许可核对结果。
- npm 锁文件含 554 个第三方包：126 个作为非开发依赖参与静态前端发行，391 个普通开发依赖，26 个平台可选构建依赖和 11 个开发可选依赖。只有前者的 JavaScript 会进入前端 bundle；构建工具、测试工具和平台原生构建绑定不会作为运行包随镜像分发。
- Vditor `4.0.0` 将整个 `dist` 目录复制进静态产物。其可识别的内嵌组件、许可标识和上游证据单独记录在仓库根 [`THIRD-PARTY-NOTICES.md`](../../THIRD-PARTY-NOTICES.md)，全文许可证保存在 `frontend/vditor-licenses/`。

## 兼容性与义务

当前应用运行依赖及实际随浏览器静态资产分发的 npm 运行依赖使用 MIT、Apache-2.0、BSD 系列、ISC、PSF 和 0BSD 等宽松许可；未发现 GPL/AGPL 或其他要求将 Meridian 整体改为强 copyleft 的许可。Blue Oak-1.0.0 只出现在开发/可选 npm 依赖中。

需要保留并按组件遵守的文本包括：

- Apache-2.0 依赖的完整许可证、版权声明，以及包提供的 NOTICE（包括 ECharts NOTICE）。
- MIT、BSD、ISC、PSF、Blue Oak 与 0BSD 依赖的版权和许可声明。
- Python `certifi` 的 MPL-2.0 与 Apache-2.0 许可文本；MPL 对被修改的 MPL 覆盖文件有文件级源码提供义务。本项目没有修改 certifi 文件，分发原始发行文件及许可证；如以后修改或单独分发派生文件，须提供对应覆盖文件的源码。
- `greenlet` 随包同时带 MIT 和 PSF 许可材料；`cryptography`、`orjson`、`python-dateutil`、`uvloop` 等包存在多许可证或按文件许可，按包发行文件附带的文本执行，不把多许可证字段误解为需要同时采用全部许可。
- 构建依赖 `lightningcss` 的 MPL-2.0 文件不进入运行镜像；其只作为构建工具执行，不将包本身作为应用资产发行。CC-BY-4.0、CC0-1.0 等仅出现在开发/构建依赖，不进入运行镜像或浏览器 bundle。
- Vditor 内嵌 `highlightjs-solidity@2.0.5` 的 npm 元数据标 MIT，但 npm tarball 的 LICENSE 文本是 WTFPL v2。发行物保留该原始文本，差异已在第三方通知中明确记录；后续升级该资产前应重新核对上游发布来源。

清单依据锁定包的 SPDX 元数据、安装分发物内的许可证文件，并对无安装文件的条件包核对 PyPI 发布信息。少数包的上游 metadata/license 文本存在多许可或描述不一致；完整逐包来源与文件路径保留在 JSON 清单中，升级依赖时应复核变化项。该审查不是法律意见。

## 发行物检查

- Python Docker 构建将 `uv sync --no-dev` 安装的 `.venv` 原样复制进最终镜像；wheel 的 `.dist-info/licenses` 文件因此随运行库保留。镜像另含 `/app/LICENSE`、`/app/THIRD-PARTY-NOTICES.md` 和 `/app/share/licenses/` 中的审查报告与运行依赖清单。
- npm/Vite 构建从锁文件筛选生产静态依赖，把每个包 LICENSE/NOTICE/COPYING 文件复制到对应 `assets/third-party/npm/<package-path>/`，并输出该静态发行闭包的 JSON 清单。没有许可证文本且没有经核对的固定覆盖文件时，构建失败。
- Vditor 的原始 `dist/js` 许可证文件、补齐的内嵌组件许可证及 ECharts NOTICE 位于 `/assets/vditor/` 下，与 Vditor 静态资产一起发布。Dockerfile 复制同一个前端构建目录，不另行裁剪许可文件。
- 发布验证需实际构建最终 Docker 镜像，并检查镜像中的应用许可证、第三方清单、Python wheel 许可目录和前端静态许可文件。更新依赖或构建流程时应重新运行这项发行物检查。

## CI 核验

GitLab 的 `image-check` 和正式 tag 构建都在实际分发镜像内运行 `scripts/check-image-licenses.py`。检查将已安装的 Python 依赖和前端静态发行清单与审查清单逐项比对，并核对项目许可与 Vditor 补充及随包原始许可文件。新增未核对的依赖或缺失许可文件会导致失败。Python 与 npm 文本使用 [`license-text-sha256.json`](license-text-sha256.json) 中来自已审查镜像的 SHA-256 指纹。依赖、许可标识或文本变化时，应重新核对上游发行物再更新清单和指纹。

`image-check` 还解析内置和外部 PostgreSQL 的 Compose 配置。可手动运行 `postgres-deploy-smoke`，用临时数据库验证迁移、应用就绪和首次初始化。备份恢复须在发布前手动演练。分支和发版任务详见[部署与运维](../deployment-operations.md#ci镜像与公开发布)。
