# 设计说明：标签版本与变更历史（S2-TAX-003）

## 1. 为什么要「快照表 + 历史表」两张表

只有历史表也能靠「从 v1 逐条重放」还原任意版本，但重放依赖每条 before/after 都绝对可靠，
一旦有一行写错或漏写，后面所有版本的还原都错。这里把两种诉求拆开：

| 表 | 回答的问题 | 读路径 |
| --- | --- | --- |
| `taxonomy_tag_version` | 「第 n 版长什么样」 | `?version=n` 直接取一行，O(1)，与历史行数无关 |
| `taxonomy_tag_history` | 「谁在什么时候把什么改成了什么」 | `/history` 倒序分页，给人看、给审计看 |

两张表在同一事务里写，`(org_id, tag_id, version)` 唯一约束保证同一版本不会出现两条快照。
`tests/test_version_history.py::test_current_detail_matches_latest_snapshot` 把「主表当前值 ==
当前版本快照」写成用例，防止两张表漂移。

## 2. 版本号语义

- 建标签：`version = 1`，同时写 v1 快照，**不写历史**（没有「修改前」）；
- 每次生效修改：`version + 1`，写一条 `version_from → version_to` 的历史；
- 内容没变（字段归一后完全相同）：不涨版本、不写历史，返回 `changed: false`；
- 回滚：把历史版本内容作为一次**新**修改写回，版本继续 +1，`action=revert`，历史行不改写。

所以「改 3 次后 version = 4，历史 3 条」是定义直接推出来的结果，不是特判。

## 3. 并发控制

三层，从便宜到贵：

1. **乐观锁（业务层）**：请求可带 `expected_version`，与当前不一致直接 409，省掉一次写；
2. **行锁（数据库层）**：`SELECT ... FOR UPDATE` 把该标签行锁住，避免两个事务同时基于旧值计算；
3. **条件更新（兜底层）**：`UPDATE ... SET version = :to WHERE id = :id AND version = :from`，
   `rowcount = 0` 说明有事务抢先提交，直接 409 `version_conflict`，不覆盖、不自动重试。

第 3 层是真正保证「版本不跳号、不丢更新」的那一层；第 1、2 层只是把冲突提前、减少无谓写。
`scripts/pg_live_check.py` 在真实 PostgreSQL 16.9 上验证：A 持锁未提交时，B 的
`FOR UPDATE NOWAIT` 直接被拒（`OperationalError`，等待 0.05s 量级），A 提交后 B 再写得到
409 `version_conflict`，落库结果以 A 为准。

## 4. 上下级校验

改「上级」时校验：目标存在、同租户、未软删、不是自身、不在自身子树里。子树判定沿
`parent_id` 上溯（带 `seen` 集合防止脏数据成环导致死循环），命中自身即 422 `parent_cycle`。
软删的上级视为不可用，避免把标签挂到已删除节点下成为孤儿。

## 5. 读接口口径

`GET /api/taxonomy/tags/{tag_id}`：

- 不带 `version`：返回主表当前值 + 当前版本快照的 `effective_at`，`is_current: true`；
- 带 `version=n`：只查快照表，返回 `is_current`、`current_version`、`available_versions`，
  调用方（历史推荐记录）能判断「这条推荐当时引用的是不是最新版」；
- `n > 当前版本` → 404 `version_not_found`（带 `current_version`）；`n < 1` → 422。

`GET /api/taxonomy/tags/{tag_id}/history`：按 `operated_at DESC, version_to DESC` 排序，
分页上限由 `TAXONOMY_HISTORY_PAGE_SIZE_MAX`（默认 100）封顶，返回 `total` 供前端翻页。

## 6. 与统一技术约定对齐

- FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16；SQLite 仅用于本机/CI 等价验证；
- 表统一带 `id/org_id/site_id/created_at/created_by/updated_at/deleted_at`，删除只软删；
- 多租户按 `X-Org-Id` 隔离，越权读一律 404（不泄露存在性）；
- 配置与连接串只从环境变量读（`app/config.py`），仓库里只有 `.env.example`；
- 金额字段本单不涉及；本单不引入任何向境外发送数据的第三方 SDK。
