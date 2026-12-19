# C03 · V1.4 设计：研究任务租约与实例恢复

2026-12-19　｜　FIX-06 · V24　｜　基线 `85d10606`（D09 合入后）　｜　分支 `feat/v14-c03`

## 0. 一句话

把「启动即全孤儿」的**单进程**回收，改成「**持有者 + 租约 + 原子条件更新**」的
**多副本安全**回收，并补齐**续租**与**失主拒写**（不是只加过期过滤）。

---

## 1. 现状核查（C03.01 的事实基础）

### 1.1 真实运行拓扑与副本数（**读配置，不猜**）

| 组件 | 依据（文件:行） | 结论 |
|---|---|---|
| 后端 API | `docker/docker-compose.yml:157-191` | 服务名 `backend`，**`container_name: qa-backend` 固定名** ⇒ compose **无法** `--scale` 到 2（同名冲突） |
| 后端进程数 | `docker/Dockerfile.backend:71` | `CMD ["sh","-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]` ⇒ **无 `--workers`** ⇒ **单进程** |
| 生产 overlay | `docker/docker-compose.centos.yml:71-73` | 只改 volumes，**不加副本** ⇒ 生产同为 **1 副本** |
| 反向代理 | `docker/nginx.conf:41-42` | `set $backendUpstream backend:8000;` ⇒ **单一上游**，无多副本负载均衡 |
| 文档 Worker | `docker/docker-compose.yml:249-254` | `command: ["python","-m","app.workers.document_worker"]` ⇒ **不经 FastAPI lifespan** ⇒ 不跑研究回收、不认领研究台账 |
| 编排 Worker | `docker/docker-compose.yml:211-229` | `python -m app.workers.agent_orchestration_worker` ⇒ 跑的是**另一张台账**（`agent_orchestration_run`，自带 `lease_owner` + `renewLease` 协议） |
| 解析引擎 | `docker/Dockerfile.parse-engine:142` | `--workers 1`，独立 app（`main:app` in parse-engine 镜像），与研究流程无关 |

⇒ **当前真实副本数 = 1**（后端 1 容器 / 1 进程）。

### 1.2 但「多副本」是**已确认的目标态**（⇒ 走 C03.03 的「按已确认多实例要求」分支）

| 依据 | 原文 |
|---|---|
| `docs/deployment/06-distributed.md:211` | `backend: deploy: replicas: 3`（「后端多副本 … 后端是**无状态**的」） |
| `docs/1211/1214/QA_Development_Plan_V1.4.md:75`（V24） | 「核对实际部署进程数。现有启动回收依赖单进程假设。**多副本启用前**改为按持有者、租约有效期和原子条件回收。」 |
| `Harness/changes/feat-research-platform/summary.md:174` | 既有登记项：「**multi-worker / 多副本**下副本 A 启动会**误杀副本 B 正在跑**的任务 … 当前单进程部署不可达 … 仅多副本下升级为 HIGH」 |
| 第四批 P1-06 | Agent Runtime 需要跨进程租约（与 `agent_orchestration_run` 同款协议） |

⇒ **本次交付 = 多副本启用前的必要前置**，不是「防御性加固」。

### 1.3 任务寿命与续租来源（**修复前的实测事实**）

| 环节 | 修复前 | 证据 |
|---|---|---|
| claim | `claimTask` 落 `worker_id` + `lease_until=now+1800s` | `research_task_service.py`（基线） |
| **续租** | **不存在** —— 全仓无任何 `renew` 命中 `research_task` | `git grep -nE 'renew.*research_task|research_task.*renew'` ⇒ 0 命中 |
| 租约是否被消费 | **否** —— 回收只按 `status='leased'`，`lease_until` **只记录** | 基线 `reapOrphanedTasks` 的 WHERE 只有 `status='leased'` |
| 完结 | `finishTask` 条件 UPDATE `WHERE id AND status='leased'`（**无持有者守卫**） | 基线 `finishTask` |
| 启动回收 | `main.py` lifespan 内 `await reapOrphanedTasks(...)` ⇒ **标全部 leased** | 基线 `main.py:340-357` |
| pending 窗口 | 「入队 commit 成功 → `background.add_task` 认领之前」崩溃 ⇒ 台账停 `pending`、会话停 `awaiting_user` 且**仍持 `active_run_id`** ⇒ 重启后**扫不到、不自愈** | 基线模块 docstring「覆盖面边界」 |

⇒ **长任务没有续租** ⇒ 任何「按租约过期回收」的方案都会在长任务上误杀 ⇒ 必须同时补续租。

---

## 2. 实例与租约时序（C03.01 交付）

```
  实例 A（持有者 instance-a）                 实例 B（instance-b）
  ────────────────────────────               ────────────────────────────
  t0  claimTask(task=T, worker=instance-a)
      status=leased, lease_until=t0+300
      attempt=1
                                           t0+Δ  启动：reapOrphanedTasks(now=t0+Δ)
                                                  判据：leased AND lease_until<=now
                                                  ⇒ t0+Δ < t0+300 ⇒ **不命中**
                                                  ⇒ A 的任务 **一个字节都不动**
  t0+100 续租心跳（lease/3）
      renewTaskLease(T, worker=instance-a)
      WHERE id AND leased AND worker_id=a AND lease_until>now
      ⇒ lease_until = t0+400
  …
  t0+400 finishTask(T, done, worker=instance-a)
      WHERE id AND leased AND worker_id=a ⇒ rowcount=1 ⇒ done
```

**崩溃路径**：

```
  t0    claim（lease_until = t0+300）
  t0+σ  进程崩溃（无 finishTask）        ⇒ 台账停 leased / 会话停 running+active_run_id
  t0+300 租约到期                        ⇒ 此刻**谁**都能回收它
  t0+300~t0+360 周期回收 tick
         reapOrphanedTasks(now) ⇒ 命中（leased AND lease_until<=now）
         ⇒ 台账 orphaned + 按**执行号**释放执行权（会话 failed、active_run_id=NULL）
         ⇒ 用户再次 POST /turns ⇒ 202（不再是永久 409）
```

**双实例竞争**（C03-C02）：

```
  A、B 同时 reap(now)：
    两条独立事务 ⇒ 同一行 UPDATE 竞争行锁
    ⇒ 一个 rowcount=1（台账 orphaned），另一个 rowcount=0（无写入）
    ⇒ 「只回收一次」由**单条条件 UPDATE** 保证，不需要额外锁
```

---

## 3. 修法（C03.03）

### 3.1 三件套 + 两件补齐

| 语义 | 实现 | 位置 |
|---|---|---|
| **持有者** | `research_task.worker_id` = `{host}:{pid}:{bootNonce}`（进程内恒定、跨进程唯一；pid 会被复用 ⇒ 必须带启动随机后缀） | `research_task_service.py:129 currentWorkerId()`；`research.py:155` |
| **租约** | `research_task.lease_until`（认领落、续租推）；`lease_until IS NULL` 视为过期（否则历史行永不可回收 ⇒ 会话永久锁死） | `claimTask` / `renewTaskLease` |
| **条件更新** | 回收 = **单条** `UPDATE … WHERE status='leased' AND (lease_until IS NULL OR lease_until<=now) RETURNING …` | `reapOrphanedTasks`（`research_task_service.py:339`） |
| **续租**（补齐） | `renewTaskLease`：条件 UPDATE `WHERE id AND leased AND worker_id=:持有者 AND lease_until>now`；由**心跳**周期调用（周期 = 租约/3，容忍连续 2 次失败） | `research_task_service.py:256` + `research_task_lease.py:69 researchTaskLeaseHeartbeat` |
| **失主拒写**（补齐） | `finishTask` 追加 `worker_id` 守卫 ⇒ 租约被回收/易主后原持有者的收尾写 `rowcount=0` | `research_task_service.py:299` |

### 3.2 为什么**不是**「只加过期过滤」（任务书明令禁止的假修复）

「只加过期过滤」= 回收加 `lease_until<=now`，但**没有续租**。后果：

1. 任何跑得比租约久的任务**必然**过期 ⇒ 被回收 ⇒ **活着的任务被误杀**
   （租约 300s，研究一轮含多轮 LLM/工具调用，300s 不保险）；
2. 被误杀后原持有者仍会把结果写下去 ⇒ **重复副作用**；
3. 用户看到会话突然 `failed`，但后台其实刚跑完 ⇒ 假故障。

⇒ 本次**同时**补：续租心跳（`researchTaskLeaseHeartbeat`，真实 asyncio 循环，独立 DB 会话）
+ 失主拒写（持有者守卫）+ 执行号收口（下面 3.3）。

**证据**：`test_renewed_lease_survives_reaper`（续租后原租约已过期，回收**不命中**）
与 `test_heartbeat_renews_lease_while_task_runs`（心跳真的把 `lease_until` 推前）。

### 3.3 执行号收口：同会话不同执行号互不释放（C03.04）

**缺陷**：回收释放执行权走 `failSessionIfActive`（只看「会话非终态」）⇒ 回收**第 1 轮**的
过期台账时，会把同会话**正在跑的第 2 轮**一起打成 `failed` 并清掉 `active_run_id`
（用户此后每次提交都 409）。

**真实路径**：某轮把会话落成终态、但进程在 `finishTask` 之前崩了 ⇒ 台账停 `leased`；
用户随后提交新一轮（第 2 轮，会话 running + 持第 2 轮执行权）；周期回收扫到那条
**过期**的第 1 轮台账 ⇒ 旧口径把第 2 轮一起废掉。

**修法**：新增 `failSessionIfActiveForTurn`（`research_session_service.py:505`）——
把**执行号**下沉到 SQL：

```sql
UPDATE research_session SET status='failed', active_run_id=NULL
WHERE id=:sid AND status NOT IN 终态
  AND active_run_id IN (SELECT id FROM research_run_state WHERE turn_id=:turn)
```

`research_run_state.turn_id` 覆盖版本化后的新 run state（`updateRunState` 换 UUID 但保留
`turn_id`）⇒ 认领时的 run 与收尾时的 runState 都匹配同一轮。
`turn_id` 为空（无法判定归属）⇒ **只修正台账、不动会话**（宁可留锁也不误杀）。

### 3.4 pending 中断：独立处置记录（C03.04）

「入队 commit 成功 → 认领之前崩溃」的 `pending` 台账**不走** leased 回收（会话停在
`awaiting_user` 且仍持执行权是**合法**的跨重启暂停态 ⇒ naive 回收会误杀用户正在等的会话）。

新终态 `interrupted`（`markInterruptedPendingTasks`）：

- **独立处置记录**（区别于 `orphaned` 的终态与原因文案）；
- **不动会话**；
- **不自动重派**（`interrupted` 台账不可再被 `claimTask` 认领 ⇒ 重派须用户重新答检查点 = 显式批准）；
- 判据：`status='pending' AND created_at <= now - 宽限期`（默认 300s，env 可覆盖）
  ⇒ 宽限期**远大于**「入队 → 认领」的实测延迟（毫秒级）⇒ 活实例里刚入队的 pending 不会被误判。

### 3.5 锁序（AB-BA）分析与处置

| 路径 | 锁序 |
|---|---|
| 回收器 `reapOrphanedTasks` | `research_task` → `research_session` |
| 执行体失败路径 `_markTerminalFailure` | **已改为** `research_task` → `research_session`（同事务内最终状态与顺序无关） |
| 执行体成功路径 `_runTurnInBackground` | `research_session`（`runTurn` 末尾的 `releaseActiveRun`）→ `research_task`（`finishTask`） |

⇒ 残余 AB-BA 只存在于**成功路径**，且其可达性极窄：

1. 回收器只会回收**租约已过期**的台账 ⇒ 活着的执行体（心跳在续租）的台账**不会**被回收；
2. 回收器持有的是**别的**台账行锁，而执行体要的是**自己那行** ⇒ 不构成环；
3. 唯一成环的情形：**心跳失效**（事件循环被饿死 / DB 不可用）导致自己的租约过期，
   同时回收器恰好回收了它、同时执行体正在收尾 ⇒ 这是「租约已失」的**降级路径**，
   本来就要放弃该轮结果。

⇒ **后果有界且自愈**：PG 死锁检测会 abort 一边；被 abort 的若是执行体 ⇒ 事务整体回滚
（无部分写入）⇒ 下一轮回收（60s 后）会把该会话落 failed 并释放执行权 ⇒ 用户最坏
多等一个回收周期。**未采用**「拆成两段事务」的替代方案：那样段二失败会留下
「台账已 orphaned、会话仍持执行权」的**永久**不一致（比死锁更糟）。

### 3.6 启动回收 + 周期回收（缺一不可）

| 场景 | 机制 |
|---|---|
| 进程重启 | 启动期回收（租约已过期的）⇒ **立即**释放已死实例的会话 |
| 进程崩溃但**不重启** | **周期回收**（`researchTaskReaperLoop`，默认 60s）⇒ 租约到期后自动释放 |
| 多副本 | 两个都安全：只回收**自己看不见的活**（租约过期）的行 |

⇒ 崩溃恢复上界 = 租约（300s）+ 回收周期（60s）≈ **6 分钟**（修复前：永久 409 / 需人工 abort）。
⚠️ 这是**有界**而非**立即**：立即恢复只有单进程语义才成立（那正是缺陷本身）。

---

## 4. 参数与环境变量

| env | 默认 | 含义 |
|---|---|---|
| `RESEARCH_TASK_LEASE_SECONDS` | 300 | 租约时长（认领落、续租推） |
| `RESEARCH_TASK_REAP_INTERVAL_SECONDS` | 60 | 周期回收间隔 |
| `RESEARCH_TASK_PENDING_GRACE_SECONDS` | 300 | pending 中断宽限期 |

续租周期 = 租约 / 3（`LEASE_RENEW_DIVISOR`）⇒ 容忍连续 2 次续租失败。

---

## 5. 数据与兼容

- **零迁移**：复用 `research_task` 既有三列（`worker_id` / `lease_until` / `attempt`）
  ⇒ **无新列、无 schema 变更** ⇒ 不需要 0219+ 迁移号（迁移号留给真正需要的包）。
- 兼容：旧数据（`lease_until IS NULL` 的 leased 行）**视为过期** ⇒ 会被回收 ⇒ 不会永久锁死。
- 不新增进程 / 不改 compose / 不改 SSE 总线（进程内总线**仍是**多副本的已知阻塞项，见 §6）。

---

## 6. 已知限制与后续阻塞（**不属本包**）

| 限制 | 说明 | 责任方 |
|---|---|---|
| SSE 事件总线是**进程内**的 | `research_event_bus.py:1,10`「多进程部署下每进程各自广播」⇒ 多副本下跨副本的实时进度流会分裂（outbox 表可回放，但非实时） | P1-06 / 第四批 |
| 后台执行仍是 `BackgroundTasks` 内联 | 请求进程内执行 ⇒ 副本挂掉 ⇒ 该副本的任务靠**租约过期**回收（本次已覆盖） | P1-06 |
| 回收不释放**pending** 台账占用的会话 | 刻意：会话停在 `awaiting_user` 持执行权是合法暂停态 | 已登记（`Harness/changes/feat-research-platform/summary.md:174` 同源） |
| 未批准不自动重派 | `orphaned` / `interrupted` 台账**不**自动重跑（任务书明令） | 已落地 |
| **多副本必须共享同一时钟** | 租约时间戳取**应用时钟**（仓内既有租约协议同款）⇒ 时钟超前的副本会提前回收别人的活跃任务 ⇒ 偏差须 < 租约/3（100s） | 运维（NTP）+ P1-06（若要免疫，须把租约下沉到 DB 时钟） |

---

## 7. 与 D09 的边界

- D09 独占 `main.py` 的**启动校验与路由注册**段；本次只改**研究任务回收/续租**段
  （`main.py:340-400` 启动回收 + 守护启动、`main.py:546-553` 关停取消）。
- D09 的防回退 AST 守卫（`app/tests/unit/test_v14_d09_route_dedup.py` /
  `test_v14_d09_startup_validation.py`）**未受影响** ⇒ 本轮实跑 77 passed。
- `app/api/v1/router.py` 是**未挂载死代码** ⇒ **未挂载**（挂了会重复注册 + 丢限流）。
