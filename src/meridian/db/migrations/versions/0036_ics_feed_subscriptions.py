"""为外部 ICS 订阅保存加密 URL、目标日历与同步状态。"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """添加 ICS 来源所需的加密地址与目标映射字段。"""
    op.execute(
        """
        ALTER TABLE external_sources
            ADD COLUMN encrypted_url BYTEA,
            ADD COLUMN target_collection_id BIGINT,
            ADD COLUMN conflict_policy TEXT NOT NULL DEFAULT 'skip',
            ADD COLUMN remote_etag TEXT,
            ADD COLUMN remote_last_modified TEXT,
            ADD CONSTRAINT fk_external_sources_target_collection_id_dav_collections
                FOREIGN KEY (target_collection_id) REFERENCES dav_collections(id),
            ADD CONSTRAINT ck_external_sources_conflict_policy
                CHECK (conflict_policy IN ('skip', 'overwrite', 'duplicate'))
        """
    )
    op.execute(
        "CREATE INDEX ix_external_sources_target_collection_id "
        "ON external_sources (target_collection_id) WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    """移除 ICS 订阅字段。"""
    op.execute("DROP INDEX IF EXISTS ix_external_sources_target_collection_id")
    op.execute(
        "ALTER TABLE external_sources "
        "DROP CONSTRAINT IF EXISTS ck_external_sources_conflict_policy, "
        "DROP CONSTRAINT IF EXISTS fk_external_sources_target_collection_id_dav_collections, "
        "DROP COLUMN IF EXISTS remote_last_modified, "
        "DROP COLUMN IF EXISTS remote_etag, "
        "DROP COLUMN IF EXISTS conflict_policy, "
        "DROP COLUMN IF EXISTS target_collection_id, "
        "DROP COLUMN IF EXISTS encrypted_url"
    )
