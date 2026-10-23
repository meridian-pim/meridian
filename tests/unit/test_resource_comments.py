"""资源评论领域校验测试。"""

from __future__ import annotations

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.resources.comments import MAX_COMMENT_LENGTH, _validate_body

pytestmark = pytest.mark.unit


def test_validate_comment_body_rejects_blank_and_oversized_text() -> None:
    """评论正文拒绝空白和超过统一字符上限的内容。"""
    with pytest.raises(InvalidPayloadError, match="评论正文不能为空"):
        _validate_body(" \n\t")

    with pytest.raises(InvalidPayloadError, match="100000"):
        _validate_body("a" * (MAX_COMMENT_LENGTH + 1))
