"""保存短期覆盖层撤销标记。"""

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """创建按用户和 UID 隔离的撤销标记。"""
    op.execute("""
        CREATE TABLE calendar_overlay_undo (
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            collection_id BIGINT NOT NULL REFERENCES dav_collections(id) ON DELETE CASCADE,
            uid TEXT NOT NULL,
            revision BIGINT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, collection_id, uid)
        )
    """)
    op.execute("""
        CREATE TABLE calendar_overlay_uid_rev (
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            collection_id BIGINT NOT NULL REFERENCES dav_collections(id) ON DELETE CASCADE,
            uid TEXT NOT NULL,
            revision BIGINT NOT NULL,
            PRIMARY KEY (user_id, collection_id, uid)
        )
    """)
    op.execute("""
        CREATE TABLE calendar_overlay_collection_rev (
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            collection_id BIGINT NOT NULL REFERENCES dav_collections(id) ON DELETE CASCADE,
            revision BIGINT NOT NULL,
            PRIMARY KEY (user_id, collection_id)
        )
    """)


def downgrade() -> None:
    """移除短期撤销标记。"""
    op.execute("DROP TABLE calendar_overlay_collection_rev")
    op.execute("DROP TABLE calendar_overlay_uid_rev")
    op.execute("DROP TABLE calendar_overlay_undo")
