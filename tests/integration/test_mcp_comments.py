"""MCP 资源评论工具的 Markdown CRUD 与目标类型覆盖。"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.config import Settings
from meridian.db.models.collection import DavCollection
from meridian.db.models.user import User
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import CollectionType, SourceType
from meridian.domain.overlay.service import OverlayService
from tests.integration.conftest import mcp_call, mcp_structured

pytestmark = pytest.mark.integration


def _ok(client: TestClient, token: str, tool: str, **args: object) -> dict[str, Any]:
    """调用 MCP 工具并读取结构化响应。"""
    response = mcp_call(client, token, tool, args or None)
    assert response.status_code == 200, response.text
    return mcp_structured(response)


async def _seed_overlay(settings: Settings, username: str) -> str:
    """为 MCP 评论测试建立只读日历中的 overlay-add 事件。"""
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = await session.scalar(select(User).where(User.username == username))
            assert user is not None
            calendar = DavCollection(
                user_id=user.id,
                type=CollectionType.CALENDAR,
                slug=f"mcp-comments-{uuid4().hex[:12]}",
                name="MCP 评论覆盖日历",
                source_type=SourceType.EXTERNAL,
                supported_components=["VEVENT", "VTODO"],
            )
            session.add(calendar)
            await session.flush()
            added = await OverlayService().add(
                session,
                user.id,
                collection_id=calendar.id,
                patch={
                    "summary": "MCP overlay 评论目标",
                    "dtstart": "2026-10-23T09:00:00+08:00",
                },
            )
            return f"uid:{added.uid}"
    finally:
        await engine.dispose()


def test_mcp_comment_crud_for_event_task_and_contact(
    api_client: TestClient, mcp_token: str
) -> None:
    """评论工具支持三类目标，正文保留 Markdown 并可编辑、删除。"""
    targets = [
        (
            "event",
            str(
                _ok(
                    api_client,
                    mcp_token,
                    "event_create",
                    summary="MCP 评论事件",
                    dtstart="2026-10-23T09:00:00+08:00",
                    dtend="2026-10-23T10:00:00+08:00",
                )["id"]
            ),
        ),
        (
            "task",
            str(
                _ok(
                    api_client,
                    mcp_token,
                    "todo_create",
                    summary="MCP 评论待办",
                    due="2026-10-23",
                )["id"]
            ),
        ),
        (
            "contact",
            str(_ok(api_client, mcp_token, "contact_create", fn="MCP 评论联系人")["id"]),
        ),
    ]

    for target_type, target_ref in targets:
        created = _ok(
            api_client,
            mcp_token,
            "comment_create",
            target_type=target_type,
            target_ref=target_ref,
            body="**Markdown** comment",
        )
        assert created["body"] == "**Markdown** comment"
        listed = _ok(
            api_client,
            mcp_token,
            "comment_list",
            target_type=target_type,
            target_ref=target_ref,
        )
        assert [row["id"] for row in listed["items"]] == [created["id"]]

        updated = _ok(
            api_client,
            mcp_token,
            "comment_update",
            target_type=target_type,
            target_ref=target_ref,
            comment_id=created["id"],
            body="updated _Markdown_",
        )
        assert updated["body"] == "updated _Markdown_"
        deleted = _ok(
            api_client,
            mcp_token,
            "comment_delete",
            target_type=target_type,
            target_ref=target_ref,
            comment_id=created["id"],
        )
        assert deleted == {"deleted": True, "id": created["id"]}


async def test_mcp_comment_overlay_add(
    api_client: TestClient,
    mcp_token: str,
    integration_settings: Settings,
    api_account: tuple[str, str],
) -> None:
    """评论工具可用 uid: 引用关联只读日历中的 overlay-add。"""
    target_ref = await _seed_overlay(integration_settings, api_account[0])
    created = _ok(
        api_client,
        mcp_token,
        "comment_create",
        target_type="event",
        target_ref=target_ref,
        body="overlay comment",
    )
    listed = _ok(
        api_client,
        mcp_token,
        "comment_list",
        target_type="event",
        target_ref=target_ref,
    )
    assert [row["id"] for row in listed["items"]] == [created["id"]]
