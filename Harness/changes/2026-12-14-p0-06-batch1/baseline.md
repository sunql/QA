# P0-06 第一批（V1.2）— baseline.md

## 1. 基线口径

| 项 | 值 |
|---|---|
| 被复核的 CI run | **#602** = run `49265834633`（event `push`，head `d4dfb4599fb0df78b41da943a93bf358587c2f7c`，created 2026-12-14T10:31:33Z） |
| 本分支基线 | `feat/p006-test-baseline` @ `898105f4`（origin/main，含 #193/#194 合并） |
| 工作区 | 干净（仅 `docs/` 下未跟踪的用户文档） |
| 检查器 / 定义 | `.github/scripts/check_core_test_set.py`；`.github/ci-core-test-set.json`（v1，`zeroRedMode=absolute`，`coreIntegrationTests` = 41） |
| 工作流 | `.github/workflows/ci.yml` / `.github/workflows/merge-gate.yml` |

## 2. T01 结果：预期作业 / 节点 / 分片

**工作流的预期作业 = 9 个**（`ci.yml` 三个 job × matrix）：

| 作业 | 分片 | 依赖服务 | 超时(分) | #602 结论 | #602 分片规模 | #602 pytest 结果 | 结束标记 |
|---|---|---|---|---:|---|---|---|
| Frontend / typecheck + coverage | - | node22, npm | 20 | success | 309 test files / 2994 tests passed | — | （无标记；job success） |
| Backend / unit shard 0 | 0 | postgres, neo4j | 90 | success | 129 files | 2418 passed, 1 skipped | `UNIT_SHARD_DONE shard=0 status=0` |
| Backend / unit shard 1 | 1 | postgres, neo4j | 90 | success | 159 files | 2648 passed, 2 skipped | `UNIT_SHARD_DONE shard=1 status=0` |
| Backend / unit shard 2 | 2 | postgres, neo4j | 90 | success | 154 files | 2405 passed | `UNIT_SHARD_DONE shard=2 status=0` |
| Backend / unit shard 3 | 3 | postgres, neo4j | 90 | success | 158 files | 2874 passed | `UNIT_SHARD_DONE shard=3 status=0` |
| Backend / integration shard 0 | 0 | postgres, neo4j, milvus, minio | 120 | success | 112 files | 1138 passed, 10 skipped | `INTEGRATION_SHARD_DONE shard=0 status=0` |
| Backend / integration shard 1 | 1 | postgres, neo4j, milvus, minio | 120 | success | 112 files | 1246 passed, 17 skipped | `INTEGRATION_SHARD_DONE shard=1 status=0` |
| Backend / integration shard 2 | 2 | postgres, neo4j, milvus, minio | 120 | success | 112 files | 1003 passed, 4 skipped | `INTEGRATION_SHARD_DONE shard=2 status=0` |
| Backend / integration shard 3 | 3 | postgres, neo4j, milvus, minio | 120 | success | 111 files | 1011 passed | `INTEGRATION_SHARD_DONE shard=3 status=0` |

**分片映射（实际工作流）**：
- **backend unit**：`app/utils/ci_shard.py` 的**路径稳定哈希**（`assignShard`）→ 4 分片；当前 604 个 unit 文件 → 0:132 / 1:159 / 2:154 / 3:159
- **backend integration**：`find app/tests/integration -name 'test_*.py' -print0 | sort -z` 排序后**下标 mod 4**（不是哈希）；当前 448 个文件 → 112/112/112/112（#602 时是 447 → 112/112/112/111）
- **frontend**：whole-job（无分片）

**baseline.csv**（同目录，1136 行，列 `kind,job,shard,node,depends_on,timeout_min,baseline_status,notes`）覆盖：
- 9 个 `job` 行（每行含分片 / 依赖 / 超时 / #602 结果）
- 41 个 `core-suite` 行（`ci-core-test-set.json` 的 coreIntegrationTests → 各套件所属 integration 分片）
- 482 个 `core-node` 行（41 个核心集成套件 `--collect-only` 得到的测试节点 → 所属分片）
- 604 个 `unit-file` 行（unit 全部测试文件 → ci_shard 分片）

**「取消 / 收集 0 / 缺结束标记不能算通过」的判定（本批实测）**：
- `baseline_status` 的取值只有「能判为通过/失败」的证据；**取消 ✅ / 收集 0 / 缺结束标记** 三种情况一律**不算通过**，由 `ci_failure_set.assessJob` 判为 `UNUSABLE`（本地单测已验：`test_assessJob_treats_cancelled_as_unusable` / `test_assessJob_treats_missing_marker_as_unusable` / `test_assessJob_treats_skipped_as_unusable`）。
- #602：9/9 job `static success`，8 个 backend 分片都有完成标记且 `status=0`；**无取消 / 无收集 0 / 无缺标记**。

## 3. 以旧 41 套为参照的对比（当前收集节点）

| 分类 | 数量 | 明细 |
|---|---:|---|
| 旧 41 套（参照，`ci-core-test-set.json`） | 41 | 全部存在（文件缺失 = 0） |
| 当前收集：41 套 → 482 节点 | 482 | 每个套件都至少收集到 1 个节点（缺失 = 0） |
| **缺失** | **0** | — |
| **重命名** | **0** | `git log --diff-filter=R -- backend/app/tests/integration` 无记录；41 条路径全部保留 |
| **新增（相对 #602 的 d4dfb459）** | **5 文件** | `app/tests/integration/test_p103_t02_legacy_baseline.py`（T02）、`app/tests/unit/test_dependency_status.py`、`app/tests/unit/test_p103_t02_reference_loss_baseline.py`、`app/tests/unit/test_p103_t03_migration_guard.py`、`app/tests/unit/test_policy_fingerprint_write_guard.py` |

**分片规模变化**（#602 → 当前 main）：
- integration：447 → 448 文件（+ test_p103_t02_legacy_baseline.py）→ 分片由 112/112/112/111 变 112/112/112/112
- unit：600 → 604 文件（+ 4 个）→ 0:129→132 / 1:159→159 / 2:154→154 / 3:158→159

## 4. 复跑命令（去敏）

```bash
# 核心集合 41 套的节点数（当前 main / 本分支）
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p006 \
TEST_NEO4J_URI=bolt://localhost:7688 \
uv run python -m pytest --collect-only -q $(python3 -c \
  "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))")
# 期望：482 tests collected

# baseline.csv 的生成口径（分片映射）
uv run python -m app.utils.ci_shard --root app/tests/unit --shards 4 --shard 0   # unit shard 0 文件清单
# integration 分片：排序后的下标 mod 4（见 ci.yml 的 for ((i=shard_index; i<len; i+=4))）
```

## 5. 环境说明（去敏）

| 项 | 值 |
|---|---|
| 本批专用测试库 | `qa_metadata_test_p006`（localhost:5433，可销毁；`alembic upgrade head` → 0210） |
| Neo4j 测试实例 | `bolt://localhost:7688` |
| 共享库注意 | 本地 `qa_metadata_test` 已被另一分支（T04）升到 `0212`，本分支（main 基线，无 0212 迁移）不可用 ⇒ 用本批专用库 |
