# 批 5c：运行看板（四期验收）—— 设计

> 2026-12-05。V0.1 设计稿 §7 末段「运行看板按阶段记录队列等待、耗时、失败率、复核率和
> 可用证据比例」（`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md:158`）；§6.5
> 「监控有效召回率」（同文件 `:146`）；§2 文档列表状态（同文件 `:27`）。
>
> **并行约束**：批 5a（多证据 / 撤回语义）正在占用迁移 0195，本批**不依赖、不修改** 5a
> 的任何文件；本批迁移号取「实施时下一个空闲版本」，`down_revision` 取当时 `alembic heads`
> 单头。图谱侧事实证据（5a 的 `Fact` / `EVIDENCED_BY`）不在本批读取范围内。

## 目标

1. **一个管理员可读的运行看板**：队列、阶段耗时、失败、复核、可用证据、有效召回六块，
   每块标注「实时 / 窗口 / 快照」口径。
2. **口径固定**：每个指标的分子、分母、时间窗、过滤、NULL 语义写死在本文件；后端返回
   `sampleCount` + 原始计数，前端不二次计算比例。
3. **零新增基础设施**：不引入 Prometheus / Grafana / Redis / 物化视图；在现有 FastAPI +
   PG + 前端页面内完成。
4. **不伪造绿**：分母为 0 时比例返回 `null`（前端显示「—」），不以 `0.0` 冒充；召回快照
   带新鲜度标记；数据缺口以 `dataNotes` 显式返回。

## 现状（实测定位）

| 数据源 | 已有字段 / 现状 | 对看板的可用性 |
|---|---|---|
| `document_processing_job` | `stage` / `kind` / `state` / `attempt` / `created_time` / `updated_time` / `duration_ms` / `error_code` / `page_count`（`backend/app/domain/document_pipeline_models.py:67-134`） | 队列与失败主表；**缺「首次领取时间」与「终态时间」**，无法回溯队列等待与阶段耗时 |
| `document_parse_run` | `quality_status` / `engine` / `per_page_summary` / `block_count` / `page_count` / `error_code`（`:222-271`） | 解析结果与失败原因；run 在解析结束、落块前创建（`backend/app/services/document_parse_persistence.py:82-102`），`created_time` 可作解析完成近似 |
| `document_index_run` | `state` / `expected_count` / `written_count` / `chunk_profile` / `error_code` / `created_time` / `updated_time`（`backend/app/domain/document_index_models.py:42-96`） | 索引阶段耗时与索引失败原因；PENDING → WRITING → WRITTEN/FAILED（`backend/app/services/document_index_service.py:556-571,597,623`） |
| `document_block` | `review_status` / `revision` / `reviewed_at` / `block_type` / `is_boilerplate`（`document_pipeline_models.py:274-335`） | 解析块复核率；已有 `(parse_run_id, review_status)` 索引（迁移 0177） |
| `document_catalog` | `published_version_id` / `published_index_run_id` / `ai_context_enabled` / `security_level` / `vectorized_at` / `effective_date` / `status`（`backend/app/domain/models.py:1782-1884`） | 圈定「当前发布版本」与「AI 可用文档」；发布指针是权威过滤 |
| `document_version` | `status` / `effective_at`（`document_pipeline_models.py:151-201`） | 生效时间与版本状态；看板以 `catalog.published_version_id` 为准，不自行重算 |
| `retrieval_eval_run` | `run_at` / `golden_version` / `case_count` / `corpus_doc_count` / `metrics` JSONB / `passed` / `engine`（`document_pipeline_models.py:338-369`） | 有效召回率的唯一真实测量；**是快照，不是在线流量** |
| `contract_clause_candidate` | `status` 五态 / `confidence` / `reviewed_time`（`backend/app/domain/contract_clause_models.py:38-49,78-186`） | 条款复核率与可用证据比例；只有 `ACCEPTED` 才算可用证据 |
| `graphic_evidence` / `graphic_relation` / `workbook_issue` | `confirmation_status` / `review_status`（`document_pipeline_models.py:385-423,426-545,705-754`） | 作业指导书复核率 |
| `session_token_usage` | `prompt_tokens` / `completion_tokens` / `cost` / `request_time`（`models.py:139-166`） | **本批不读**；LLM 用量已有 `frontend/src/pages/UsagePage.tsx`，避免重复口径 |

现有前端只有 `UsagePage.tsx`（LLM 用量）与 `ServiceStatusPage.tsx`（健康探测），**没有**
处理管线聚合端点，也没有运行看板页。路由装配见 `frontend/src/App.tsx:142-143`。

## 缺口分析（逐指标）

| 指标 | 已有数据 | 缺口 | 补法 |
|---|---|---|---|
| 队列等待（按 stage/kind） | `job.created_time`、`state`、`stage`、`kind`、`next_run_at` | 没有「首次被 Worker 领取的时间」⇒ 无法算 `领取时间 - 入队时间`；历史行也没有 | 新增 `first_started_at`；在领取 SQL 中 `COALESCE(first_started_at, now)` 写入；历史成功行用 `updated_time - duration_ms` 近似回填，失败行留空并在 `dataNotes` 计数 |
| 阶段耗时 | FULL 任务只有整段 `duration_ms`（且**仅成功时**写入，`backend/app/workers/document_worker.py:158-166,732-743`）；`parse_run.created_time`；`index_run.created_time/updated_time` | 无 PARSE / INDEX 分段耗时；`duration_ms` 覆盖整条管线且失败行无值 | 新增 `attempt_started_at`、`finished_at`；PARSE 用 `parse_run.created_time - attempt_started_at`；INDEX 用 `index_run.updated_time - created_time`（排除 `RETIRED` 与 stale sweep 行）；再给任务总耗时与端到端耗时 |
| 失败率（按 stage/error_code） | `job.state='FAILED'`、`stage`、`error_code`、`attempt`；`parse_run.quality_status='FAILED'`；`index_run.state='FAILED'` | job 的 `error_code` 在 Worker 边界被统一写成 `DOCUMENT_PIPELINE_FAILED`（`document_worker.py:78,727-730`）⇒ 粒度粗 | 任务级失败率按 `stage + kind` 算；`error_code` 明细并列返回；再用 parse/index run 的 `error_code` 提供**根因诊断计数**（不混入任务级分母） |
| 复核率（解析块） | `document_block.review_status` / `revision` / `reviewed_at` | 需要限定「当前发布版本的当前 parse run」，否则历史 run 重复计数 | 以 `catalog.published_index_run_id → index_run.parse_run_id` 锚定；无 v2 批次时回落 latest READY parse run；排除 `is_boilerplate` 与 `table_row` |
| 复核率（条款候选） | `contract_clause_candidate.status` / `reviewed_time` | 需限定当前发布版本，排除 PENDING / SUPERSEDED 版本的候选 | 以 `catalog.published_version_id` 锚定；`CANDIDATE` 未复核，其余四态算已复核 |
| 复核率（作业指导书） | `graphic_relation.review_status`、`graphic_evidence.confirmation_status`、`workbook_issue.review_status` | 需限定当前发布 parse run，且图形证据只取作业指导书相关 run | 用当前 parse run 的 `EXISTS(graphic_relation 或 workbook_issue)` 圈定 run |
| 可用证据比例 | `contract_clause_candidate.status='ACCEPTED'`；`document_catalog.document_type='CONTRACT'`；`ai_context_enabled` | 没有现成聚合；5a 的图谱事实证据不可依赖 | 文档级：已发布合同文档中「当前版本至少 1 条 ACCEPTED」的占比；条款级：ACCEPTED / 已复核终态候选 |
| 有效召回率 | `retrieval_eval_run.metrics` 的 `hitAt3/hitAt5/mrr/pageHitRate/negativeRejectRate/sampleCount`（`backend/scripts/eval/metrics.py:36-45`） | 只是离线快照；无在线流量召回标签 | 取最新一次指定引擎的 run；返回 `runAt` / 新鲜度 / `passed`；**明确标注不是在线召回率** |

### 与 V0.1 §2 文档列表状态的对应

V0.1 `:27` 的六态不另建一套状态机（避免与文档中心漂移），由看板现有维度映射：

| V0.1 状态 | 看板字段 |
|---|---|
| 排队中 | `queue.byState.QUEUED` |
| 解析中 | `queue.byStage[stage=PARSE].leased + running` |
| 建立索引中 | `queue.byStage[stage=INDEX].leased + running` |
| 待复核 | `review.*` 中 `total - reviewed` 的待办量 |
| 可检索 | `evidence.documents.aiReady` |
| 处理失败 | `failures.byStage[].failed` |

## 指标口径

### 通用约定

- **时区**：所有 DB 时间列为 `timestamptz`；服务端统一用 UTC。前端不传 `since`，只传
  `windowHours`，由服务端算 `until = now(UTC)`、`since = until - windowHours`。
- **窗口**：半开区间 `[since, until)`；按**终态时间** `finished_at` 落窗，不按
  `created_time`。先建后完成的慢任务计入完成时刻所在窗口；已建未完成的任务只出现在队列
  实时快照。
- **NULL 语义**：比例分母为 0 ⇒ 返回 `null`，不返回 `0.0`。这与 A5 的 `pageHitRate`
  一致（`backend/scripts/eval/metrics.py:99-104`：无正例/无负例返回 `None`）。
- **百分位**：`sampleCount < 5` 时 `p50Ms` / `p95Ms` 返回 `null`，`avgMs` / `maxMs`
  照常返回；避免 1-2 个样本制造「稳定」假象。常量 `MIN_PERCENTILE_SAMPLES = 5`。
- **实时 vs 快照**：
  - 队列：**实时**（请求时刻的活动 job 行）。
  - 阶段耗时/失败率：**窗口**（终态事件）。
  - 复核率/可用证据：**当前快照**（以当前发布指针为准，不做时间窗过滤；复核是累积状态，
    24h 窗会把积压藏掉）。
  - 有效召回：**最新评测快照**（带 `ageHours` / `stale`）。
- 一个请求内的所有子查询跑在同一个只读 `REPEATABLE READ` 事务里，保证六块指标来自同一
  数据库快照（避免分子分母跨语句漂移）。

### 队列等待

- 活动队列 = `state IN ('QUEUED','LEASED','RUNNING')`，与
  `backend/app/api/v1/document_jobs.py:72-74` 的 `ACTIVE_JOB_STATES` 逐字一致（该元组
  同时对应部分唯一索引 `uq_document_job_active_catalog`）。
- `oldestQueuedSeconds = floor(now - min(created_time))`，只统计 `QUEUED`；无排队行 ⇒
  `null`。`LEASED` / `RUNNING` 已开始执行，不计入等待。
- 首次队列等待：`queueWaitMs = first_started_at - created_time`。只取窗口内终态且
  `first_started_at IS NOT NULL` 的 job；**不含重试退避**（重试等待需要每次 attempt 的
  requeue 时间，本批不建 attempt 历史表）。
- 按 `stage + kind` 分组返回活动计数与 `queueWait` 样本；`FULL` 有 PARSE/INDEX 两段，
  `INDEX_ONLY` 从 INDEX 起（`backend/app/services/document_reindex_service.py:1-12`）。
- 历史失败行若 `first_started_at` 为空，不进入等待样本；`dataNotes` 返回
  `LEGACY_QUEUE_WAIT_MISSING` 计数。

### 阶段耗时

| 指标 | 公式 | 样本条件 |
|---|---|---|
| `queueWait` | `first_started_at - created_time` | 窗口内终态，`first_started_at` 非空 |
| `parse` | `parse_run.created_time - attempt_started_at` | `kind='FULL'`、`state='SUCCEEDED'`、能按 catalog→version 找到 attempt 开始后第一条 parse_run |
| `index` | `index_run.updated_time - index_run.created_time` | `index_run.state IN ('WRITTEN','VERIFIED','FAILED')` 且 `error_code <> 'INDEX_RUN_STALE_SUCCEDDED'`（代码内拼写照录，见 `backend/app/services/document_index_publish_service.py:573`）；`RETIRED` 排除（`updated_time` 会被清理动作改写） |
| `jobTotal` | `finished_at - attempt_started_at` | 窗口内终态，两个时间均非空；按**最后一次 attempt** 计 |
| `endToEnd` | `finished_at - created_time` | 窗口内终态；含首次等待与重试退避 |

- PARSE 用 `parse_run.created_time` 而不是 `updated_time`：run 在落块前创建
  （`document_parse_persistence.py:82-102`），`created_time` 贴近解析完成；`updated_time`
  是块写完/失败标记时间，会把落块 IO 算进解析。
- INDEX 不用 `job.finished_at - stage 推进时间`：Worker 在索引发布后还会触发 LLM 条款抽取
  （`document_worker.py:664-673`），整段 job 时间会把 LLM 抽取算进索引。`index_run` 的
  `created_time → updated_time` 只覆盖切分/embedding/写入/对账，口径更干净。
- `duration_ms` 保留原语义（成功执行的整条管线耗时，`document_worker.py:158-166`），看板
  不把它当阶段耗时；新增时间戳才是看板口径。

### 失败率

- 任务级分母：窗口内 `state IN ('SUCCEEDED','FAILED')` 的 job。重试回 `QUEUED` 的 attempt
  **不落** `finished_at`（失败 SQL 只在 `attempt + 1 >= MAX_ATTEMPTS` 时置终态），所以
  分母是「任务终态数」，不是「执行次数」。
- 任务级失败率 = `failed / (succeeded + failed)`，按 `stage + kind` 分组；分母 0 ⇒ `null`。
- `byErrorCode`：失败 job 按 `stage + error_code` 分组计数；`error_code` 为空归
  `UNKNOWN`。Worker 只写 `DOCUMENT_PIPELINE_FAILED`，因此该表主要回答「哪个阶段失败」，
  不回答「为什么失败」。
- `runLevel`：`document_parse_run.quality_status='FAILED'` 按 `error_code` 计数；
  `document_index_run.state='FAILED'` 按 `error_code` 计数。只做诊断计数，**不并入**
  任务级失败率分母（一个 job 可能产生多条 run，混入会重复惩罚）。

### 复核率

**当前发布 parse run 的解析**（三块复核共用）：

```
currentRun(catalog) =
  index_run.parse_run_id                       -- catalog.published_index_run_id 指向的批次
  若为 NULL（哨兵批次 / 无 v2 批次）
  ⇒ latest document_parse_run
     where version_id = catalog.published_version_id and quality_status='READY'
     order by run_no desc limit 1
```

圈定条件：`catalog.status='ACTIVE'`、`catalog.published_version_id IS NOT NULL`。无可用
parse run 的文档排除，并计入 `dataNotes.NO_PUBLISHED_PARSE_RUN`。

| 子指标 | 分母 | 分子 | 说明 |
|---|---|---|---|
| 解析块复核覆盖率 | 当前 run 的 block，排除 `is_boilerplate=true` 与 `block_type='table_row'` | `review_status IN ('CONFIRMED','CORRECTED')` | `table_row` 是表格行级化检索块，与 `table` 块是同一复核单元，不能双算；`AUTO` 视为未人工复核 |
| 条款候选复核完成率 | 当前发布版本的 `contract_clause_candidate` 全部行 | `status <> 'CANDIDATE'`（`ACCEPTED/REJECTED/MERGED/NEEDS_EVIDENCE`） | `NEEDS_EVIDENCE` 已进入人工处置，算已复核；`CANDIDATE` 是未处置队列 |
| 条款候选接受率 | `ACCEPTED + REJECTED + MERGED` | `ACCEPTED` | 排除 `NEEDS_EVIDENCE`（仍待补证，不参与接受率） |
| 图文关系复核完成率 | 当前 run 的 `graphic_relation` | `review_status IN ('CONFIRMED','REJECTED')` | `CANDIDATE` 不参与问答（`document_pipeline_models.py:493-545`） |
| 图形证据确认率 | 当前 run 的 `graphic_evidence`，且该 run 存在 `graphic_relation` 或 `workbook_issue` | `confirmation_status IN ('CONFIRMED','REJECTED')` | 用 `EXISTS` 圈定作业指导书 run，避免把普通 Excel 的绘图算进来 |
| 作业指导书问题关闭率 | 当前 run 的 `workbook_issue` | `review_status='RESOLVED'` | `OPEN` 是待处理（`document_pipeline_models.py:421-423`） |

- 所有复核率返回 `reviewed` / `total` / `rate`；分母 0 ⇒ `rate=null`。条款块额外返回
  `byStatus`，便于前端展开。
- 复核页面已能处理 `CONFIRM/CORRECT/RESOLVE`（`backend/app/api/v1/document_versions.py:676-747`、
  `backend/app/api/v1/workbook_review.py`），看板只读，不提供写操作。

### 可用证据比例

- **合同条款抽取只对 `document_type='CONTRACT'` 触发**
  （`backend/app/services/contract_clause_service.py:96,250-251`）⇒ 文档级分母必须限定
  合同文档，否则制度/报表会把比例稀释成无意义数字。
- 文档级：
  - 分母 `applicable` = `status='ACTIVE'`、`document_type='CONTRACT'`、
    `ai_context_enabled=true`、`published_version_id IS NOT NULL` 的 catalog。
  - 分子 `withAccepted` = 上述 catalog 中存在 `contract_clause_candidate.version_id =
    catalog.published_version_id AND status='ACCEPTED'`。
  - 不要求 `published_index_run_id` 非空：没有索引批次就没有候选，应体现为证据缺口，而不是
    从分母消失。
- 条款级：
  - 分母 = 上述合同文档当前发布版本的候选，且 `status IN ('ACCEPTED','REJECTED','MERGED')`。
  - 分子 = `ACCEPTED`；`rate = accepted / reviewed`。
- 另返回 `aiReady` = `status='ACTIVE'`、`ai_context_enabled=true`、
  `published_index_run_id IS NOT NULL` 的文档数，对应 V0.1 §2「可检索」。
- **不读 Neo4j**：5a 的 `Fact` / `EVIDENCED_BY` 尚未落地，且本批与 5a 并行。看板以 PG
  的 `ACCEPTED` 候选作为「可用证据」代理；5a 部署后再评估是否增加图谱证据计数。

### 有效召回率

- 数据源唯一：`retrieval_eval_run`。取 `recallEngine` 指定的最新一行：
  - `baseline`（默认）⇒ `engine IS NULL`（A5 原始 golden 回归）；
  - `paddle` / `docling` ⇒ `engine = 该值`；
  - 排序 `run_at DESC, id DESC LIMIT 1`。
- **headline = `metrics.hitAt5`**。理由：A5 门槛把 `hitAt5=0.85` 作为主召回门槛
  （`docs/superpowers/specs/2026-11-29-retrieval-eval-a5-design.md:96-99`），且问答注入
  取前 5 条证据；`hitAt3` 更严格，作为并列指标展示。
- 同时返回 `hitAt3` / `mrr` / `pageHitRate` / `negativeRejectRate` / `sampleCount`，
  缺键或值非数值 ⇒ `null`。
- 新鲜度：`ageHours = (now - run_at) / 3600`；`stale = ageHours > 168`（7 天，常量
  `RECALL_STALE_HOURS=168`）。stale 不清空指标，只把 severity 降为 `warn` 并返回
  `dataNotes.RECALL_SNAPSHOT_STALE`。
- 无任何 run ⇒ `recall=null`，`dataNotes.NO_RECALL_RUN`，severity `unknown`。
- **口径边界**：这是离线评测快照，不是在线流量召回率。在线召回需要人工标注与抽样回放，
  本批不做；看板必须显示「评测快照 / runAt / stale」三个标签，避免被当成实时值。

### severity（服务端 SSOT）

前端不复制阈值，后端按下列常量给 `ok|warn|error|unknown`：

| 维度 | warn | error | 依据 |
|---|---|---|---|
| 队列 | `oldestQueuedSeconds > 600` | `> 1800` | 600s = Worker 租约 `LEASE_SECONDS`（`document_worker.py:72`）；1800s = 3 倍租约，意味着持续积压 |
| 失败率 | `failureRate > 0.05` | `> 0.15` | 5% 视为系统性问题，15% 为 3 倍恶化；试点期人工基线 |
| 召回 | `stale=true` 或 `passed=false` | 无 run 时为 `unknown`，有 run 且 `passed=false` 为 `error` | 以 A5 门槛判定为准 |

## API 契约

### 路径与参数

```
GET /api/v1/ops-dashboard/summary?windowHours=24&recallEngine=baseline
```

| 参数 | 类型 | 默认 | 约束 | 说明 |
|---|---|---|---|---|
| `windowHours` | int | 24 | `ge=1, le=720` | 失败率/阶段耗时的窗口；不传 `since`，由服务端算 UTC 窗口 |
| `recallEngine` | literal | `baseline` | `baseline\|paddle\|docling` | 召回快照的引擎维度；`baseline` 映射 `engine IS NULL` |

- 非法参数由 FastAPI 返回 422（仓内已有 422 handler）。
- 成功返回 200；非 admin 返回 403（`PermissionDenied`，`backend/app/dependencies.py:405-416`）。
- 响应为裸 DTO（本仓既有 API 风格，无 `{success,data}` 信封）；Pydantic 使用
  `CamelModel`（内部 snake_case、JSON camelCase，`backend/app/domain/schemas.py:325-334`）。

### 响应 DTO

新增 `backend/app/domain/ops_dashboard_schemas.py`，字段如下（JSON 示例）：

```json
{
  "generatedAt": "2026-12-05T10:00:00Z",
  "window": {"hours": 24, "since": "2026-12-04T10:00:00Z", "until": "2026-12-05T10:00:00Z"},
  "severity": {"queue": "ok", "failure": "warn", "recall": "ok"},
  "queue": {
    "active": 4,
    "byState": {"QUEUED": 3, "LEASED": 1, "RUNNING": 0},
    "oldestQueuedSeconds": 95,
    "byStage": [
      {"stage": "PARSE", "kind": "FULL", "queued": 2, "leased": 1, "running": 0,
       "active": 3, "oldestQueuedSeconds": 95},
      {"stage": "INDEX", "kind": "INDEX_ONLY", "queued": 1, "leased": 0, "running": 0,
       "active": 1, "oldestQueuedSeconds": 30}
    ],
    "waitByStageKind": [
      {"stage": "PARSE", "kind": "FULL", "sampleCount": 18, "avgMs": 12000,
       "p50Ms": 9000, "p95Ms": 30000, "maxMs": 45000}
    ]
  },
  "timing": {
    "queueWait": {"sampleCount": 18, "avgMs": 12000, "p50Ms": 9000, "p95Ms": 30000, "maxMs": 45000},
    "parse":     {"sampleCount": 16, "avgMs": 82000, "p50Ms": 70000, "p95Ms": 160000, "maxMs": 210000},
    "index":     {"sampleCount": 17, "avgMs": 24000, "p50Ms": 20000, "p95Ms": 50000, "maxMs": 80000},
    "jobTotal":  {"sampleCount": 18, "avgMs": 110000, "p50Ms": 95000, "p95Ms": 200000, "maxMs": 260000},
    "endToEnd":  {"sampleCount": 18, "avgMs": 122000, "p50Ms": 104000, "p95Ms": 230000, "maxMs": 300000}
  },
  "failures": {
    "byStage": [
      {"stage": "PARSE", "kind": "FULL", "succeeded": 20, "failed": 2,
       "total": 22, "failureRate": 0.0909}
    ],
    "byErrorCode": [
      {"stage": "PARSE", "errorCode": "DOCUMENT_PIPELINE_FAILED", "count": 2}
    ],
    "runLevel": {
      "parse": [{"errorCode": "PARSE_EMPTY_CONTENT", "count": 1}],
      "index": [{"errorCode": "INDEX_RUN_STALE_SUCCEDDED", "count": 1}]
    }
  },
  "review": {
    "blocks": {"reviewed": 120, "total": 400, "rate": 0.3,
               "byStatus": {"AUTO": 280, "CONFIRMED": 100, "CORRECTED": 20}},
    "clauseCandidates": {"reviewed": 12, "total": 20, "rate": 0.6,
                         "accepted": 8, "acceptanceRate": 0.8,
                         "byStatus": {"CANDIDATE": 8, "ACCEPTED": 8,
                                      "REJECTED": 2, "MERGED": 1, "NEEDS_EVIDENCE": 1}},
    "workInstruction": {
      "graphicRelations": {"reviewed": 5, "total": 10, "rate": 0.5},
      "graphicEvidence":  {"reviewed": 3, "total": 8, "rate": 0.375},
      "workbookIssues":   {"reviewed": 2, "total": 4, "rate": 0.5}
    }
  },
  "evidence": {
    "documents": {"applicable": 10, "withAccepted": 6, "aiReady": 12, "rate": 0.6},
    "clauses": {"accepted": 8, "reviewed": 12, "rate": 0.667}
  },
  "recall": {
    "source": "retrieval_eval_run",
    "runId": 42,
    "runAt": "2026-12-05T06:00:00Z",
    "ageHours": 4.0,
    "stale": false,
    "engine": null,
    "goldenVersion": 3,
    "gitSha": "0d9f6a35",
    "caseCount": 60,
    "corpusDocCount": 40,
    "sampleCount": 56,
    "metrics": {"hitAt3": 0.98, "hitAt5": 1.0, "mrr": 0.98,
                "pageHitRate": 0.97, "negativeRejectRate": 1.0},
    "passed": true
  },
  "dataNotes": [
    {"code": "LEGACY_QUEUE_WAIT_MISSING", "count": 3}
  ]
}
```

- `timing.*` 与 `queue.waitByStageKind[]` 的统计字段统一为
  `{sampleCount, avgMs, p50Ms, p95Ms, maxMs}`；无样本时 `sampleCount=0`，其余 `null`。
- `recall` 可为 `null`；`metrics` 内单指标可为 `null`（如无负例时 `negativeRejectRate`）。
- `dataNotes[].code` 词表（前端映射 i18n，不把中文 prose 放进响应）：
  `LEGACY_QUEUE_WAIT_MISSING`、`NO_PUBLISHED_PARSE_RUN`、
  `CONTRACT_DOCS_WITHOUT_CANDIDATES`、`NO_RECALL_RUN`、`RECALL_SNAPSHOT_STALE`。

### 守卫、缓存、限流

- **admin 守卫**：路由参数 `_admin: CurrentUser = Depends(requireAdmin)`。`requireAdmin`
  自身 `Depends(getCurrentUser)`（`backend/app/dependencies.py:405-416`），因此
  `test_route_auth_guard.py` 的依赖链探测能识别为已鉴权。看板暴露队列深度、原始
  `error_code`、评测 `gitSha`，只给 admin；普通用户不需要。
- **路由注册**：`backend/app/main.py` 与 `backend/app/tests/_testapp.py` **双注册**，同
  prefix / tags / 依赖，位置紧邻 `retrieval_eval`（`main.py:740-747`、
  `_testapp.py:270-279`）。依赖沿用
  `[Depends(mustChangePasswordGuard), Depends(rateLimitDep)]`，不新增独立 limiter。
- **缓存**：模块级 TTL 缓存，`OPS_DASHBOARD_CACHE_TTL_SECONDS = 30`，key =
  `(windowHours, recallEngine)`。只缓存成功响应；`asyncio.Lock` 防缓存击穿。多进程/多副本
  各自缓存，最大陈旧 30s，对运行看板可接受。测试用 `clearOpsDashboardCache()` 清零。
- **不限流单独端点**：沿用 router 级 `rateLimitDep`。前端 30s 轮询 + 30s 缓存 ⇒ 每进程
  每窗口最多一次聚合查询。
- **性能预算**：单次 summary 在真实 PG 上 p95 < 500ms。超过则先加索引；仍超则引入
  `ops_daily_rollup` 预聚合表（见「取舍」的触发条件）。
- **只读事务**：请求开始执行
  `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY`，然后顺序跑聚合查询；
  结束后 rollback。保证同一响应内分子分母来自同一快照。

## 前端页面

### 路由、菜单、布局

- 路由：`/ops-dashboard`，在 `frontend/src/App.tsx` 的 `UsagePage` / `ServiceStatusPage`
  邻近添加（现有 `:142-143`）。
- 菜单：`section.foundation` 下新增
  `item.opsDashboard`，`sort_order=435`（`item.usage` 430 与 `item.graph` 440 之间），
  `path=/ops-dashboard`，`icon_code=dashboard`。种子见
  `backend/scripts/seed_menu_config.py:121-125`；菜单是 DB 数据，已部署环境需重跑
  `seed_menu_config`（幂等 `DO NOTHING`，`backend/scripts/seed_menu_config.py:170-210`）
  或在「菜单管理」页新增。
- 布局：`frontend/src/navigation/pageLayoutConfig.ts:15-24` 增加
  `"/ops-dashboard": "dashboard"`，复用 `dashboard.module.css` 的卡片样式与
  `MetricCard`（`frontend/src/components/common/MetricCard.tsx:1-20`）。
- 菜单可见性沿用仓内 Admin 页现状（菜单不分角色隐藏，页面/接口做 403 兜底）；本批不扩展
  菜单角色过滤，避免影响全局导航。

### 组件划分

| 文件 | 职责 |
|---|---|
| `frontend/src/pages/OpsDashboardPage.tsx` | 页面骨架：窗口选择、刷新、最后更新时间、六个面板组合、403/错误/空态 |
| `frontend/src/components/opsDashboard/useOpsDashboardPolling.ts` | 30s 轮询 + 页面隐藏暂停 + 手动刷新 + 卸载清理 |
| `frontend/src/components/opsDashboard/OpsQueueCard.tsx` | 队列活动计数、最老等待、按 stage/kind 表 |
| `frontend/src/components/opsDashboard/OpsTimingCard.tsx` | queueWait / parse / index / jobTotal / endToEnd 统计 |
| `frontend/src/components/opsDashboard/OpsFailureCard.tsx` | 按 stage 失败率 + errorCode 明细 + run 级诊断 |
| `frontend/src/components/opsDashboard/OpsReviewCard.tsx` | 解析块 / 条款候选 / 作业指导书三组复核率 |
| `frontend/src/components/opsDashboard/OpsEvidenceCard.tsx` | 文档级/条款级可用证据 + aiReady |
| `frontend/src/components/opsDashboard/OpsRecallCard.tsx` | hit@3/hit@5/MRR/pageHit/negativeReject + 快照新鲜度 + 跳转 `/retrieval-evals` |
| `frontend/src/components/opsDashboard/opsDashboardFormat.ts` | 百分比（null → 「—」）、毫秒、年龄格式化 |
| `frontend/src/api/opsDashboard.ts` | `getOpsDashboardSummary({windowHours, recallEngine})`，走 `httpClient` |
| `frontend/src/types/opsDashboard.ts` | 与 DTO 对齐的 TS 类型（字段 camelCase） |

- 顶部 4 张 `MetricCard`：活动队列、最老等待、失败率、hit@5；颜色由后端 `severity` 驱动。
- 明细表用 antd `Table size="small"`；**所有表接 `useTablePagination()`**，窗口切换时调用
  `setPage(1)`，保留用户 pageSize。规范见
  `Harness/rules/前端列表分页规范.md:13-38,85-90`；实现见
  `frontend/src/utils/useTablePagination.ts:32,46-87`。
- 不使用 ECharts：本批没有趋势序列，避免为了图表引入假数据（`RoutingMetricsPage` 的
  mock 端点 `frontend/src/pages/RoutingMetricsPage.tsx:20-29` 是反面先例）。

### 轮询 / 刷新策略

- `OPS_POLL_INTERVAL_MS = 30_000`。用 `setTimeout` 链（请求完成后再排下一次），避免慢请求
  叠加；组件卸载/窗口切换时清定时器。
- `document.visibilityState === "hidden"` 时暂停；回到 `visible` 立即拉一次并恢复。
- 手动刷新按钮：立即请求并重置 30s 计时。
- 失败时**保留上一次成功数据**，顶部显示 `Alert`；首次加载失败才显示整页错误。
- 清理语义参照 `useDocumentProcessingPolling.ts:98-102,166-168`（卸载清全部 timer），但
  间隔不同：文档进度是 1s 退避，看板是固定 30s。

### 空 / 加载 / 错误态

| 状态 | 表现 |
|---|---|
| 首次加载 | 每个 `Card loading`；顶部 `Skeleton`；不显示 0 值 |
| 窗口内无终态任务 | 比例显示「—」，表格 `Empty`，文案「窗口内无处理任务」 |
| 无评测快照 | 召回卡 `Empty`，文案「暂无检索评测快照」+ 跳转评测页 |
| 请求失败 | 保留旧数据 + `Alert type="error"` + 重试按钮 |
| 403 | `Result status="403"`，文案「需要管理员权限」 |
| 召回快照过期 | `Tag color="orange"` + `dataNotes.RECALL_SNAPSHOT_STALE` 文案 |

### i18n 双语键清单

新增顶层 `opsDashboard`，中英各一份；菜单键加在**第二个** `menu.item` 块
（`frontend/src/i18n/zh-CN.ts:163-169`、`en-US.ts:162-168`）——该文件有两个 `menu` 键，
后者生效，加到第一个块不会生效。

| 键 | 中文示例 |
|---|---|
| `menu.item.opsDashboard` | 运行看板 |
| `opsDashboard.title` | 运行看板 |
| `opsDashboard.subtitle` | 文档处理管线与检索质量 |
| `opsDashboard.window.24h` / `.7d` / `.30d` | 24 小时 / 7 天 / 30 天 |
| `opsDashboard.lastUpdated` | 数据时间：{{time}} |
| `opsDashboard.refresh` | 刷新 |
| `opsDashboard.forbidden` | 需要管理员权限 |
| `opsDashboard.empty` | 窗口内无处理任务 |
| `opsDashboard.loadFailed` | 运行数据加载失败 |
| `opsDashboard.sections.queue` / `.timing` / `.failure` / `.review` / `.evidence` / `.recall` | 队列 / 阶段耗时 / 失败 / 复核 / 可用证据 / 有效召回 |
| `opsDashboard.queue.active` / `.queued` / `.leased` / `.running` / `.oldestWait` | 活动任务 / 排队 / 已领取 / 执行中 / 最老排队 |
| `opsDashboard.queue.stage` / `.kind` | 阶段 / 任务类型 |
| `opsDashboard.timing.queueWait` / `.parse` / `.index` / `.jobTotal` / `.endToEnd` | 队列等待 / 解析 / 索引 / 任务执行 / 端到端 |
| `opsDashboard.timing.samples` / `.avg` / `.p50` / `.p95` / `.max` | 样本 / 平均 / P50 / P95 / 最大 |
| `opsDashboard.failure.rate` / `.stage` / `.errorCode` / `.succeeded` / `.failed` / `.runLevel` | 失败率 / 阶段 / 错误码 / 成功 / 失败 / 运行级诊断 |
| `opsDashboard.review.blocks` / `.clauseCandidates` / `.workInstruction` | 解析块 / 条款候选 / 作业指导书 |
| `opsDashboard.review.reviewed` / `.total` / `.rate` / `.acceptanceRate` | 已复核 / 总数 / 复核率 / 接受率 |
| `opsDashboard.review.graphicRelations` / `.graphicEvidence` / `.workbookIssues` | 图文关系 / 图形证据 / 作业问题 |
| `opsDashboard.evidence.documents` / `.clauses` / `.applicable` / `.withAccepted` / `.aiReady` | 文档级 / 条款级 / 适用文档 / 有 ACCEPTED / 可检索 |
| `opsDashboard.recall.hitAt3` / `.hitAt5` / `.mrr` / `.pageHitRate` / `.negativeRejectRate` / `.sampleCount` | 命中@3 / 命中@5 / MRR / 页命中率 / 负例拒绝率 / 样本数 |
| `opsDashboard.recall.runAt` / `.stale` / `.passed` / `.viewEval` | 评测时间 / 已过期 / 达标 / 查看评测详情 |
| `opsDashboard.notes.LEGACY_QUEUE_WAIT_MISSING` 等五个 code | 历史任务缺少领取时间等 |
| `common.refresh` / `common.totalItems` / `common.none` | 复用现有键 |

所有用户可见文案走 `t()`，不硬编码中文（`Harness/rules/国际化与多语言规范.md:19-23`）。

## 取舍与不做项

| 选项 | 决策 | 理由 | 重新评估触发 |
|---|---|---|---|
| 预聚合表 / 物化视图 | **不做** | 当前数据量（试点级文档/任务）+ 30s 缓存 + 索引足够；预聚合会引入写入耦合与额外陈旧面 | summary p95 > 2s，或 30 天 job 行 > 100 万 |
| 历史趋势快照表（日/小时 rollup） | **不做** | V0.1 只要求按阶段记录，不要求趋势图；窗口内原始行可直接聚合 | 需要 90 天趋势或跨季度对比 |
| Prometheus / Grafana / 外部 metrics | **不做** | 生产为离线 CentOS7 + docker，无现成观测栈；应用内页面零新增依赖 | 引入统一监控平台 |
| 在线实时召回率 | **不做** | 在线召回需要人工标注/抽样回放；`retrieval_eval_run` 是唯一真实测量，必须标注为快照 | 有用户反馈标注或自动相关性判定 |
| Neo4j 图谱事实证据计数 | **不做** | 5a 的 `Fact` / `EVIDENCED_BY` 正在并行开发；本批以 PG `ACCEPTED` 候选为代理 | 5a 部署并稳定后 |
| 每次 attempt / 重试退避耗时 | **不做** | 需要新增 attempt 历史表；本批只统计首次队列等待与最后一次执行耗时 | 需要定位重试放大问题时 |
| 告警推送（邮件/webhook） | **不做** | 本批是看板展示；告警通道需要额外的接收方与抑制策略 | 运维告警平台就绪 |
| LLM 费用/用量指标 | **不做** | `UsagePage.tsx` 已覆盖，重复会口径分裂 | 不需要 |
| 文档状态六态独立分布 | **不做** | 由队列 + 复核 + 失败 + `aiReady` 映射（见上表），避免与文档中心状态机漂移 | 文档中心统一状态机后 |
| 看板写操作（重试/重建/回滚） | **不做** | 写入口已在文档中心/任务 API；看板只读，降低误操作风险 | 不需要 |

## 实施切分

| 任务 | 内容 | 验收点 | 依赖 |
|---|---|---|---|
| **T1** 观测时间戳 | 迁移新增 `first_started_at` / `attempt_started_at` / `finished_at` + 索引；Worker 领取/成功/失败/重试 SQL 同步；历史回填；ORM 与迁移测试同步 | 领取写首次与本次开始；成功/终态失败写 `finished_at`；重试清空 `finished_at`；历史成功行可回填；`alembic check` 绿；`test_document_pipeline_models.py` 列集合更新 | 无 |
| **T2** 指标聚合服务 | 新增 `backend/app/services/ops_dashboard_service.py`：队列、耗时、失败、复核、证据、召回六组查询 + severity + dataNotes | 真实 PG 固定行单测：分子/分母、半开窗口、NULL 语义、百分位最小样本、legacy 缺口、stale 判定 | T1 |
| **T3** API 与契约 | `ops_dashboard.py` 路由 + `ops_dashboard_schemas.py` DTO + 30s 缓存 + admin 守卫 + `main.py`/`_testapp.py` 双注册 | 200（admin）/403（非 admin）/422（非法窗口）；缓存命中不重复查库；路由鉴权守卫测试通过；响应 camelCase 与示例一致 | T2 |
| **T4** 前端数据层 | `types/opsDashboard.ts`、`api/opsDashboard.ts`、`useOpsDashboardPolling.ts` | fake timer 下单次/轮询/卸载清理；页面隐藏暂停；失败保留旧数据；请求参数正确 | T3（可用契约并行 mock） |
| **T5** 页面与面板 | 页面/6 个卡片/格式化/i18n/菜单/路由/布局/分页 | 加载、空、错误、403、stale 五态；中英键齐全；所有表接 `useTablePagination` 且过滤切换 `setPage(1)`；菜单可见 | T4 |
| **T6** 端到端与收口 | 全链路测试 + 文档 + 变更记录 | 上传文档 → 看板出现排队/成功/失败；复核动作后复核率变化；A5 run 后召回卡显示；30 天窗口不超时 | T5 |

- T1 必须先于 T3；T4 可依据本文件契约先行，T5 依赖 T4。T1/T2 的测试按
  `Harness/rules/测试规范.md:8-10` 使用真实 PG + 完整 API 链路（服务层聚合可直测 service，
  但 API 面必须走 HTTP）。
- 覆盖率按仓库要求 ≥ 80%；聚合服务用纯函数/固定行夹具覆盖边界。

## 迁移说明

- **版本号**：不写死。实施时运行 `alembic heads` 取单头，使用当时下一个空闲
  `NNNN_ops_dashboard_job_timestamps.py`；`down_revision` = 当时 head。当前工作树 head 为
  `0194`，批 5a 计划占用 `0195`，因此本批号码必然晚于 5a，但本文件不预设数字。
- **新增列**（`document_processing_job`）：
  - `first_started_at timestamptz NULL`：首次被 Worker 领取的时间；领取 SQL 用
    `COALESCE(first_started_at, :now)` 写入。
  - `attempt_started_at timestamptz NULL`：最近一次领取时间；每次领取覆盖。
  - `finished_at timestamptz NULL`：终态（`SUCCEEDED` / 终态 `FAILED`）时间；重试回
    `QUEUED` 时清空。
- **回填**：
  - `finished_at = updated_time WHERE state IN ('SUCCEEDED','FAILED')`。
  - `first_started_at = attempt_started_at = updated_time - make_interval(secs =>
    duration_ms / 1000.0) WHERE state='SUCCEEDED' AND duration_ms IS NOT NULL`。
  - 历史 `FAILED` 行没有尝试起点，`first_started_at` 留空；看板以
    `LEGACY_QUEUE_WAIT_MISSING` 计数，不猜测。
- **新增索引**（ORM 与迁移双向一致）：
  - `document_processing_job (finished_at) WHERE finished_at IS NOT NULL`
  - `document_parse_run (created_time)`
  - `document_index_run (created_time)`
  - `contract_clause_candidate (version_id, status)`
  - `retrieval_eval_run (run_at DESC)`
  - `document_catalog (published_version_id) WHERE published_version_id IS NOT NULL`
- **不新增表**；不修改 `document_parse_run` / `document_index_run` 的既有状态机。
- **既有守卫同步**：`backend/app/tests/unit/test_document_pipeline_models.py:69-87` 断言
  job 列集合与部分唯一索引；新增列后必须扩列集合断言，但不得改动
  `uq_document_job_active_catalog` 的谓词。
- **发版顺序**：先跑迁移，再重建 backend 与 document worker（同一 compose 批次）。迁移后
  旧 Worker 若短暂运行，终态行 `finished_at` 为空；回填脚本在迁移内完成，部署后新 Worker
  统一写入。看板窗口按 `finished_at` 过滤，因此旧 Worker 的短暂窗口以「迁移完成后重启
  Worker」收口。
- **5a 隔离**：不编辑 5a 的迁移文件、模型、服务；本批只改
  `document_processing_job` 与新增看板文件。

## 风险与边界

- **job.error_code 粒度粗**：Worker 统一写 `DOCUMENT_PIPELINE_FAILED`，看板的错误码明细
  主要靠 run 级诊断；不在本批改 Worker 异常分类，避免影响既有重试语义。
- **阶段耗时样本偏成功路径**：PARSE 只统计成功且能定位 parse_run 的 FULL 任务；解析失败
  的任务进入失败率，不进入 PARSE 耗时。看板返回 `sampleCount`，不隐藏样本缺口。
- **index_run.updated_time 语义**：`WRITTEN→VERIFIED→RETIRED` 会改写 `updated_time`；
  查询排除 `RETIRED` 与 stale sweep 行，避免把清理时间算成索引耗时。
- **复核/证据是快照**：复核动作与看板刷新之间有最多 30s 缓存 + 请求间隔；看板显示
  `generatedAt`，不承诺实时。
- **召回是离线快照**：必须同时展示 `runAt` / `stale` / `passed`；禁止把 `hitAt5` 当成
  当前在线流量召回率。
- **admin-only**：普通用户 403；菜单项仍可见（沿用 Admin 页现状），不做前端角色过滤。
- **多进程缓存**：每进程独立 30s 缓存，副本间最多差 30s；对运行看板可接受，不引入 Redis。

## 关联

- V0.1 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md:27,146,158`
- A5 检索评估：`docs/superpowers/specs/2026-11-29-retrieval-eval-a5-design.md:80-115`；
  指标实现 `backend/scripts/eval/metrics.py:5-12,36-45,99-104`
- 批 5a（并行，不依赖）：`docs/superpowers/specs/2026-12-05-batch5a-multi-evidence-facts-design.md`
- 前端分页规范：`Harness/rules/前端列表分页规范.md:13-38,85-90`
- 国际化规范：`Harness/rules/国际化与多语言规范.md:19-23`
- 测试规范：`Harness/rules/测试规范.md:8-10`
- 既有页面/钩子：`frontend/src/pages/UsagePage.tsx:73-112`、
  `frontend/src/pages/ServiceStatusPage.tsx`、
  `frontend/src/components/documents/useDocumentProcessingPolling.ts:21-23,98-102,166-168`、
  `frontend/src/utils/useTablePagination.ts:32,46-87`
