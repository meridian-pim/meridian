"""外部 CalDAV / CardDAV 单向同步。

方向只有 ``External → Local``，不向外部服务器反向写入。
同步来的资源与集合 ``source_type = 'external'``，在所有入口只读。

写入同样走 ``domain.resources`` 的统一管线（``source='sync'``），
因此外部数据也有历史版本与同步日志。
"""
