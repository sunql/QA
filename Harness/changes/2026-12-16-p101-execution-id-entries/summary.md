# P1-01 切片三：执行号覆盖剩余入口 +「同一执行上下文取号」（V1.3）

计划依据：`docs/1211/1214/QA_Development_Plan_V1.3.md`
- 已有进展表：「PR #221 提供 Agent 编排执行号… 待合并。**补 Agent Runtime 直调和 API**」
- §1.2.3：「Chat、Agent、API 用 executionId 关联一次运行」
- 已有进展表：「复用基线与执行号。**新增调用从同一执行上下文取号，避免重复创建**」

## 1. 「同一执行上下文取号，避免重复创建」

新增 `execution_recorder.currentOrNewExecution()`：

| 函数 | 口径 | 用在哪 |
|---|---|---|
| `beginExecution()` | **每轮新号**（新一轮 = 新的执行；重试在轮内复用同一个号由调用方负责） | chat 同步/流式「本轮真正要跑查询的那一处」 |
| `currentOrNewExecution()` | **上下文已有 ⇒ 复用；没有 ⇒ 新建** | 同一轮内的**追加调用**（工具执行、旁路对照、证据落库、Agent 直调） |

⚠️ 动机：同一把请求若散出多个执行号 ⇒ 证据链对不上（「每条结论可定位」的前提是
「一次运行一个号」）。多步口径仍由编排层落 run id ⇒ 本函数在多步上下文里**复用**它。

## 2. 入口覆盖（切片的第二半）

| 入口 | 契约 | 本次 |
|---|---|---|
| Chat 同步 | `ChatResponse.executionId` | 切片一 |
| Chat 流式 | `done` 事件的 `executionId` | 切片一 |
| Agent 编排 | `AgentRunCreated/AgentRunRead.executionId` | 切片二 |
| **Agent 直调**（`POST /agents/{code}/run`） | `AgentRunRead.executionId`（运行时 schema） | ✅ 本次 |
| **API 直调**（doc_qa / wiki_qa 的 SSE） | `qa_meta` 事件的 `executionId` | ✅ 本次 |

- Agent 直调：**在工具执行之前**取号 ⇒ 工具里的 `execute_read_only` 产生的证据行挂同一把号；
- doc_qa / wiki_qa：首个事件 `qa_meta` 带号 ⇒ 三入口**同一个字段名**。

## 3. 测试

| 范围 | 结果 |
|---|---|
| 新增 `test_execution_context_reuse.py`（4 条：空上下文建号 / 已有号复用 / `beginExecution` 总是新号 / 复用 begin 建的号） | 4 passed |
| 新增 `test_p101_execution_id_entries.py`（2 条：doc_qa meta 带 UUID 形态的号 / 同上下文复用不换号） | 2 passed |
| `test_agent_runtime_api.py`（直调响应带 executionId + UUID 形态） | 14 passed |
| 相关回归（agent_runtime / rag_qa / wiki_qa / agent_orchestration） | 408 passed |

## 4. 已知取舍

- ⚠️ 运行时 `AgentRunRead` 的**形状**变了（多一个 `executionId`）⇒ 既有「旧形状不多不少」
  的断言同步更新（那不是编排子系统的字段，只是跨入口统一的一个号）。
- ⚠️ **stepId**（计划 §1.2.3 的另一半「用 stepId 区分步骤」）**未做** ⇒ 下一步。
