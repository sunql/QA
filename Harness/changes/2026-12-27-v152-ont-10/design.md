# V1.5.2 C5 · ONT-10 —— design

## 1. 三个误判（§Δ）的落点

| 误判 | 设计与代码落点 |
|---|---|
| **批准 ≠ 生效** | 状态文案 `APPROVED = 已批准、待发布`，并给出提示「必须另行确认发布；内容/基线变化旧批准失效」；发布按钮仅 APPROVED 可用；批准后 `ACTIVE` 不变（复用 C1 既有状态机，不新增审批流/待办） |
| **基线 ≠ 结果版本** | `DraftRead.baseReleaseId`（创建时基线）与 `DraftRead.releaseId`（发布产物）**分栏**；`releaseId` 只取 `knowledge_draft_change.release_id` 组内一致真实值，历史空显示「未记录」，冲突告警不选最大值；**绝不**用 `baseReleaseId` / 最新版本 / 时间最近版本替代 |
| **已发布 ≠ 投影全部成功** | 权威版本（`releaseId`）、状态（是否 `PUBLISHED`）与四项投影（`DOCUMENT_RELATION/SEMANTIC_RELATION/GRAPH/VECTOR`）分栏；发布回执只作首屏占位，随后 `GET /releases/{id}/projections` 回读；失败/缺项单列；重放只提交**选中目标**（空目标客户端直接拒绝，避免后端「省略=全部」） |

## 2. 后端增量（单独提交 `ad3746d2`，交 C1 复核）

改动文件：

- `backend/app/services/knowledge/draft_change_service.py`
  - `DraftGroupView` 新增 `releaseId / releaseIdConflict / createdTime / sourceType / sourceRef`；
  - `_resolveReleaseId(rows)`：全空 ⇒ `(None, False)`；全部同一非空值 ⇒ `(v, False)`；混有空值或多值 ⇒ `(None, True)` + `logger.warning`；
  - `resolveDraftSources(session, keys)`：只读 `modeling_candidate.draft_ref` 与 `audit_log(entity_type='ONTOLOGY_IMPORT', action='CREATE', after_json->>'draftKey')`；批量查询避免 N+1 来源查询；
  - `listDrafts(..., releaseId=None)`：`HAVING count(id)=count(release_id) AND count(distinct release_id)=1 AND min(release_id)=:releaseId` ⇒ **先过滤再 LIMIT/OFFSET**；
  - `rejectDraft`：先判 `PUBLISHING` ⇒ 409 `DRAFT_PUBLISH_BUSY`（与 `revokeDraft`/`publishDraft` 同码）。
- `backend/app/schemas/knowledge_draft.py`：`DraftRead` 新增字段全部有默认值/可空 ⇒ 旧 JSON 仍通过 `extra="forbid"` 严格校验；响应只增量。
- `backend/app/api/v1/knowledge_drafts.py`：`GET /knowledge-drafts` 新增 `releaseId` 可选 Query（`ge=1`）；`POST /preflight` 新增可选 `draftKey` Query；路由集合与权限不变（`no-store` 保留）。
- `backend/app/services/knowledge/draft_preflight.py`：`preflightItems(..., excludeDraftKey=None)` 透传给 `analyzeDraftBatch`；**不关闭**批间冲突校验。

**不做什么**：不新建草稿表/审批流/第二条发布事务；不改有效期规则（左闭右开沿用 C1/ONT-03）；不改模板向导/发布/灰度/决策表；不复制评测执行器；不修改迁移与开关默认值。

## 3. 前端设计

### 3.1 客户端与链接

| 文件 | 职责 |
|---|---|
| `frontend/src/api/knowledgeDrafts.ts`（新增） | 统一客户端：list/get/preflight/approve/reject/revoke/publish/projections/replay；`preflightDraftItems` 只映射 `kind/operation/targetId/payload/baseDigest`；`replayDraftProjections` 拒绝空目标并去重；`getKnowledgeDraft` 旧导出兼容 |
| `frontend/src/api/ontologyModeling.ts` | `KnowledgeDraftItem/Group` 类型收敛到统一客户端（re-export）；`getKnowledgeDraft` 委托（保持 `silentErrors:true` 调用形态） |
| `frontend/src/api/ontologyCanvas.ts` | `getCanvasDraft` 委托统一客户端（保持单参数 GET 契约测试形态） |
| `frontend/src/utils/draftLinks.ts`（新增） | `isKnowledgeDraftKey`（拒绝 `rule:`/`term:`/`candidate:`/含 `:` `@`/纯数字/超长/空白）；`buildDraftManagementPath` `/ontology?tab=drafts&draftKey=<编码键>`；`buildSemanticReleasePath` `/semantic-release?releaseId=<id>` |
| `frontend/src/components/AppNavLink.tsx`（新增） | Router 内用 SPA `<Link>`，不在 Router 内退化 `<a>`（兼容既有页面测试不被强制包 Router） |

### 3.2 草稿管理页签

- `pages/OntologyPage.tsx`：`Tabs` 改受控 `activeKey`（`?tab=`，非法值回落 `class`，默认仍 `class`，保留 `classId` 参数）；新增 `drafts` 页签；离开 drafts 清 `draftKey`。
- `components/ontology/drafts/DraftManagementTab.tsx`：顶部说明（干什么/几步/副作用边界）；列表列：键（code+Tooltip 完整）、可核实来源、提交人、变更统计、状态（中文+原码）、创建时基线、发布版本、允许操作、查看；精确查键（`GET /{draftKey}`）；状态/来源**当前页筛选**并显式标注；**服务端翻页**（`useTablePagination()` 仅用其 `state/setPage`，自绘上一页/下一页，页长≠总数，到末页提示；表格 `pagination={false}` 避免硬编码分页）；错误分开呈现：关闭(404)/无权(403)/网络重试/错误 + 空态/筛选空态。
- `components/ontology/drafts/DraftDetailDrawer.tsx`：
  - 打开/切换草稿用 `AbortController` + 序号丢弃迟到回执；深链独立加载；
  - 每个写动作前 `getDraft` 重取详情（状态变化 ⇒ 409 提示并刷新）；批准/驳回/撤销 Popconfirm 二次确认（取消不写入；文案写明影响整个 `draftKey`）；
  - 发布确认框（`DraftPublishModal.tsx`）：列草稿键、基线、变更数、版本号输入（1～32 前端校验禁用）、预检问题、影响与风险提示；提交前重取详情核对状态；`publishBusy` 防重复点击；成功展示回执（`draftKey/releaseId/version/manifestHash/previousReleaseId/projections`）并回读投影；
  - 超时/断网/5xx：**不自动重发**，先按 `draftKey` 回读：已 `PUBLISHED` 且有 `releaseId` ⇒ 展示真实归属回执；否则显示「结果未确认 + 剩余手动刷新 3 次」，仅手动刷新；
  - 403 ⇒ 清受限内容（`draft=null`、清预检/回执）；409 ⇒ 保留现场 + 「刷新详情」；422 ⇒ 显示字段；错误可展开原码/HTTP 状态；
  - 状态机按钮可用性与禁用原因按任务书表（DRAFT/APPROVED/PUBLISHING/PUBLISHED/REJECTED/REVOKED）；普通用户**不渲染**写按钮；
  - 不伪造：审批时间未保存、变更前原文仅有摘要、影响面仅发布时核验 — 均如实说明。
- `components/ontology/drafts/DraftChangesPanel.tsx`：按 CLASS/PROPERTY/DOCUMENT_RELATION/SEMANTIC_RELATION 分组；操作中文+原码；删除突出标记（组内告警 + 红色文本/标签）；缺基线「不可比」；预检问题按 itemOrder/field/code/message/fixHint 定位。
- `components/ontology/drafts/DraftProjectionsPanel.tsx`：固定四目标顺序 + 缺项单列 `MISSING`；错误脱敏（`sanitizeProjectionError`：凭据模式掩盖 + 160 字截断）；复选框只选目标，未选禁用提交 + 客户端拒空；Popconfirm 确认；重放后合并回显；`releaseId` 变化 `AbortController.abort()` + 序号防旧回执覆盖；非 admin 只读。
- `components/ontology/drafts/draftLabels.ts`：枚举 i18n 键、分组、允许操作、错误提取（422 field）、脱敏。

### 3.3 三来源入口

| 来源 | 改动点 | 行为 |
|---|---|---|
| AI 建模 | `pages/discovery/ModelingPanel.tsx`：接受/修改后接受成功回执 `draftRef` 经 `isKnowledgeDraftKey` 校验后显示「前往草稿管理」；`modelingCandidateDetail.tsx` 保留「查看草稿」+ 新增管理链接；非草稿引用（`rule:` 等）隐藏草稿入口并提示走对应审阅 |
| 画布 | `components/ontology/CanvasEditPanel.tsx`：保存成功草稿提示中加「前往草稿管理」 |
| 模板 | `components/ontology/OntologyImportPanels.tsx`：`ApplyResultPanel` 在真实 `draftKey` 可点时显示「前往草稿管理」；仅预检/失败不渲染结果面板 ⇒ 无链接 |

### 3.4 语义发布管理

`pages/SemanticReleasePage.tsx`：
- `?releaseId=` 深链：mount 即按 id 拉详情+校验（不依赖列表页）；打开详情同步 URL；关闭移除参数；
- 详情抽屉新增「来源草稿」：`listKnowledgeDrafts({ releaseId: detail.id, limit: 200, silentErrors: true })`（只读、`AbortController`），命中显示草稿链接；空 ⇒ 准确空态；多条 ⇒ 告警不自动挑选；失败显示原因；**不调用**语义快照创建/校验/激活/归档/回滚；
- 列表/详情 403/404 明确说明（无权限 / `ENABLE_SEMANTIC_RELEASE` 关闭 / 网络重试）。

## 4. 并发与状态保护（后端）

现有 `publishDraft` 在事务中把草稿置 `PUBLISHING` 并提交占位后才做切换；此前 `rejectDraft` 未拦 `PUBLISHING`。本轮补 `rejectDraft` 显式 409 `DRAFT_PUBLISH_BUSY`（与 `revokeDraft`/`publishDraft` 一致）。测试用 `asyncio.Event` 在 `semanticReleaseService.createDraftFromManifest` 处制造**真实同步点**（非固定等待），分别用独立 AsyncClient（独立 DB 会话事务）发驳回/撤销/重复发布，三者均 409；释放后发布成功且仅一个 ACTIVE。前端不依赖按钮防重（提交前重取状态、busy 禁用，服务端为最终裁断）。

## 5. 复用与边界

- 复用 C1 草稿事务/审批/发布/投影服务与 ONT-03 基线漂移/影响面/差异/阻断原因；复用 C2/C3/C4 回执 `draftKey`。
- 不修改 A4 应用向导、语义发布写状态机、模板/画布编辑逻辑、评测执行器、反馈平台、CI 阈值。
- 待 C1 复核的增量仅：DraftRead 新增读字段、列表 `releaseId` 过滤、预检 `?draftKey=` 排除自身、`rejectDraft` PUBLISHING 守卫（均在 `ad3746d2` 单独提交）。
