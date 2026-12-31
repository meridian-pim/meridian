"""保留计时冲突原意和本人裁决，按实际提交顺序延续联动链。"""

from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """旧冲突全部保持待处理。应用时从原序列另取提交顺序，不改回执编号。"""
    op.execute("""
        ALTER TABLE timer_operations
            ADD COLUMN decision text,
            ADD COLUMN resolved_at timestamptz,
            ADD COLUMN applied_order bigint,
            ADD CONSTRAINT ck_timer_operations_decision CHECK (
                (decision IS NULL AND resolved_at IS NULL AND applied_order IS NULL)
                OR (reason IS NOT NULL AND decision IS NOT NULL AND resolved_at IS NOT NULL AND (
                    (decision = 'keep' AND applied_order IS NULL)
                    OR (decision = 'apply' AND applied_order IS NOT NULL AND record_id IS NOT NULL
                        AND record_version IS NOT NULL AND version IS NOT NULL)
                ))
            )
    """)
    op.execute("""
        CREATE INDEX ix_timer_operations_effective
        ON timer_operations (user_id, COALESCE(applied_order, id))
        WHERE reason IS NULL OR applied_order IS NOT NULL
    """)
    op.execute("""
        CREATE INDEX ix_timer_operations_review
        ON timer_operations (user_id, id) WHERE reason IS NOT NULL AND decision IS NULL
    """)


def downgrade() -> None:
    """旧宿主无法识别裁决后的链头，已有裁决时拒绝破坏性降级。"""
    op.execute("""
        LOCK TABLE timer_operations IN ACCESS EXCLUSIVE MODE
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM timer_operations WHERE decision IS NOT NULL) THEN
                RAISE EXCEPTION 'timer decisions exist; cannot downgrade safely';
            END IF;
        END $$
    """)
    op.execute("""
        ALTER TABLE timer_operations DROP COLUMN decision,
            DROP COLUMN resolved_at, DROP COLUMN applied_order
    """)
