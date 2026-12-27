# V1.5.2 C2 · ONT-07 设计（增量）

## 1. 交接契约（对接 C1 / C3 / C4）

- **协议版本**：`v152-int02/1.0`（C1 `Harness/changes/2026-12-27-v152-int-02/draft-contract.json`）。
- **唯一写入口**：画布编辑 → `POST /api/v1/ontology/canvas/drafts`（admin）
  → `draftChangeService.openDraft` → `knowledge_draft_change`（**不写生效表**）。
- **编辑种类 → 草稿项映射**：

| CanvasEdit.kind | 请求字段 | INT-02 草稿项 | 落库 / 性质 |
|---|---|---|---|
| `SET_PARENT` | `sourceCode`=子类，`targetCode`=新父类，可选 `baseDigest` | `CLASS / UPDATE`（`payload.parentClassName`） | 既有（首版） |
| `SET_PROPERTY_REF` | `sourceCode`=所属类，`propertyCode`，`targetCode`=新引用类 | `PROPERTY / UPDATE`（`payload.refClassName/isForeignKey`） | 既有（首版） |
| `CREATE_RELATION` | `sourceCode`=起点类，`targetCode`=终点类，`relationType` | `SEMANTIC_RELATION / CREATE`，`payload={sourceClassName,targetClassName,relationType}`，`targetId=null` | **V1.5.2 新增** |
| `DELETE_RELATION` | `sourceCode` / `targetCode` / `relationType`（三元组） | `SEMANTIC_RELATION / DELETE`，`targetId=ontology_relation.id`，`payload={}` | **V1.5.2 新增** |

- **画布校验问题码（与 ONT-09 / C1 同码族）**：
  `CYCLIC_INHERITANCE`、`MISSING_REFERENCE`、`DUPLICATE_CODE`、`STALE_REVISION`、
  `UNKNOWN_CLASS`、`UNKNOWN_PROPERTY`、`INVALID_RELATION_TYPE`、`SELF_RELATION`、
  `TARGET_NOT_FOUND`。`ONT07_EDIT_NOT_DRAFTABLE` 仅为向后兼容保留（当前路径不再产生）。
- **草稿提交错误**：
  - 开关关闭 ⇒ `409` `details.code=ONT07_DRAFT_DISABLED`；
  - 校验被拒 ⇒ `409` `details.code=ONT07_EDIT_REJECTED` + `details.issues[]`（含问题码）；
  - 阻断 ⇒ `409` `details.code=<问题码>`（如 `TARGET_NOT_FOUND`）；
  - 未批准发布 ⇒ C1 `409 details.code=DRAFT_NOT_APPROVED`（C1 负责）。
- **重读草稿**：`GET /api/v1/knowledge-drafts/{draftKey}`（登录可读，C1 端点）。
- **稳定对象键**（`ontology_object_key`，四视图与草稿项共用）：
  `class:<code>`、`relation:<source>#<type>#<target>`、`property:<class>.<prop>` 等；
  同名不同编码按 `objectKey` 区分，不按显示名。

## 2. 后端增量

### 2.1 `ontology_canvas_edit_service.py`

- `planDraft`：按编辑种类拆为短函数（`_planSetParent` / `_planPropertyRef` /
  `_planCreateRelation` / `_planDeleteRelation`），全部返回不可变 `CanvasDraftItem`。
- 新增 `EDIT_KIND_DELETE_RELATION` 与问题码 `TARGET_NOT_FOUND`；
  `_relationTriples` 按 `(source_id, target_id, relationType)` 建索引（一次查询，避免 N+1）。
- 校验：
  - `CREATE_RELATION`：端点存在、`finalizeTemplate`（继承环 / 自环 / 非法类型 / 批内重复）、
    与既有 `ontology_relation` 三元组重复、可选 `baseDigest`（源类）过期修订；
  - `DELETE_RELATION`：两端类存在、既有三元组存在（否则 `TARGET_NOT_FOUND`）、同批重复撤销 ⇒
    `DUPLICATE_CODE`、可选 `baseDigest` 与既有关系 `effectiveDigest(SEMANTIC_RELATION)` 比对
    （过期 ⇒ `STALE_REVISION`）。⚠️ 画布边当前不携带关系摘要 ⇒ UI 撤销连线不带 `baseDigest`；
    草稿打开后关系被改的并发冲突由 C1 发布期 `base_digest` 复核（`DRAFT_BASE_STALE`）兜底。
- 属性编辑对象键统一为 `propertyObjectKey(class, prop)`（与节点详情同一把键）。

### 2.2 `ontology_canvas_service.py` / `ontology_canvas.py`

- `GET /api/v1/ontology/canvas` 新增查询参数：
  - `focus`（统一对象键或类编码，空 ⇒ 全量）；
  - `depth`（`0..3`，默认 `1`）。
- 局部展开（`_applyFocus`）：按可见节点与边的无向邻接做 `depth` 跳 BFS，只返回邻域节点
  与两端都在邻域内的边；`totalNodeCount` / `totalEdgeCount` 仍保留全量规模（可核对截断）。
- 聚焦对象不在可见集合 ⇒ `409`（不静默返回全图，也不泄露「存在但不可见」）。
- 分组在邻域节点上计算（`_groups`），语义与全量一致。
- **边界说明**：邻域过滤在加载可见类 / 边之后进行 ⇒ 响应体与前端渲染显著缩小，但 3000 档
  后端查询仍接近全量（实测见 `layout-perf.csv`）；进一步按邻域下推 SQL 为后续优化项。
- **与筛选的交互**：前端在筛选 / 维度 / 仅看待维护变化或离开画布视图时清空 `focus`；
  否则后端按「筛选后可见集合」判定聚焦不存在会返回 409。

### 2.3 权限与开关

- 写面 `POST /ontology/canvas/drafts` 保持 `requireAdmin`；读面 / `POST /validate` 登录即可。
- 关闭 `ENABLE_KNOWLEDGE_DRAFT` ⇒ 写面 409 `ONT07_DRAFT_DISABLED`、零草稿行；列表 / 卡片 /
  树 / 画布 / 详情 / 校验仍 200。

## 3. 前端增量

| 文件 | 职责 |
|---|---|
| `src/utils/canvasLayout.ts` | **布局偏好纯函数**：按用户生成存储键（`ont07.canvas.layout.v1:<userId>`）、校验本地数据（非有限数 / 非对象丢弃）、确定性网格、合并偏好、不可变移动、保存/清除（存储不可用不阻断） |
| `src/components/ontology/CanvasGraphView.tsx` | SVG 画布渲染（节点 / 边 / 受影响高亮）；节点 `tabIndex=0` + `role=button` + Enter/Space 选中（键盘可操作）；`data-object-key` / `data-edge-key` 便于定位 |
| `src/components/ontology/CanvasEditPanel.tsx` | 详情面板 + 改父类 + 新增语义关系（类型 / 目标类下拉，关系类型来自 `SEMANTIC_RELATION_TYPE_OPTIONS`）+ 既有连线列表与「撤销连线」+ 待保存编辑队列（撤销 / 重做）+ 影响预览 + 草稿回执与「重新打开草稿」；**非 admin 不渲染任何写按钮** |
| `src/components/ontology/CanvasTab.tsx` | 状态与网络调用：图/列表/卡片/树/详情/校验/提交/重读；局部展开（选中节点 → `focus` + `depth=1`，可「查看全图」）；拖动节点只改本机布局偏好（保存于 `localStorage`，重置布局清除）；切换选中对象清空待保存队列（按 `objectKey`） |
| `src/api/ontologyCanvas.ts` | 新增 `getCanvasDraft(draftKey)`（`GET /knowledge-drafts/{draftKey}`）；`CanvasGraphQuery` 增加 `focus/depth` |
| `src/types/ontologyCanvas.ts` | `CanvasEditKind` 增 `DELETE_RELATION`；`CanvasDraftItem` 类型化；问题码增 `TARGET_NOT_FOUND` |
| `src/i18n/{zh-CN,en-US}.ts` | 新增画布关系 / 布局 / 展开 / 重开文案（双语键齐） |

### 3.1 布局偏好与业务变更隔离

- 布局坐标只写浏览器 `localStorage`（键含用户 id）⇒ **不同用户隔离**、**不提交为草稿 / 不写本体定义**；
- 后端任何接口都不接收节点坐标 ⇒ 结构上不可能把布局移动变成业务变更；
- 关掉 `ENABLE_KNOWLEDGE_DRAFT` 后布局偏好仍可读写（独立于草稿开关），列表与只读画布仍可阅读。

### 3.2 撤销 / 重做口径

- 前端 `pendingEdits` / `redoEdits` 内存栈：撤销把最后一条待保存编辑移入重做栈，重做移回；
- 「撤销连线」= 把既有关系转成 `DELETE_RELATION` 待保存编辑（落 C1 `SEMANTIC_RELATION / DELETE` 草稿）
  ⇒ 草稿未发布前生效版不变；不会误删其他关系（`targetId` 精确到既有关系行 id）。

## 4. 交接给下游

- **C1**：消费 `draft-contract.json` 的 `CREATE/DELETE`；画布已按其契约落草稿，未审批不生效（真实 PG 用例断言 `DRAFT_NOT_APPROVED`）。
- **C3**：画布问题码与模板预检同码族；`POST /ontology/canvas/validate` 可作消费端契约参照（拒绝样例见 `canvas-roundtrip.md`）。
- **C4**：`RELATION` 候选可复用 `CanvasEdit{CREATE_RELATION}` → `SEMANTIC_RELATION/CREATE` 映射与统一对象键。
- **B5**：新增 integration 测试文件 1 个（`test_v152_ont_07_canvas.py`）+ helper（非 `test_`，不进收集）⇒ 需重算 CI 基线；前端新增 e2e 1 个 / 单测 1 个，前端不分片。

## 5. R3 · 有效期统一裁决（承接 C1 INT-02，本包唯一主责）

- **现状口径（未签认前沿用）**：`relation_validity.VALIDITY_END_IS_INCLUSIVE=False` ⇒ 关联窗口
  **左闭右开 `[valid_from, valid_to)`**；`valid_from` 空=立即生效，`valid_to` 空=长期有效，
  两列皆空=恒有效；比较一律**绝对 UTC 时刻**；请求 `validityAt` 的 naive 输入按签署业务时区
  `Asia/Shanghai` 解释再归一到 UTC（`validity_time.parseValidityAt` / `businessDateOf`）。
  文档侧只有 `effective_date`（DATE 起点左闭）与 `status`，无结束时刻列。
- **本包改动（最小）**：画布节点详情 `GET /api/v1/ontology/canvas/classes/{code}` 新增可选
  `validityAt` 查询参数；`ontology_canvas_detail_service._knowledgeRows` 在启用时点（显式给出
  或 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 含 `canvas`）时按**同一套**口径收窄关联知识行：
  1. 关联自身窗口 / 未决候选排除：复用 `relation_access.resolveEffectiveRelations(validityAt=...)`；
  2. 文档级闸：`status == ACTIVE`、`ai_context_enabled != false`、`effective_date <= businessDateOf(validityAt)`
     （与 `document_search.filterDocumentHits` / 对象知识一致）；
  3. 响应回显 `validityAt`（UTC），便于对账。
  未给出 `validityAt` 且开关未含 `canvas` ⇒ **旧行为逐字不变**（不启用有效期过滤）。
- `knowledge/validity_time.py` 的 `VALIDITY_TIME_ENTRIES` 追加 `"canvas"`（文档 / 可选项；
  默认 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 仍为空）。**未改** `VALIDITY_END_IS_INCLUSIVE`、
  未改历史数据、未改公共判定 / 查询 / 缓存语义（未签认）。
- **五面一致性口径（`boundary-matrix.csv`）**：同一 DB 生效快照（草稿排除）下，对同一业务时点
  探测 画布（`/ontology/canvas/classes/{code}`）、查询（`/procurement/knowledge/documents/search`）、
  推荐/对象知识依据（`/object-knowledge/workbench/{code}/knowledge` 的 `basisStatus`）、
  问答（`chat_document_context.buildDocumentContextResult` 证据与上下文）、引用（同一证据
  `related_entities` 对象提示）。旧路径（不传 `validityAt`）单独记录以区分既有行为。
- **重叠**：写入口（`POST /api/v1/documents/relations` + C1 `POST /knowledge-drafts/preflight`）
  对重叠区间 409 `RELATION_VALIDITY_OVERLAP`；接续 `[t1,t2)`+`[t2,t3)` 允许。
- **草稿不生效**：`DOCUMENT_RELATION` 草稿（改窗口）未发布时五面仍按生效表旧窗口；发布前
  不改变任何读面结果。
- **未签认处置**：仅交 `boundary-matrix.csv`，旧 C02/C09 原断言保持**待验**；若业务/技术签认
  改为右闭，先按 `boundary-decision.md` 列历史影响与恢复计划，再统一调整公共判定/查询/缓存
  与矩阵重跑。
