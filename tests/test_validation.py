"""边界与校验：版本参数、租户隔离、软删除、上级成环、别名口径、建标签。"""

from __future__ import annotations

import uuid

from app import models
from app.db import utcnow

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_ORG = uuid.UUID("33333333-3333-4333-8333-333333333333")


def test_version_above_current_is_404(ctx):
    resp = ctx.get("IND-ADV", version=9)
    assert resp.status_code == 404
    error = resp.json()["error"]
    assert error["code"] == "version_not_found"
    assert error["details"] == {"version": 9, "current_version": 1}


def test_version_below_one_is_rejected(ctx):
    resp = ctx.get("IND-ADV", version=0)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_other_tenant_cannot_read(ctx):
    ctx.client.headers.update({"X-Org-Id": str(OTHER_ORG)})
    try:
        resp = ctx.get("IND-ADV")
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "tag_not_found"
    finally:
        ctx.client.headers.update({"X-Org-Id": str(ORG)})


def test_soft_deleted_tag_is_404_for_both_read_paths(ctx):
    with ctx.db() as session:
        tag = session.get(models.Tag, ctx.tag_id("IND-DIG"))
        tag.deleted_at = utcnow()
        session.commit()
    assert ctx.get("IND-DIG").status_code == 404
    assert ctx.get("IND-DIG", version=1).status_code == 404
    assert ctx.history("IND-DIG").status_code == 404


def test_parent_cycle_and_self_parent_rejected(ctx):
    # IND-ADV-EQUIP 是 IND-ADV 的下级，把 IND-ADV 挂到它下面会成环
    resp = ctx.patch("IND-ADV", parent_id=ctx.tag_id("IND-ADV-EQUIP"))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "parent_cycle"

    resp = ctx.patch("IND-ADV", parent_id=ctx.tag_id("IND-ADV"))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "parent_cycle"
    assert ctx.get("IND-ADV").json()["version"] == 1


def test_invalid_parent_rejected(ctx):
    resp = ctx.patch("IND-ADV", parent_id=str(uuid.uuid4()))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "invalid_parent"


def test_alias_rules(ctx):
    resp = ctx.patch("IND-ADV", aliases=["先进制造"])
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "alias_equals_name"

    resp = ctx.patch("IND-ADV", aliases=[f"别名{i}" for i in range(21)])
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] in {"validation_error", "too_many_aliases"}

    long_alias = ctx.patch("IND-ADV", aliases=["x" * 65])
    assert long_alias.status_code == 422
    assert long_alias.json()["error"]["code"] == "alias_too_long"


def test_blank_name_rejected_after_trim(ctx):
    resp = ctx.patch("IND-ADV", name="   ")
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "tag_name_required"
    assert ctx.get("IND-ADV").json()["version"] == 1


def test_create_tag_starts_at_version_one_with_snapshot_but_no_history(ctx):
    resp = ctx.client.post(
        "/api/taxonomy/tags",
        json={
            "code": "SERV-LOGI",
            "name": "现代物流",
            "definition": "仓配、干线、冷链",
            "parent_id": ctx.tags["SERV-MODERN"],
            "aliases": ["物流"],
        },
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["version"] == 1
    assert created["is_current"] is True
    assert created["parent_id"] == ctx.tags["SERV-MODERN"]
    assert created["aliases"] == ["物流"]

    tag_id = created["id"]
    history = ctx.client.get(f"/api/taxonomy/tags/{tag_id}/history").json()
    assert history["total"] == 0
    snapshot = ctx.client.get(f"/api/taxonomy/tags/{tag_id}?version=1").json()
    assert snapshot["name"] == "现代物流"
    assert snapshot["is_current"] is True


def test_create_duplicate_code_is_409(ctx):
    resp = ctx.client.post(
        "/api/taxonomy/tags", json={"code": "IND-ADV", "name": "重复编码"}
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "tag_code_exists"


def test_list_tags_returns_current_version_only(ctx):
    assert ctx.patch("IND-ADV", name="先进制造（二次）", expected_version=1).status_code == 200
    listing = ctx.client.get("/api/taxonomy/tags").json()
    assert listing["total"] == 6
    row = next(item for item in listing["items"] if item["code"] == "IND-ADV")
    assert row["version"] == 2
    assert row["name"] == "先进制造（二次）"
    assert row["is_current"] is True
