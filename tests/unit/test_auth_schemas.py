"""认证输入模型 extra=forbid。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from meridian.api.schemas.auth import ChangePasswordIn, LoginIn, MeUpdateIn, SyncSettings, UserOut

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


def test_sync_settings_defaults_and_requires_page_cache() -> None:
    settings = SyncSettings()
    assert not settings.page_cache and not settings.data_cache
    assert (settings.events.before, settings.events.after) == (3, 5)
    assert (settings.time_records.before, settings.time_records.after) == (3, 5)
    assert (settings.task_details.before, settings.task_details.after) == (1, 2)
    assert not settings.contact_details
    with pytest.raises(ValidationError):
        SyncSettings.model_validate({"data_cache": True})
    with pytest.raises(ValidationError):
        SyncSettings.model_validate({"events": {"before": -1, "after": 0}})
    with pytest.raises(ValidationError):
        MeUpdateIn.model_validate({"sync_settings": {"page_cache": True}})
    previous_client_settings = settings.model_dump()
    previous_client_settings.pop("time_records")
    compatible_settings = MeUpdateIn.model_validate(
        {"sync_settings": previous_client_settings}
    ).sync_settings
    assert compatible_settings is not None
    assert (compatible_settings.time_records.before, compatible_settings.time_records.after) == (
        3,
        5,
    )
    assert MeUpdateIn.model_validate({"sync_settings": settings.model_dump()}).sync_settings
