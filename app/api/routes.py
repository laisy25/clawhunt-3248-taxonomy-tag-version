"""路由：标签的建/改/回滚，以及「当前版本 / 指定版本快照 / 变更历史」三个读接口。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..config import Settings
from ..schemas import TagCreate, TagRevert, TagUpdate
from ..services import taxonomy
from .deps import get_actor, get_org_id, get_session, get_settings, get_site_id

router = APIRouter(prefix="/api")


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/taxonomy/tags")
def list_tags(
    session: Session = Depends(get_session),
    org_id: uuid.UUID = Depends(get_org_id),
    status: str | None = Query(default="active"),
    parent_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None),
) -> dict:
    return taxonomy.list_tags(
        session, org_id=org_id, status=status, parent_id=parent_id, keyword=keyword
    )


@router.post("/taxonomy/tags", status_code=201)
def create_tag(
    payload: TagCreate,
    session: Session = Depends(get_session),
    org_id: uuid.UUID = Depends(get_org_id),
    site_id: uuid.UUID = Depends(get_site_id),
    actor: str = Depends(get_actor),
    settings: Settings = Depends(get_settings),
) -> dict:
    return taxonomy.create_tag(
        session,
        org_id=org_id,
        site_id=site_id,
        actor=actor,
        code=payload.code,
        name=payload.name,
        definition=payload.definition,
        parent_id=payload.parent_id,
        aliases=payload.aliases,
        aliases_max=settings.aliases_max,
    )


@router.get("/taxonomy/tags/{tag_id}")
def get_tag(
    tag_id: uuid.UUID,
    version: int | None = Query(
        default=None, ge=1, description="不传返回当前版本；传 n 返回第 n 版的快照"
    ),
    session: Session = Depends(get_session),
    org_id: uuid.UUID = Depends(get_org_id),
) -> dict:
    return taxonomy.get_tag(session, org_id=org_id, tag_id=tag_id, version=version)


@router.patch("/taxonomy/tags/{tag_id}")
def update_tag(
    tag_id: uuid.UUID,
    payload: TagUpdate,
    session: Session = Depends(get_session),
    org_id: uuid.UUID = Depends(get_org_id),
    site_id: uuid.UUID = Depends(get_site_id),
    actor: str = Depends(get_actor),
    settings: Settings = Depends(get_settings),
) -> dict:
    """部分更新：改到哪个字段就只写哪个字段，一次成功修改 = 版本 +1 + 一条历史。"""

    patch = payload.model_dump(exclude_unset=True)
    return taxonomy.update_tag(
        session,
        org_id=org_id,
        site_id=site_id,
        tag_id=tag_id,
        patch=patch,
        actor=actor,
        aliases_max=settings.aliases_max,
    )


@router.post("/taxonomy/tags/{tag_id}/revert")
def revert_tag(
    tag_id: uuid.UUID,
    payload: TagRevert,
    session: Session = Depends(get_session),
    org_id: uuid.UUID = Depends(get_org_id),
    site_id: uuid.UUID = Depends(get_site_id),
    actor: str = Depends(get_actor),
    settings: Settings = Depends(get_settings),
) -> dict:
    """把历史版本内容作为一次新修改写回；历史行不删不改。"""

    return taxonomy.revert_tag(
        session,
        org_id=org_id,
        site_id=site_id,
        tag_id=tag_id,
        to_version=payload.to_version,
        expected_version=payload.expected_version,
        actor=actor,
        aliases_max=settings.aliases_max,
        note=payload.note,
    )


@router.get("/taxonomy/tags/{tag_id}/history")
def get_history(
    tag_id: uuid.UUID,
    limit: int | None = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    org_id: uuid.UUID = Depends(get_org_id),
    settings: Settings = Depends(get_settings),
) -> dict:
    """按时间倒序返回变更历史，含修改前后的名称/定义/上级/别名与操作人、时间。"""

    effective_limit = limit or settings.history_page_size
    effective_limit = min(effective_limit, settings.history_page_size_max)
    return taxonomy.get_history(
        session, org_id=org_id, tag_id=tag_id, limit=effective_limit, offset=offset
    )
