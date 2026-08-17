"""用于 content_hash 的规范化字节。

只统一换行与折行，不重排不删字段。见 docs/05-core-mechanisms.md 第 1 节。
"""

from __future__ import annotations

from meridian.formats.fold import canonical_bytes

__all__ = ["canonical_bytes"]
