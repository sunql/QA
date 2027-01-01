# Q4-D05 · baseline ｜ L2 建模、规则与发布实测

**任务**：Q4-D05（W4 ｜ D线 ｜ 授权实测 ｜ 来源 D03 / L2.01–05）
**日期**：2027-01-01 ｜ **分支**：`feat/q4-d05-l2-modeling-rule-publish`（worktree `.worktrees/q4-d05`）
**基点 / 候选 SHA**：`e09012c14048a9bbfe25d94cfcead0b177c1243f`（= main；`git rev-parse HEAD`）
**上游依据**：Q4-D03（`Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/`）、Q4-rule01（`Harness/changes/2027-01-01-q4-rule01-first-approval/`）、R18 原台账（`Harness/changes/2026-12-27-v152-r18/`）、R15 交接件（`Harness/changes/2026-12-27-v152-r15/`）、R13 规则链路（`Harness/changes/2026-12-27-v152-r13/`）
**下游**：Q4-A05（L2.06）、Q4-D06（L1）、Q4-D08（汇总）

## 1　环境基线

| 项 | 值 |
|---|---|
| 共享库（只读、零写入） | `localhost:5433 / qa_metadata`（alembic 0235，193 表） |
| 本包隔离库 | `localhost:5434 / qa_metadata_test_q4d05`（alembic 0235） |
| 隔离库数据来源 | `pg_dump -h localhost -p 5433 -U qa_user -d qa_metadata --no-owner --no-privileges -Fc`（只读）→ `/tmp/q4d05/qa_metadata_5433_clone_20270101.dump`（19MB）→ `DROP SCHEMA public CASCADE; CREATE SCHEMA public;` → `pg_restore`（得到 193 表 / 23 users / 16 candidates / 1 run / 75 docs / 10 business_object / 9 semantic_release / 7 ai_application） |
| 后端运行方式 | 从 `backend/` 以 `.venv/bin/python` 直接调用 `app.tests._testapp.buildTestApp(dbModule.getSessionFactory())`（httpx ASGITransport）；`backend/.env` 的 `DATABASE_URL` 指向 5434 `qa_metadata_test_q4d05`（脚本断言库名后缀，否则拒绝运行） |
| 开关 | `ENABLE_ONTOLOGY_MODELING/ENABLE_KNOWLEDGE_DRAFT/ENABLE_SEMANTIC_RELEASE/ENABLE_AI_APPLICATIONS/ENABLE_AI_APP_DESIGNER=true`；`AUTH_MODE=stub`；`RATE_LIMIT_ENABLED=false`；`KPI_SYNC_ENABLED/WIKI_VECTOR_SYNC_ENABLED/KNOWLEDGE_VECTOR_SYNC_ENABLED/DOCS_EMBEDDING_ENABLED=false`；`MILVUS_DB_NAME=qa_metadata_test_q4d05` |
| 身份（依赖层 stub 头注入，role 以 DB 为准） | `admin`(id=1, admin)、`sunql`(435, admin, 审批人)、`platuser`(994, admin, 发布人)、`smoke4a_admin`(907, admin)、`demo_procurement`(36, user, 普通用户)、`l2_reader`(1001, user, `restricted_access=true` ⇒ clearance [L0/L1/L2]) |
| 隔离库身份预处理（仅 5434） | `UPDATE users SET must_change_password=false WHERE username='platuser'`（该账号在克隆中为 true，会触发 `mustChangePasswordGuard` 403；隔离测试身份准备） |
| 模型端点（真实调用） | `llm_config#1 deepseek-chat`（`https://api.deepseek.com/v1`，active，密文用修复前后一致的 `SECRET_KEY` 解密成功）；另 `#3/#12 Qwen*` endpoint `http://host.docker.internal:8888/v1`（宿主机不可解析）；`#9 MiniMax-M3`（`https://api.minimax.cn/v1`，120s 超时） |
| 共享依赖（未写） | Neo4j `localhost:7688`、Milvus `localhost:19530`、MinIO `localhost:9000` 端口可达；本包**未重放 GRAPH/VECTOR 投影**（遵守隔离红线） |
| 前端单测 | `frontend` `npx vitest run src/tests/ontologyModelingRule.test.tsx` → 13 passed，exit 0（`logs/vitest_ontologyModelingRule.log`） |

## 2　起点事实（克隆后、实测前只读读数）

- `business_rule_set`：#1 `PROCUREMENT_LINE_JUDGEMENT` v1 PUBLISHED（created_by=admin / approved_by=sunql / published_by=platuser / effective 2027-01-01..2028-01-01 / digest `d51192c9…`）—— 与 5433 一致；
- `modeling_run`：#1 SUCCEEDED（prompt `ont08-modeling-v2`，model deepseek-chat，20 表，admin）；`modeling_candidate` 16 条全 PROPOSED（#16 RULE，definition 为自然语言字符串）；
- `semantic_release` 9 行（全局 ACTIVE #1 `v-p2-d12`，域 ACTIVE #2 ASSET / #21 PROCUREMENT；#23 VALIDATED v2 全局）；
- `ontology_class` 249（live 234 / tombstone 15）、`ontology_relation` 10、`knowledge_draft_change` 0、`ai_application` 7（active_version_id 全 NULL）、`ai_application_dataset_row` 0、`document_catalog` 75（L2=15 含 DOC-EVAL-002 PDF catalog 288 / DOC-EVAL-047 XLSX catalog 375）、`evidence` 6519（SQL_QUERY 6457 / WIKI_PAGE 59 / METRIC_RESULT 3）；
- 5433 前后核对（`evidence/rule_rollback_and_lock.json`）：`sharedUnchanged=true`（rule 1 / modeling_run 1 / candidate 16 全 PROPOSED / draft 0 / semrel 9 / class 249 / relation 10 / apps 7 / datasets 0）。

## 3　本包改动边界

- 仅新增目录 `Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/`（六件套 + tools/ + evidence/ + logs/ + deliverables/）；
- **未改产品代码 / 测试 / CI / 迁移 / i18n**；**未写 5433**；**未 push / 未开 PR / 未合并**；
- 隔离库 5434 写入（演练产物）：克隆后用户/组织/指标/知识快照/数据集种子、草稿、规则、语义发布、`platuser.must_change_password=false`。
