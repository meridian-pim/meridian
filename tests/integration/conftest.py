"""集成测试标记。数据库 fixture 在 tests/conftest.py。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration
