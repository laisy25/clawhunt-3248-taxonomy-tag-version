"""字典与标签中心的数据模型（工单 S2-TAX-003：标签版本与变更历史）。

统一约定：每张业务表都带 id(UUID) / org_id / site_id / created_at / created_by /
updated_at / deleted_at；删除只做软删除，不清物理行。

版本口径：
- ``taxonomy_tag.version`` 是该标签「当前生效版本」，建标签时为 1，每次生效的修改 +1；
- ``taxonomy_tag_version`` 一版一行，存该版本生效时的完整快照（供 ``?version=n`` 直接取）；
- ``taxonomy_tag_history`` 一次修改一行，存名称/定义/上级/别名的修改前后值与操作人、时间。
两条记录与主表的版本自增在同一个事务里写，任何一步失败整笔回滚。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, new_id, utcnow


def json_payload():
    """JSON 列：PostgreSQL 上用 JSONB（可建索引），SQLite 上退化为 JSON。"""

    return JSON().with_variant(JSONB(), "postgresql")


class Tag(Base):
    """标签主表：``parent_id`` 自引用表达层级，业务键是 (org_id, code)。"""

    __tablename__ = "taxonomy_tag"
    __table_args__ = (
        UniqueConstraint("org_id", "code", name="uq_tag_org_code"),
        Index("ix_tag_org_status", "org_id", "status"),
        Index("ix_tag_parent", "org_id", "parent_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("taxonomy_tag.id", ondelete="RESTRICT", name="fk_tag_parent"),
        nullable=True,
    )
    aliases: Mapped[list | None] = mapped_column(json_payload(), nullable=True, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TagVersion(Base):
    """版本快照：一版一行，``(org_id, tag_id, version)`` 唯一，重复写会被约束挡下。"""

    __tablename__ = "taxonomy_tag_version"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "tag_id", "version", name="uq_tag_version_org_tag_version"
        ),
        Index("ix_tag_version_lookup", "org_id", "tag_id", "version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tag_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("taxonomy_tag.id", ondelete="CASCADE", name="fk_tag_version_tag"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    aliases: Mapped[list | None] = mapped_column(json_payload(), nullable=True, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TagHistory(Base):
    """变更历史：一次生效修改一行，记录修改前后的名称/定义/上级/别名与操作人、时间。"""

    __tablename__ = "taxonomy_tag_history"
    __table_args__ = (
        Index("ix_tag_history_tag_at", "org_id", "tag_id", "operated_at"),
        Index("ix_tag_history_tag_version", "org_id", "tag_id", "version_to"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tag_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("taxonomy_tag.id", ondelete="CASCADE", name="fk_tag_history_tag"),
        nullable=False,
    )
    version_from: Mapped[int] = mapped_column(Integer, nullable=False)
    version_to: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False, default="update")
    before_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    after_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    before_definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    before_parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    after_parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    before_aliases: Mapped[list | None] = mapped_column(json_payload(), nullable=True)
    after_aliases: Mapped[list | None] = mapped_column(json_payload(), nullable=True)
    changed_fields: Mapped[list | None] = mapped_column(json_payload(), nullable=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    operated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AuditLog(Base):
    """跨模块留痕：建标签、改标签、回滚都落一条，按 org 隔离。"""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_org_object", "org_id", "object_type", "object_id"),
        Index("ix_audit_org_created", "org_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    object_type: Mapped[str] = mapped_column(String(48), nullable=False)
    object_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    payload: Mapped[dict | None] = mapped_column(json_payload(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
