"""calendar_projection: calendar_index / calendar_occurrences

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE calendar_index (
            resource_id       BIGINT PRIMARY KEY REFERENCES dav_resources(id) ON DELETE CASCADE,
            collection_id     BIGINT      NOT NULL REFERENCES dav_collections(id),
            component_type    TEXT        NOT NULL,
            summary           TEXT,
            description       TEXT,
            location          TEXT,
            time_type         TEXT        NOT NULL,
            tzid              TEXT,
            dtstart_utc       TIMESTAMPTZ,
            dtend_utc         TIMESTAMPTZ,
            dtstart_local     TIMESTAMP,
            dtend_local       TIMESTAMP,
            is_all_day        BOOLEAN     NOT NULL DEFAULT FALSE,
            due_utc           TIMESTAMPTZ,
            completed_utc     TIMESTAMPTZ,
            percent_complete  SMALLINT,
            status            TEXT,
            priority          SMALLINT,
            classification    TEXT,
            sequence          INTEGER     NOT NULL DEFAULT 0,
            is_recurring      BOOLEAN     NOT NULL DEFAULT FALSE,
            recurrence_until  TIMESTAMPTZ,
            has_alarms        BOOLEAN     NOT NULL DEFAULT FALSE,
            search_vector     tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('simple', coalesce(summary, '')),     'A') ||
                setweight(to_tsvector('simple', coalesce(location, '')),    'B') ||
                setweight(to_tsvector('simple', coalesce(description, '')), 'C')
            ) STORED
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_calendar_index_range
            ON calendar_index (collection_id, dtstart_utc, dtend_utc)
        """
    )
    op.execute("CREATE INDEX ix_calendar_index_due ON calendar_index (collection_id, due_utc)")
    op.execute(
        "CREATE INDEX ix_calendar_index_search ON calendar_index USING GIN (search_vector)"
    )
    op.execute(
        """
        CREATE INDEX ix_calendar_index_summary
            ON calendar_index USING GIN (summary gin_trgm_ops)
        """
    )
    op.execute(
        """
        CREATE TABLE calendar_occurrences (
            id             BIGSERIAL PRIMARY KEY,
            resource_id    BIGINT      NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            collection_id  BIGINT      NOT NULL REFERENCES dav_collections(id),
            recurrence_id  TEXT,
            instance_start TIMESTAMPTZ NOT NULL,
            instance_end   TIMESTAMPTZ NOT NULL,
            instance_start_local TIMESTAMP NOT NULL,
            is_exception   BOOLEAN     NOT NULL DEFAULT FALSE,
            is_cancelled   BOOLEAN     NOT NULL DEFAULT FALSE,
            instance_range tstzrange GENERATED ALWAYS AS
                (tstzrange(instance_start, instance_end, '[)')) STORED
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_calendar_occurrences
            ON calendar_occurrences (resource_id, instance_start)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_calendar_occurrences_overlap
            ON calendar_occurrences USING GIST (collection_id, instance_range)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS calendar_occurrences")
    op.execute("DROP TABLE IF EXISTS calendar_index")
