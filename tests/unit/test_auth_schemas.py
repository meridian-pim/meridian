"""认证输入模型 extra=forbid。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from meridian.api.schemas.auth import ChangePasswordIn, LoginIn, MeUpdateIn, UserOut

pytestmark = pytest.mark.unit


def test_login_in_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        LoginIn.model_validate({"username": "loong", "password": "secret", "x": 1})


def test_user_out_json_keeps_nullable_email() -> None:
    dumped = UserOut(
        id=1,
        username="loong",
        display_name="Loong",
        email=None,
        is_admin=True,
        default_tzid="Asia/Shanghai",
        week_start=1,
        calendar_overlap_mode="overlay",
        locale_preference="auto",
        time_reminder_lead_minutes=10,
    ).model_dump(mode="json")
    assert dumped["email"] is None
    assert dumped["week_start"] == 1
    assert dumped["calendar_overlap_mode"] == "overlay"
    assert dumped["locale_preference"] == "auto"
    assert dumped["time_reminder_lead_minutes"] == 10


def test_me_update_accepts_only_known_calendar_overlap_modes() -> None:
    for mode in ("overlay", "separate", "readable"):
        actual = MeUpdateIn.model_validate({"calendar_overlap_mode": mode}).calendar_overlap_mode
        assert actual == mode
    with pytest.raises(ValidationError):
        MeUpdateIn.model_validate({"calendar_overlap_mode": "unknown"})


def test_me_update_and_password_forbid_extra() -> None:
    with pytest.raises(ValidationError):
        MeUpdateIn.model_validate({"display_name": "A", "nope": True})
    with pytest.raises(ValidationError):
        ChangePasswordIn.model_validate(
            {"current_password": "old-secret", "new_password": "new-secret-1", "x": 1}
        )
