"""本地建表 + 虚构种子：Python 脚本而不是 shell，避免 Windows 重定向编码问题。

用法：
    python scripts/init_db.py              # 默认 sqlite+pysqlite:///./var/taxonomy-3248.db
    DATABASE_URL=postgresql+psycopg://... python scripts/init_db.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.db import Base, build_session_factory, create_engine_from_url  # noqa: E402
from app.seed import seed  # noqa: E402


def main() -> int:
    settings = Settings.from_env()
    if settings.database_url.startswith("sqlite"):
        (ROOT / "var").mkdir(exist_ok=True)
    engine = create_engine_from_url(settings.database_url)
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    with factory() as session:
        seeded = seed(session, settings.default_org_id, settings.default_site_id)
    print(f"database: {settings.database_url}")
    print(f"org: {seeded['org_id']}  site: {seeded['site_id']}")
    print(f"tags: {len(seeded['tags'])}（每个都从 version=1 的快照开始）")
    for code, tag_id in seeded["tags"].items():
        print(f"  {code:16s} {tag_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
