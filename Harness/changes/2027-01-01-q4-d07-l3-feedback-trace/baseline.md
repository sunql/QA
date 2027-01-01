# Q4-D07 · baseline ｜ L3 反馈、复测与问题双向追踪

**任务**：Q4-D07（第四批 V1.3 ｜ D 线 ｜ W5 ｜ 授权实测 ｜ 来源 D05、L3）
**日期**：2027-01-01 ｜ **分支**：`feat/q4-d07-l3-feedback-trace`（worktree `.worktrees/q4-d07`）
**基点 / 候选 SHA**：`e3047a5773802cda529e23bf1436a03d514b0cdf`（= main；`git rev-parse HEAD`）
**上游依据**（均在 main）：
- **Q4-D06**（`Harness/changes/2027-01-01-q4-d06-l1-cross-channel/`）：`deliverables/d07-l3-handoff-identifiers.json`（第 23 行脱敏标识：原题/真值/runId/executionId/行键/版本；扫描 0 命中）；6 份独立回执；
- **Q4-A05**（`Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/`）：G2 不通过（112 条：通过 2 / 失败 52 / 安全失败 58）与 `deliverables/handoff-d07-failures.md`（110 条失败样本）；
- **Q4-D05**（`Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/`）：`deliverables/handoff-a05-d06-d08.md`（实际生效规则/语义/来源版本）；
- **R17**（`Harness/changes/2026-12-27-v152-r17/l3-handoff.{md,csv}`）、**R18 原台账** `Harness/changes/2026-12-27-v152-r18/L3.csv`（14 行）；
- 规则：5433 `business_rule_set` id=1 `PROCUREMENT_LINE_JUDGEMENT` v1 `PUBLISHED`（digest `d51192c9…`，effective 2027-01-01..2028-01-01）。
**下游**：Q4-D08（汇总）

## 1　环境基线

| 项 | 值 |
|---|---|
| 共享库（**只读、零写入**） | `localhost:5433 / qa_metadata`（alembic 0235；23 users / 1 rule / 7 app / 249 ontology_class / 9 semantic_release / 75 document / 59 claim / 6 dq_rule / 8 datasource） |
| 本包隔离库 | `localhost:5434 / qa_metadata_test_q4d07`（alembic 0235；由 5433 只读 `pg_dump -Fc` 克隆后 `DROP SCHEMA public CASCADE` + `pg_restore`：193 张表，19MB dump） |
| 共享 5433 零写入证据 | `evidence/shared_5433_readonly.json`：193 张表逐表行数（before/after SHA-256 相同） |
| 后端运行方式 | 从 worktree `backend/` 以 `.venv/bin/python` 调用 `app.tests._testapp.buildTestApp(dbModule.getSessionFactory())`（httpx ASGITransport 完整 API 链路）；`backend/.env` 的 `DATABASE_URL` 指向 5434 `qa_metadata_test_q4d07`（`d07_env.py` 断言库名后缀） |
| 开关（仅本进程） | `ENABLE_OPS_METRICS=true`、`ENABLE_GOV_QUALITY_SCAN=true`、`ENABLE_AI_APPLICATIONS=true`、`ENABLE_AI_APP_DESIGNER=true`、`ENABLE_CHAT_ANALYSIS=true`、`ENABLE_SEMANTIC_RELEASE=true`、`ENABLE_OPEN_API_DOMAIN_PORT=true`、`AUTH_MODE=stub`、`AUTH_STUB_ENABLED=1`、`RATE_LIMIT_ENABLED=false`、`KPI_SYNC/WIKI_VECTOR_SYNC/KNOWLEDGE_VECTOR_SYNC/DOCS_EMBEDDING=false`、`MILVUS_DB_NAME=qa_metadata_test_q4d07` |
| 身份 | 真实 DB 用户 + 真实 Bearer（`user_sessions` 落行）：`admin`/`d07-ops`（admin，授权运营/治理）、`d07-user-a`（user + D07_PROC_VIEWER，org A，普通用户）、`d07-user-b`（org B，跨部门）、`d07-user-revoked`（org A，撤权测试）、`d07-user-none`（无组织）、四类维护者 `d07-maint-data/rule/ontology/knowledge`（admin 角色，系统内授权维护写面均为 admin） |
| 应用（真实设计器链路建并发布） | `procurement-readonly@v1`（绑定 `PROCUREMENT_LINE_JUDGEMENT@1`，问「哪些订单逾期？」，真值 A 2 行 60 件）；`production-plan-attainment@v1`（用途外对照） |
| 模型 | 进程内**确定性替身**（`ai_application_answer.createClient` 打桩，零外发、零真实模型调用）；固定 120/30 token 走计量链路 |
| 共享依赖（未写） | Neo4j:7688 / Milvus:19530 / MinIO:9000 / Oracle / MySQL（均未写；`/status` 实测 neo4j/milvus 不可用为主要状态） |
| 前端契约测试 | `npx vitest run src/tests/GovernanceQualityPanel.test.tsx src/pages/__tests__/v15_ops_01.test.tsx src/tests/governanceQualityApi.test.ts` → **57 passed / exit 0**（`logs/vitest_feedback_quality.log`） |

## 2　隔离库世界（本包写入，仅 5434）

- **组织**：新增 `A`、`B`、`PLANT`（另有克隆存量 7 组织）
- **角色**：克隆存量 `admin` / `user` / 5 类签核角色 + 新增 `D07_PROC_VIEWER` / `D07_PROD_VIEWER`
- **KPI/快照/数据集/业务对象/本体**：`OVERDUE_LINES@v1`、`PRODUCTION_PLAN_ATTAINMENT@v1.0`；`ont06-policy-v1`、`prod-plan-policy-v1`；`procurement_demo_v1`（D1–D7）、`production_plan_demo_v1`；`PUR_ORDER_DETAIL`、`PRODUCTION_PLAN`（复用 D06 世界搭建脚本，改名 d07）
- **七类正反样本（本包新增）**：见 `tools/seed_categories.py` / `evidence/seed_categories.json`（DQ 重复规则与低分、责任缺失、孤立类与墓碑 join、过期/解析失败文档、向量换版未重建、指标依赖墓碑、Wiki 结论缺证据；均含正常对照）
- **反馈/质量问题台账**：全部由真实 API 机制产生（`POST /answer-feedback`、`POST /ops-feedback/ingest`、`POST /governance/quality/scan` 等），**未直接插入 `gov_quality_issue` / `ops_feedback_case`**

## 3　起点事实（克隆后、实测前）

- 5433 基线：users 23 / ai_application 7 / ai_application_run 0 / business_rule_set 1 / ontology_class 249 / semantic_release 9 / document_catalog 75 / knowledge_claim 59 / data_quality_rule 6 / data_source 8；
- 克隆态「待到货」探针：`GET /api/v1/procurement/pending-delivery/lines` → 422 `BINDING_MISSING_STATUS`（与共享 5433 事实一致；`evidence/d07_pending_delivery_422.json`）；
- `/api/v1/system/status` 真实基线：postgresql up / neo4j down / milvus down / embedding up；
- ops-health 真实 live：siteStatus abnormal；unknown 探针 `index_latency`/`backup`/`service_version`（`index_latency` 后续因产生索引样本转 normal）。

## 4　本包改动边界

- 新增目录 `Harness/changes/2027-01-01-q4-d07-l3-feedback-trace/`（六件套 + tools/ + evidence/ + logs/ + deliverables/ + artifacts/）；
- **产品最小修复（1 个缺陷，D-Q4D07-02）**：
  - `backend/app/api/v1/business_rules.py`：`versionDiff` 调用参数 `to_version` → `toVersion`（+ 文件级 B008 noqa，与其它 API 文件一致）；
  - `backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`：新增回归测试 `test_c11_version_diff_endpoint_returns_structure_diff`；
- **未改** 其它产品代码 / 迁移 / i18n / 题签 / 争议 / 真值登记；**未写共享 5433**；**未写 Oracle/MySQL/Neo4j/Milvus**；**未 push / 未开 PR / 未合并**；
- 隔离库 5434 写入：D07 身份/组织/角色/七类样本/应用与运行/反馈/案件/质量问题台账/规则演练版本/审计与事件；所有注入与演练均标注且不进入正式评分。
