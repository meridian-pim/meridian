"""服务端提醒配置与逐提供商可重试 outbox。

Revision ID: 0031
Revises: 0030
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """创建提醒设置、通知去重记录与提供商投递 outbox。"""
    op.execute(
        """
        CREATE TABLE user_reminder_settings (
            user_id     BIGINT       NOT NULL,
            config      JSONB        NOT NULL DEFAULT '{}'::jsonb,
            updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_user_reminder_settings PRIMARY KEY (user_id),
            CONSTRAINT fk_user_reminder_settings_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )
    op.execute(
        """
        CREATE TABLE reminder_notifications (
            id          BIGSERIAL    NOT NULL,
            user_id     BIGINT       NOT NULL,
            event_key   TEXT         NOT NULL,
            type        TEXT         NOT NULL,
            title       TEXT         NOT NULL,
            body        TEXT         NOT NULL,
            tag         TEXT,
            created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_reminder_notifications PRIMARY KEY (id),
            CONSTRAINT fk_reminder_notifications_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            CONSTRAINT uq_reminder_notifications_event UNIQUE (user_id, event_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_reminder_notifications_created "
        "ON reminder_notifications (created_at)"
    )
    op.execute(
        """
        CREATE TABLE reminder_provider_deliveries (
            id               BIGSERIAL    NOT NULL,
            notification_id  BIGINT       NOT NULL,
            provider_id      TEXT         NOT NULL,
            status           TEXT         NOT NULL DEFAULT 'pending',
            attempts         INTEGER      NOT NULL DEFAULT 0,
            next_attempt_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            locked_at        TIMESTAMPTZ,
            sent_at          TIMESTAMPTZ,
            last_error       TEXT,
            CONSTRAINT pk_reminder_provider_deliveries PRIMARY KEY (id),
            CONSTRAINT fk_reminder_provider_deliveries_notification_id_reminder_notifications
                FOREIGN KEY (notification_id) REFERENCES reminder_notifications(id) ON DELETE CASCADE,
            CONSTRAINT uq_reminder_provider_deliveries_notification_provider
                UNIQUE (notification_id, provider_id),
            CONSTRAINT ck_reminder_provider_deliveries_status
                CHECK (status IN ('pending', 'sent', 'skipped'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_reminder_provider_deliveries_pending "
        "ON reminder_provider_deliveries (status, next_attempt_at, locked_at)"
    )
    op.execute(
        "CREATE INDEX ix_reminder_provider_deliveries_notification "
        "ON reminder_provider_deliveries (notification_id)"
    )


def downgrade() -> None:
    """删除提醒 outbox 与用户设置表。"""
    op.execute("DROP TABLE IF EXISTS reminder_provider_deliveries")
    op.execute("DROP TABLE IF EXISTS reminder_notifications")
    op.execute("DROP TABLE IF EXISTS user_reminder_settings")
