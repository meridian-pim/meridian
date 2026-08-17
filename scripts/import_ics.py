"""Temporary ICS importer (Import API is Phase 5).

Usage:
  uv run python scripts/import_ics.py --username USER --collection calendar file1.ics file2.ics

Multi-UID files are split into one DAV resource per UID; shared VTIMEZONE
components are copied into each resource. A file that already has a single
UID is imported as-is. Use --update to overwrite an existing live UID
instead of skipping.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import get_settings
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.ids import is_valid_href
from meridian.db.models.resource import DavResource
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import CollectionType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, find_main_components, parse_tree


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import .ics files into a calendar collection (temporary; Phase 5 adds the API)."
    )
    parser.add_argument("--username", required=True, help="Existing Meridian username")
    parser.add_argument(
        "--collection",
        default=RuntimeSettings.defaults().collections.default_calendar_slug,
        help="Calendar slug (default: collections.default_calendar_slug)",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Overwrite an existing live resource with the same UID",
    )
    parser.add_argument(
        "files",
        nargs="+",
        type=Path,
        help="One or more .ics files",
    )
    return parser


def split_by_uid(raw: bytes) -> list[tuple[str, bytes]]:
    """Return (uid, ics-bytes) per UID. Single-UID calendars keep the original bytes."""
    tree = parse_tree(raw)
    if tree.name != "VCALENDAR":
        raise InvalidPayloadError("根组件必须是 VCALENDAR")
    mains = find_main_components(tree)
    if not mains:
        raise InvalidPayloadError("缺少 VEVENT / VTODO / VJOURNAL")
    grouped: dict[str, list[CalComponent]] = defaultdict(list)
    for component in mains:
        uid = (component.text("UID") or "").strip()
        if not uid:
            raise InvalidPayloadError("组件缺少 UID")
        grouped[uid].append(component)
    if len(grouped) == 1:
        uid = next(iter(grouped))
        return [(uid, raw)]
    timezones = [child for child in tree.components if child.name == "VTIMEZONE"]
    pieces: list[tuple[str, bytes]] = []
    for uid, components in grouped.items():
        cal = CalComponent(
            name="VCALENDAR",
            props=list(tree.props),
            components=[*timezones, *components],
        )
        pieces.append((uid, serialize(cal)))
    return pieces


def _href_for_import() -> str:
    href = f"{uuid.uuid4().hex[:16]}.ics"
    if not is_valid_href(href):
        msg = f"generated href is invalid: {href}"
        raise RuntimeError(msg)
    return href


async def _live_by_uid(session: AsyncSession, collection_id: int, uid: str) -> DavResource | None:
    stmt = select(DavResource).where(
        DavResource.collection_id == collection_id,
        DavResource.uid == uid,
        DavResource.deleted_at.is_(None),
    )
    return await session.scalar(stmt)


async def import_files(
    session: AsyncSession,
    runtime: RuntimeSettings,
    *,
    username: str,
    collection_slug: str,
    files: list[Path],
    update: bool,
) -> int:
    user = await UserService().get_by_username(session, username)
    collection = await CollectionService().get_by_slug(
        session, user.id, CollectionType.CALENDAR, collection_slug
    )
    resources = ResourceService(runtime)
    meta = WriteMeta(actor_type="user", actor_id=user.id, source="import")
    imported = 0
    skipped = 0
    failed = 0

    for path in files:
        try:
            raw = await asyncio.to_thread(path.read_bytes)
            pieces = split_by_uid(raw)
        except (OSError, InvalidPayloadError) as exc:
            failed += 1
            sys.stderr.write(f"{path}: {exc}\n")
            continue

        for uid, payload in pieces:
            existing = await _live_by_uid(session, collection.id, uid)
            if existing is not None and not update:
                skipped += 1
                sys.stdout.write(f"skip {path} uid={uid} (already exists href={existing.href})\n")
                continue
            href = existing.href if existing is not None else _href_for_import()
            try:
                result = await resources.put(
                    session,
                    collection_id=collection.id,
                    href=href,
                    raw_data=payload,
                    meta=meta,
                )
            except (ConflictError, InvalidPayloadError) as exc:
                failed += 1
                sys.stderr.write(f"{path} uid={uid}: {exc}\n")
                continue
            imported += 1
            action = "updated" if existing is not None else "created"
            sys.stdout.write(f"{action} {path} uid={uid} href={result.href}\n")

    sys.stdout.write(f"imported={imported} skipped={skipped} failed={failed}\n")
    return 1 if failed else 0


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            try:
                runtime = await AppSettingsService().get_snapshot(session)
                return await import_files(
                    session,
                    runtime,
                    username=args.username,
                    collection_slug=args.collection,
                    files=list(args.files),
                    update=args.update,
                )
            except NotFoundError as exc:
                sys.stderr.write(f"{exc.message}\n")
                return 1
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
