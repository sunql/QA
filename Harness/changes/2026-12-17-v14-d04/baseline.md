# V1.4 D04 · 模型默认值与用量核算 —— 基线（baseline）

- 日期：2026-12-19
- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D04_模型默认值与用量核算_Harness_V1.4.md`
- 分支：`feat/v14-d04`　｜　工作区：`.worktrees/v14-d04`
- 开工基线：`git rev-parse HEAD` = `5f6e6e99cd11646ec9f7cce250e2e906387e5b14`（origin/main；工作区干净）
- 隔离环境别名：`v14-d04`
  - PG（端口 5434）：`qa_metadata_test_v14d04`（`alembic upgrade head` 到 `0218_evidence_envelope_binding`，与 main 迁移头一致；本包**无新迁移**）
  - Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`
  - Milvus 逻辑库：`MILVUS_TEST_DB_NAME=qa_v14d04` / `MILVUS_DB_NAME=qa_v14d04`（不 drop default）
  - 未连接/未清理 `qa_metadata`、`qa_metadata_test` 或其他 `qa_metadata_test_v14*`。

## 1. 上游复用基线（均已在 main）

| 上游 | 引用内容 |
|---|---|
| #233（V1.3 D04，`5d3df87b`） | `Harness/changes/2026-12-16-v13-d04-p1-07/`（route-policy.csv / usage-diff.csv / reject-tests.md）；迁移 0217 `session_usage.execution_id`；`model_gateway/authorization.py` 许可交集下沉路由层；`infrastructure/llm/transient_retry.py` `TOTAL_ATTEMPT_BUDGET=2`；`usage_reconciliation_service.py` |
| A02（#229，`b44d1f59`） | `app/services/execution_context.py`（executionId / stepId / attempt / attemptKey） |
| B01（#251，`da835eb2`） | 真实语义召回 + `handoff-manifest.json`；真实 embedding oMLX :8888 / bge-m3-mlx-8bit / 1024 维可用（本包未发起真实付费调用） |
| D08（#240，`03c40e2a`） | 工具注册表独占（本包**未改** `agent_tool_config*` / `agent_catalog.py`） |
| V1.4 已合并包 | A01 `c26978fa`、A05 `792f7759`、B04 `55a8f2db`、D07 `8d7fb658` |

## 2. 开工前只读检查（实测）

```bash
git rev-parse HEAD
# 5f6e6e99cd11646ec9f7cce250e2e906387e5b14
git status --short
# （空）
git grep -nE 'sessionTurnCount|cost_threshold|recordUsage|_recordDirectUsage' -- backend/app backend/scripts frontend/src scripts/ci .github
# 命中：chat_usage.py / chat_service.py / model_router_service.py / token_usage_service.py / research_* / schema 等
```

## 3. 起始回归（改动前，真实 PG / 隔离环境；串行 pytest 锁）

```bash
# 单元（7 个起始套件）
python3 /tmp/qa_pytest_lock.py backend/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_model_router.py app/tests/unit/test_embedding_service.py \
  app/tests/unit/test_llm_retry_policy.py app/tests/unit/test_v13_d04_concurrency_quota.py \
  app/tests/unit/test_v13_d04_retry_budget.py app/tests/unit/test_v13_d04_route_authorization.py \
  app/tests/unit/test_v13_d04_usage_reconcile.py
# 107 passed in 68.97s（exit 0）

# 集成（2 个起始套件）
python3 /tmp/qa_pytest_lock.py backend/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v13_d04_route_policy.py \
  app/tests/integration/test_v13_d04_usage_reconcile.py
# 11 passed in 18.06s（exit 0）
```

## 4. 既有基线事实 / 风险（不改写）

- 前端新建页原 `EMPTY_FORM`: `weight: 1`、`costThreshold: 1`、`maxInputTokens: 4096`；后端 `LlmConfigCreate` / DB 默认 `weight=10`、`cost_threshold=0.05`、`max_input_tokens=8000`（用户实测口径：前端的成本阈值是后端 20 倍）。**本包已修正**。
- 会话亲和按 `session_token_usage` 行数计轮：`SESSION_AFFINITY_TURNS=3`；一轮 chat 产生 ≥3 行 ⇒ 一轮后失效（V10/V38，**待业务批准，本包未改路由**）。
- 历史漏计（V7）：旧七条与 `Harness/wiki/model-embedding-governance.md` §10 去重见 `dedup-gaps.md`。
- 供应商账单不可得：未连接供应商控制台，不发起付费调用；按 `unknown` 记录（不写 0）。

## 5. 样本与脱敏

- 本包全部测试数据来自本地测试夹具（`ext-model` / `ZJTH` / `PRECEIPT` 等），无生产业务正文、无明文密钥；
  账本/报告中的模型名、tokens、cost 为本地 fake provider 数值（非供应商真实账单）。
- 角色：集成测试用 `X-User-Id: test-admin` / `X-User-Roles: admin` 或 fixture 用户；无个人信息。
- 样本指纹：代码基线 `5f6e6e99`；测试夹具确定性（每测试 TRUNCATE）。
