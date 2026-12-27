# R12 F1 · baseline

- **包**：R12 遗留项 F1（修复 main 必需 CI 检查阻断的真实并发竞态）
- **日期**：2026-12-27（UTC）
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/r12-f1`
- **分支**：`fix/v152-r12-f1-ont09-concurrency`（基线 `origin/main` = **`fe2fe77e`**；未 rebase / merge / checkout main；未 push）
- **证据来源**：`Harness/changes/2026-12-27-v152-r12/{summary.md,verification.md}`（F1 / §7）与 CI #1029 失败 `Backend / integration shard 0`：`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`（`assert [201, 409] in ([200, 201], [200, 200])`）
- **迁移**：无新增 / 无修改，head 仍 **`0233`**
- **测试文件 / 节点**：
  - 未新增文件（沿用既有 `backend/app/tests/integration/test_v152_r4_batch_recovery.py`，11 用例，文件 < 800 行）；
  - **新增 3 个节点**（交 B5 重算 CI 基线）：`TestR4Concurrency::test_同摘要并发_预检竞态仍幂等`、`TestR4Concurrency::test_同摘要并发_开草稿撞既有批次仍幂等`、`TestR4Concurrency::test_不同摘要同键并发仍拒绝`。
- **环境**：`TEST_DATABASE_URL` = 独立库 `qa_metadata_test_r12f1` @ `localhost:5434`（未触碰 5433 `qa_metadata`）；`TEST_NEO4J_URI=bolt://localhost:7688`；pytest 经 `~/.qa-tools/qa_pytest_lock.py` 串行；未连接生产。
- **改动文件**：
  - `backend/app/services/ontology_import_service.py`
  - `backend/app/services/ontology_import_policy.py`
  - `backend/app/tests/integration/test_v152_r4_batch_recovery.py`
- **提交**：`1171ac86`（test）、`869aff6a`（fix）
- **RED 基线**：修复前 `TestR4Concurrency` = 3 failed / 1 passed（exit 1）；既有偶发用例 12 次中 2 次失败。
