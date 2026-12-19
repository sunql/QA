# C03 · V1.4 摘要（研究任务租约与实例恢复）

2026-12-19　｜　FIX-06 · V24　｜　基线 `85d10606`　｜　分支 `feat/v14-c03`　｜　**未 push、未开 PR**

## 1. 一句话

把「启动即全孤儿」的**单进程**回收改成「**持有者 + 租约 + 原子条件更新**」的**多副本安全**回收，
并补齐**续租**与**失主拒写**；缺陷已用**同一份用例**在基线上复现（RED）并在修复后转绿（GREEN）。

## 2. 复用 / 改动

### 2.1 复用（未改）

| 复用物 | 位置 | 用途 |
|---|---|---|
| `research_task` 台账三列（`worker_id` / `lease_until` / `attempt`） | `backend/app/domain/research_models.py:301` | **零迁移**：持有者 + 租约 + 认领次数 |
| `ResearchSessionService` 的条件 UPDATE 口径 | 同文件 `claimActiveRun` / `releaseActiveRun` | 原子认领 / 条件释放 |
| `agent_orchestration_store` 的租约协议 | `backend/app/services/agent_orchestration_store.py:144`（`renewLease`）、`:233`（过期原子恢复） | **同款范式**（owner + 条件续租 + 条件恢复） |
| `document_processing_job.lease_token` 的失主拒写范式 | `backend/app/workers/document_worker.py:138,166` | 同款守卫口径 |
| `research_run_state.turn_id` 的版本化语义 | `backend/app/services/research_run_state.py:50` | 执行号收口（换 UUID 但保留 `turn_id`） |

### 2.2 改动

| 文件 | 改动 | 规模 |
|---|---|---|
| `backend/app/services/research_task_service.py` | 回收改**租约过期 gate**；新增 `renewTaskLease`（持有者+未过期）；`finishTask` 加**持有者守卫**（失主拒写）；新增 `markInterruptedPendingTasks`（pending 中断**独立处置**）；持有者标识 `currentWorkerId()`；新增 env 解析 | +365/-103 |
| `backend/app/services/research_task_lease.py`（**新**） | 续租心跳 `researchTaskLeaseHeartbeat`（独立 DB 会话）；周期回收 `researchTaskReaperLoop`；`reapResearchTasksOnce` | +190 |
| `backend/app/services/research_session_service.py` | 新增 `failSessionIfActiveForTurn`（**按执行号**释放 ⇒ 同会话不同执行号互不释放） | +53 |
| `backend/app/api/v1/research.py` | 持有者标识改 `{host}:{pid}:{bootNonce}`；两处后台执行加**续租心跳**；三处收尾写带**持有者守卫** | +109 |
| `backend/app/main.py` | 启动回收走新语义 + pending 处置；**起**周期回收守护；关停时取消 | +48 |
| `backend/app/tests/integration/research/test_v14_c03_research_task_lease.py`（**新**） | 11 条（真实 PG） | +667 |
| `backend/app/tests/unit/test_v14_c03_lease_contract.py`（**新**） | 15 条（纯逻辑 + AST 反向守卫） | +181 |
| `backend/app/tests/integration/research/test_research_task.py`（**既有**） | 造「崩在跑中」时认领时刻落在**过去**（租约已过期）⇒ 3 条用例适配新契约 | +38 |

**零迁移、零 compose 改动、零前端改动、零 D09 段改动。**

## 3. 实际运行拓扑与副本数（**依据来源**）

**当前真实副本数 = 1**：

| 依据 | 原文 |
|---|---|
| `docker/docker-compose.yml:161` | `container_name: qa-backend` ⇒ **固定名** ⇒ compose 无法 `--scale` 到 2 |
| `docker/Dockerfile.backend:71` | `uvicorn app.main:app --host 0.0.0.0 --port 8000` ⇒ **无 `--workers`** ⇒ 1 进程 |
| `docker/docker-compose.centos.yml:71-73` | 生产 overlay 只改 volumes，**不加副本** |
| `docker/nginx.conf:41-42` | `set $backendUpstream backend:8000;` ⇒ **单一上游** |
| `docker/docker-compose.yml:253` / `:229` | `document-worker` / `agent-orchestration-worker` 跑 `python -m app.workers.*` ⇒ **不经 FastAPI lifespan** ⇒ 不跑研究回收、不认领研究台账 |

**但多副本是已确认目标态** ⇒ 本包是「多副本启用前的必要前置」：
`docs/deployment/06-distributed.md:211`（`replicas: 3`）、
`docs/1211/1214/QA_Development_Plan_V1.4.md:75`（V24 原文「多副本启用前改为按持有者、租约有效期和原子条件回收」）、
`Harness/changes/feat-research-platform/summary.md:174`（既有登记项）。

## 4. 实例与租约时序 + 双实例复现结论

- 时序图：`design.md` §2；表：`deliverables/lease-timeline.csv`。
- **双实例复现（隔离双事务 + 可控时间）**：
  - **活跃任务是否被回收**：**修复前 = 会**（基线 RED：`【缺陷】另一实例启动回收了租约有效的活跃任务`，会话被打成 `failed`）；
    **修复后 = 不会**（租约有效 ⇒ 回收条件不命中 ⇒ 台账与会话**一个字节都不动**）。
  - **长任务有无续租**：**修复前 = 没有**（全仓 0 命中，`lease_until` 只记录不消费）；
    **修复后 = 有**（`renewTaskLease` + 真实 asyncio 心跳，周期 = 租约/3 = 100s）。

## 5. 修法与「不是只加过期过滤」的证据

修法 = **持有者**（`worker_id={host}:{pid}:{bootNonce}`）+ **租约**（`lease_until`）
+ **条件更新**（单条 `UPDATE … WHERE status='leased' AND lease_until<=now RETURNING`）
+ **续租**（心跳，`renewTaskLease`）+ **失主拒写**（`finishTask` 带持有者守卫）
+ **执行号收口**（`failSessionIfActiveForTurn`）。

「不是只加过期过滤」的证据（见 `verification.md` §5）：
① 续租后**原租约已过期**但回收**不命中**；② **真实心跳**把 `lease_until` 推前；
③ 过期后续租被拒；④ 回收后原持有者 `finishTask` 被拒（rowcount=0）。

## 6. 逐项结论（任务书 §3）

| 编号 | 登记 | 结论一句话 |
|---|---|---|
| C03.01 | 已有证据 + 补测 | 真实副本数 = 1（4 处配置依据）；多副本为已确认目标态；claim/执行/完结/启动回收/pending 窗口**全部定位**；时序图已出 |
| C03.02 | 需修改（已复现） | 双实例复现成立（基线红）；长任务**无续租**已证实 |
| C03.03 | 需修改（已落地） | 多实例需求已确认 ⇒ 直接落地持有者/租约/条件更新 + **续租** + **失主拒写** + 执行号收口；**不是只加过期过滤** |
| C03.04 | 需修改（缺陷已复现并修复） | 跨执行号互释放**缺陷成立**（基线红）⇒ 按 `turn_id` 收口；pending 中断落**独立终态** `interrupted`；**未批准不自动重派** |

## 6.1 代码评审处置（`code-reviewer` agent）

裁决 **0 CRITICAL / 0 HIGH / 4 MEDIUM / 6 LOW** ⇒ APPROVE with follow-ups。
**4 个 MEDIUM 全部修复**（去重跳过释放 / 租约丢失不发终态事件 / 锁序 / worker_id 超列宽），
**4 个 LOW 修复**（守护泄漏 / 取消吞掉 / 状态就地改 / 租约下限），另 2 个 LOW 记录为后续项。
明细与判据见 `verification.md` §8。

## 7. P1-06 契约

`deliverables/runtime-contract.md`（字段 / 状态机 / 续租周期 / 失主判定 / 条件更新清单 / 三个坑）。

## 8. 归档路径

```
Harness/changes/2026-12-17-v14-c03/
├── task.md                      任务与逐项登记
├── design.md                    现状核查 + 时序 + 修法 + 边界
├── verification.md              逐行判据 + 命令/退出码 + 未执行项
├── rollback.md                  三级回退 + 台账核对 + 生产只读核对
├── summary.md                   本文件
├── deliverables/
│   ├── lease-timeline.csv       实例与租约时序（可复核）
│   └── runtime-contract.md      → P1-06 的持有者与续租语义契约
└── reproduction/
    ├── run_v14c03_repro.sh      修复后 GREEN / 基线 RED 闭环脚本
    └── test_c03_repro_live_task_reaped.py   同一份旧 API 复现用例
```

## 8.1 交接技术状态（合并须知）

| 项 | 状态 |
|---|---|
| 分支 / 提交 | `feat/v14-c03`，8 个提交（`d8c1dafc` → `ed321e73`），**未 push、未开 PR** |
| 与 origin/main 的关系 | `ahead 8 / behind 3`；落后的 3 个提交 = `2a8358d5`（测试规范：CI 基线纪律）、`02c40bf9`（p0-09 待核对清单）、`da835eb2`（B01） |
| 冲突面 | **无重叠**：落后的 3 个提交只动 B01 归档/用例、`Harness/rules/测试规范.md`、D07 台账；本包只动研究租约相关 7 个文件 + 自建归档目录 ⇒ 合并预期无冲突 |
| 迁移 | **零迁移**（`alembic check` 的预存漂移全在采购催货表，`research_task` **无漂移**） |
| 部署 | 未部署；未改 compose / Dockerfile / nginx |

## 9. 结论（**能否交接 / 能否验收 / 是否可启用**）

| 判定 | 结论 | 依据 / 条件 |
|---|---|---|
| **能否交接** | **可以** | 代码 + 判据 + 契约 + 复现 + 回退齐备；74 条起始套件全绿；D09 守卫 77 条全绿；ruff 零新增 |
| **能否验收** | **可以交 D07/G1 复核**（**本包不代签**） | 验收矩阵 11 行逐行 PASS，证据在 `verification.md` §1；唯一红项是**预存环境耦合**（硬编码库名），已登记 |
| **是否可启用** | **代码可启用（合入主干即生效，零迁移）**；但**多副本部署本身不可启用** | 多副本另有两项未解决的阻塞：① **进程内 SSE 总线**（`research_event_bus.py:1,10`）跨副本不广播；② 后台执行仍是 `BackgroundTasks` 内联 ⇒ 均属 P1-06 范围（`runtime-contract.md` §6） |

## 10. 剩余阻塞与复跑命令

| 阻塞 | 责任方 | 复跑 / 后续命令 |
|---|---|---|
| **CI 基线须重算**（新增 1 个 integration 文件 ⇒ 分片轮转） | 合并负责人（与 B01 +3、C02 +3 一起） | `cd backend && find app/tests/integration -name 'test_*.py' \| sort` 重算 4 分片清单 |
| 进程内 SSE 事件总线（多副本阻塞） | P1-06 | 见 `runtime-contract.md` §6 |
| 生产侧多副本副本数核对（**本包未执行**，纪律禁止） | 发布负责人 | `rollback.md` §4 的只读命令 |
| `test_event_outbox.py::test_outbox_lives_in_dedicated_test_db`（预存环境耦合） | 该用例所属包 | `verification.md` §3 的复跑命令 |
| 全量 unit 套件（仓库已知 IO 挂起 ⇒ 不作门禁） | CI | `cd backend && .venv/bin/python -m pytest app/tests/unit/test_<文件>.py -v` |
| **V24 裁决行仍为 `PENDING`**（`Harness/changes/2026-12-17-wiki-findings-verification/verification-report.md:40`） | 验证批次（裁决权**不属本包**，本包**不代签**） | 裁决证据在本包 `verification.md` §1/§4/§5 + `reproduction/`；请验证批次按其口径填 `CONFIRMED` + 证据锚点 |
