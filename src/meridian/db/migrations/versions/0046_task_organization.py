"""个人项目与待办层级，已有资源无需回填。"""

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """只增加归属表，不改写 DAV 资源。"""
    op.execute("""
        CREATE TABLE task_projects (
            id bigserial PRIMARY KEY,
            user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name text NOT NULL,
            UNIQUE (user_id, name),
            UNIQUE (user_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE task_links (
            resource_id bigint PRIMARY KEY REFERENCES dav_resources(id) ON DELETE CASCADE,
            user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_id bigint,
            parent_id bigint REFERENCES dav_resources(id) ON DELETE SET NULL,
            FOREIGN KEY (user_id, project_id) REFERENCES task_projects(user_id, id),
            CONSTRAINT ck_task_links_distinct_parent CHECK (resource_id <> parent_id)
        )
    """)
    op.create_index("ix_task_links_user_project", "task_links", ["user_id", "project_id"])
    op.create_index("ix_task_links_parent", "task_links", ["parent_id"])


def downgrade() -> None:
    """回退会丢弃项目和归属，所有待办及其原文保留。"""
    op.drop_table("task_links")
    op.drop_table("task_projects")
