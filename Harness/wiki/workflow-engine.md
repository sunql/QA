---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/workflow.py
  - backend/app/main.py
  - backend/app/config.py
  - backend/app/dependencies.py
  - backend/app/domain/workflow_models.py
  - backend/app/domain/workflow_schemas.py
  - backend/app/services/workflow_state_machine.py
  - backend/app/services/workflow_definition.py
  - backend/app/services/workflow_definition_service.py
  - backend/app/services/workflow_definition_store.py
  - backend/app/services/workflow_service.py
  - backend/app/services/workflow_orchestrator.py
  - backend/app/services/workflow_approval_service.py
  - backend/app/services/workflow_approval_query.py
  - backend/app/services/workflow_approval_store.py
  - backend/app/services/workflow_command_ports.py
  - backend/app/services/workflow_command_executor.py
  - backend/app/services/workflow_command_types.py
  - backend/app/services/workflow_compensation.py
  - backend/app/services/workflow_audit_service.py
  - backend/app/services/workflow_errors.py
  - backend/app/services/procurement_command_port.py
  - backend/app/services/home_dashboard_service.py
  - backend/app/services/home_dashboard_aggregate.py
  - backend/app/workers/workflow_worker.py
  - frontend/src/api/workflow.ts
  - frontend/src/pages/WorkflowInstancesPage.tsx
  - frontend/src/pages/WorkflowApprovalsPage.tsx
  - frontend/src/pages/WorkflowDefinitionsPage.tsx
  - Harness/changes/2026-11-16-p5-workflow-command/summary.md
  - Harness/changes/2026-11-17-p5-workflow-definition-admin/summary.md
  - Harness/changes/2026-11-17-p5-workflow-ui/summary.md
tags: [业务域, 工作流与审批]
---

# 工作流引擎（定义 / 实例 / 审批 / Command）

> 一句话定位：P5 工作流子系统把「业务写操作」从代码里抽成**数据驱动的定义 + 状态机 + 人工审批 + Command 队列**，用 `ENABLE_WORKFLOW` 开关整组控制；边界在「审批面是唯一写闸门」——不经过 Command 的外部写一律不被承认，而定义体里的审批矩阵就是「谁有资格批」的唯一事实来源。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `WorkflowInstancesPage.tsx` → `/workflow` | `POST /api/v1/workflow/instances` | `workflow_instance` | 提交实例（选已发布定义 + 幂等键 + 请求 JSON） |
| 同上 | `GET /api/v1/workflow/instances` | `workflow_instance` | 列表；可见性 = 自作用域 ∪ 审批持有人 ∪ 真实 admin |
| 同上 | `GET /api/v1/workflow/instances/{id}` | `workflow_instance` / `workflow_step` / `approval_task` | 详情抽屉（步骤时间线 + 审批记录） |
| 同上 | `POST /api/v1/workflow/instances/{id}/cancel` | `workflow_instance` / `business_command` / `workflow_step` | 取消：实例/审批/命令 → CANCELLED，未开始步 → SKIPPED |
| `WorkflowApprovalsPage.tsx` → `/workflow/approvals` | `GET /api/v1/workflow/approvals` | `approval_task` | 我的待办（**要求已验签身份**，否则 403） |
| 同上 | `POST /api/v1/workflow/approvals/{taskId}/decision` | `approval_task` | 通过 / 驳回（驳回必填意见） |
| 同上 | `GET /api/v1/workflow/instances/{id}/approvals` | `approval_task` | 对象级授权后可见的审批任务 |
| `WorkflowDefinitionsPage.tsx` → `/workflow/definitions` | `GET/POST/PUT /api/v1/workflow/admin/definitions[/{id}]` | `workflow_definition` | admin 定义管理面（全部 `requireAdmin`） |
| 同上 | `POST .../publish` · `POST .../disable` | `workflow_definition` | DRAFT→PUBLISHED / PUBLISHED→DISABLED |
| — | `GET /api/v1/workflow/definitions` | `workflow_definition` | 仅 PUBLISHED，**不下发定义体** |
| 独立进程 `python -m app.workers.workflow_worker` | — | `business_command` / `approval_task` / `workflow_outbox` | 轮询领取命令、清扫超期审批 |

路由前缀 `/api/v1/workflow`（`backend/app/main.py:914-919`），router 挂载时统一附加
`mustChangePasswordGuard` / `rateLimitDep` / `getDataAccessScope`（`backend/app/main.py:918`）。

## 业务逻辑

### 状态机：四套矩阵，纯函数，失败关闭

权威在 `backend/app/services/workflow_state_machine.py`（`MappingProxyType` 不可变矩阵），
唯一出口 `assertWorkflowTransition(kind, from, to)`（`:163-177`）。非法流转（含**未知状态、
未知类别**）⇒ `ConflictError` 409，detail `INVALID_STATUS_TRANSITION`，`details` 带
`{kind, from, to, allowed}`（`:139-160`）。**同态是 no-op**（幂等重放不算错）。

| 实体 | 状态与出边 |
|---|---|
| instance | `PENDING`→RUNNING/CANCELLED/FAILED · `RUNNING`→WAITING_APPROVAL/COMPLETED/FAILED/CANCELLED · `WAITING_APPROVAL`→APPROVED/REJECTED/CANCELLED/FAILED/RUNNING · `APPROVED`→RUNNING/COMPLETED/FAILED/CANCELLED · `COMPLETED`→COMPENSATED · `FAILED`→RUNNING/COMPENSATED · `REJECTED`/`CANCELLED`/`COMPENSATED` 终态 |
| step | `PENDING`→RUNNING/SKIPPED · `RUNNING`→SUCCEEDED/FAILED/SKIPPED · `SUCCEEDED`→COMPENSATED · `FAILED`→RUNNING/COMPENSATED · `SKIPPED`/`COMPENSATED` 终态 |
| command | `PENDING`→EXECUTING/FAILED/CANCELLED/ABORTED · `EXECUTING`→SUCCEEDED/FAILED/CANCELLED/ABORTED · `SUCCEEDED`→COMPENSATED · `FAILED`→EXECUTING/COMPENSATED/CANCELLED/ABORTED · `CANCELLED`/`ABORTED`/`COMPENSATED` 终态 |
| approval | `PENDING`→APPROVED/REJECTED/CANCELLED/TIMEOUT，四个终态 |

⚠️ **矩阵字面量集合必须与库层 CHECK 表达式一致**（`workflow_state_machine.py:22-24`），
由 `backend/app/tests/unit/test_workflow_state_machine.py` 末条用例钉死 ⇒ 状态机放行而库层
拒绝（或反之）会被测试拦下。

⚠️ **`FAILED` 归入 STOPPED**（`:114-119`）：状态机允许 `FAILED → RUNNING`（显式重试），
但在状态被**显式改回 RUNNING 之前**，Worker 不得领取它的命令。领取 SQL 直接用
`instance_id IN (liveInstanceIds)` 过滤（`backend/app/services/workflow_command_store.py:179-223`）。

### 审批人解析：按 **holder**，不按角色

**「谁有资格批」的权威 = 定义体 `definition_json.approvalMatrix`，不是任务行**。
原因（`backend/app/services/workflow_approval_service.py:21-22`）：任务行 `approver_user`
列**只在决策那一刻写签署人**，待审批时为空 ⇒ SQL 无法只凭任务行判定。

三来源 OR（`backend/app/services/workflow_approval_query.py:46-74` `matchesHolder`）：

1. 任务行 `task.approver_user == actor` —— **实际签署人**（已批的任务）；
2. 矩阵条目 `entry.approverUser == actor` —— **指定人**（待审批时只有这里知道）；
3. 角色匹配 —— 矩阵 `entry.approverRole ∈ roles`，或任务行 `task.approver_role ∈ roles`。

⚠️ **矩阵条目指定了人时不再看该条目的角色**（`elif`，`:69-73`）—— 与写路径
`_assertAuthorized`（`workflow_approval_service.py:683-686`）**逐字一致**。

⚠️ **读路径比写路径略宽**：`matchesHolder` 最后一行的**任务行** `approver_role` 兜底
（`:74`）在「条目指定了人」时**仍然生效**，而写路径只看矩阵条目 ⇒ 待办列表可能列出
一条决策接口会以 404 拒绝的任务（存在性差异，非越权）。读/写口径分列在
`workflow_approval_query.py`（读）与 `workflow_approval_service.py`（写）两处，
共用同一个 `matchesHolder` 做实例可见性判定（`workflow_approval_service.py:609-620`）。

⚠️ **矩阵条目查不到 ⇒ 失败关闭**：定义被改过导致条目消失时，读面 404、写面 404，
对外**逐字同形**于「任务不存在」（`_assertAuthorized` `:670-690`），只写服务端日志
（不暴露「矩阵码是什么」）。**越权与不存在必须同形**，否则拿到 taskId 就能枚举。

⚠️ **无存在性预言机**是审批面的硬纪律：越权 → 404（无 detail/details）；唯一例外是
**四眼（自审批）** 403 + 明说「不能审批自己发起的」（`:692-700`）—— 因为该 actor 本来
就看得到这条任务，且调用方需要区分「没权限」与「规矩不让批」。

### 未实名（stub 身份）的降级行为：四处不同

`CurrentUser.isRealIdentity` = `dbUserId is not None and jti is not None`
（`backend/app/dependencies.py:110-123`）⇒ **只有 Bearer/JWT 验签路径**为真。
`jti` 只在 `authenticateBearer` 填 ⇒ 看 `dbUserId` 不算校验（stub 头命中 DB 用户也���冒充）。
stub 默认角色是 `DEFAULT_STUB_ROLES = ("user", "admin")`（`backend/app/dependencies.py:68`）
⇒ **stub 身份的 admin 不算 admin**，工作流处处用 `isRealIdentity and ADMIN_ROLE_CODE in roles`
（`backend/app/services/workflow_service.py:504`）。

| 场景 | 未实名时的行为 | 位置 |
|---|---|---|
| `GET /workflow/approvals`（我的待办） | **硬 403** `APPROVAL_REAL_AUTH_REQUIRED` | `workflow_approval_query.py:128-132` |
| `POST /workflow/approvals/{id}/decision`（决策） | **硬 403** 同上（API 层再判一次） | `backend/app/api/v1/workflow.py:533-537` |
| `listVisibleInstanceIds`（持有人可见实例） | **静默降级为空列表**（不报错）⇒ 只剩自作用域 | `workflow_approval_query.py:157-158` |
| 实例详情可见性 | 降级为 **404**（不是 403） | `workflow_approval_service.py:609-620` |
| 首页「待办」块 | 降级为 `available=False` + 空列表（**不打 500**） | `home_dashboard_service.py:222-255` |

理由：待办是**跨用户读**，stub 头可冒充任意账号 ⇒ 不验签等于把整个审批面读穿；
但「读不到」不必变成「报错」，故读面一律降级、只有「我的待办」这个显式跨用户入口硬拒绝。

⚠️ **首页待办块必须包 SAVEPOINT**：`home_dashboard_aggregate.py:234-254` 用
`async with session.begin_nested():` 隔离 —— DB 级异常（`DBAPIError`）会把 PG 整个
REPEATABLE READ 事务置为 aborted ⇒ 即便 catch 掉，后续块在同一 session 上仍抛
`InFailedSqlTransactionError` ⇒ 整页 500。

### 定义 ↔ 实例绑定：版本在定义上，运行时只认快照

- 实例**没有版本列**，只存 `definition_id` FK（`backend/app/domain/workflow_models.py:186-195`，
  `ondelete="RESTRICT"`）；版本 `version` 在 `workflow_definition` 上（`:123`）。
- **生效版本由服务端决定，客户端不可自选**（`workflow_service.py:569-615`
  `_resolveDefinition`）：客户端给的 `version` 必须与当前 PUBLISHED 版本一致，否则
  409 `WORKFLOW_DEFINITION_VERSION_MISMATCH`。理由（`:577-584`）：审批层级写在矩阵里 ⇒
  一个「宽松矩阵」的旧版本一旦可被自选，调用方就能**挑低审批层级**绕过高层审批。
- **DB 级保证生效版本唯一**：部分唯一索引 `uq_workflow_definition_published`
  `(domain_code, capability_code) WHERE status='PUBLISHED'`（`workflow_models.py:160-170`）。
- **运行时只认快照**：提交时把 `{commandType, requiresApproval, payload}` 写进
  `workflow_step.input_json`（`workflow_service.py:712-723`），运行期读
  `parseStepRuntimeSpec(step.input_json)`（`workflow_definition.py:351-379`）⇒
  定义改了，**在跑的实例**行为不变。
- 定义的写路径全部收口到 `workflow_definition_store.py`（唯一允许碰 ORM 实体的地方），
  服务层**零 ORM 写**；编辑仅 DRAFT、发布/停用是状态机、条件更新冲突返 409
  （变更 SSOT：`2026-11-17-p5-workflow-definition-admin/summary.md`）。

### 编排：一次只推进一步

`WorkflowOrchestrator.drive(session, instanceId=…)`（`backend/app/services/workflow_orchestrator.py:95-135`）：

| 情形 | 动作 |
|---|---|
| 实例已 STOPPED | 直接返回（不动外部系统） |
| `PENDING` | → `RUNNING` |
| 无步骤 | 实例直接 `COMPLETED` |
| 当前步不是 `PENDING`（命令在飞 / 已失败） | **停**（步骤串行，不抢跑） |
| 该步 `requiresApproval` 且结论非 `APPROVED` | **停**（失败关闭，绝不入队命令） |
| 该步 `commandType is None`（纯审批门） | 步 PENDING→RUNNING→SUCCEEDED，继续下一步 |
| 该步有 `commandType` | 入队命令（幂等键 `wf-{instanceId}-step-{stepId}`）⇒ 步 RUNNING ⇒ **停**（等 Worker） |

⚠️ 审批结论未知组合（如 `CANCELLED`）⇒ 回落 `WAITING`（失败关闭，`:239-240`）。
⚠️ 载荷**命名空间化**：`buildCommandPayload` 固定产出 `{"request": 用户输入, "step": 步骤载荷}`
（`workflow_command_ports.py:44-64`），用户输入里的保留键 `simulate` 被剔除 ⇒ 用户顶不掉
流程字段，也左右不了适配器控制面。

### Command：唯一写入口

- `business_command` 一行 = 一次对外部系统的写。注册表 `CommandHandlerRegistry`
  （`workflow_command_ports.py:125-156`）解析不到类型 ⇒ `UnknownCommandTypeError`
  **失败关闭**。
- ⚠️ **生产代码里只注册了一个命令类型**：`backend/app/workers/workflow_worker.py:291-292`
  `registry.register("po.write", SimulatedCommandHandler())` ⇒ 任何定义引用别的
  `commandType` 都会在执行期失败关闭（终态 `ABORTED`）并触发补偿。
- 采购域另有 `ProcurementCommandPort` Protocol（`backend/app/services/procurement_command_port.py:35-63`，
  `sendRfq` / `sendChase` / `querySendStatus`）—— **不在 P5 注册表里**；其协议**故意不提供**
  自动定标 / 合同签署 / 付款 ⇒ PROHIBITED_AUTO 在协议层即不可达。
- 执行器 `CommandExecutor.executeClaimed`（`workflow_command_executor.py:195-243`）：
  适配器调用包在 `async with session.begin_nested():`（SAVEPOINT）+ `asyncio.wait_for` 超时里
  ⇒ 部分副作用回滚但**领取**保留。所有异常都转成失败，**绝不冒泡打断 Worker 循环**；
  异常分类 `INFRA` / `ADAPTER`（`workflow_errors.py:82-107`）。
- 终态判定 `isTerminal = (not retryable) or attemptedCount >= maxAttempts`（`:420-467`）
  ⇒ 终态失败落 `ABORTED`（终态，Worker 领不走），并可触发补偿。
- **补偿**（`workflow_compensation.py:86-133`）：先取消待执行命令 ⇒ 按 `id DESC` **逆序**
  补偿已 SUCCEEDED 的命令 ⇒ 每条补偿独立 SAVEPOINT ⇒ 不支持的适配器记 `SKIPPED`
  （**不假称已补偿**）⇒ 实例 `→ FAILED → COMPENSATED` ⇒ 其余步 `→ SKIPPED`。
  审计里的 `before` 写**真实**前一状态，不许写死 FAILED（写死就是假审计）。

### 审计：两个面

- **逐步事件流** = `workflow_outbox`（与状态变更同事务写入），⚠️ **当前没有机器消费者**
  （`workflow_audit_service.py:5-8`）⇒ 给人看 / 查 SQL，不是集成契约。
- **治理审计** = 通用 `audit_log` 表，动作白名单 `WORKFLOW_SUBMIT` /
  `WORKFLOW_APPROVAL_REQUESTED` / `APPROVE` / `REJECT` / `WORKFLOW_TIMEOUT` /
  `COMPENSATE` / `WORKFLOW_CANCEL`（`workflow_audit_service.py:32-38`）。
  审计与业务写**同事务、不自行 commit** ⇒ 业务回滚审计一起回滚。

### 首页待办口径

唯一口径 = `WorkflowApprovalQueryService.listMyApprovals`（`matchesHolder`），
经 `home_dashboard_service.collectPendingApprovals`（`:222-255`）→ `home_dashboard_aggregate`
→ `/home/overview`。每条待办标题 `f"{capability_code} · {subject_type} {subject_id} · {matrix_code}"`
（`home_dashboard_service.py:282-289`）—— 真正**逐条唯一**的标识是 `approval_task.matrix_code`。

## 架构与数据流

```
[前端] WorkflowInstancesPage / WorkflowApprovalsPage / WorkflowDefinitionsPage
   │  frontend/src/api/workflow.ts（BASE="/workflow"）
   ▼
[API] app/api/v1/workflow.py（prefix=/api/v1/workflow）
   │  router 级：mustChangePasswordGuard + rateLimitDep + getDataAccessScope
   ├─ 提交 ─→ WorkflowService.submitInstance
   │            ├─ _resolveDefinition（服务端定版本；客户端不可自选）
   │            ├─ 建 workflow_instance + workflow_step（input_json = 编排快照）
   │            └─ WorkflowOrchestrator.drive
   │                 ├─ 需审批 ⇒ WorkflowApprovalService.requestApproval
   │                 │      └─ 按定义体矩阵生成 approval_task（approver_user=NULL）
   │                 └─ 有 commandType ⇒ business_command 入队（幂等键 wf-{id}-step-{id}）
   │
   ├─ 决策 ─→ WorkflowApprovalService.decide
   │            ├─ _assertAuthorized（判据 = 矩阵条目；越权与不存在同形 404）
   │            ├─ 四眼：提交人 / 发起人 ⇒ 403 APPROVAL_SELF_FORBIDDEN
   │            └─ 落 approval_task.approver_user = actor + 审计 + drive 下一轮
   │
   └─ 读 ─→ WorkflowApprovalQueryService（matchesHolder；HOLDER_SCAN_LIMIT=2000 有界扫描）
                └─ 首页待办块（SAVEPOINT 隔离 + 未实名降级 available=False）

[Worker] python -m app.workers.workflow_worker（独立进程，ENABLE_WORKFLOW=true 才轮询）
   ├─ 清扫：审批超时 ⇒ TIMEOUT + 实例收敛
   └─ 执行：claimNextCommand（条件 UPDATE + skip-locked）
        └─ CommandExecutor.executeClaimed
             ├─ 实例非 LIVE ⇒ 取消命令（不写外部系统）
             ├─ 适配器执行（SAVEPOINT + 超时）
             └─ 成功 ⇒ command/step SUCCEEDED + commit + drive 下一轮
                失败 ⇒ FAILED/ABORTED ⇒ 可选补偿 ⇒ 实例 COMPENSATED
```

**落点表**：`workflow_definition`（定义体 + 审批矩阵）· `workflow_instance`（实例）·
`workflow_step`（步骤 + 编排快照）· `approval_task`（审批任务）· `business_command`（写命令）·
`workflow_outbox`（事件流，无消费者）· `audit_log`（治理审计）。

## 接口契约

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `POST /instances` | `getCurrentUser` | 幂等键 `UniqueConstraint(definition_id, created_by, idempotency_key)`；幂等重放返 **200**（非 201）；409 `WORKFLOW_DEFINITION_*`（NOT_FOUND 404 / NOT_PUBLISHED / VERSION_MISMATCH / AMBIGUOUS） |
| `GET /instances` | `getCurrentUser` | 可见性 = 自作用域 ∪ 持有人 ∪ 真实 admin；`limit` 1..200 |
| `GET /instances/{id}` | `getCurrentUser` | 不可见 → **404**（不是 403）；未实名降级 404 |
| `POST /instances/{id}/approval-request` | `getCurrentUser` | 请求体无字段（`extra="forbid"`）；一个实例**只能有一轮**审批 ⇒ 409 `APPROVAL_ROUND_ALREADY_EXISTS` |
| `GET /instances/{id}/approvals` | `getCurrentUser` | 对象级授权后返回 |
| `GET /approvals` | `getCurrentUser` + **服务层硬 403** | 未实名 403 `APPROVAL_REAL_AUTH_REQUIRED`；`status` 默认 `PENDING` |
| `POST /approvals/{taskId}/decision` | `getCurrentUser` + **显式 isRealIdentity 闸** | `decision` ∈ APPROVE/REJECT，否则 409 `APPROVAL_DECISION_INVALID`；已决策 409 `APPROVAL_ALREADY_DECIDED`；超时 409 `APPROVAL_TIMEOUT`；自审批 403 `APPROVAL_SELF_FORBIDDEN`；越权 404（同形） |
| `GET /definitions` | `getCurrentUser` | 仅 PUBLISHED，**不含定义体**（防审批面泄露） |
| `GET/POST/PUT /admin/definitions[/{id}]` | **`requireAdmin`** | 编辑仅 DRAFT（否则 409）；请求体 `extra="forbid"`、≤ 64KB |
| `POST /admin/definitions/{id}/publish` | `requireAdmin` | 矩阵不可覆盖 ⇒ 422；同域能力已有 PUBLISHED ⇒ 409 |
| `POST /admin/definitions/{id}/disable` | `requireAdmin` | PUBLISHED→DISABLED |
| `POST /instances/{id}/cancel` | `getCurrentUser` | 提交人本人或真实 admin；已终态 409；重复取消幂等 200；未实名 403 `WORKFLOW_REAL_AUTH_REQUIRED` |

限流作用域（`backend/app/api/v1/workflow.py:78-81`）：`workflow:submit-instance`、
`workflow:request-approval`、`workflow:approval-decision`、`workflow:cancel-instance`。

## 规则与约束

### `ENABLE_WORKFLOW` 默认关闭 ⇒ 生产不可达

- 定义：`backend/app/config.py:283-286` `enableWorkflow: bool = Field(default=False, alias="ENABLE_WORKFLOW")`。
- **关闭时整组路由不注册** ⇒ 对外是 **404**（不是 503、不是「功能未开启」提示体）：
  `backend/app/main.py:911-919` 把 `import` 也放在条件内（未启用的子系统不加载）。
  ⇒ 「没开 = 没有这个面」。
- ⚠️ **连带效应**：`/api/v1/procurement/rfqs` 的 router **也**挂在同一个 `if` 块内
  （`main.py:920-925`）⇒ 关掉工作流开关会**同时**把 RFQ 接口一起摘掉。
- **Worker 侧**：开关关 ⇒ `run()` 立即返回，不建会话、不轮询
  （`backend/app/workers/workflow_worker.py:107-112`）。
- **部署**：compose 片段默认 `"${ENABLE_WORKFLOW:-false}"`
  （`Harness/changes/2026-11-16-p5-workflow-command/compose.workflow-worker.centos7.fragment.yml:44`）
  ⇒ 加片段 ≠ 开闸门，API 侧由 `/opt/qa-system/docker/.env` 决定。
- **回滚 = 关开关 + 停 Worker**（不需回滚迁移）。

### 鉴权自检：只告警，不阻塞

`workflowAuthMisconfiguration(settings)`（`backend/app/config.py:614-639`）纯函数：
开关关 ⇒ `None`；stub 头不可达（`_stubHeadersUnreachable`，`:491-506`）⇒ `None`；
否则返回告警文案。启动时在 `backend/app/main.py:214-221` 打
`🚨 安全告警：%s`。**不阻塞启动**（本地与测试套件依赖 stub 鉴权）。
告警内容要点：审批面是**写入口**（推进审批 = 放行业务写），stub 下 `X-User-Roles` /
`X-User-Id` 可伪造 ⇒ 「角色才有资格批」形同虚设 ⇒ 该开关只应在
`AUTH_MODE=real 且 ALLOW_STUB_WHEN_REAL=0` 的环境启用。

### 其它硬约束

- **写闸门**：所有 P5 写操作必须经存储层 / Command；`backend/app/tests/unit/test_workflow_write_gate.py`
  以 AST 白名单守卫「只有存储层能构造 ORM 实体 / `session.add` / 赋属性」。
- **审批人必须可解析**：发起审批轮次前校验矩阵里的角色在 `roles.code` 存在、指定人在
  `users.username` 存在**且 enabled**（`workflow_approval_service.py:540-589`）⇒ 否则
  409 `APPROVAL_APPROVER_UNKNOWN`（否则生成**谁也批不了**的任务 = 死等）。
- **定义体失败关闭**（`workflow_definition.py`）：≥1 步；每步须有 `commandType` **或**
  `requiresApproval=true`（两者皆无 ⇒ 定义**解析期**拒绝，绝不悄悄跳过）；至多 1 个
  审批步；矩阵条目的 `matrixCode` / `subjectType` / `capabilityCode` / `riskLevel` 唯一，
  `approverUser` / `approverRole` 至少一个；`timeoutHours` 1..720（默认 24）。
- **风险等级服务端绑定**：由服务端按 `(subjectType=workflow_instance,
  capabilityCode=定义.capability_code, riskLevel=定义顶层 riskLevel)` 匹配 ⇒ 前端不可自选。
- **扫描上限不静默截断**：`HOLDER_SCAN_LIMIT = 2000`（`workflow_approval_query.py:43`），
  命中上限打 warning 而非悄悄少返回；正解 = 把指定审批人落到任务行（A4-0）。
- **无消费者的事件流**：`workflow_outbox` 目前只是追溯记录，不是集成契约。
- **已知缺口**：
  - ⚠️ 待核：工作流审批面在生产是否已开启（`ENABLE_WORKFLOW` 生产 `.env` 的实际取值）
    —— 本次未读生产环境配置，只读仓库内 `docker/.env`（本地为 `true`）与
    `docker/.env.example`（注释掉）。
  - ⚠️ 待核：真实 ERP/SRM 适配器是否已实现并注册（仓库内只见到 `po.write` 的
    `SimulatedCommandHandler`）—— 应查 `backend/app/services/` 下的真实适配器与
    `workflow_worker` 的注册表装配。
  - ⚠️ 待核：`workflow_outbox` 是否已有计划中的消费者（事件驱动集成）—— 应查
    WP-ONT-AI 排期文档。

## 相关条目

- [[home-dashboard]] — 首页「待办」块的唯一口径就是本域的 `listMyApprovals`；未实名降级为 `available=False`
- [[procurement-copilot]] — 采购域 Copilot 与本域的 Command/审批面是同一套写闸门思路的上下游
- [[procurement-chase-delivery]] — 催货单**不**挂在 `enableWorkflow` 下（采购域自有单据），是本域边界之外的反例
- [[procurement-rfq]] — RFQ 路由被**连带**挂在同一个 `ENABLE_WORKFLOW` 开关内，关开关会一并 404
- [[procurement-bindings]] — 采购对象与本体能力映射，是工作流定义 `capability_code` 的上游概念
- [[audit-log-system]] — 治理审计动作白名单与 `audit_log` 不可变表约束
- [[api-reference]] — 路由清单与鉴权依赖的全局视图
- [[data-permission]] — 执行层守卫与身份口径，与本域「真实身份 vs stub 身份」的区分同源
- [[identity-rbac]] — `isRealIdentity` / 角色码 / 用户启用态的判定口径
- [变更 SSOT：P5 Workflow / Command / Approval](../changes/2026-11-16-p5-workflow-command/summary.md)
- [变更 SSOT：P5 工作流定义管理（admin 面）](../changes/2026-11-17-p5-workflow-definition-admin/summary.md)
- [变更 SSOT：P5 最小前端批次](../changes/2026-11-17-p5-workflow-ui/summary.md)
