"""iCalendar 与 vCard 的解析、序列化、合并。

纯函数层：零 IO、零数据库。
"""

from meridian.formats.fold import canonical_bytes

__all__ = ["canonical_bytes"]
