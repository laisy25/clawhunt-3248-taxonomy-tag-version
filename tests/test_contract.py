"""交付契约：PostgreSQL 方言 DDL、README 内容、OpenAPI 路径、健康检查。"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app import models

ROOT = Path(__file__).resolve().parents[1]


def _pg(func, element) -> str:
    return str(func(element).compile(dialect=postgresql.dialect()))


def test_postgres_dialect_ddl_renders_all_tables():
    tag_ddl = _pg(CreateTable, models.Tag.__table__)
    version_ddl = _pg(CreateTable, models.TagVersion.__table__)
    history_ddl = _pg(CreateTable, models.TagHistory.__table__)

    assert "CREATE TABLE taxonomy_tag " in tag_ddl
    assert "CREATE TABLE taxonomy_tag_version " in version_ddl
    assert "CREATE TABLE taxonomy_tag_history " in history_ddl

    # 上生产是 PostgreSQL 16：UUID 主键、JSONB 别名/前后值
    assert "UUID NOT NULL" in tag_ddl
    assert "JSONB" in tag_ddl and "JSONB" in history_ddl
    assert "TIMESTAMP WITH TIME ZONE" in history_ddl
    # 版本唯一约束与历史表外键在 DDL 里可生成
    assert "uq_tag_version_org_tag_version" in version_ddl
    assert "fk_tag_history_tag" in history_ddl
    assert "ix_tag_history_tag_at" in _pg(
        lambda table: CreateIndex(
            next(idx for idx in table.indexes if idx.name == "ix_tag_history_tag_at")
        ),
        models.TagHistory.__table__,
    )


def test_readme_documents_run_test_and_contract():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in (
        "GET /api/taxonomy/tags/{tag_id}/history",
        "GET /api/taxonomy/tags/{tag_id}?version=n",
        "PATCH /api/taxonomy/tags/{tag_id}",
        "pytest",
        "DATABASE_URL",
        "version_conflict",
        "taxonomy_tag_history",
    ):
        assert needle in readme, f"README 缺少：{needle}"


def test_openapi_exposes_the_five_paths(ctx):
    spec = ctx.client.get("/openapi.json").json()
    paths = spec["paths"]
    assert "/api/taxonomy/tags/{tag_id}" in paths
    assert "/api/taxonomy/tags/{tag_id}/history" in paths
    assert "/api/taxonomy/tags/{tag_id}/revert" in paths
    assert "get" in paths["/api/taxonomy/tags/{tag_id}/history"]
    assert "patch" in paths["/api/taxonomy/tags/{tag_id}"]


def test_healthz(ctx):
    resp = ctx.client.get("/api/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_history_limit_is_capped_by_settings(ctx):
    resp = ctx.history("IND-ADV", limit=1000)
    assert resp.status_code == 200
    assert resp.json()["limit"] == 100
