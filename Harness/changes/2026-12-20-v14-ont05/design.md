# ONT-05 · 设计（契约 / 配置 / 迁移 / 隔离执行）

## 1. 版本裁决与硬边界

- 所有通用动作**只在隔离沙箱**验证：不创建采购草稿、真实工作流、催交单、消息、履约任务或 ERP/SRM 请求。
- **总开关**：`ENABLE_ONTOLOGY_ACTIONS`（`Settings.enableOntologyActions`，默认 `False`）。关闭时路由整组不注册（404）。
- **非沙箱即使误开也拒绝**：`ont05_policy.assertSandboxEnabled()` 检查
  1) 总开关打开；2) `APP_ENV == "test"`；3) 数据库名匹配 `^qa_metadata_test($|_)`。
  任一不满足 ⇒ 403（`details.code = SANDBOX_DISABLED / NOT_SANDBOX_ENV / NOT_SANDBOX_DB`），**在处理前**拒绝（不写任何表）。
- **唯一允许写隔离账本的执行体**：`ont05_simulation.SimulationProcessor`（只计数 + 返回确定性模拟结果）；
  真实业务表 / 工作流 / outbox / 队列 / 外发**零触碰**（探针逐例断言，见 `verification.md`）。
- **未放宽通用只读执行器**：`agent_orchestration_validation.READ_ONLY_HANDLER_REFS` 未改。

## 2. C6 契约

### 输入（`ActionDryRunRequest` / `ActionExecuteRequest`，`extra="forbid"`）

| 字段 | 说明 |
|---|---|
| `objectCode` | 对象 code（服务端大写规范化） |
| `itemCode` | 目标明细（沙箱对象实例） |
| `actionId` | 已注册动作名（非注册 ⇒ 422 `ACTION_NOT_REGISTERED`） |
| `params` | 候选参数（按能力 `paramsSchema` 限制字段 / 类型 / 长度 / 单位 / 默认值） |
| `grantHandles` | 授权实例句柄集合（执行必填；本包沙箱仅支持 1 个 grantId） |
| `intentId` | 服务端签发的逻辑意图标识（执行必填；跨入口复用，不依赖 requestId） |
| `bindingVersion` / `toolVersion` | 客户端期望的绑定 / 工具版本；不匹配 ⇒ 409 `VERSION_MISMATCH` |
| `requestId` | 请求追踪号（**不入幂等键**） |
| `entryPoint` | `WEB` / `AGENT`（仅观测，不入摘要/幂等键） |

> 禁止前端传入 `organizationCode` / `role`：DTO `extra="forbid"` ⇒ 422；身份、组织、角色、环境一律服务端解析。

### 输出（`ActionDecisionRead`）

`executionId` / `runId` / `intentId` / `previewId` / `decision` / `reasonCode` /
`intentSummary` / `versions` / `targetQty` / `ruleConclusion` / `expiresAt`（有效期）/
可选 `grantId`、`simulationId`；兼容字段 `draftId`、`businessTaskId` **始终为 `null`**。

标识各自独立（UUID）；**响应不下发任何可重放秘密**（授权凭据只在服务端验证，审批/执行均依赖已认证身份 + 服务端重查）。

## 3. 数据模型（迁移 `0221_ont05_sandbox.py`，down_revision `0220`，单 head）

| 表 | 用途 | 关键约束 |
|---|---|---|
| `ont05_capability` | 已注册规则/只读函数/受控动作（版本化，白名单 handler） | UNIQUE(kind,name,version)；CHECK kind/status/version |
| `ont05_object_binding` | 对象 ↔ 能力绑定 | UNIQUE(object_code,kind,capability_name)；revision ≥1 |
| `ont05_sandbox_object` | 沙箱对象实例（组织 A/B 同号 X-01） | UNIQUE(org,object,item)；CHECK status OPEN/CLOSED |
| `ont05_preview` | 只读试算预览（VALID/INVALIDATED/CONSUMED） | UNIQUE(preview_id) |
| `ont05_grant` | 沙箱授权凭据（PENDING/APPROVED/REJECTED/REVOKED/EXPIRED/STALE/CONSUMED） | CHECK `approver IS NULL OR approver <> operator`（数据库层禁自批） |
| `ont05_intent` | 幂等意图账本 | UNIQUE(intent_id)、UNIQUE(idempotency_key)、**UNIQUE(sandbox_mode, organization_code, principal, action_id, canonical_digest, intent_id)** |
| `ont05_simulation_result` | **隔离测试账本**（模拟结果） | UNIQUE(simulation_id)、UNIQUE(intent_id) |
| `ont05_run` / `ont05_run_event` | 运行与脱敏时间线 | UNIQUE(run_id)、UNIQUE(run_id,seq) |
| `ont05_sandbox_audit` | 隔离审计（不写 `audit_log` / `audit_outbox`） | decision ALLOW/DENY |

- **零数据写入**：升级后为空表；`downgrade` 逆序 drop。
- **与 ORM 双向一致**：ORM `app/domain/ont05_models.py` 在 `models.py` 末尾 import；已通过 `test_orm_check_constraints.py` / `test_orm_schema_ssot.py` / `test_schema_drift.py` / `test_check_schema_drift.py` 回归（单 head=0221）。
- **回滚建议**：优先关开关 + 禁用绑定 + 撤销未决授权（保留隔离审计）；不建议直接 `downgrade` 删表（删隔离审计）。

## 4. 规范化与摘要（试算 / 授权 / 执行共用同一逻辑）

`computeCurrentState`（`ont05_common.py`）与 `ont05_dry_run_service` 共用 `ont05_policy`：

- **目标规范**：`objectCode`/`itemCode`/`actionId` 去空白 + 大写；`normalizeTargets` 排序去重。
- **参数规范**：按能力 schema 限定 `allowedFields` / `required` / `types` / `maxLength` / `defaults` / `units`；
  数值统一 4 位小数；单位缺省 `EA`、大写；拒绝脚本 / URL / 动态导入 token（逐字段递归扫描）。
- **意图摘要**绑定：沙箱模式、组织、操作者、对象、目标、对象修订、目标数量、参数、规则/函数/动作版本、
  规则/函数绑定版本、动作绑定版本、工具版本、策略版本 `ONT05-POLICY-V1`、语义版本 `ONT05-SANDBOX-V1`、规则结论。
  规范 JSON（`sort_keys + 紧凑分隔`）SHA-256 = `canonicalDigest`。
- **幂等键** = SHA-256(`sandboxMode, organization, principal, actionId, canonicalDigest, intentId`)；
  **不含 `requestId` / `entryPoint`**；服务端在试算时签发 `intentId` 并在同一摘要下复用（跨入口）。

## 5. 流程与事务边界

### 5.1 只读试算（T04）

`POST /api/v1/ontology-actions/dry-run`：
解析身份+组织（必须 DB 用户且**唯一组织**，多/零组织 ⇒ 422 `AMBIGUOUS_TARGET`）→ 加载沙箱实例（仅本组织）→
解析能力/绑定（含禁用状态）→ 角色校验 → 版本校验 → 参数规范 + 权威值比对（不等 ⇒ 409 `TAMPERED_PARAMETER`）→
只读函数取权威量 → 规则求值 → 计算摘要 → **作废旧预览**（同 org/object/item/action 且摘要不同 ⇒ INVALIDATED）→
创建/复用 `DRAFT` 意图 + 预览 + 运行 + DRY_RUN 事件并提交。
**不写 grant / simulation / 真实业务表**；规则拒绝返回 200 `decision=REJECTED` + `reasonCode`，预览状态 `INVALIDATED`。

### 5.2 授权（T05）

- `POST /grants`：仅预览操作者本人；预览必须 `VALID`；按当前状态重算摘要，不一致 ⇒ 预览失效 + 409 `PREVIEW_STALE`；生成 `PENDING` 凭据（TTL 300s）。
- `POST /grants/{id}/approve|reject`：须同组织 + 角色 `ONT05_APPROVER`（或 `admin`）；**操作者 != 审批人**（先判自批 ⇒ 403 `SELF_APPROVAL`，DB CHECK 兜底）；批准前重验过期/摘要漂移。
- `POST /grants/{id}/revoke`：仅 `APPROVED` 可撤销（`CONSUMED` 不可改写已完成模拟结果）；写入 `revokedBy/revokedTime/revokeReason` + 时间线事件 + 隔离审计。

### 5.3 执行（T05/T06）

`POST /execute` 两阶段：

1. **前置校验**（请求字段/参数与意图一致、版本、对象修订/状态/数量）：任意不一致 ⇒ 记录时间线/审计并拒绝；
   改动参数/目标 ⇒ 409 `INTENT_CONFLICT`（不新增结果）；对象/版本漂移 ⇒ 旧凭据置 `STALE`、预览 `INVALIDATED`、意图 `BLOCKED`，必须重新试算。
2. **原子抢占**（事务 1）：`UPDATE ont05_intent SET status='CLAIMED' WHERE intent_id=? AND status='DRAFT'`，提交；写运行 `CLAIMED` 事件。
   - 竞争失败方：若意图已 `COMMITTED` ⇒ 直接返回原 `simulationId`；若 `CLAIMED` ⇒ 轮询等待提交（≤5s）后返回原结果（并发重复方查回同一结果）。
3. **最终执行点重验**（事务 2，全部 `populate_existing` 直读 DB，无缓存绕过）：
   身份/角色/组织仍有效（撤权 ⇒ `ROLE_REVOKED`）→ 动作/绑定/依赖能力仍启用（禁用 ⇒ `ACTION_DISABLED` / `BINDING_DISABLED` / `CAPABILITY_DISABLED`）→
   凭据仍 `APPROVED` 未过期未撤销（`GRANT_REVOKED` / `GRANT_EXPIRED` / `GRANT_REJECTED` / `GRANT_NOT_APPROVED` / `GRANT_MISMATCH`）→
   版本一致（`VERSION_MISMATCH`）→ 对象仍开放且修订/数量一致（`OBJECT_REVISED` / `OBJECT_CLOSED`）→ 规则仍 PASS。
   失败 ⇒ 意图/运行置 `BLOCKED`，写脱敏时间线 + 隔离审计，**处理器调用 0**，409 带 `details.code`。
4. **模拟登记**：调用 `simulationProcessor.register`（一次）→ 同事务写 `ont05_simulation_result` + 审计 + EXECUTE PASS 事件 →
   `intent=COMMITTED`、`grant=CONSUMED`、`preview=CONSUMED`、`run=SIMULATED`，提交。
   提交后注入丢响应（测试钩子）⇒ 换 `requestId` 重放仍按原键查回同一 `simulationId`，处理器计数不增。

### 5.4 运行追踪与恢复（T07）

- `GET /runs/{runId}`：同组织可见；返回状态、唯一 `simulationId` 或失败原因、版本、事件时间线
  （`stage/outcome/reasonCode/versions/redactedRefs`）；**不返回原始对象/明细 code**（仅不可逆短摘要）；跨组织 404。
- `POST /runs/{runId}/recover`：仅处理 `CLAIMED`（抢占后中断）：
  重新直读身份/角色/能力/绑定/凭据/对象（`populate_existing`）；
  任一失效 ⇒ `BLOCKED` + 原因（如禁用后 `ACTION_DISABLED`）；全部仍有效但无法证明处理器是否执行 ⇒ `FROZEN / STATE_UNVERIFIABLE` 待核查；
  **绝不调用处理器、绝不盲重试**；重复恢复幂等返回当前状态。

## 6. 配置面（T03 后端 + 工作台页签）

- `GET /capabilities?objectCode=`：返回能力（含禁用状态/原因/可用位）+ 绑定（含能力版本、`effectiveAvailable`、历史保留）。
- `POST /capabilities`（admin）：仅白名单 handler；拒绝脚本/URL/动态导入；参数 schema 只允许
  `allowedFields/required/types/maxLength/defaults/units`。
- `PUT /bindings`（admin）：仅绑定存在且启用的注册能力；角色列表校验（≤20、格式、拒绝危险 token）；
  `expectedRevision` 乐观并发（0=新建，冲突 ⇒ 409 `REVISION_CONFLICT` + `currentRevision`）。
- `POST /capabilities/{id}/disable`（admin）：置 `DISABLED` + `disabledReason`；最终执行/恢复点重读生效；不进入可选列表但保留可查。
- 前端：`ObjectActionsPanel` 注册为工作台公共页签 `ontologyActions`（探测 404 隐藏）；分三类展示版本/参数来源/角色/状态/禁用原因；
  仅可选注册且启用能力；客户端拒绝脚本/URL/动态导入；409/403/超时提示；中英文键齐备。

## 7. 已知取舍与未覆盖

- 本包沙箱只用**一个**动作实例（`SIM_ITEM` / `X-01`、`X-02`）与 3 个内置 handler；不开放任意脚本/URL/动态导入。
- **未接 P1-04 语义版本**：版本快照使用本包常量 `ONT05-SANDBOX-V1` 与绑定/能力版本；真实语义版本对接待上游交付。
- **未接 P1-06 执行上下文 / ONT-04 授权实例**：沙箱 grant 是隔离实现，不代表 ONT-04 已交付；真实联调阻塞（见 tasks.md）。
- **未接 P1-08 应用清单**：两只读应用动作集合为空的要求由后端未开放应用动作入口保证；清单对接留 P1-08。
- 真实工作台/Agent 运行详情联动：本包提供独立 `/runs/{runId}` 脱敏时间线与 `entryPoint=WEB|AGENT` 契约；
  真实 Agent 运行记录关联待 P1-06/前端联调。
