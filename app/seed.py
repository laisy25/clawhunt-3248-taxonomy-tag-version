"""虚构种子数据：6 个产业标签、3 层结构，全部走建标签服务落 v1 快照。

只用于本地起服演示与人工核对，不含任何真实企业或个人信息。
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from .config import DEFAULT_ORG_ID, DEFAULT_SITE_ID
from .services import taxonomy

ORG = DEFAULT_ORG_ID
SITE = DEFAULT_SITE_ID

# (code, name, definition, parent_code, aliases)
TAG_TREE = [
    ("IND-ADV", "先进制造", "以智能装备、新材料为主的制造业企业集合", None, ["高端制造"]),
    ("IND-ADV-EQUIP", "智能装备", "工业机器人、数控机床等装备制造", "IND-ADV", ["装备制造"]),
    ("IND-ADV-MAT", "新材料", "先进金属、复合与半导体材料", "IND-ADV", []),
    ("IND-DIG", "数字文创", "游戏、动漫、数字内容与电竞", None, ["数字内容"]),
    ("IND-DIG-GAME", "游戏与电竞", "研发、发行、赛事运营", "IND-DIG", []),
    ("SERV-MODERN", "现代服务", "人力资源、财税、法律服务等生产性服务业", None, []),
]


def seed(session: Session, org_id: uuid.UUID = ORG, site_id: uuid.UUID = SITE) -> dict:
    created: dict[str, str] = {}
    for code, name, definition, parent_code, aliases in TAG_TREE:
        payload = taxonomy.create_tag(
            session,
            org_id=org_id,
            site_id=site_id,
            actor="seed",
            code=code,
            name=name,
            definition=definition,
            parent_id=uuid.UUID(created[parent_code]) if parent_code else None,
            aliases=aliases,
            aliases_max=20,
        )
        created[code] = payload["id"]
    return {"org_id": str(org_id), "site_id": str(site_id), "tags": created}
