"""把 ORM 元数据编译成 PostgreSQL 16 方言 DDL，离线校验建表语句是否可生成。

产物：evidence/postgres-ddl.sql；控制台输出每张表命中的关键约束。
用法：python scripts/pg_ddl_preview.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import models  # noqa: E402
from app.db import Base  # noqa: E402

TABLES = [
    models.Tag.__table__,
    models.TagVersion.__table__,
    models.TagHistory.__table__,
    models.AuditLog.__table__,
]


def main() -> int:
    dialect = postgresql.dialect()
    chunks: list[str] = ["-- PostgreSQL 16 DDL（由 SQLAlchemy 元数据编译，工单 S2-TAX-003）", ""]
    for table in TABLES:
        chunks.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        for index in sorted(table.indexes, key=lambda item: item.name):
            chunks.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
        chunks.append("")

    ddl = "\n".join(chunks)
    target = ROOT / "evidence" / "postgres-ddl.sql"
    target.parent.mkdir(exist_ok=True)
    target.write_text(ddl, encoding="utf-8")

    checks = {
        "UUID 主键类型": "UUID NOT NULL" in ddl,
        "JSONB 别名/前后值": ddl.count("JSONB") >= 6,
        "版本唯一约束": "uq_tag_version_org_tag_version" in ddl,
        "历史表外键": "fk_tag_history_tag" in ddl,
        "历史时间索引": "ix_tag_history_tag_at" in ddl,
        "四张表齐全": all(
            f"CREATE TABLE {name} " in ddl
            for name in (
                "taxonomy_tag",
                "taxonomy_tag_version",
                "taxonomy_tag_history",
                "audit_log",
            )
        ),
    }
    for name, ok in checks.items():
        print(f"{'OK  ' if ok else 'FAIL'} {name}")
    print(f"\n已写入 {target.relative_to(ROOT)}（{len(ddl)} 字符，{len(TABLES)} 张表）")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
