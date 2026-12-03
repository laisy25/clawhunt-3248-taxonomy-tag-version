"""一次性生成证据文件（全部 UTF-8）：tests.txt / alembic-sqlite.txt / pg-ddl-check.txt / pg-live.txt。

用 python 跑子进程并写文件，绕开 PowerShell 重定向的默认编码（UTF-16/GBK）。

用法：python scripts/refresh_evidence.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def run(args: list[str], *, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env or ENV,
    )


def write(name: str, header: str, proc: subprocess.CompletedProcess) -> Path:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / name
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.write_text(
        f"# {header}\n# run at {stamp}\n# cwd: {ROOT}\n# exit code: {proc.returncode}\n\n"
        + (proc.stdout or "")
        + (proc.stderr or ""),
        encoding="utf-8",
    )
    print(f"-> {path.relative_to(ROOT)} (exit={proc.returncode})")
    return path


def main() -> int:
    pytest = run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider"]
    )
    print(pytest.stdout[-300:])
    write(
        "tests.txt",
        "command: python -m pytest -o addopts= -q -p no:cacheprovider",
        pytest,
    )

    db = ROOT / "var" / "mig_demo.db"
    for suffix in ("", "-journal", "-wal", "-shm"):
        candidate = Path(str(db) + suffix)
        if candidate.exists():
            candidate.unlink()
    db.parent.mkdir(exist_ok=True)
    env = {**ENV, "DATABASE_URL": f"sqlite+pysqlite:///{db}"}
    alembic = run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env)
    current = run([sys.executable, "-m", "alembic", "current"], env=env)
    alembic.stdout += "\n== alembic current ==\n" + (current.stdout or "")
    alembic.stderr += current.stderr or ""
    write(
        "alembic-sqlite.txt",
        f"command: DATABASE_URL={env['DATABASE_URL']} python -m alembic upgrade head",
        alembic,
    )

    ddl = run([sys.executable, "scripts/pg_ddl_preview.py"])
    write("pg-ddl-check.txt", "command: python scripts/pg_ddl_preview.py", ddl)
    print(ddl.stdout)

    mig_pg = None
    if ENV.get("PG_MIG_URL"):
        pg_env = {**ENV, "DATABASE_URL": ENV["PG_MIG_URL"]}
        mig_pg = run([sys.executable, "-m", "alembic", "upgrade", "head"], env=pg_env)
        current_pg = run([sys.executable, "-m", "alembic", "current"], env=pg_env)
        mig_pg.stdout += "\n== alembic current ==\n" + (current_pg.stdout or "")
        mig_pg.stderr += current_pg.stderr or ""
        write(
            "alembic-pg.txt",
            f"command: DATABASE_URL={ENV['PG_MIG_URL']} python -m alembic upgrade head",
            mig_pg,
        )

    demo = run([sys.executable, "scripts/http_demo.py"])
    write("http-demo.txt", "command: python scripts/http_demo.py", demo)
    print(demo.stdout[-500:])

    live = None
    if ENV.get("PG_TEST_URL"):
        live = run([sys.executable, "scripts/pg_live_check.py"])
        write(
            "pg-live.txt",
            f"command: PG_TEST_URL={ENV['PG_TEST_URL']} python scripts/pg_live_check.py",
            live,
        )
        print(live.stdout[-800:])

    ok = (
        pytest.returncode == 0
        and alembic.returncode == 0
        and ddl.returncode == 0
        and demo.returncode == 0
        and " passed" in pytest.stdout
        and (live is None or live.returncode == 0)
        and (mig_pg is None or mig_pg.returncode == 0)
    )
    print("证据生成完成" if ok else "有步骤失败，请看上面的退出码")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
