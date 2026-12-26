# INT-04 设计（design）与交接契约 · V1.5.2 第 1 批

## 1. 本轮最小修改（T03 / Δ）

**新增** `backend/app/services/ai_application_result_adapter.py`（纯映射，不重算业务口径）：
- 把运行结果映射为统一响应契约 `result.runContract`（camelCase，确定性字段，无运行号/时间戳
  ⇒ 同一数据两次运行结果可比较）；
- 显式记录降级原因（`degradation.degraded / reasons / known`），不再让下游靠
  `semantic_release_id IS NULL` 等代理口径推断；
- 历史运行（契约落盘前写入）读出时补 `runContract.unknown=true` + `degradation.known=false`
  + `reason=LEGACY_RUN_MISSING_CONTRACT`，**不冒充成功/未降级**，不原地修改入参。

**修改** `backend/app/services/ai_application_runtime.py`：
- `runQuery` 在落库前挂 `result.runContract`（`querySource=APP_DATASET_DIRECT_READ`）；
- `_runToRead` 读取路径经 `withRunContract` 为旧运行补未知标记（`runQuery` / `getRun` /
  `resumeRun` 均覆盖）。

**未改**：刷新服务语义、查询引擎口径（`procurement_caliber` 复用）、清单/授权/灰度/回退、
迁移（零迁移）、开关（默认值不变）、前端（无改动）。

## 2. 统一响应契约（`run-contract.json` 为机器可读版）

### 2.1 `RunRead`（`POST /api/v1/ai-applications/{appKey}/query` 等返回）

| 字段 | 说明 |
|---|---|
| `runId` / `executionId` | 运行号 / 执行号（执行号在响应顶层，**不放进 `result`**，保证结果跨次可比较） |
| `sessionId` / `appKey` / `versionNo` / `manifestDigest` | 会话、应用与命中版本快照 |
| `result` | 查询结果 + `runContract` + `answer` + `toolCalls=[]` + `writeToolCalls=0` |
| `evidenceLocator` | `runId` / `dataset` / `citationIds` / `resultDigest` / `generatedAt` |

### 2.2 `result.runContract`（`contractVersion = int04-run-contract-v1`）

| 字段 | 说明 |
|---|---|
| `contractVersion` | `int04-run-contract-v1` |
| `unknown` | 新运行 `false`；历史运行缺契约 `true` |
| `objectCode` | 业务对象码（采购 `PO`；生产 `PRODUCTION_PLAN`） |
| `metricKey` / `metricVersion` | 指标键/版本（`PROCUREMENT_OVERDUE_LINES@v1.0`；`PRODUCTION_PLAN_ATTAINMENT@v1.0`） |
| `businessTime` | `{asOfDate, period, timezone}`；采购 `asOfDate=2026-12-14`（工厂当地日期），生产 `period=2026-12`；`timezone` 清单未配置 ⇒ `null`（unknown，不编造） |
| `authorizationScope` | `{organizations, effectiveRoles, organizationScope}`（服务端解析的授权范围摘要） |
| `sourceVersions` | 原件版本摘要（`citationId/documentId/versionId/snapshotId/locator`，不含正文） |
| `snapshotIds` | 知识快照号（清单声明并经校验的快照） |
| `datasetSnapshot` | `{datasetKey, runNo, sourceTable, sourceVersion, sourceDigest, refreshedAt}`；无刷新记录 ⇒ `null` |
| `rowKeysDigest` / `rowCount` | 有效结果行键（采购 `rows` 逾期行；生产 `evidenceRows`）的 sha256 与行数 |
| `semanticReleaseVersion` | 清单绑定的语义发布号（取不到 ⇒ `null` + `SEMANTIC_RELEASE_UNBOUND`） |
| `resultStatus` | 业务结果状态（`OK` / `NO_DATA`） |
| `degradation` | `{degraded: bool|null, reasons: string[], known: bool, reason?: string}` |

### 2.3 降级原因码（显式可区分）

| 原因码 | 含义 | 当前是否出现 |
|---|---|---|
| `UNIFIED_QUERY_NOT_BOUND` | 查询由应用自有数据集直读执行；B1 统一查询的 `ai_application` 入口尚未接线 | 当前所有新运行均出现 |
| `STATIC_DATASET_NO_REFRESH` | 数据集无刷新记录（静态演示行/未走刷新作业） | 静态演示数据集出现；已刷新源数据集不出现 |
| `SEMANTIC_RELEASE_UNBOUND` | 清单未绑定语义发布号 | 清单缺少语义发布时出现 |
| `ANSWER_LLM_UNAVAILABLE` / `ANSWER_LLM_CALL_FAILED` / `ANSWER_MODEL_NOT_FOUND` | 答案生成降级（结构化返回，不 5xx、不编造答案） | 模型不可用/调用失败/模型停用时出现 |
| 历史运行 | `unknown=true`、`known=false`、`reason=LEGACY_RUN_MISSING_CONTRACT` | 仅契约落盘前写入的运行 |

> 注：业务无数据（生产 `status=NO_DATA` / 采购 0 行 `overdueQty=null`）不是降级，通过
> `resultStatus` 与结果字段区分；`degraded=false` 需统一查询绑定 + 已刷新 + 发布号 + 答案正常。

### 2.4 双应用三份脱敏响应口径（退出条件）

| 应用 | 成功 | 无权 | 无数据 |
|---|---|---|---|
| 采购 | HTTP 200，`overdueLines=2`、`overdueQty=60`（A 组织 D1+D6），`resultStatus=OK` | HTTP 403，`details.code=APPLICATION_NOT_AUTHORIZED`，无业务值泄露 | HTTP 200，筛选无命中：`overdueLines=0`、`overdueQty=null`、`rows=[]`、`resultStatus=OK` |
| 生产 | HTTP 200，`value=73.33`（110/150）、`metricCode=PRODUCTION_PLAN_ATTAINMENT`、`metricVersion=v1.0` | HTTP 403，`details.code=APPLICATION_NOT_AUTHORIZED`，无业务值泄露 | HTTP 200，`status=NO_DATA`、`value=null`、`displayText="无数据"`（period=2026-10 零总计划） |

所有成功/无数据响应均带 `datasetSnapshot.sourceVersion`（采购 `src-1/2/3`，生产 `plan-1`）
与 `datasetSnapshot.sourceDigest`、`executionId`、`authorizationScope`、`sourceVersions`、
`degradation`；失败样例另见 `failure-samples.json`（409 `DATASET_NOT_REFRESHED`、
422 `SOURCE_TABLE_INVALID`）。

## 3. 源追踪（采购/生产各一条）

| 维度 | 采购 | 生产 |
|---|---|---|
| 应用 / 对象 / 指标 | `procurement-readonly` / `PO` / `PROCUREMENT_OVERDUE_LINES@v1.0` | `production-plan-attainment` / `PRODUCTION_PLAN` / `PRODUCTION_PLAN_ATTAINMENT@v1.0` |
| 数据集 | `procurement_src_v1` | `production_src_v1` |
| 获准源（隔离替身） | `v15_int04_src.proc_src`（四列 org/row_key/payload/source_version） | `v15_int04_src.prod_src` |
| 刷新作业 / 版本 | run 1 `src-1` → run 2 `src-2`（等量调整）→ run 3 `src-3`（60→30） | run 1 `plan-1` |
| 组织 | A、B（授权 A） | PLANT（授权 PLANT） |
| 业务时点 / 时区 | `asOfDate=2026-12-14`（固定工厂当地日期）；IANA 时区 unknown | `period=2026-12`；IANA 时区 unknown |
| 原件版本 / 快照 | `ont06_policy_v1.pdf@v1`、`ont06_appendix_v1.xlsx@v1` / `ont06-policy-v1` | `production_plan_definition.md@v1` / `prod-plan-policy-v1` |
| 语义发布号 | `2026.12.1` | `2026.12.1` |
| 真实外部源 | Oracle THBI 映射/连接 **unknown（待验）** | MES 映射/连接/口径 **unknown（待验）** |

机器可读：`deliverables/source-map.csv`、`deliverables/source-trace.json`。

## 4. B1 统一查询缺口（上游缺陷只交复现 + 消费端契约测试）

- 复现（31f910ee）：`unified_semantic_query.UNIFIED_QUERY_ENTRIES` 含 `ai_application` 入口 id，
  但 `grep -rn "runUnifiedQuery\|unifiedQueryEnabled" backend/app/services/ai_application_*.py`
  **零调用**；`runUnifiedQuery.resolveSource` 仅解析采购待到货绑定（`resolvePendingDeliveryBindings`），
  不支持生产 `RATIO_AGGREGATE` 或 `ai_application_dataset_row` 数据集。
- 消费端契约测试（本包）：`unit/test_v15_int_04_contract.py`（契约映射/降级/行键摘要/旧运行未知）
  与 `integration/test_v15_int_04_apps.py`（三份响应/降级区分/等量调整）；应用层显式标
  `UNIFIED_QUERY_NOT_BOUND`，待 B1 交付 `query-contract.json` 并接通 `ai_application` 入口后
  再按同快照对账统一回执（当前不重写统一查询、不另算第二套口径）。
- 与 B1 共享样本真值对照：采购 A=2 行 60、A甲=1 行 30、A+B=3 行 140、D1 补收 30 ⇒ 仅 D6 30、
  等量调整 D1 0/D6 60（总量 60 不变、行集改变）；生产 110/150=73.33%、零总计划 NO_DATA、跨期排除。
  本包与 B1 既有 `test_v15_int_01_unified_semantic_query.py` 真值一致；V1.5.2 跨包同运行号回执
  待 B1 启动后补（阻塞项见 summary）。

## 5. 下游交接（run-contract.json + source-map.csv）

| 接收方 | 使用字段 / 契约 | 说明 |
|---|---|---|
| A2 CHAT-01 | `RunRead` + `result.runContract`、`answer.answerStatus`、`degradation`、403 `APPLICATION_NOT_AUTHORIZED`、无数据 `resultStatus`/`displayText` | 卡片不自行重算；授权范围取 `authorizationScope`；证据版本取 `sourceVersions` |
| A3 CHAT-02 | `runId`/`executionId`、`objectCode`、`metricKey`、`snapshotIds`、`authorizationScope`、`sourceVersions` | 下钻凭运行号恢复快照；`rowKeysDigest` 可核对行集 |
| D2 INT-05 | 同一 `RunRead`（内部/REST/MCP 三端应一致）、`executionId`、`sourceMap`、拒绝语义（403/409/422） | 跨系统用 `executionId`/`runId` 对齐；凭据撤销与真实回执由 D2 验 |
| D3 OPS-01 | `result.runContract.degradation.{degraded,reasons,known}`、`answer.answerStatus`、`resultStatus`、`semanticReleaseVersion` | 用显式降级字段替换 `semantic_release_id IS NULL` 代理口径；`unknown=true`（历史运行）单列 |

回执状态：A2/A3/D2/D3 本包提交时**尚未回执**（首批并行），独立验证已完成。

## 6. 约束遵守

- 零迁移（head 仍 `0232` 唯一）；零新开关（`ENABLE_AI_APPLICATIONS` 默认 `False`）；
- 未修改 `Harness/changes/2026-12-23-v15-batch-handover/`；未 push/合并/部署/触碰生产；
- 新增代码均为新对象/不可变映射（`withRunContract` 返回新 dict），无原地修改入参。
