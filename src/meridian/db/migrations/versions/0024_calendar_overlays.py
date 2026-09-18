"""calendar_overlays —— 只读日历覆盖层 sidecar。

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE calendar_overlays_rev_seq")
    op.execute(
        """
        CREATE TABLE calendar_overlays (
            id              BIGSERIAL    NOT NULL,
            user_id         BIGINT       NOT NULL,
            collection_id   BIGINT       NOT NULL,
            uid             TEXT         NOT NULL,
            resource_id     BIGINT,
            kind            TEXT         NOT NULL,
            scope           TEXT         NOT NULL,
            recurrence_id   TEXT,
            range_start     TIMESTAMPTZ,
            patch           JSONB        NOT NULL DEFAULT '{}'::jsonb,
            overlay_rev     BIGINT       NOT NULL DEFAULT nextval('calendar_overlays_rev_seq'),
            created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_calendar_overlays PRIMARY KEY (id),
            CONSTRAINT fk_calendar_overlays_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id),
            CONSTRAINT fk_calendar_overlays_collection_id_dav_collections
                FOREIGN KEY (collection_id) REFERENCES dav_collections(id) ON DELETE CASCADE,
            CONSTRAINT fk_calendar_overlays_resource_id_dav_resources
                FOREIGN KEY (resource_id) REFERENCES dav_resources(id) ON DELETE SET NULL,
            CONSTRAINT ck_calendar_overlays_kind
                CHECK (kind IN ('add', 'patch', 'hide')),
            CONSTRAINT ck_calendar_overlays_scope
                CHECK (scope IN ('this', 'this_and_future', 'all'))
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_calendar_overlays_window
        ON calendar_overlays (
            user_id,
            collection_id,
            uid,
            kind,
            scope,
            COALESCE(recurrence_id, ''),
            COALESCE(range_start, TIMESTAMPTZ '1970-01-01+00')
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_calendar_overlays_collection
        ON calendar_overlays (user_id, collection_id, uid)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS calendar_overlays")
    op.execute("DROP SEQUENCE IF EXISTS calendar_overlays_rev_seq")
