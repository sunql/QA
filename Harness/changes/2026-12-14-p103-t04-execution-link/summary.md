# P1-03.T04 记录事实（第一批：执行号写入链）— 汇总

任务书（P1-03 T04）：

> 在实际执行时写依赖快照；数字关联执行记录和指标版本，制度判断关联条款与生效期。
> 本体和工具记录发布号或调用版本，不记录明文密钥或原始敏感结果。
>
> **完成判据**　一个结论可多证据，一条证据可供多个结论，伪造或未知引用不可绑定。

上游：P1-03.T03（PR #194）定好了存储形状（迁移 0210：4 个可空列 + 唯一键 + 索引）。

---

## 结论先行

- **本批是 T04 的「数字 ↔ 执行记录」半边**，把 T03 的存储形状接上**写入链**：
  执行号在**执行时**生成/登记，落在**证据行、回答行、会话状态**三处，
  三处**读同一个号**（不是各自生成 ⇒ 同一事实只存一处）。
- **执行号的语义 = 一次执行单元**：
  - **单步**：一轮对话里那一次查询。★ **重试复用同一个号** ⇒ 失败尝试与成功尝试
    同属一次执行 ⇒ 证据（只记成功那次）与消息指向同一个执行。
  - **多步**：**整个 run**（= `multi_step_run.id`，与 T01 契约夹具「多步 run id
    预留」一致）⇒ run 内所有步骤的证据与最终消息共享一个号。
- **未绑定 ⇒ NULL = 未知**（与 T02 的状态口径一致：不因缺列而误判为已证实）。
- ⚠️ **本批尚未满足 T04 的完成判据**（多对多绑定 / 指标版本 / 条款生效期 /
  本体与工具版本）—— 见「未做」。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/app/services/execution_recorder.py`（新） | 执行号载体（ContextVar）：`recordExecution` / `peekExecution` / `clearExecution`；`ExecutionSnapshot`（执行号 + 数据源 + 指纹） |
| `backend/app/services/chat_usage.py` | `_runQueryWithRetry`：**不生成**（重试内部 ⇒ 必须复用同一轮的号） |
| `backend/app/services/chat_service.py` / `chat_stream_query.py` | 同步/流式单步在「本轮要跑查询的那一处」`beginExecution()`（**每轮一个号**） |
| `backend/app/services/multi_step_persist_hooks.py` | `_openRun`：落 **run id** 作执行号（多步口径） |
| `backend/app/services/evidence_record_service.py` | 证据行写 `execution_id`（在**调用方 context 内**读取 ⇒ 后台任务只拿值，不依赖 context） |
| `backend/app/services/chat_context.py` | assistant 行写 `execution_id`；会话状态写 `last_execution_id` + `policy_fingerprint` |
| `backend/app/tests/integration/test_p103_t04_execution_link.py`（新） | 9 条：载体语义（3）+ 消息行（2）+ 证据行（2）+ 会话状态（2） |

## 为什么连接键是「执行号」（T03 已定，此处是写入侧确认）

**证据行在执行时落库，assistant 行在轮次末落库** ⇒ 执行那一刻拿不到
`message_id` ⇒ 只能用执行号。写入链因此是：

```
执行（守卫判定通过）
  └─ 登记执行号（单步：自建 UUID；多步：run id）
       ├─ 查询成功 → 证据行 execution_id        （执行时）
       ├─ 轮次末   → assistant 行 execution_id   （轮次末）
       └─ 轮次末   → session_query_state.last_execution_id + policy_fingerprint
```

## 关键口径

| 事项 | 口径 | 理由 |
|---|---|---|
| **每轮一个号** | 号在「**本轮要跑查询的那一处**」建立（同步单步 / 流式单步各一处） | ★ 开发期实测的回归：初版把「无号则生成」放在 `_runQueryWithRetry` 里 ⇒ ContextVar 在同一任务内**跨轮存活** ⇒ 第二轮复用了第一轮的号 ⇒ 同一 `(session_id, execution_id)` 出现两条 assistant 行 ⇒ **撞 0210 的唯一键** ⇒ 追问请求 500。⇒ 生成点必须是「轮」而不是「查询函数」 |
| **重试** | 复用**同一个**执行号 | 重试在 `_runQueryWithRetry` 内部 ⇒ 同一轮内同一个号；失败尝试与成功尝试是同一次执行单元；证据只记成功那次 ⇒ 两者同号才能连上 |
| **多步** | 执行号 = `multi_step_run.id` | T01 契约夹具预留的位置；编排层先落 ⇒ 各步骤不会覆盖它 |
| **无执行**（闲聊 / 存量 / 无身份） | NULL = 未知 | 与 T02 的 `policy_status=unknown` 同款：不因缺列而误判 |
| **会话状态的两列** | **每轮覆写**（含置 NULL） | 与同处的 `last_sql` 同款语义（"最后一轮"）；本轮没有数据执行 ⇒ 续问侧按「不可判」处理，fail-closed |
| **证据侧读号的时机** | 在**调用方 context 内**同步读 | 与既有的 `session_id` 同款（避免异步链路的 context 传播微妙性）；后台任务只拿值 |

## 未做（T04 剩余半边）

| 缺口 | 现状 | 需要什么 |
|---|---|---|
| **结论 ↔ 证据 多对多**（T04 完成判据本体） | `evidence.claim_id` 是**单**外键 ⇒ 「一条证据供多个结论」结构上做不到 | 新建 `claim_evidence(claim_id, evidence_id, role)` 关联表 + 绑定校验（**伪造或未知引用不可绑定**：claim/evidence 必须存在、来源类型必须相容） |
| **指标版本** | `METRIC_RESULT` 的 payload 有 `metric_code` / `period`，**无版本** | 落 `metric_version`（KPI catalog 的版本）与 `semantic_release_id` |
| **制度判断 ↔ 条款与生效期** | chat 渠道**根本没有**制度解释来源（T02 已证：citations 从不写） | 属 **T05 定位原文**（页码/坐标/原件哈希/生效期） |
| **本体与工具的发布号/调用版本** | `nl2sql_wiki_trace` 只覆盖计划阶段、无版本列；工具调用无版本 | trace 加发布号；工具调用记调用版本 |

⇒ **T04 的完成判据要等「多对多绑定 + 绑定校验」落地才算收口**；本批只是把
「数字 ↔ 执行」这半边接通。

## 本批不做（别的批次）

- **不改放行行为**：执行号缺失 ≠ 隔离；它只是「能不能回溯到执行」的事实。
- **不回填存量**：0210 的四列对存量行恒 NULL（回填 = 伪造当时指纹，判据 A 禁止）。
- **不引入新表**：本批只写已建好的四列。

## 工作包信息

```
工作包  P1-03.T04 第一批（执行号写入链）
基线     main d4dfb459 + T03（迁移 0210）；分支 feat/p103-t04-execution-link
迁移     无新增（复用 T03 的 0210）
```
