# Q4-D06 · baseline ｜ L1 采购与生产双应用三端联验

**任务**：Q4-D06（W4 ｜ D线 ｜ 授权实测 ｜ 来源 D04、G4）
**日期**：2027-01-01 ｜ **分支**：`feat/q4-d06-l1-cross-channel`（worktree `.worktrees/q4-d06`）
**基点 / 候选 SHA**：`c04a78ac10166447a735c2bdbfe3f6e7ae31736a`（= main；`git rev-parse HEAD`）
**上游依据**：
- Q4-D05（`Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/`，`deliverables/handoff-a05-d06-d08.md`）；
- 正式已发布规则：5433 `business_rule_set` id=1 `PROCUREMENT_LINE_JUDGEMENT` v1 PUBLISHED
  `digest=d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef`，
  `effective 2027-01-01..2028-01-01`，`created_by=admin / approved_by=sunql / published_by=platuser`；
- Q4-A05（`Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/`）——本包只引用，不重复判定；
- R18 原台账（`Harness/changes/2026-12-27-v152-r18/L1.csv`，23 行）；
- D05 实测方法复用：`app.tests._testapp.buildTestApp` ASGI 完整 API 链路、真实 PG 身份、Bearer/Stub 鉴权。
**下游**：Q4-D07（L3 反馈/复测）、Q4-D08（汇总）

## 1　环境基线

| 项 | 值 |
|---|---|
| 共享库（**只读、零写入**） | `localhost:5433 / qa_metadata`（alembic 0235） |
| 本包隔离库 | `localhost:5434 / qa_metadata_test_q4d06`（alembic 0235） |
| 隔离库数据来源 | `pg_dump -h localhost -p 5433 -U qa_user -d qa_metadata --no-owner --no-privileges -Fc`（只读）→ `/tmp/q4d06/qa_metadata_5433_clone.dump`（19MB）→ `DROP SCHEMA public CASCADE` → `pg_restore`（23 users / 1 rule / 249 ontology_class / 9 semantic_release / 10 business_object / 7 llm_config / 7 ai_application） |
| 后端运行方式 | 从 `backend/` 以 `.venv/bin/python` 直接调用 `app.tests._testapp.buildTestApp(dbModule.getSessionFactory())`（httpx ASGITransport）；MCP 走 `app.main.app` + fastmcp 子 app lifespan；`backend/.env` 的 `DATABASE_URL` 指向 5434 `qa_metadata_test_q4d06`（脚本断言库名后缀） |
| 开关 | `ENABLE_AI_APPLICATIONS / ENABLE_AI_APP_DESIGNER / ENABLE_CHAT_ANALYSIS / ENABLE_SEMANTIC_RELEASE / ENABLE_OPEN_API_DOMAIN_PORT=true`；`AUTH_MODE=stub`、`AUTH_STUB_ENABLED=1`；`RATE_LIMIT_ENABLED=false`；`KPI_SYNC/WIKI_VECTOR_SYNC/KNOWLEDGE_VECTOR_SYNC/DOCS_EMBEDDING=false`；`MILVUS_DB_NAME=qa_metadata_test_q4d06`；`UNIFIED_SEMANTIC_QUERY_ENTRIES` 默认空（第 18 行显式切换） |
| 模型 | 进程内**确定性替身**（`ai_application_answer.createClient` 打桩，零外发、零真实模型调用）；无真实 LLM token 计量（替身固定 120/30 token，仅走计量链路） |
| 共享依赖（未写） | Neo4j:7688、Milvus:19530、MinIO:9000、Oracle/MySQL（均未连） |
| 前端契约测试 | `frontend` `vitest run src/pages/__tests__/v152_app02_entry.test.tsx src/tests/aiAppChatStore.test.tsx` → **36 passed，exit 0**（`logs/vitest_app02_entry.log`） |

## 2　隔离库世界（本包写入，仅 5434）

- **组织**：新增 `A`、`B`、`PLANT`（另有克隆存量 7 组织）；
- **角色**：新增 `D06_PROC_VIEWER`、`D06_PROD_VIEWER`；
- **真实 DB 身份**：`d06-proc-a`(A)、`d06-proc-ab`(A,B)、`d06-proc-gray`(A·灰度甲)、`d06-proc-stable`(A·稳定乙)、`d06-prod`(PLANT)、`d06-none`(无权丙)；管理员 `admin` 与 `smoke4a_admin`（均为现有 admin 角色）；测试口令随机生成只落 `/tmp/q4d06/test-users.json`（不入库/不入仓库）；
- **规则**：正式规则 `PROCUREMENT_LINE_JUDGEMENT@1` 来自克隆（与 5433 逐字一致）；隔离演练规则 `Q4D06_DRAFT_RULE@1`(DRAFT)、`Q4D06_RULE_COPY@1/v2`、`Q4D06_EXPIRED_RULE@1`（均仅 5434）；
- **双数据集**（真实表 `ai_application_dataset_row`）：`procurement_demo_v1`（D1–D7 固定样本）、`production_plan_demo_v1`（line1/line2/line-cross-period/line-zero-plan/line-other-unit）；
- **KPI / 快照 / 业务对象**：`OVERDUE_LINES@v1`、`PRODUCTION_PLAN_ATTAINMENT@v1.0`；`ont06-policy-v1`（2 条）、`prod-plan-policy-v1`（1 条）；业务对象 `PRODUCTION_PLAN`、`PUR_ORDER_DETAIL`；
- **第 9 行下钻世界的隔离替身**：隔离库内 `data_source#1` 改指本机 5434 的 `thbi` schema（`_createBusinessTables` 建的 D1–D7 替身表）+ 类 v2 绑定（`DWD_PURCHASE_ORDER_DTL`/`DWD_GOODS_RECEIPT_DTL`，含 `LINE_STATUS`/`ORG_CODE`/`UNIT`）+ `data_permission_asset_grant`（4 名采购身份，行谓词 `ORG_CODE IN (A/A,B)`）。**仅 5434，不触及共享 5433**；
- **两真实应用**（经设计器真实链路建并发布）：
  - `procurement-readonly` v1（owner=sunql，scope=null，model `deepseek-chat` #1，绑定 `PROCUREMENT_LINE_JUDGEMENT@1`，工具 `pending_delivery_query`，数据集 `procurement_demo_v1`，asOfDate `2026-12-14`，`manifestDigest=d0887c73…`）；
  - `production-plan-attainment` v1（owner=admin，scope=PLANT，模板 `prod-plan-policy-v1`，无规则分支，指标 `PRODUCTION_PLAN_ATTAINMENT@v1.0`，`manifestDigest=3f5f2386…`）。

## 3　起点事实（克隆后、实测前）

- 5433 基线：users 23 / ai_application 7 / ai_application_version 1 / ai_application_session 0 / ai_application_run 0 / ai_application_dataset_row 0 / business_rule_set 1 / ontology_class 249 / semantic_release 9 / business_object 10 / llm_config 7；
- 克隆态「待到货」探针（= 共享 5433 事实）：`GET /api/v1/procurement/pending-delivery/lines` → **422 `BINDING_MISSING_STATUS`**（订单行绑定无行状态属性；源表无状态列）——`evidence/pending_delivery_422.json`。

## 4　本包改动边界

- 仅新增目录 `Harness/changes/2027-01-01-q4-d06-l1-cross-channel/`（六件套 + tools/ + evidence/ + logs/ + deliverables/ + artifacts/）；
- **未改产品代码 / 测试 / 迁移 / i18n**；**未写共享 5433**（前后关键表读数一致）；**未 push / 未开 PR / 未合并**；
- 隔离库 5434 写入：测试身份/组织/角色/KPI/快照/数据集/对象/绑定/授权、两应用与演练版本/规则、运行/会话/审计行。
