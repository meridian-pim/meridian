"""dav_core: dav_collections / dav_resources

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE dav_collections (
            id                   BIGSERIAL PRIMARY KEY,
            user_id              BIGINT      NOT NULL REFERENCES users(id),
            type                 TEXT        NOT NULL,
            slug                 TEXT        NOT NULL,
            name                 TEXT        NOT NULL,
            description          TEXT,
            color                TEXT,
            display_order        INTEGER     NOT NULL DEFAULT 0,
            source_type          TEXT        NOT NULL DEFAULT 'local',
            supported_components TEXT[]      NOT NULL DEFAULT '{VEVENT,VTODO}',
            calendar_timezone    TEXT,
            sync_seq             BIGINT      NOT NULL DEFAULT 0,
            min_valid_seq        BIGINT      NOT NULL DEFAULT 0,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            deleted_at           TIMESTAMPTZ,
            CONSTRAINT ck_dav_collections_type
                CHECK (type IN ('calendar', 'addressbook')),
            CONSTRAINT ck_dav_collections_source_type
                CHECK (source_type IN ('local', 'external', 'generated'))
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_dav_collections_slug
            ON dav_collections (user_id, type, slug) WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE TABLE dav_resources (
            id                  BIGSERIAL PRIMARY KEY,
            collection_id       BIGINT      NOT NULL REFERENCES dav_collections(id),
            href                TEXT        NOT NULL,
            uid                 TEXT,
            component_type      TEXT        NOT NULL,
            raw_data            TEXT        NOT NULL,
            content_type        TEXT        NOT NULL,
            etag                TEXT        NOT NULL,
            content_hash        TEXT        NOT NULL,
            size_bytes          INTEGER     NOT NULL,
            source_type         TEXT        NOT NULL DEFAULT 'local',
            external_source_id  BIGINT,
            external_href       TEXT,
            external_etag       TEXT,
            generated_from_id   BIGINT      REFERENCES dav_resources(id),
            generated_kind      TEXT,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            deleted_at          TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_dav_resources_href
            ON dav_resources (collection_id, href)
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_dav_resources_uid
            ON dav_resources (collection_id, uid)
            WHERE deleted_at IS NULL AND uid IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE INDEX ix_dav_resources_live
            ON dav_resources (collection_id, component_type) WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE INDEX ix_dav_resources_generated_from
            ON dav_resources (generated_from_id) WHERE generated_from_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dav_resources")
    op.execute("DROP TABLE IF EXISTS dav_collections")
