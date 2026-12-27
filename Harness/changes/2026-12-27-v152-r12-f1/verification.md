# R12 F1 · 验证记录

## 环境（严格隔离）

- 工作目录：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/r12-f1/backend`
- 数据库：`TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_r12f1'`（独立空库，**未触碰 5433 `qa_metadata`**）
- 图库：`TEST_NEO4J_URI='bolt://localhost:7688'`（测试实例，**未连 7670/生产**）
- 串行锁：`python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机多线共享锁）
- 迁移/生产：未跑迁移、未连接生产、未 push / 开 PR / 合并

## 1. RED（修复前，提交 1171ac86 的测试 + fe2fe77e 的服务代码）

命令：

```bash
cd <worktree>/backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_r12f1' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v152_r4_batch_recovery.py::TestR4Concurrency -q
```

结果：**3 failed, 1 passed**，退出码 **1**。

- `test_同摘要并发_预检竞态仍幂等`：`assert [201, 409] == [200, 201]`；409 响应 `details` 含 `code=CROSS_DOMAIN_REFERENCE` 且 `otherDraftKey` 等于自身 `draftKey`（与 CI #1029 失败体一致）。
- `test_同摘要并发_开草稿撞既有批次仍幂等`：`assert [201, 409] == [200, 201]`；409 响应 `"草稿 ont09-… 当前状态 DRAFT，不允许 重复建草稿"`（`DraftError` 经 `except DomainError` 直抛）。
- `test_不同摘要同键并发仍拒绝`：状态 `[201,409]` 但 409 `details` 为空（未归一为 `ONT09_DRAFT_KEY_CONFLICT`）。
- `test_同摘要并发确认幂等不重复`（既有 gather 用例）：通过（偶发）。

既有用例偶发复现（修复前，同一命令循环 12 次）：

```bash
for i in $(seq 1 12); do … pytest \
  "app/tests/integration/test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复" -q; done
```

结果：**2/12 失败**（run 7、run 11），均为 `assert [201, 409] in ([200, 201], [200, 200])`，响应体同 CI（`otherDraftKey == 自身 draftKey`）。

## 2. GREEN（修复后，提交 869aff6a）

| # | 命令（均在上述 env + 锁包装下） | 结果 | 退出码 |
|---|---|---|---:|
| 1 | `pytest app/tests/integration/test_v152_r4_batch_recovery.py::TestR4Concurrency -q` | **4 passed**（4.86s） | 0 |
| 2 | `pytest app/tests/integration/test_v152_r4_batch_recovery.py -q` | **11 passed**（14.48s） | 0 |
| 3 | `pytest app/tests/integration/test_v152_ont_09_import_apply.py app/tests/integration/test_v15_int02_draft.py app/tests/integration/test_v15_ont_09_template_preview.py app/tests/integration/test_v152_int02_projection.py app/tests/integration/test_v152_int02_semantic_draft.py -q` | **52 passed**（81.40s） | 0 |
| 4 | `pytest app/tests/unit/test_v15_int02_draft.py app/tests/unit/test_v15_ont_09_templates.py -q` | **50 passed**（24.65s） | 0 |
| 5 | 既有偶发用例连续 10 次（循环） | **10/10 passed**（每次 2.38–2.72s） | 0 |
| 6 | `ruff check` 三个改动文件 | All checks passed | 0 |

## 3. 确定性交错构造方式（无固定 sleep）

- `_patchPreflightRace`：双请求都进入 `assertPreflightOk` 后放行先到者；后到者等待先到者 `openDraft` 成功事件后**才**执行真实预检 ⇒ 确定性复现 CI 的预检跨域误报。
- `_patchOpenDraftRace`：双请求在 `_resolveTargetKey` 返回（均无既有行）后用 `asyncio.Event` 汇合，再把 `openDraft` 调用排序为先到者提交完成后后到者才进入 ⇒ 确定性复现 `DraftError` 交错。
- 同步点仅用 `asyncio.Event`（`asyncio.wait_for` 设 30s 防挂死护栏），不替代任何业务逻辑；全链路仍为真实 PostgreSQL + HTTP API。

## 4. 断言覆盖

- 同摘要并发：状态 `[200, 201]`；同 `draftKey`；`created` 为 `[False, True]`、`idempotent` 为 `[False, True]`；`knowledge_draft_change` 仅 1 行；`semantic_release` 仅 1 行（基线）；`ONTOLOGY_IMPORT` 审计仅 1 条 `CREATE`（无 `REJECT`）。
- 不同摘要同键并发：`[201, 409]`；409 `details.code == ONT09_DRAFT_KEY_CONFLICT`；仅 1 行草稿；1 条 `CREATE` + 1 条 `REJECT` 审计（未放宽）。
- 既有用例断言未删除、未降门槛。
