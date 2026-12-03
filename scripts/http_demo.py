"""真实 HTTP 演示：起一个 uvicorn 进程，用 socket 走完「改 3 次 → v4 / 查 v2 / 看历史」。

不依赖 Docker：数据库用 SQLite 文件，接口与生产同一套代码。

用法：python scripts/http_demo.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PORT = int(os.environ.get("HTTP_DEMO_PORT", "18080"))
DB_PATH = ROOT / "var" / "http-demo.db"


def _clean_db() -> None:
    DB_PATH.parent.mkdir(exist_ok=True)
    for suffix in ("", "-journal", "-wal", "-shm"):
        candidate = Path(str(DB_PATH) + suffix)
        if candidate.exists():
            candidate.unlink()


def _call(method: str, path: str, body: dict | None = None, headers: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}", data=data, method=method
    )
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def main() -> int:
    _clean_db()
    os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{DB_PATH}"
    os.environ.setdefault("TAXONOMY_DEFAULT_ACTOR", "demo.operator")

    import uvicorn

    from app.db import Base
    from app.main import app
    from app.seed import seed

    Base.metadata.create_all(app.state.engine)
    factory = app.state.session_factory
    with factory() as session:
        seeded = seed(session)
    tag_id = seeded["tags"]["IND-ADV"]

    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            try:
                status, _ = _call("GET", "/api/healthz")
                if status == 200:
                    break
            except Exception:
                time.sleep(0.1)
        print(f"GET /api/healthz -> 200（uvicorn 监听 127.0.0.1:{PORT}）")
        print(f"种子标签 IND-ADV = {tag_id}")

        updates = [
            {"name": "先进制造（修订）", "definition": "以智能装备、新材料为主", "aliases": ["高端制造", "绿色制造"]},
            {"name": "先进制造", "definition": "覆盖长三角的先进制造企业", "aliases": ["高端制造"]},
            {"name": "先进制造与工业服务", "definition": "以智能装备、新材料为主", "aliases": ["高端制造", "工业服务"]},
        ]
        for index, payload in enumerate(updates, start=1):
            body = {**payload, "expected_version": index}
            status, data = _call("PATCH", f"/api/taxonomy/tags/{tag_id}", body)
            print(
                f"PATCH 第 {index} 次 -> {status} version={data['version']} "
                f"changed_fields={data['changed_fields']}"
            )

        status, current = _call("GET", f"/api/taxonomy/tags/{tag_id}")
        print(f"GET 当前 -> {status} version={current['version']} name={current['name']}")

        status, second = _call("GET", f"/api/taxonomy/tags/{tag_id}?version=2")
        print(
            f"GET ?version=2 -> {status} version={second['version']} "
            f"name={second['name']} definition={second['definition']} "
            f"is_current={second['is_current']}"
        )

        status, history = _call("GET", f"/api/taxonomy/tags/{tag_id}/history")
        print(f"GET /history -> {status} total={history['total']}")
        for item in history["items"]:
            print(
                f"  v{item['version_from']}→v{item['version_to']} "
                f"actor={item['actor']} at={item['operated_at']} "
                f"changed={item['changed_fields']} "
                f"before.name={item['before']['name']} after.name={item['after']['name']}"
            )

        status, stale = _call(
            "PATCH", f"/api/taxonomy/tags/{tag_id}", {"name": "旧版本写入", "expected_version": 1}
        )
        print(f"PATCH 带过期 expected_version=1 -> {status} {stale['error']['code']}")
        print(f"  详情: {stale['error']['details']}")

        status, revert = _call(
            "POST",
            f"/api/taxonomy/tags/{tag_id}/revert",
            {"to_version": 2, "expected_version": 4},
        )
        print(
            f"POST /revert to_version=2 -> {status} version={revert['version']} "
            f"name={revert['name']}"
        )

        status, final = _call("GET", f"/api/taxonomy/tags/{tag_id}/history")
        print(f"最终历史 total={final['total']}，最新一条 action={final['items'][0]['action']}")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
