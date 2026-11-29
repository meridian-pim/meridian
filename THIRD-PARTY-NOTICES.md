# 第三方软件与资产清单

本清单记录当前依赖锁文件及生产前端构建中发现的第三方软件。依赖清单不等同于对全部随发行物资产完成了许可证核验；“待核实”项关闭前，不应宣称第三方许可证审查已完成。

## 前端依赖

`frontend/package-lock.json` 锁定了前端依赖版本。锁文件中的包许可证标识应与其发布包内的 LICENSE、NOTICE 或 COPYING 文件交叉核对；单独依赖包仍以其自身随包许可证文本为准。当前发现 `memorystream@0.3.1` 在 lockfile 中没有 `license` 字段，但已安装包包含 MIT 许可证文本。应在后续更新锁文件或许可证清单时核对上游元数据是否补齐。

## 随前端发布的 Vditor 资产

生产构建会复制 `vditor@4.0.0` 的整个 `dist` 目录，包含 `dist/js/` 下的编辑器及预构建组件资产；其中部分渲染能力虽未在 Meridian 中启用，静态文件仍会随应用镜像分发。

| 组件或资产 | 当前证据 | 状态 |
|---|---|---|
| Vditor | npm 包元数据声明 MIT，并包含其 LICENSE | 已识别；需确保发行包保留版权和许可证文本 |
| highlight.js | Vditor 分发目录内有 LICENSE，标为 BSD-3-Clause | 已识别 |
| MathJax | Vditor 分发目录内有 LICENSE，标为 Apache-2.0 | 已识别 |
| WaveDrom | Vditor 分发目录内有 MIT 许可证文本 | 已识别 |
| ECharts | 随包代码头标明 Apache License 2.0 | 已识别；需确认对应完整 NOTICE/许可证随发行物保留 |
| KaTeX 与字体 | Vditor 分发目录包含 KaTeX JS/CSS/字体；上游 KaTeX 与字体仓库声明 MIT | 已识别；Vditor 复制的目录未带独立 KaTeX LICENSE，需在发行物补齐相应文本 |
| abcjs、flowchart.js、Graphviz/Viz.js、Lute、Markmap、Mermaid、plantuml-encoder、smiles-drawer 及 Vditor 图标/本地化资产 | 这些目录存在于随包 `dist/js/`；当前包内材料不足以确认所有版本、许可证、版权声明及再分发条件 | **待核实，发布阻断项** |

上游核对入口：

- [Vditor](https://github.com/Vanessa219/vditor)
- [KaTeX](https://github.com/KaTeX/KaTeX) 与 [KaTeX 字体仓库](https://github.com/KaTeX/katex-fonts)
- [highlight.js](https://github.com/highlightjs/highlight.js)
- [MathJax](https://github.com/mathjax/MathJax)
- [WaveDrom](https://github.com/wavedrom/wavedrom)
- [Apache ECharts](https://github.com/apache/echarts)

## 发行前待办

- 按当前锁定的 Vditor 构建来源，为每个实际分发的嵌入组件确定精确版本、上游来源、许可证、版权文本及附加 NOTICE 要求。
- 检查是否需要裁剪未使用的 Vditor 资产；若继续整目录分发，确保所需许可证和 NOTICE 文本随镜像及源码发行包提供。
- 对 Python 与 npm 的全部运行时及构建依赖留存可复核的许可证报告；不要只依赖包管理器声明的 SPDX 字段。
