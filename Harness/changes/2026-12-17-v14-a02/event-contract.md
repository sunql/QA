# 检索阶段与端口契约（event-contract · V1.4 增补） —— A02 · V1.4

> 交付对象：**A03**（结论 ↔ 证据绑定）、**A05**（融合问答与 G2）、**D10**（V28 / V32 实际行为）、
> 后续 **P1-04 / P1-06**。
> ⚠️ 本文件是 **V1.3 A02 的 `event-contract.md` 的增补**，**不替代**它
> （执行号 / 幂等 / 取消 / 分流契约仍以
> [`../2026-12-16-v13-a02-p1-01/event-contract.md`](../2026-12-16-v13-a02-p1-01/event-contract.md) 为准）。
> producer：`feat/v14-a02`（基线 `8b443fae`）。

---

## 1. 新增：检索的「阶段」与「端口」口径

A01 的入口检索此前**没有阶段概念**（调用点只知道「我要检索」）。
V1.4 A02 接线后，每次检索都带两个新维度：

| 维度 | 取值 | 来源 |
|---|---|---|
| **阶段** `phase` | `plan` / `answer` | `forSql=True` ⇒ `plan`；`forSql=False` ⇒ `answer` |
| **路由入口** `routeEntry` | `chat_sync` / `chat_stream` / `agent` / `api` | 按执行上下文 / 调用点判定 |

⚠️ **计划检索与回答检索是两次**（不是一次）：计划阶段用「子问题 + 召回对象键」，
回答阶段用「原问题 + 无对象键」⇒ `(question, entityKeys, topK)` 不同 ⇒
协调器的共享缓存**不命中** ⇒ 计数如实记 2 次。

### 四返回与阶段的对应

| 内部 `outcome` | 阶段无关 | 计划阶段 | 回答阶段 |
|---|---|---|---|
| `OK` | 命中且完整 | 同 | 同 |
| `EMPTY` | 查了没查到 | 同 | 同 |
| `DENIED` | 无权（**对外与 EMPTY 同词**） | 同 | 同 |
| `TIMEOUT` / `DEGRADED` / `PARTIAL` / `BUDGET_EXHAUSTED` | 查不动 ⇒ **不完整** | 同 | 同 |

⚠️ `DENIED` **不当独立错误码外抛**；`incomplete=True` **优先于一切**。

---

## 2. 对外可见的新增物（**全部是增量**）

| 载体 | 位置 | 是否落库 | 说明 |
|---|---|---|---|
| 阶段计数 | `ExecutionContext.shared["v14_a02.retrievalCounts"]` | **否**（请求级内存） | 形如 `{"chat_sync:plan": 1, "chat_sync:answer": 1}` |
| 检索痕迹 | 证据收集器 `retrieval.call` | **否**（请求级内存） | payload：`contract` / `entry` / `routeEntry` / `phase` / `viaPort` / `path` / `outcome` / `evidenceCount` / `incomplete` / `executionId` |
| 协调器痕迹 | 证据收集器 `retrieval.phase` / `retrieval.result` | **否** | **仅开关打开时**产生（走端口契约时） |

⚠️ **响应体 / 响应头 / SSE 事件帧**：**一个字段都没加** ⇒
旧客户端可忽略；旧事件基线**逐字不变**（`chat-event-baseline.json` 未改）。

---

## 3. 执行号在检索侧的口径（本轮实测，**重要**）

| 阶段 | 取号时机 | 检索痕迹里的 `executionId` |
|---|---|---|
| **计划** | `beginExecution` 在 **EXECUTE 阶段**才取号 ⇒ 计划检索**在取号之前** | **`null`** |
| **回答** | 取号之后 | **本轮执行号**（= 响应 `executionId` / `done.executionId`） |
| Agent 工具 | 工具执行**前**取号（`currentOrNewExecution`） | **本轮执行号**（= 响应 `executionId`） |
| 直接 API | 入口级执行上下文（`ENTRY_API_KNOWLEDGE`），**无会话** | `null`（无会话 ⇒ 无号） |

⇒ **A03 / A05 消费时**：**只有回答阶段与 Agent 工具的检索**能按执行号与消息 / 证据对齐；
**计划阶段的检索没有号**（这是既有取号时机的口径，本包**未改**）。

---

## 4. 开关契约

| 开关 | 默认 | 作用 | 生效时机 |
|---|---|---|---|
| `V14_A02_RETRIEVAL_PORT` | `1`（总闸本身） | `0` ⇒ 四个入口全部回旧路径 | **每次调用现读**（不需重启） |
| `V14_A02_RETRIEVAL_PORT_CHAT_SYNC` | `0` | Chat 同步走端口契约 + 计数 | 同上 |
| `V14_A02_RETRIEVAL_PORT_CHAT_STREAM` | `0` | Chat 流式 | 同上 |
| `V14_A02_RETRIEVAL_PORT_AGENT` | `0` | Agent 制度 / 合同检索工具 | 同上 |
| `V14_A02_RETRIEVAL_PORT_API` | `0` | 采购文档检索 API | 同上 |

⚠️ 与 A01 的入口级旁路（`CHAT_DOC_CONTEXT_UNIFIED` / `AGENT_PROCUREMENT_UNIFIED` /
`PROCUREMENT_DOCUMENTS_UNIFIED`）**正交**：那组决定「检索**实现**」，
本组决定「检索**要不要走 A02 的端口契约 + 计数**」。

---

## 5. 与 D10 的对接（V28 / V32 的实际行为）

| 项 | 实际行为 | 源码定位 |
|---|---|---|
| **V28**（工具调用与模型计量用同一执行号） | Agent 直调的工具检索**挂同一执行号**（实测 = 响应 `executionId`）；Chat 回答阶段检索同样挂同一号 | `backend/app/services/retrieval_port_binding.py`（`_recordPhase` 写 `executionId`）+ `backend/app/services/agent_runtime_service.py`（工具执行前取号） |
| **V32**（模型计量） | 计量**按实际调用**：台账 token 合计 == 真实模型调用数 × 单次 token（重试场景 5 次调用 ⇒ 75 token） | `backend/app/services/chat_usage.py`（`_recordUsage` / `_accountRetryGenUsage`） |

---

## 6. 契约稳定性（给 A03 / A05 / P1-04 的承诺）

| 承诺 | 状态 |
|---|---|
| 响应体 / 响应头 / SSE 帧**零新增字段** | ✅ 已断言（事件序 == 旧基线；API 响应逐字不变） |
| 旧基线文件 `chat-event-baseline.json` **不改** | ✅ 未改 |
| 开关关闭 ⇒ 旧路径参数与调用点逐字不变 | ✅ 已断言 |
| 计数**只落内存**，不写库 | ✅ |
| 端口层**不做**任何权限判定 | ✅（判定仍在 A01 的 `entry_adapter` / `permission`） |

---

## 7. 关联

- V1.3 基线契约：[../2026-12-16-v13-a02-p1-01/event-contract.md](../2026-12-16-v13-a02-p1-01/event-contract.md)
- A01 四返回契约：[../2026-12-17-v14-a01/summary.md](../2026-12-17-v14-a01/summary.md)
- 本包验证：[verification.md](verification.md) · 回退：[rollback.md](rollback.md)
