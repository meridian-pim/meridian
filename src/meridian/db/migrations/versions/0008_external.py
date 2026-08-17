"""external: external_sources / external_collections

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE external_sources (
            id                    BIGSERIAL PRIMARY KEY,
            user_id               BIGINT      NOT NULL REFERENCES users(id),
            name                  TEXT        NOT NULL,
            kind                  TEXT        NOT NULL,
            base_url              TEXT        NOT NULL,
            username              TEXT,
            encrypted_credentials BYTEA,
            sync_interval_seconds INTEGER     NOT NULL DEFAULT 3600,
            enabled               BOOLEAN     NOT NULL DEFAULT TRUE,
            last_sync_at          TIMESTAMPTZ,
            last_success_at       TIMESTAMPTZ,
            last_error            TEXT,
            consecutive_failures  INTEGER     NOT NULL DEFAULT 0,
            created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            deleted_at            TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE TABLE external_collections (
            id                  BIGSERIAL PRIMARY KEY,
            source_id           BIGINT  NOT NULL REFERENCES external_sources(id) ON DELETE CASCADE,
            remote_href         TEXT    NOT NULL,
            remote_display_name TEXT,
            remote_sync_token   TEXT,
            remote_ctag         TEXT,
            local_collection_id BIGINT  REFERENCES dav_collections(id),
            enabled             BOOLEAN NOT NULL DEFAULT TRUE,
            last_sync_at        TIMESTAMPTZ,
            last_error          TEXT
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_external_collections
            ON external_collections (source_id, remote_href)
        """
    )
    op.execute(
        """
        ALTER TABLE dav_resources
            ADD CONSTRAINT fk_dav_resources_external_source_id_external_sources
            FOREIGN KEY (external_source_id) REFERENCES external_sources(id)
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE dav_resources
            DROP CONSTRAINT IF EXISTS fk_dav_resources_external_source_id_external_sources
        """
    )
    op.execute("DROP TABLE IF EXISTS external_collections")
    op.execute("DROP TABLE IF EXISTS external_sources")
