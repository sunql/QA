# CHAT-02 V1.5.2 验证记录（verification）

- **任务包**：V1.5.2 · A 线 · A3 · CHAT-02 回答下钻、收藏和报告入口（含第二批增补 R1 / R2）
- **分支 / 提交**：`feat/v152-a3`（基线 `a625768c`；本地提交，**未 push / 未开 PR / 未合并**）
- **迁移头**：`0233 (head)`（**零迁移**）
- **隔离环境**：
  - PostgreSQL：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a3`（`qa-pg-a1`，非 5433 生产库）
  - Neo4j：`bolt://localhost:7688`；Milvus：`http://127.0.0.1:19531`，`MILVUS_TEST_DB_NAME=qa_v152_a3`
  - 前端：Node v26.7.0 / npm 11.19.0（Vitest jsdom）；**无浏览器**（浏览器走查待验，见 §4）
- **开关**：
  - `ENABLE_CHAT_ANALYSIS` 默认 false（测试 fixture 内 `true`）
  - `UNIFIED_SEMANTIC_QUERY_ENTRIES`：chat 分析面 fixture 内 `workbench_drilldown,workbench_summary`；
    R1 统一查询测试内 `ai_application` / 置空对照；默认空（旧路径直查 + 降级）
  - `ENABLE_AI_APPLICATIONS` 默认 false（R1 测试 fixture 内 true）；未新增开关
- **身份**：
  - chat 分析面：`ont04-user-a`（组织 A）、`ont04-user-ab`（A+B）、`ont04-user-revoked`（无授权）
  - R1 应用面：`p108-proc`（A）、`p108-proc-ab`（A+B）、`p108-prod`（PLANT）、`p108-none`（无权）

## 0. 测试证据总表（命令 / 退出码 / 通过数）

> 后端命令一律经 `/tmp/qa_pytest_lock.py` 串行；`APP_ENV=test`；`TEST_DATABASE_URL` 显式导出；
> 同机同一时刻只跑一个 pytest（多线并行时排队）。以下均为失败修复后**最终**重跑结果。
>
> **重试记录（诚实登记）**：
> 1. A3 首次定向运行：`8 failed, 11 passed` —— ① `@router.post("/exports")` 装饰器误落在
>    `_exportSignature` 上（`createExport` 被当成 query 参数解析）⇒ 修正装饰器位置；② 运行号绑定把
>    A1 运行契约 `semanticReleaseVersion` 当成统一语义查询的钉住版本 ⇒ `state=UNAVAILABLE` ⇒ 修正为
>    只回显在 `analysisTarget.snapshot`、不钉住统一查询；③ 幂等指纹 `filters` 用 camelCase 与存储
>    snake_case 不一致 ⇒ 修正为 `model_dump()`。
> 2. A3+R1+R2 二次运行（42 例）：`3 failed, 39 passed` —— ① L1 历史恢复用例需给会话绑定数据源
>    （既有历史可见性对「无绑定源的图表型回答」隔离；测试补 `SessionQueryState` 绑定，未改安全策略）；
>    ② R2 用例 supplier 断言用中文名而 ont04 夹具业务表存 `JIA`/`YI` ⇒ 修正夹具断言与筛选键；
>    ③ R1 用例漏导入 `PROC_AB_HEADERS` ⇒ 补导入。修正后三次运行 **42 passed（退出码 0）**。
> 3. 前端全量覆盖率运行（本轮改动后）：首跑 345 passed / 5 failed（均为 `Test timed out in 15000ms`
>    类用例在机器高负载下超时：DocumentUploadAsync / DataQualityRuleParamsPage / ProcurementCopilotPage /
>    KpiCatalogPage / AdminWikiPagesPage）；单跑这 5 个文件 **139 passed（退出码 0）** 确认与本次改动无关；
>    最终全量重跑结果见 F4。

| # | 命令（工作目录） | 退出码 | 结果 | 备注 |
|---|---|---|---|---|
| B1 | `pytest -q -p no:randomly app/tests/unit/test_v15_chat_02_export.py app/tests/integration/test_v15_chat_02_analysis.py app/tests/integration/test_v15_int_04_apps.py app/tests/integration/test_v14_p108_runtime.py`（`backend`） | **0** | **42 passed**（5 unit + 15 chat_02 集成 + 13 int_04 集成 + 9 p108 runtime）；70.03s | 真实 PG + 完整 API 链路（A3 + R1 + R2），含既有 C01–C09 与 A1 运行时回归 |
| B2 | 回归批（`test_p101_chat_event_baseline.py`、`test_chat_l1_routing.py`、`test_chat_stream_l1_l4.py`、`test_stream_meta_single_frame.py`、`test_v14_ont06_cache_revocation.py`、`test_v15_chat_01_answer_samples.py`、`test_v15_int_05_open_api_mcp.py`；unit `test_chat_tier_a_preamble.py` / `test_chat_l1_kpi_chart.py` / `test_chat_response_tier_fields.py` / `test_chat_stream_meta_constants.py` / `test_v15_int_04_contract.py` / `test_v14_p108_manifest.py`） | **0** | **116 passed**，77.98s（1 warning = pymilvus pkg_resources） | 受影响回归（P101 事件形状 / L1 直答 / 流式 / 历史可见性 / A2 样本 / 开放 API / R1 契约） |
| B3 | `.venv/bin/python -m alembic heads`（`backend`） | **0** | `0233 (head)` 单 head | 零迁移 |
| B4 | `ruff check --select F401,I001,E <本包新增/修改后端文件>`（`backend`） | **0** | All checks passed | 既有 `domain/schemas.py` / `chat_stream_entry.py:295` / `session_history_service.py:829` / `ai_application_runtime.py:686` 历史 E501 不在本包修改范围 |
| F1 | `npx tsc -b`（`frontend`） | **0** | 无错误 | — |
| F2 | `npm run build`（`frontend`） | **0** | `✓ built in 32.98s` | R2 改动后重跑 |
| F3 | `npx vitest run src/pages/__tests__/v15_chat_02.test.tsx src/pages/__tests__/v15_chat_01.test.tsx` + `npx vitest run src/api/__tests__/chatAnalysis.test.ts src/tests/answerRunCard.test.ts src/i18n/i18n.test.ts src/tests/listPaginationTemplate.test.ts` + `npx vitest run src/tests/chatStore.test.ts src/tests/chatHistoryApi.test.ts src/tests/messagesApi.test.ts`（`frontend`） | **0** | **50 passed**（31 + 19）+ **61 passed** + **73 passed** | 定向（含 R2 新用例）+ 受影响 |
| F4 | `npx vitest run --coverage`（`frontend` 全量） | **0** | **350 files / 3470 tests passed**；All files Stmts **88.06%** / Branch **82.57%** / Funcs **81.9%** / Lines **88.06%**；摘要无 `Errors` 行；已知 flaky `ProcurementPendingDeliveryPage` 本次通过 | 覆盖率门禁（functions ≥ 80%）通过 |
| G1 | `git diff --check`（worktree 根） | **0** | 无空白错误 | — |

## 1. 后端

### 1.1 本包定向套件（A3 原题 + R1 / R2）

```bash
cd backend
export APP_ENV=test
export TEST_NEO4J_URI='bolt://localhost:7688'
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a3'
export MILVUS_TEST_DB_NAME='qa_v152_a3' MILVUS_URI='http://127.0.0.1:19531'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_chat_02_export.py \
  app/tests/integration/test_v15_chat_02_analysis.py \
  app/tests/integration/test_v15_int_04_apps.py \
  app/tests/integration/test_v14_p108_runtime.py
```

**退出码 0 · 42 passed in 70.03s**（5 unit + 15 chat_02 + 13 int_04 + 9 runtime）。

新增 / 覆盖节点：

| 节点 | 断言要点 |
|---|---|
| `test_delta_analysis_target_bound_from_run_snapshot_and_rewrite_rejected` | runId ⇒ 服务端重建（A 的 2 行 60 件、`filters.orgCodes=["A"]`、`overdueOnly=true`、`source=APPLICATION_RUN`、快照/授权组织）；改写 objectCode / metricCode ⇒ 409 `ANALYSIS_TARGET_MISMATCH`；改写 filters ⇒ 409 `ANALYSIS_TARGET_FILTER_MISMATCH` 且无 `PO01/140`；他人 runId ⇒ 404；缺契约 ⇒ 409 `ANALYSIS_TARGET_UNAVAILABLE/LEGACY_RUN_MISSING_CONTRACT`；未成功 ⇒ 409 `RUN_NOT_SUCCEEDED` |
| `test_c06_report_retry_bound_to_original_operation_and_no_duplicate_link` | 依赖不可用中断 ⇒ 409/503 且 0 行；恢复后同 `Idempotency-Key` 重试 201 生成一次；同键重复 200 同 id/同下载路径；同键异内容 409 `IDEMPOTENCY_KEY_REUSED`；库内仅 1 件；下载报告含 `## 证据缺口` / 不补造；分享被无权接收人拒绝且无明细；撤销后下载 410 |
| `test_history_restores_analysis_target_and_diagnoses_missing_target` | 历史恢复：执行号 + `METRIC_RESULT` 证据 ⇒ `chat02-target/v1` 目标（对象 / 指标 / 筛选 / `policyFingerprint` / `policyVersion`）；`NO_METRIC_EVIDENCE` / `LEGACY_MESSAGE_NO_EXECUTION` 诊断；普通 NL2SQL 行 null；带 `executionId` 下钻 2 行 60 件 |
| `test_realtime_and_stream_kpi_answer_carry_analysis_target` | 真实 L1 KPI（0 LLM）：同步响应 `analysisTarget`（含 executionId）= SSE done `analysisTarget`；流式 L1 落库后历史恢复同一目标（执行号 + METRIC_RESULT 证据）；会话绑定数据源后历史可见（既有隔离策略未改） |
| `test_analysis_target_unavailable_is_diagnosed_not_guessed` | 指标未挂对象 ⇒ `unavailableReason=METRIC_NOT_MOUNTED`、不发默认对象 |
| `test_r2_run_read_drilldown_sequence_switch_back_and_revoke_delivery` | **R2**：runId 下钻 60 → D1/D6 两行；筛甲(JIA) 1 行 30；重置 2 行 60；A+B 3 行 140 含 B:PO01:10；切回 A 2 行 60 无 B 残留；撤 B 后收藏重开 2 行 60、报告取件 2 行 60（无 140 / B 明细） |
| `test_r1_unified_application_query_success_procurement_production_and_trace` | **R1**：统一查询真实执行（采购 A=60 / 甲=30 / A+B=140；生产 110/150=73.33%；零总计划 `NO_DATA/value=null/无数据`）；统一成功 `degradation.reasons` 无 `UNIFIED_QUERY_NOT_BOUND`；调用追踪请求带授权组织 `["A"]` / `validityAt=2026-12-14` / `metricVersion=v1.0` / `semanticVersion=2026.12.1`；等量换行后明细键、`dataStamp`、`rowKeysDigest` 变化；无权 403 / 组织越界 403 零泄漏 |
| `test_r1_unified_switchOff_restoresLegacy_andCapabilityMissingFallsBack` | **R1**：关闭接入（`UNIFIED_SEMANTIC_QUERY_ENTRIES=""`）恢复旧直查且保留 `UNIFIED_QUERY_NOT_BOUND`；能力缺失（适配器不支持该 kind）回落旧直查并保留降级；数值不变 60 |
| `test_analysis_target_protocol_and_shapes`（unit） | 协议 `chat02-target/v1`、camelCase、筛选/授权/快照原样、unavailable 形状 |
| `test_filters_from_target_roundtrip_and_default_detection`（unit） | 目标筛选回读 + 默认筛选判定（空筛选不编造范围） |
| 既有 9 例（`test_c01`–`test_c09`） | 原样回归通过（C01 真值/分页、C02 收藏定义与撤权重开、C03 导出跨页/公式、C04 报告缺口、C05/C09 撤权重建旧链接、C06 失败无半成品、C07 无权/不可用、C08 关开关历史可读、M4 台账隔离） |
| 既有 `test_v15_int_04_apps.py` 11 例 + `test_v14_p108_runtime.py` 9 例 | 旧路径直查（开关默认空）回归通过 |

### 1.2 受影响既有套件回归

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p101_chat_event_baseline.py \
  app/tests/integration/test_chat_l1_routing.py \
  app/tests/integration/test_chat_stream_l1_l4.py \
  app/tests/integration/test_stream_meta_single_frame.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/integration/test_v15_chat_01_answer_samples.py \
  app/tests/integration/test_v15_int_05_open_api_mcp.py \
  app/tests/unit/test_chat_tier_a_preamble.py \
  app/tests/unit/test_chat_l1_kpi_chart.py \
  app/tests/unit/test_chat_response_tier_fields.py \
  app/tests/unit/test_chat_stream_meta_constants.py \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/unit/test_v14_p108_manifest.py
```

**退出码 0 · 116 passed in 77.98s**（1 warning = pymilvus `pkg_resources` 弃用）。
覆盖：P1-01 事件形状基线（ChatResponse/SSE 键集不变）、L1 KPI 直答与流式、流式 meta 单帧、
ONT-06 缓存撤权/历史隔离、A2 样本授权、开放 API/MCP 旧路径、R1 runContract 契约与清单口径。

### 1.3 静态检查与迁移

```bash
cd backend
.venv/bin/python -m ruff check --select F401,I001,E \
  app/services/chat_analysis_target.py app/services/chat_analysis_audit.py \
  app/services/ai_application_unified_adapter.py app/services/ai_application_runtime.py \
  app/services/unified_semantic_query.py \
  app/api/v1/chat_analysis.py app/services/chat_analysis_service.py \
  app/services/chat_analysis_store.py app/services/session_history_service.py \
  app/services/chat_stream_output.py app/services/chat_stream_entry.py \
  app/services/history_visibility.py app/schemas/chat_analysis.py \
  app/tests/integration/test_v15_chat_02_analysis.py \
  app/tests/integration/test_v15_int_04_apps.py \
  app/tests/unit/test_v15_chat_02_export.py
.venv/bin/python -m alembic heads
```

**退出码 0 · All checks passed**（新增/修改文件）；**迁移头 `0233 (head)` 单 head**（零迁移）。

## 2. 前端

- `npx tsc -b`：退出码 0。
- `npm run build`：退出码 0（`✓ built in 32.98s`）。
- 定向：
  - `v15_chat_02.test.tsx` 19 passed（含 R2 5 例 + A3 归一化 6 例等）+ `v15_chat_01.test.tsx` 31 passed（含 R2 2 例）= **50 passed**；
  - API / answerRunCard / i18n / 分页模板守卫 = **61 passed**；
  - chatStore / chatHistoryApi / messagesApi = **73 passed**。
- 全量 coverage：**350 files / 3470 tests passed**（退出码 0）；`All files` Stmts 88.06% / Branch 82.57% / Funcs **81.9%** / Lines 88.06%；摘要无 `Errors` 行；已知 flaky 本次通过（首跑 5 例超时已单独复跑 139 passed 确认无关）。

新增前端用例覆盖：

- `analysisTargetFromChatMessage`：服务端 `chat02-target/v1`（对象/指标/运行号/执行号/筛选）、`unavailableReason` 透传（target=null）、无目标旧消息（null）、A1 `applicationRun.result.runContract` 消费端派生（含 `overdueOnly` 与 `SCOPE_VIOLATION`）、筛选归一化；
- `runReadMessage.ts::messagePatchFromRunRead`（R2）：成功 / 缺契约 / 历史 unknown / 运行失败 / 范围越界 / 非 RunRead；
- `AnswerDrilldownPanel`：请求带 `runId`（服务端据运行号重建）；
- `AnswerCard`：缺目标诊断文案（`chat-analysis-target-unavailable`）且不渲染空壳面板；
- `MessageItem`：服务端 `analysisTarget` ⇒ 下钻面板；`applicationRun` 运行契约派生 ⇒ 面板；缺目标带原因 ⇒ 只显示原因；A+B(140)→A(60) 切回不残留 B 行且证据保留。

## 3. 验收矩阵逐条回填（C01–C09）

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 | 证据（测试节点 / 路径） |
|---|---|---|---|---|---|
| **C01** | 改 | 点击 60 件返回两行再返回；真实回答可下钻 | D1/D6 各 30，原筛选与分页保留 | ✅ 通过（隔离） | 既有 `test_c01_drilldown_truth_filters_and_pagination` + 新增 `test_delta_analysis_target_bound_from_run_snapshot_and_rewrite_rejected` + `test_r2_run_read_drilldown_sequence_switch_back_and_revoke_delivery` + `test_realtime_and_stream_kpi_answer_carry_analysis_target` |
| **C02** | 联 | 收藏 A+B 后撤 B | 不再显示旧 140 件或旧标题中的敏感值 | ✅ 通过（隔离） | 既有 `test_c02_favorite_definition_only_and_reopen_after_revoke`；R2 `test_r2_...` 以 runId 建收藏并撤权重开（2 行 60、无 B/140） |
| **C03** | 复 | 跨页、长文本、公式样式字符串 | 行数与授权集合一致，普通文本不被解释为公式 | ✅ 通过（引用既有 + 回归） | 既有 `test_c03_excel_export_rows_match_authorized_set` + 单测 `test_excel_formula_style_text_is_not_a_formula` / `test_excel_long_text_is_truncated_with_marker`（未改导出渲染） |
| **C04** | 联 | 含缺失条款的采购分析 | 显示证据缺口，报告不补造条款 | ✅ 通过（隔离） | 既有 `test_c04_report_lists_gaps_without_fabricating` + 新增 `test_c06_report_retry_...` 经 `runId` 生成报告并断言 `## 证据缺口` / 不补造 |
| **C05** | 联 | 生成后下载前撤权 | 拒绝原文件或重建授权件，审计含原因 | ✅ 通过（隔离） | 既有 `test_c05_c09_old_link_after_revoke_narrowed_scope` + 新增分享拒绝（无权接收人无明细）；R2 撤权重开收藏 / 报告取件 |
| **C06** | 改 | 中断报告生成再重试 | 不暴露半成品，不重复发放链接，临时件可回收 | ✅ 通过（隔离；进程级中断待验） | 既有 `test_c06_failed_generation_leaves_no_artifact_and_revoke_works` + 新增 `test_c06_report_retry_bound_to_original_operation_and_no_duplicate_link` |
| **C07** | 复 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | ✅ 通过（隔离） | 既有 `test_c07_no_privilege_escalation_and_unavailable_is_not_success`；R1 无权 403 / 越界 403 / 降级回落；`METRIC_NOT_MOUNTED` 诊断 |
| **C08** | 联 | 关闭新增下载与分享，失效本包生成件链接，历史仍按权读取 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | ✅ 通过（隔离） | 既有 `test_c08_flag_off_closes_new_delivery_history_still_readable`；新增历史恢复目标 / 缺目标诊断；R1 关闭接入恢复旧路径保留降级；`rollback.md` |
| **C09** | 联 | 生成后收窄组织权限，再取历史下载件 | 拒绝或按新范围重建，旧链接不泄漏原始明细 | ✅ 通过（隔离） | 既有 `test_c05_c09_old_link_after_revoke_narrowed_scope`；R2 撤 B 后收藏重开与报告取件 2 行 60；隔离消息清空 `analysis_target` |

## 4. 未跑 / 跳过 / 待验（单列，不降级）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 真实浏览器走查（T05：60 件→两行→收藏→报告→撤权→历史→失效链接→中断重试；菜单/直链/刷新/窄屏/键盘） | 未起浏览器栈 | 起隔离前后端（`ENABLE_CHAT_ANALYSIS=true`）后执行并留录屏/截图 |
| 进程级 kill -9 中断演练（C06） | 未实现；本包以依赖不可用中断 + 幂等重试覆盖 | 补隔离进程中断脚本后复跑 |
| A1 真实 run 键与 CHAT-02 指标目录键对应 | 两套隔离夹具键不同（PO/PROCUREMENT_OVERDUE_LINES vs PUR_ORDER_DETAIL/OVERDUE_LINES） | 联合环境核对后以真实 runId 重跑 |
| A6 APP-02 真实入口联调（RunRead 交付） | A6 独立分支尚未合入本分支 | A6 合入后以 `messagePatchFromRunRead` 接入并按 `message-trace.json` 三样本回放 |
| C2 有效期边界样本 / D2·D3 回执 | 下游未回执 | 收到 C2 边界样本后补对照；D2/D3 接收 `query-trace.json` / `message-trace.json` 后回执 |
| 真实 Oracle THBI / MES 源与生产时区 / 生产口径 | 生产环境未触碰；隔离源仅验证链路；110/150 为演练假设 | 提供获准只读源与生产负责人口径签署后复跑 |
| 后端全量套件 | 纪律：只跑本包 + 直接受影响者；同机串行 | CI / 空闲机 |

## 5. R1 / R2 专项结论（按任务书 §3 单独记录）

### 5.1 R1 · 统一查询实际执行（承接 A1 INT-04）

- **结论**：隔离通过（真实 PG + 完整 API + 隔离源表 `v15_int04_src.*`）。
- **必测项与证据**：
  - 采购 A=60 / 甲=30 / A+B=140；生产 110/150=73.33%；零分母 `NO_DATA/value=null/无数据` ⇒
    `test_r1_unified_application_query_success_procurement_production_and_trace`；
  - 等量换行：总量仍 60，行集 `D1+D6 → D6(openQty 60)`，`dataStamp` 与 `rowKeysDigest` 变化 ⇒ 同上；
  - 统一成功无 `UNIFIED_QUERY_NOT_BOUND`，`degradation={degraded:false,reasons:[],known:true}` ⇒ 同上；
  - 请求追踪：`orgCodes/authorizedOrganizations=["A"]`、`validityAt=2026-12-14`、
    `metricVersion=v1.0`、`semanticVersion=2026.12.1`（并以 spy 断言 `runUnifiedQuery` 实参）⇒ 同上；
  - 关闭接入（`UNIFIED_SEMANTIC_QUERY_ENTRIES=""`）恢复旧直查并保留 `UNIFIED_QUERY_NOT_BOUND`；
    能力缺失（适配器不支持该 kind）明确降级回落并保留降级 ⇒
    `test_r1_unified_switchOff_restoresLegacy_andCapabilityMissingFallsBack`；
  - 无权 403 `APPLICATION_NOT_AUTHORIZED` / 组织越界 403 `ORGANIZATION_OUT_OF_SCOPE`，零泄漏 ⇒ 同上；
  - 旧路径/共享口径回归：`test_v14_p108_runtime.py` 9 passed；既有 `test_v15_int_04_apps.py` 11 passed。
- **交付**：`deliverables/query-trace.json`（含 `directDegraded` + `unifiedSuccess` 一对样本，交 D2/D3，待回执；
  `toC2` 边界样本索取留痕）。
- **边界**：真实 Oracle/MES 源、生产时区、生产口径（超产/零计划/返工/单位/时区）仍 unknown / 待签署。

### 5.2 R2 · 真实消息到下钻目标（承接 A2 CHAT-01）

- **结论**：隔离通过（后端真实 PG + 完整 API；前端组件/契约测试；无浏览器）。
- **必测项与证据**：
  - 60 件点击出现 D1、D6 两行；筛甲（JIA）30；重置 60；A+B 140 切回 A 无 B 行残留 ⇒
    `test_r2_run_read_drilldown_sequence_switch_back_and_revoke_delivery` +
    前端 `MessageItem` rerender（`v15_chat_01.test.tsx` R2 用例）；
  - 旧流迟到 / 重试：既有 A2 组件用例（`旧流后到的结果不覆盖新卡片` / `错误后重试一次…`）回归通过；
  - 撤权后收藏重开与报告取件：R2 集成用例（2 行 60、无 140 / B）+ 既有 C02/C05/C09；
  - 纯映射函数与三样本：`frontend/src/utils/runReadMessage.ts::messagePatchFromRunRead`；
    `deliverables/message-trace.json` success / missingTarget / denied；
  - 首次丢失点定位：修复前 ① 真实消息无 `analysisTarget`；② 流式 L1/L1C 不落库；
    ③ 无 `RunRead → 消息` 纯映射；修复后同一 `runId` / `executionId` 贯穿。
- **交付**：`deliverables/message-trace.json`（映射签名 + 三样本 + 拒绝样例 + 交接 A6/D1/D3）。
- **待联调**：A6 APP-02 真实入口（以 `runId` 交 RunRead）；未伪造 A6 回执。
