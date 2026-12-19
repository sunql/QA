# 运行时契约 · 研究任务租约（持有者与续租语义）

**交付对象**：第四批 **P1-06 Agent Runtime**（主责：D07 汇总 / P1-06 消费）
**来源**：V1.4 · C03（FIX-06 · V24）　**版本**：v14-c03-lease-contract-v1
**基线**：`85d10606` → 实现见 `backend/app/services/research_task_service.py`、
`backend/app/services/research_task_lease.py`

> 本契约描述的是**研究任务台账**（`research_task`）的租约语义。
> P1-06 若把 Agent Runtime 的 run 也迁到同一套租约协议，**字段语义可直接对齐**
> （与 `agent_orchestration_run` 的 `lease_owner` / `lease_until` / `renewLease` 同款）。

---

## 1. 字段

| 字段 | 表 | 语义 | 写入方 | 读方 |
|---|---|---|---|---|
| `worker_id` | `research_task` | **持有者身份** = `{host}:{pid}:{bootNonce}` | `claimTask` 落；回收时**不**清空（留痕：谁认领过） | 续租守卫、收尾守卫、运维排查 |
| `lease_until` | `research_task` | **租约到期**时刻（UTC，tz-aware） | `claimTask` 落 = `now + 租约`；`renewTaskLease` 推 = `now + 租约` | 回收判据（`<= now` 即过期） |
| `attempt` | `research_task` | **认领次数**（每次 `claimTask` +1） | `claimTask` | 重试预算（当前上限 1，**不自动重派**） |
| `status` | `research_task` | 任务状态（见 §2） | 见 §2 | 全部判据 |
| `turn_id` | `research_task` | **执行号**（= `research_turn.id`；resume 类任务取 `checkpoint.turn_id`） | `enqueueTask` | 释放执行权时的**执行号收口** |

> ⚠️ `lease_until IS NULL` 一律**视为已过期**（历史遗留行 / 认领未落租约）⇒ 会被回收。
> 这是刻意的：否则那类台账永不可回收 ⇒ 会话被永久锁死。

---

## 2. 状态机

```
                    enqueueTask
                         │
                         ▼
                  ┌─────────────┐
                  │   pending   │  ← 台账已落库，**尚未被认领**
                  └──────┬──────┘
                         │ claimTask（条件 UPDATE: status='pending'）
                         │   落 worker_id / lease_until / attempt+1
                         ▼
                  ┌─────────────┐
        ┌────────►│   leased    │  ← **持有者持租约**
        │         └──────┬──────┘
        │                │
        │  renewTaskLease（每 租约/3 一次；条件：leased AND worker_id=我 AND lease_until>now）
        │                │
        │                ├─ finishTask(done|failed) ──► done / failed   【终态，执行体写】
        │                │
        │                └─ 租约过期 + 回收器命中 ──► orphaned         【终态，回收器写】
        │                     （原子条件 UPDATE ⇒ 只回收一次）
        │
        │  markInterruptedPendingTasks（created_at <= now - 宽限期）
        └──────────────► interrupted                                 【终态，回收器写】
                          （独立处置：不动会话、不自动重派）
```

**终态**：`done` / `failed` / `orphaned` / `interrupted`。

| 终态 | 谁能写 | 含义 |
|---|---|---|
| `done` | 执行体 | 单元工作完成（含 `awaiting_user` 暂停） |
| `failed` | 执行体 | 单元失败 |
| `orphaned` | **仅**回收器 | 租约过期（原持有者失联）⇒ 任务被回收 |
| `interrupted` | **仅**回收器 | pending 中断（入队后、认领前进程没了）⇒ **不动会话、不自动重派** |

---

## 3. 续租周期

| 项 | 值 | env 覆盖 |
|---|---|---|
| 租约时长 | **300s** | `RESEARCH_TASK_LEASE_SECONDS` |
| 续租周期 | **租约 / 3 = 100s** | 代码常量 `LEASE_RENEW_DIVISOR` |
| 回收周期 | **60s** | `RESEARCH_TASK_REAP_INTERVAL_SECONDS` |
| pending 宽限期 | **300s** | `RESEARCH_TASK_PENDING_GRACE_SECONDS` |

- 续租周期取 1/3 ⇒ 容忍**连续 2 次**续租失败（DB 抖动 / 短暂锁等待）。
- 续租**必须**用**独立 DB 会话**（执行体持有的会话可能开着事务/行锁）。
- 单次续租异常（DB 抖动）**不**判定失主 ⇒ 下一轮继续；只有**续租被条件 UPDATE 拒绝**
  才判定失主（租约已过期 / 已易主 / 已收尾）。

**恢复上界**：进程崩溃 ⇒ 用户从「永久 409」变成「≤ 租约 + 回收周期 ≈ 6 分钟」。

---

## 4. 失主判定（三条判据，缺一不可）

| 判据 | 实现 | 后果 |
|---|---|---|
| **持租约者** | `worker_id` 全等（`{host}:{pid}:{bootNonce}`） | 续租/收尾写都带它 |
| **租约仍有效** | `lease_until > now` | 过期后**不得**复活续租 |
| **仍在执行中** | `status = 'leased'` | 收尾后不可再改 |

⇒ **失主** = 三者任一不满足。失主的写：
- `renewTaskLease` ⇒ `rowcount=0`（返回 False）；
- `finishTask` ⇒ `rowcount=0`（返回 False）⇒ **不得覆盖新结果**。

⚠️ `bootNonce` 的必要性：pid 会被复用 ⇒ 只用 `{host}:{pid}` 不能唯一标识「这一任进程」
⇒ 上一任进程的迟到写可能被当成本任进程自己的写（失主拒写失效）。

---

## 5. 条件更新清单（P1-06 复用时照抄）

| 操作 | WHERE | 语义 |
|---|---|---|
| 认领 | `id=:id AND status='pending'` | 只认领一次 |
| 续租 | `id=:id AND status='leased' AND worker_id=:me AND lease_until IS NOT NULL AND lease_until > :now` | 持有者 + 未过期 |
| 收尾 | `id=:id AND status='leased'` **AND `worker_id=:me`** | 失主拒写 |
| 回收 | `status='leased' AND (lease_until IS NULL OR lease_until <= :now)` | 单条条件 UPDATE ⇒ 并发只回收一次 |
| pending 处置 | `status='pending' AND created_at <= :now - 宽限期` | 不误伤活实例刚入队的台账 |
| 释放执行权 | `id=:sid AND status NOT IN 终态 AND active_run_id IN (SELECT id FROM research_run_state WHERE turn_id=:turn)` | **执行号收口** ⇒ 同会话不同执行号互不释放 |

---

## 6. P1-06 需要知道的三个坑

1. **「回收」与「释放执行权」必须按执行号收口**：只按「会话非终态」释放会把同会话
   **正在跑的其它轮次**一起废掉（缺陷已复现，见 `reproduction/`）。
2. **续租是必需件，不是可选件**：没有续租的租约回收 = 长任务必被误杀 + 重复副作用。
3. **进程内事件总线是多副本的阻塞项**：`research_event_bus` 是 per-process 广播
   ⇒ 多副本下实时进度流会分裂（outbox 表只能回放）。本契约解决的是**台账与执行权**，
   不解决事件路由。

## 6.1 第四个坑：**多副本必须共享同一时钟**（运维前置条件）

本契约的租约时间戳取**应用时钟**（`datetime.now(UTC)`，与 `agent_orchestration_store`、
`document_processing_job` 同款仓内范式），**不是 DB 时钟**。

⇒ 若某副本的时钟**超前**其它副本 Δ 秒，它会在真实到期前 Δ 秒回收别人的**活跃**任务
⇒ 多副本必须共享同一 NTP 时钟，**时钟偏差须 < 租约/3（默认 100s）**。

- 落后方向是安全的（只是回收晚一点）；
- 偏差 ≥ 租约（300s） ⇒ 该副本会持续误杀其它副本的活跃任务 ⇒ **必须**先修时钟；
- 若 P1-06 需要**免疫时钟偏差**，唯一正解是把租约计算下沉到 DB 时钟
  （`lease_until = now() + interval` / 判据 `lease_until <= now()`）——
  本包**未做**（仓内既有租约协议均为应用时钟；统一改口径属跨包动作）。

---

## 7. 交接清单（给 P1-06）

| 项 | 状态 |
|---|---|
| 字段语义（持有者 / 租约 / 执行号） | ✅ 已交付（本文件） |
| 状态机与终态 | ✅ 已交付（§2） |
| 续租周期与参数 | ✅ 已交付（§3），env 可覆盖 |
| 失主判定 | ✅ 已交付（§4） |
| 条件更新清单（可直接复用） | ✅ 已交付（§5） |
| 迁移 / schema | **零迁移**（复用既有三列） |
| 实现位置 | `backend/app/services/research_task_service.py`、`backend/app/services/research_task_lease.py` |
| 判据用例 | `backend/app/tests/integration/research/test_v14_c03_research_task_lease.py`（11 条）、`backend/app/tests/unit/test_v14_c03_lease_contract.py`（15 条） |
| 事件路由（多副本 SSE） | ❌ **未解决**（属 P1-06 自身范围） |
