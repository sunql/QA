# D04 · P1-07 设计说明（design）

> 包号：D04 · P1-07　｜　基线：`993e7718`　｜　本包提交：`a61a599a`　｜　日期：2026-12-17

---

## 1. 设计目标（来自任务书 §3 执行清单）

| 编号 | 目标 | 本包的设计落点 |
|---|---|---|
| D04.01 | 列文档、Wiki、L4、研究、报表、OCR 及重排实际调用路径，标注能力、主体、数据级别和供应商 | `route-policy.csv`（取证型交付物，**不改代码**） |
| D04.02 | 在**原路由**强制许可交集；指定模型、旧亲和及降级都重新判定；受控数据空名单拒绝外部调用，模拟供应商计数必须为 0 | 许可交集**下沉到路由器**（§2） |
| D04.03 | 核配额并发占用与释放；超时/取消/429/无候选/异常均要结束计量；统一 SDK 与应用重试总预算，避免叠乘 | 重试总预算 SSOT（§3）+ 并发闸取证（§4） |
| D04.04 | 按 executionId 对照实际请求及 TokenUsageService；Wiki 和向量既有账本防重复；模型或维度切换交 B01；逐入口测试开关关闭 | 执行号入账 + 对账服务（§5） |

## 2. D04.02：许可交集下沉到路由层

### 2.1 为什么不是「再加一道入口侧的过滤」

入口侧过滤（chat 现状）只能覆盖**自己那条链路**。路由是**所有**链路的收口：
候选池在进入加权/阈值/亲和判定之前先过交集，于是**选主模型 / 沿用旧亲和 /
降级到备选**三条路径**共用同一份合规集合** —— 不存在「某条路径绕过授权」的口子。

### 2.2 组件

```
app/services/model_gateway/authorization.py        （新增）
  AuthorizationContext(controlled, allowlist, datasourceId)   不可变
  ├─ intersects(configs) -> list        交集（返回新列表，不改入参）
  ├─ permits(config) -> bool
  └─ ContextVar 载体：recordAuthorization / peekAuthorization / clearAuthorization

app/services/model_router_service.py              （改）
  selectModel(..., capability=CHAT)
      ① 能力过滤（既有，P1-07.T02）
      ② ★ 许可交集（新增，D04.02）  ← 在亲和判定**之前**
      ③ 软预算 → 最便宜（**在合规集合内**）
      ④ 旧亲和（**在合规集合内**找）
      ⑤ 成本阈值 → 加权随机（合规集合）
  selectFallbackModel(configs, excludeId, capability=CHAT)
      ① 能力过滤（既有）  ② ★ 许可交集（新增）  ③ 最便宜

app/services/chat_service.py                     （改，仅两处）
  _buildPipelineContext: 计算 controlled/allowlist → recordAuthorization(authz)
  processMessage / chat_stream_entry.processMessageStream: finally → clearAuthorization()
```

### 2.3 三个关键决定

**决定 1：许可交集用 ContextVar 承载，不给路由器加参数。**
仓内有十余处测试替身实现了 `selectModel(self, configs, prompt, ctx)`
（`test_chat_api` / `test_chat_service` / `test_report_templates` /
`test_research_model_selection` / `test_kpi_tier_a_chat_api` …）。
给公开方法加参数 ⇒ 所有替身立刻 `TypeError` ⇒ 「替身形状 ≠ 生产形状」。
ContextVar 只在**当前任务**内可见 ⇒ 每个 HTTP 请求一个新任务 ⇒ 不跨请求串味
（与 `execution_recorder` 同款做法）。

**决定 2：交集在「能力过滤之后」判定。**
能力不可用（没有 rerank / vision 模型）与授权不可用是**两种不同的失败**，
各有各的文案与 HTTP 码（503 vs 403）。能力先判 ⇒ 用户先看到「没有可用于
重排的模型」，而不是被授权文案盖住。已由单元用例钉死。

**决定 3：交集为空 ⇒ 拒绝，不放宽。**
受控数据 + 空授权名单 + 只有外部模型 ⇒ 403（`ControlledDataModelDenied`），
**不是**「挑一个最便宜的外部模型」也不是「静默降级成本地模型」。
本包的核心取证断言就是 **provider 调用计数必须为 0**。

### 2.4 「指定模型 / 旧亲和 / 降级」三条路径的落点

| 路径 | 落点 | 自动化节点 |
|---|---|---|
| 指定模型（`dto.modelId`） | chat 入口显式分支：能力闸（422）+ 授权闸（403）**既有**；本次未改语义 | `test_p107_model_gateway.py::TestCapabilityContract::test_explicitly_selected_embedding_model_is_rejected` |
| 旧亲和 | 路由器亲和分支在**交集之后**执行 ⇒ 被撤授权的旧模型已被排除 | `test_v13_d04_route_authorization.py::TestAffinityIsRejudged`（2 条）+ `test_v13_d04_route_policy.py::TestAffinityRevocation`（2 条） |
| 降级 | `selectFallbackModel` 内做交集 ⇒ 合规集合为空时返回 `None`（上层明确失败） | `test_v13_d04_route_authorization.py::TestFallbackIsRejudged`（2 条） |

### 2.5 覆盖面扩大的副作用（已核 + **一处漏判已修正**）

⚠️ **取证时漏判的一点（已修正，提交 `cc51945b`）**：chat 入口里有三条分支
在 `_buildPipelineContext` **之前**就解析出 LLM 客户端 ——

| 分支 | 位置 | 为什么早 |
|---|---|---|
| 供应商风险 | `chat_domain._handleSupplierRisk` | `_processMessageInner` 的意图分流在 line 636–651 就 `return`，**早于** line 701 的 `_buildPipelineContext` |
| Agent 直调 / L4 Agent 循环 | `chat_domain._handleAgentRun` / `chat_l4._runL4AgentLoop` | 同上；且 L4 在解析 LLM 客户端时**还没取到数据源** |

⇒ 这三条分支解析客户端时「许可交集」**尚未登记** ⇒ 路由器读到空上下文 ⇒
**绕过**授权闸 ⇒ 受控数据可能被发给未授权外部模型（L4 会真的跑只读 SQL 探表
⇒ 数据主体就是业务数据）。

**修正**：`ChatService._registerAuthorizationForDatasource(session, datasourceId)`
按数据源解析并登记交集，在三处**解析 LLM 客户端之前**调用
（读不到数据源 ⇒ 按未受控处理且**不抛**，不改变这些分支「失败就降级」的契约）。
`_handleSupplier360` / `_handleGraphReasoning` **不调 LLM** ⇒ 不引入多余登记。

副作用（修正后）：受控数据 + 空名单时，这三条分支会**明确 403**（而不是静默
降级到别的模型）—— 这是期望语义（拒绝优于静默外发）。

## 3. D04.03：重试总预算统一（避免叠乘）

### 3.1 目标形态

```
一次逻辑调用（同一模型）的**总**尝试次数 = TOTAL_ATTEMPT_BUDGET = 2
    ├─ SDK 内部重试层：max_retries = 0        （关闭 ⇒ 不叠乘）
    ├─ 客户端层（transient_retry）：承担唯一的同模型瞬态重试
    └─ 应用层（llm_retry_policy）：换模型/降级；重试窗口内**抑制**客户端层
```

### 3.2 组件

```
app/infrastructure/llm/transient_retry.py        （新增）
  TOTAL_ATTEMPT_BUDGET = 2        总尝试上限（端到端）
  SDK_INTERNAL_MAX_RETRIES = 0    SDK 内部层必须关闭
  isTransientError(exc)           瞬态判定（连接类 / 408 / 409 / 429 / 5xx）
  callWithBoundedRetry(caller, maxAttempts, ...)  有界重试（指数退避 1s~4s）
  suppressClientRetry()           ContextVar 抑制开关（上层接管时让位）

app/infrastructure/llm/openai_client.py          （改）
  _buildRealClient: max_retries=0 + timeout=LLM_REQUEST_TIMEOUT_SECONDS
  complete / complete_with_tools: 并发闸内跑 callWithBoundedRetry
  completeStream: **只**重试「建流」这一次调用（未产出 chunk ⇒ 重发安全）

app/infrastructure/llm/embedding_client.py        （改）同上（无流式）

app/services/llm_retry_policy.py                 （改）
  _retryWithBackoff: 在 suppressClientRetry() 窗口内执行 ⇒ 两层不叠乘
  重新导出 TOTAL_ATTEMPT_BUDGET / SDK_INTERNAL_MAX_RETRIES

app/config.py                                     （改）
  LLM_REQUEST_TIMEOUT_SECONDS（默认 120）
  LLM_SDK_MAX_RETRIES（默认 0）
```

### 3.3 为什么「关闭 SDK 内部层」不会降低韧性

关闭前，无应用层重试的链路（wiki_qa / report / 研究 / 学习 / 合同条款 /
文档关系 / 假设 …）只靠 SDK 内部层兜底。关闭后这层没了 ⇒ **客户端层**
（`transient_retry`）补位：同样的瞬态判定、同样的指数退避、同样 2 次预算，
而且**对所有链路一致**（此前 SDK 层与 tenacity 层的退避口径并不一致）。

### 3.4 「不叠乘」的可执行判据

`test_v13_d04_retry_budget.py::TestNoRetryMultiplication::test_app_and_client_layers_do_not_multiply`：
应用层重试套着客户端层重试 ⇒ **真实调用次数 == 2**（不是 4）。

### 3.5 超时的取值理由

SDK 默认 `read/write/pool = 600s` ⇒ 一个挂死的 provider 能占住连接 10 分钟
（且并发闸槽位一起被占）。改成显式 `LLM_REQUEST_TIMEOUT_SECONDS`（默认 120s），
**超时本身也是「结束计量」的一种形态**（`LlmClientError` ⇒ 失败留痕行）。

## 4. D04.03：配额并发占用与释放（X04）

仓内的「配额」= **LLM 并发闸**（`llmConcurrencyLimit`，`asyncio.Semaphore`）：
每次真实 HTTP 调用占一个槽位。取证结论：

- `acquire_llm_concurrency()` 用 `async with` ⇒ **异常与取消都归还**槽位；
- 本包**只补测**（未改实现）：不超发、等待者取消不泄漏、持有者取消归还、
  被取消的等待者**从未发起调用**（⇒ 不会有对应计量行 ⇒ 用量一致）。

实测节点：`app/tests/unit/test_v13_d04_concurrency_quota.py`（4 条）。

⚠️ **另一类「硬配额」**：Agent 编排的 run 级预算（iteration / tool / cost /
time，见 `agent_orchestration_store.assertExecutionAllowed`）由**行锁**
（`with_for_update` + `populate_existing`）串行判定 ⇒ 不存在并发超发。
本包**未改**该子系统（A02 / D05 域内），登记为「已有证据 + 外部待验」。

## 5. D04.04：执行号入账 + 用量对账

### 5.1 为什么需要执行号

`session_token_usage` 此前只有 `session_id` ⇒ 一轮对话的多条计量行无法归并到
「哪一次执行」，对账只能靠时间窗猜。迁移 0217 加
`session_token_usage.execution_id`（UUID，与 `session_message.execution_id` /
`evidence.execution_id` **同族同型**）。

### 5.2 写入侧：自动取当前执行上下文

`TokenUsageService.recordUsage(..., executionId=None)` ⇒ 未显式给出时从
`execution_recorder.peekExecution()` 取 ⇒ **同一轮里的多次调用自动归到同一把号**。

⚠️ **可空是刻意的**：计划阶段的调用**先于**执行号建立（执行号在「本轮真正要
跑查询的那一处」建立，见 `execution_recorder.beginExecution` 的说明）⇒ 那些行
本就**没有**执行号 ⇒ 记 NULL 比编一个号更诚实 ⇒ 对账时归入「未归属执行」。

### 5.3 对账服务

```
app/services/usage_reconciliation_service.py      （新增）
  reconcileUsageRows(rows)          → UsageReconciliation（行数/token/成本/purpose/模型/留痕行数）
  diffAgainstReported(rows, ...)    → UsageDiff（账本 - 报告；tokenDelta==0 才算一致）
  loadUsageRows(session, sessionId=, executionId=)  读侧（**不给条件不扫全表**）
```

「不双计」的可执行判据：**账本 token 合计 == 响应报告的 `tokensUsed`**。
成本允许 `Numeric(10,6)` 的舍入容差（1e-6）。

### 5.4 「Wiki 和向量既有账本防重复」的含义

三个账本**刻意分表**（不是重复）：`session_token_usage`（会话）、
`wiki_token_usage`（wiki / 学习 / wiki 向量同步）、编排用量表（Agent 编排）。
「防重复」= **同一次调用不得被记两次**（账本合计 == 报告值）+
**跨账本不得互相冒领**（chat 的调用不得出现在 wiki 账本）。
已由 `test_v13_d04_usage_reconcile.py` 两条用例钉死。

### 5.5 「模型或维度切换交 B01 走新索引」

本包**零改动**向量发布链。Embedding 身份判定沿用迁移 0214
（`model_gateway/embedding_identity.py`：模型 / 维度不符 ⇒ fail-closed 丢弃
旧索引命中）。换版 ⇒ **新索引**，由 B01 负责重建与切换。

### 5.6 「逐入口测试开关关闭」

本包的**每一处**新增能力都有「关闭即等价于旧行为」的分支：

| 开关 | 关闭时的行为 |
|---|---|
| 许可交集 | `controlled=False` ⇒ 交集为空 ⇒ 不过滤（`test_v13_d04_route_authorization.py::TestAmbientAuthorizationContext::test_cleared_context_disables_enforcement`） |
| 客户端层重试 | `suppressClientRetry()` 窗口内不重试 ⇒ 只由应用层负责 |
| SDK 内部重试层 | `max_retries=0` ⇒ 本层不重试（**这是默认值**，不是开关） |
| 执行号入账 | `executionId` 为空 ⇒ 记 NULL（可空列）⇒ 与迁移前等价 |

## 6. 不变量清单（review 用）

1. 受控数据 + 空授权名单 ⇒ **外部模型调用次数为 0**（不是「调用了但被拒绝」）。
2. 能力不可用与授权不可用是**两种**失败（503 vs 403），不互相遮蔽。
3. 一次逻辑调用（同一模型）的**总**尝试次数 ≤ 2（SDK + 客户端 + 应用合计）。
4. 账本 token 合计 == 报告值（差 0）；失败/降级留痕行**不算**重复计费。
5. 许可交集**不影响**未受控数据源与内部模型（默认行为零变化）。
6. 路由器的**公开签名不变**（替身兼容）。
7. 本包**不改** A02 的执行号/幂等/取消逻辑，**不改** B01 的向量发布链。
