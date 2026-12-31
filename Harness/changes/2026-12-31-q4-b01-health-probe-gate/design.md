# Q4-B01 · design

> 本包是**在途复验**：不产产品代码，只把「#403 修好了没有」「合并门禁怎么判」「CI 基线要不要重算」三件事**用可复核的证据**说清楚。
> 设计原则（沿用本仓既有取证口径，见 `docs/nav/evidence/NAV-R02.md` §1）：
> **只认最后一次 attempt 之后的结论；只认 check-run 的 `head_sha` + 闸门日志的 `HEAD_SHA`；证据必须能被别人用同一条命令重跑出来。**

## 1. 复验设计：三段式取证

| 段 | 问题 | 取证手段 | 判据 |
|---|---|---|---|
| **A · 整轮 CI** | #403 之后 main 的整轮 CI 绿了吗？ | `gh run view <run> --json jobs` + 各 job 日志尾部的 pytest 统计行 | 9 个 CI job 全部 `success` |
| **B · 分片 3 实证** | `test_backlog_and_expired_lease_are_located_without_reclaiming` **确实被 shard 3 执行并通过**了吗？ | ① 按 CI 同口径本地复算分片归属；② CI 自带制品 `qa-perf-integration-<run>-<attempt>-<shard>` 的 `phases.jsonl`（逐用例 setup/call/teardown 三相 outcome）；③ shard 3 日志里的 `Shard 3: N test files` 与 pytest 统计行 | 三者互证，**不接受「CI 绿了」当作证据** |
| **C · 闸门与基线** | merge-gate 判了什么？下一 PR 会不会再判 exit 6？CI 基线表要不要重算？ | 闸门 check-run 的 `output.title` / `output.summary`；用工具自身函数 `ci_surface.resolveCiSurface` 的零件（`fetchNetChangedFiles` + `detectCiSurfaceChanges`）只读复算 A 腿 | 复算结果与闸门报告**逐字一致**才算复现 |

### 1.1 为什么用 `phases.jsonl` 作为分片 3 的实证

`pytest -q` **不打印逐用例的 PASSED 行** ⇒ 「CI 绿了」无法区分
「用例跑了并通过」与「用例根本没被收集」（后者正是 `ci_surface` 清单要防的攻击面）。

`ci.yml` 的 integration job 装了 `-p ci_phase_times`（`backend/ci_phase_times.py`），
并把 `QA_PHASE_LOG` 指向 `$RUNNER_TEMP/qa-perf/.../phases.jsonl` ⇒
**每个用例的 setup / call / teardown 三相都带 `outcome` 落进制品**。
⇒ 「该用例在 shard 3 执行且通过」可以由**制品原文**逐字证明，不依赖任何推断。

同时该制品还带 `files.txt` / `files.nul`（该分片的**文件清单**）⇒ 可证明
「该文件在这一分片里，且清单里没有 `--deselect` 之类的裁剪」。

## 2. 负面用例设计：真实超时仍显示超时

任务书 §3.1 要求「积压与过期租约可定位且不回收，**真实超时仍显示超时**」。

`selective` 清理模式的风险是：**它可能把「DB 真的慢」这件事掩盖成「DB 很快」**。
因此必须有一个**故意让探针真实超时**的反例，证明超时路径没有被 selective 改软。

| 环节 | 做法 | 为什么是真（不是 mock） |
|---|---|---|
| 制造慢 | 另开一条 **真实 asyncpg 连接**，对 `public.document_processing_job` 执行 `LOCK TABLE … IN ACCESS EXCLUSIVE MODE` 并保持事务不提交 | PG 的真实行级/表级锁等待；探针的 `SELECT` 会被真实阻塞 |
| 触发 | 调**真实探针运行器** `app.services.ops_health.probes.runProbes`（真实 `ProbeContext` + 真实会话工厂 + 真实 PG） | 不是 mock；探针实现、5 秒预算、`asyncio.wait_for` 收敛逻辑全是产品代码 |
| 判定 | 期望 `document_queue` / `background_task` 的 `detail` 含「探测超时」、`status=abnormal`，且 `latencyMs ≈ 5010`（即 5.0s 预算 + 取消开销） | **「探测超时」必须仍然可辨**，不能被降级成 `unknown` 或「队列积压」 |
| 对照 | 同一轮里 `postgresql` / `migration` 两个**不碰该表**的探针应仍为 `normal` | 证明超时是**按探针定位**的，不是整体降级 |

⇒ 该反例脚本放在 `/tmp/q4b01_negative_timeout.py`（**不入仓**：入 `backend/app/tests/integration/`
会新增一个 integration 测试文件 ⇒ 按 index-mod-4 口径**整体轮转后续所有文件的分片归属**，
是本仓明令禁止的副作用）。

## 3. full vs selective 对照设计

同一份用例文件、同一台机器、同一实例，跑两遍，只切 `QA_TEST_PG_RESET`：

| 指标 | 取法 |
|---|---|
| 清理耗时 | 连续 3 次调 `_pg_support._truncateAll(engine)`，取中位数（真实 PG、真实 186 张表） |
| 残留数据 | 跑完该文件后，批查 `pg_tables` 里 **EXISTS 真有行**的表数（不依赖 `reltuples`） |
| 探测超时 | CI 日志里 `timed out after` 的行数（基线 9 行 / 修复后 0 行） |
| 墙钟 | CI job 的 `startedAt`→`completedAt`（基线 shard 3 = 4802s / 修复后 = 2697.59s） |
| PG 锁等待 | 以「9 个探针同时超 5s」+「PG 容器日志 `checkpoint … write=157.670 s`、`skipping analyze … lock not available`」为**间接指标**（CI 容器日志不在制品里，本包无法直接取） |

## 4. 隔离守卫复测设计（`test_b03_pg_reset.py`）

CI 的口径是「干净库 + **规范库名 `qa_metadata_test`**」（见 `ci.yml` 注释）。
本包专用库是 `qa_metadata_test_q4b01` ⇒ `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup`
的**前置断言** `current_database() == "qa_metadata_test"` 必然不成立（该断言是**用例自身**的写死值，
不是产品逻辑）。

⇒ 复测分两层，**两层都要跑、都如实记录**：

| 层 | 环境 | 目的 |
|---|---|---|
| 层 1 | 本包专用库 `qa_metadata_test_q4b01`（5434） | 证明**除库名前置断言外**，PG01–PG08 的隔离守卫（错误库名零清理、缺连接 fail-fast、未知模式回退、锁冲突/权限/取消回滚抛出、序列与反向 FK 闭包等价、空/稀疏/密集成本计量）**全部通过** |
| 层 2 | 一次性隔离实例 `localhost:5435/qa_metadata_test`（**规范库名**） | 复现 CI 的原口径 ⇒ **25 passed** |

层 2 的实例用完即删（`rollback.md` §3），不与任何包共用。

## 5. merge-gate 退出码的口径与「下一 PR 会不会 exit 6」

### 5.1 闸门的判定集 = `A ∪ P` ∩「CI 相关面」

- `A` = main 在 `[M_base, M_T]` 之间的内容推进（**树对树净变更**）
- `P` = PR 自己改的文件
- `M_base` = 基线 run 的 head；`M_T` = PR run **事件派发那一刻** main 的 tip

⇒ **下一 PR 的 A 腿只看「基线 run 的 head → 那时 main 的 tip」**。
本轮的关键事实：**基线 run 换了**。

### 5.2 本轮的实际形态

- 当前闸门（main push `52864739358` 自己被裁决）的基线 run = `52700568955`（head `b8979ad2`），
  `M_T` = `79c0e598` ⇒ A 腿净变更 44 个文件，**CI 相关面命中 2 个**：
  `.github/workflows/ci.yml` + `backend/alembic/versions/0235_business_object_release_publication.py`
  ⇒ 报告里出现「两次 run 跑的 CI 相关面不同、但归因不到本 PR」的提示。
- **下一 PR 的基线 run 会变成 `52864739358`（head `79c0e598`）** ⇒ A 腿 = `79c0e598 → M_T`，
  在当前 main tip `d9d1ffcd` 处**净变更只有 1 个文件**（`Harness/changes/…/summary.md`）⇒
  **CI 相关面命中 = ∅ ⇒ 不触发 exit 6**。

⇒ **「exit 6 需要重算 CI 基线」这一推论不成立**：exit 6 是
「基线 run 还停在 CI 面变更之前」的**一次性过渡态**，不是基线表的缺陷。
闸门自己的标题就写明了处置：「等含该改动的 main push run 完成后重跑本 PR」
—— `52864739358` 正是那个 run。

### 5.3 但 CI 基线表**确实**另有陈旧（与 exit 6 无关）

`baseline.csv` 记录的 integration 分片可复现于 `f2e45d72`（567 个 integration 文件）；
此后新增了 7 个 integration 测试文件 ⇒ index-mod-4 **轮转** ⇒
当前 46/51 `core-suite` 行、630/676 `core-node` 行的 `shard` 列与 CI 实际分片**不符**，
另有 6 个 unit 文件未入表。

⇒ **重算仍然必要，但触发因素是「新增 integration 测试文件」，不是 #403、也不是 exit 6。**
本包**不改** `baseline.csv`（批次末基线包的职责），只把偏差量化交出去（`verification.md` §5）。

## 6. 本包明确不做

- ❌ 不改生产代码、不改 `.github/workflows/`、不改 `.github/ci-core-test-set.json`
- ❌ 不改 `baseline.csv`（判据文件）
- ❌ 不写 `5433`（dev/prod 同库）；本包全程未连
- ❌ 不用 mock 替代真实验收（负面用例用**真实锁 + 真实探针**）
- ❌ 不代签、不自动发布、不合并、不推 main、不开 PR
- ❌ 不在 `backend/app/tests/integration/` 新增任何文件（会轮转分片）
