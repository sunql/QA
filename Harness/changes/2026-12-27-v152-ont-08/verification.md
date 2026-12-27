# V1.5.2 C4 · ONT-08 验收证据

> 环境：worktree `.worktrees/v152-c4` / 分支 `feat/v152-c4` /
> 基线 HEAD `a625768c`（已含第 1 批 C1 迁移 0233 + #308）；代码提交 `b16f5c2d`（本归档随 docs 提交）。
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c4`
> （**专用隔离库**；**不碰 5433 `qa_metadata`**）；真实模型基线用独立库 `qa_metadata_test_v152_c4_baseline`；
> `TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v152_c4` / `MILVUS_URI=http://localhost:19530`；
> `WIKI_VECTOR_SYNC_ENABLED=0`；pytest 经 `python3 /tmp/qa_pytest_lock.py` 串行。
> 角色：管理员 `X-User-Id: ont08-admin`（种子用户 ⇒ admin 角色 + `dbUserId`）；普通用户 `ont08-reader`；
> 表授权测试用户 `ont08-grant-reader`。
> 开关：`ENABLE_ONTOLOGY_MODELING=true`、`ENABLE_KNOWLEDGE_DRAFT=true`（测试内 monkeypatch；**默认关**）。
> **未连接业务源 / 生产库；未 push / 未开 PR / 未合并 / 未部署。**

## 0. 口径与依赖登记（APP-02 增补版总控）

> 本包职责口径以 `docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md`
> （2026-12-27，§1 C4 行 / §2.1 / §3）为准：**先复验 #308 发起入口、先做审阅与驳回；
> 已发布类关系先测；规则候选等 B2 协议；同批新类关系等 C3 的 R4；时点等 C2 的 R3；
> 模型端点不可用时只签契约结果；C4 只写候选适配（共享服务未改，按 C2→C3→C4 复核合入）。**

| 依赖 / 边界 | 本包已做部分（可独立验证） | 待联输入 / 复跑条件 | 责任方 |
|---|---|---|---|
| #308 发起入口（已合并 `f6556af3`） | 已复验：管理员 `POST /runs` → 201 可追踪；普通用户前端「AI 建模需要管理员权限」+ 按钮禁用、后端 403；RULE 提前禁用、RELATION 本轮放开；备注不串行；术语映射延后。证据：`ontologyModeling.test.tsx`、`ontologyModelingLabels.test.tsx`、`test_v152_ont08_modeling.py::test_non_admin_cannot_start_list_or_void` | 真实浏览器走查待验 | C4 / 浏览器环境 |
| 审阅与驳回先行 | 接受 / 修改 / 合并 / 驳回 / 事件流水 / 重复提取冻结 / 批量作废均真实 PG 用例；驳回后重提取 + 采纳另一条见 C09 | 浏览器走查待验 | C4 |
| 已发布类关系（C1 契约 `v152-int02/1.0`） | **已测**：`SEMANTIC_RELATION/CREATE` 草稿 + 回读 DRAFT；生效表不变；`UNKNOWN_CLASS` 422 拒绝样例 | — | C1 / C4 |
| B2 规则审阅协议 | 独立验证完成：RULE 候选 409 `ONT08_EDIT_NOT_DRAFTABLE`（`pendingPackage=RULE-01`），不写草稿、不发布 | B2 协议合入后复跑 `test_rule_candidate_*`，接审阅单号 | B2 |
| C3 的 R4 同批新类关系 | 已登记限制：同批新建类未生效不能作语义关系端点（422 `UNKNOWN_CLASS`）；已发布类关系已测 | C3 交「同批端点解析样本」后复跑关系候选（同批类 + 关系） | C3 |
| C2 的 R3 业务时点 | 未自定时点口径；建模范围文档过滤沿用既有 `status`/`ai_context_enabled`/密级；无 `validityAt` | R3 稳定后按其口径复跑文档候选过期用例 | C2 |
| 模型端点 | 本地 oMLX `127.0.0.1:8888` 可用 ⇒ **已跑真实基线**（见 §3）；不可用时只签契约结果 | 若端点不可用，仅引用契约/替身测试，数字写待验 | C4 / 模型管理员 |
| 共享服务边界 | **未改** `draft_change_service.py` / `draft_manifest.py` / `draft_semantic_relation.py`；只改建模候选适配（`services/ontology_modeling/*`、`api/v1/ontology_modeling.py`、建模前端/测试） | 按 C2→C3→C4 复核合入 | C4 |

## 0.2 基线（改动前）

- HEAD `a625768c`；`alembic` head `0233`（`DATABASE_URL=<baseline DB> alembic upgrade head` 成功，`alembic_version=0233`）。
- #308 已在基线（`f6556af3`）；C1 契约 `Harness/changes/2026-12-27-v152-int-02/draft-contract.json` 已在基线（`a7791984`）。
- B2（RULE-01 V1.5.2 审阅契约）**不在基线**（`git log` 无对应归档/提交）。

## 1. 后端测试（命令 / 退出码 / 通过数）

### 1.1 新增 V1.5.2 增量集成用例（C01–C09）

```bash
cd backend && APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c4' \
  MILVUS_TEST_DB_NAME=qa_v152_c4 MILVUS_URI=http://localhost:19530 WIKI_VECTOR_SYNC_ENABLED=0 \
  python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
    app/tests/integration/test_v152_ont08_modeling.py \
    app/tests/integration/test_v152_ont08_recovery.py
```

- 初跑（拆文件前 15 例合集）：**退出码 0，15 passed（22.63s）**。
- 拆文件（每文件 < 800 行）+ ruff 修 import 序 + 提示 v3 后最终复跑：见 §1.3（**最终 50 passed**，含本组 15 例）。

### 1.2 既有回归 + 守卫（184 例）

```bash
cd backend && APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c4' \
  MILVUS_TEST_DB_NAME=qa_v152_c4 MILVUS_URI=http://localhost:19530 WIKI_VECTOR_SYNC_ENABLED=0 \
  python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
    app/tests/unit/test_v15_ont08_modeling.py \
    app/tests/integration/test_v15_ont08_modeling.py \
    app/tests/integration/test_governance_write_route_auth.py \
    app/tests/unit/test_feature_flags_two_state.py \
    app/tests/unit/test_orm_check_constraints.py
```

- **退出码 0，184 passed（675.23s）**；含新增写路由 `POST /api/v1/ontology-modeling/candidates/void` 的 admin 门禁登记与两态表。
- ⚠️ 该次运行启动于提示 v3 修改前（进程内为 v2）；v3 提示断言由 §1.3 最终跑覆盖。

### 1.3 最终复跑（提示 v3 + 拆文件后，50 例）

```bash
cd backend && APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c4' \
  MILVUS_TEST_DB_NAME=qa_v152_c4 MILVUS_URI=http://localhost:19530 WIKI_VECTOR_SYNC_ENABLED=0 \
  python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
    app/tests/unit/test_v15_ont08_modeling.py \
    app/tests/integration/test_v15_ont08_modeling.py \
    app/tests/integration/test_v152_ont08_modeling.py \
    app/tests/integration/test_v152_ont08_recovery.py
```

- 结果：**退出码 0，50 passed（56.42s）**（18 unit + 17 既有集成 + 12 新增建模 + 3 新增恢复）。

提示 v3 静态冒烟（非 pytest，额外佐证）：
`PROMPT_VERSION=ont08-modeling-v3`；`SEMANTIC_RELATION_TYPES` 6 个值全部出现在 system 提示中（`CONTAINS/GENERATED/GENERATES/INSPECTED_BY/RELATED_TO/SUPPLIES`）。

### 1.4 测试覆盖的行为（C01–C09 对应节点）

| 编号 | 测试节点 | 断言要点 |
|---|---|---|
| C01 | `test_v152_ont08_modeling.py::test_scope_excludes_expired_and_restricted_documents` / `::test_run_with_mixed_restricted_documents_sends_only_authorized_ids` | 过期 / 归档 / 关 AI / L2 / L3 文档不进 scope、不进 prompt（连 id 都不出现）；HTTP 运行 `documentIds` 仅含有权文档 |
| C02 | 复用 `unit/test_v15_ont08_modeling.py::test_candidate_without_source_is_invalid` / `::test_candidate_with_out_of_range_field_is_invalid` / `::test_candidate_with_script_payload_is_invalid`、`integration/test_v15_ont08_modeling.py::test_candidate_without_source_cannot_be_accepted` / `::test_script_payload_candidate_is_invalid_and_never_executed`；新增 `test_v152_ont08_modeling.py::test_unparseable_reply_records_metering_and_retry_recovers` | 标 INVALID、不执行、不采纳；回复不可解析仍记 token/cost |
| C03 | 复用 `test_v15_ont08_modeling.py::test_rerun_same_scope_does_not_duplicate_candidates` / `::test_reject_keeps_history_and_reextract_does_not_revive`；新增 `test_v152_ont08_modeling.py::test_rerun_same_table_and_document_does_not_duplicate_candidates` | 同表同文档重跑一条候选、revisionCount=2；驳回后重跑不复活、事件 REJECTED + REEXTRACTED |
| C04 | `test_v15_ont08_modeling.py::test_accept_creates_draft_and_leaves_effective_ontology_unchanged`、`::test_relation_candidate_creates_semantic_relation_draft`、`::test_rule_candidate_is_not_draftable`；`test_v152_ont08_modeling.py::test_relation_candidate_accepts_with_c1_contract_and_draft_readback`、`::test_relation_candidate_without_live_endpoint_is_rejected`、`::test_rule_candidate_remains_blocked_pending_b2_review_contract` | 对象/关系只入草稿（`SEMANTIC_RELATION/CREATE`），`GET /knowledge-drafts/{key}` 回读；生效类/关系/发布版本不变；端点类不存在 422 `UNKNOWN_CLASS`；RULE 409 等 B2 |
| C05 | `test_v152_ont08_modeling.py::test_revoked_document_candidate_becomes_invisible_through_api`、`::test_table_revocation_hides_candidate_for_non_admin_actor`、`::test_model_timeout_records_failed_run_and_retry_does_not_duplicate` | 文档过期后列表空、详情/流水/处置 404；撤表 grant 后非 admin 身份不可见；超时落 FAILED 运行、重试候选仅 1 条 |
| C06 | 复用 `test_v15_ont08_modeling.py::test_baseline_reports_reproducible_numbers` / `::test_baseline_is_null_adoption_rate_when_nothing_decided`、`unit/test_v15_ont08_modeling.py::test_evaluation_*`；真实模型基线 §3 + `candidate-score.csv` | 推荐/正确/遗漏/误判/已决/采纳/采纳率/耗时逐类可复算；未处置 ⇒ adoptionRate=null |
| C07 | 复用 `test_v15_ont08_modeling.py::test_non_admin_can_neither_read_nor_decide_candidates`；新增 `test_v152_ont08_modeling.py::test_non_admin_cannot_start_list_or_void`、`::test_missing_model_config_is_rejected_and_creates_no_run`；前端 `ontologyModeling.test.tsx` 403 显式提示 | 403 / 400 明确拒绝；无运行落库；不把未知当成功 |
| C08 | `test_v152_ont08_recovery.py::test_stop_generation_keeps_manual_decisions_and_restores`、`::test_batch_void_skips_decided_and_stays_void_on_reextract` | 关开关整组 404；开回人工决定仍在、重跑不复活；按批作废仅 PROPOSED/INVALID，已决跳过；C1 草稿 revoke 为 REVOKED 且审计保留；无新增类/发布 |
| C09 | `test_v152_ont08_recovery.py::test_reject_then_reextract_then_accept_another_only_drafts` | 驳回历史 REJECTED + REEXTRACTED；采纳另一条仅 1 条 CLASS/CREATE 草稿；SemanticRelease=0、OntologyClass 计数不变 |

## 2. 前端测试（命令 / 退出码 / 通过数）

```bash
cd frontend
npx tsc -b                                          # 退出码 0
npx vitest run src/tests/ontologyModeling.test.tsx \
  src/tests/ontologyModelingActions.test.tsx \
  src/tests/ontologyModelingLabels.test.tsx         # 退出码 0，3 文件 / 60 用例
npx vitest run --coverage > /tmp/v152_c4_vitest_coverage2.log 2>&1; echo $?
  # 退出码 0；Test Files 350 passed (350)；Tests 3456 passed (3456)
  # All files: Stmts 88.05% | Branch 82.62% | Funcs 81.88% (≥80%) | Lines 88.05%
  # 摘要无 Errors 行
npm run build                                       # 退出码 0（tsc -b + vite build；仅既有 chunk>500kB 提示）
```

新增前端用例：`ontologyModeling.test.tsx`「草稿回读：GET /knowledge-drafts/{draftKey}」（直接 import 真实现 + 只 mock 底层 httpClient）、「已接受的候选可回读生成的草稿（只读，不改生效本体）」、「「发起建模」可指定文档 ⇒ POST /runs 带 documentIds」、「RULE 候选不给「接受」「修改」；RELATION 可落草稿」；`ontologyModelingLabels.test.tsx` 发起弹窗文档归属标注。
**无新增 `api/*.ts` 导出以外的 API 文件/函数**：仅向既有 `api/ontologyModeling.ts` 新增 `getKnowledgeDraft`（已按规则补直连真实现测试）。无新增硬编码分页列表。

## 3. 真实模型对照基线（C06，T04）

- 工具：`Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py`（固定采购三表 + 两份制度标识；只发标识不进正文）。
- 端点：本地获准模型 `http://127.0.0.1:8888/v1`，`Qwen4-35B-A3B-4bit`；隔离库 `qa_metadata_test_v152_c4_baseline`（0233）。
- **执行前（prompt v2 首跑，暴露缺陷）**：run 成功、17 候选 + 4 INVALID、耗时 211214ms；RELATION 候选 `relationType=ONE_TO_MANY` 不在 C1 白名单 ⇒ 采纳必然 422 `INVALID_RELATION_TYPE` ⇒ 据此补提示 v3（由 C1 `SEMANTIC_RELATION_TYPES` 同源渲染）。
- **执行后（prompt v3，代码 `b16f5c2d`）**：
  - `runId=1`、`scopeKey=e801523b4fe3990f5198ba06ce6a08db31a15894e1e4032f53d5689c7fdcd5a0`、`status=SUCCEEDED`
  - 25 候选、**0 INVALID**；promptTokens=1445 / completionTokens=8179 / elapsedMs=238464
  - 关系类型：`CONTAINS` / `SUPPLIES` / `RELATED_TO`（均在 C1 白名单）
  - 逐类（`candidate-score.csv`）：OBJECT 3/3/0/0；PROPERTY 13 推荐 5 正确 1 遗漏 8 误判；TERM 2/0/2/2；RELATION 3/0/0/3；RULE 2/0/0/2；METRIC_LINK 2/0/0/2；TOTAL 25 推荐 / 8 正确 / 3 遗漏 / 17 误判；decided=0、adopted=0、adoptionRate=null（未人工处置）。
  - 口径声明：真值 `proc-truth-v1`（采购三表）；**首轮基线，非正式准确率**；命名未归一会同时计漏检+误判；未做人工批准。
- 复跑：`cd backend && DATABASE_URL=<隔离库> SECRET_KEY=<Fernet> MODEL_API_BASE=http://127.0.0.1:8888/v1 MODEL_API_KEY=<key> MODEL_NAME=Qwen4-35B-A3B-4bit python ../Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py`，再用 `tools/baseline_to_score.py` 转 CSV、`tools/build_modeling_trace.py` 生成 trace。

## 4. 迁移 / 契约

- **无迁移改动**（head 仍 `0233`）；验收库与基线库均 `alembic upgrade head` ⇒ `0233`。
- C1 契约消费：`sim = SEMANTIC_RELATION / CREATE`；拒绝样例 422 `UNKNOWN_CLASS`；草稿回读 `GET /api/v1/knowledge-drafts/{draftKey}` 200 DRAFT。
- 交接件：`modeling-trace.json`（协议 `v152-ont08-modeling-trace/1.0`）、`candidate-score.csv`。

## 5. 失败 / 重试 / 待验（不代签）

| # | 项 | 状态 | 说明 / 复跑条件 |
|---|---|---|---|
| 1 | ONT-08.C04 的「规则转审阅」 | **待联 B2** | B2 RULE-01 审阅契约未合入基线 `a625768c`；当前 RULE 候选 409 `ONT08_EDIT_NOT_DRAFTABLE`（`pendingPackage=RULE-01`），不静默降级；B2 合并后复跑 `test_rule_candidate_*` 并更新为审阅单映射 |
| 2 | 同批新类关系 | **待联 C3 R4** | 同批新建类未生效不能作语义关系端点（422 `UNKNOWN_CLASS`）；**已发布类关系已测**（CONTAINS 等进 `SEMANTIC_RELATION/CREATE` 草稿）；C3 交同批端点解析样本后复跑 |
| 3 | 业务时点（validityAt） | **待联 C2 R3** | 本包不自定时点口径；建模文档过滤沿用既有 `status`/`ai_context_enabled`/密级；R3 稳定后复跑 |
| 4 | 真实浏览器走查（窄屏 / 键盘 / 截图 / 离开重进） | **待验** | 本地无隔离前后端部署与浏览器会话（共享 `qa-frontend` 不用于本任务）；已交组件测试 60 例 + 全量 3456 例 + `tsc`/`build` 证据；在有隔离部署的环境按 T05 复跑 |
| 5 | 表级撤权 HTTP 面 | **已验证服务层（限制说明）** | 建模端点 admin-only，admin 表授权旁路 ⇒ HTTP 层无法触发「表撤权隐藏」；已在真实 PG 上以非 admin actor 走 `filterVisibleCandidates` 验证；文档级撤权已走 HTTP 404 |
| 6 | 跨候选依赖（一候选一草稿） | **已知限制** | RELATION 端点类须已生效（422 `UNKNOWN_CLASS`）；DESCRIPTION 目标须已生效（409）；先发布类再处置关系/说明（C1 契约 `sameBatchNewClass`） |
| 7 | 批量作废前端 UI | **未加（API 可用）** | `POST /candidates/void` 已提供；本轮未加前端批量选择按钮（回退操作走 admin API） |
| 8 | 正式准确率 / 人工采纳率 | **待业务** | `candidate-score.csv` 为首轮真实模型基线；需人工逐条处置后才产生非空采纳率与正式评分；真值版本 `proc-truth-v1` |
| 9 | 模型端点不可用场景 | **条件分支** | 本轮本地 oMLX 可用 ⇒ 已跑真实基线；若部署环境端点不可用，按增补版总控**只签契约结果**（改签契约 + 替身证据，数字写待验） |
| 10 | 共享服务未改确认 | — | `git diff a625768c..b16f5c2d --stat` 无 `draft_change_service.py` / `draft_manifest.py` / `draft_semantic_relation.py`；只改建模候选适配，按 C2→C3→C4 复核合入 |

## 6. CI 基线声明（交 B5，未改 `baseline.csv`、未调分片）

- 新增 integration 测试文件（会被 `find app/tests/integration -name 'test_*.py' | sort` 计入分片）：
  - `backend/app/tests/integration/test_v152_ont08_modeling.py`（12 例）
  - `backend/app/tests/integration/test_v152_ont08_recovery.py`（3 例）
- 新增非测试 helper（不被 pytest 收集）：`backend/app/tests/integration/_v152_ont08_support.py`
- 既有文件节点变化：`test_v15_ont08_modeling.py` 1 个节点改名（`test_relation_candidate_is_not_draftable` → `test_relation_candidate_creates_semantic_relation_draft`，数量不变）；`test_governance_write_route_auth.py` 新增 1 个写路由登记（参数化 +1）；`unit/test_v15_ont08_modeling.py` 新增 1 例（18 例）。
- ⇒ **integration 分片与节点清单需由 B5 统一重算**；本包未改 `baseline.csv`、未降低覆盖率阈值。
