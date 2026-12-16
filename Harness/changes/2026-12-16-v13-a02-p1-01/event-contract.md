# 事件与执行号契约（event-contract）—— A02 · P1-01

> 交付对象：A03（证据映射）/ A05（融合验证）、后续 P1-04 / P1-06。
> producer：`feat/v13-a02-p1-01` 提交 `f663b6dfe1cd3a5808bd6f97962fdf0128353e55`；
> 消费者：A03/A05/后续包通过 `executionId` 关联一次运行及其证据/步骤/持久化记录。

## 1. 入口 → executionId 字段

| 入口 | 对外字段 | 持久化记录 | 取号口径 | 本轮实测 |
|---|---|---|---|---|
| Chat 同步 `POST /api/v1/chat` | `ChatResponse.executionId`（camelCase；JSON string，无数据执行为 null） | `session_message.execution_id`（仅 assistant 行）、`session_query_state.last_execution_id`、`evidence.execution_id` | 本轮真正执行查询时 `beginExecution`；无父上下文只生成一次；逻辑幂等请求由 `uuid5(sessionId:Idempotency-Key)` 派生 | `test_chat_sync_execution_id_matches_persisted_message` |
| Chat 流式 `POST /api/v1/chat/stream` | `done.executionId`（仅 done 帧；meta/sql 阶段无号可给） | 同上（assistant 行与完成时的执行号一致） | 同上（流式适配器） | `test_chat_stream_done_execution_id_matches_persisted_message` |
| Chat 多步续跑 `POST /api/v1/chat/multi-step/{runId}/resume` | `done.executionId`（本轮补齐） | `multi_step_run.id` 为执行号，各步证据/最终消息共享 | 编排层 `recordExecution(ExecutionSnapshot(executionId=run.id))` | 基线 + 既有多步测试 |
| Agent 编排 `POST /api/v1/agent-runs` / 查询 | `AgentRunCreated.executionId` / `AgentRunRead.executionId` = `runId` | `agent_orchestration_run.run_id`；Runner 上下文 `executionId=UUID(run.run_id)`、`stepId=PLAN/TOOL step.id`、`parentExecutionId=外层已有执行号或 null（存量未知不伪造）` | 编排 run 自带 `run_id` | `test_runner_uses_run_id_and_associates_parent_and_step_id` |
| Agent 直调 `POST /api/v1/agents/{code}/run` | `AgentRunRead.executionId` | `audit_log`（`entity_type=agent_run_log`）`after_json.executionId`；工具证据 `evidence.execution_id`；Chat 内调起时同一把号写入 `session_message.execution_id` | 上下文已有 ⇒ 复用外层；无上下文 ⇒ 新建一次 | `test_agent_runtime_execution_id_matches_audit_record`、`test_agent_runtime_standalone_generates_execution_id_once` |
| API 直调 doc_qa / wiki_qa | `qa_meta.executionId` | `session_message.execution_id`（仅 assistant 行；channel=`doc_qa`/`wiki_qa`） | `currentOrNewExecution()`：同上下文复用，否则新建一次 | `test_doc_qa_execution_id_matches_persisted_message`、`test_wiki_qa_execution_id_matches_persisted_message` |
| L4 Agent Loop（Chat 内） | 复用 Chat 入口字段 | L4 消息 `session_message.execution_id` 与工具证据同一把号 | `_callAgentLoop` 前 `currentOrNewExecution(datasourceId=...)` | 代码路径 + `test_cancel_stops_l4_model_and_tools` |

约束：
- 执行号对外一律字符串（UUID 形态）；`ChatResponse.execution_id` before-validator 归一 UUID → str。
- 同一 session 内 `(session_id, execution_id)` 唯一键只允许一条 assistant 行（user 行 `execution_id` 恒 NULL）；重复投递命中既有行 ⇒ 回放，不重复写。
- 未知为 NULL / None，不回填、不伪造；编排存量 run 无父记录时 `parentExecutionId=None`。

## 2. 事件顺序（旧链路基线，开关关闭时逐字不变）

- 同步：HTTP 200 + `docs/1211/1214/P1-01/chat-event-baseline.json` 的 32 键（含 `executionId`）。
- 流式（单步查询）：`meta → class_recall → multi_step_plan → step_plan → plan → sql → chart → data_quality → token × 3 → step_result → done`（13 帧）。
- 取消/断连（legacy）语义保持不变：客户端断开后由 background 兜底写入 interrupted 消息 + 查询状态（基线 `framesBeforeAbort=1 / messageCountAfterAbort=2`）。
- 多轮 / 重试（不带 `Idempotency-Key`）语义保持不变：同会话第 2 轮 `turn_count=2`、消息 4 条、重试为新执行号。
- 新增字段均为加性：旧客户端可忽略 `executionId`（`TestV1303OldClientCompatibility`）。

## 3. 取消契约

- `CancellationSignal`（共享于 `ExecutionContext.cancelSignal`）；`ExecutionCancelledError` 继承 `BaseException`（不被各 `except Exception` 降级路径吞掉）。
- 置位来源：`/chat/stream` 断连 watcher（`request.is_disconnected()` 轮询，`watchDisconnectForCancellation`）或显式调用。
- 检查点：阶段入口（`executionStage`）、L4 每轮模型调用前与每个工具前、两阶段 plan→sql 之间、SQL 失败回灌重试前后、流式回答逐块读取前。
- 取消后：停止发起后续模型/工具调用；不追加 `done` 成功帧；不写成功消息（H4 已下发片段仍按 legacy 由 background 写 interrupted 兜底）。
- 实测：`test_cancel_stops_l4_model_and_tools`（`llm→tool` 各 1 次后抛 `ExecutionCancelledError`）、`test_stream_cancel_stops_model_and_appends_no_done`（无 done、模型仅 1 次、消息 0）。

## 4. 幂等与尝试

- **逻辑请求**：`sessionId + Idempotency-Key`（HTTP header，`/chat` 与 `/chat/stream` 可选，去空白，最长 128 字符截断归一）。执行号 `= uuid5(9c1f2b54-7a2e-4d1e-9f2a-6c1b0a2e4a02, f"{sessionId}:{key}")`。
- **重复投递**：存在 `(session_id, execution_id)` assistant 行 ⇒ 同步返回 `ChatResponse(answer/sql/executionId)`；流式返回 `meta(idempotentReplay=true) + token + done(executionId, idempotentReplay=true)`；不调模型、不写消息/查询状态/证据。
- **不同 key**：新执行号、新一轮；无 key 请求完全走旧语义。
- **尝试**：`beginAttempt(reason)` ⇒ `attempt += 1`，`attemptKey = <logicalRequestKey|executionId>#attempt-N[#reason]`；执行号与逻辑请求键不变。SQL 回灌重试调用 `beginAttempt("sql_retry")`。
- 失败尝试与成功尝试同属一把执行号（证据只落成功那次；计量逐次落账）。
- 实测：`test_idempotent_sync_request_does_not_duplicate_messages_or_model_calls`、`test_idempotent_stream_request_replays_without_duplicate_writes`、`test_different_idempotency_key_creates_new_turn`、`test_retry_without_idempotency_key_keeps_legacy_semantics`、`test_attempt_key_distinguishes_attempt_from_request`。

## 5. 分流与旁路（按入口）

| 环境变量 | 入口 | 值 | 默认 |
|---|---|---|---|
| `V13_A02_CHAT_SYNC_MODE` | Chat 同步 | legacy / shadow / candidate | legacy |
| `V13_A02_CHAT_STREAM_MODE` | Chat 流式（含续跑） | 同上 | legacy |
| `V13_A02_AGENT_MODE` | Agent 直调 + 编排 | 同上 | legacy |
| `V13_A02_API_MODE` | doc_qa / wiki_qa | 同上 | legacy |

- `legacy`（默认）：旧事件顺序/旧持久化语义逐字不变；保留计量与权限复核。
- `candidate`：统一执行上下文行为完整启用（事件与持久化口径与 legacy 一致；see shadow-diff 逐场景 `differences=[]`）。
- `shadow`：**旁路只记录、不二次写业务** —— 抑制 `session_message` / `session_query_state` / `evidence`（SQL/METRIC）/ doc_qa/wiki_qa 消息写入，证据收集器记录 `persist.suppressed`；计量（LLM token 台账）与只读业务查询保留。
- 未知值按 `legacy` 处理（安全默认）。未获批准前仅测试环境演练。

## 6. A01（统一知识检索）输入与错误契约

A01（PR #224）**未合并**，本包只交 A02 侧端口契约 `backend/app/services/retrieval_execution_port.py`（不复制 A01 代码）：

- 输入（`TwoPhaseRetrievalCoordinator.retrieve`）：`session, user, question, topK, entityKeys, forSql`；计划阶段 `forSql=True`、答案阶段 `forSql=False`。
- 结果字段对齐 A01 `EntryRetrieval`：`path`（unified/legacy）、`outcome`、`evidence`、`incomplete`、`incompleteReason`、`message`、`degradedReason`、`conflicts`（可选 `plan`/`result`）。
- 失败分类：`OK / EMPTY / DENIED / TIMEOUT / DEGRADED / PARTIAL / BUDGET_EXHAUSTED / LEGACY`；严重度 `DENIED > TIMEOUT > DEGRADED > PARTIAL > BUDGET_EXHAUSTED > EMPTY > OK`。
- `DENIED` **不当独立错误码外抛**；对外话术与 `EMPTY` 相同（不泄露存在性）。
- 权限口径不可解析（`RetrievalScopeUnresolvable` ↔ A01 `KnowledgeScopeError`）⇒ **fail-closed**：空证据 + `DEGRADED` + 不回落旧路径。
- 编排超时 ⇒ `TIMEOUT`（incomplete）；其它编排异常且有 legacy 实现 ⇒ 回落旧路径并记 `degradedReason`。
- **两阶段取证共享**：同一执行上下文内 `(question, entityKeys, topK)` 命中 `ExecutionContext.shared` 缓存 ⇒ 答案阶段复用计划阶段同一份结果，不重复检索/计量；收集器记 `retrieval.phase(sql/answer, cached)`。
- 合入步骤（A01 合并后）：把 `RetrievalPort` 实现指向 `entry_adapter.retrieveEntryEvidence`；在内容入口按现有开关灰度；不改 Chat 事件顺序。
- 实测：`TestTwoPhaseRetrievalPort` 7 条（复用 / 不同问题 / fail-closed / 回落 / 超时 / DENIED / 状态合并）。

## 7. A03（证据落库）衔接

- 现有证据落库：`evidence_record_service.scheduleSqlQueryEvidence` / `scheduleMetricResultEvidence` 在调用方上下文同步读取执行号并传后台任务；`evidence.execution_id` 与消息/响应一致。
- 本包补齐：`METRIC_RESULT` 亦读取并写入 `execution_id`（此前缺失）；两条调度入口均向证据收集器追加 `evidence.sql` / `evidence.metric`（含 resultHash、rowCount、executionId）。
- shadow 模式：不创建证据落库任务，仅 `persist.suppressed` 留痕。
- A03 未合并 ⇒ 逐结论（claim）映射/原文回查由 A03 提供；A02 仅保证「执行号 → 证据行」连接键与收集器痕迹。

## 8. 持久化计数与影子回放（R3）

- 产物：`shadow-diff.jsonl`（7 场景 × legacy/candidate/shadow 归一化摘要与 diff）、`persist-count.csv`（每场景每模式持久化计数）。
- 归一化：屏蔽执行号随机值（仅保留 `hasExecutionId`）、时间（事件不带 latency）、随机 ID；保留事件顺序、键集、引用数、错误类型、response keys/answer hash/tokens/cost、持久化次数。
- 结论：7 场景 `legacy == candidate`（顺序/引用/错误/持久化次数一致）；shadow 消息/查询状态/证据写入均为 0（旁路无二次写业务），计量保留。
- 复跑：`V13_A02_WRITE_ARTIFACTS=1 uv run pytest ... test_v13_a02_shadow_replay.py` 重写产物；默认断言产物 == 当前行为。
