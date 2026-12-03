"""运行配置：全部从环境变量读取，代码里不写死连接串、密钥或账号。"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass


DEFAULT_ORG_ID = uuid.UUID("3f1c1a52-0000-4000-8000-000000000001")
DEFAULT_SITE_ID = uuid.UUID("3f1c1a52-0000-4000-8000-0000000000a1")


def _str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    return default if raw is None or raw.strip() == "" else raw.strip()


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _uuid(name: str, default: uuid.UUID) -> uuid.UUID:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return uuid.UUID(raw.strip())


@dataclass(frozen=True)
class Settings:
    """一个进程一份；测试里由 conftest 直接构造，部署时由环境变量注入。"""

    database_url: str
    history_page_size: int
    history_page_size_max: int
    aliases_max: int
    default_org_id: uuid.UUID
    default_site_id: uuid.UUID
    default_actor: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=_str(
                "DATABASE_URL", "sqlite+pysqlite:///./var/taxonomy-3248.db"
            ),
            history_page_size=_int("TAXONOMY_HISTORY_PAGE_SIZE", 20),
            history_page_size_max=_int("TAXONOMY_HISTORY_PAGE_SIZE_MAX", 100),
            aliases_max=_int("TAXONOMY_ALIASES_MAX", 20),
            default_org_id=_uuid("TAXONOMY_DEFAULT_ORG_ID", DEFAULT_ORG_ID),
            default_site_id=_uuid("TAXONOMY_DEFAULT_SITE_ID", DEFAULT_SITE_ID),
            default_actor=_str("TAXONOMY_DEFAULT_ACTOR", "system"),
        )
