# C03 · V1.4 任务书（研究任务租约与实例恢复）

2026-12-19　｜　FIX-06 · V24　｜　来源：`docs/1211/1214/QA_Harness_V1.4_W1-W4/C_文档与知识/C03_研究任务租约与实例恢复_Harness_V1.4.md`
**执行者**：V1.4 C 线　｜　**基线**：`85d10606`　｜　**分支**：`feat/v14-c03`

## 1. 任务原文要点

> **已知基础**　启动回收当前只按 **leased** 状态，历史设计假定**单进程**。先核**实际运行拓扑、任务寿命与续租来源**。
>
> **协作与依赖**　复用现有任务台账，向第四批 P1-06 交持有者和续租语义。与 D09 错开 main.py 修改。

## 2. 执行清单与登记（**逐项**）

| 编号 | 任务书要求 | 登记 | 结论 |
|---|---|---|---|
| **C03.01** | 定位 claim、执行、完结、启动回收及 pending 窗口，画出实例与租约时序，**核查真实部署副本数** | **已有证据 + 补测** | 真实副本数 = **1**（compose 固定 `container_name` + 无 `--workers` + nginx 单上游 + CentOS overlay 不加副本）；但多副本是**已确认目标态**（`docs/deployment/06-distributed.md:211` `replicas: 3` + V24 原文「多副本启用前改为…」）⇒ 走「按已确认多实例要求」分支。时序图见 `design.md` §2、`deliverables/lease-timeline.csv` |
| **C03.02** | 用**隔离双实例 + 可控时间**复现第二个实例启动时活跃任务被回收；核查长任务是否**真有续租** | **需修改（已复现）** | 复现成立：基线（`85d10606`）**活跃任务被回收**（会话被打成 `failed`）。长任务**无续租**（全仓 0 命中）。复现脚本 `reproduction/run_v14c03_repro.sh`（修复后 exit 0 / 基线 exit 1） |
| **C03.03** | 按已确认多实例要求，复用持有者 / 租约 / 条件更新；**若缺续租 ⇒ 同时补续租和失主拒写，禁止只加过期过滤**；无多实例需求先交兼容方案和复现 | **需修改（已落地）** | 多实例需求**已确认**（§C03.01）⇒ 直接落地：持有者 `worker_id={host}:{pid}:{bootNonce}` + 租约 `lease_until` + 单条条件 UPDATE 回收 + **续租心跳** + **失主拒写** + **执行号收口**。**不是只加过期过滤**（证据：续租后原租约已过期但回收不命中 + 心跳真实推前 `lease_until`） |
| **C03.04** | 验证同会话不同执行号不会互相释放；pending 中断有独立处置记录；未批准不自动重派 | **需修改（缺陷已复现并修复）** | ① 跨执行号互释放**缺陷成立**（基线红：第 2 轮被打成 `failed`）⇒ 按 `turn_id` 收口修复；② pending 中断落**独立终态** `interrupted`（有独立记录、不动会话）；③ 未批准不自动重派（`interrupted`/`orphaned` 不可再认领） |

## 3. 边界（**严守**）

| 边界 | 遵守情况 |
|---|---|
| 样本只读 | ✅ 未触碰任何业务样本；测试数据全部为构造的假实体 |
| 不部署生产 | ✅ 未部署、未 push、未开 PR |
| 不外发业务内容 | ✅ 无外部请求 |
| 不代签验收 | ✅ 验收由 D07/G1 汇总 |
| 与 D09 错开 main.py | ✅ 只改「研究任务回收/续租」段；D09 的启动校验与路由注册段**未动**；`app/api/v1/router.py` **未挂载** |
| 迁移号 0219+ | ✅ **零迁移**（复用既有三列）⇒ 不占用迁移号 |
| 测试库隔离 | ✅ `qa_metadata_test_v14c03`（5434）；未连/未清其它 `qa_metadata_test_v14*` |
| Milvus | ✅ 未插向量（`MILVUS_TEST_DB_NAME=qa_v14c03` 仅备而不用） |
| pytest 串行 | ✅ 全部经 `/tmp/qa_pytest_lock.py` |

## 4. 交付物（任务书 §6）

| 交付物 | 位置 |
|---|---|
| `lease-timeline.csv` | `deliverables/lease-timeline.csv` |
| 双实例测试 | `backend/app/tests/integration/research/test_v14_c03_research_task_lease.py`（11 条，含双实例并发回收） |
| `runtime-contract.md` | `deliverables/runtime-contract.md`（→ D07 / P1-06） |

## 5. 测试套件（任务书 §5 的数组）

```bash
cd backend
uv run pytest --collect-only -q \
  app/tests/integration/research/test_research_task.py \
  app/tests/integration/research/test_v14_c03_research_task_lease.py \
  app/tests/integration/test_research_session_claim.py \
  app/tests/integration/test_research_session_service.py \
  app/tests/unit/services/test_research_session_budget.py \
  app/tests/unit/test_v14_c03_lease_contract.py \
  app/tests/unit/test_main_lifespan_wires_reaper.py
uv run pytest -vv -p no:randomly <同上>
```

⚠️ **新增 `integration/` 文件 ⇒ 需重算 CI 基线**（新纪律：`Harness/rules/测试规范.md`
「目录分片稳定性」第 ④ 条：integration 分片按 `find … | sort` 的**下标 mod 4** 切
⇒ 新增/删除/重命名任一文件 ⇒ 其后所有文件分片归属轮转一位）。
本包新增 **1 个** integration 文件（`research/test_v14_c03_research_task_lease.py`）；
`unit/` 新增 1 个文件（unit 按**路径哈希**分片 ⇒ 不影响其它文件）。
⇒ **合并后必须与 B01（+3）、C02（+3）一起统一重算一次 CI 基线**。

## 6. 复用 / 改动

**复用（未改）**：`research_task` 表（三列）、`ResearchSessionService` 的条件 UPDATE 口径、
`agent_orchestration_store` 的租约协议范式（`lease_owner` + `renewLease` + 条件恢复）、
`document_processing_job` 的 `lease_token` 失主拒写范式、`research_run_state.turn_id` 版本化语义。

**改动**：见 `summary.md` §「复用/改动」表。
