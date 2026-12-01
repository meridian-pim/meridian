# 第三方软件与资产清单

本清单记录发行物中的第三方组件和许可通知。完整依赖范围、分类、许可兼容性及发行物检查方法见 [`docs/release/dependency-license-audit.md`](docs/release/dependency-license-audit.md)；机器可读包清单见 Python 与 npm JSON 报告。

## 前端依赖

`frontend/package-lock.json` 锁定了前端依赖版本。随静态 bundle 分发的每个生产依赖都会在构建时复制 LICENSE、NOTICE 或 COPYING 文件；缺少文本且没有固定人工核验覆盖时构建失败。`memorystream@0.3.1` 的 lockfile 元数据缺少 license 字段，但包内文件已核对为 MIT，完整清单注明该情况。

## 随前端发布的 Vditor 资产

构建会复制锁定的 `vditor@4.0.0` 整个 `dist`，所以未在 Meridian 配置中启用的图表、数学和语法资产也属于发行物。当前版本的直接嵌入组件及可从发行文件、Vditor 4.0.0 npm 包和组件 npm 发布包核验的许可如下。版本写作“未嵌入标记”表示该静态文件本身没有可核对的版本标识；没有从相近版本推断。

| 随包文件或组件 | 版本 | 许可证 | 核验来源 |
|---|---:|---|---|
| Vditor 与 Lute | Vditor 4.0.0；Lute 未嵌入标记 | MIT；Mulan PSL v2 | Vditor npm 包 LICENSE；随包 `lute.min.js`；Lute 上游 LICENSE |
| abcjs | 5.10.3 | MIT | JS banner 与 `abcjs@5.10.3` npm 包 LICENSE |
| Apache ECharts | 5.6.0 | Apache-2.0 | JS banner；npm 包 LICENSE 与 NOTICE |
| flowchart.js 与 Raphael | 1.14.1；Raphael 2.3.0 | MIT | flowchart bundle 与 npm 包 LICENSE |
| Graphviz、Viz.js、Expat、zlib | Graphviz 2.40.1、Viz.js 2.1.2、Expat 2.2.5；zlib 版本未嵌入标记 | EPL-1.0、MIT、zlib | `viz.js` bundle header 明示组件与许可；保留相应许可证文本 |
| highlight.js 与 Solidity 语言扩展 | 11.7.0；highlightjs-solidity 2.0.5 | BSD-3-Clause；随包 LICENSE 为 WTFPL v2（npm 元数据另标 MIT，来源标记不一致） | JS banner、Vditor dist LICENSE 与 `highlightjs-solidity@2.0.5` npm tarball |
| KaTeX 与字体 | KaTeX 0.16.9 | MIT | KaTeX npm 包 LICENSE；随包 KaTeX 字体 |
| MathJax | 未嵌入标记 | Apache-2.0 | Vditor dist 内 `js/mathjax/LICENSE` |
| Markmap、D3、js-yaml | Markmap lib/view 0.14.3；D3 6.7.0；js-yaml 4.1.1 | MIT | bundle banner 与各 npm 包 LICENSE |
| Mermaid、DOMPurify、lodash-es、js-yaml | Mermaid 11.0.0；嵌入代码可识别的子组件版本分别为 3.4.0、4.18.1、4.1.1 | MIT；DOMPurify 的 MIT/MPL-2.0 双许可 | Mermaid bundle、组件 banner 与 npm 包 LICENSE |
| plantuml-encoder | 1.4.0 | MIT | Vditor bundle 与 npm 包 LICENSE |
| SmilesDrawer 与 chroma.js | 1.0.0；2.4.2 | MIT；BSD-3-Clause | bundle 与 npm 包 LICENSE |
| WaveDrom 与 D3 | 3.6.2；6.7.0 | MIT | bundle banner、Vditor dist LICENSE.WaveDrom 与 npm 包 LICENSE |
| Vditor Ant 与 Material 图标 | 与 Vditor 4.0.0 一起发布；图标集版本未嵌入标记 | MIT；Apache-2.0 | `icons/ant.js`、`icons/material.js`；Ant Design Icons 与 Google Material Icons 上游 LICENSE |

上述可核对许可证文本和 ECharts NOTICE 被纳入 `frontend/vditor-licenses/`。`highlightjs-solidity@2.0.5` 的 npm 元数据声明 MIT，但其 tarball 中的 LICENSE 文本为 WTFPL v2；发行物同时保留该原始许可证文本，并在此记录两者不一致。Vite 开发服务器和生产构建均提供 `/assets/vditor/THIRD-PARTY-NOTICES.md` 与 `/assets/vditor/licenses/`；Docker 镜像构建使用同一 Vite 产物，因此通知和许可证文本与静态 Vditor 文件一起发行。Vditor npm 包原有的 highlight.js、MathJax 与 WaveDrom 许可文件仍完整保留在 `dist/js/` 内。

上游入口：[Vditor 4.0.0](https://github.com/Vanessa219/vditor/tree/v4.0.0)、[Lute](https://github.com/88250/lute)、[ECharts](https://github.com/apache/echarts)、[Graphviz](https://graphviz.org/license/)、[Viz.js](https://github.com/mdaines/viz.js)、[KaTeX](https://github.com/KaTeX/KaTeX)、[highlight.js](https://github.com/highlightjs/highlight.js)、[Markmap](https://github.com/markmap/markmap)、[Mermaid](https://github.com/mermaid-js/mermaid)、[Google Material Icons](https://github.com/google/material-design-icons) 与 [Ant Design Icons](https://github.com/ant-design/ant-design-icons)。

## Python 与 npm 依赖

Python 锁定依赖的 SPDX 声明、发行文件中的许可证路径及条件依赖状态见 [`docs/release/python-dependency-licenses.json`](docs/release/python-dependency-licenses.json)。npm 锁定依赖按静态运行依赖、开发和可选平台依赖分类，见 [`docs/release/npm-dependency-licenses.json`](docs/release/npm-dependency-licenses.json)。兼容性与源码义务结论及发行物核验范围见 [`docs/release/dependency-license-audit.md`](docs/release/dependency-license-audit.md)。

Meridian 最终 Docker 镜像将 `/app/LICENSE`、本文件、报告、Python `.dist-info/licenses` 和 Vite 生成的 `web/dist/assets/third-party/`、`web/dist/assets/vditor/licenses/` 一并包含。报告只覆盖应用锁文件依赖和显式纳入的前端组件；基础操作系统镜像自身的发行许可由其上游镜像负责。
