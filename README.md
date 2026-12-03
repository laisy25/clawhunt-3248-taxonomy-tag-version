# 会员空间平台 · 标签版本与变更历史（工单 S2-TAX-003）

字典与标签中心的「标签版本」切片：每次生效修改让 `version` 加 1，`taxonomy_tag_history`
记录修改前后的名称、定义、上级、别名与操作人/时间，`GET .../history` 按时间倒序返回，
`GET ...?version=n` 返回第 n 版的快照，供历史推荐记录回溯。

技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（本地可用 SQLite 跑同一套元数据）。

## 1. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/healthz` | 探活 |
| GET | `/api/taxonomy/tags` | 当前标签列表（每条带当前 `version`） |
| POST | `/api/taxonomy/tags` | 建标签，落到 v1 快照 |
| GET | `/api/taxonomy/tags/{tag_id}?version=n` | 不传 `version` 返回当前版本；传 `n` 返回第 n 版快照 |
| PATCH | `/api/taxonomy/tags/{tag_id}` | 部分更新，一次生效修改 = `version + 1` + 一条历史 |
| GET | `/api/taxonomy/tags/{tag_id}/history` | 变更历史，按 `operated_at` 倒序，支持 `limit`/`offset` |
| POST | `/api/taxonomy/tags/{tag_id}/revert` | 把历史版本内容作为一次新修改写回（历史行不改写） |

本单核心的三条调用（可直接复制）：

```
GET /api/taxonomy/tags/{tag_id}?version=n
PATCH /api/taxonomy/tags/{tag_id}
GET /api/taxonomy/tags/{tag_id}/history
```

请求头：`X-Org-Id` / `X-Site-Id` / `X-Actor`（网关透传；缺省取环境变量默认值）。

错误码：`tag_not_found`(404)、`version_not_found`(404)、`version_conflict`(409)、
`tag_code_exists`(409)、`parent_cycle`(422)、`invalid_parent`(422)、
`tag_name_required`(422)、`alias_equals_name`(422)、`alias_too_long`(422)、`validation_error`(422)。

## 2. 运行

```bash
python -m venv .venv && . .venv/Scripts/activate      # Windows
pip install -r requirements.txt
cp .env.example .env                                   # 只改环境变量，不改代码

python scripts/init_db.py                              # 建表 + 虚构种子（6 个标签）
python -m uvicorn app.main:app --port 8329             # 起服
python scripts/http_demo.py                            # 真实 HTTP 走完 改 3 次 → v4 / 查 v2 / 看历史
```

PostgreSQL 16 部署：

```bash
export DATABASE_URL='postgresql+psycopg://app@db:5432/taxonomy'
alembic upgrade head
```

## 3. 测试

```bash
python -m pytest -q                                    # 全部用例，不需要 Docker / 云账号
python scripts/refresh_evidence.py                     # 重新生成 evidence/*.txt
```

- `tests/test_version_history.py`：三条验收标准 + 版本/快照/历史一致性、回滚、分页；
- `tests/test_concurrency.py`：`expected_version` 冲突、条件更新挡过期写、唯一约束兜底、版本不跳号；
- `tests/test_validation.py`：版本越界、租户隔离、软删除、上级成环、别名口径；
- `tests/test_contract.py`：PostgreSQL 方言 DDL、README 契约、OpenAPI 路径。

## 4. 数据模型

| 表 | 作用 | 关键约束 |
| --- | --- | --- |
| `taxonomy_tag` | 标签主表，`version` 是当前生效版本 | `uq_tag_org_code`、`fk_tag_parent` |
| `taxonomy_tag_version` | 一版一行快照（`name/definition/parent_id/aliases/status/effective_at`） | `uq_tag_version_org_tag_version`（org, tag, version 唯一） |
| `taxonomy_tag_history` | 一次修改一行，存前后值与操作人、时间 | `ix_tag_history_tag_at`、`ix_tag_history_tag_version` |
| `audit_log` | 跨模块留痕（建/改/回滚） | `ix_audit_org_object` |

统一字段：`id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`；
删除只做软删除；金额类字段本单不涉及；配置与密钥只从环境变量读取。

## 5. 一致性与并发

- 修改走「`SELECT ... FOR UPDATE` 行锁 + `UPDATE ... WHERE version = :from` 条件更新」，
  rowcount=0 即返回 409 `version_conflict`，不覆盖别人的修改、不重试；
- 主表版本自增、快照行、历史行、审计行在同一事务提交，任一步失败整笔回滚；
- `(org_id, tag_id, version)` 唯一约束兜底，重复写版本快照直接被数据库拒绝；
- 内容没变时不涨版本、不写历史（`changed: false`），避免空转刷版本号。

## 6. 依赖与对接点

本单无外部依赖，可直接对接：

- 历史推荐记录回溯：按 `tag_id` + `version` 调 `GET /api/taxonomy/tags/{tag_id}?version=n`；
- 标签编辑页：提交 `expected_version` 做乐观锁，409 时提示「已被他人修改」并刷新；
- 鉴权与 RBAC 在网关侧，本单只消费 `X-Actor` 做留痕；
- 迁移脚本：`migrations/versions/3248a1_tag_version_history.py`（Alembic，PostgreSQL 16 / SQLite 均可跑）。

## 7. 交付物

`app/`（接口与领域服务）、`migrations/`、`tests/`、`scripts/`、`evidence/`（pytest 输出、
PostgreSQL 16 实跑记录、DDL）、`docs/design.md`、`docs/run-report.md`。
