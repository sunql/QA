# 任务拆解与逐项登记 —— A02 · V1.4（Chat 编排真实绑定与回退）

- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A02_Chat编排真实绑定与回退_Harness_V1.4.md`
- **总控**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`（§1 口径 / §4 跨线依赖）
- **基线**：`8b443fae`（origin/main）；分支 `feat/v14-a02`
- **归档目录**：`Harness/changes/2026-12-17-v14-a02/`

> 登记口径（总控 §4）：**已有证据 / 仅补测 / 需修改 / 外部待验**。
> 数字未知一律写 `unknown`，不写 `0`。

---

## 0. 前置：现状核对（执行前）

| 核对项 | 结论 |
|---|---|
| A02 的 `RetrievalPort` 生产调用方 | **无**（`git grep TwoPhaseRetrievalCoordinator` 只命中协议自身、`entry_retrieval_port.py` 的 docstring 与单测）⇒ **两阶段取证在生产不可达** |
| A01 的桥 `entry_retrieval_port.py` | 已在 main（#247）⇒ `EntryRetrievalPort` / `toRetrievalResult` / `summarizeOutcome` 可直接消费 |
| 四入口的实际检索调用点 | Chat（`chat_document_context.buildDocumentContextResult`）/ Agent（`agent_tools_procurement` × 3）/ API（`procurement_knowledge_documents`） |
| 计划 vs 回答检索是否同源 | **不同源**：计划用「子问题 + 召回对象键」，回答用「原问题 + 无对象键」⇒ `(question, entityKeys, topK)` 不同 ⇒ 共享缓存不命中 ⇒ **两次检索是真的两次** |
| 旧事件基线 | `docs/1211/1214/P1-01/chat-event-baseline.json`（**勿改**） |
| V1.3 A02 归档 | `Harness/changes/2026-12-16-v13-a02-p1-01/`（执行上下文 / 幂等 / 阶段壳 / 七场景回放 / `event-contract.md` / `shadow-diff.jsonl` / `persist-count.csv`） |

---

## 1. A02.01 —— 沿四路追踪实际注入的 RetrievalPort，实现缺失接线；区分计划/回答检索并记录每阶段次数

**登记：需修改（已落地）**

| 子项 | 结论 | 证据 |
|---|---|---|
| 缺失接线 | **已实现**：新增 `backend/app/services/retrieval_port_binding.py`（`EntryPortAdapter` + `retrieveForPhase`），把 A01 的入口检索接进 A02 的 `TwoPhaseRetrievalCoordinator` | `test_v14_a02_retrieval_port_binding.py`（10 passed） |
| 接线是否生效 | **生效**（开关打开时经协调器；痕迹 `retrieval.phase` / `retrieval.result`） | 同上 `test_switch_on_uses_port_contract` |
| 四入口逐一 | Chat 同步 / Chat 流式 / Agent 直调 / 直接 API **全部接线** | `test_v14_a02_entry_retrieval_wiring.py`（6 passed，真实 PG + 完整 API 链路） |
| 计划 vs 回答检索 | **分别计数**：`chat_sync:plan=1` / `chat_sync:answer=1` | 同上 `test_plan_and_answer_retrieval_are_counted_separately` |
| 每阶段次数 | 落在 `ExecutionContext.shared["v14_a02.retrievalCounts"]` + 痕迹 `retrieval.call`（带执行号） | `currentRetrievalCounts()` / `_recordPhase` |
| 开关关闭时的行为 | **旧路径参数与调用点逐字不变**（只多一次计数） | `test_switch_off_keeps_legacy_call_shape` |

**登记：仅补测** —— A01 侧既有单测（`test_v14_a01_entry_consumption.py` / `test_v13_a01_entry_cases.py` /
`test_v14_a01_role_boundary.py`）在本次接线后 **129 passed**（未改一行断言）。

**跨包触碰（需主责复核）**：本包改动了 3 个**别的包也在管**的文件，**全部默认关 ⇒ 行为不变**：

| 文件 | 改动 | 归属包 | 复核要求 |
|---|---|---|---|
| `backend/app/services/chat_document_context.py` | 检索调用改走 `retrieveForPhase`（+ 传 `retrievalFn` 保持既有替身缝） | A01（检索） | 确认 `retrieveEntryEvidence` 仍是唯一检索实现、参数形状不变 |
| `backend/app/services/agent_tools_procurement.py` | 3 处检索调用同上 | A01 / D02 | 同上 |
| `backend/app/api/v1/procurement_knowledge_documents.py` | 检索调用同上 + 加一次执行上下文（`ENTRY_API_KNOWLEDGE`） | A01 | 同上；响应体/响应头**逐字不变**（已断言） |

---

## 2. A02.02 —— 绑定同一父执行号、独立步骤号、调用尝试与证据；比对真实模型请求与计量，不把重试当新问答

**登记：仅补测 + 已有证据**

| 子项 | 结论 | 证据 |
|---|---|---|
| 同一执行号（检索 ↔ 消息 ↔ 证据 ↔ 用量） | **PASS**：回答阶段检索痕迹、assistant 消息行、`evidence.execution_id`、`session_token_usage.execution_id` **同一把号** | `test_v14_a02_execution_binding.py::test_evidence_message_usage_share_execution_id` |
| 父执行号 | **已有证据**：编排 Runner 用 `run.run_id` 作执行号、`parentExecutionId=外层号`、`stepId=PLAN/TOOL step.id` | `app/tests/unit/test_v13_a02_execution_context.py::TestOrchestrationContextAssociation::test_runner_uses_run_id_and_associates_parent_and_step_id`（**引用，未重跑专用套件**） |
| 独立步骤号 | 同上（编排侧）；Chat 单步侧 `stepId=None`（**既有口径**，不伪造） | 同上 + `execution_context.py` 的 `stepId` 字段 |
| 调用尝试 | **PASS**：SQL 回灌重试 ⇒ `beginAttempt("sql_retry")` 一次（`attempt=2`），执行号**不变** | `test_retry_keeps_one_execution_and_one_answer` |
| **重试 ≠ 新问答** | **PASS**：重试后仍**只有 1 条** assistant 消息、同一执行号 | 同上 |
| 真实模型请求 vs 计量 | **PASS**：`台账 token 合计 == 真实模型调用数 × 单次 token`（重试场景 5 次调用 ⇒ 75 token） | `test_model_requests_match_metering` |
| 重复请求 | **PASS**：同 `Idempotency-Key` ⇒ 回放同一执行号，消息 2 条（1 user + 1 assistant）、**不重复计量** | `test_repeated_request_does_not_duplicate_messages` |

**登记：需修改（口径登记，未改代码）** —— **计划阶段的检索发生在 `beginExecution` 之前**
（取号在 EXECUTE 阶段）⇒ **计划检索没有执行号**；回答阶段才有。
本轮**不**把取号提前（会破坏「无数据执行 ⇒ executionId 为 null」的既有契约与旧基线），
只把它写成断言 + 归档登记。

---

## 3. A02.03 —— 对照旧事件顺序、错误、引用和落库次数；新增断连、取消后迟到响应与重复请求；检查业务写入

**登记：仅补测**

| 子项 | 结论 | 证据 |
|---|---|---|
| 旧事件顺序 | **PASS**：检索端口开关开/关，事件序都与 `chat-event-baseline.json` **逐字一致**（13 帧） | `test_v14_a02_cancel_disconnect.py::test_event_order_matches_legacy_baseline_with_port_switch`；既有 `test_p101_chat_event_baseline.py` |
| 旧事件基线套件 | **PASS**（未改动基线文件） | `app/tests/integration/test_p101_chat_event_baseline.py` |
| 错误 / 引用 | **PASS**（既有套件覆盖：同步 32 键、引用数、错误类型） | `test_p101_chat_event_baseline.py` + `test_v13_a02_shadow_replay.py`（产物 == 当前行为） |
| 落库次数 | **PASS**：开关开/关（消息 / 查询状态 / 证据）**完全一致** | `test_persist_counts_identical_with_and_without_port_switch` |
| **断连** | **PASS（部分）**：断连探测（真实 `watchDisconnectForCancellation`）置位 / 不置位；**中途断连无法在 HTTP 层模拟**（`httpx.ASGITransport` 只在响应结束后发 `http.disconnect`）⇒ 断连**后果**用「取消信号置位」的等价路径覆盖 | `TestDisconnectWatcher`（2 passed） |
| **取消后迟到响应** | **PASS**：取消置位后才吐出的片段**被丢弃**、无 `done` | `test_late_chunk_after_cancel_is_dropped` |
| 取消 ⇒ 业务写入 | **PASS**：执行期取消 ⇒ 消息 0 / 查询状态 0 / 证据 0，且**不再发起后续模型调用**（只 2 次：plan + sql） | `test_cancel_during_sql_stops_later_model_calls_and_writes_nothing` |
| 重复请求 | **PASS**（见 A02.02） | `test_repeated_request_does_not_duplicate_messages` |

---

## 4. A02.04 —— 隔离环境逐个切回，记录入口、版本、恢复耗时、残余缓存；新旧路径不得双写

**登记：需修改（新增开关与回退演练）+ 已补测**

| 子项 | 结论 | 证据 |
|---|---|---|
| 逐入口切回 | **PASS**：四条入口各自 1 → 0 ⇒ **下一次请求即回旧路径**（**不需要重启**） | `test_v14_a02_rollback_drill.py`（3 passed）+ `rollback-drill.csv` |
| 入口 / 版本 / 恢复耗时 / 残余缓存 | **已记录**（产物 `rollback-drill.csv`） | 同上 |
| 残余缓存 | **请求级**（`ExecutionContext.shared`）⇒ 请求结束即消失；开关**每次调用现读** ⇒ 切回立即生效 | `test_switch_is_read_per_call_not_cached` |
| **新旧路径不得双写** | **PASS**：切回前后落库次数一致；API 响应体与 `X-Retrieval-*` 响应头**逐字不变** | `TestRollbackDrillMatrix` / `TestApiRollback` |

**登记：外部待验** —— 正式联调（采用已核验的 G1/G2 候选 + 第四批 P1-04 实际交付 +
G3 回归证据）**现在做不了** ⇒ 见 `verification.md` §5「待签署后联调」。

---

## 5. 未执行 / 待外部

| 项 | 状态 | 原因 | 复跑命令 / 条件 |
|---|---|---|---|
| 正式联调（G1/G2 候选 + P1-04 交付） | **未执行** | G1/G2 未签署；P1-04 第四批实际交付未到位 | 签署后按 `verification.md` §5 的清单重跑 |
| 真实 Milvus / 真实 embedding 下的检索命中 | **未执行** | 本轮检索实现用**替身**（不连 Milvus）；接入真实向量库需 Milvus 隔离实例配额 | `MILVUS_TEST_DB_NAME=qa_v14a02` + `pytest app/tests/integration/test_v14_a02_entry_retrieval_wiring.py`（去掉检索替身） |
| 生产冒烟 / docker compose | **未执行** | 本包不部署生产 | 发版窗口另行安排 |
| 全量 unit 套件 | **未执行** | 仓库已知 IO 挂起 ⇒ 全量 unit **不作门禁**（用定向套件） | — |
| 覆盖率（全量） | **未执行** | 本机未跑全量覆盖率（CI 分片给出，80% 门槛不变） | CI 覆盖 |
