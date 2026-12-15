# P1-03 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动清单

| 文件 | 改动 | 对应 |
|---|---|---|
| `backend/app/services/policy_decision_recorder.py` | 新增 `stepDependencyScope(stepId)` / `peekStepDecision` / `peekStepDecisions` / `currentStepId`；`recordPolicyDecision` 在步作用域内按 stepId 记录（同 stepId 覆盖）；`clearPolicyDecision` 清 last+当前步+全部步骤快照 | T01/T03/T04 |
| `backend/app/services/execution_recorder.py` | `recordExecution` 建立新执行号时调用 `clearPolicyDecision()`（清上一步骤/上一轮/取消残留，X02） | T04/X02 |
| `backend/app/services/multi_step_persist_hooks.py` | 新增 `stepDependencyId(runId, stepRow, index)`（优先 DB `multi_step_step.id`）与 `readPolicyVersionForSteps(session)`；续跑 adopt 时补 `recordExecution(run.id)` | T03/T04 |
| `backend/app/services/chat_helpers.py` | `buildStepsSnapshot` / `multiStepSummaryPersistFields` 支持 `stepDependencies` + `policyVersion`，为每步写入 `steps_snapshot[].dependency`（dependency-v1；无快照⇒null） | T01/T03/T04 |
| `backend/app/services/chat_multistep.py` / `chat_stream_multistep.py` | 数据步执行包 `stepDependencyScope(depStepId)`；收集 `peekStepDecision(depStepId)` 到 `stepDependencies`；汇总落库透传（流式/非流式同源） | T02/T04 |
| `backend/app/services/history_visibility.py` | 多步 `_stepsSnapshotNoLongerAllowed` 增加逐步指纹比对（任一 step narrowed ⇒ 隔离整条回答）；`_dependencyStatus` 支持多步逐步合取（complete/narrowed/unknown）；新增 `_stepsDependencyStatus` | T06/T07/X01/X03 |
| `backend/app/tests/unit/test_policy_decision_recorder.py` | + 逐步记录/重试覆盖/清理单测 | T01/T03/X02 |
| `backend/app/tests/integration/test_p103_dependency_contract.py` | + `TestStepDependencySnapshots`（两步落库、并发任务隔离、X01 历史隔离、X03 旧记录 unknown） | T02/T04/T07 |

**无迁移**：复用 `session_message.steps_snapshot` JSONB 承载每步 dependency；旧三列
（0209/0210）保持原样兼容读取；未编辑 0209。

## 2. 数据形状（steps_snapshot[].dependency，dependency-v1 v1.2）

```json
{
  "contract": "dependency-v1",
  "stepId": "<multi_step_step.id 或 runId:step:i>",
  "executionId": "<run id / 单步执行号>",
  "datasourceId": 1,
  "fingerprint": "<PermissionDecision.policyVersion 16hex>",
  "policyVersion": 42,
  "assets": ["v1:UNKNOWN:THBI:ZJTH:PRECEIPT"],
  "integrity": "complete",
  "documentVersions": [],
  "semanticReleaseId": null
}
```

- 单步继续写 `session_message.policy_fingerprint / policy_version / policy_assets`（兼容）；
- 多步汇总消息：顶层三列仍按旧口径取 last（兼容旧读者），**逐步**依赖在
  `steps_snapshot[i].dependency`；聚合步/失败步 dependency=null；
- 同一步重试：`stepDependencyScope` 进入时清该 stepId 旧槽；`recordPolicyDecision`
  覆盖同 stepId ⇒ 仅一份有效依赖；DB 上 `multi_step_step` 唯一 `(run_id, step_index)`
  保证 stepId 稳定不重复；
- 旧记录（无 dependency 字段）：读取为 `unknown`（不默认有权/complete），可见性沿用
  既有资产级核对（避免误隔离存量）；**不得**回填当前指纹。

## 3. 消费口径（J03）

- 单步：指纹相等 ⇒ complete；不等 ⇒ narrowed ⇒ 隔离；缺失 ⇒ unknown。
- 多步：逐 step 比对 `dependency.fingerprint` 与当前重算指纹；任一 narrowed ⇒
  整条回答隔离（复合事实不可拆），回复中 steps_snapshot 被清（不泄内容），
  原存储行仍保留各步 dependency 供审计/后续拆分；全 complete ⇒ complete；
  任一步缺失/不可算 ⇒ unknown。
- 单调 `policyVersion` 仅作缓存失效/诊断，不替代指纹（P0-07 边界保持）。

## 4. 兼容与边界

- 异步子任务：ContextVar 在 task 内自动传播；记录写在本任务上下文不污染父/兄弟任务
  （`test_x02_concurrent_tasks_and_new_execution_isolated` 验证）。
- 请求/取消残留：`recordExecution` 在每个新执行建立时清空旧快照（单步
  `beginExecution`、多步 `_openRun`、续跑 adopt 均覆盖）。
- 旧版单步三列、旧多步 steps_snapshot 无 dependency 的读取行为保持兼容。
- 未实现（后置）：T05 文档版本/页框/锚点；完整 T04～08 的 claim↔evidence 逐结论
  绑定与 C01–04/C06–07 全链路（已有 0210/0211 支撑，按 executionId/stepId 关联）。
