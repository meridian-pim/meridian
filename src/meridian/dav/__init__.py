"""WebDAV / CalDAV / CardDAV 协议适配层。

挂载在两个前缀上，共用同一套 handler，只注入不同的 View 策略：

- ``/dav/``    Full DAV，完整暴露服务器能力
- ``/compat/`` Compat DAV，保守投影 + 字段级合并

职责限于协议解析、状态码、XML 序列化。禁止 SQL 与业务规则。
"""
