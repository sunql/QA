# P1-03 统一证据链（首批快照）— V1.2 批次汇总

## 工作包信息

```
工作包  P1-03 统一证据链（派单序号 05/09，V1.2 增量）
基线    origin/main 6edf8468（计划审查基线 d4dfb459）
分支    feat/p1-03-evidence-batch1（未 push、未合并；任务书限制）
结论    最小快照（逐执行/逐步依赖）可交接给 P0-09；T05 与完整 T04～08 仍开放
```

## 实际改动文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/policy_decision_recorder.py` | 逐步依赖载体：`stepDependencyScope` / `peekStepDecision` / `peekStepDecisions`；同 stepId 覆盖；clear 全清 |
| `backend/app/services/execution_recorder.py` | 新执行号建立时清旧权限快照（跨轮/取消残留 X02） |
| `backend/app/services/multi_step_persist_hooks.py` | `stepDependencyId`（优先 `multi_step_step.id`）、`readPolicyVersionForSteps`；续跑 adopt 补执行号 |
| `backend/app/services/chat_helpers.py` | `buildStepsSnapshot` / `multiStepSummaryPersistFields` 写入每步 `dependency`（dependency-v1） |
| `backend/app/services/chat_multistep.py` / `chat_stream_multistep.py` | 数据步包 `stepDependencyScope`、收集逐步快照、汇总落库透传（流式/非流式同源） |
| `backend/app/services/history_visibility.py` | 多步逐步指纹比对：任一 step narrowed ⇒ 整条隔离；逐步状态合取 complete/narrowed/unknown |
| `backend/app/tests/unit/test_policy_decision_recorder.py` | 逐步记录/重试覆盖/清理单测 |
| `backend/app/tests/integration/test_p103_dependency_contract.py` | 两步落库、并发/新执行隔离、X01 历史隔离、X03 混读 unknown |

无迁移、无数据写入、未改 0209。

## 未重写的现有能力（复用）

单步三列快照（0209）、执行号（0210）、证据绑定/claim_evidence（0211）、语义/工具版本（0212）、
`HistoryVisibility` 统一求值器、P0-07 指纹/版本区分、P0-08 二次授权。

## 测试结果

| 集合 | 结果 |
|---|---|
| P1-03 六套件（dependency_contract / p0_09_t01 / p103_t02 / p103_t04 / unit recorder / unit steps_snapshot） | **62 passed**（exit 0） |
| 多步快照落库回归（流式/非流式/单步 3 节点） | **3 passed**（exit 0） |
| 定向覆盖率（changed 两模块） | `policy_decision_recorder.py` 93%、`execution_recorder.py` 87%（29 passed） |
| `git diff --check` | exit 0 |

## 专项交付物

| 文件 | 内容 |
|---|---|
| `dependency-v1.json` | v1.2 契约：四样例（单步/两步/旧记录/无数据）+ 字段字典 + 存储/缺失语义 |
| `step-map.csv` | 样例步骤映射（step_id/execution_id/datasource_id/assets/fingerprint/version/integrity/status） |
| `j03-handoff.md` | 给 P0-09 的字段字典、读取约定、兼容/回退、后续 claim/evidence 接入位置 |

## 给 P0-09 的交接要点

- 单步：读 `session_message.policy_fingerprint`（兼容不变）；
- 多步：读 `steps_snapshot[].dependency` 逐 step 比对指纹；任一 step `narrowed`
  ⇒ 整条隔离，存储行中其余步骤 dependency 仍可识别；
- 缺 dependency（旧记录）⇒ `unknown`（不默认有权）；可见性保持既有资产级口径；
- 不要用单调 `policyVersion` 代替 `fingerprint`；不要重写交付过滤（复用
  `HistoryVisibility` 与 `p007_barrier_fixture.py`）。

## 未解除阻塞 / 待决

1. **T05 定位原文**（文档版本/页框/图片锚点）：等 P1-02 + PDF/Excel 就绪，契约已留
   `documentVersions` 空位。
2. **完整 T04～08**：claim↔evidence 逐结论绑定、七类样例、C01–04/C06–07 全链路
   验收需 P1-02 稳定检索；按 `executionId` + `stepId` 关联（0210/0211 已具备）。
3. **多步真实 LLM 全链路的逐步依赖**：本批以 guard+recorder+store 集成验证和多步快照
   落库回归覆盖；完整真实流程另在联调中验证。
4. **CI 全量门禁**：本包未 push；合并后由 CI 运行。
