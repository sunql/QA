# V38 · 会话亲和计轮口径对照与决策建议（D04.04 / V10）

- 日期：2026-12-19　｜　分支：`feat/v14-d04`　｜　状态：**待业务裁决；未改路由**

## 1. 现状实测（同一轮含 4 次模型调用）

样本：`test_v14_d04_gaps.py::TestAffinityWindowVsRoundCalls::test_one_round_four_provider_calls_but_turn_count_counts_rows`
（真实 PG + 完整 API `/api/v1/chat` + fake provider；模型配置 `cost_per_1k_input=0.001 / output=0.002`）。

| 项 | 实测值 |
|---|---|
| 用户问答轮数（qaRound） | **1** |
| 模型调用次数（provider 调用） | **4**（plan / sql / chart_label / answer，每次 10+5 tokens） |
| 四次调用费用 | 每次 0.000020 USD；合计 **0.000080 USD** |
| 计量行数（`session_token_usage`） | **3**（plan+sql 合并为 `nl2sql` 行；另有 `chart`、`answer`） |
| `getSessionTurnCount(sessionId)` | **3**（= 计量行数） |
| `SESSION_AFFINITY_TURNS` 默认 | **3**（`backend/app/config.py:382`） |
| 第 2 轮是否仍在亲和窗口 | **否**：`3 < 3` 为假 ⇒ 路由器不走旧亲和，按预算/阈值/加权重选 |

路由器代码：`backend/app/services/model_router_service.py:146`
`if ctx.sessionTurnCount < self._affinityTurns and ctx.priorModelId is not None:`
`sessionTurnCount` 来源：`app/services/token_usage_service.py:getSessionTurnCount` = `COUNT(*) FROM session_token_usage WHERE session_id=?`。
⇒ **一轮 chat 产生 ≥3 行计量，默认窗口 3 一轮即失效**。流式/多步路径行数可能更多。

对照证据（纯函数）：`test_router_affinity_window_is_row_count_not_qa_round`
- `turnCount=2 < 3` ⇒ 命中亲和，返回 prior（即使 prior 权重为 0）；
- `turnCount=3 = 3` ⇒ 不命中亲和，按加权选 other。

## 2. 备选方案

| 方案 | 改动 | 影响 | 成本 |
|---|---|---|---|
| A. 维持现状（按计量行计轮） | 无 | 默认 3 轮窗口实际只覆盖 0–1 个用户问答；亲和基本失效 | 无 |
| B. 放大 `SESSION_AFFINITY_TURNS` | 只改配置（如 3→12） | 仍按内部调用数漂移；多步/流式行数不固定，窗口不精确 | 无 |
| C. **按「一个完成的用户问答」计轮**（推荐） | 亲和判定改用「已完成完成轮次」计数（如会话消息/执行号/round 维度），**调用费用仍按实际逐次记录** | 窗口语义稳定=前 N 个用户问答沿用上一模型；计量行不变（仍逐次计费） | 需改路由器上下文装配与 `getSessionTurnCount` 调用方，属 V38 批准后工作 |

## 3. 建议（提交 V38 业务裁决）

- **建议采纳方案 C**：按一个完成的用户问答计 1 轮；内部每次模型调用仍逐次记账（费用不合并成一次）。
- **批准前不擅自改变路由策略**：本包**未修改** `ModelRouterService` 亲和实现与 `SESSION_AFFINITY_TURNS` 默认值；
  现状行为保持受限/不变。
- 若采纳 C，修复范围：`chat_service` / `chat_stream_*` / `chat_multistep` 的 `RoutingContext.sessionTurnCount` 装配
  与研究 `research_agent_model_resolution.buildRoutingContext` 同源口径；补「一轮 4 次调用后第 2 轮仍命中亲和」回归测试。
- 审计口径：`qaRound` 与 `providerCalls` 必须**并列**出现在用量/对账视图（见 `round-vs-calls.csv`），避免把调用次数误读成问答轮数。

## 4. 下游

- V38 业务决策人 / 产品负责人：裁决 A/B/C。
- D04（后续批次）：批准 C 后按上述范围修改并补回归。
- A02：若采用执行号/完成轮次作为轮计数，需对齐 A02 执行上下文口径。
