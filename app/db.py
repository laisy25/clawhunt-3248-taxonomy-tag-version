"""数据库装配：生产 PostgreSQL 16，测试与本地用 SQLite（同一套 ORM 元数据）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """所有业务表的公共元数据。"""


def utcnow() -> datetime:
    """统一用带时区的 UTC 时间，避免各库默认值口径不一致。"""

    return datetime.now(timezone.utc)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


def create_engine_from_url(url: str, *, echo: bool = False):
    kwargs: dict[str, object] = {"future": True, "echo": echo, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        # 测试/本地单进程：允许 TestClient 跨线程复用同一个连接池
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def build_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)
