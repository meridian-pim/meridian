"""为插件快照区分同一资源行的不同生命周期。"""

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """已有资源从第零代开始，软删除推进代次。"""
    op.execute("ALTER TABLE dav_resources ADD COLUMN generation BIGINT NOT NULL DEFAULT 0")


def downgrade() -> None:
    """降级将丢失代次信息，重新升级时应重建插件归属基线。"""
    op.execute("ALTER TABLE dav_resources DROP COLUMN generation")
