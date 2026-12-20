# ONT-04 · C4 / C5 契约对照（V1.4）

> 口径：共用契约由**提供方**维护，消费方不得自建第二份权威表。本文件只记录
> ONT-04 的消费映射与**真实阻塞**，不宣称 C4 已交付。

## 1. C4（P1-04 受控查询）—— **未交付（真实阻塞）**

| C4 输入/输出项 | ONT-04 期望消费点 | 当前实现（本包） | 状态 |
|---|---|---|---|
| `objectCode` | 对象工作台 code | 路径参数 `code`，复用 `business_object` / `ontology_class` | 已实现（legacy 路径） |
| `orgCodes` / 组织 | 服务端确定主体/组织/允许来源 | `orgCodes` 过滤 + P0-01 资产行谓词（`ORG_CODE IN (...)`）；绑定缺组织键 ⇒ `UNAVAILABLE(BINDING_MISSING_ORG_KEY)` | 已实现（fail-closed）；**上游 C4 未交付** |
| `conditions`（过滤） | 条件下钻与指标解释共用 | 支持 `supplierKeys` / `materialKeys` / `dateFrom` / `dateTo` / `overdueOnly` / `minOverdueDays` | 部分（仅采购待交付对象） |
| `grain`（粒度） | 指标解释展示粒度 | 从 `kpi_catalog.grain` 原样回显；**不是** C4 编译结果 | 仅展示（阻塞：C4） |
| `unit`（单位） | 不跨单位加总 | 从 `kpi_catalog.unit` 原样回显；跨单位加总校验待 C4 | 部分（阻塞：C4） |
| `timeWindow`（时间） | 固定/语义时间 | 服务端注入 `_today()`（测试固定 2026-12-14），左闭右开窗口 | 已实现（legacy） |
| `pagination`（分页） | 稳定分页 / 恢复位置 | `offset/limit` + `resume.nextOffset` + `filters`；行键 `org:po:line` 稳定排序 | 已实现 |
| `instanceRef`（实例引用） | 下钻到实例行 | 行键 `rowKey = org:poNo:poLine`；`drilldownPath` 指向实例端点 | 已实现（逻辑键） |
| `semanticVersion`（语义版本） | 指标版本溯源 | **`semanticVersion=null`**，`c4.available=false`、`reason=C4_NOT_DELIVERED`、`requiredContract` 列明缺口 | **真实阻塞（P1-04）** |
| 编译后结果集（分页/过滤/聚合服务端裁决） | 指标解释 / 实例列表 | 当前由本包 `object_instance_query.py`（SQL 构形）+ P0-01 执行守卫代算，响应 `source=LEGACY_PENDING_DELIVERY_QUERY` | **临时 legacy 口径；C4 交付后由 C4 替换** |

### 已登记的真实阻塞

1. **P1-04 C4 未开工/未交付** ⇒ T04 无法消费 C4 的结果、粒度、语义版本与受控条件；
   T07 联合验收（含换版 / 同权对账 / 与 03 合练）无法执行。
2. **生产 THBI 绑定缺组织键 / 状态键**：既有 `pending_delivery_query` 按
   `PO_NO + PO_LINE_NO` 聚合收货且无关闭状态过滤 → 跨组织同号（D1/D5）会串单、
   已关闭行（D7）会混入。本包新端点**要求**绑定同时提供组织键与状态键，缺一即
   返回 `UNAVAILABLE`（保持歧义数据不可操作），并交 P1-04 / 采购查询服务修复；
   **不得**用前端去重或修改预期迁就。
3. **Oracle 真实源未联调**：本机隔离环境用真实 PostgreSQL + 独立 `thbi` schema
   作为业务源替身（真实 asyncpg + 真实只读事务 + 真实执行守卫）；Oracle 现役
   实例（THBI）不可达，Oracle 方言分支只做 SQL 构形/方言单测 ⇒ 待采购/环境负责人
   提供只读通道后复跑。
4. **冲销语义**：本包以负数量收货行（净收货 = SUM）验证 D6；若生产源以独立的
   冲销标志列表达，当前绑定无法表示 ⇒ 同属上一条「登记差异，保持不可操作」。
5. **关闭状态字面量**：按 `CLOSED/CLOSE/CANCELLED/CANCELED/已关闭`（大写归一）
   排除；若生产字典值不同，需在绑定/字典层统一（不猜）。

## 2. C5（P1-02/03 + P1-05 证据与关联）—— 可复用，部分字段受上游约束

| C5 项 | 提供方 / 现有实现 | ONT-04 消费方式 | 状态 |
|---|---|---|---|
| 有效关联（审核 + 有效期） | P1-05 `resolveEffectiveRelations` / `listAuthorizedRelations` | `GET /workbench/{code}/knowledge` 的 `formal`：排除文档缺失 + 同三元组未决候选，按对象权限 ∩ 文档密级/AI 上下文收窄 | 已复用 |
| 候选（未审/已拒/已接受） | `document_entity_relation_candidate` | `candidates` 区单列（含 `reviewHref=/admin/document-relations-review?candidateId=`、`blocksFormal`）；**不参与正式判断** | 已复用 |
| 关联有效期 | P1-05 已知缺口（关系表无 `valid_from/valid_to` 列） | 以文档 `status` / `effective_date` / 已发布版本推导 `EXPIRED` / `NOT_YET_EFFECTIVE` / `MISSING_BASIS` / `CONFLICT`；**关系级有效期仍需 D02/D03 迁移草案** | 部分（真实阻塞：schema 缺口） |
| 执行号/步骤号/结论/证据 | A03 `claim_evidence_service.buildClaimMap` + `evidence` 6 列 | 复用 A03 证据信封 / locator（不另建证据库）；工作台证据端点按 `evidenceId` 回查 | 已复用 |
| 文档/版本/片段/原文位置 | A03 `resolveEvidenceTarget` / `resolveLocatorForBlocks` | `locator` 白名单化（PDF 页+bbox+坐标系、Excel sheet+cellRange、image/ExcelImage 哈希+锚点）；**不返回** `original_pointer` | 已复用 + 脱敏 |
| 会话归属 / 数据撤权 | P0-08 `assertSessionOwnership` + `revalidateSessionReadAccess` | 带 `session_id` 的证据先过归属与数据权限复核（C10）；对象证据不借用/伪造会话 | 已复用 |
| 制度撤权（原文/预览/摘录） | `DocumentService.getDocumentByCode`（密级闸）+ `ai_context_enabled` | 每次回查重验密级 + AI 上下文开关；`ai_context_enabled=false` ⇒ 403 且不返回定位符/摘录/路径 | 已实现 |
| 对象关联与会话证据分开 | 设计约束 | 无会话证据走对象授权路径（校验 claim 非悬空）；会话证据走会话归属闸 | 已实现 |

## 3. 交付给下游的协议（T08）

- **实例引用（脱敏）**：`rowKey = "{orgCode}:{poNo}:{poLine}"`（逻辑键，不含内部主键/凭据）。
- **授权重查协议**：下游拿到引用后必须调用
  `GET /api/v1/object-knowledge/workbench/{code}/instances?orgCodes=...` 或
  `GET .../evidence/{evidenceId}` 重新取数与鉴权；**不得**信任前端缓存的数字/金额。
- **状态枚举（稳定契约）**：实例 `READY | EMPTY | NO_BINDING | FORBIDDEN | UNAVAILABLE`；
  知识 `READY | EMPTY | UNAVAILABLE` + `basisState=VERIFIED|EXPIRED|NOT_YET_EFFECTIVE|CONFLICT|MISSING_BASIS|UNAVAILABLE`；
  证据 `resolved | no_version | unknown_version`。
