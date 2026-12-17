---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/research.py
  - backend/app/services/research_task_service.py
  - backend/app/services/research_session_service.py
  - backend/app/services/research_agent_service.py
  - backend/app/services/research_agent_ports.py
  - backend/app/services/research_agent_phases.py
  - backend/app/services/research_step_result.py
  - backend/app/services/research_run_state.py
  - backend/app/services/research_event_outbox.py
  - backend/app/services/research_event_bus.py
  - backend/app/services/research_json_encoder.py
  - backend/app/services/research_hypothesis_test.py
  - backend/app/services/research_evidence_summary.py
  - backend/app/services/report_planner.py
  - backend/app/services/report_renderer.py
  - backend/app/services/report_semantic_context.py
  - backend/app/services/session_claim.py
  - backend/app/domain/research_models.py
  - backend/app/domain/research_schemas.py
  - backend/app/main.py
  - frontend/src/pages/research/ResearchListPage.tsx
  - frontend/src/pages/research/ResearchSessionPage.tsx
  - frontend/src/pages/research/ResearchComparePage.tsx
  - frontend/src/pages/research/ResearchReportPage.tsx
  - frontend/src/pages/research/ResearchHistoryPage.tsx
  - frontend/src/components/research/ResearchCompareView.tsx
  - frontend/src/components/research/ReportRenderer.tsx
  - frontend/src/api/research.ts
  - frontend/src/stores/researchStore.ts
  - frontend/src/App.tsx
tags: [业务域, 研究工作台]
---

# 研究工作台（研究会话 → 多源对比 → 研究报告）

> 让用户用一句业务问题驱动一次**多轮、可暂停、可恢复**的研究：状态机在后台跑，
> 遇到需要人类判断的节点停下来问（检查点），最终产出**带引用、可核对**的研究报告；
> 页面覆盖「发起 / 会话 / 对比 / 报告 / 历史」五个视图。

本页讲**业务流与工程约束**。**证据规则**（结论凭什么算「已验证」）见 [[research_evidence_contract]]；
**平台能力**（事件回放 / 崩溃自愈 / mode 差异化 / 成本闸门）见 [[research_platform_capabilities]]；
本页不重复那两页，只写「一条研究请求从进来到报告出去要经过哪些关卡、每道关卡会卡在哪里」。

---

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/research`（`frontend/src/App.tsx:220`）<br>`ResearchListPage.tsx` | `POST /api/v1/research/sessions`（201）<br>`GET /api/v1/research/sessions` | `research_session` | 发起新研究（选数据源 / 模型 / mode）、我的会话列表 |
| `/research/:id`（`App.tsx:223`）<br>`ResearchSessionPage.tsx` | `POST /api/v1/research/sessions/{id}/turns`（202）<br>`POST /api/v1/research/checkpoints/{cid}/answer`<br>`GET /api/v1/research/sessions/{id}`<br>`POST /api/v1/research/sessions/{id}/abort` | `research_turn` / `research_checkpoint` / `research_run_state` / `research_step_result` / `research_task` | 会话主视图：SSE 实时进度 + 检查点决策 + 时间线 |
| `/research/compare`（`App.tsx:222`）<br>`ResearchComparePage.tsx` → `ResearchCompareView.tsx` | `GET /api/v1/research/sessions/{id}/reports`<br>`GET /api/v1/research/sessions/{id}/report` | `research_report` | 多会话并排对比（四行：标题 / 执行摘要 / 关键发现 / 方法学） |
| `/research/:id/report`（`App.tsx:224`）<br>`ResearchReportPage.tsx` | 同上（`?version=N`） | `research_report` | 报告渲染 + 版本切换 |
| `/research/history`（`App.tsx:221`）<br>`ResearchHistoryPage.tsx` | `GET /api/v1/research/sessions` | `research_session` | 历史会话全量：查看 / 多选 / 删除 / 对比 |
| SSE（无独立页面） | `GET /api/v1/research/stream?sessionId=&lastEventId=` | `research_event_outbox` | `research.*` 事件族，支持按 `seq` 回放 |

**路由前缀**：`APIRouter(prefix="/research", dependencies=[Depends(getCurrentUser)])`
（`backend/app/api/v1/research.py:144`）⇒ 实际路径是 `/api/v1/research/...`。

---

## 业务逻辑

### 一条研究请求的完整路径

```
POST /research/sessions                       ① 建会话（解析数据源 + 模型）
  └─ 201，session.status = awaiting_user?（见下）
POST /research/sessions/{id}/turns            ② 追加一轮（202 Accepted）
  ├─ 归属校验 assert_research_session_ownership   → 他人会话 = 404
  ├─ 幂等键命中 ⇒ 回放首次 turnId（不再写新轮次）
  ├─ claim invariant 断言 expected="free"      → 上一轮在跑 = 409
  ├─ appendTurn（写 research_turn）
  ├─ enqueueTask（写 research_task，status=pending）★ 必须与 turn 同事务
  ├─ commit                                    ★ 台账与 turn 同生共死
  └─ background.add_task(_runTurnInBackground)  ★ 202 先返回，状态机后台跑
       ├─ claimTask（原子条件 UPDATE：pending→leased）+ 立即 commit
       ├─ service.runTurn(...)  → 相位机：esl → plan → execute → verify → report
       │     └─ 每相位边界 commit（= 暂停点与 finding 的持久化保证）
       └─ finishTask(done / failed) + commit
GET /research/stream?sessionId=...            ③ SSE 进度（先订阅，再提交 turn）
POST /research/checkpoints/{cid}/answer       ④ 用户决策 → resumeTurn（后台）
GET /research/sessions/{id}/report            ⑤ 读报告
```

### 状态机与相位

相位常量（`backend/app/services/research_agent_ports.py:45-51`）：

相位常量（`backend/app/services/research_agent_ports.py:42-51`）：

| 序 | 常量 | 职责 |
|---|---|---|
| 0 | `PHASE_INTENT = "intent"` | 意图识别 / 入口分流 |
| 1 | `PHASE_ESL = "esl"` | **EnterpriseSemanticLayer** 三臂检索（业务对象 / 指标 / 知识）；也是「空 scope 改写通道强制重跑」的相位 |
| 2 | `PHASE_PLAN = "plan"` | 出研究计划（步骤列表） |
| 3 | `PHASE_EXECUTE = "execute"` | 逐步执行（SQL / 检索），落 `research_step_result` |
| 4 | `PHASE_HYPOTHESIS = "hypothesis"` | 假设挑选，落 `research_checkpoint` |
| 5 | `PHASE_VERIFY = "verify"` | 验证假设，落 `research_finding` |
| 6 | `PHASE_REPORT = "report"` | 装配报告 + 归档 `research_report` |

完整顺序见 `PHASES = ("intent", "esl", "plan", "execute", "hypothesis", "verify", "report")`
（`research_agent_ports.py:42-43`）—— **7 个相位，序号连续，没有空洞**。

会话状态（`research_agent_ports.py:91-94`）：
`running` / `awaiting_user` / `done` / `failed`；
`research_session_service.TERMINAL_SESSION_STATUSES = {"done", "failed", "aborted"}`
（`backend/app/services/research_session_service.py:56`）。
⚠️ **`aborted` 只在服务层的终态集合里**，不在 `research_agent_ports` 的 `STATUS_*` 里——
两处字面量集合**不重合**，读代码时容易漏。

### 检查点（人在环）

检查点类型（`research_agent_ports.py:53-57`）：

| 类型 | 触发点 | 决策后恢复到 |
|---|---|---|
| `CHECKPOINT_INTENT = "intent"` | 固定 #1：ESL 三臂范围确认 | `plan` |
| `CHECKPOINT_PLANNING = "planning"` | 固定 #2：计划确认 | `execute` |
| `CHECKPOINT_HYPOTHESIS = "hypothesis"` | 固定 #3：假设挑选 | `verify` |
| `CHECKPOINT_RUNTIME_DYNAMIC = "runtime_dynamic"` | 动态：ESL 冲突 | `plan`（决策后直进 plan） |
| `CHECKPOINT_LOW_CONFIDENCE = "low_confidence_step"` | 动态：执行步失败 / 空数据 | — |

恢复相位映射见 `NEXT_PHASE_BY_CHECKPOINT`（`research_agent_ports.py:61-65`：
`intent→plan`、`planning→execute`、`hypothesis→verify`）。

⚠️ **这张表只是「兜底」，权威恢复点是 checkpoint 的 `options["resumePhase"]`**
（`research_agent_ports.py:59-60` 的注释原文：「固定 checkpoint 的恢复点（**兜底**）；
权威恢复点是 `options["resumePhase"]`，见 `nextPhaseForPhase`」）。
**动态 checkpoint 没有表项，只能走 options。**

⚠️ **`modify` 动作在 `planning` 相位会触发 replan**（`research_agent_phases.py:752-758`：
`action == ACTION_MODIFY and checkpoint.phase == CHECKPOINT_PLANNING` ⇒
`ResumeDecision(phase=PHASE_PLAN, isReplan=True)`）。
⚠️ **replan 有次数上限** `MAX_REPLAN_PER_TURN`：超限则按 `confirm` 推进（`research_agent_phases.py:759-761`）。
⚠️ **判定顺序**：改写问题 > replan > （reject → abort，否则按 `nextPhaseForPhase`）
（`research_agent_phases.py:748-752`）——**「改写问题」优先级最高**，命中即 `phase=PHASE_ESL`。

### ★ 孤儿任务 reaper（崩溃自愈）

**代码**：`backend/app/services/research_task_service.py:182-219` 的 `reapOrphanedTasks`。

| 事实 | 证据 |
|---|---|
| **触发时机** = **进程启动时**（`main.py` 的 `lifespan`），**不是**周期任务 | `backend/app/main.py:344-357` |
| 触发位置 | **在 schema drift 校验之后**（表已存在）、**不受** `SKIP_SCHEMA_CHECK` 管辖 | `main.py:340-343` |
| 失败处置 | **只记 ERROR，不阻塞启动**（`except Exception: logger.exception(...)`） | `main.py:356-357` |
| 回收范围 | **只回收 `status='leased'`**（崩在**跑中**） | `research_task_service.py:198-204` |
| 写入 | `status='orphaned'` + `error='进程重启时任务仍处于执行中'`（`ORPHAN_ERROR` 单一字面量） | `research_task_service.py:73`, `201` |
| 副作用 | 对每个受影响会话调 `failSessionIfActive`（**条件**失败 + 释放 `active_run_id`） | `research_task_service.py:207-212` |
| 返回 | 被 orphan 的 `session_id` 列表（去重、保序），**不 commit**（事务归调用方） | `research_task_service.py:205-206`, `219` |

**为什么必须回收 `leased`**：崩在跑中的 run 会让会话的 `active_run_id` **永久占用**
⇒ 用户此后每次 `POST /turns` 都 409，而 `abort` 对 `running` 也 409 ⇒ **只能删掉整个会话**。

#### ⚠️ 坑 1：reaper **不看 `lease_until`**

`research_task_service.py:198-204` 的 `WHERE` **只有** `status == LEASED`。
它认定「**启动时一切 leased 都是上个进程的孤儿**」。
**这个前提只在单进程部署下成立**（模块 docstring `research_task_service.py:11-15` 明确登记）：
本应用是单后端进程，启动时上一进程的任何 run 都已死亡，与租约是否到期无关。
若只标「已过期」，则「崩溃后立刻重启」的窗口（租约未到期）**根本回收不到**，会话仍被永久锁死。

⇒ **多副本部署下，副本 A 启动会误杀副本 B 正在跑的任务**（台账标 orphaned +
B 的活动会话被 `failSessionIfActive` 打成 `failed`、`active_run_id` 被清）⇒ B 腰斩、报告作废。
**多副本启用前必须先做**「按 `lease_until < now` 或 `worker_id` 过滤」的改造。

#### ⚠️ 坑 2：`pending` 台账**不回收**（不自愈，但也不是死路）

`research_task_service.py:17-25` 的「覆盖面边界」：
`reapOrphanedTasks` **不**覆盖「入队 commit 成功、后台任务被 `claimTask` 认领之前」这一窗口崩溃后留下的 `pending` 台账。
典型场景：`answerCheckpoint` 里 commit 成功、`background.add_task` 之前进程死掉
⇒ 台账停在 `pending`、会话停在 `awaiting_user` 且仍持 `active_run_id`
⇒ 重启后 reaper 扫不到 ⇒ **不自愈**。

**不是永久死路**：`awaiting_user` 正是 `POST /abort` 的**唯一白名单**
⇒ 用户可以 abort（200）或重答该 checkpoint。
但 `pending` 残行会**永久累积**。

#### ⚠️ 坑 3：naive 修法会杀掉合法的暂停会话

`research_task_service.py:23-25`：
**启动时「`awaiting_user` + 持 `active_run_id`」是设计内的合法状态**
（跨重启的暂停会话就靠它续跑，checkpoint 已持久化）。
⇒ 不能「回收一切非终态且持权的会话」，否则**一次部署就会杀掉所有暂停中的会话**。
正确修法需要「年龄阈值 + 在途竞态」的取舍 ⇒ **需人类裁定**（已登记的后续项）。

#### ⚠️ 坑 4：reaper 用 `failSessionIfActive`（**条件**）而不是 `failSession`（无条件）

`research_session_service.py:473-503` 的 `failSessionIfActive`：
条件 UPDATE `WHERE id=:id AND status NOT IN 终态`。
区别是**已终态的会话一个字都不动** ⇒ 崩溃回收不会把已经 `done` 的会话翻成 `failed`、
连报告一起作废。`research_task_service.py:208-212` 的注释正是这句。
⚠️ 若改用无条件 `failSession`，**已完成会话的已发布报告会被作废**。

#### ⚠️ 坑 5：台账与 turn 必须**同事务**落地

`research.py:522-524`（`createTurn`）：「台账入队必须在 commit **之前**：
入队与 turn 同事务落地，后台任务才 claim 得到。」
⇒ 后台任务在 commit 之后才启动，能看到 `pending` 行。

### ★ 执行权互斥（会话级）

**核心字段**：`research_session.active_run_id`（FK → `research_run_state.id`，`ON DELETE SET NULL`）。

| 操作 | 机制 | 位置 |
|---|---|---|
| 认领 | **原子条件 UPDATE** `WHERE active_run_id IS NULL`；rowcount==1 才成功 | `research_session_service.py:372-421` |
| 释放 | **原子条件 UPDATE** `WHERE status IN 终态 AND active_run_id IS NOT NULL` | `research_session_service.py:426-465` |
| 幂等键查询 | `research_run_state.state_payload` 里的 `idempotencyKey` | `research_session_service.py:350-370` |

⚠️ **认领是条件 UPDATE 而不是「先查后写」**：先读后写是 TOCTOU ——
两条并发提交都读到 `NULL` ⇒ 双双放行 ⇒ 两条状态机各跑一份（`research_session_service.py:378-380`）。

⚠️ **释放的判据是「会话终态」而不是「`active_run_id == runId`」**：
`updateRunState` 在 resume 时会生成**新 UUID** ⇒ 认领时的 runId 与收尾时的 runStateId 未必相等
⇒ 按 id 相等判，版本化过的轮次**永远释放不掉** ⇒ 会话被永久锁死
（`research_session_service.py:428-433`）。
**会话终态是「可以接手」的唯一可靠判据**（`awaiting_user` 只是暂停）。

⚠️ **释放同样走条件 UPDATE，不看 ORM 对象上的值**：
认领用了 `synchronize_session=False` ⇒ ORM 对象上的 `active_run_id` 可能陈旧
⇒ 按对象值决定「要不要清」会说谎。实测表现是「库里有占用者、对象上是 None
⇒ 赋 None 不算脏 ⇒ 一条 UPDATE 都不发 ⇒ 数据库里的执行权永远留着，终态会话被锁死」
（`research_session_service.py:436-442`）。

⚠️ **幂等键必须排除 runId 自身**（`research_session_service.py:392-397`）：
调用方先把本轮 run state 落库（带 key）再来认领，同一事务里它就可见
⇒ 不排除会让**每一条带 key 的轮次都「命中自己」而跳过占用判定，互斥直接失效**。

⚠️ **既有条目漂移**：[[research_evidence_contract]] 写「`research_session.idempotency_key`（重复触发去重）」，
但**该列并不存在**（`research_models.py` 的 `research_session` 没有这列，
`alembic/versions/` 里也没有对应迁移）——
幂等键实际存放在 **`research_run_state.state_payload` 的 `idempotencyKey`**（`research_session_service.py:62`, `364`）。
读侧 `getRunStateByIdempotencyKey` 走的是 `state_payload.contains(...)`。

### ★ 轮次 / 版本 / 证据的关系

研究域**没有 chat 域的「执行号」**（`executionId` 是 P1-01/P1-03 的 chat / agent 编排概念）。
研究域的对应物是**「轮次（turn）」+「版本（run_state）」**两层：

```
research_session (会话)
  └─ research_turn (轮次，turn_index 递增；role=user/assistant)
       └─ research_run_state (★ 版本化：每次 updateRunState 造**新 UUID**)
            ├─ parent_run_id  ← 版本链
            ├─ turn_id        ← 跨版本保持不变
            └─ research_step_result (★ 挂 run_state_id，**不挂 turn_id**)
```

| 表 | 挂什么 | 为什么 |
|---|---|---|
| `research_run_state` | `session_id` + `turn_id` + `parent_run_id` | 续跑**新增一行**（新 UUID）而不是改旧行；`turn_id` 复制过去 ⇒ 同一 turn 名下有 N 个版本 |
| `research_step_result` | **`run_state_id`**（**不挂 `turn_id`**） | 跨版本读取要 `join research_run_state`（`research_models.py:267-273`） |

⚠️ **版本化是承重设计**：读侧若只按单个 `run_state_id` 读就**必然漏**早期版本的步结果。

⚠️ **`research_step_result.step_type` 的来源是步的 `description`，不是 `type`**：
步结果 dict **没有 `type` 键** ⇒ `plan.get("type", "sql")` **恒得 `"sql"`**；
真实语义信号是 `description`（`research_step_result.py:56-70`）。

### ★ 报告如何生成

**装配器**：`backend/app/services/report_planner.py` 的 `ReportPlanner`
（`Reporter` 端口的唯一实现；Task 5 的占位 `DefaultReporter` 已删）。
**归档**（`publishReport`）不在它里面，在调用方 `ResearchAgentService._stageReport`
⇒ `ReportPlanner.compose()` 只返回 `(payload, rendered_md)`（`report_planner.py:470-488`）。

**数据来源**（与设计 §4.7 的偏差，`report_planner.py:8-17`）：
设计写「读 step_results」，但步结果只活在 `ResearchAgentService` 的**内存 state** 里
（5 张 research 表无 step 表，本任务禁造新表）⇒ chart/table 块的数据值只取自**持久化输入**：

- `research_finding.supporting_data["rows"]`（verify 阶段落库的验证行数据）→ chart/table 块**逐字透传**；
- `research_checkpoint.options["arms"]`（ESL 三臂）→ knowledge 段与 methodology 段；
- `research_session.input_seed` → 报告问题与标题。

**⚠️ 「数字免疫」是结构性的，不是渲染期 diff**（`report_planner.py:18-23`）：
LLM 文本块只收到 `finding.claim_text` / `step.summary` 类的**摘要字符串**，
prompt 里**没有任何原始行**；原始数字只出现在 chart/table 块的 content 里
⇒ **LLM 即便改写文字，也改不到数字**。

**⚠️ LLM 客户端创建失败 ⇒ 文本块降级为结构化摘要，不中断报告**
（`report_planner.py:504-512`：`_createClient` 捕获所有异常返回 `None`）。

**⚠️ 计量不在 `ReportPlanner` 里**（`report_planner.py:24-27`）：
LLM 一律经调用方传入的 `llmClient` 调用 ⇒ 计量在 `ResearchAgentService` 的客户端边界
（`MeteredClient`）完成，**避免双计**。

**⚠️ 未知 mode 直接抛 `ValueError`**（`report_planner.py:481-483`）—— 不是降级。

**报告落库**：`research_report`（`research_models.py:191-208`）：
`version`（递增）+ `payload`（JSONB，camelCase）+ `rendered_md` + `status`（`published` / 其它）。
归档**不在** `ReportPlanner` 内 ⇒ 由 `_stageReport` 完成。

### ★ 对比页的数据来源

`ResearchComparePage.tsx`（25 行）只做一件事：**解析 `?ids=a,b`** 并把 `sessionIds` 下传给
纯展示的 `ResearchCompareView`。历史注释写明「此前路由元素是裸 `<ResearchCompareView />`，
没人读 query —— 本页补上这一层」。

`ResearchCompareView` 的数据来源（`frontend/src/components/research/ResearchCompareView.tsx`）：

- 对每个 sessionId **并行**调 `listReports` + `getReport`；
- 取 **`status=published` 且 `version` 最大**的那一版（`latestPublishedVersion`）；
- 四行对齐渲染：标题 / 执行摘要 / 关键发现（claim + confidence）/ 方法学；
- 某 session 无 published 报告 ⇒ 该列显示「未生成报告」占位，**不破坏对齐**。

⚠️ **对比的是「报告」，不是「原始数据」**：
`extractRows` 从 `payload.sections` 里按 `kind` 取 `executive_summary` / `methodology`，
从 `payload.findingsRef` 取 claim + confidence ⇒ **对比的是 LLM 装配后的结论，不是查询结果**。
⚠️ `findingsRef` 的元素结构是 `{claim, confidence}`；
不是这个形状的元素被 `findingFrom` **静默丢弃**（`ResearchCompareView.tsx` 的 `findingFrom` 返回 `null` ⇒ filter 掉）。

### ★ 「已验证」有两个含义（**最容易读错的一处**）

`report_planner.py:147-156` 的 `FindingView.verified`：

- 有 `verdict`（Task 5 之后落库的新数据）⇒ `verdict == "supported"`；
- **无 `verdict`（历史数据）⇒ 回落旧义「执行成功即已验证」（`error is None`）**。

即：**同一段代码里，`verified` 对新数据是「数据支持」、对历史数据是「没报错」**。
回落是刻意的（否则历史报告会集体翻脸），但读代码时若只看 docstring 会以为它只有一个含义。
证据契约层的完整讨论见 [[research_evidence_contract]]。

### SSE 事件与断线回放

- 事件**先落库、再广播**：写 `research_event_outbox`（`BIGSERIAL seq` **单调游标**），
  再 `bus.publish(..., seq)`；帧带 `id: <seq>`（`research.py:7-12`）。
- 游标选 `seq` 而非 `created_at`（同刻并列会漏/重）。
- 回放：`GET /research/stream?lastEventId=<seq>` **先订阅再回放**
  （否则「查完到订阅」之间新发的事件会漏，`research.py:737-741`）。
- ⚠️ **回放收尾的两个条件缺一不可**：回放的**最后一帧**是终态 **且** 会话**当前状态**是终态
  （`research.py:740-750`）。outbox 按**会话**累计、无 run 作用域 ⇒ 多轮会话里上一轮的 `done`
  就在回放中间 ⇒ 循环里撞到终态就 return 会导致**当前轮的事件一条都收不到**（UI 永远转圈）。
  ⇒ 循环里**不** return，回放完统一判一次。
- ⚠️ `frames` 为空时不能按「会话已终态」关连接：游标已最新（回放为空）是
  「对已结束的会话先连接、再 POST 新 turn」的正常前奏（`research.py:746-749`）。

---

## 架构与数据流

### 组件链路

```
前端
  ResearchListPage ──POST /sessions──▶ createSession
                                        ├─ _resolveDatasource（可见性 → 停用 → 404/403/409）
                                        ├─ _resolveModelId（全量清单查；停用也报 404）
                                        └─ createSession → commit → 201
  ResearchSessionPage
        │
        ├─ useResearchSession：串行 openSession → connectStream（等 onOpen）→ submitTurn
        │                        ★「先提交后建流」竞态由此消除
        ├─ POST /sessions/{id}/turns ──▶ 202（BackgroundTasks 状态机）
        ├─ GET  /stream?sessionId= ───▶ SSE（research.* 事件族）
        ├─ CheckpointCard / CheckpointDecisionModal ──POST /checkpoints/{cid}/answer──▶ resumeTurn
        └─ ResearchTimeline / ResearchProgress（store.events 派生）
  ResearchReportPage ──GET /report?version=N──▶ ReportRenderer（只读渲染 payload）
  ResearchComparePage ──?ids=a,b──▶ ResearchCompareView（并行拉 published 报告并排）
  ResearchHistoryPage ──GET /sessions──▶ 多选 / 删除 / 跳转对比

后端
  app/api/v1/research.py
    ├─ _requireResearchUser（stub 匿名 dbUserId=None ⇒ 401）
    ├─ assert_research_session_ownership（他人会话 ⇒ 404，不泄露存在性）
    ├─ assert_research_claim_invariant(expected="free")（会话级互斥 ⇒ 409）
    ├─ enqueueTask / claimTask / finishTask（台账）
    └─ _runTurnInBackground / _resumeTurnInBackground（BackgroundTasks 内联执行）
         │
         └─ app/services/research_agent_service.py
              ├─ runTurn / resumeTurn
              ├─ phases: esl → plan → execute → verify → report
              │    ├─ research_agent_phases.py（相位与检查点）
              │    ├─ research_step_result.py（步结果落库）
              │    └─ research_hypothesis_test.py（假设判定 → verdict）
              ├─ research_session_service.py（run_state 版本化 / 执行权 / 幂等键）
              ├─ research_event_outbox.py + research_event_bus.py（先落库再广播）
              └─ report_planner.py → report_renderer.py（payload + markdown）
```

### 事务模型（**决定了很多「为什么这里会脏」的现象**）

`research.py:26-35` 的说明：

- 请求内只写「立刻要返回的东西」（建会话 / user turn / 决策前的只读校验），由 `getDb` 的会话提交；
- **状态机不在请求事务里跑**；
- 状态机跑在 `BackgroundTasks` 里（Starlette 语义：响应先发出、任务随后执行；
  测试 ASGITransport 下随 ASGI 调用一并完成 ⇒ 确定性），并**自开会话**
  —— 请求会话在响应发出后即关闭，复用会撞 MissingGreenlet / 已关闭连接；
- 状态机自身在 execute / verify 相位边界 `commit`（这就是**暂停点与 finding 的持久化保证**）；
  后台包装只做收尾 commit / 兜底 rollback。

### 状态与台账的对齐（**两条终态路径必须同生共死**）

`_markTerminalFailure`（`research.py:1063-1092`）把
「会话落 failed」+「台账落 failed」挂进**同一次**提交
⇒ 不留「会话已终态、台账仍 leased ⇒ 被下轮 reaper 误当孤儿」的窗口。

同理 `_runTurnInBackground` 认领后**立即 commit**（`research.py:935-938`）：
「租赁先落地：后续 rollback 不得把它撤掉」—— 否则 run 抛异常时 rollback 会把租赁一并撤掉，
reaper 就**看不到「有任务在跑」**，死路照旧。

---

## 接口契约

### 鉴权（三层）

| 层 | 机制 | 位置 |
|---|---|---|
| router 级 | `dependencies=[Depends(getCurrentUser)]`（**read-only 也强制**） | `research.py:144` |
| 域级 | `_requireResearchUser`：stub 匿名（`dbUserId=None`）无 owner 语义 ⇒ **401** | `research.py:200-217` |
| 资源级 | `assert_research_session_ownership`：`created_by == user.dbUserId`，不匹配一律 **404**（不泄露存在性） | `app/services/session_claim.py` |

⚠️ **为什么 401 而不是 403**：stub 匿名下 `created_by=NULL` 的会话会**互相「认领」**
⇒ 必须拒绝匿名，而不是给一个空 owner。

⚠️ **404 而不是 403**：与 `wiki_import` 同款横向隔离语义 ⇒ 不泄露「这个会话存在」。

⚠️ **归属校验在 SSE 里用短会话**（`research.py:725-726`）：
流是长连接，不能把请求级 session 拖到流结束。

### 端点清单

| 端点 | 状态码 | 关键行为 / 错误 |
|---|---|---|
| `POST /research/sessions` | 201 | 无可用数据源 ⇒ `ValidationError`；显式数据源不存在 ⇒ 404 / 不可见 ⇒ 403 / 停用 ⇒ 409；模型停用 ⇒ 404 |
| `GET /research/sessions` | 200 | **只返回当前用户的**会话（`created_by == user.dbUserId`），按 `created_at desc, id desc` |
| `GET /research/sessions/{id}` | 200 / 404 | `{session, turns, pendingCheckpoint}` |
| `DELETE /research/sessions/{id}` | 204 / 404 | 硬删会话（DB CASCADE 清子表） |
| `POST /research/sessions/{id}/turns` | **202** | 幂等键命中 ⇒ 回放首次 turnId；`active_run_id` 非空 ⇒ **409** |
| `POST /research/sessions/{id}/abort` | 200 / **409** / 404 | `awaiting_user` ⇒ 200 `cancelled=true`；`running` ⇒ **409**（状态与执行权都不动、**不发帧**）；已终态 ⇒ 200 `cancelled=false`（**`done` 不得被翻成 `aborted` 丢结果**） |
| `POST /research/checkpoints/{cid}/answer` | 200 / 409 | `CheckpointConflictError` ⇒ 409 事件；`CheckpointStaleError` ⇒ 走 `_abortExpiredSession` 落终态 |
| `GET /research/sessions/{id}/report?version=N` | 200 / 404 | `version` 省略 ⇒ 当前 published |
| `GET /research/sessions/{id}/reports` | 200 | 版本列表 |
| `GET /research/stream` | SSE | `lastEventId` 省略 ⇒ **不**回放 |

### 关键错误语义

- ⚠️ **abort 对 `running` 返回 409 且不发帧**（`research.py:573-575`）：
  真在跑的会话被 abort 会被状态机的无条件终态写入**复活**，且清空占用后放进第二条状态机。
  **不发帧很关键**：终态帧会关掉一条**活着的**流。
- ⚠️ **`abort` 的三种结局判定在服务层 SQL 里**，不只在端点的 `if` 里（双保险，`research.py:554-560`）。
- ⚠️ **409 文案只广告真有前端入口的动作**（不广告没有入口的 abort）
  ——见 [[research_evidence_contract]] 的「执行权互斥与幂等」节。
- ⚠️ **`_markTerminalFailure` 里移除过的死分支**：旧写法
  `if code not in TERMINAL_ERROR_CODES: return` 因 code 恰是终态字面量而**恒假**
  ——与 docstring「不硬编码字面量」一起说谎（`research.py:1072-1075`）。
- ⚠️ **`_abortExpiredSession` 的善后未生效必须留信号**（`research.py:1044-1057`）：
  `abortSessionIfActive` 的白名单只有 `awaiting_user` ⇒ 若会话竟是别的状态，
  取消会变成**静默 no-op**（只留一句 info 日志）而执行权继续占着 ⇒ 一律 WARNING。

### 数据源与模型解析

- **数据源**：显式 `datasourceId` ⇒ `get` + `guardDatasourceVisible`（403）+ `ensureDatasourceActive`（409）；
  缺省 ⇒ **默认数据源**（`list(activeOnly=True)` 首元素，排序 `is_default.desc(), id`，
  **按当前用户角色过滤** ⇒ 默认源对用户不可见时自动落到下一个可见源）；
  空列表 ⇒ `ValidationError`。
  ⚠️ **绝不静默回落到应用元数据库会话**（`research.py:371-379`）：
  研究侧的执行业务 SQL 必须有业务库连接，**这正是本特性此前的根因**。
- **模型**：显式 `modelId` ⇒ 查**全量**清单（`activeOnly=False`）⇒ 「配置存在但已停用」报 404，
  而不是被池过滤掉后误判为「不存在」（`research.py:395-409`）；缺省 ⇒ `None`（自动路由）。

### SSE 契约

- 事件族 `research.*`；帧格式 `event:` / `data:` / `id:`（`seq`）。
- JSON 生产者是**唯一**的 `app/services/research_json_encoder.py`：
  `Decimal → str`（前端把每个 Decimal 当字符串）、`date/datetime → ISO`、`UUID → str`。
  ⚠️ 白名单外类型（`bytes`/`timedelta`/`time` …）**显式抛 `TypeError`**（不是「避免 TypeError」）。
- 断线重连：带 `?lastEventId=<seq>` ⇒ 回放该 seq **之后**的事件。
- 鉴权：他人会话 404。

### 前端契约

- 路由（`frontend/src/App.tsx:220-224`）：`/research`、`/research/history`、`/research/compare`、
  `/research/:id`、`/research/:id/report`。
- 状态集中在一个 store（`frontend/src/stores/researchStore.ts`）：
  `sessions` / `turns` / `events` / `pendingCheckpoint` / `currentSession` / `streaming` /
  `report` / `reports` / `resolutionInFlight` / `error` / `conflictError` / `degradedNotice`。
- ⚠️ **流编排已抽到 `useResearchSession`**（`frontend/src/hooks/useResearchSession.ts`）：
  串行 `openSession → connectStream`（等 `onOpen`）→ `submitTurn`
  ⇒ 消除「先提交后建流」竞态与 unhandled rejection。
- ⚠️ **历史页与列表页共用同一份 store 缓存**（`ResearchHistoryPage.tsx:1-12`）：
  历史页 mount 时 `loadSessions()` 一次，后续打开即吃缓存 ⇒ **不重复打接口**。
  ⇒ 这也意味着：**在列表页新建的会话，历史页要等缓存刷新才能看到**。

---

## 规则与约束

### 硬约束

1. **研究会话与 chat 域完全隔离**：不触碰 `chat_session` / `session_message` /
   `analysis_hypothesis` / `evidence`（`research_models.py:1-9`）。
   `created_by` **不加 FK**（跨域不耦合）。
2. **会话级互斥**：同一会话同时只能有一轮在跑 ⇒ 认领是原子条件 UPDATE。
3. **释放判据 = 会话终态**，不是 run-id 相等。
4. **状态机不在请求事务里跑**，跑在 `BackgroundTasks` 里并**自开会话**。
5. **台账与 turn 同事务落地**；认领后**立即 commit**。
6. **事件先落库再广播**（outbox → bus），游标是单调 `seq`。
7. **归属不符一律 404**（不泄露存在性）。
8. **数字免疫是结构性的**：LLM 看不到原始行。
9. **计量只在客户端边界做一次**（`MeteredClient`），不在 `ReportPlanner` 里。

### 开关与阈值

| 项 | 值 / 位置 | 说明 |
|---|---|---|
| `DEFAULT_LEASE_SECONDS` | 1800（30 min） | `research_task_service.py:69`；env `RESEARCH_TASK_LEASE_SECONDS` 可覆盖（**仅记录**，reaper 不看它） |
| `MAX_FINDING_ROWS` | 见 `research_agent_ports` | finding 行数据截断上限（bound JSONB 体积） |
| `DEFAULT_MAX_SAMPLE_ROWS` | 见 `research_step_result` | 证据摘要里带**真实业务行**的样例行数 |
| `_ORIGINAL_QUESTION_LEN` | 2000（`research_models.py:45`） | 刻意截断（不抛错），**不要**改成 `Text`（会失去索引 + 增加 IO） |
| `RESEARCH_TASK_LEASE_SECONDS` | env | 非法值只告警并回落默认（**不抛**，认领不应因此失败） |

### 已知缺口（登记在代码里）

| 项 | 内容 | 位置 |
|---|---|---|
| 多副本 reaper 误杀 | reaper 不按 `lease_until` gate ⇒ 多副本下 A 启动会误杀 B 的任务 | `research_task_service.py:11-15` |
| `pending` 不自愈 | commit → `add_task` 窗口崩溃留下的 `pending` 台账不被回收；`pending` 残行永久累积 | `research_task_service.py:17-25` |
| naive 修法需人类裁定 | 「回收一切非终态且持权的会话」会杀掉合法的暂停会话 | `research_task_service.py:23-25` |
| 报告只读持久化输入 | 步结果只在内存 state 里 ⇒ chart/table 数据只能取 `research_finding.supporting_data["rows"]` | `report_planner.py:8-17` |
| `sourceTable` 读侧派生 | R3 从未写入 `supporting_data["sourceTable"]` ⇒ 缺失时从支撑 SQL 的 FROM 子句派生 | `report_planner.py:188-191` |
| `verified` 双义 | 有无 `verdict` 键 ⇒ 「数据支持」vs「没报错」 | `report_planner.py:147-156` |
| `ErrorSpec.sessionStatus` 错配 | abort 复用 `ERROR_TURN_FAILED`，但该码声明的 sessionStatus 是 `failed` 而实际落 `aborted`；**当前无人消费**该字段（`_isTerminal` 只问「是不是终态码」）⇒ 等前端接线时一并校正 | `research.py:579-590` |
| 既有条目漂移 | [[research_evidence_contract]] 提到的 `research_session.idempotency_key` **列不存在**；幂等键在 `research_run_state.state_payload` | `research_session_service.py:62`, `364` |

---

## 相关条目

- [[research_evidence_contract]] — 证据契约（环节一）：版本化 run_state / 执行权互斥 / 幂等键 /
  「已验证」的数据支持度判定。**本页的 `verified` 双义与幂等键列漂移都指向它。**
- [[research_platform_capabilities]] — 平台能力（环节二）：事件回放 / 崩溃自愈 / mode 差异化 /
  成本闸门。**孤儿任务 reaper 属于这一层**，本页讲它何时触发与回收语义。
- [[wiki-chat-retrieval-eval]] — 兄弟新条目：知识 Facade 四路编排与 A5 检索评估；
  研究域的 ESL 三臂检索与知识源同源。
- [[nl2sql-engine]] — 研究执行相位的 SQL 生成与 SQL Guard 口径。
- [[chat_multi_step_persistence]] — chat 域的多步落库 / 续跑；与研究域的「轮次 + 版本」模型**刻意不同**，
  对比阅读能看清两套执行权语义的差别。
- [[model-router]] — 研究会话的模型选择（`modelId`）与自动路由。
- [[chart-rendering]] — 报告里 chart 块的生成（`chart_integration.buildReportChart`）。
- [[data-model]] — 研究域 8 张表的完整字段。
- [变更 SSOT：feat-research-entry](../changes/feat-research-entry/summary.md) — 研究入口本体：
  5 张新表、3 个 mode、5 个新增组件。
- [变更 SSOT：feat-research-evidence-contract](../changes/feat-research-evidence-contract/summary.md) —
  环节一（Task 1–9）：版本化、执行权互斥、幂等。
- [变更 SSOT：feat-research-platform](../changes/feat-research-platform/summary.md) —
  环节二（Task 10–16）：持久台账 + 启动 reaper + 事件回放 + mode 策略。
- [变更 SSOT：fix-research-carryover](../changes/fix-research-carryover/summary.md) —
  r3 收尾债：`replanCount` 单一事实源、计量记配置名而非模型自报名、恢复决策单一化。
