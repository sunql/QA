# B01 · 验证记录（verification）

- **任务包**：B01｜业务对象发布与责任信息回归（V1.0 收口 · B 线 · W0）
- **基线**：`origin/main` = `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`
- **分支**：`feat/b01-publish-responsibility-regression`（worktree `.worktrees/b01`）
- **环境**：真实 PostgreSQL `localhost:5434`（容器 `qa-pg-a1`），自建隔离库 `qa_metadata_test_b01`；
  Neo4j `bolt://localhost:7688`（测试实例）；Milvus 库名 `qa_v14b01`（本包不写向量）。
  **未写 5433；未使用他人专用库 `qa_metadata_test_ui06` / `dev12` / `dev1820`。**
- **单测串行锁**：`python3 ~/.qa-tools/qa_pytest_lock.py`（本机同时只跑一个 pytest）。
- **验证时间**：2026-12-29

---

## 1. 真实命令与退出码

| # | 命令 | 退出码 | 原始日志 |
|---|---|---|---|
| 1 | `bash run_b01_migration_evidence.sh`（隔离库 5434/`qa_metadata_test_b01`：`alembic heads/current/upgrade head/downgrade 0233/upgrade head` + 库对象核对） | **0** | `evidence/migration-evidence.log` |
| 2 | `./run_b01_tests.sh app/tests/integration/test_b01_publish_responsibility_regression.py -s -q`（20 用例） | **0**（20 passed） | `evidence/verification-tests.log` |
| 3 | `./run_b01_tests.sh app/tests/unit/test_business_object_publish.py app/tests/integration/test_business_object_publish_api.py app/tests/integration/test_business_object_published_release_migration.py app/tests/integration/test_business_object_responsibility_api.py -q`（既有 #370 回归基线） | **0**（40 passed） | `evidence/baseline-existing-tests.log` |
| 4 | `./run_b01_tests.sh app/tests/integration/test_b01_publish_responsibility_regression.py -s -q -k BatchReads`（批读查询数专项） | **0**（1 passed） | `evidence/batch-query-count.log` |
| 5 | `.venv/bin/python -m ruff check app/tests/integration/test_b01_publish_responsibility_regression.py` | **0**（All checks passed） | 命令输出（无日志文件） |

> `run_b01_tests.sh` 已改为任务书要求的调用形态：
> `python3 "$HOME/.qa-tools/qa_pytest_lock.py" .venv/bin/python -m pytest -p no:randomly ...`，
> 并设置 `TEST_DATABASE_URL=...5434/qa_metadata_test_b01`、`TEST_NEO4J_URI=bolt://localhost:7688`、
> `MILVUS_TEST_DB_NAME=qa_v14b01`。

---

## 2. 迁移证据（`evidence/migration-evidence.log`）

| 步骤 | 实测 | 退出码 |
|---|---|---|
| `alembic heads` | `0234 (head)` | 0 |
| `alembic current` | `0234 (head)` | 0 |
| `alembic upgrade head` | 幂等（已在 head） | 0 |
| `alembic downgrade 0233` | `Running downgrade 0234 -> 0233` | 0 |
| `alembic current` | `0233` | 0 |
| `alembic upgrade head` | `Running upgrade 0233 -> 0234` | 0 |
| `alembic current` | `0234 (head)` | 0 |
| `published_release_id` 列 | `bigint` / `is_nullable=YES` / `column_default=NULL` | 0 |
| FK `fk_business_object_published_release` | `confdeltype='r'`（**RESTRICT**） | 0 |
| 索引 `ix_business_object_published_release` | 存在 | 0 |
| 迁移后行数 / 非空指针数 | 30 行 / **0 个非空指针**（**不回填**） | 0 |

**回退策略实测**：`downgrade 0233` 后列/FK/索引一并消失；业务对象行**不丢**；
指针值丢失（派生数据，下次激活重写）；再 `upgrade head` 恢复列/FK/索引且存量行指针恒 NULL。
（另见用例 `TestB01Migration::test_downgrade_to_0233_then_upgrade_is_lossless` /
`test_migration_writes_no_rows`，均 PASS。）

---

## 3. 状态矩阵（预期 vs 实测）

用例文件：`backend/app/tests/integration/test_b01_publish_responsibility_regression.py`（真实 PG + HTTP API）。

| 场景 | 指针 / 状态 | 预期 `publishStatus` | 实测 | 用例 | 结果 |
|---|---|---|---|---|---|
| 无指针（未发布 / 存量） | NULL | `null`（未知） | `null`、`publishedReleaseId=null`、`publishedReleaseVersion=null` | `test_no_pointer_is_unknown` | **PASS** |
| 激活（ACTIVE） | = release.id / ACTIVE | `PUBLISHED` | `PUBLISHED` + 指针/版本一致 | `test_active_release_derives_published` | **PASS** |
| 归档（ARCHIVED） | 指针保留 / ARCHIVED | `ARCHIVED` | `ARCHIVED`，指针不丢 | `test_archived_release_derives_archived` | **PASS** |
| 指针指向 VALIDATED | = release.id / VALIDATED | `PENDING` | `PENDING` | `test_validated_pointer_derives_pending` | **PASS** |
| 指针指向 DRAFT | = release.id / DRAFT | `DRAFT` | `DRAFT` | `test_draft_pointer_derives_draft` | **PASS** |
| 回滚（副本式） | 指向**新副本** ACTIVE | `PUBLISHED`（副本）+ 旧行保持 ARCHIVED | 副本 `PUBLISHED`、旧行 `ARCHIVED`、历史行未复活 | `test_rollback_copy_repoints_to_the_copy` | **PASS** |
| 先后归档（新版不覆盖） | 保留旧指针 / 旧发布 ARCHIVED | `ARCHIVED` | 对象 A→新版 `PUBLISHED`；对象 B 保留旧指针→`ARCHIVED` | `test_object_dropped_from_next_release_keeps_old_pointer` | **PASS** |
| 域/全局交叠 | 单指针「后写者赢」 | 域归档后：全局仍 ACTIVE ⇒ 语义应为 `PUBLISHED` | 实测 `ARCHIVED`（**错误投影，已登记 D-B01-01**） | `test_domain_and_global_overlap_keeps_last_writer` | **PASS（回归确认缺陷存在）** |
| 存量行（B03-6） | 迁移前已 ACTIVE 发布的 manifest 成员，指针 NULL | `null`（**不得**从 manifest / enabled 推断） | `null`；主域 `enabled=true` 且对象在 ACTIVE manifest 中仍为 `null` | `test_legacy_row_is_not_inferred_from_manifest` | **PASS** |

---

## 4. 责任字段矩阵（预期 vs 实测）

| 场景 | `responsibleDepartment` | `responsibleDepartmentName` | `responsibleUser` | `responsibleUserName` | 用例 | 结果 |
|---|---|---|---|---|---|---|
| 只维护部门 | 标识 | 名称 | `null` | `null` | `test_department_only_does_not_fake_a_responsible_user` | **PASS** |
| 只维护责任人 | `null` | `null` | 标识 | 显示名 | `test_user_only_leaves_department_null` | **PASS** |
| 部门标识查不到组织 | 标识保留 | `null` | `null` | `null` | `test_unresolvable_department_keeps_code_and_null_name` | **PASS** |
| 责任人查不到用户 | `null` | `null` | 标识保留 | `null`（禁伪造人名） | `test_unresolvable_user_keeps_username_and_null_name` | **PASS** |
| 只填 `object_owner`（ACL 归属） | `null` | `null` | `null` | `null`（且响应不泄露 ACL 值） | `test_acl_owner_is_not_exposed_as_responsibility` | **PASS** |
| 头表类缺失 | `null` | `null` | `null` | `null` | `test_missing_header_class_is_all_null` | **PASS** |

> 既有回归基线 `test_business_object_responsibility_api.py` 等 40 用例同批 PASS
> （`evidence/baseline-existing-tests.log`）。

---

## 5. 查询数实测（`evidence/batch-query-count.log`）

监听 `before_cursor_execute`，统计 `GET /api/v1/business-objects` 中
**读 `semantic_release` 的 SELECT 次数**（**先给全部对象写入真实指针且指向 ACTIVE 发布**）：

```
[B01 发布指针批读] 读 semantic_release 的 SELECT 次数：6 对象=1 / 24 对象=1
```

- 6 对象 = **1 次**；24 对象 = **1 次**（与对象数无关，**≤ 1 次专用批查询**）；
- 断言 `publishQueryCounts[0] == 1` 且两次相等；同时断言所有对象派生 `PUBLISHED`（证明确实解析了指针）。
- **PASS**。

---

## 6. 权限负例

`test_invisible_object_leaks_nothing`（对象 B01RESTRICTED 已带发布指针与责任元数据，
无权限账号 `b01_nobody`）：
- 列表不含 `B01RESTRICTED`；
- 详情 `GET /api/v1/business-objects/B01RESTRICTED` ⇒ **403**；
- 403 响应体不含对象码 / 部门标识 / 责任人标识 / 发布版本号 / 发布 id。
- **PASS**。

---

## 7. 逐项验收对照（任务书 §3）

| 验收项 | 实测值/结果 | 证据路径 | 状态 |
|---|---|---|---|
| 0233→0234 / 候选 head 在隔离库成功 | head=0234；upgrade/downgrade 往返 exit=0 | `evidence/migration-evidence.log` | **PASS** |
| 已有数据可读 | downgrade→upgrade 后行不丢、HTTP 可读且无指针 | `evidence/verification-tests.log`（`test_downgrade_to_0233_then_upgrade_is_lossless`） | **PASS** |
| 无未授权写入 | 迁移行数不变；存量行不回填（非空指针 0） | `evidence/migration-evidence.log`、`test_migration_writes_no_rows` | **PASS** |
| 迁移回退策略可验证 | 0234→0233 列/FK/索引消失、行保留、可再升级 | `evidence/migration-evidence.log` | **PASS** |
| 发布/归档/激活/回滚、无指针、重叠 scope | 状态矩阵 9 项全部 PASS；域/全局交叠错误投影已登记 | §3 + `design.md` §4 | **PASS**（缺陷已登记） |
| 责任部门/责任人缺失各自明确、禁伪造人名 | 责任矩阵 6 项全部 PASS | §4 | **PASS** |
| 批量列表读指针不逐对象查询（≤1 次） | 6/24 对象均 1 次 SELECT | `evidence/batch-query-count.log` | **PASS** |
| 权限负例 | 列表隐藏 + 详情 403 + 响应无泄露 | `evidence/verification-tests.log` | **PASS** |
| 真实目标环境迁移确认（5433 `qa_metadata`） | 未授权核对/未读取 | `blockers.md` B1 | **BLOCKED** |
| 存量对象指针补录（数据治理 B03-6） | 无授权不补 | `blockers.md` B2 | **BLOCKED** |
| 域/全局交叠代码修复 | 需新增迁移，超出 B01 边界；已交最小修复设计 | `design.md` §4.2、`blockers.md` B3 | **BLOCKED** |

---

## 8. 本包改动文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/tests/integration/test_b01_publish_responsibility_regression.py` | 新增 | 20 个回归用例（迁移/状态矩阵/责任矩阵/批读/权限负例） |
| `backend/run_b01_tests.sh` | 新增 | 隔离跑测入口（5434 + `qa_metadata_test_b01` + Neo4j 7688 + Milvus `qa_v14b01`） |
| `backend/run_b01_migration_evidence.sh` | 新增 | 迁移证据采集脚本 |
| `Harness/changes/2026-12-29-v10-b01-publish-responsibility-regression/**` | 新增 | 六项交付物 + `evidence/` |

**未改动生产实现**：`backend/alembic/versions/*`、`backend/app/services/business_object_publish.py`、
`business_object_responsibility.py`、`semantic_release_*.py`、`schemas.py`、API/前端/i18n 零改动。
