"""在真实 PostgreSQL 16 上跑一遍：建表、种子、改 3 次、查 v2、看历史、并发行锁。

连接串从环境变量读（默认本机 15432），不写死任何生产账号：

    PG_TEST_URL=postgresql+psycopg://postgres@127.0.0.1:15432/taxonomy3248 \
        python scripts/pg_live_check.py

和 SQLite 用例共用同一套 ORM 元数据与领域服务，差别只在真库上验证：
UUID/JSONB 落库、``SELECT ... FOR UPDATE`` 真的会挡住第二个事务、版本唯一约束真的生效。
"""

from __future__ import annotations

import os
import sys
import threading
import time
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import models  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Base, build_session_factory, create_engine_from_url  # noqa: E402
from app.errors import ApiError  # noqa: E402
from app.seed import seed  # noqa: E402
from app.services import taxonomy  # noqa: E402

URL = os.environ.get(
    "PG_TEST_URL", "postgresql+psycopg://postgres@127.0.0.1:15432/taxonomy3248"
)
checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(f"{'OK  ' if ok else 'FAIL'} {name}{'  ' + detail if detail else ''}")


def main() -> int:
    engine = create_engine_from_url(URL)
    factory = build_session_factory(engine)
    settings = Settings(
        database_url=URL,
        history_page_size=20,
        history_page_size_max=100,
        aliases_max=20,
        default_org_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
        default_site_id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
        default_actor="qa.tester",
    )
    org, site = settings.default_org_id, settings.default_site_id

    with engine.connect() as conn:
        version = conn.exec_driver_sql("select version()").scalar()
        database = conn.exec_driver_sql("select current_database()").scalar()
    print(f"连接: {URL}")
    print(f"server: {version}")
    print(f"database: {database}\n")

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    with engine.connect() as conn:
        tables = [
            row[0]
            for row in conn.exec_driver_sql(
                "select table_name from information_schema.tables "
                "where table_schema='public' order by table_name"
            )
        ]
        column_types = dict(
            conn.exec_driver_sql(
                "select column_name, data_type from information_schema.columns "
                "where table_name='taxonomy_tag_history'"
            ).all()
        )
        unique_names = [
            row[0]
            for row in conn.exec_driver_sql(
                "select conname from pg_constraint where contype='u' "
                "and conrelid='taxonomy_tag_version'::regclass"
            )
        ]
    check(
        "真库建表 4 张",
        {"audit_log", "taxonomy_tag", "taxonomy_tag_history", "taxonomy_tag_version"}
        <= set(tables),
        f"{tables}",
    )
    check(
        "历史表落库类型",
        column_types.get("operated_at") == "timestamp with time zone"
        and column_types.get("after_aliases") in {"jsonb", "json"},
        f"operated_at={column_types.get('operated_at')} after_aliases={column_types.get('after_aliases')}",
    )
    check("版本唯一约束", "uq_tag_version_org_tag_version" in unique_names, f"{unique_names}")

    with factory() as session:
        seeded = seed(session, org, site)
    tag_id = uuid.UUID(seeded["tags"]["IND-ADV"])

    updates = [
        ("先进制造（修订）", "以智能装备、新材料为主", ["高端制造", "绿色制造"]),
        ("先进制造", "覆盖长三角的先进制造企业", ["高端制造"]),
        ("先进制造与工业服务", "以智能装备、新材料为主", ["高端制造", "工业服务"]),
    ]
    for index, (name, definition, aliases) in enumerate(updates, start=1):
        with factory() as session:
            result = taxonomy.update_tag(
                session,
                org_id=org,
                site_id=site,
                tag_id=tag_id,
                patch={
                    "name": name,
                    "definition": definition,
                    "aliases": aliases,
                    "expected_version": index,
                },
                actor="ops.li" if index == 2 else "qa.tester",
                aliases_max=settings.aliases_max,
            )
        check(
            f"第 {index} 次修改 -> v{result['version']}",
            result["version"] == index + 1 and result["changed"] is True,
            f"changed={result['changed_fields']}",
        )

    with factory() as session:
        current = taxonomy.get_tag(session, org_id=org, tag_id=tag_id)
        second = taxonomy.get_tag(session, org_id=org, tag_id=tag_id, version=2)
        history = taxonomy.get_history(
            session, org_id=org, tag_id=tag_id, limit=20, offset=0
        )
    check("当前版本 4", current["version"] == 4, f"name={current['name']}")
    check(
        "version=2 快照",
        second["name"] == updates[0][0]
        and second["definition"] == updates[0][1]
        and second["is_current"] is False,
        f"name={second['name']} definition={second['definition']}",
    )
    check(
        "历史 3 条且倒序、带操作人与时间",
        history["total"] == 3
        and [row["version_to"] for row in history["items"]] == [4, 3, 2]
        and all(row["actor"] and row["operated_at"] for row in history["items"]),
        f"actors={[row['actor'] for row in history['items']]}",
    )

    # ---- 真库并发：A 持行锁未提交时，B 的 FOR UPDATE NOWAIT 必须被拒 ----
    barrier = threading.Barrier(2)
    state: dict[str, object] = {}

    def worker_a() -> None:
        with factory() as session:
            tag = taxonomy._load_tag_for_update(session, org, tag_id)
            state["a_read_version"] = tag.version
            barrier.wait()
            time.sleep(0.6)
            state["a"] = taxonomy.apply_change(
                session,
                tag=tag,
                patch={"definition": "A 事务提交的定义"},
                org_id=org,
                site_id=site,
                actor="concurrent.a",
                aliases_max=settings.aliases_max,
                action="update",
            )

    def worker_b() -> None:
        barrier.wait()
        with factory() as session:
            started = time.time()
            try:
                session.execute(
                    select(models.Tag)
                    .where(models.Tag.id == tag_id)
                    .with_for_update(nowait=True)
                )
                state["b_lock"] = "granted"
            except SQLAlchemyError as exc:
                state["b_lock"] = type(exc).__name__
                state["b_lock_error"] = str(exc).splitlines()[0][:120]
            state["b_lock_wait"] = round(time.time() - started, 3)
            session.rollback()
            try:
                taxonomy.update_tag(
                    session,
                    org_id=org,
                    site_id=site,
                    tag_id=tag_id,
                    patch={
                        "definition": "B 拿旧版本写的定义",
                        "expected_version": state.get("a_read_version"),
                    },
                    actor="concurrent.b",
                    aliases_max=settings.aliases_max,
                )
                state["b_write"] = "unexpected-ok"
            except ApiError as exc:
                state["b_write"] = f"{exc.status_code} {exc.code} {exc.details}"

    threads = [threading.Thread(target=worker_a), threading.Thread(target=worker_b)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    check(
        "并发：B 的 NOWAIT 行锁被阻塞",
        state.get("b_lock") != "granted",
        f"结果={state.get('b_lock')} 等待={state.get('b_lock_wait')}s",
    )
    check(
        "并发：A 的修改提交成功",
        (state.get("a") or {}).get("version") == 5,
        f"v={(state.get('a') or {}).get('version')}",
    )
    check(
        "并发：B 拿旧版本写入返回 409",
        str(state.get("b_write", "")).startswith("409 version_conflict"),
        f"{state.get('b_write')}",
    )

    with engine.connect() as conn:
        versions = [
            row[0]
            for row in conn.exec_driver_sql(
                "select version from taxonomy_tag_version "
                "where tag_id = %s order by version",
                (tag_id,),
            )
        ]
        history_rows = conn.exec_driver_sql(
            "select count(*) from taxonomy_tag_history where tag_id = %s", (tag_id,)
        ).scalar()
        current_row = conn.exec_driver_sql(
            "select version, name, definition from taxonomy_tag where id = %s",
            (tag_id,),
        ).one()
    check(
        "版本序列连续且与历史行数一致",
        versions == list(range(1, current_row[0] + 1))
        and history_rows == current_row[0] - 1,
        f"versions={versions} history={history_rows} current={current_row[0]}",
    )
    check(
        "并发落库结果以 A 的定义为准",
        current_row[2] == "A 事务提交的定义",
        f"definition={current_row[2]}",
    )

    failed = [name for name, ok, _ in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} 项通过")
    if failed:
        print("未通过：" + "；".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
