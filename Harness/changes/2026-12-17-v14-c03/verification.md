# C03 · V1.4 验证记录（研究任务租约与实例恢复）

2026-12-19　｜　环境别名：`local-c03`　｜　测试库：`qa_metadata_test_v14c03`（5434）
**样本指纹**：无业务样本（全部为构造的假实体 / 假会话）　**角色**：`X-User-Id: v14-c03-user` / `c03-repro-user`
**模型版本**：不涉及（研究状态机在用例中被替换为 `_fullService` 替身）

## 0. 统一命令前缀

```bash
cd <worktree>/backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14c03"
export DATABASE_URL="${TEST_DATABASE_URL}"
export TEST_NEO4J_URI="bolt://localhost:7688"
export NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14c03"
# ⚠️ 同机多线 ⇒ 必须经 fcntl 锁串行
python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly <套件>
```

- 迁移：`alembic upgrade head` ⇒ 已执行，输出末行 `0218_evidence_envelope_binding`（**本包零迁移**）。
- 测试库：新建 `qa_metadata_test_v14c03`（未连/未清其它 `qa_metadata_test_v14*`）。
- Milvus：**未插任何向量**（`MILVUS_TEST_DB_NAME` 仅备而不用）。

---

## 1. 验收矩阵逐行（任务书 §4）

| 用例 | 条件与动作 | 判定依据 | 判据用例 | 结果 |
|---|---|---|---|---|
| **C03-C01** | 另一实例启动且租约有效 | 活跃任务不变 | `test_another_instance_start_does_not_reap_live_task` | **PASS** |
| **C03-C02** | 过期任务两实例竞争回收 | 仅一次成功 | `test_expired_task_is_reaped_once_by_competing_instances` | **PASS** |
| **C03-C02** | 原持有者不可覆盖新结果 | 失主拒写 | `test_original_holder_cannot_overwrite_after_reap` | **PASS** |
| **C03-C03** | 已完成及失败任务 | 不改变终态 | `test_terminal_task_and_session_are_never_reversed` | **PASS** |
| **C03-C04** | 长任务续租 | 续租后可扛过原租约到期 | `test_renewed_lease_survives_reaper` | **PASS** |
| **C03-C04** | 续租心跳真实推进租约 | 运行期证据 | `test_heartbeat_renews_lease_while_task_runs` | **PASS** |
| **C03-C04** | 过期后不得复活续租 | 失主判定 | `test_lease_renewal_is_refused_after_expiry` | **PASS** |
| **C03-C04** | 崩溃 → 恢复 | 可恢复、无重复副作用 | `test_crashed_session_is_recovered_after_lease_expiry` | **PASS** |
| **C03.04** | 同会话不同执行号 | 互不释放 | `test_reaping_older_execution_does_not_release_newer_execution` | **PASS** |
| **C03.04** | pending 中断 | 独立处置记录 | `test_pending_interruption_has_own_disposition_record` | **PASS** |
| **C03.04** | 活实例的 pending | 不得误判 | `test_fresh_pending_task_is_not_treated_as_interrupted` | **PASS** |

**无 N/A / BLOCKED**：11 行全部有本轮实跑证据（负例与正例均保留在用例里）。

---

## 2. 实跑命令与退出码

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `alembic upgrade head`（专用库） | 0 | 迁移到 `0218`（本包零迁移） |
| 2 | `pytest app/tests/integration/research/test_v14_c03_research_task_lease.py` | 0 | **11 passed**（26.64s） |
| 3 | `pytest app/tests/integration/research/test_research_task.py`（**既有**，已按新契约更新） | 0 | 9 passed（15.89s） |
| 4 | `pytest app/tests/unit/test_v14_c03_lease_contract.py app/tests/unit/test_main_lifespan_wires_reaper.py` | 0 | 15 passed（16.93s） |
| 5 | 任务书 §5 起始套件（7 文件，`--collect-only`） | 0 | 74 tests collected |
| 6 | 任务书 §5 起始套件（7 文件，`-vv -p no:randomly`） | 0 | **74 passed**（74.89s） |
| 7 | `pytest app/tests/unit/test_main.py test_main_lifespan_wires_reaper.py test_v14_d09_route_dedup.py test_v14_d09_startup_validation.py test_jwt_secret_startup_guard.py test_ci_surface.py` | 0 | **77 passed**（60.22s）—— D09 守卫未受影响 |
| 8 | `pytest app/tests/integration/test_startup_gate.py app/tests/integration/test_app_wiring.py` | 0 | 12 passed（15.62s） |
| 9 | `pytest app/tests/integration/research/ + test_research_api.py + test_research_agent_service.py + test_research_stream.py + test_research_resume_model_id.py + test_research_checkpoint_model_id.py` | 0（1 红） | **206 passed / 1 failed**（252.69s）—— 唯一失败见 §3 |
| 10 | `bash Harness/changes/2026-12-17-v14-c03/reproduction/run_v14c03_repro.sh` | 0 | 修复后 **exit 0**（GREEN）；基线 **exit 1**（RED）⇒ 闭环成立 |
| 11 | `ruff check <8 个改动文件>` | 1 | 28 findings，**与基线同数同款**（19×B008 FastAPI 惯用法 + 8×I001 + 1×SIM117，**均为预存**）⇒ **本次零新增** |
| 12 | `git diff --check` | 0 | 无空白错误 |
| 13 | **收尾复跑**（`main.py` 拆分 try + 会话服务精简后）：任务书 §5 起始套件 | 0 | **74 passed**（45.95s，与 #6 同结果） |
| 14 | **收尾复跑**：研究台账 + 新租约用例 + 单元守卫 + D09 守卫 + main 装配 | 0 | 63 passed（37.67s） |
| 15 | **评审处置后终跑**：起始套件 + D09 守卫 + 启动装配（12 文件） | 0 | **117 passed**（76.02s） |
| 16 | **评审处置后终跑**：研究面广回归（`research/` + 6 个研究 API 文件 + 会话/启动守卫） | 0（1 红） | **240 passed / 1 failed**（204.00s）—— 唯一失败仍是 §3 的预存库名耦合 |
| 17 | **评审处置后终跑**：复现脚本（修复后 GREEN / 基线 RED） | 0 | 修复后 exit 0（2 passed）；基线 exit 1（2 failed） |

---

## 3. 唯一的失败项（**预存环境耦合，与本次改动无关**）

```
FAILED app/tests/integration/research/test_event_outbox.py::test_outbox_lives_in_dedicated_test_db
E   AssertionError: 测试跑在非测试库上: 'qa_metadata_test_v14c03'
E   assert 'qa_metadata_test_v14c03' == 'qa_metadata_test'
```

- 该用例**硬编码**期望库名 `qa_metadata_test`（断言 `current_database()`）。
- 本包按隔离纪律使用专用库 `qa_metadata_test_v14c03` ⇒ 库名不等 ⇒ 该断言必红。
- 与本次改动**无关**：断言只读 `current_database()`，不触碰本次改动的任何代码路径；
  本包未修改 `research_event_outbox` 相关的任何文件。
- **复跑命令**（在默认库上跑即绿）：
  ```bash
  TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test" \
    DATABASE_URL="$TEST_DATABASE_URL" \
    python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly \
    app/tests/integration/research/test_event_outbox.py
  ```
- **未执行**（本包专用库口径下无法绿）——按纪律登记为「预存环境耦合」，**不**改该用例（它属于别的包的库名约定）。

### 3.1 `alembic check`（**预存漂移，与本包无关**）

```
alembic check ⇒ FAILED: New upgrade operations detected: [
  remove_table procurement_object_reconciliation_journal,
  remove_fk entity_mapping / feature_definition,
  modify_nullable procurement_chase_decision / chase_draft / chase_line,
  ...]
```

- 全部落在**采购催货**与 `entity_mapping` / `feature_definition` 三张表上 ⇒ **与本包零关系**
  （本包**未改任何 ORM 模型**，且是**零迁移**）。
- 判据：**漂移清单里没有任何 `research_task` 项** ⇒ 本包复用既有三列（`worker_id` /
  `lease_until` / `attempt`）与 DB 结构**一致**，无需迁移。
- 复跑命令：
  ```bash
  cd backend && DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14c03" \
    .venv/bin/python -m alembic check
  ```
- ⚠️ 已知仓库事实：**drift 绿 ≠ `alembic check` 绿**（本仓存在预存漂移）；本条只用于
  证明「本包零迁移、research_task 无漂移」。

---

## 4. 缺陷复现（RED）证据（任务书「缺陷先复现」）

`Harness/changes/2026-12-17-v14-c03/reproduction/`：**同一份**用例文件在「基线」与「修复后」上跑。

| 场景 | 基线（`85d10606`） | 修复后 |
|---|---|---|
| 场景一：另一实例启动（租约有效） | **RED**：`AssertionError: 【缺陷】另一实例启动回收了租约有效的活跃任务` | GREEN |
| 场景二：回收第 1 轮过期台账 | **RED**：`AssertionError: 【缺陷】第 1 轮被回收把第 2 轮打成 failed` | GREEN |

脚本输出（实测）：
```
=== 1/3 当前代码（修复后）⇒ 期望 GREEN ===   修复后退出码=0
=== 2/3 回退到基线 85d10606 ⇒ 期望 RED ===     基线退出码=1（2 failed in 6.31s）
⇒ 缺陷复现 + 修复闭环成立
```

---

## 5. 「不是只加过期过滤」的证据

| 证据 | 位置 | 证明 |
|---|---|---|
| 续租把租约推后，原租约到期也回收不到 | `test_renewed_lease_survives_reaper` | t0+30s 续租（租约 60s ⇒ 推到 t0+90s）；t0+61s 回收 ⇒ **不命中** ⇒ 活跃任务不变 |
| **真实心跳**（asyncio 循环 + 独立 DB 会话）推前 `lease_until` | `test_heartbeat_renews_lease_while_task_runs` | 租约 3s、每 1s 续一次；2.2s 后 `lease_until` **变大**、`renewCount>=1`、`isLeaseLost=False` |
| 过期后不得复活 | `test_lease_renewal_is_refused_after_expiry` | 租约过期后续租 ⇒ False |
| 失主拒写 | `test_original_holder_cannot_overwrite_after_reap` | 回收后原持有者 `finishTask` ⇒ rowcount=0、台账仍 `orphaned` |

⇒ 若只做「过期过滤」而**不**续租：`test_renewed_lease_survives_reaper` 与
`test_heartbeat_renews_lease_while_task_runs` 都无从通过（前者需要续租 API，
后者需要真实心跳），长任务必被误杀 ⇒ 假修复被排除。

---

## 6. 双向守卫（反向：处置空 ⇒ 先红）

| 守卫 | 处置空后 |
|---|---|
| `unit/test_v14_c03_lease_contract.py::test_reaper_is_lease_gated`（AST 取 `reapOrphanedTasks` 源码片段，断言含 `lease_until`） | 去掉租约 gate ⇒ **红** |
| `…::test_finish_task_has_holder_guard`（断言 `finishTask` 片段含 `worker_id`） | 去掉持有者守卫 ⇒ **红** |
| `…::test_renew_lease_is_holder_and_validity_gated` | 放宽续租判据 ⇒ **红** |
| `…::test_pending_disposition_does_not_touch_session`（断言片段**不含** `sessionService`） | pending 处置动会话 ⇒ **红** |
| `…::test_main_lifespan_wires_the_periodic_reaper`（tokenize `main.py`） | 摘掉周期守护 ⇒ **红** |
| `…::test_research_api_passes_holder_guard_to_finish` | 收尾不带守卫 ⇒ **红** |
| `unit/test_main_lifespan_wires_reaper.py`（既有） | 摘掉启动回收 ⇒ **红** |
| `unit/test_v14_d09_route_dedup.py` / `test_v14_d09_startup_validation.py`（D09 既有） | 动 D09 段 ⇒ **红**（本轮 77 passed 证明未动） |

---

## 7. 未执行 / 未知项（如实登记）

| 项 | 状态 | 原因 | 复跑命令 |
|---|---|---|---|
| 生产部署验证 | **未执行** | 纪律禁止部署生产 | 见 `rollback.md` §4 的生产核对只读命令 |
| **真实双进程**（起两个 uvicorn 进程互抢） | **未执行** | 本地单端口约束；改用**两个独立 DB 事务 + 可控时间**等价模拟（行锁与条件 UPDATE 的语义一致） | `bash reproduction/run_v14c03_repro.sh`（已含并发回收用例） |
| `test_event_outbox.py::test_outbox_lives_in_dedicated_test_db` | **未绿**（预存环境耦合） | 硬编码库名 `qa_metadata_test` ≠ 本包专用库 | 见 §3 |
| 全量 unit 套件 | **未执行** | 仓库纪律：本地/AI 执行体跑全量 unit 会 IO 挂死（`Harness/rules/测试规范.md` §1）⇒ 只跑定向 | `cd backend && .venv/bin/python -m pytest app/tests/unit/test_<文件>.py -v` |
| 前端改动 | **无** | 本包零前端改动 | — |
| CI 基线重算 | **未执行**（本包不负责） | 新增 1 个 integration 文件 ⇒ 分片轮转 ⇒ 须与 B01/C02 一起在合并后统一重算 | 见 `task.md` §5 |

---

## 8. 代码评审处置（`code-reviewer` agent，diff `85d10606..HEAD`）

裁决：**0 CRITICAL / 0 HIGH / 4 MEDIUM / 6 LOW** ⇒ 「APPROVE with follow-ups」。

| 级别 | 评审发现 | 处置 | 判据 |
|---|---|---|---|
| MEDIUM | 同会话多条过期台账时，按 sessionId 去重**跳过**了后一条的释放动作 ⇒ 该轮执行权永不释放 ⇒ 永久 409 | **已修**：去重只作用于返回值，释放动作逐行尝试 | 新增 `test_two_orphaned_turns_of_same_session_both_release_execution_right`；**反向守卫实测**：把旧实现打红（`第 2 轮的执行权必须被释放: running`） |
| MEDIUM | 租约丢失分支直接 `return`，不发终态事件 ⇒ 客户端 SSE 流一直挂着 | **已修**：复用既有终态码 `turn_failed`（新增错误码须同批扩前端 union/i18n/store ⇒ 本包不做）发终态 `research.error` | `research.py` turn / resume 两处 |
| MEDIUM | 回收器（任务行→会话行）与失败路径（会话行→任务行）构成 AB-BA 锁序反转 | **部分修 + 记录**：失败路径已改为「台账 → 会话」（同事务内最终状态不变）。**残余面分析见 design.md §3.5** | `research.py::_markTerminalFailure` |
| MEDIUM | `worker_id` 可能超 `varchar(64)`（长主机名 / k8s pod 名）⇒ 认领抛 `DataError` ⇒ 每轮研究 500 | **已修**：主机名截断 40 + sha256 兜底 | 新增 `test_worker_id_never_exceeds_column_width` |
| LOW | 启动中途失败会泄漏周期回收后台任务 | **已修**：守护挪到启动流程最后（`yield` 之前） | `main.py` |
| LOW | 心跳 `finally` 吞掉**外层**取消 ⇒ 关停语义错误 | **已修**：`current_task().cancelling()` 判定后重抛 | `research_task_lease.py` |
| LOW | 心跳状态对象就地改（违反不可变纪律） | **已修**：frozen 快照 + `dataclasses.replace` | `research_task_lease.py` |
| LOW | `LEASE_SECONDS=1` ⇒ 第一次续租恰在到期点 ⇒ 误判失主 | **已修**：租约下限 3s + 续租周期严格小于租约 | `test_lease_has_minimum_and_renew_interval_is_strictly_smaller` |
| LOW | `research_session_service.py` 超 800 行 | **已修**：精简 docstring ⇒ 797 行 | — |
| LOW | 周期扫描无部分索引 | **未做（有意）**：表极小（一轮一条台账）；加索引要占迁移号 0219+ 且与「零迁移」冲突 ⇒ 记录为后续项 | design.md §6 |

**收尾复跑**：117 passed（起始套件 74 + D09 守卫 + 启动装配 + 新增用例）。

## 9. 下游接收人

| 接收人 | 交付物 | 用途 |
|---|---|---|
| **第四批 P1-06** | `deliverables/runtime-contract.md`（持有者 / 租约 / 状态机 / 续租周期 / 失主判定 / 条件更新清单） | 直接实现契约 |
| **D07（W3–W4 汇总）** | `deliverables/lease-timeline.csv` + 本文件 | 差异台账 / G1 汇总 |
| **D05**（跨副本验证） | §4 复现脚本 | 可复用其**跨进程验证方法**；本包未改其任何文件 |
