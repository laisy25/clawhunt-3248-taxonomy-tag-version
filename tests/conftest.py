"""测试夹具：每个用例独立 SQLite 文件库、独立 app、虚构种子数据。

不连 Docker、不连云账号：同一套 ORM 元数据在 SQLite 上跑；另有一条用例把元数据
编译成 PostgreSQL 方言 DDL，另有一个脚本在真实 PostgreSQL 16 上跑同一套服务。
"""

from __future__ import annotations

import sys
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import models  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Base, build_session_factory, create_engine_from_url  # noqa: E402
from app.main import create_app  # noqa: E402
from app.seed import seed  # noqa: E402

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE = uuid.UUID("22222222-2222-4222-8222-222222222222")
OTHER_ORG = uuid.UUID("33333333-3333-4333-8333-333333333333")
ACTOR = "qa.tester"


@dataclass
class Ctx:
    client: TestClient
    session_factory: object
    tags: dict[str, str]

    def tag_id(self, code: str) -> uuid.UUID:
        return uuid.UUID(self.tags[code])

    @contextmanager
    def db(self):
        session: Session = self.session_factory()
        try:
            yield session
        finally:
            session.close()

    # ---- 便捷调用 ----
    def patch(self, code: str, **fields):
        body = {
            key: str(value) if isinstance(value, uuid.UUID) else value
            for key, value in fields.items()
        }
        return self.client.patch(f"/api/taxonomy/tags/{self.tag_id(code)}", json=body)

    def get(self, code: str, version: int | None = None):
        url = f"/api/taxonomy/tags/{self.tag_id(code)}"
        if version is not None:
            url += f"?version={version}"
        return self.client.get(url)

    def history(self, code: str, **params):
        return self.client.get(
            f"/api/taxonomy/tags/{self.tag_id(code)}/history", params=params
        )

    def count(self, model: type) -> int:
        with self.db() as session:
            return session.query(model).count()


@pytest.fixture()
def ctx(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'taxonomy-3248.db'}"
    engine = create_engine_from_url(url)
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    settings = Settings(
        database_url=url,
        history_page_size=20,
        history_page_size_max=100,
        aliases_max=20,
        default_org_id=ORG,
        default_site_id=SITE,
        default_actor=ACTOR,
    )
    app = create_app(settings=settings, engine=engine, session_factory=factory)
    with factory() as session:
        seeded = seed(session, ORG, SITE)
    assert len(seeded["tags"]) == 6
    client = TestClient(app)
    client.headers.update(
        {"X-Org-Id": str(ORG), "X-Site-Id": str(SITE), "X-Actor": ACTOR}
    )
    return Ctx(client=client, session_factory=factory, tags=seeded["tags"])
