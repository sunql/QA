# A03.01 绑定链地图（结论 → 执行步骤 → SQL 结果引用 → 资产与文档版本）

> 来源：A03 线派出的「Map A03.01 binding chain」子 agent 探查结果（2026-12-20）。
> 该 agent 随后被停，工作区未产生改动；本文件把探查结论固化，避免重复探索、避免结论随上下文丢失。
> **性质：只读探查结论**，未改任何代码；A03 复工后应据此补接线并补证据。

## 1. `backend/app/services/claim_evidence_service.py`（结论↔证据多对多）

- `bindClaimEvidence(session, *, claimId, evidenceId, role, executionId=None, stepId=None) -> BindingResult`（`:111`）
- `buildClaimMap(session, *, executionId, stepId=None) -> list[dict]`（`:283`），契约常量 `CLAIM_MAP_CONTRACT = "claim-map-v1"`（`:280`）
- 角色与来源类型约束（`:57`–`:88`）：`SUPPORTS`（任意来源）/ `QUANTIFIES`（仅 `SQL_QUERY`、`METRIC_RESULT`）/ `DERIVED_FROM`（仅 `WIKI_PAGE`，且要求 `evidence.source_id == claim.page_id` 且 `evidence.content_hash` 非空）
- 拒绝原因码 7 个（`:85`–`:91`）：`CLAIM_NOT_FOUND` / `EVIDENCE_NOT_FOUND` / `UNKNOWN_ROLE` / `ROLE_SOURCE_INCOMPATIBLE` / `CROSS_PAGE_REFERENCE` / `UNVERIFIABLE_ORIGIN` / `ROLE_CONFLICT`
- 幂等：同一 (claim, evidence) ⇒ 返回既有行 `created=False`；**同一对换 role ⇒ `ROLE_CONFLICT`**（不静默返回）
- 绑定行写 `execution_id` / `step_id`（`wiki_models.py:399` / `:402`，均可空，另有部分索引 `ix_claim_evidence_execution_id`）

## 2. `backend/app/services/evidence_record_service.py`（SQL / METRIC 两条证据管道）

- ContextVars：`_currentChatSessionId`（`:52`）、`_currentChatUserId`（`:72`）
- `peekStepId()`（`:92`）读 `ExecutionContext.stepId`；无上下文 ⇒ `None`（unknown）
- `computeResultHash(rows)`（`:105`）= `sha256(json.dumps(rows, sort_keys=True, default=str))` ⇒ **口径固定，改动即作废全部历史 hash**
- `scheduleSqlQueryEvidence`（`:166`）在**调用方上下文同步执行**，读 `currentChatSessionId()` / `peekExecution()` / `peekStepId()` 后 `asyncio.create_task(_persistBestEffort(...))`；shadow 模式只记 `persist.suppressed`、**不写业务表**；异常只 warning，**永不影响查询**
- SQL payload 六键（`:115`）：`sql`（**原文**）/ `params`（**恒 `{}`**）/ `result_hash` / `row_count` / `execution_time_ms` / `datasource_id`；**结果行不入 payload**
- METRIC payload 十一键（`:299`）多 `metric_version` / `metric_revision`
- `_persistBestEffort`（`:224`）：`TypeError`（落库签名不匹配）单独记 ERROR「签名不匹配」（`:245`–`:257`，2026-12-17 A03.01 加 `stepId` 时补的）；其余异常只 warning
- 入口点：`backend/app/infrastructure/business_db_pool.py:435` 的 `_recordEvidenceAfterSuccess` ⇒ **只在查询成功后**记录

## 3. 执行号 / 步骤号（A02 的 `execution_context.py` 是唯一真源）

- `ExecutionContext` frozen dataclass（`:170`–`:213`），含 `executionId` / `parentExecutionId` / **`stepId`** / `entry` / `routeMode` / `permissionVersion` / `policyFingerprint` / `cancelSignal` / `evidenceCollector` / `attempt` / `attemptKey` / `stage` / `shared`
- 路由模式 env（`:32`–`:79`）：`V13_A02_CHAT_SYNC_MODE` / `..._CHAT_STREAM_MODE` / `..._AGENT_MODE` / `..._API_MODE` / `..._INTERNAL_MODE`；值 `legacy|shadow|candidate`，**默认 legacy**
- `updateExecutionContext(**changes)`（`:286`）是**设置 stepId 的唯一途径**
- `execution_recorder.py`：`beginExecution`（`:96`，**每轮新号**，重试复用同号）/ `currentOrNewExecution`（`:131`）/ `peekExecution`（`:119`）/ `recordExecution`（`:64`，旧号变 `parentExecutionId`）
- ⚠️ **stepId 无计数器**，是字符串；**生产侧只有 Agent 编排 runner 会设**：`agent_orchestration_runner.py:349/372/457/668`（`updateExecutionContext(stepId=str(agent_orchestration_step.id))`）⇒ **plan 步与 tool 步是不同 id**
- ⚠️ **chat 多步走的是另一套机制**（`chat_multistep.py:899`–`:919` 的 `stepDependencyId` / `stepDependencyScope` / `peekStepDecision` + `multi_step_step.id` / `step_index`）⇒ **chat 多步的 SQL 证据 `step_id` 恒 NULL**

## 4. `backend/app/services/document_evidence_service.py`（证据信封 v1）

- 契约 `EVIDENCE_ENVELOPE_CONTRACT = "evidence-envelope-v1"`（`:76`）；`buildDocumentEvidenceEnvelope`（`:233`）四必答：`asset` / `version` / `segment` / `original`，`locator` 为兄弟键
- 坐标系 `COORD_SYSTEM_PDF_NORMALIZED = "normalized-0-1-top-left"`（`:82`）
- locator 五种（`:84`–`:88`）：`pdf` / `excel` / `excelImage` / `image` / `text`；`buildBlockLocator`（`:115`）按 block 自身形状分发；`buildGraphicLocator`（`:162`）出 Excel 图形锚点
- `resolveLocatorForBlocks`（`:186`）**只读该版本的块**（parse-run 作用域）+ 并入该版本 `graphic_evidence`；**miss ⇒ `{}`（unknown），绝不回落「第一页」**
- `resolveEvidenceTarget`（`:304`）是**纯函数**（`:290`）读证据行自身 ⇒ **快照语义**（版本行删掉后仍指原原件）；`original_pointer` 空但有 `versionId` 时**一次性**从 `document_version.source_key` 回填（`:313`–`:331`）
- `persistDocumentEvidence`（`:335`）写 `Evidence(source_type="DOCUMENT", asset_id, version_id, segment_id, original_pointer, locator, content_hash, payload={"envelope":...})`；**自身不幂等**，去重交给 `bindClaimEvidence` 的「同一对一次」语义

## 5. `backend/app/api/v1/evidences.py`（4 个端点）

| 方法 | 路径 | 要点 |
|---|---|---|
| GET | `/api/v1/evidences/by-session/{sid}` | **必须注册在 `/{evidence_id}` 之前**（`:71`）；`limit` 1..200（默认 50） |
| GET | `/api/v1/evidences` | 过滤器 `session_id` / `claim_id` / `source_type ∈ {DOCUMENT, SQL_QUERY, METRIC_RESULT}`；无 `session_id` 时非 admin 只能看自己的会话或 `session_id IS NULL` |
| GET | `/api/v1/evidences/{evidence_id}` | 缺失 404；有 `session_id` ⇒ 归属校验；**已撤权证据 ⇒ 404** |
| GET | `/api/v1/evidences/{evidence_id}/target` | **仅 DOCUMENT**（否则 404）；403（分类闸）/ 404（版本行已不在该文档）/ **200 + `status="no_version"`**（无版本维度，**绝不回落当前版本**） |

## 6. 前端渲染链

**A. 文档问答（真正渲染引用与版本的链）**
```
DocumentsPage.tsx:985 → DocumentQaPanel → DocumentQaHistoryPanel
  ├─ DocumentQaMessageList.tsx:45   renderWithCitations（拆 "[n]" → <sup data-cite> → scrollIntoView）
  └─ DocumentQaCitationList.tsx:118  引用卡
       ├─ buildLocationSubtitle()（"第 N 页 · 章节名"）
       ├─ useCitationImages（:44）
       └─ openCitationSource()（:140）两条分支
```
⚠️ **前端完全不调 `/api/v1/evidences*`** —— 版本维度**搭 SSE 的 `citations` 帧**：
`api/document.ts:862` → `chatStore.ts:1162`（打补丁到消息）→ `chatStore.ts:227` 走 `asDocQaCitations`；
契约 `utils/citationContract.ts:38/81`（五个必填 + 六个可选锚点字段）；生产端 `citation_anchor.py:80 buildCitationAnchor`（v1 检索 ⇒ `versionId=None`、`blockIds=[]`）。
点击原件：可高亮（Office/TXT/MD/HTML）⇒ `/preview?...&versionId=..#blk-*`；PDF/图片 ⇒ `/source?documentId&inline&versionId`（`BLOB_REVOKE_DELAY_MS = 60_000`）。
版本徽标：`versionId != null` ⇒ 「版本 N」；`null` ⇒ **橙色「版本未知」**（v1 检索不许把最新版当被引原件）。

**B. Wiki 问答**：平行链（`WikiChatMessageList` / `WikiChatCitationList`），**无版本钉住**。

**C. 主 chat：引用被收到但从不渲染** —— `MessageItem.tsx`（409 行）**零 `citations` 引用**；`ChatMessage.citations` 存在（`types/chat.ts:389`）且被 `chatStore.ts:1162` 填充，但气泡里不显示；唯一露出执行侧产物的是 `SqlPreview`（`message.sql`）。

**D. 结论↔证据的唯一前端视图**：`WikiClaimsPanel.tsx:38` —— 证据列只显示 `Evidence.claim_id`（旧单 FK），**不展示** `claim_evidence.role`、`execution_id`、`step_id`、`asset_id`、`version_id`、`segment_id`、`original_pointer`、`locator`。

## 7. 四条「生产上不可达」的结论（★ 本次最重要的产出）

| 符号 | 生产调用方 |
|---|---|
| `bindClaimEvidence` | **无**（仅 `test_p103_v13_a03_claim_map.py`） |
| `buildClaimMap` | **无** |
| `persistDocumentEvidence` | **无**（仅 `test_p103_v13_a03_evidence_envelope.py`） |
| `resolveLocatorForBlocks` | **无** |
| `GET /api/v1/evidences/{id}/target` | 前端**零引用** |

⇒ **V1.3 #234 交付的「证据信封 + 结论绑定 + 定位符」整套机制，生产链路上没有任何一环被接上**，只在测试里成立。

## 8. 另外三个真问题

1. **chat 多步证据 `step_id` 恒 NULL**（只有 Agent 编排 runner 会设 stepId）。
2. **`bindClaimEvidence` 的 docstring 夸大**：写着「缺省时从当前执行上下文取」，**实现默认 None**（NULL = unknown）。
3. **证据 payload 存完整 SQL 原文，但 `params` 恒 `{}`、结果行不存（只存 hash）** ⇒ 参数化查询的**参数值不进证据**（敏感值不泄漏，但可复核性打折）。
