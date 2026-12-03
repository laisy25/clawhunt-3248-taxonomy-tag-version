"""FastAPI 依赖：会话、租户、场地、操作人。"""

from __future__ import annotations

import uuid
from typing import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from ..config import Settings
from ..errors import invalid


def get_session(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    session: Session = factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_org_id(request: Request) -> uuid.UUID:
    """多租户隔离入口：Header 优先，未带则用部署默认租户。"""

    raw = request.headers.get("X-Org-Id")
    if raw:
        try:
            return uuid.UUID(raw.strip())
        except ValueError as exc:  # pragma: no cover - 边界校验
            raise invalid("invalid_org_id", "X-Org-Id 必须是 UUID") from exc
    return request.app.state.settings.default_org_id


def get_site_id(request: Request) -> uuid.UUID:
    raw = request.headers.get("X-Site-Id")
    if raw:
        try:
            return uuid.UUID(raw.strip())
        except ValueError as exc:  # pragma: no cover
            raise invalid("invalid_site_id", "X-Site-Id 必须是 UUID") from exc
    return request.app.state.settings.default_site_id


def get_actor(request: Request) -> str:
    """操作人由网关透传；本单不做鉴权，只做留痕。"""

    raw = request.headers.get("X-Actor")
    if raw and raw.strip():
        return raw.strip()[:64]
    return request.app.state.settings.default_actor
