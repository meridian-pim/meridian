"""task_sort_presets —— 账号级待办排序预设

Revision ID: 0022
Revises: 0021
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE task_sort_presets (
            id          BIGSERIAL    NOT NULL,
            user_id     BIGINT       NOT NULL,
            name        TEXT         NOT NULL,
            keys        JSONB        NOT NULL,
            is_default  BOOLEAN      NOT NULL DEFAULT FALSE,
            created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_task_sort_presets PRIMARY KEY (id),
            CONSTRAINT fk_task_sort_presets_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id),
            CONSTRAINT uq_task_sort_presets_user_id_name UNIQUE (user_id, name)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_task_sort_presets_user_default "
        "ON task_sort_presets (user_id) WHERE is_default"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS task_sort_presets")
