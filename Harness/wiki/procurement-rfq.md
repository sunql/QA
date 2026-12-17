---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/procurement_rfqs.py
  - backend/app/domain/procurement_rfq_models.py
  - backend/app/schemas/procurement_rfq.py
  - backend/app/services/procurement_rfq_service.py
  - backend/app/services/procurement_rfq_state_machine.py
  - backend/app/services/procurement_rfq_outbox_consumer.py
  - backend/app/services/procurement_command_port.py
  - backend/app/services/procurement_chase_service.py
  - backend/app/services/workflow_store_base.py
  - backend/alembic/versions/0160_procurement_rfq_draft.py
  - backend/alembic/versions/0161_rfq_decision_send_kind.py
  - backend/scripts/seed_menu_config.py
  - backend/app/main.py
  - frontend/src/pages/ProcurementRfqPage.tsx
  - frontend/src/api/procurementRfq.ts
  - frontend/src/utils/procurementPermissions.ts
  - frontend/src/App.tsx
  - Harness/changes/2026-11-21-m5-1-rfq-draft/design.md
  - Harness/changes/2026-11-21-m4-1-rfq-page/summary.md
tags: [业务域, 采购]
---

# 询价草稿（RFQ）

> 采购员在平台里起草一份**询价单**（邀请哪些供应商、要哪些物料行、交期与报价截止日），
> 走**校验 → 提交审批 → 审批 → 外发**的闭环；
> 边界是**草稿只写元数据库、绝不写业务库**——真正的询价/报价单据（`PQUOTAT`）只有经
> ERP/SRM 命令端口外发才由外部系统产生，而**默认端口是模拟器、无真实副作用**。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/procurement/rfq`（路由 `frontend/src/App.tsx:184`；菜单 `item.procurementRfq` sort 2710，**`visible=False` 默认隐藏**，`backend/scripts/seed_menu_config.py:93`） | `POST /api/v1/procurement/rfqs/drafts` | `procurement_rfq_draft` | 创建草稿；**`Idempotency-Key` 头必填**；201 新建 / 200 幂等重放 |
| 同上 | `GET /api/v1/procurement/rfqs/drafts` | 同上 | **只列自己的**（`created_by` 过滤），按创建时间倒序，`limit` 1..100 |
| 同上 | `GET /api/v1/procurement/rfqs/drafts/{id}` | 同上 + `procurement_rfq_decision` | 详情 + **决策链**（审计） |
| 同上 | `POST /drafts/{id}/validate` | 同上 | 校验（DRAFT 态）；通过 ⇒ **驻留 VALIDATING**，不通过 ⇒ NEEDS_CORRECTION |
| 同上 | `POST /drafts/{id}/submit-approval` | 同上 + `procurement_rfq_decision` | 提交审批（**必须已 VALIDATING**） |
| 同上 | `POST /drafts/{id}/approve` `/reject` | 同上 | 审批决策（**自批禁止**在服务端裁决） |
| 同上 | `POST /drafts/{id}/cancel` | 同上 | 取消（终态） |
| 同上 | `POST /drafts/{id}/send` | 同上 + `workflow_outbox` | 外发（M6-1）：**已审批 + 二次确认 + 幂等键** 三条缺一不可 |
| — | `pollRfqOutboxOnce()` | `workflow_outbox` | outbox 消费者（**仅被单测调用，生产无常驻消费者**） |

**装配**：RFQ router 挂在 `settings.enableWorkflow` 条件内（`backend/app/main.py:912-924`）
⇒ **工作流开关一关，整个询价面 404**（不是 403）。路由级依赖：`mustChangePasswordGuard` +
`rateLimitDep` + `getDataAccessScope`。**没有 admin 面**（无菜单管理入口、无 API 写配置）。

## 业务逻辑

### 1. 草稿落在哪：元数据库，**不落业务库**

- **元数据库**表 `procurement_rfq_draft`（`backend/app/domain/procurement_rfq_models.py:21-50`）
  + `procurement_rfq_decision`（`:52-81`）——这是平台自己的库（与业务库 THBI 分属两库）。
- 草稿内容全部塞在 **`payload_json`（JSONB）**：`{"supplierKeys": [...], "lineItems": [...]}`。
- ⚠️ **业务库里的询价/报价单（`PQUOTAT`）平台侧一张都不写**：外发走
  `ProcurementCommandPort.sendRfq`（`backend/app/services/procurement_command_port.py:44-56`），
  **默认注入的是 `SimulatedErpSrmAdapter`**（`:65-113`）——外部引用 = `SIM-<sha256>`，
  **不产生任何真实副作用**。真实 ERP/SRM 适配器接入前，`status=SENT` **不代表**供应商已收到。
- 与 [[business-domain]] 的关系：业务域里 RFQ「并入 QUOT」（`PQUOTAT` 同表两端）——
  那说的是**业务对象目录**（本体建模），与本条目的**草稿面**是两回事。
  平台草稿 ⇄ `PQUOTAT` 之间**当前没有任何数据同步通道**。

### 2. 状态机（`procurement_rfq_state_machine.py:19-34`）

```
DRAFT ──▶ VALIDATING ──▶ PENDING_APPROVAL ──▶ READY_TO_SEND ──▶ SENDING ──▶ SENT ──▶ CLOSED
  │            │                  │                                    │
  │            └──▶ NEEDS_CORRECTION ──▶ VALIDATING                    └──▶ FAILED
  ├──▶ CANCELLED（终态）      ├──▶ REJECTED（终态）   ├──▶ CANCELLED（终态）
```

- **VALIDATING 是「驻留态」**：校验通过后**留在 VALIDATING**（语义 = 「已通过校验、待提交」），
  submit 从这里进 PENDING_APPROVAL（`:20-23` 注释）。
- 迁移一律经 `assertRfqTransition()` 断言（`:61-67`）⇒ 非法 ⇒ `ValueError`（调用方转 409/422）。
- 活跃态集合 `_LIVE_RFQ_STATUSES` = {DRAFT, VALIDATING, NEEDS_CORRECTION, PENDING_APPROVAL,
  READY_TO_SEND, SENDING}（`:40-43`）；终态 = REJECTED / CANCELLED / CLOSED（**SENT 不算活跃**）。
- ⚠️ **D-4（DRAFT-only）是历史口径**：`procurement_rfq_state_machine.py:8` 与
  `procurement_rfqs.py:13` 的注释仍写「SENDING/SENT 在 M5 不可达 / 无发送端点」，
  但 **M6-1 已加上 `/send` 端点**（`procurement_rfqs.py:214-237`）⇒ **注释已过时**，
  以代码为准。

### 3. 幂等：键 + payload 哈希

- `Idempotency-Key` 头**必填**（`procurement_rfqs.py:70`、`:219`）——缺头 ⇒ 422。
- `payload_hash` = payload 的 canonical SHA-256（字段名排序，`procurement_rfq_service.py:33-36`）。
- 同 key + 同 hash ⇒ **返回既有草稿**（201 → **200 重放**，`procurement_rfqs.py:88-90`）；
  同 key + 异 hash ⇒ **409 ConflictError**（`:129-132`）。
- ⚠️ **`idempotency_key` 是全局唯一（不是按用户分域）**：`idempotency_key` 列 `unique=True`
  （`procurement_rfq_models.py:48`、迁移 `0160:38-40`），查询也**不带 `created_by` 条件**
  （`procurement_rfq_service.py:121-133`）⇒ **用户 B 用用户 A 的 key + 相同 payload，
  会拿到 A 的草稿**（`createdBy` 仍是 A）。前端每次用 `crypto.randomUUID()` 生成
  （`frontend/src/api/procurementRfq.ts`）⇒ 实际碰撞概率极低，但**服务端没有用户隔离**。

### 4. 校验（validate）：两步迁移 + 驻留

`validateDraft`（`procurement_rfq_service.py:169-204`）：
1. 可选乐观锁：请求带 `expectedVersion` 且与当前 `version` 不符 ⇒ **409**。
2. 若当前是 `DRAFT` ⇒ 先 `DRAFT→VALIDATING`（断言边）。
3. 跑 `_validationProblems()`（`:395-420`）：
   - `supplierKeys` 非空（**询价至少邀请一家**）；
   - `lineItems` 非空；
   - `deadline` 未过期；
   - **每个 supplierKey 必须存在于 `entity_mapping`（`entity_type='SUPPLIER'`）**
     ⇒ 不在统一实体映射中的供应商直接判不合格。
4. 有问题 ⇒ `→ NEEDS_CORRECTION`（`version += 1`）；无问题 ⇒ **驻留 VALIDATING**（`version += 1`）。

⚠️ **`version` 的含义不一致**：`validate` / `cancel` / `send` 会 `version += 1`，
但 `submitForApproval`（`:231-265`）与 `decideApproval`（`:267-308`）**不改 version**
⇒ **version 不是完整的状态变更计数**，不能当审计序号用（只能当「可编辑版本」的乐观锁）。

### 5. 审批：角色闸 + 自批禁止

- **角色闸（fail-closed）**：审批决策与外发都要求角色 ∈ {`admin`, `procurement-approver`}
  （`_APPROVER_ROLES`，`:55-57`；`_assertApproverRoles`，`:60-66`）⇒ 否则 403。
  ⚠️ 角色码 `procurement-approver` 的 seed 属「另批落」⇒ **生产是否已种该角色需核实**。
- **草稿创建 / 校验 / 提交 / 取消**都**没有角色闸**（登录即可）——前端
  `resolveProcurementPermissions` 与后端**同口径不拦**（`frontend/src/utils/procurementPermissions.ts:13-16, 66-74`：
  「否则出现『前端不让点、后端其实允许』的错位」）。
- **自批禁止**：决策人 ∈ 历史 SUBMIT 的 actor ⇒ **409**（`:289-292`）。
  ⚠️ 实现是「查 `decisions` 表里 `decision='SUBMIT'` 的 actor 集合」，
  **不是**「查 `draft.created_by`」⇒ **B 用户代 A 提交（提交人记成 B）后，A 自己就能批**。
  审批人身份**不落独立字段**，只落在决策链的 `actor`。
- **终态再决策**：`status != PENDING_APPROVAL` ⇒ 409（`:285-288`）。

### 6. 外发（send，M6-1）：三条前置 + 端口抽象

`sendRfq`（`:310-366`）三条前置缺一不可：
1. **已审批**：`status == READY_TO_SEND`，否则 409；
2. **二次确认**：`confirm=true`，否则 422（防误触）；
3. **幂等键**：请求头 `Idempotency-Key`（同键重复 ⇒ 端口返回同一 externalRef）。

外发走 `ProcurementCommandPort` 协议（`procurement_command_port.py:37-62`）：
**协议层故意不提供** `autoAward` / `signContract` / `payInvoice` / 绕过 ERP 审批等方法
⇒ 「自动定标 / 合同签署 / 付款」在**代码层不可达**（设计稿 §6.6 的 PROHIBITED_AUTO）。

### 7. 决策留痕 + outbox（事件事实流）

- 每次决策写一行 `procurement_rfq_decision`（`decision` ∈ SUBMIT / APPROVE / REJECT / CANCEL / SEND）
  ⇒ **不覆盖历史**（只追加）。
- 同时经 `WorkflowStore().enqueueEvent()` 写 **P5 outbox**（`workflow_outbox`，
  `event_type='rfq.decision'`，`instance_id=None`——RFQ 聚合外置）
  （`procurement_rfq_service.py:69-82`）；**同事务**提交。
- ⚠️ **outbox 事件没有生产消费者**：`pollRfqOutboxOnce()`（`procurement_rfq_outbox_consumer.py:29-53`）
  只在**单测**里被调用（`backend/app/tests/unit/test_procurement_rfq_service.py:346`），
  `backend/app/workers/workflow_worker.py` **不轮询 `rfq.%`**
  ⇒ **事件持续堆积在 `workflow_outbox` 而不被消费**（handler 目前也只是 `logger.info`，
  无外部副作用）。

### 8. 与采购域其它对象 / 催货 / 待交付的关系

| 关系 | 现状 |
|---|---|
| **请购单（requestId）** | `request_id` 是**自由文本**（`procurement_rfq_models.py:41`、DTO `min_length=1`）⇒ **不校验存在性、不建外键**，只作为业务单号字符串存着。与业务库 `PREQUISD` **无任何代码级关联** |
| **供应商** | `supplierKeys` 是**企业键（int）**，校验时查 `entity_mapping`（`entity_type='SUPPLIER'`）⇒ 与统一实体映射绑定，但**不落到业务库** |
| **物料行** | `lineItems[].materialKey`（int）+ `quantity` + `unit` + `deliveryDate`（**字符串**，格式不校验）⇒ 只是 JSONB 里的四个字段，**无物料存在性校验**（与 supplierKeys 的差别） |
| **报价（QUOT / `PQUOTAT`）** | 平台侧**不写**；`PQUOTAT` 是业务库里的询价/报价单据，与本草稿**不同源** |
| **催货单** | **两套独立单据、状态机刻意同构但不复用**（`procurement_chase_state_machine.py:7`：演化节奏不同 ⇒ 复制矩阵而非 import）。催货由**待交付明细行**批量生成，**RFQ 不由任何明细生成** ⇒ 二者无上下游关系 |
| **待交付 / 待到货** | **单向、无关联**：RFQ 的创建表单是**手填** `requestId` / `supplierKeys` / `materialKey`；而催货单的入口是「Copilot → 到货跟踪 → 勾选未到货行」（`procurement_chase_service.py:3, 211-222`）⇒ 询价草稿**不从待交付明细带出**，也不回写 |

⚠️ **待核**：`requestId` 是否在其它地方（如平台「请购」对象）有对应的可查询来源——
当前 RFQ 侧只存字符串，应查 `procurement_rfq_draft.request_id` 的实际取值样本
（应查生产库该列 distinct 值 / 与 `PREQUISD` 单号比对）。

## 架构与数据流

```
前端 ProcurementRfqPage
  ├─ GET  /rfqs/drafts  ⇒ 列表（仅 created_by = 我）
  ├─ POST /rfqs/drafts  {Idempotency-Key} ⇒ 201 新建 / 200 重放
  └─ 详情抽屉：GET /rfqs/drafts/{id} ⇒ 决策链（decidedTime / actor / note）
        │
        ▼
   ProcurementRfqService（backend/app/services/procurement_rfq_service.py）
     ├─ createDraftWithStatus  → payload_hash 幂等（同键异 hash ⇒ 409）
     ├─ validateDraft          → DRAFT→VALIDATING →（驻留 | NEEDS_CORRECTION）
     ├─ submitForApproval      → PENDING_APPROVAL（+ SUBMIT 决策 + outbox）
     ├─ decideApproval         → READY_TO_SEND / REJECTED（+ 决策 + outbox）
     ├─ cancelDraft            → CANCELLED（+ 决策 + outbox）
     └─ sendRfq                → SENDING →（命令端口）→ SENT / FAILED（+ SEND 决策 + outbox）
        │                              │
        │                              └─ defaultCommandPort() = SimulatedErpSrmAdapter（无真实副作用）
        ▼
   元数据库：procurement_rfq_draft + procurement_rfq_decision + workflow_outbox
   业务库：零写入（RFQ 草稿面从不写业务库）
```

## 接口契约

| 端点 | 方法 | 鉴权 | 幂等 / 错误码 |
|---|---|---|---|
| `/api/v1/procurement/rfqs/drafts` | POST | 登录 + `getDataAccessScope`；**`Idempotency-Key` 头必填**（缺 ⇒ 422） | 201 新建 / **200 重放**；同键异 payload ⇒ **409** |
| `/api/v1/procurement/rfqs/drafts` | GET | 登录 | `limit` 1..100；**只列自己的** |
| `/api/v1/procurement/rfqs/drafts/{id}` | GET | 登录 | ⚠️ **无归属校验**（见下） |
| `/api/v1/procurement/rfqs/drafts/{id}/validate` | POST | 登录 | `expectedVersion` 不符 ⇒ **409**；校验不通过 ⇒ **200 + status=NEEDS_CORRECTION**（不是 4xx） |
| `/api/v1/procurement/rfqs/drafts/{id}/submit-approval` | POST | 登录 | 非 VALIDATING ⇒ **409**；已在 PENDING_APPROVAL ⇒ **幂等重放（200）** |
| `/api/v1/procurement/rfqs/drafts/{id}/approve` `/reject` | POST | **审批角色**（admin / procurement-approver），否则 **403** | 非 PENDING_APPROVAL ⇒ **409**；**自批 ⇒ 409** |
| `/api/v1/procurement/rfqs/drafts/{id}/cancel` | POST | 登录 | 非法迁移 ⇒ **409**；`expectedVersion` 不符 ⇒ **409** |
| `/api/v1/procurement/rfqs/drafts/{id}/send` | POST | **审批角色**，否则 **403** | 未审批 ⇒ **409**；`confirm≠true` ⇒ **422**；缺 `Idempotency-Key` ⇒ **422** |

**DTO**（`backend/app/schemas/procurement_rfq.py`）：
`RfqDraftCreate{requestId(1..64), deadline(datetime), supplierKeys(≤50), lineItems(≤100), notes(≤2000)}`；
`RfqLineItem{materialKey:int, quantity>0, unit(1..20), deliveryDate(8..10 字符)}`；
`RfqExpectedVersionBody{expectedVersion ≥ 1}`。

⚠️ **前端 / 后端契约漂移两处**：
1. `RfqDecisionBody` / `RfqSendBody` **继承了 `expectedVersion`**，但
   `approve` / `reject` / `send` 三个 API **不把它传给服务层** ⇒ **乐观锁在这三个动作上静默失效**
   （`procurement_rfqs.py:167-172` / `:186-191` / `:229-235`）。
2. 前端 `RfqDecision` 联合类型只有 `{SUBMIT, APPROVE, REJECT, CANCEL}`（**缺 `SEND`**），
   `STATUS_COLOR` 也**缺 `FAILED`** ⇒ 发送留痕在前端没有配色；
   `frontend/src/pages/ProcurementRfqPage.tsx:6` 的注释仍写「**无发送操作**（D-4）」——已过时。

## 规则与约束

**硬约束**
1. **只写元数据库**：RFQ 草稿面**绝不写业务库**；业务库里的 `PQUOTAT` 由外部系统产生。
2. **PROHIBITED_AUTO 代码层不可达**：命令端口协议**不提供**自动定标 / 合同签署 / 付款 / 绕过审批的方法。
3. **校验先于审批**：`submitForApproval` 要求 `status == VALIDATING`，否则 409（DoD 2 前置）。
4. **自批禁止**（服务端裁决，前端只做提示）。
5. **幂等键必填** + payload 哈希判重。

**状态 / 开关 / 阈值**
- 工作流总开关 `ENABLE_WORKFLOW`（默认关）⇒ 关闭时整组 404。
- `procurement_rfq_draft.status` 有 **DB CHECK 约束**（`ck_rfq_draft_status`，
  `backend/alembic/versions/0160_procurement_rfq_draft.py:50-54`）；
  `procurement_rfq_decision.decision` 的 CHECK 在 **0161** 扩到含 `SEND`
  （`0161_rfq_decision_send_kind.py:19-26`）——**0160 建表时还没有 `SEND`**。
- 菜单默认**隐藏**（`visible=False`，`seed_menu_config.py:93`）⇒ 页面上看不到入口，
  需在「菜单管理」里打开（**菜单行禁删**：清理要走 UI 优先）。

**已知缺口（按严重度）**
1. **⚠️ `FAILED` 状态违反 DB CHECK ⇒ 外发失败会 500**：
   `sendRfq` 在端口返回非 `SENT` 时置 `status = "FAILED"`（`procurement_rfq_service.py:349`），
   状态机也允许 `SENDING→FAILED`（`procurement_rfq_state_machine.py:29`），
   **但 `ck_rfq_draft_status` 的白名单里没有 `FAILED`**（`0160:50-54`；ORM 侧
   `procurement_rfq_models.py:26-30` 同样没有）⇒ 提交时 DB 抛 IntegrityError ⇒ **500 而不是 4xx**。
   默认模拟器恒返回 `SENT` ⇒ **该分支在生产默认路径上永不触发** ⇒ 典型的「假绿」。
   ⚠️ 待核：真实 ERP/SRM 适配器接入后必须先补 CHECK 约束（加迁移）。
   （同族问题也存在于催货单：`0172_procurement_chase.py:31-33` 的 `_DRAFT_STATUS_CHECK` 同样缺 `FAILED`。）
2. **⚠️ 详情与写动作都没有归属校验**：`GET /drafts/{id}`（`procurement_rfqs.py:109-120`）
   与 `validate` / `submit` / `cancel`（服务层 `getDraft` 不带 actor 条件）⇒
   **任何登录用户只要知道草稿 id，就能读别人的询价草稿（含供应商与物料行），
   甚至校验 / 取消别人的草稿**。列表接口是按 `created_by` 过滤的，只有详情与动作没有。
3. **⚠️ 没有编辑（PUT/PATCH）端点** ⇒ `NEEDS_CORRECTION → VALIDATING` 这条状态机边
   **实际走不通**：无法修正 payload，只能**取消重建**。
4. **⚠️ `validateDraft` 的状态机断言写死了 `"VALIDATING"`**（`procurement_rfq_service.py:195`：
   `assertRfqTransition("VALIDATING", "NEEDS_CORRECTION")`）而不是 `draft.status`
   ⇒ **任何状态**（含 PENDING_APPROVAL / READY_TO_SEND / SENT / REJECTED / CANCELLED）
   的草稿只要校验不通过，都会被**改写成 NEEDS_CORRECTION** ⇒ **状态机可被绕过、终态可被复活**。
   ⚠️ 待核：是否有集成用例覆盖「对 PENDING_APPROVAL 草稿再次 validate」（应查
   `backend/app/tests/unit/test_procurement_rfq_service.py` 的 validate 用例集）。
5. **outbox 事件无生产消费者**（§7）⇒ `workflow_outbox` 持续堆积。
6. **审批人身份不落独立字段**（§5）⇒ 自批禁止的判定口径是「提交人」而非「创建人」。
7. **`procurement-approver` 角色的 seed 归属未确认** ⇒ 生产可能无人能审批 / 外发。
8. **前端契约漂移**：`expectedVersion` 在三个动作上被忽略、前端缺 `SEND` / `FAILED` 类型（§接口契约）。
9. **`materialKey` / `deliveryDate` 无存在性与格式校验**（只有 supplierKeys 查了 entity_mapping）。

## 相关条目

- [[business-domain]] — 采购域对象目录（**RFQ 并入 QUOT / `PQUOTAT`** 的口径出处，也是本条目「草稿 ≠ 业务单据」的反面说明）
- [[supplier-receipt-workflow]] — 供应商域收货模式，是询价后交付链的业务背景
- [[audit-log-system]] — 决策留痕（`procurement_rfq_decision`）与 outbox 事实流是同一条审计脉络
- [[data-permission]] — 路由级 `getDataAccessScope` 与数据权限面
- [[api-reference]] — 平台统一 API 契约（响应包络 / 错误码 / 幂等头约定）
- [[procurement-copilot]] — 兄弟条目：采购 Copilot（**只读**问数面；本条目是**写**草稿面，两者边界互补）
- [[procurement-chase-delivery]] — 兄弟条目：催货单 + 待交付（**状态机同构但刻意不复用**；催货由明细行生成，RFQ 是手填）
- [[procurement-bindings]] — 兄弟条目：采购源绑定（RFQ 的供应商键依赖统一实体映射 `entity_mapping`）
- [[procurement-knowledge]] — 兄弟条目：采购知识（询价单的文档/条款参考面）
- [变更 SSOT：M5-1 询价草稿数据面（设计稿）](../changes/2026-11-21-m5-1-rfq-draft/design.md)
- [变更 SSOT：M4-1 询价草稿页（前端）](../changes/2026-11-21-m4-1-rfq-page/summary.md)
