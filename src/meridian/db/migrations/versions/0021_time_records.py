"""time_records sidecar + users.time_reminder_lead_minutes

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN time_reminder_lead_minutes SMALLINT NOT NULL DEFAULT 10
        """
    )
    op.execute(
        """
        ALTER TABLE users
            ADD CONSTRAINT ck_users_time_reminder_lead_minutes
            CHECK (
                time_reminder_lead_minutes >= 0
                AND time_reminder_lead_minutes <= 1440
            )
        """
    )
    op.execute(
        """
        CREATE TABLE time_records (
            id                    BIGSERIAL    NOT NULL,
            user_id               BIGINT       NOT NULL,
            description           TEXT         NOT NULL DEFAULT '',
            started_at            TIMESTAMPTZ  NOT NULL,
            ended_at              TIMESTAMPTZ,
            linked_resource_id    BIGINT,
            linked_component_type TEXT,
            linked_summary        TEXT,
            planned_end_at        TIMESTAMPTZ,
            reminded_at           TIMESTAMPTZ,
            overrun_reminded_at   TIMESTAMPTZ,
            created_at            TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at            TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_time_records PRIMARY KEY (id),
            CONSTRAINT fk_time_records_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id),
            CONSTRAINT fk_time_records_linked_resource_id_dav_resources
                FOREIGN KEY (linked_resource_id)
                REFERENCES dav_resources(id) ON DELETE SET NULL,
            CONSTRAINT ck_time_records_range
                CHECK (ended_at IS NULL OR ended_at >= started_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_time_records_user_started "
        "ON time_records (user_id, started_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_time_records_running ON time_records (user_id) "
        "WHERE ended_at IS NULL"
    )
    op.execute(
        "CREATE INDEX ix_time_records_linked ON time_records (linked_resource_id) "
        "WHERE linked_resource_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS time_records")
    op.execute(
        "ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_time_reminder_lead_minutes"
    )
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS time_reminder_lead_minutes")
