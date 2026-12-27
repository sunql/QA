# 草稿管理与审批发布 —— 接口契约（C5 · ONT-10 对接与增量）

前缀：`/api/v1/knowledge-drafts`（`ENABLE_KNOWLEDGE_DRAFT=true` 时注册，否则 404）。响应 `Cache-Control: no-store`。
权限：读/预检 = 登录身份（`getCurrentUser`）；写/批准/驳回/撤销/发布/重放 = `requireAdmin`。
字段：JSON camelCase；ORM/Pydantic snake_case。

## 1. 现有契约（复用，未改语义）

| 请求 | 语义 |
|---|---|
| `GET /knowledge-drafts?limit=&offset=` | 列表数组（limit 默认 50 / 上限 200；offset ≥0；按草稿键倒序） |
| `GET /knowledge-drafts/{draftKey}` | 详情（完整键 URL 编码回读，不在服务端截断；超长由 1..64 校验） |
| `POST /knowledge-drafts/preflight` | 统一预检（零写入）。请求体 `items[1..200]`：**只映射 `kind/operation/targetId/payload/baseDigest`**，不提交整份读取信封；响应 `{protocolVersion, ok, issues[{code,message,severity,field,fixHint,itemOrder,targetKind,details}]}` |
| `POST /knowledge-drafts/{draftKey}/approve` | 批准（无业务请求体）：把当前候选摘要绑定到每项；不激活 |
| `POST /knowledge-drafts/{draftKey}/reject` | 驳回（无业务请求体）：保留历史，不删除；不假造已持久化意见字段 |
| `POST /knowledge-drafts/{draftKey}/revoke` | 整批撤销（无业务请求体）：置 `REVOKED`，保留历史；不影响其他 draftKey；幂等；已发布 409 `DRAFT_ALREADY_PUBLISHED`；发布中 409 `DRAFT_PUBLISH_BUSY` |
| `POST /knowledge-drafts/{draftKey}/publish` | 显式发布：`{"version":"1..32字符"}`；响应 `DraftPublishRead{draftKey,releaseId,version,manifestHash,previousReleaseId,projections[{target,status,...}]}`；未批准 409 `DRAFT_NOT_APPROVED`；摘要过期 409 `DRAFT_APPROVAL_STALE`；基线陈旧 409 `DRAFT_BASE_STALE`；基线漂移 409 `DRAFT_BASELINE_DRIFTED`；影响阻断 409 `DRAFT_IMPACT_BLOCKED`；已撤销 409 `DRAFT_REVOKED`；发布占用 409 `DRAFT_PUBLISH_BUSY`；撤销 409 `DRAFT_ALREADY_PUBLISHED` |
| `GET /knowledge-drafts/releases/{releaseId}/projections` | 四目标投影状态（`PENDING/OK/FAILED` + `attempts/lastError/sourceDigest/objectKeys`） |
| `POST /knowledge-drafts/releases/{releaseId}/projections/replay` | `{"targets":[...]}`；**空数组/省略在后端=全部目标** ⇒ 页面未选目标禁止提交且客户端直接拒绝空目标；未知目标 422 |

## 2. C5 增量（单独提交 `ad3746d2`，交 C1 复核）

### 2.1 `DraftRead` 新增字段（全部可空/有默认值 ⇒ 只增不改，旧 JSON 仍通过 `extra="forbid"` 严格校验）

| 字段 | 类型 | 语义 |
|---|---|---|
| `releaseId` | `int \| null` | **发布产物归属**（`knowledge_draft_change.release_id`）。组内全空 ⇒ `null`（历史未记录）；全部等于同一非空值 ⇒ 该值；**混有空值或多值 ⇒ `null` 且 `releaseIdConflict=true` + 服务端告警，不自动选最大值、不回退 `baseReleaseId`** |
| `releaseIdConflict` | `bool`（默认 false） | 组内发布归属不一致告警 |
| `createdTime` | `datetime \| null` | 组内最早 `created_time`（真实记录） |
| `sourceType` | `"AI_MODELING" \| "TEMPLATE_IMPORT" \| null` | 只认**真实记录**：`modeling_candidate.draft_ref == draftKey` ⇒ `AI_MODELING`；`audit_log(entity_type=ONTOLOGY_IMPORT, action=CREATE, after_json.draftKey)` ⇒ `TEMPLATE_IMPORT`；无记录 ⇒ `null`（**不依据键前缀推断**；画布草稿目前无来源记录 ⇒ 缺口，见 §4） |
| `sourceRef` | `string \| null` | 建模：`candidate:<id>`；模板：`previewDigest`（缺失时 `audit:<id>`） |

原有字段（`draftKey/status/baseReleaseId/createdBy/items` 及 item 字段）类型与含义均不变。严格消费者验证：`DraftRead.model_validate(旧 JSON 无新键)` 通过；新增字段在 asJson 输出。

### 2.2 列表可选精确过滤

`GET /knowledge-drafts?releaseId=<int≥1>&limit=&offset=`

- 只返回「组内**全部行**都有 `release_id` 且唯一值等于 `releaseId`」的草稿组（与 `DraftRead.releaseId` 口径一致；冲突组不命中）；
- **先过滤再分页**：`GROUP BY draft_key HAVING count(id)=count(release_id) AND count(distinct release_id)=1 AND min(release_id)=:releaseId` 在 `ORDER BY draft_key DESC LIMIT/OFFSET` 之前；
- 不传 `releaseId` 时与原行为逐条一致（仍按草稿键倒序、数组）。

### 2.3 预检排除自身批次

`POST /knowledge-drafts/preflight?draftKey=<既有草稿键>`

- `draftKey` 可选；仅把它传给 `analyzeDraftBatch(..., excludeDraftKey=...)`，用于**排除该草稿自身**的未发布类占用，避免对既有草稿重新预检时误报 `CROSS_DOMAIN_REFERENCE`；
- **不关闭**全局/跨批冲突校验：不带 `draftKey` 仍报；带 `draftKey` 时**其他批次**占用照样报；
- 请求体/响应结构不变；预检仍零写入。

### 2.4 发布占用中驳回守卫

`POST /{draftKey}/reject`：若组内任一项 `status=PUBLISHING` ⇒ 409 `details.code=DRAFT_PUBLISH_BUSY`（与 `revokeDraft`/重复 `publishDraft` 同码；消息 `MSG_DRAFT_PUBLISH_BUSY`）。此前驳回仅拦 `PUBLISHED/REVOKED`，会打断发布事务。

## 3. 前端契约要点（`frontend/src/api/knowledgeDrafts.ts`）

- `listKnowledgeDrafts({limit, offset, releaseId?, signal?, silentErrors?})`；
- `getDraft(draftKey, {signal?, silentErrors?})`（旧导出 `getKnowledgeDraft` / `getCanvasDraft` 委托兼容：分别保留 `{silentErrors:true}` 与单参数 GET 形态）；
- `preflightDraftItems(items, draftKey?, options?)`：把每项裁剪为 `kind/operation/targetId/payload/baseDigest` 五键；`draftKey` 走 query；
- `approveDraft/rejectDraft/revokeDraft(draftKey)`、`publishDraft(draftKey, version)`；
- `listDraftProjections(releaseId, {signal?, silentErrors?})`；
- `replayDraftProjections(releaseId, targets, options?)`：去重；空数组直接抛错「未选目标禁止提交」；
- 链接：`buildDraftManagementPath(key)` = `/ontology?tab=drafts&draftKey=<encodeURIComponent(key)>`；`buildSemanticReleasePath(id)` = `/semantic-release?releaseId=<id>`；
- `isKnowledgeDraftKey(v)`：拒绝非字符串/空/超 64/首尾空白、纯数字（候选号/术语号）、含 `:` 或 `@`、`rule|term|candidate` 前缀引用。

## 4. 已知缺口（不伪造；待 C1/业务裁决是否补字段）

| 缺口 | 现状 | 页面处置 |
|---|---|---|
| 画布来源记录 | 画布 `POST /ontology/canvas/drafts` 未写来源审计/候选记录 | 来源显示「来源未记录」，不按键前缀推断 |
| 审批/驳回时间 `reviewedAt` | `knowledge_draft_change` 无该列；仅 `reviewed_by` 与 `published_at` | 页面显示操作者 + 「审批时间未保存（后端无该字段）」 |
| 变更前原文 | 读模型只有 `baseDigest/baseReleaseId` | 显示基线摘要 + 说明；新增项显示「无变更前」；缺摘要显示「不可比」 |
| 影响面预检 | `assessReleaseImpact` 只在发布时执行 | 明示「未知／待核；预检成功≠影响分析通过」；409 `DRAFT_IMPACT_BLOCKED` 原因照实展示 |
| 发布回执的 version/manifestHash（回读恢复态） | 超时后仅能按 `draftKey` 回读 `DraftRead` 得到 `releaseId` | 回执标「已确认发布成功」，版本号/摘要提示到语义发布管理详情查看（不伪造） |
| 全量状态/来源筛选 | 列表接口只支持 `releaseId` 过滤；无 status/source 过滤与 total | 前端「当前页筛选」显式标注；服务端翻页不展示伪总数；精确查键走详情端点 |
