"""Vue 构建产物的静态文件服务。

在 ``/app`` ``/admin`` ``/widget`` 三个前缀上各自做 SPA fallback。
``dist/`` 由 ``make build-web`` 或 Dockerfile 的前端构建阶段生成，不进版本库。
"""
