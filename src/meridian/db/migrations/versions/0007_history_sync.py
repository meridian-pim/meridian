"""history_sync: resource_versions / collection_changes

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE resource_versions (
            id            BIGSERIAL PRIMARY KEY,
            resource_id   BIGINT      NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            version_no    INTEGER     NOT NULL,
            raw_data      TEXT,
            etag          TEXT,
            content_hash  TEXT,
            change_type   TEXT        NOT NULL,
            actor_type    TEXT        NOT NULL,
            actor_id      BIGINT,
            source        TEXT        NOT NULL,
            client_info   TEXT,
            restored_from INTEGER,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_resource_versions
            ON resource_versions (resource_id, version_no)
        """
    )
    op.execute(
        "CREATE INDEX ix_resource_versions_time ON resource_versions (created_at DESC)"
    )
    op.execute(
        """
        CREATE TABLE collection_changes (
            id            BIGSERIAL PRIMARY KEY,
            collection_id BIGINT      NOT NULL REFERENCES dav_collections(id) ON DELETE CASCADE,
            seq           BIGINT      NOT NULL,
            resource_id   BIGINT,
            href          TEXT        NOT NULL,
            change_type   TEXT        NOT NULL,
            etag          TEXT,
            changed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_collection_changes_seq
            ON collection_changes (collection_id, seq)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_collection_changes_scan
            ON collection_changes (collection_id, seq DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS collection_changes")
    op.execute("DROP TABLE IF EXISTS resource_versions")
