"""contact_projection

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE contact_index (
            resource_id     BIGINT PRIMARY KEY REFERENCES dav_resources(id) ON DELETE CASCADE,
            collection_id   BIGINT      NOT NULL REFERENCES dav_collections(id),
            display_name    TEXT,
            sort_name       TEXT,
            family_name     TEXT,
            given_name      TEXT,
            additional_name TEXT,
            name_prefix     TEXT,
            name_suffix     TEXT,
            nickname        TEXT,
            organization    TEXT,
            job_title       TEXT,
            notes           TEXT,
            has_photo       BOOLEAN     NOT NULL DEFAULT FALSE,
            photo_hash      TEXT,
            custom_fields   JSONB       NOT NULL DEFAULT '{}',
            search_vector   tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('simple', coalesce(display_name, '')), 'A') ||
                setweight(to_tsvector('simple', coalesce(organization, '')), 'B') ||
                setweight(to_tsvector('simple', coalesce(nickname, '')),     'B') ||
                setweight(to_tsvector('simple', coalesce(notes, '')),        'C')
            ) STORED
        )
        """
    )
    op.execute("CREATE INDEX ix_contact_index_search ON contact_index USING GIN (search_vector)")
    op.execute(
        """
        CREATE INDEX ix_contact_index_name
            ON contact_index USING GIN (display_name gin_trgm_ops)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_contact_index_custom
            ON contact_index USING GIN (custom_fields jsonb_path_ops)
        """
    )
    op.execute("CREATE INDEX ix_contact_index_sort ON contact_index (collection_id, sort_name)")
    op.execute(
        """
        CREATE TABLE contact_emails (
            id           BIGSERIAL PRIMARY KEY,
            resource_id  BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            value        TEXT     NOT NULL,
            label        TEXT,
            is_preferred BOOLEAN  NOT NULL DEFAULT FALSE,
            position     SMALLINT NOT NULL DEFAULT 0
        )
        """
    )
    op.execute("CREATE INDEX ix_contact_emails_value ON contact_emails (lower(value))")
    op.execute(
        """
        CREATE TABLE contact_phones (
            id            BIGSERIAL PRIMARY KEY,
            resource_id   BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            value         TEXT     NOT NULL,
            value_digits  TEXT     NOT NULL,
            label         TEXT,
            is_preferred  BOOLEAN  NOT NULL DEFAULT FALSE,
            position      SMALLINT NOT NULL DEFAULT 0
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_contact_phones_digits
            ON contact_phones USING GIN (value_digits gin_trgm_ops)
        """
    )
    op.execute(
        """
        CREATE TABLE contact_addresses (
            id          BIGSERIAL PRIMARY KEY,
            resource_id BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            label       TEXT,
            street      TEXT,
            locality    TEXT,
            region      TEXT,
            postal_code TEXT,
            country     TEXT,
            formatted   TEXT,
            position    SMALLINT NOT NULL DEFAULT 0
        )
        """
    )
    op.execute(
        """
        CREATE TABLE contact_dates (
            id          BIGSERIAL PRIMARY KEY,
            resource_id BIGINT   NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            kind        TEXT     NOT NULL,
            label       TEXT,
            year        SMALLINT,
            month       SMALLINT NOT NULL,
            day         SMALLINT NOT NULL,
            position    SMALLINT NOT NULL DEFAULT 0
        )
        """
    )
    op.execute("CREATE INDEX ix_contact_dates_md ON contact_dates (month, day)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS contact_dates")
    op.execute("DROP TABLE IF EXISTS contact_addresses")
    op.execute("DROP TABLE IF EXISTS contact_phones")
    op.execute("DROP TABLE IF EXISTS contact_emails")
    op.execute("DROP TABLE IF EXISTS contact_index")
