# OPS-01 设计（design）

> 契约、粒度、口径、数据流、权限与回退面。所有「怎么算」只写一处
> （`backend/app/services/ops_metrics/vocabulary.py`），本文件只解释**为什么**。

## 1. 边界（D 线 vs A 线）

| 本包（D 线）做 | 本包**不做**（A 线持有） |
|---|---|
| 运营指标聚合与口径字典 | 题目与评分逻辑 |
| 运营界面（看板 / 用量 / 评测页） | 评分器实现（P1-09 `p1_09_review.py` **一字未改**） |
| 反馈闭环状态机与权限 | 评测运行与题库生成 |
| 正式评分**分母口径**（唯一题数） | 分数计算与阈值 |

⇒ 若需要评分器改动，本包只**写接口需求**交主控（见 `tasks.md` §接口需求）。

## 2. 粒度与去重键（T02）

```
请求 request   = session_message(role='user') 的一行
执行 execution = 一次问答执行，去重键 = execution_id   ← 问答量按它计数
尝试 attempt   = 一次真实 LLM 调用 = session_token_usage 的一行  ← Token/成本按它计量
步骤 step      = multi_step_step 的一行
```

**为什么不能用 `session_token_usage` 行数当问答量**：一次回答会触发多次真实模型
调用（计划 + 生成 + 反思 + 重试）⇒ 行数会把「一次回答」算成 N 次问答。
**为什么 Token 不能按执行合并**：每一次真实调用都要计费，合并即少计费。

## 3. 事实来源与合并

| 来源 | 事实 | 执行号列类型 |
|---|---|---|
| `session_message`（assistant 行） | 会话、用户、耗时、正文、SQL、引用、路由层、语义发布号 | UUID |
| `session_token_usage` | 每次模型调用（模型、Token、成本、来源口径、时刻） | UUID |
| `ai_application_run` | 应用、应用版本、运行状态、错误码 | 文本(64) |

三者的执行号列**类型不同**，直接 JOIN 会把「一次执行多次调用」放大成多行 ⇒
**先各自读取、再在 Python 侧按执行号归并**（`facts.py::_mergeFacts`），
保证去重键唯一。

## 4. 互斥失败分类（T02/T03）

判定优先级自上而下，命中即停：

| 分类 | 依据 |
|---|---|
| `CANCELLED` | 有 assistant 行且 `interrupted = true`（客户端断连兜底） |
| `NO_ANSWER` | 有 assistant 行但正文为空 |
| `REJECTED` | **无** assistant 行但**有**模型调用（消耗了 Token 却没交付回答） |
| `DEGRADED` | 有回答、有 SQL，但 `semantic_release_id IS NULL` |
| `ANSWERED` | 其余 |
| `UNKNOWN` | 既无回答也无调用（自检兜底） |

⚠️ **降级是代理口径**：仓库没有逐执行的降级标记列，`semantic_release_id IS NULL`
同时覆盖「存量行」「没走快照」「降级直读」⇒ **会高估**。本包把它单列为
`DEGRADED`、在指标字典里写明限制，并登记接口需求给 A 线（见 `tasks.md`），
**不假装它是精确值**。

## 5. 零分母（T03）

比率型指标（检索命中率 / SQL 成功率）分母为 0 ⇒ `value = null` 且
`state = "NO_DATA"` ⇒ 前端显示「—」+「无数据」，**绝不显示 0%**。
分位指标无样本 ⇒ 同理。
计数型指标分母为 0 时 `value` 就是 0（确实是 0 条），但比率仍是 `null`。

## 6. 指标字典（交付物）

`GET /api/v1/ops-metrics/dictionary` 下发 15 条指标的定义（分子 / 分母 / 单位 /
口径说明）+ 粒度 + 维度 + 分类词表。**服务端与前端共用同一份 key** ⇒
不会出现「看板一种数、对比另一种数」。

| 指标 | 分子 | 分母 | 零分母 |
|---|---|---|---|
| questionCount 问答量 | 去重执行数 | — | 计数 |
| activeUsers 活跃用户 | 去重用户数 | — | 计数 |
| answeredCount 已回答 | ANSWERED+DEGRADED | 执行总数 | 计数 |
| noAnswerCount 无答案 | NO_ANSWER | 执行总数 | 计数 |
| cancelledCount 取消 | CANCELLED | 执行总数 | 计数 |
| rejectedCount 拒绝 | REJECTED | 执行总数 | 计数 |
| degradedCount 降级 | DEGRADED | 执行总数 | 计数 |
| retrievalHitRate 检索命中 | 有引用执行数 | 执行总数 | **无数据** |
| sqlSuccessRate SQL 成功 | 产出 SQL 且交付回答 | 产出过 SQL | **无数据** |
| responseTimeP50/P95Ms | 分位数 | 有耗时样本数 | **无数据** |
| modelCallCount 模型调用 | 流水行数 | — | 计数 |
| retriedExecutionCount | 调用数>1 的执行 | 执行总数 | 计数 |
| totalTokens / totalCost | 逐次累加 | — | 计数 |

## 7. 反馈闭环（T05/T06）

```
answer_feedback (CHAT-01)
   │  ingest（幂等：只取未导入的反馈；同执行号不重复建案）
   ▼
ops_feedback_case  OPEN
   │ attribution（记责任包 + 首个失败）   ⇒ ATTRIBUTED
   │ arbitration（争议裁定）              ⇒ ARBITRATED
   │ approval（批准 / 驳回）              ⇒ APPROVED / REJECTED
   │ replay（**新**案件，同一 sample_key）⇒ 新案件 OPEN
   │ close                                ⇒ CLOSED
   ▼
ops_feedback_event（只增不改：保留审批与重跑历史）
```

### 三条硬规则

1. **重复导入不重复建案**：`(sample_key, execution_id)` 唯一 + 导入只取
   「尚未导入」的反馈（按 `feedback_id` 反查）。
2. **重放不重复入题**：正式分母 = **DISTINCT `sample_key`**（已批准案件）
   ⇒ 重放案件即使被批准也不会把分母 +1（G5：不能把重复执行算新增题）。
   重放**沿用原 `sample_key`**，并继承首个失败说明。
3. **未批准样本不进正式评分**：分母只数 `APPROVED`；未审批时登记**正式**重放
   ⇒ 409（`CASE_NOT_APPROVED`）。

### 状态机（单向推进）

```
OPEN → ATTRIBUTED → ARBITRATED → APPROVED / REJECTED → CLOSED
        └────────────────────────→ APPROVED / REJECTED ──┘
OPEN → CLOSED（误报直接关闭）
```

倒退 / 跳级 ⇒ 409 `INVALID_CASE_TRANSITION`。

## 8. 权限与脱敏（T07）

| 入口 | admin | 非 admin | 匿名 |
|---|---|---|---|
| `GET /ops-metrics/summary` `/executions` | 全量 | **仅本人名下执行** | 401 |
| `GET /ops-metrics/dictionary` | 可读 | 可读 | 401 |
| `GET /ops-feedback/**` | 可读 | **403** | 401 |
| `POST /ops-feedback/**`（含 ingest） | 可写 | **403** | 401 |

**受限范围必须同时收敛三张来源表**：只过滤 `session_message` 不够 ——
别人的会话里发生的模型调用仍会被归并成一个执行 ⇒ 非 admin 会看到别人的执行
（越权）。因此受限范围额外用「会话归属白名单」过滤 `session_token_usage`，
并用 `principal` 过滤 `ai_application_run`（**fail-closed**：拿不到归属即不可见）。

**脱敏在服务端完成**：明细与案件负载**根本没有** question / content / comment
字段（不是「前端不显示」）⇒ 泄漏面在服务端闭合。

## 9. 迁移编排（0232）

- 本分支实测 head = **0229**（ONT-08 的 0230 与 GOV-01 的 0231 **尚未合入主线**），
  任务书写的 0231 与仓库现状不一致；
- 本包取号 **0232**（避免与 0230 / 0231 撞号），`down_revision = "0229"`；
- ⚠️ **交接事项**：主线合入 0230 / 0231 后，需把本迁移的 `down_revision` 改成
  `"0231"`，否则出现两个 head（已登记在 `tasks.md` §接口需求与 `summary.md` §阻塞）。

两张表：
- `ops_feedback_case`：案件当前状态（`sample_key` / `execution_id` 唯一）；
- `ops_feedback_event`：只增不改的事件流水。

## 10. 开关与回退面

- `ENABLE_OPS_METRICS`（**默认关**）：路由**始终注册**，开关关闭时端点一律
  **404**（未开启 ⇒ 这个面不存在）⇒ 回退 = 关开关，**数据与审批历史保留在库里**；
- 登记在 `test_feature_flags_two_state.py` 的**服务闸门**两态表；
- 写面登记在 `test_governance_write_route_auth.py`（admin 门禁），读面登记在
  「登录即可」与「限 admin」两张表。

## 11. 前端

| 组件 | 用途 | 挂载页 |
|---|---|---|
| `OpsMetricsPanel` | 指标卡 + 维度选择 + 执行明细 | `OpsDashboardPage`（全量）、`UsagePage`（按模型，不带明细） |
| `OpsFeedbackPanel` | 唯一题数 / 已批准 / 待处理 + 案件列表 | `RetrievalEvalPage` |

- 两组件都走**仓库通用分页模板** `useTablePagination()`（不硬编码 `pagination={{…}}`，
  否则被 `listPaginationTemplate` 守卫判红）；
- 零分母显示「—」+「无数据」，不显示 0%；
- i18n：`opsMetrics.*` / `opsFeedback.*` 中英双语补齐（`zh-CN.ts` + `en-US.ts`）。
