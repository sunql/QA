# ONT-05 状态转换表

## 1. 能力（`ont05_capability.status`）

| 起始 | 动作 | 目标 | 条件 / 说明 |
|---|---|---|---|
| ENABLED | `disableCapability`（admin） | DISABLED | 写 `disabledReason` + 隔离审计；历史行保留可查；不再进入可选绑定列表 |
| DISABLED | —— | —— | 不可再绑定（409 `CAPABILITY_DISABLED`）；执行/恢复最终点复查阻断 `ACTION_DISABLED` |

## 2. 预览（`ont05_preview.status`）

| 起始 | 触发 | 目标 | 说明 |
|---|---|---|---|
| VALID | 同 org/object/item/action 出现不同摘要的新试算 | INVALIDATED | 修改目标/版本/规则 ⇒ 旧预览立即作废 |
| VALID | 授权前重算摘要不一致 | INVALIDATED | `PREVIEW_STALE`（409） |
| VALID | 执行时对象/版本漂移 | INVALIDATED | 需重新试算 |
| VALID | 模拟提交成功 | CONSUMED | 与 `ont05_simulation_result` 同事务 |
| INVALIDATED / CONSUMED | —— | —— | 不可申请授权（`PREVIEW_STALE`） |

## 3. 沙箱授权凭据（`ont05_grant.status`）

| 起始 | 动作 | 目标 | 条件 / 说明 |
|---|---|---|---|
| （无） | `POST /grants` | PENDING | 预览 VALID + 本人 + 摘要一致；TTL 300s；`approver=NULL` |
| PENDING | `approve` | APPROVED | 同组织 + `ONT05_APPROVER`/admin + actor≠operator；过期/漂移拒绝 |
| PENDING | `reject` | REJECTED | 同上；时间线 AUTHORIZE FAIL |
| PENDING | `approve` 时已过期 | EXPIRED | 409 `GRANT_EXPIRED` |
| APPROVED | `revoke` | REVOKED | 同组织 + 审批员/admin + 非操作者；不删除已完成模拟 |
| APPROVED | 执行点撤销 / 过期 / 漂移 | （已为 REVOKED）/ EXPIRED / STALE | 执行失败并记录原因；漂移含工具版本切换/对象改动 |
| APPROVED | 执行提交成功 | CONSUMED | 与模拟结果同事务；之后 `revoke` 409 `GRANT_NOT_REVOCABLE` |
| REJECTED / REVOKED / EXPIRED / STALE / CONSUMED | —— | —— | 不可批准/撤销；重复执行按意图状态处理 |

> 数据库层 CHECK：`approver IS NULL OR approver <> operator`（禁止自批写入）。

## 4. 意图（`ont05_intent.status`）与运行（`ont05_run.status`）

| 意图起始 | 触发 | 意图目标 | 运行目标 | 备注 |
|---|---|---|---|---|
| （无） | 试算 PASS | DRAFT | DRY_RUN | 事件 `DRY_RUN/PASS`；无 grant/simulation |
| （无） | 试算 REJECT | DRAFT | BLOCKED | 事件 `BLOCKED/FAIL`（规则拒绝）；预览 INVALIDATED |
| DRAFT | 申请授权 | DRAFT | PENDING_GRANT | 事件 `AUTHORIZE/INFO GRANT_REQUESTED` |
| DRAFT | 批准 | DRAFT | GRANTED | 事件 `AUTHORIZE/PASS` |
| DRAFT | 驳回 | DRAFT | REJECTED | 事件 `AUTHORIZE/FAIL GRANT_REJECTED` |
| DRAFT | 原子抢占成功（tx1） | CLAIMED | CLAIMED | 条件 UPDATE `WHERE status='DRAFT'`；事件 `EXECUTE/INFO CLAIMED` |
| DRAFT | 抢占竞争失败 | 不变 | 不变 | 若已 COMMITTED ⇒ 返回原 `simulationId`；若 CLAIMED ⇒ 等待提交（≤5s） |
| DRAFT | 请求参数/目标冲突或对象/版本漂移 | DRAFT（参数冲突）或 BLOCKED（对象/版本） | 不变 / BLOCKED | 写时间线 BLOCKED FAIL + 隔离审计；处理器 0 |
| CLAIMED | 最终执行点重验通过 + 模拟登记提交 | COMMITTED | SIMULATED | 同事务写 `ont05_simulation_result` + 审计 + 事件 `EXECUTE/PASS`；grant=CONSUMED |
| CLAIMED | 最终执行点重验失败（撤权/撤销/过期/禁用/版本/对象/规则） | BLOCKED | BLOCKED | 事件 `BLOCKED/FAIL reason`；处理器 0；grant 视原因置 STALE/EXPIRED |
| CLAIMED | 恢复：依赖失效 | BLOCKED | BLOCKED | 事件 `RECOVER/FAIL reason`；处理器 0 |
| CLAIMED | 恢复：依赖仍有效但无法证明是否已执行 | FROZEN | FROZEN | `STATE_UNVERIFIABLE` 待核查；处理器 0；不盲重试 |
| COMMITTED / BLOCKED / FROZEN | 重复执行 / 恢复 / 查询 | 不变 | 不变 | 幂等返回已有结果或失败原因 |

## 5. 绑定（`ont05_object_binding.revision`）

| 动作 | expectedRevision | 结果 | 说明 |
|---|---|---|---|
| 新建 | 0 | revision=1 | 仅注册且启用的能力 |
| 更新 | 当前 revision | revision+1 | 任何能力版本/角色/启停变化 ⇒ 旧 grant 版本不一致 ⇒ 失效 |
| 更新 | ≠ 当前 revision | 409 `REVISION_CONFLICT` + currentRevision | 原绑定保持原样 |
