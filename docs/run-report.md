# 运行与验证报告（S2-TAX-003）

生成时间：2026-12-03（本机 Windows，Python 3.14.0，PostgreSQL 16.9）

## 1. 验证矩阵

| 验证项 | 怎么跑的 | 结果 | 产物 |
| --- | --- | --- | --- |
| 单元/接口用例 | `python -m pytest -o addopts= -q -p no:cacheprovider`（SQLite 文件库） | 30 passed | `evidence/tests.txt` |
| 真实 HTTP | `python scripts/http_demo.py`（uvicorn 监听 127.0.0.1:18080，socket 调用） | 改 3 次 → v4；`?version=2` 返回第二版；历史 3 条；过期 `expected_version` → 409；回滚 → v5 | `evidence/http-demo.txt` |
| Alembic（SQLite） | `DATABASE_URL=sqlite:///./var/mig_demo.db alembic upgrade head` | revision `3248a1 (head)` | `evidence/alembic-sqlite.txt` |
| Alembic（PostgreSQL 16.9） | `DATABASE_URL=postgresql+psycopg://... alembic upgrade head` | revision `3248a1 (head)` | `evidence/alembic-pg.txt` |
| PG 方言 DDL 编译 | `python scripts/pg_ddl_preview.py` | UUID/JSONB/唯一约束/外键/索引全部生成 | `evidence/postgres-ddl.sql`、`evidence/pg-ddl-check.txt` |
| 真实 PostgreSQL 16.9 端到端 | `PG_TEST_URL=... python scripts/pg_live_check.py` | 14/14：建表、种子、改 3 次、查 v2、历史、行锁阻塞、409、版本连续 | `evidence/pg-live.txt` |

真实库连接：本机 PostgreSQL 16.9（`postgresql+psycopg://postgres@127.0.0.1:15432/taxonomy3248`，
仅本地临时实例，虚构数据）。**没有**在客户云账号、Docker 容器或正式 CI 上跑过。

## 2. 三条验收标准的现场输出

```
PATCH 第 1 次 -> 200 version=2
PATCH 第 2 次 -> 200 version=3
PATCH 第 3 次 -> 200 version=4
GET 当前 -> 200 version=4 name=先进制造与工业服务
GET ?version=2 -> 200 version=2 name=先进制造（修订） is_current=False
GET /history -> 200 total=3
  v3→v4 actor=demo.operator at=2026-12-03T13:01:41.152657+00:00 before.name=先进制造 after.name=先进制造与工业服务
  v2→v3 actor=demo.operator ... before.name=先进制造（修订） after.name=先进制造
  v1→v2 actor=demo.operator ... before.name=先进制造 after.name=先进制造（修订）
```

## 3. 已知边界

- 行故意锁定测试依赖 `FOR UPDATE NOWAIT`，SQLite 不支持该语法（方言自动省略），
  所以「锁真的生效」这一条只在真实 PostgreSQL 上有意义，也只在 PG 上验证；
- 快照表按版本存全量，存储量 ≈ 版本数 × 单标签内容，量级很小（百级标签、十级版本），
  若未来单标签版本上千，可改成「最近 N 版全量 + 更早按历史重放」；
- `?version=n` 对 `n > 当前版本` 返回 404 而不是空对象，前端需要按 `current_version` 处理；
- 本机没有客户 CI 与代码评审流水线，`pre-commit`/GitHub Actions 只在文档里给出建议配置。
