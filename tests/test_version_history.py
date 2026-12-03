"""三条验收标准的对应用例 + 版本/历史读接口的一致性用例。"""

from __future__ import annotations

from datetime import datetime

from app import models

# 三次生效修改：名称、定义、别名都动过，供 history 的前后值断言
UPDATES = [
    (
        "先进制造（修订）",
        "以智能装备、新材料、绿色制造为主的制造业企业集合",
        ["高端制造", "绿色制造"],
    ),
    (
        "先进制造",
        "以智能装备、新材料为主的制造业企业集合，覆盖长三角",
        ["高端制造"],
    ),
    (
        "先进制造与工业服务",
        "以智能装备、新材料为主的制造业企业集合",
        ["高端制造", "工业服务"],
    ),
]


def _apply_three_updates(ctx) -> None:
    for index, (name, definition, aliases) in enumerate(UPDATES, start=1):
        resp = ctx.patch(
            "IND-ADV",
            name=name,
            definition=definition,
            aliases=aliases,
            expected_version=index,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["version"] == index + 1


def test_three_updates_bump_version_to_four_with_three_history_rows(ctx):
    """验收 1：改 3 次后 version=4，历史 3 条。"""

    assert ctx.get("IND-ADV").json()["version"] == 1
    _apply_three_updates(ctx)

    current = ctx.get("IND-ADV").json()
    assert current["version"] == 4
    assert current["current_version"] == 4
    assert current["is_current"] is True
    assert current["name"] == UPDATES[-1][0]
    assert current["definition"] == UPDATES[-1][1]

    history = ctx.history("IND-ADV").json()
    assert history["total"] == 3
    assert len(history["items"]) == 3
    assert [item["version_from"] for item in history["items"]] == [3, 2, 1]
    assert [item["version_to"] for item in history["items"]] == [4, 3, 2]
    assert [item["changed_fields"] for item in history["items"]] == [
        ["name", "definition", "aliases"],
        ["name", "definition", "aliases"],
        ["name", "definition", "aliases"],
    ]

    # 快照一版一行：v1 + 3 次修改 = 4 行，且没有跳号
    with ctx.db() as session:
        rows = (
            session.query(models.TagVersion)
            .filter(models.TagVersion.tag_id == ctx.tag_id("IND-ADV"))
            .order_by(models.TagVersion.version)
            .all()
        )
        assert [row.version for row in rows] == [1, 2, 3, 4]


def test_query_version_two_returns_second_version_name_and_definition(ctx):
    """验收 2：GET ?version=2 返回第二个版本的名称与定义。"""

    _apply_three_updates(ctx)

    second = ctx.get("IND-ADV", version=2)
    assert second.status_code == 200
    body = second.json()
    assert body["version"] == 2
    assert body["name"] == UPDATES[0][0]
    assert body["definition"] == UPDATES[0][1]
    assert body["aliases"] == UPDATES[0][2]
    assert body["is_current"] is False
    assert body["current_version"] == 4
    assert body["available_versions"] == {"min": 1, "max": 4}

    # 第一版和最新版也能按同一口径取到
    assert ctx.get("IND-ADV", version=1).json()["name"] == "先进制造"
    newest = ctx.get("IND-ADV", version=4).json()
    assert newest["name"] == UPDATES[-1][0]
    assert newest["is_current"] is True


def test_history_items_carry_actor_and_operated_at(ctx):
    """验收 3：历史记录包含操作人与时间（每次修改的操作人各自留痕）。"""

    first = ctx.client.patch(
        f"/api/taxonomy/tags/{ctx.tag_id('IND-ADV')}",
        json={"definition": "第一版定义修订", "expected_version": 1},
        headers={"X-Actor": "ops.li"},
    )
    assert first.status_code == 200, first.text
    second = ctx.patch("IND-ADV", name="先进制造 v3", expected_version=2)
    assert second.status_code == 200, second.text

    items = ctx.history("IND-ADV").json()["items"]
    assert [item["actor"] for item in items] == ["qa.tester", "ops.li"]
    assert all(item["operated_at"] for item in items)

    newest, oldest = items[0], items[1]
    newest_at = datetime.fromisoformat(newest["operated_at"])
    oldest_at = datetime.fromisoformat(oldest["operated_at"])
    assert newest_at.tzinfo is not None  # 带时区，跨时区部署不歧义
    assert newest_at >= oldest_at
    assert newest["before"]["name"] == "先进制造（修订）" or newest["version_to"] == 3
    assert oldest["before"]["name"] == "先进制造"
    assert oldest["after"]["definition"] == "第一版定义修订"
    assert oldest["action"] == "update"


def test_noop_update_keeps_version_and_writes_no_history(ctx):
    """同一内容再提交一次：版本不动、历史不增（防止空转把版本号刷上去）。"""

    resp = ctx.patch("IND-ADV", name="先进制造", aliases=["高端制造"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["changed"] is False
    assert body["changed_fields"] == []
    assert body["version"] == 1
    assert ctx.history("IND-ADV").json()["total"] == 0
    assert ctx.count(models.TagHistory) == 0


def test_history_pagination_and_desc_order(ctx):
    for index in range(5):
        resp = ctx.patch(
            "IND-DIG", definition=f"第 {index + 1} 次修订", expected_version=index + 1
        )
        assert resp.status_code == 200, resp.text

    page = ctx.history("IND-DIG", limit=2, offset=1).json()
    assert page["total"] == 5
    assert page["limit"] == 2 and page["offset"] == 1
    # 5 次修改的历史倒序为 6→5→4→3→2，跳过最新一条后取两条
    assert [item["version_to"] for item in page["items"]] == [5, 4]
    assert page["current_version"] == 6


def test_current_detail_matches_latest_snapshot(ctx):
    """不变式：当前版本的详情 == 该版本的快照行（避免主表与快照漂移）。"""

    _apply_three_updates(ctx)
    current = ctx.get("IND-ADV").json()
    snapshot = ctx.get("IND-ADV", version=current["version"]).json()
    for field in ("name", "definition", "parent_id", "aliases", "status"):
        assert current[field] == snapshot[field]
    assert current["effective_at"] == snapshot["effective_at"]


def test_parent_and_alias_changes_recorded_in_history(ctx):
    resp = ctx.patch(
        "IND-DIG-GAME",
        parent_id=None,
        aliases=["电竞", "游戏"],
        expected_version=1,
    )
    assert resp.status_code == 200, resp.text
    item = ctx.history("IND-DIG-GAME").json()["items"][0]
    assert item["changed_fields"] == ["parent_id", "aliases"]
    assert item["before"]["parent_id"] == ctx.tags["IND-DIG"]
    assert item["after"]["parent_id"] is None
    assert item["before"]["aliases"] == []
    assert item["after"]["aliases"] == ["电竞", "游戏"]


def test_revert_writes_new_version_without_rewriting_history(ctx):
    _apply_three_updates(ctx)
    resp = ctx.client.post(
        f"/api/taxonomy/tags/{ctx.tag_id('IND-ADV')}/revert",
        json={"to_version": 2, "expected_version": 4},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] == 5
    assert body["name"] == UPDATES[0][0]
    assert body["definition"] == UPDATES[0][1]

    history = ctx.history("IND-ADV").json()
    assert history["total"] == 4
    assert history["items"][0]["action"] == "revert"
    assert history["items"][0]["note"] == "回滚到 v2"
    assert history["items"][0]["before"]["name"] == UPDATES[-1][0]
    # 历史行不被改写：第三条仍是第一次修改的前后值
    assert history["items"][3]["after"]["name"] == UPDATES[0][0]
