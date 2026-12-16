# P1-01 W1：旧链路事件基线录制 — 汇总

计划依据：`docs/1211/1214/QA_Development_Plan_V1.2.md` §4「3 · P1-01 Chat 编排重构」
⇒ 启动条件「**立即录制同步、流式、多轮、取消和重试事件**；替换旧路径等首批基线及模型网关」。

## 1. 交付了什么

| 项 | 位置 |
|---|---|
| 基线产物（**签入仓库**） | `docs/1211/1214/P1-01/chat-event-baseline.json` |
| 录制 + 守卫用例 | `backend/app/tests/integration/test_p101_chat_event_baseline.py` |
| 共享 fake（模型路由 / LLM / 业务库适配器 / embedding） | `backend/app/tests/integration/_chat_pipeline_fakes.py` |
| 三轮回归驱动脚本 | `scripts/three_round_regression.sh` |

**录法**：`P101_RECORD=1` ⇒ 重写产物（改旧链路时显式重录）；默认 ⇒
**断言产物 == 当前行为** ⇒ 旧链路的事件形状被动过即红 ⇒ 重构后必须逐入口对照
（计划：逐入口对照，无授权放宽或事实退化，可切回）。

**录制口径**：录**事件名与键集**（形状），不录答案正文/数据值 ——
事实内容随语料变，**事件形状**才是重构必须保证不变的东西。

## 2. 本次录到的旧链路事实（P1-01 要修的点）

| 链路 | 录到的形状 | 暴露的缺口 |
|---|---|---|
| **同步** | 200，响应 **32 个键**（answer/intent/sql/queryPlan/chart*/data/tokensUsed/cost/modelName/executionTier/degradedReason/extractedEntities/affinityStatus/steps/agentTrace/reportSections/dataQuality/supplier360/supplierRisk/graphTraversal/agentRun/classRecall/hypotheses/kpiCode/kpiName/matchMethod/confidence/suggestedAgent/tableOption/visualRationale…） | **不带 citations**（`carriesCitations=false`）· **不带执行号**（`carriesExecutionNo=false`）⇒ 与 P1-03.T02 的结论一致（chat 渠道从不写 citations） |
| **流式** | 13 帧：`meta → class_recall → multi_step_plan → step_plan → plan → sql → chart → data_quality → token×3 → step_result → done` | **不带引用事件**（无 `qa_citations`）⇒ 流式与同步在「证据/引用」上都没有出口 |
| **多轮** | 第二轮 200、intent=query；`turn_count=2`、**有执行号**、**有继承快照**、**有 SQL** | **`policy_fingerprint` 缺失**（`hasPolicyFingerprint=false`）⇒ 策略收窄的证据没随轮次落库 |
| **取消** | 客户端只读 1 帧即断开 ⇒ 服务端**仍落 2 条消息 + 状态行**（turn_count=1、有执行号、有 SQL、无继承快照） | 兜底落库生效（`persistInterruptedStream`）⇒ 重构时**不能**改这条语义，否则「断连后答案丢失/重复」 |
| **重试** | 同一问题再问 ⇒ 200、intent=query、`turn_count=2`、**新的执行号**、消息 **4 条**（两轮各 user+assistant）、LLM 调用 28 次 | 重试**重复执行并重复落库**（新执行号 + 消息翻倍）⇒ P1-01 的「统一执行号」要明确：重试是**新执行**还是**同执行重放** |

## 2.1 切片一：统一身份与执行号（2026-12-16 已落地）

P1-01 的第一刀：**把「执行号」暴露到对外契约**（此前它只在服务端 ContextVar 里，
外部拿到一条回答无法与它的证据 / 步骤 / 消息行对上号）。

| 改 | 位置 |
|---|---|
| `ChatResponse.execution_id`（对外 JSON = `executionId`） | `app/domain/schemas.py` |
| **同步入口**：`POST /chat` 的响应带上本轮执行号（**唯一落点** ⇒ L1/L2/L4/错误各路径口径一致） | `app/api/v1/chat.py` |
| **流式入口**：`done` 事件带上执行号（与同步响应同一把号） | `app/api/v1/chat.py` |
| 执行号统一成字符串（多步是 **UUID 对象**、单步是 UUID 的 str ⇒ 不归一会触发 pydantic 序列化告警） | 同上 + schema 的 before-validator |

⚠️ `done` 事件才带号：`meta`/`sql` 阶段**还没执行数据** ⇒ 那时执行号尚不存在。

**基线产物的有意变更**（重录并留档，diff 只有 8 行）：
- `sync.responseKeys` 增加 `executionId`；
- `sync.carriesExecutionNo`：False → **True**；新增 `sync.executionIdPresent`；
- `stream.doneCarriesExecutionId`：新增（**True**）；
- 其余（事件序、多轮/取消/重试的计数与状态）**一字未变** ⇒ 本切片没有动旧语义。

## 2.2 切片二：执行号进 Agent 编排入口（2026-12-16 已落地）

计划要求「逐入口对照」⇒ 执行号必须在**每个入口**都有同一个名字：

| 入口 | 契约 | 说明 |
|---|---|---|
| Chat 同步 | `ChatResponse.executionId` | 切片一 |
| Chat 流式 | `done` 事件的 `executionId` | 切片一 |
| **Agent 编排** | `AgentRunCreated.executionId` / `AgentRunRead.executionId` | 切片二：**多步的执行号 = 编排 run id**（见 `multi_step_persist_hooks` 的 `ExecutionSnapshot(executionId=run.id)`）⇒ 字段名与 chat 一致，客户端一个键关联到底 |

未接入：**Agent 运行时**（工具直调，`app/domain/schemas.py::AgentRunRead` 没有 run id，
只有「外层 chat 轮的执行号」可继承 ⇒ 需沿 L4 调用链透传）与 **API 直调入口**。

## 3. 一个必须记录的坑

共享 fake 起初**只实现了 `complete`**，没有 `completeStream` ⇒ 流式链路走到
`client.completeStream` 直接 AttributeError ⇒ SSE 收一个 `error` 帧
⇒ **基线会把「失败形状」固化下来**（第一次录制就是这样：事件序末尾是 `error`、
没有 `done`）。

⇒ 已给 fake 补 `completeStream`（按 complete 的同一路由分两块吐字 + 末块带 token），
并重录基线。**教训**：录基线前先确认被录链路**走的是成功路径**，否则基线会
把 bug 固化成「现状」。

## 4. 测试

| 范围 | 结果 |
|---|---|
| `test_p101_chat_event_baseline.py`（录 + 守卫合一） | 1 passed（断言模式） |
| 切片一新增：执行号在同步响应与流式 done 都出现 | 1 passed |
| 回归：`test_chat_api.py` + `test_p103_t04_execution_link.py` + 基线 | 26 passed |
| 录制模式（`P101_RECORD=1`） | 产物已生成并入库（切片一后已重录，diff 见 §2.1） |

## 5. 未完成 / 后续

| 编号 | 事项 | 说明 |
|---|---|---|
| U1 | 基线只覆盖**单步查询**意图 | 多步（multi_step）与 Agent 运行路径的事件序另录（计划里 P1-01 还要接 L4/研究/报表入口） |
| U2 | 录制用的是 **fake LLM**（确定性） | 真实 provider 的事件序可能多出 provider 特有帧（cached_tokens 等）⇒ 重构时以**服务端契约**为准，不以 provider 帧为准 |
| U3 | 「替换旧路径」本身 | 本次做了**基线** + 切片一（执行号对外可见）；路径替换（统一身份 / 步骤 / 证据 / 错误事件）属 P1-01 主体改造，未做 |
| U4 | 切片二：**Agent 编排入口**已接入；**Agent 运行时入口**（`app/domain/schemas.py::AgentRunRead`，工具直调）与 **API 直调入口**尚未接入 | 编排入口已补 `executionId`（**多步的执行号就是 run id** ⇒ 与 chat 同名字段，客户端一个键关联到底）；运行时入口没有 run id，只有「外层 chat 轮的执行号」可继承 ⇒ 需要沿 L4 调用链把执行号透传下去（未做） |
| U5 | 前端未消费 `executionId` | 契约已给出，但 UI 未展示执行号（供问题定位用）⇒ 待前端接入 |

## 6. 关联

- 计划：`docs/1211/1214/QA_Development_Plan_V1.2.md` §4 / §3（P1-01 行）
- 关联变更：`2026-12-14-p103-t02-legacy-baseline`（P1-03.T02 复现旧链路 —— 本次是同一思路在 chat 编排面的落点）
- 记忆：`qa-system-p103-t02-legacy-baseline`
