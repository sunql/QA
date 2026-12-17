# A02 · P1-01 执行清单与结论（tasks）

| 项 | 执行清单内容 | 登记 | 结论 | 证据 |
|---|---|---|---|---|
| **A02.01** | R1 对照 `chat-event-baseline.json` 跑旧事件守卫；先核 #221，若未合并只做独立适配及契约测试，禁止复制分支代码 | **已有证据（复用）** | 通过。main `8234970b` 已含 #221 编排执行号与旧基线；未移植任何未合并分支代码 | `test_p101_chat_event_baseline.py`（2 passed）、`test_p101_execution_id_entries.py`（2 passed）；`test_p103_dependency_contract.py`（10 passed） |
| **A02.02** | R2 沿 L4 将外层执行号传 Runtime 直调及 API；无父上下文独立问答只生成一次；编排使用 run.id，关联上级与 stepId，存量未知不伪造 | **需修改 → 已改并实测** | 完成。新增统一上下文；L4 在 Agent Loop 前取号；Agent 直调独立建号/外层复用；doc_qa/wiki_qa 持久化 assistant `execution_id`；编排 Runner 上下文 `executionId=UUID(run.run_id)` + `parentExecutionId`（仅外层存在时）+ `stepId=PLAN/TOOL step.id` | `TestV1301ExecutionIdConsistency`（6 passed）、`TestOrchestrationContextAssociation`（1 passed） |
| **A02.03** | 抽取统一执行上下文（主体/权限版本/会话/取消信号/证据收集器）；计划/执行/回答分步给共享逻辑；保留同步与流式适配器；采购特有规则移到场景适配 | **需修改 → 已改并实测** | 完成单步共享壳 + 采购问题预处理适配器（`ProcurementScenarioAdapter`）；同步/流式仍各自渲染；`executionStage` 打点 plan/execute/answer/chart。**残差**：多步内部子阶段未逐一包 stage 壳（复用执行号与 run id，事件序不变） | `test_v13_a02_execution_context.py`（29 passed）、`test_chat_sync/stream/...` 回归；`shadow-diff.jsonl` 7 场景一致 |
| **A02.04** | 接 A01 两阶段取证和 A03 证据落库；重试幂等键区分逻辑请求与尝试；取消后停止模型和工具、不追加成功事件；实际调用逐次计量 | **部分完成 / 外部待验（A01/A03 未合并）** | A02 侧完成：`retrieval_execution_port.py` 契约与两阶段协调器；`Idempotency-Key` 逻辑请求幂等 + attemptKey；取消信号/检查点；METRIC 证据执行号 + 证据收集器；shadow 抑制证据写入；计量保留。**待验**：A01 真实 `entry_adapter` 接线（PR #224 合并后）；A03 claim/原文映射（未开始） | `TestV1302CancelAndIdempotency`（5 passed）、`TestTwoPhaseRetrievalPort`（7 passed）、`TestEvidenceCollectorIntegration`（2 passed）、取消/幂等集成用例 |
| **A02.05** | R3 相同快照回放旧事件和新候选；屏蔽随机时间但保留顺序、引用、错误、持久化次数；旁路禁止二次写业务 | **需修改 → 已改并实测** | 完成。7 场景（chat 同步/流式/多轮/重试/取消、doc_qa、wiki_qa）× 3 模式；`legacy == candidate`（differences=[]）；shadow 业务写入 0、计量保留 | `shadow-diff.jsonl`（7 行，4.4K+）、`persist-count.csv`（22 行）；`test_v13_a02_shadow_replay.py`（默认断言 1 passed） |
| **A02.06** | R4 按入口分流、差异和切回演练；先 Chat 同步与流式，再 Agent，最后 API；未批准仅测试环境演练 | **需修改 → 已改并实测（仅测试环境）** | 完成测试环境回退演练：候选→legacy 逐入口成功；已写执行号保留；跨模式幂等重试回放同一执行号；流式候选事件序 == 基线；Agent 审计执行号一致。**未启用任何生产开关** | `TestV1306RollbackDrillByEntry`（1 passed）；`rollback.md` |

## 专项交付

| 文件 | 状态 | 说明 |
|---|---|---|
| `event-contract.md` | 已产出 | 交 A03/A05，后续 P1-04/06 |
| `shadow-diff.jsonl` | 已产出（实测生成） | 7 场景归一化对照 |
| `persist-count.csv` | 已产出（实测生成） | 场景×模式持久化计数 |

## 未执行项与原因

| 项 | 状态 | 原因 | 复跑条件 / 命令 |
|---|---|---|---|
| A01 真实统一检索接入联调 | 外部待验 | PR #224 未合并（禁止移植其代码） | A01 合并后：`cd backend && uv run pytest app/tests/unit/test_v13_a01_entry_adapter.py app/tests/unit/test_v13_a02_execution_context.py`；把 `RetrievalPort` 实现指向 `entry_adapter.retrieveEntryEvidence` |
| A03 逐结论证据映射与原文回查 | 外部待验 | A03 包（W2–3）未开始/未合并 | A03 合并后跑其 `claim-map.jsonl` / `locator-check.csv` 套件并核对 `execution_id` 关联 |
| D04 受控路由 | 外部待验 | D04 未合并；本包不做模型路由策略 | D04 合并后核对 `usage-diff.csv` 与 Chat 计量 |
| 生产开关启用 | **未执行（禁止）** | 未获 G1/G2 与发布批准；任务书禁止 | 获批准后按入口顺序灰度（Chat 同步/流式 → Agent → API） |
| 覆盖率全量门禁 | 未在本机跑 | 仓库规则：执行体不跑全量覆盖率（挂死风险），由 CI 分片给出门槛 80% | CI backend 分片 |
