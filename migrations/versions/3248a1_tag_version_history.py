"""标签版本与变更历史初始表结构

Revision ID: 3248a1
Revises:
Create Date: 2026-03-09

建 4 张表：taxonomy_tag / taxonomy_tag_version / taxonomy_tag_history / audit_log。
统一字段：id、org_id、site_id、created_at、created_by、updated_at、deleted_at。
别名与前后值用 JSONB（PostgreSQL 16），SQLite 上退化为 JSON；UUID 用 sa.Uuid()，
PostgreSQL 落成 uuid 类型。迁移在 SQLite 与 PostgreSQL 16 上都能跑。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3248a1"
down_revision = None
branch_labels = None
depends_on = None


def _json():
    """PostgreSQL 用 JSONB，其它方言用 JSON。"""

    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "taxonomy_tag",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("definition", sa.Text(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("aliases", _json(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_by", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["taxonomy_tag.id"], name="fk_tag_parent", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "code", name="uq_tag_org_code"),
    )
    op.create_index("ix_tag_org_status", "taxonomy_tag", ["org_id", "status"])
    op.create_index("ix_tag_parent", "taxonomy_tag", ["org_id", "parent_id"])

    op.create_table(
        "taxonomy_tag_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("definition", sa.Text(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("aliases", _json(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "effective_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "actor", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_by", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tag_id"],
            ["taxonomy_tag.id"],
            name="fk_tag_version_tag",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "org_id", "tag_id", "version", name="uq_tag_version_org_tag_version"
        ),
    )
    op.create_index(
        "ix_tag_version_lookup", "taxonomy_tag_version", ["org_id", "tag_id", "version"]
    )

    op.create_table(
        "taxonomy_tag_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.Column("version_from", sa.Integer(), nullable=False),
        sa.Column("version_to", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False, server_default="update"),
        sa.Column("before_name", sa.String(length=128), nullable=True),
        sa.Column("after_name", sa.String(length=128), nullable=True),
        sa.Column("before_definition", sa.Text(), nullable=True),
        sa.Column("after_definition", sa.Text(), nullable=True),
        sa.Column("before_parent_id", sa.Uuid(), nullable=True),
        sa.Column("after_parent_id", sa.Uuid(), nullable=True),
        sa.Column("before_aliases", _json(), nullable=True),
        sa.Column("after_aliases", _json(), nullable=True),
        sa.Column("changed_fields", _json(), nullable=True),
        sa.Column(
            "actor", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column(
            "operated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_by", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tag_id"],
            ["taxonomy_tag.id"],
            name="fk_tag_history_tag",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_tag_history_tag_at",
        "taxonomy_tag_history",
        ["org_id", "tag_id", "operated_at"],
    )
    op.create_index(
        "ix_tag_history_tag_version",
        "taxonomy_tag_history",
        ["org_id", "tag_id", "version_to"],
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("object_type", sa.String(length=48), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column(
            "actor", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column("payload", _json(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_by", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_org_object", "audit_log", ["org_id", "object_type", "object_id"]
    )
    op.create_index("ix_audit_org_created", "audit_log", ["org_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_org_created", table_name="audit_log")
    op.drop_index("ix_audit_org_object", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("ix_tag_history_tag_version", table_name="taxonomy_tag_history")
    op.drop_index("ix_tag_history_tag_at", table_name="taxonomy_tag_history")
    op.drop_table("taxonomy_tag_history")
    op.drop_index("ix_tag_version_lookup", table_name="taxonomy_tag_version")
    op.drop_table("taxonomy_tag_version")
    op.drop_index("ix_tag_parent", table_name="taxonomy_tag")
    op.drop_index("ix_tag_org_status", table_name="taxonomy_tag")
    op.drop_table("taxonomy_tag")
