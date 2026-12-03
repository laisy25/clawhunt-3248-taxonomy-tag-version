"""标签版本与变更历史的领域服务。

不变式（每次生效修改都成立）：
1. ``taxonomy_tag.version`` 单调 +1，绝不跳号、绝不回退；
2. ``taxonomy_tag_version`` 恰有一行对应每个版本，内容等于该版本生效时的全量快照；
3. ``taxonomy_tag_history`` 恰有一行对应一次修改，带修改前后的名称/定义/上级/别名；
4. 三条写入在同一事务里，任何一步失败整笔回滚（不会出现「版本涨了但没有历史」）。

并发：先 ``SELECT ... FOR UPDATE`` 取行锁，再用 ``UPDATE ... WHERE version = :from``
做条件更新；rowcount=0 说明别的事务已经改过，直接 409 ``version_conflict``。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models
from ..db import utcnow
from ..errors import conflict, invalid, not_found

TAG_FIELDS = ("name", "definition", "parent_id", "aliases")


# --------------------------------------------------------------------------- #
# 序列化
# --------------------------------------------------------------------------- #
def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:  # SQLite 读回来是 naive，按 UTC 口径补齐
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _aliases(value: Any) -> list[str]:
    if not value:
        return []
    return [str(item) for item in value]


def _tag_payload(
    tag: models.Tag,
    *,
    version: int | None = None,
    effective_at: datetime | None = None,
    is_current: bool | None = None,
) -> dict[str, Any]:
    current_version = tag.version
    shown = current_version if version is None else version
    return {
        "id": str(tag.id),
        "tag_id": str(tag.id),
        "org_id": str(tag.org_id),
        "site_id": str(tag.site_id),
        "code": tag.code,
        "name": tag.name,
        "definition": tag.definition,
        "parent_id": str(tag.parent_id) if tag.parent_id else None,
        "aliases": _aliases(tag.aliases),
        "status": tag.status,
        "version": shown,
        "current_version": current_version,
        "is_current": current_version == shown if is_current is None else is_current,
        "effective_at": _iso(effective_at or tag.updated_at),
        "updated_at": _iso(tag.updated_at),
    }


def _version_payload(row: models.TagVersion, *, current_version: int) -> dict[str, Any]:
    return {
        "id": str(row.tag_id),
        "tag_id": str(row.tag_id),
        "org_id": str(row.org_id),
        "site_id": str(row.site_id),
        "version": row.version,
        "name": row.name,
        "definition": row.definition,
        "parent_id": str(row.parent_id) if row.parent_id else None,
        "aliases": _aliases(row.aliases),
        "status": row.status,
        "current_version": current_version,
        "is_current": row.version == current_version,
        "effective_at": _iso(row.effective_at),
    }


def _history_payload(row: models.TagHistory) -> dict[str, Any]:
    return {
        "history_id": str(row.id),
        "tag_id": str(row.tag_id),
        "version_from": row.version_from,
        "version_to": row.version_to,
        "action": row.action,
        "changed_fields": list(row.changed_fields or []),
        "actor": row.actor,
        "operated_at": _iso(row.operated_at),
        "note": row.note,
        "before": {
            "name": row.before_name,
            "definition": row.before_definition,
            "parent_id": str(row.before_parent_id) if row.before_parent_id else None,
            "aliases": _aliases(row.before_aliases),
        },
        "after": {
            "name": row.after_name,
            "definition": row.after_definition,
            "parent_id": str(row.after_parent_id) if row.after_parent_id else None,
            "aliases": _aliases(row.after_aliases),
        },
    }


# --------------------------------------------------------------------------- #
# 校验与归一
# --------------------------------------------------------------------------- #
def _norm_text(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip()


def _norm_aliases(values: Iterable[str] | None, *, max_count: int) -> list[str]:
    out: list[str] = []
    for raw in values or []:
        item = (raw or "").strip()
        if not item:
            continue
        if len(item) > 64:
            raise invalid(
                "alias_too_long", "别名长度不能超过 64 个字符", {"alias": item[:64]}
            )
        if item not in out:
            out.append(item)
    if len(out) > max_count:
        raise invalid(
            "too_many_aliases",
            f"别名最多 {max_count} 个",
            {"count": len(out), "max": max_count},
        )
    return out


def _load_tag(session: Session, org_id: uuid.UUID, tag_id: uuid.UUID) -> models.Tag:
    tag = session.get(models.Tag, tag_id)
    if tag is None or tag.org_id != org_id or tag.deleted_at is not None:
        raise not_found("tag_not_found", "标签不存在或已删除", {"tag_id": str(tag_id)})
    return tag


def _load_tag_for_update(
    session: Session, org_id: uuid.UUID, tag_id: uuid.UUID
) -> models.Tag:
    """取行锁：PostgreSQL 上是 ``SELECT ... FOR UPDATE``，SQLite 方言自动省略。"""

    stmt = (
        select(models.Tag)
        .where(
            models.Tag.id == tag_id,
            models.Tag.org_id == org_id,
            models.Tag.deleted_at.is_(None),
        )
        .with_for_update()
    )
    tag = session.scalars(stmt).one_or_none()
    if tag is None:
        raise not_found("tag_not_found", "标签不存在或已删除", {"tag_id": str(tag_id)})
    return tag


def _validate_parent(
    session: Session,
    org_id: uuid.UUID,
    tag_id: uuid.UUID | None,
    parent_id: uuid.UUID | None,
) -> uuid.UUID | None:
    if parent_id is None:
        return None
    if tag_id is not None and parent_id == tag_id:
        raise invalid(
            "parent_cycle", "上级标签不能是标签自身", {"parent_id": str(parent_id)}
        )
    parent = session.get(models.Tag, parent_id)
    if parent is None or parent.org_id != org_id or parent.deleted_at is not None:
        raise invalid(
            "invalid_parent", "上级标签不存在或已删除", {"parent_id": str(parent_id)}
        )
    # 沿 parent_id 上溯，命中自身说明会把树接成环
    cursor: uuid.UUID | None = parent.parent_id
    seen: set[uuid.UUID] = set()
    while cursor is not None and cursor not in seen:
        if tag_id is not None and cursor == tag_id:
            raise invalid(
                "parent_cycle",
                "上级标签不能是标签自身的下级",
                {"parent_id": str(parent_id), "tag_id": str(tag_id)},
            )
        seen.add(cursor)
        node = session.get(models.Tag, cursor)
        cursor = node.parent_id if node is not None else None
    return parent_id


# --------------------------------------------------------------------------- #
# 建标签 / 改标签 / 回滚
# --------------------------------------------------------------------------- #
def create_tag(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    actor: str,
    code: str,
    name: str,
    definition: str | None,
    parent_id: uuid.UUID | None,
    aliases: Iterable[str] | None,
    aliases_max: int,
) -> dict[str, Any]:
    code = (code or "").strip()
    name = _norm_text(name) or ""
    if not code:
        raise invalid("tag_code_required", "标签编码不能为空")
    if not name:
        raise invalid("tag_name_required", "标签名称不能为空")
    parent_id = _validate_parent(session, org_id, None, parent_id)
    clean_aliases = _norm_aliases(aliases, max_count=aliases_max)
    if session.scalar(
        select(models.Tag.id).where(
            models.Tag.org_id == org_id, models.Tag.code == code
        )
    ):
        raise conflict("tag_code_exists", "同租户下标签编码已存在", {"code": code})

    now = utcnow()
    tag = models.Tag(
        org_id=org_id,
        site_id=site_id,
        code=code,
        name=name,
        definition=_norm_text(definition),
        parent_id=parent_id,
        aliases=clean_aliases,
        version=1,
        created_at=now,
        created_by=actor,
        updated_at=now,
    )
    session.add(tag)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise conflict(
            "tag_code_exists", "同租户下标签编码已存在", {"code": code}
        ) from exc

    session.add(
        models.TagVersion(
            org_id=org_id,
            site_id=site_id,
            tag_id=tag.id,
            version=1,
            name=tag.name,
            definition=tag.definition,
            parent_id=tag.parent_id,
            aliases=clean_aliases,
            status=tag.status,
            effective_at=now,
            actor=actor,
            created_at=now,
            created_by=actor,
        )
    )
    session.add(
        models.AuditLog(
            org_id=org_id,
            site_id=site_id,
            action="tag.created",
            object_type="taxonomy_tag",
            object_id=tag.id,
            actor=actor,
            payload={"code": code, "version": 1},
            created_at=now,
            created_by=actor,
        )
    )
    session.commit()
    return _tag_payload(tag, version=1, effective_at=now)


def update_tag(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    tag_id: uuid.UUID,
    patch: dict[str, Any],
    actor: str,
    aliases_max: int,
) -> dict[str, Any]:
    tag = _load_tag_for_update(session, org_id, tag_id)
    return apply_change(
        session,
        tag=tag,
        patch=patch,
        org_id=org_id,
        site_id=site_id,
        actor=actor,
        aliases_max=aliases_max,
        action="update",
    )


def revert_tag(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    tag_id: uuid.UUID,
    to_version: int,
    expected_version: int | None,
    actor: str,
    aliases_max: int,
    note: str | None = None,
) -> dict[str, Any]:
    """把某个历史版本的快照作为一次新修改写回，版本号继续 +1（不改写历史）。"""

    tag = _load_tag_for_update(session, org_id, tag_id)
    snapshot = _load_version_row(
        session, org_id, tag_id, to_version, current=tag.version
    )
    patch: dict[str, Any] = {
        "name": snapshot.name,
        "definition": snapshot.definition,
        "parent_id": snapshot.parent_id,
        "aliases": list(snapshot.aliases or []),
        "expected_version": expected_version,
        "note": note or f"回滚到 v{to_version}",
    }
    return apply_change(
        session,
        tag=tag,
        patch=patch,
        org_id=org_id,
        site_id=site_id,
        actor=actor,
        aliases_max=aliases_max,
        action="revert",
    )


def apply_change(
    session: Session,
    *,
    tag: models.Tag,
    patch: dict[str, Any],
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    actor: str,
    aliases_max: int,
    action: str,
) -> dict[str, Any]:
    """把一组字段变更落成「版本 +1 + 快照 + 历史 + 审计」，无变更则原样返回。"""

    from_version = tag.version
    expected = patch.get("expected_version")
    if expected is not None and expected != from_version:
        raise conflict(
            "version_conflict",
            "标签已被其他请求修改，请刷新后重试",
            {"current_version": from_version, "expected_version": expected},
        )

    before = {
        "name": tag.name,
        "definition": tag.definition,
        "parent_id": tag.parent_id,
        "aliases": _aliases(tag.aliases),
    }
    after = dict(before)
    if "name" in patch:
        after["name"] = _norm_text(patch["name"]) or ""
    if "definition" in patch:
        after["definition"] = _norm_text(patch["definition"])
    if "aliases" in patch:
        after["aliases"] = _norm_aliases(patch["aliases"], max_count=aliases_max)
    if "parent_id" in patch:
        after["parent_id"] = _validate_parent(
            session, org_id, tag.id, patch["parent_id"]
        )

    if not after["name"]:
        raise invalid("tag_name_required", "标签名称不能为空")
    if after["name"] in after["aliases"]:
        raise invalid(
            "alias_equals_name", "别名不能与标签名称重复", {"name": after["name"]}
        )

    changed = [field for field in TAG_FIELDS if before[field] != after[field]]
    if not changed:
        session.rollback()  # 无变更：不放行版本自增，也不写历史
        return {**_tag_payload(tag), "changed": False, "changed_fields": []}

    to_version = from_version + 1
    now = utcnow()
    stmt = (
        update(models.Tag)
        .where(
            models.Tag.id == tag.id,
            models.Tag.org_id == org_id,
            models.Tag.version == from_version,
            models.Tag.deleted_at.is_(None),
        )
        .values(
            name=after["name"],
            definition=after["definition"],
            parent_id=after["parent_id"],
            aliases=after["aliases"],
            version=to_version,
            updated_at=now,
        )
    )
    rowcount = session.execute(stmt).rowcount
    if rowcount != 1:
        # 另一个事务抢先改了：不覆盖、不重试，交回调用方刷新
        session.rollback()
        current = session.scalar(
            select(models.Tag.version).where(
                models.Tag.id == tag.id, models.Tag.org_id == org_id
            )
        )
        raise conflict(
            "version_conflict",
            "并发修改冲突：版本已被其他请求推进",
            {"current_version": current, "expected_version": from_version},
        )

    session.add(
        models.TagVersion(
            org_id=org_id,
            site_id=site_id,
            tag_id=tag.id,
            version=to_version,
            name=after["name"],
            definition=after["definition"],
            parent_id=after["parent_id"],
            aliases=after["aliases"],
            status=tag.status,
            effective_at=now,
            actor=actor,
            created_at=now,
            created_by=actor,
        )
    )
    session.add(
        models.TagHistory(
            org_id=org_id,
            site_id=site_id,
            tag_id=tag.id,
            version_from=from_version,
            version_to=to_version,
            action=action,
            before_name=before["name"],
            after_name=after["name"],
            before_definition=before["definition"],
            after_definition=after["definition"],
            before_parent_id=before["parent_id"],
            after_parent_id=after["parent_id"],
            before_aliases=before["aliases"],
            after_aliases=after["aliases"],
            changed_fields=changed,
            actor=actor,
            operated_at=now,
            note=patch.get("note"),
            created_at=now,
            created_by=actor,
        )
    )
    session.add(
        models.AuditLog(
            org_id=org_id,
            site_id=site_id,
            action=f"tag.{action}",
            object_type="taxonomy_tag",
            object_id=tag.id,
            actor=actor,
            payload={
                "version_from": from_version,
                "version_to": to_version,
                "changed_fields": changed,
            },
            created_at=now,
            created_by=actor,
        )
    )
    try:
        session.commit()
    except IntegrityError as exc:  # 唯一约束兜底：同一版本不允许两条快照
        session.rollback()
        raise conflict(
            "version_conflict", "版本快照写入冲突，请重试", {"version": to_version}
        ) from exc

    updated = session.get(models.Tag, tag.id)
    session.refresh(updated)
    return {
        **_tag_payload(updated, version=to_version, effective_at=now),
        "changed": True,
        "changed_fields": changed,
        "previous_version": from_version,
    }


# --------------------------------------------------------------------------- #
# 读：当前 / 指定版本快照 / 历史
# --------------------------------------------------------------------------- #
def _load_version_row(
    session: Session,
    org_id: uuid.UUID,
    tag_id: uuid.UUID,
    version: int,
    *,
    current: int,
) -> models.TagVersion:
    if version < 1:
        raise invalid("invalid_version", "版本号必须大于等于 1", {"version": version})
    if version > current:
        raise not_found(
            "version_not_found",
            "版本号超出该标签的当前版本",
            {"version": version, "current_version": current},
        )
    row = session.scalars(
        select(models.TagVersion).where(
            models.TagVersion.org_id == org_id,
            models.TagVersion.tag_id == tag_id,
            models.TagVersion.version == version,
            models.TagVersion.deleted_at.is_(None),
        )
    ).one_or_none()
    if row is None:
        raise not_found(
            "version_not_found",
            "该版本没有快照记录",
            {
                "version": version,
                "current_version": current,
                "reason": "snapshot_missing",
            },
        )
    return row


def get_tag(
    session: Session, *, org_id: uuid.UUID, tag_id: uuid.UUID, version: int | None = None
) -> dict[str, Any]:
    tag = _load_tag(session, org_id, tag_id)
    if version is None:
        snapshot = _load_version_row(
            session, org_id, tag_id, tag.version, current=tag.version
        )
        payload = _tag_payload(
            tag, version=tag.version, effective_at=snapshot.effective_at
        )
    else:
        row = _load_version_row(session, org_id, tag_id, version, current=tag.version)
        payload = _version_payload(row, current_version=tag.version)
    payload["available_versions"] = {"min": 1, "max": tag.version}
    return payload


def get_version(
    session: Session, *, org_id: uuid.UUID, tag_id: uuid.UUID, version: int
) -> dict[str, Any]:
    """等价于 ``get_tag(version=...)``，供历史推荐记录回溯单独调用。"""

    return get_tag(session, org_id=org_id, tag_id=tag_id, version=version)


def get_history(
    session: Session,
    *,
    org_id: uuid.UUID,
    tag_id: uuid.UUID,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    tag = _load_tag(session, org_id, tag_id)
    where = (
        models.TagHistory.org_id == org_id,
        models.TagHistory.tag_id == tag_id,
        models.TagHistory.deleted_at.is_(None),
    )
    total = session.scalar(
        select(func.count()).select_from(models.TagHistory).where(*where)
    )
    rows = session.scalars(
        select(models.TagHistory)
        .where(*where)
        .order_by(
            models.TagHistory.operated_at.desc(),
            models.TagHistory.version_to.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "tag_id": str(tag.id),
        "current_version": tag.version,
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
        "items": [_history_payload(row) for row in rows],
    }


def list_tags(
    session: Session,
    *,
    org_id: uuid.UUID,
    status: str | None = "active",
    parent_id: uuid.UUID | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(models.Tag, models.TagVersion)
        .join(
            models.TagVersion,
            (models.TagVersion.tag_id == models.Tag.id)
            & (models.TagVersion.version == models.Tag.version)
            & (models.TagVersion.org_id == models.Tag.org_id),
        )
        .where(models.Tag.org_id == org_id, models.Tag.deleted_at.is_(None))
    )
    if status:
        stmt = stmt.where(models.Tag.status == status)
    if parent_id is not None:
        stmt = stmt.where(models.Tag.parent_id == parent_id)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(models.Tag.name.ilike(like) | models.Tag.code.ilike(like))
    # 一次 join 取当前版本快照，避免逐行查询（N+1）
    rows = session.execute(stmt.order_by(models.Tag.sort_no, models.Tag.code)).all()
    items = [
        _tag_payload(tag, version=tag.version, effective_at=snapshot.effective_at)
        for tag, snapshot in rows
    ]
    return {"total": len(items), "items": items}
