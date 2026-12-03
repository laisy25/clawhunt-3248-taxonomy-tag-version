"""并发与幂等：条件更新、唯一约束兜底、期望版本冲突。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app import models
from app.db import utcnow
from app.errors import ApiError
from app.services import taxonomy

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE = uuid.UUID("22222222-2222-4222-8222-222222222222")
ACTOR = "qa.tester"


def test_expected_version_mismatch_returns_409(ctx):
    assert ctx.patch("IND-ADV", name="甲", expected_version=1).status_code == 200
    resp = ctx.patch("IND-ADV", name="乙", expected_version=1)
    assert resp.status_code == 409
    payload = resp.json()["error"]
    assert payload["code"] == "version_conflict"
    assert payload["details"] == {"current_version": 2, "expected_version": 1}
    assert ctx.get("IND-ADV").json()["name"] == "甲"
    assert ctx.history("IND-ADV").json()["total"] == 1


def test_stale_write_blocked_by_conditional_update(ctx):
    """模拟读后写竞态：A 读到 v1，B 先提交 v2，A 再写必须被条件更新挡下。"""

    tag_id = ctx.tag_id("IND-ADV")
    with ctx.db() as reader:
        stale = reader.get(models.Tag, tag_id)
        assert stale.version == 1
        reader.expunge(stale)  # 拿一份不带会话的过期快照

    assert ctx.patch("IND-ADV", name="乙改的", expected_version=1).status_code == 200

    with ctx.db() as writer:
        with pytest.raises(ApiError) as excinfo:
            taxonomy.apply_change(
                writer,
                tag=stale,
                patch={"name": "甲改的"},
                org_id=ORG,
                site_id=SITE,
                actor=ACTOR,
                aliases_max=20,
                action="update",
            )
        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "version_conflict"
        assert excinfo.value.details["current_version"] == 2

    body = ctx.get("IND-ADV").json()
    assert body["name"] == "乙改的"
    assert body["version"] == 2
    assert ctx.history("IND-ADV").json()["total"] == 1


def test_duplicate_version_snapshot_blocked_by_unique_constraint(ctx):
    tag_id = ctx.tag_id("IND-ADV")
    with ctx.db() as session:
        session.add(
            models.TagVersion(
                org_id=ORG,
                site_id=SITE,
                tag_id=tag_id,
                version=1,
                name="重复版本",
                definition=None,
                aliases=[],
                status="active",
                effective_at=utcnow(),
                actor=ACTOR,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        assert (
            session.query(models.TagVersion)
            .filter(models.TagVersion.tag_id == tag_id)
            .count()
            == 1
        )


def test_version_sequence_has_no_gap_under_repeated_writes(ctx):
    for index in range(6):
        resp = ctx.patch(
            "SERV-MODERN", definition=f"定义 v{index + 1}", expected_version=index + 1
        )
        assert resp.status_code == 200, resp.text

    with ctx.db() as session:
        versions = [
            row.version
            for row in session.query(models.TagVersion)
            .filter(models.TagVersion.tag_id == ctx.tag_id("SERV-MODERN"))
            .order_by(models.TagVersion.version)
            .all()
        ]
        history = (
            session.query(models.TagHistory)
            .filter(models.TagHistory.tag_id == ctx.tag_id("SERV-MODERN"))
            .all()
        )
    assert versions == [1, 2, 3, 4, 5, 6, 7]
    assert len(history) == 6
    assert all(row.version_to == row.version_from + 1 for row in history)


def test_audit_log_written_once_per_change(ctx):
    for index in range(3):
        assert ctx.patch(
            "IND-ADV-MAT", definition=f"修订 {index + 1}", expected_version=index + 1
        ).status_code == 200
    with ctx.db() as session:
        logs = (
            session.query(models.AuditLog)
            .filter(models.AuditLog.object_id == ctx.tag_id("IND-ADV-MAT"))
            .all()
        )
    assert sum(1 for row in logs if row.action == "tag.created") == 1
    updates = [row.payload for row in logs if row.action == "tag.update"]
    assert len(updates) == 3
    assert {(p["version_from"], p["version_to"]) for p in updates} == {
        (1, 2),
        (2, 3),
        (3, 4),
    }


def test_unknown_tag_is_not_found(ctx):
    resp = ctx.client.get(f"/api/taxonomy/tags/{uuid.uuid4()}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "tag_not_found"
