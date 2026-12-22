# INT-04 验证（verification）

> 所有测试均在独立 worktree（`feat/v15-int04`，基线 `c3acbdc1`）与**专用可销毁 PostgreSQL**
> 上串行执行；未触碰生产、未部署、未 push。

## 1. 环境与依赖

| 项 | 值 |
|---|---|
| worktree | `.worktrees/v15-a`（分支 `feat/v15-int04`，基线 `c3acbdc1`） |
| PostgreSQL | `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:...@localhost:5434/qa_metadata_test_v151a`（真实 PG） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（本包不触图库） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v151a`；`MILVUS_URI=http://127.0.0.1:19531`（端口不可达；本包不依赖向量库） |
| 迁移 | `alembic heads` → `0225 (head)`；本包零迁移 |
| Python | 3.12.14（`backend/.venv`） |
| 串行 | 所有 pytest 经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...` |
| 真实模型（预跑） | 本地 oMLX `openai_compatible_proxy`（127.0.0.1:8888，模型 `Inkling-2-Mini-oQ4e-mtp`，key 不落盘/不打印） |

## 2. 测试命令与结果

### 2.1 任务书套件 + 本包新增（后端，真实 PG + 完整 HTTP 链路）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v151a" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v151a" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_p106_contract.py \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_procurement_migration.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v15_int_04_apps.py
```

**结果：退出码 0，45 passed in 49.52s**（0 failed / 0 skipped；含 p106 合同 13 例 + p108 既有 19 例 + 本包新增 13 例）。

### 2.2 本包新增用例单独结果

- `app/tests/unit/test_v15_int_04_contract.py`：**5 passed**（开关默认 / 源表标识符校验 /
  清单 `requireRefresh`+`metricVersion` 校验 / 证据相关度排序 / 无 appKey 分支 AST 守卫）。
- `app/tests/integration/test_v15_int_04_apps.py`：**8 passed**（C09 源刷新隔离、C02 追问 60→30、
  T03 检索+模型+Token 两态、C03 生产指标版本、C05 灰度恢复/撤权不恢复、T07 候选模型停用阻断发布、
  C01 重复导入无重复激活、C04 句柄互换双向拒绝）。

### 2.3 守卫/装配回归

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_app_wiring.py \
  test_purpose_constants.py
```

**结果：退出码 0（wrapper），37 passed / 1 failed**。唯一失败
`test_purpose_constants.py::test_no_bare_purpose_literals`：`chat_usage.py` 既有
`purpose="nl2sql"` 裸字面量（HEAD `c3acbdc1` 已存在，非本包改动；本包新增 purpose 使用
`USAGE_PURPOSE_AI_APPLICATION` 常量）。其余 37 项（特征开关两态、ORM CHECK/SSOT、路由鉴权去重、
应用装配）全部通过。

### 2.4 静态检查

- `ruff check` 本包全部新增/修改 Python 文件：`All checks passed!`
- `git diff --check`：退出码 0（无尾随空白/CRLF）。

### 2.5 真实模型预跑（隔离测试库，不计正式 G2/G4）

本地 oMLX 真实模型调用（隔离库 + 完整 HTTP 链路；脚本为临时探针，未入库）：

- 采购：`POST /api/v1/ai-applications/procurement-readonly/query` →
  HTTP 200、`answerStatus=OK`、2 行 60 件、`retrievalMethod=knowledge_snapshot_keyword`、
  `retrieved=2`、`usage={prompt:608, completion:885, total:1493, cost:0.0, costSource:"measured"}`
  （`runId=645f7fa9-ac89-4b13-ba5a-982added936c`）。
- 生产：`POST /api/v1/ai-applications/production-plan-attainment/query` →
  HTTP 200、`value=73.33`、`numerator=110`、`denominator=150`、`metricCode=PRODUCTION_PLAN_ATTAINMENT`、
  `metricVersion=v1.0`、`answerStatus=OK`、`usage={prompt:357, completion:645, total:1002, costSource:"measured"}`
  （`runId=3265146b-94a8-4dc4-9492-d97b79b83c71`）。
- 脱敏证据：`deliverables/real-model-qa-evidence.json`。

### 2.6 隔离证据采集（非 pytest 探针，真实 PG + 完整 API）

- `deliverables/source-refresh-records.json`：采购数据集 2 次刷新（`src-1` run1 / `src-2` run2，
  updated=1）、生产数据集 1 次刷新（`plan-1` run1）；含实际 `refreshedAt`、`sourceDigest`、
  `organizations`、`rowCount`。
- `deliverables/gray-hit-records.json`：灰度命中 2 条（`p108-proc` RESOLVE/QUERY 命中 v2）。
- `deliverables/recovery-reconciliation.json`：采购 v1→v2 灰度→撤灰 v1→回退 v1；撤权前后 403
  `APPLICATION_NOT_AUTHORIZED`、回退后仍 403、`grantRestored=false`；生产 before/during/after
  版本、manifestDigest、73.33/110/150、引用逐项一致（`productionInvariant=true`）。

## 3. 替身与测试真实性

- 后端 integration：**真实 PostgreSQL** + **完整 HTTP 链路**（`AsyncClient` + `ASGITransport` +
  `buildTestApp`）+ 真实表行（`ai_application*` / `ai_knowledge_snapshot` / `kpi_catalog` /
  `llm_config` / `agent_tool_config` / `semantic_release` / `audit_outbox` / `session_token_usage`）；
  无 sqlite、无 service 直调。
- 源表：隔离测试库 schema `v15_int04_src`（仅测试夹具，测试结束 `DROP SCHEMA ... CASCADE`）；
  生产源表连接/映射 **unknown**。
- 模型：T03 集成用例注入 `_FakeLlmClient` 仅替代外部模型供应商（验证传递到网关的提示词、
  计量与不可用两态）；**真实模型**另有隔离预跑（§2.5）。
- 未修改 `baseline.csv`；**新增 1 个 integration 文件 ⇒ 需重算 CI 基线**（见 summary）。

## 4. 未跑 / 跳过 / 已知问题

| 项 | 状态 | 说明 |
|---|---|---|
| 前端 `tsc -b` / `npm run build` / Vitest | **未跑** | 本包无前端改动 |
| Playwright e2e | **未跑** | 本包无前端改动；浏览器层由 CHAT-01 后续接真实响应 |
| 真实 Oracle/MES 业务源连接 | **未跑（unknown）** | 开发环境不可达；隔离源表替代验证刷新链路 |
| 生产环境部署/灰度 | **未跑** | 不触碰生产；`ENABLE_AI_APPLICATIONS` 仍默认关 |
| G1–G5 签署 | **未代签** | 业务口径（采购/生产负责人）待确认；P1-09 批准题=0 |
| `test_purpose_constants.py` 1 失败 | **既有基线** | `chat_usage.py::purpose="nl2sql"` 在 HEAD 已存在，非本包引入；未改动该文件 |
| RED 失败用例留档 | **未保留** | 本包测试与实现同批提交，未单独留存 RED 运行输出（如实登记） |

## 5. 未覆盖环境与角色

- 仅隔离测试库验证；生产/预发环境、真实受限测试身份（D/INT-05）、真实多副本缓存传播（D/OPS-02）、
  真实业务负责人确认（采购/生产）均未覆盖（**unknown**）。
- 未宣布 G4 通过；仅交付隔离证据与 D 线 handoff 样例（`deliverables/application-handoff-to-D.json`）。
