# A02 · P1-01 设计（design）

## 1. 范围与不做的事

**做**
- 抽取统一执行上下文（执行号 + 主体 + 权限版本 + 会话 + 取消信号 + 证据收集器 + 逻辑请求/尝试键 + 阶段）。
- L4 / Agent 直调 / Agent 编排 / API 直调沿调用链传执行号；无父上下文只生成一次；编排用 `run.run_id` 并关联 parent / stepId。
- 同步与流式共享阶段壳（plan / execute / answer / chart）；采购特有规则移入场景适配器。
- 客户端逻辑请求幂等（`Idempotency-Key`）；重试 attemptKey；取消检查点；逐次计量保留。
- A01 两阶段检索输入/错误契约（A01 未合并 ⇒ 交契约与端口，分次合入）。
- 按入口分流（legacy/candidate/shadow）+ 影子回放 + 回退演练（仅测试环境）。

**不做**
- 不复制 / 移植 #221/#223/#224/#225/#226/#227 分支代码。
- 不修改 A01 负责的文件（`knowledge/entry_adapter.py`、`chat_document_context.py` 等）。
- 不重写多步编排内部状态机；不改旧链路事件顺序；不做生产发布或开关启用。
- 不做迁移（零 DDL）。

## 2. 候选方案对比（设计评审）

| 决策点 | 方案 A | 方案 B（采纳） | 否决理由 |
|---|---|---|---|
| 执行上下文载体 | 只扩展 `ExecutionSnapshot` 字段，其余仍散落 ContextVar | **新增不可变 `ExecutionContext`（ContextVar）+ `execution_recorder` 薄适配** | A 无法统一取消信号/证据收集器/幂等键，且各处口径继续漂移；B 保留既有 API 与测试兼容 |
| 幂等去重 | 新建幂等表（需迁移 0217+） | **复用 `session_message (session_id, execution_id)` 唯一键 + 确定性 UUIDv5 执行号 + 落库前查重** | A 需协调迁移编号与发布顺序；B 零 DDL，跨入口一致，可在回退后继续命中 |
| 取消 | 依赖生成器 `finally` | **显式 `CancellationSignal` + 断连 watcher + 检查点（L4 每轮/每工具、重试、两阶段、流式回答块）** | A 在 Starlette 断连时序下 finally 不触发（H4 事实），无法保证停止后续调用 |
| 分流与旁路 | 直接切换主路径 | **入口级 `legacy/candidate/shadow` 环境开关，默认 legacy；shadow 抑制业务写入只留痕** | 直接切换无回退点；shadow 若照常写库会二次写业务 |
| A01 接入 | 等 A01 合并再动 | **先交 `RetrievalPort` / `RetrievalResult` 契约与两阶段协调器 + 测试替身** | 等合并阻塞 W1；先交输入与错误契约、分次合入符合任务书 |
| 阶段共享 | 复制 sync/stream 逻辑成大函数 | **`executionStage` 共享壳，保留 sync/stream 适配器各自的渲染循环** | 复制逻辑继续漂移；大重构风险高（chat_service 2700 行） |

**多视角意见**
- 安全：不改既有权限检查与 fail-closed；DENIED 只做结果状态不外抛错误码；A01 口径不可解析不回落旧路径；shadow 开启仍保留权限复核与计量。
- 运维：默认 legacy ⇒ 行为逐字不变；回退 = 关环境开关；shadow 只记录不写业务。
- 口径：重试不换执行号，只换 attemptKey；多轮不带幂等键仍是新执行/新执行号（基线语义）。

## 3. 分层与数据流

```
HTTP / worker / service 入口
  └─ newExecutionContext(entry, subject, sessionId, permissionVersion, logicalKey)
       ├─ execution_recorder（begin/currentOrNew/record/peek）← 证据 / 消息 / 状态 落点
       ├─ CancellationSignal（/chat/stream 断连 watcher；L4/重试/两阶段/流式块检查）
       ├─ EvidenceCollector（stage.* / evidence.sql|metric / retrieval.* / persist.suppressed）
       └─ shared（两阶段检索复用同一份 RetrievalResult）
   同步适配器 ── executionStage(plan|execute|answer|chart) ──┐
   流式适配器 ── executionStage(plan|execute|answer|chart) ──┤→ 既有 NL2SQL / L4 / 多步
   场景适配器 ── ProcurementScenarioAdapter.prepareQuestion ─┘
```

## 4. 数据契约与落点

| 契约 | 落点 |
|---|---|
| 执行号 | `ChatResponse.executionId` / `done.executionId` / `AgentRunCreated/Read.executionId` / `AgentRunRead.executionId` / `qa_meta.executionId`；`session_message.execution_id`（仅 assistant）/ `session_query_state.last_execution_id` / `evidence.execution_id` / `agent_run_log.after_json.executionId` |
| 幂等键 | `Idempotency-Key`（`/chat`、`/chat/stream`，≤128）；`uuid5(NAMESPACE, sessionId:key)` |
| 尝试键 | `attemptKey = <logicalKey|executionId>#attempt-N[#reason]` |
| 分流开关 | `V13_A02_CHAT_SYNC_MODE` / `V13_A02_CHAT_STREAM_MODE` / `V13_A02_AGENT_MODE` / `V13_A02_API_MODE` ∈ {legacy, shadow, candidate}，默认 legacy |
| shadow 抑制目标 | `session_message` / `session_query_state` / `evidence`（SQL/METRIC）/ doc_qa/wiki_qa 消息；计量仍保留 |
| A01 输入/错误契约 | `RetrievalResult`（path/outcome/evidence/incomplete/message/degradedReason/conflicts）；两阶段共享 key `(topK, entityKeys, question)` |

**数据模型变更**：无（零 DDL）。

## 5. 实现要点

- 新增：`execution_context.py`（统一上下文/取消/证据/attempt/route mode）、`execution_stages.py`（阶段壳）、`chat_idempotency.py`（幂等查重与回放）、`scenario_adapters.py`（采购问题预处理）、`retrieval_execution_port.py`（A01/A03 输入与错误契约）。
- 修改：`execution_recorder.py`（迁到统一上下文，保留 API）；`chat_service.py` / `chat_stream_entry.py` / `chat_stream_query.py` / `chat_usage.py` / `chat_stream_output.py`（上下文/阶段/幂等/取消）；`chat_context.py`（shadow 抑制、重复落库保护、执行号持久化）；`chat_stream_persist.py`（断连兜底恢复上下文）；`chat_l4.py`（L4 取号）；`agent_runtime_service.py`（独立上下文 + 取消检查点）；`agent_orchestration_runner.py`（runId/parent/stepId）；`rag_qa_service.py` / `wiki_qa_service.py`（API 上下文 + 持久化执行号 + shadow）；`evidence_record_service.py`（METRIC 执行号 + 收集器 + shadow）；`/api/v1/chat.py`（幂等 header + 断连 watcher + resume done 执行号）；`/api/v1/agent_runtime.py`（审计提交 + executionId）。
