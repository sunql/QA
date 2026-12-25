# OPS-01 基线（baseline）

- **包**：OPS-01 · AI 运营、评测与反馈（V1.5.1 · D 线 · 第 3 批 · 18 包最后一个）
- **分支**：`feat/v15-ops01`（worktree `.worktrees/v153-e`）
- **基线提交**：`05bd638d`（`origin/main`，APP-01 低代码应用设计器 #300）
- **本包提交**：`01fff81d`（运营指标内核）→ `327e26b0`（反馈闭环 + 端点）→ 前端与归档提交
- **迁移 head（基线）**：`0229`（OPS-02 服务健康）—— ⚠️ 任务书写的是 0231，
  但 **ONT-08（0230）与 GOV-01（0231）尚未合入主线**，本分支实测 head = `0229`
  ⇒ 本包迁移取号 **0232**（避免撞号），见 `design.md` §迁移编排。

## 1. 环境

| 项 | 值 |
|---|---|
| 后端 venv | `backend/.venv/bin/python`（`uv sync --frozen --extra dev`） |
| 测试库 | `postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_v153e` |
| ⚠️ 端口 | **5433**（不是任务书写的 5434 —— 本机 5434 无监听，见 `verification.md` §未执行项） |
| Neo4j | `bolt://localhost:7688`（容器 `qa-neo4j-test`） |
| Milvus | `http://127.0.0.1:19530`（容器 `qa-milvus`） |
| alembic | 读 `.env` 的 `DATABASE_URL`（**不认** `TEST_DATABASE_URL`）⇒ 跑迁移须显式 `export DATABASE_URL=` |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly …` |
| 前端 | `npm ci` → `npx tsc -b` / `npm run build` / `npm test`（vitest） |

## 2. 已合并前置（本包依赖）

| 前置 | PR | 本包消费的东西 |
|---|---|---|
| INT-03 | #287 | 四模式执行器与题库/评分器（**A 线持有评分逻辑，本包不改**） |
| CHAT-01 | #298 | `answer_feedback`（反馈入口关联 `executionId`）、`answer_samples` |
| OPS-02 | #299 | `backend/app/services/ops_health/`（服务健康/运行状态） |
| INT-05 | #294 | 开放 REST/MCP 调用与拒绝语义 |

## 3. 起点盘点（复用清单）

| 既有能力 | 位置 | 本包处置 |
|---|---|---|
| 检索评测页 | `frontend/src/pages/RetrievalEvalPage.tsx` | **复用并扩展**（追加反馈闭环面板） |
| 用量页 | `frontend/src/pages/UsagePage.tsx` | **复用并扩展**（追加按模型分组的运营指标） |
| 运行看板页 | `frontend/src/pages/OpsDashboardPage.tsx` | **复用并扩展**（追加运营指标面板） |
| Token 计量 | `backend/app/services/token_usage_service.py` | **复用**（不改写；本包只读聚合） |
| P1-09 评分器 | `backend/scripts/eval/p1_09_review.py` | **复用、不改**（A 线持有；本包只提供运营视图与正式分母口径） |
| 反馈表 | `backend/app/domain/answer_feedback_models.py`（迁移 0227） | **复用**（只读导入，不改结构） |
| 应用运行表 | `ai_application_run`（应用/版本/运行状态/错误码） | **复用**（应用与版本维度的事实来源） |
| 会话与执行号 | `session_message.execution_id` / `session_token_usage.execution_id` | **复用**（去重键） |
| 服务健康 | `backend/app/services/ops_health/` | **复用**（不重复造探针） |

## 4. 起点失败 / 已通过节点

- 起点**无** OPS-01 相关代码 ⇒ 无「起点红」可登记；
- 起点既有全绿基线：单元 `test_v14_a04_recompute.py` / `test_v14_d04_usage_gap.py`
  与集成 `test_v14_d04_model_defaults.py` 作为**相邻能力回归**（见 `verification.md`）。

## 5. CI 基线影响（本包**未改** `baseline.csv`）

新增测试文件（**须由 INT-08 重算分片与基线**）：

| 文件 | 类型 |
|---|---|
| `backend/app/tests/unit/test_v15_ops_01_metrics.py` | unit（新增） |
| `backend/app/tests/integration/test_v15_ops_01_ai_ops.py` | integration（新增） |
| `frontend/src/api/__tests__/opsMetrics.test.ts` | 前端单测（不进后端基线） |
| `frontend/src/pages/__tests__/v15_ops_01.test.tsx` | 前端组件级 |

⇒ CI 会以 `CI_SURFACE_CHANGED`（exit 6）报「表面变化」，属预期；**本包不自调分片**。
