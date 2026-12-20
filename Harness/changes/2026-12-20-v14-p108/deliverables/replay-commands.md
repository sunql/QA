# P1-08 空白隔离环境复跑清单

> 目标：第三方在**空白可销毁**环境按本清单复跑 P1-08 隔离验收。
> 禁止连接生产库/共享库；不得对生产部署或放行流量。

## 1. 依赖与隔离环境

- 代码：分支 `feat/v14-p1-08`（基线 `58b3d15c`），Python 依赖按 `backend/uv.lock`：
  `cd backend && uv sync --frozen --extra dev`
- 前端依赖按 `frontend/package-lock.json`：`cd frontend && npm ci --no-audit --no-fund`
- 独立 PostgreSQL（只销毁测试库，库名必须 `qa_metadata_test*` 且回环主机）：
  `TEST_DATABASE_URL="postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_<your>"`（本地 5434；**不要用 5433**）
- Neo4j：`TEST_NEO4J_URI="bolt://localhost:7688"`（不能连 7687）
- Milvus：`MILVUS_TEST_DB_NAME="qa_v14p108_<your>"`；本包查询不依赖 Milvus，可指死端口
  `MILVUS_URI="http://127.0.0.1:19531"`（已在 verification 写明）
- 迁移：`0222_ai_applications.py`（`down_revision="0221"`，唯一 head；测试夹具自动 `alembic upgrade head`）
- 串行执行：同机只允许一个 pytest 进程（本机用 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`）

## 2. 后端复跑命令

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_v14p108"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14p108"
export MILVUS_URI="http://127.0.0.1:19531"
cd backend
uv sync --frozen --extra dev

uv run python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_procurement_migration.py
```

预期：上述 4 个文件全部通过；每个 `integration/` 用例使用真实 PG（TRUNCATE 隔离）、
完整 HTTP 链路（`AsyncClient + ASGITransport`）与真实数据库对象；测试夹具见
`backend/app/tests/integration/_v14_p108_support.py`（D1–D7、生产两行、知识快照、评测报告、
旧采购配置，均落在真实表上）。

起始回归（不改既有算法）：

```bash
uv run python -m pytest -q -p no:randomly \
  app/tests/unit/test_agent_runtime_service.py \
  app/tests/unit/test_agent_orchestration_runner.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/unit/test_semantic_release_service.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_app_wiring.py
```

## 3. 前端复跑命令

```bash
cd frontend
npm ci --no-audit --no-fund
npm run test -- src/pages/__tests__/p1_08.test.tsx
npm run build
# 本地 5173 若被容器占用：可用独立端口（如 5174）起 Vite 后跑
# npx playwright test e2e/p1_08.spec.ts --config <isolated-port-config>
# CI/空白环境（5173 空闲）：npm run test:e2e -- e2e/p1_08.spec.ts
```

> 本机 5173 被 docker 容器占用（旧构建），本次 e2e 在 5174 用临时配置跑通
> （3 passed），临时配置未入库；空白环境按默认 `npm run test:e2e -- e2e/p1_08.spec.ts` 即可。

## 4. 可重放清单与生成

- 两份脱敏清单：`deliverables/procurement-readonly.manifest.json`、
  `deliverables/production-plan-attainment.manifest.json`
- 生成器（确定性，无 DB 连接）：
  `cd backend && .venv/bin/python ../Harness/changes/2026-12-20-v14-p108/tools/build_manifests.py`
- 清单校验/预览/导入（管理端需 DB 级 admin）：
  `POST /api/v1/ai-applications/procurement-migration/preview`
  `POST /api/v1/ai-applications/procurement-migration/import`（按 `manifestDigest` 幂等）

## 5. 真实阻塞（复跑不能替代）

- G1/G2 未签署；P1-09 正式批准题 = 0（G3 不计模拟结果）
- 生产/采购负责人确认（D1–D7 真值、73.33% 口径、授权边界、未覆盖项）：**待确认**
- 真实双应用环境 / 真实 LLM 问答链路 / 真实外部委托客户端（P1-10）
- 生产部署与流量放行：**未执行**
