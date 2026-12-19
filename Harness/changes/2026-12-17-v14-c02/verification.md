# C02 · 验证记录（Harness V1.4）

- **环境**：worktree `.worktrees/v14-c02`（分支 `feat/v14-c02`，基线 origin/main `85d10606`）
- **专用库**：`qa_metadata_test_v14c02`（localhost:**5434**，alembic head `0218`，守卫白名单 `qa_metadata_test*` + 回环主机）
- **隔离**：`MILVUS_TEST_DB_NAME=qa_v14c02`（独立库，未 drop 任何既有集合）；`TEST_NEO4J_URI=bolt://localhost:7688`；pytest 全程经 `/tmp/qa_pytest_lock.py` fcntl 排他锁串行（同机其它线并发时未抢跑）
- **凭据**：密码仅在环境变量/进程内传递，未入任何档案

## 1. 环境准备（实测）

```bash
# 工作区 .env：从主检出 backend/.env 复制，DATABASE_URL 改写为
# postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14c02
cd backend && uv sync --frozen --extra dev          # Checked 167 packages
export DATABASE_URL=$(grep -m1 '^DATABASE_URL' .env | cut -d= -f2-)
uv run alembic upgrade head                          # INFO Context impl PostgresqlImpl（无升级输出=已在 head）
psql …5434/qa_metadata_test_v14c02 -tAc "SELECT version_num FROM alembic_version"
# ⇒ 0218
```

Milvus 独立库创建（一次性，幂等）：

```bash
.venv/bin/python -c "
from pymilvus import connections, db
connections.connect(host='localhost', port='19530', user='root', password='***', db_name='default')
names = list(db.list_database())
if 'qa_v14c02' not in names: db.create_database(db_name='qa_v14c02')
"
# ⇒ created qa_v14c02（此前 list：qa_v14c01/qa_v14b01/qa_test/qa_v13*/… 未动）
```

## 2. 起始回归（任务书 §5 套件，改动前基线）

```bash
TEST_DATABASE_URL=… TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v14c02 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_contract_clause_{contract_no,extract,migration,review}.py \
  app/tests/integration/test_delete_document_relations.py \
  app/tests/integration/test_document_relation_extraction.py \
  app/tests/integration/test_wiki_import_{api,catalog,retry_api}.py \
  app/tests/unit/test_document_relation_extraction_prompt.py
```

**结果：172 passed，exit 0**（154.73s）。

## 3. 逐项验证（新增用例，全部实跑）

| 用例 | 文件::节点 | 首跑 | 终态 |
|---|---|---|---|
| 四维对账不波及相邻前缀 | test_v14_c02_artifact_reconciliation.py::test_cleanup_reconciles_four_dimensions_without_adjacent_prefix_bleed | 修夹具（缺 catalog seed、version_no 冲突）后 | PASS |
| 多版本删除顺序链+指针解除 | ::test_delete_document_multi_version_releases_pointer_then_db_commit | 真 v1 flush 撞配额 ⇒ 改记录型打桩（D2 决策） | PASS |
| 对象存储失败补偿+重试 | ::test_artifact_cleanup_failure_compensation_and_retry | 首跑 PASS | PASS |
| 删除重建同 page_id | test_v14_c02_wiki_import_lifecycle.py::test_delete_then_reimport_rebuilds_same_page_id | 修 422（autoClassify=False 显式关闭）后 | PASS |
| 全跳过重跑=SUCCEEDED | ::test_rerun_all_skipped_batch_status_succeeded | PASS | PASS |
| 同键不同指纹不覆盖 | ::test_same_page_id_different_fingerprint_never_overwrites | 修断言（响应无 contentHash ⇒ 改读 DB 前后对比） | PASS |
| 向量同步恰好一次 | ::test_vector_sync_runs_exactly_once_when_enabled | **RED：实得 2 次**（`[['PAGE-UNTITLED-43D0E723'], […]]`） | 修复后 GREEN（1 次/0 次） |
| 路径A 拒绝+零审计固化 | test_v14_c02_review_paths_audit.py::test_relation_reject_records_operator_but_no_audit_row | PASS | PASS |
| 路径A 接受转正 | ::test_relation_accept_promotes_and_records_operator | PASS | PASS |
| 路径A 拒绝重进队取证 | ::test_rejected_triple_is_requeued_by_next_extraction | 两次修读法（identity map 陈旧读 ⇒ 先取标量再 expire_all；MissingGreenlet 规避） | PASS（**结论=FAIL 取证**：复活现状） |
| 路径B 拒绝审计行 | ::test_clause_reject_writes_audit_row_with_note_and_actor | PASS | PASS |
| 路径B 接受审计行+入图 | ::test_clause_accept_writes_approve_audit_and_publishes_fact | PASS | PASS |

## 4. 回归（改动后）

| 范围 | 结果 |
|---|---|
| C02.01 链路（artifact lifecycle + v2 shadow + audit + delete relations） | 192 passed，exit 0（182.29s） |
| C02.02 wiki 全家（import api/dedup/retry/catalog + 新文件） | 78 passed，exit 0（153.08s） |
| C02.03 审核链（relation extraction/candidate table + clause review/extract/migration + 新文件） | 94 passed + 1 失败（当时读法 bug）→ 修复后本文件单独 5 passed；审核链既有 90 例未因修复受影响 |
| **最终全量**（§5 套件 + 全部新文件 + wiki_dedup + wiki_page_id） | 见下方「最终复跑」 |

### 最终复跑（交付前）

```bash
TEST_DATABASE_URL=… TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v14c02 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_contract_clause_{contract_no,extract,migration,review}.py \
  app/tests/integration/test_delete_document_relations.py \
  app/tests/integration/test_document_relation_extraction.py \
  app/tests/integration/test_wiki_import_{api,catalog,retry_api}.py \
  app/tests/integration/test_wiki_dedup_api.py \
  app/tests/unit/test_document_relation_extraction_prompt.py \
  app/tests/integration/test_v14_c02_artifact_reconciliation.py \
  app/tests/integration/test_v14_c02_wiki_import_lifecycle.py \
  app/tests/integration/test_v14_c02_review_paths_audit.py \
  app/tests/integration/test_document_artifact_lifecycle.py \
  app/tests/integration/test_document_delete_v2_shadow.py \
  app/tests/integration/test_document_audit.py \
  app/tests/unit/test_wiki_page_id.py
```

**结果：225 passed，exit 0**（410.51s；实测时段同机有其它线的 research 套件并行绕锁运行，故 wall time 长于单项轮次——判据为退出码与通过数，非时长）。

```bash
git diff --check    # OK（无空白错误）
```

## 5. 静态检查

- `ruff check`：3 个新测试文件在 fix 前报 4 个 I001（import 排序）；**基线 origin/main 同文件同样报 I001**（`ruff check` on `git show origin/main:…wiki_import_service.py` ⇒ 1 fixable）⇒ 判定为仓库既有状态而非本包引入，保持最小 diff 未采纳 --fix。
- 新增测试文件采用 `test_v14_c02_*.py` 命名（任务书 §5 约定）。

## 6. CI 分片影响（交 B03/B05）

新增 3 个 **integration** 测试文件：
- `app/tests/integration/test_v14_c02_artifact_reconciliation.py`
- `app/tests/integration/test_v14_c02_wiki_import_lifecycle.py`
- `app/tests/integration/test_v14_c02_review_paths_audit.py`

integration 分片为**排序后下标 mod 4** ⇒ 三个新文件入集后，其后所有 integration 测试文件的分片归属右移（B03/B05 的分片基线与性能归因需把这三个文件计入）。unit 侧未新增文件（unit 分片 ci_shard 哈希不受影响）。

## 7. 复跑条件（环境不可用时）

- PG 5434 + Milvus 19530 + Neo4j 7688 + MinIO 全部本地可达（本轮实测均 up）；
- pytest 锁：`python3 /tmp/qa_pytest_lock.py`（同机其它线并行时必须用）；
- Milvus `qa_v14c02` 库若被清理：按 §1 幂等重建；
- 全量 unit 套件未跑（仓库已知 IO 挂起，不作门禁——只跑定向套件）。
