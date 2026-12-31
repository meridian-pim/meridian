"""项目目录、日程关联和工时归属。旧项目保留原编号并位于根目录。"""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """项目关联独立于 DAV 和计时版本。"""
    op.execute("""
        CREATE TABLE project_folders (
            id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name text NOT NULL, parent_id bigint, UNIQUE(user_id,id),
            FOREIGN KEY(user_id,parent_id) REFERENCES project_folders(user_id,id),
            CHECK (id <> parent_id)
        )
    """)
    op.execute("""
        ALTER TABLE task_projects ADD COLUMN folder_id bigint,
        ADD CONSTRAINT fk_task_projects_folder FOREIGN KEY(user_id,folder_id)
        REFERENCES project_folders(user_id,id)
    """)
    op.execute("ALTER TABLE task_links ADD COLUMN project_version bigint NOT NULL DEFAULT 0")
    op.execute("""
        ALTER TABLE time_records ADD COLUMN project_id bigint,
        ADD COLUMN project_version bigint NOT NULL DEFAULT 0,
        ADD CONSTRAINT fk_time_records_project FOREIGN KEY(user_id,project_id)
        REFERENCES task_projects(user_id,id)
    """)
    op.execute("CREATE INDEX ix_time_records_project ON time_records (user_id,project_id)")


def downgrade() -> None:
    """仅在不会丢失目录、日程或工时归属时允许回退。"""
    op.execute("LOCK TABLE project_folders, task_links, time_records IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM project_folders)
            OR EXISTS (SELECT FROM time_records WHERE project_id IS NOT NULL)
            OR EXISTS (SELECT FROM task_links l JOIN dav_resources r ON r.id=l.resource_id
                WHERE r.component_type='VEVENT' AND l.project_id IS NOT NULL) THEN
                RAISE EXCEPTION 'project associations exist; cannot downgrade safely';
            END IF;
            DELETE FROM task_links l USING dav_resources r
                WHERE l.resource_id=r.id AND r.component_type='VEVENT';
        END $$
    """)
    op.execute("ALTER TABLE time_records DROP COLUMN project_id, DROP COLUMN project_version")
    op.execute("ALTER TABLE task_links DROP COLUMN project_version")
    op.execute("ALTER TABLE task_projects DROP COLUMN folder_id")
    op.drop_table("project_folders")
