"""管理端用户 / 凭证 / 审计 / 历史模型：闭集、禁 extra、不泄露密钥。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from meridian.api.schemas.admin import (
    AdminAuditEntryOut,
    AdminDavCredentialOut,
    AdminHistoryEntryOut,
    AdminMcpTokenOut,
    AdminPasswordResetIn,
    AdminUserCreateIn,
    AdminUserOut,
    AdminUserPatchIn,
)
from meridian.api.schemas.auth import (
    MyCredentialCreateIn,
    MyCredentialPatchIn,
    MyDavCredentialCreatedOut,
    MyDavCredentialOut,
    MyMcpTokenCreatedOut,
    MyMcpTokenOut,
    MyWidgetTokenCreatedOut,
    MyWidgetTokenCreateIn,
    MyWidgetTokenOut,
)
from meridian.domain.mcp_tokens.schemas import mcp_token_prefix
from meridian.domain.users.service import MIN_PASSWORD_LENGTH

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 8, 19, 1, 0, tzinfo=UTC)


def test_user_create_and_patch_forbid_extra() -> None:
    with pytest.raises(ValidationError):
        AdminUserCreateIn.model_validate({"username": "loong", "password": "password1", "x": 1})
    with pytest.raises(ValidationError):
        AdminUserPatchIn.model_validate({"is_admin": True, "nope": False})
    with pytest.raises(ValidationError):
        AdminPasswordResetIn.model_validate({"password": "password1", "x": True})


def test_user_create_enforces_min_password() -> None:
    with pytest.raises(ValidationError):
        AdminUserCreateIn.model_validate({"username": "loong", "password": "short"})
    parsed = AdminUserCreateIn.model_validate(
        {"username": "loong", "password": "x" * MIN_PASSWORD_LENGTH}
    )
    assert parsed.is_admin is False


def test_user_out_has_no_secret_fields() -> None:
    dumped = AdminUserOut(
        id=1,
        username="loong",
        display_name="Loong",
        email=None,
        is_admin=True,
        is_active=True,
        default_tzid="Asia/Shanghai",
        week_start=1,
        created_at=_NOW,
        dav_credential_count=2,
        mcp_token_count=1,
    ).model_dump()
    assert "password" not in dumped
    assert "password_hash" not in dumped
    assert dumped["dav_credential_count"] == 2


def test_dav_list_item_omits_password_and_hash() -> None:
    dumped = AdminDavCredentialOut(
        id=9,
        user_id=1,
        username="loong",
        label="iPhone",
        display_id="dav_9",
        created_at=_NOW,
        last_used_at=None,
        last_user_agent=None,
        expires_at=None,
        revoked_at=None,
        show_original=False,
    ).model_dump()
    assert "password" not in dumped
    assert "password_hash" not in dumped
    owner_item = MyDavCredentialOut.model_validate({**dumped, "expires_at": None}).model_dump()
    assert "password" not in owner_item
    created = MyDavCredentialCreatedOut.model_validate(
        {**dumped, "expires_at": None, "password": "once-only-secret"}
    ).model_dump()
    assert created["password"] == "once-only-secret"
    with pytest.raises(ValidationError):
        MyCredentialCreateIn.model_validate({"label": "x", "user_id": 1})
    assert MyCredentialCreateIn.model_validate({"label": "x"}).show_original is False
    patched = MyCredentialPatchIn.model_validate({"show_original": True})
    assert patched.show_original is True
    with pytest.raises(ValidationError):
        MyCredentialPatchIn.model_validate({"show_original": True, "label": "x"})


def test_mcp_list_item_omits_token_and_hash() -> None:
    dumped = AdminMcpTokenOut(
        id=42,
        user_id=1,
        username="loong",
        label="Hermes",
        prefix=mcp_token_prefix(42),
        created_at=_NOW,
        last_used_at=None,
        expires_at=None,
        revoked_at=None,
        show_original=False,
    ).model_dump()
    assert dumped["prefix"] == "mrd_1a"
    assert "token" not in dumped
    assert "token_hash" not in dumped
    # 本人列表额外包含权限范围，管理员列表只提供凭据元数据。
    assert "scopes" not in dumped
    owner_fields = {**dumped, "expires_at": None, "scopes": ["preferences.read"]}
    owner_item = MyMcpTokenOut.model_validate(owner_fields).model_dump()
    assert owner_item["scopes"] == owner_fields["scopes"]
    assert "token" not in owner_item
    created = MyMcpTokenCreatedOut.model_validate(
        {**owner_fields, "token": "mrd_1a_secret"}
    ).model_dump()
    assert created["token"] == "mrd_1a_secret"
    assert dumped["show_original"] is False
    with pytest.raises(ValidationError):
        MyCredentialPatchIn.model_validate({"show_original": False, "extra": 1})


def test_widget_list_item_omits_token_and_hash() -> None:
    from meridian.api.schemas.admin import AdminWidgetTokenOut
    from meridian.domain.widget_tokens.schemas import widget_token_prefix

    dumped = AdminWidgetTokenOut(
        id=42,
        user_id=1,
        username="loong",
        label="Kiosk",
        prefix=widget_token_prefix(42),
        allowed_cidrs="10.0.0.0/8",
        created_at=_NOW,
        last_used_at=None,
        expires_at=None,
        revoked_at=None,
    ).model_dump()
    assert dumped["prefix"] == "wdg_1a"
    assert "token" not in dumped
    assert "token_hash" not in dumped
    owner_item = MyWidgetTokenOut.model_validate({**dumped, "expires_at": None}).model_dump()
    assert "token" not in owner_item
    assert MyWidgetTokenCreateIn.model_validate({"label": "kiosk"}).allowed_cidrs == ""
    created = MyWidgetTokenCreatedOut.model_validate(
        {**dumped, "token": "wdg_1a_secret"}
    ).model_dump()
    assert created["token"] == "wdg_1a_secret"


def test_history_and_audit_closed_enums() -> None:
    AdminHistoryEntryOut(
        id=1,
        resource_id=2,
        version_no=3,
        change_type="update",
        source="dav",
        actor_type="user",
        actor_id=1,
        client_info=None,
        restored_from=None,
        created_at=_NOW,
        etag='"abc"',
        href="a.ics",
        uid="u@test",
        component_type="VEVENT",
        kind="event",
        collection_id=4,
        collection_type="calendar",
        collection_name="日历",
        owner_user_id=1,
        owner_username="loong",
        title="AMC",
        deleted=False,
    )
    with pytest.raises(ValidationError):
        AdminHistoryEntryOut.model_validate(
            {
                "id": 1,
                "resource_id": 2,
                "version_no": 3,
                "change_type": "merge",
                "source": "dav",
                "actor_type": "user",
                "created_at": _NOW.isoformat(),
                "href": "a.ics",
                "component_type": "VEVENT",
                "collection_id": 4,
                "collection_type": "calendar",
                "collection_name": "x",
                "owner_user_id": 1,
                "owner_username": "loong",
                "deleted": False,
            }
        )
    dumped = AdminAuditEntryOut(
        id=1,
        user_id=1,
        actor_type="user",
        action="users.create",
        target_type="user",
        target_id=2,
        source="rest",
        ip="127.0.0.1",
        user_agent=None,
        detail={"username": "loong"},
        created_at=_NOW,
    ).model_dump()
    assert dumped["detail"] == {"username": "loong"}
    assert "password" not in dumped
    with pytest.raises(ValidationError):
        AdminAuditEntryOut.model_validate(
            {
                "id": 1,
                "actor_type": "root",
                "action": "users.create",
                "detail": {},
                "created_at": _NOW.isoformat(),
            }
        )
