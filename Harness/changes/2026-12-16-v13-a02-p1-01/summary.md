# 变更：v13-a02-p1-01

- **日期**：2026-12-16
- **作者**：Claude（phase3-reconciler 会话）
- **Phase**：V1.3 专项补齐 · A 线（统一问答与融合评测）· 工作包 **A02 · P1-01**
- **状态**：**in-review**（代码提交 `f663b6df`，基于 main `8234970b`；未 push；待负责人验收）
- **关联变更**：[2026-12-16-p101-chat-event-baseline](../2026-12-16-p101-chat-event-baseline/summary.md)、[2026-12-16-p101-execution-id-entries](../2026-12-16-p101-execution-id-entries/summary.md)
- **迁移版本**：**无**（零 DDL / 零新表 / 零新列）
- **MEMORY**：待负责人登记（本包事实：统一执行上下文/幂等/取消/阴影分流）
- **环境**：`v13-a02`（隔离 PG `qa_metadata_test_v13a02`、Neo4j 7688、Milvus `qa_v13a02`；未连业务源；未部署生产）

## 1. 需求

执行 V1.3 A02 任务书（`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/A_统一问答与融合评测/A02_P1-01_Chat_编排与执行号贯通_Harness_V1.3.md`）：

1. 复用 9f2ae687 基线（同步/流式/多轮/取消/重试；`ChatResponse.executionId`、`done.executionId`），核对 #221 且不复制未合并分支代码。
2. 沿 L4 把外层执行号传给 Runtime 直调及 API；无父上下文只生成一次；编排使用 run.id 并关联上级与 stepId（存量未知不伪造）。
3. 抽取统一执行上下文（主体/权限版本/会话/取消信号/证据收集器）；计划/执行/回答分步走共享壳，保留同步/流式适配器；采购特有规则移到场景适配。
4. 接 A01 两阶段取证和 A03 证据落库（A01/A03 未合并 ⇒ 交契约与依赖登记）；重试幂等键区分逻辑请求与尝试；取消停止模型和工具、不追加成功事件；实际调用逐次计量。
5. R3 相同快照回放旧事件与新候选，屏蔽随机时间并保留顺序/引用/错误/持久化次数；旁路禁止二次写业务。
6. R4 按入口分流、差异与切回演练；先 Chat 同步与流式，再 Agent，最后 API；未批准只做测试环境演练。

验收矩阵：`P1-01.V13-01`～`V13-04`（详见 `verification.md` §5）。

## 2. 设计评审

候选方案对比见 `design.md` §2（6 个决策点，每项均有否决方案与理由），最终决定：

- **统一不可变 `ExecutionContext`（ContextVar）** + `execution_recorder` 薄适配（保留既有 API/测试兼容）。
- **幂等零迁移**：`Idempotency-Key` → `uuid5(sessionId:key)` 确定执行号 + 复用 `(session_id, execution_id)` 唯一键 + 落库前查重 + 同步/流式回放。
- **显式取消信号** + `/chat/stream` 断连 watcher + 检查点（L4 每轮/每工具、两阶段、重试、流式回答块），`ExecutionCancelledError` 继承 `BaseException` 防被降级路径吞掉。
- **入口级开关** `legacy/candidate/shadow`，默认 legacy；shadow 抑制业务写入只留痕，计量保留。
- **A01 先交端口契约**（`RetrievalPort`/`RetrievalResult`/`TwoPhaseRetrievalCoordinator`）+ 测试替身，A01 合并后接实现。
- **共享阶段壳** `executionStage`，同步/流式各自渲染循环不改。

## 3. 数据模型变更

**无**。零迁移、零新表、零新列、零索引。持久化沿用既有列：
- `session_message.execution_id`（唯一键 `uq_session_message_session_execution`）
- `session_query_state.last_execution_id`
- `evidence.execution_id`（SQL_QUERY & METRIC_RESULT）
- `audit_log.after_json.executionId`（Agent 直调审计 payload 加性字段）

## 4. 接口契约变更

| 接口 | 变更 | 兼容性 |
|---|---|---|
| `POST /api/v1/chat` | 新增可选请求头 `Idempotency-Key`；响应新增/保持 `executionId` | 加性；无 header 旧语义逐字不变；旧客户端可忽略响应新字段 |
| `POST /api/v1/chat/stream` | 新增可选 `Idempotency-Key`；`done` 保留 `executionId`；`/multi-step/{runId}/resume` 的 `done` 补齐 `executionId`；断流不再追加 done 成功帧 | 加性；事件序基线不变 |
| `POST /api/v1/agents/{code}/run` | 审计 `agent_run_log.after_json` 增加 `executionId` 并提交审计 | 加性 |
| Agent 编排 | `AgentRunCreated/Read.executionId = runId`（main 已有）；Runner 上下文关联 parent/stepId（内部） | 无对外破坏 |
| doc_qa / wiki_qa | `qa_meta.executionId`（main 已有）；assistant 持久化行带 `execution_id` | 加性；user 行仍 NULL |
| 环境变量 | `V13_A02_CHAT_SYNC_MODE` / `CHAT_STREAM_MODE` / `AGENT_MODE` / `API_MODE`，默认 `legacy` | 默认关闭 |

## 5. 实现要点

- 新增：`backend/app/services/execution_context.py`、`execution_stages.py`、`chat_idempotency.py`、`scenario_adapters.py`、`retrieval_execution_port.py`。
- 修改：`execution_recorder.py`、`chat_service.py`、`chat_stream_entry.py`、`chat_stream_query.py`、`chat_stream_output.py`、`chat_stream_persist.py`、`chat_context.py`、`chat_helpers.py`、`chat_usage.py`、`chat_l4.py`、`agent_runtime_service.py`、`agent_orchestration_runner.py`、`evidence_record_service.py`、`rag_qa_service.py`、`wiki_qa_service.py`、`api/v1/chat.py`、`api/v1/agent_runtime.py`。
- 测试：`test_v13_a02_execution_context.py`（unit, 29）、`test_v13_a02_p101_contracts.py`（integration, 16）、`test_v13_a02_shadow_replay.py`（integration, 1）。
- 同步/流式阶段共享：plan / execute / answer / chart 均包 `executionStage`（收集器记 start/end/error/cancel）；采购问题预处理委托 `ProcurementScenarioAdapter`。
- 专项交付：`event-contract.md`、`shadow-diff.jsonl`、`persist-count.csv`。

## 6. 测试

- **起始基线**：12 passed（exit 0）。
- **最终定向套件**：**118 passed in 72.65s，exit 0**（含新增 46 条与基线/回归）。
- **相关回归**：chat/stream/agent/撤权 **65 passed**；chat 状态/追问/撤权 **60 passed**；编排 runner 单元 **36 passed**；关联单元首跑 1 失败已修（见 `verification.md` §4）后通过。
- **影子回放**：7 场景 × 3 模式，`legacy == candidate`、`differences=[]`；shadow 业务写入 0；产物由实跑生成。
- **静态检查**：新增文件 ruff `All checks passed!`；`git diff --check` exit 0。
- **覆盖率**：本机未跑全量覆盖率（仓库规则，CI 分片给出，80% 门槛不变）。

## 7. 安全审查

- 触发条件：用户输入 / 授权判定 / 持久化路径 ⇒ 已按安全清单自查（未单独派 security-reviewer，待负责人复核）。
- 结果：CRITICAL 0；HIGH 0；MEDIUM 0；LOW 1 — shadow 模式按「不写业务表」实现，若未来要在生产请求链内并行跑 shadow 需另设独立快照存储；当前仅离线回放/测试环境使用。
- 权限面：未改既有权限检查；开关关闭保留 `revalidateSessionReadAccess`（spy 实测调用 1 次）；续问撤权由既有 `test_p0_08_c05` 套件覆盖通过（403 且不泄内容）；A01 契约 fail-closed（权限口径不可解析不回落旧路径）；`DENIED` 不外抛独立错误码。
- 无密钥/凭据硬编码；未外发业务内容；未连生产库。

## 8. 部署验证

- **未部署生产、未外发业务内容、未 push、未代签验收**。
- 测试环境：真实 PostgreSQL（`qa_metadata_test_v13a02`）+ 完整 FastAPI 链路（ASGITransport）+ 真实 ORM/唯一键/事务；外部 LLM/业务库/Milvus/Neo4j 使用替身或隔离命名空间。
- 回退演练仅测试环境执行（见 `rollback.md`），逐入口 candidate → legacy 均通过。
- 影子回放产物：`Harness/changes/2026-12-16-v13-a02-p1-01/shadow-diff.jsonl`、`persist-count.csv`。

## 9. 关联

- **任务书**：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/A_统一问答与融合评测/A02_P1-01_Chat_编排与执行号贯通_Harness_V1.3.md`
- **总控**：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md`
- **前序变更**：`2026-12-16-p101-chat-event-baseline`、`2026-12-16-p101-execution-id-entries`
- **专项交付**：`event-contract.md`、`shadow-diff.jsonl`、`persist-count.csv` → A03/A05、后续 P1-04/06
- **依赖待合入**：A01（PR #224 统一知识检索入口适配）→ 接入 `RetrievalPort` 实现；A03（证据映射）；D04（受控路由）
- **Rules**：`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`、`Harness/rules/开发流程规范.md`、`Harness/rules/权限与安全规范.md`
- **MEMORY**：待负责人登记（统一执行上下文 + 幂等 `Idempotency-Key` 确定性执行号 + 入口开关 shadow/candidate/legacy + Agent 审计需 commit + A01 端口契约）
