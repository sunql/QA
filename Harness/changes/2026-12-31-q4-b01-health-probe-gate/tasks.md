# Q4-B01 · tasks

> 任务书 §2 的执行步骤，逐条对应。`[x]` = 本包已完成并有证据；`[ ]` = 未完成/待下游。
> 证据索引见 `verification.md`。

## 1. 任务书 §2 步骤 1（取最新 head、Actions 和实际门禁）

- [x] **T1** 核对当前 main / PR #403 状态：`d9d1ffcd`（origin/main）、#403 **MERGED**（merge commit `79c0e598`，head `dba1b06a`）
- [x] **T2** 取 main push run `52864739358`（head `79c0e598`）的 9 个 CI job 结论 → **全 success**
- [x] **T3** 取 PR #403 的 CI run `52788060042` **attempt 2** 的 9 个 job 结论 → **全 success**
- [x] **T4** 取实际门禁结论：`52864739358` 附带的 `merge-gate / failure-set-diff`（job `163684396306`）与独立 merge-gate run `52873339164`（job `163683985523`）⇒ **exit 5（NEEDS_REVIEW）**
- [x] **T5** 取 PR head `dba1b06a` 上的三轮闸门结论（exit 1 → exit 1 → **exit 5**），确认「**只认最后一次 attempt 之后的那一轮**」
- [x] **T6** 确认「分片 3 确实执行了那个测试」：
  - 按 CI 同口径本地复算分片归属 → `test_v15_ops_02_health_api.py` = 第 548 项（0-based 547）⇒ **shard 3**
  - CI 制品 `qa-perf-integration-52864739358-1-3` 的 `phases.jsonl` → 该用例 setup/call/teardown **三相全 `passed`**
  - CI 制品 `qa-perf-integration-52788060042-2-3` 同上
  - CI 日志 `Shard 3: 143 test files` + `1373 passed, 9 skipped`
- [x] **T7** 对照红的那一轮：基线 run `52700568955`（head `b8979ad2`）shard 3 = **failure**，`1 failed, 1372 passed, 9 skipped`；失败行与 **9 条** `timed out after 5.0s` 已逐字记录

## 2. 任务书 §2 步骤 2（复测整文件与分片、核查隔离守卫）

- [x] **T8** 整文件复测：`app/tests/integration/test_v15_ops_02_health_api.py`（25 个用例）
  - 本地（`qa_metadata_test_q4b01`，selective）→ **25 passed**，含
    `test_backlog_and_expired_lease_are_located_without_reclaiming PASSED [ 52%]`
  - 隔离实例（规范库名 `qa_metadata_test`）→ full 模式 **25 passed**（32.66s）/ selective 模式 **25 passed**（25.36s）
- [x] **T9** 隔离守卫核查：`app/tests/integration/test_b03_pg_reset.py`
  - 本包专用库（`qa_metadata_test_q4b01`）→ **24 passed / 1 failed**（唯一失败 = 该文件自己写死的 `current_database() == "qa_metadata_test"` 前置断言，与产品逻辑无关）
  - 一次性隔离实例（规范库名 `qa_metadata_test`）→ **25 passed**（与 CI 注释所载口径一致）
- [x] **T10** 比较 **PG 锁等待**：基线 shard 3 **9 个探针同时超 5.0s**（`probes.py:88`）→ 修复后 shard 3 **`timed out after` 行数 = 0**
- [x] **T11** 比较 **清理耗时**（真实 PG、186 张表、连续 3 次取中位数）：full **431.9ms** vs selective **9.1ms**（首次冷缓存 166.2ms）
- [x] **T12** 比较 **残留数据**：两模式跑完该文件后，批查 `EXISTS` 真有行的表数均为 **0 / 186**
- [x] **T13** 比较 **探测超时与墙钟**：基线 shard 3 `1:20:01`（4802s）→ 修复后 `0:44:57`（2697.59s）
- [x] **T14** 单列**真实超时反例**：真实 `ACCESS EXCLUSIVE` 锁 ⇒ `document_queue` / `background_task` 的 `detail = '探测超时'`、`latencyMs ≈ 5013`；不碰该表的 `postgresql` / `migration` 仍 `normal` ⇒ **超时路径未被 selective 改软**
- [x] **T15** 记录 **PR 9 项 / Merge Gate / 人工决定 / 合并后 main 运行** 四段（`verification.md` §3、§4、§6、§2）

## 3. 任务书 §2 步骤 3（失败才最小修复）

- [x] **T16** 失败判定：**本轮未发现需要修复的新缺陷** ⇒ 不做任何最小修复、不改产品代码
  （唯一红 = 修复前基线那一轮的 `assert '积压' in (('探测超时'))`，已被 #403 的 selective 根治）
- [x] **T17** #401 已关闭、不单开重跑 —— 已确认 `#401` 无独立合并记录，无需重跑

## 4. NAV-R02 U1～U7 刷新（历史号，仅补验收证据）

- [x] **T18** 刷新 U1～U7 的退出码与候选检查记录（`verification.md` §4）
  - U1 / U2 / U3 / U4 / U5：**对应 PR #349 / #350 / #351 全部 MERGED** ⇒ 候选侧闭合
  - U6：**已闭合** —— main push run `52864739358` 跑绿（= U4/U6 的前置）
  - U7：**仍未触发** —— 近 5 轮 main push 的闸门退出码为 6/6/6/1/5，**无 exit 3** ⇒
    `NO_BASELINE_KIND` 依旧没有线上样本 ⇒ 保持未决（工具线）
- [x] **T19** 刷新候选矩阵（PR #403 / main `79c0e598` / 下一 PR 的基线 run）

## 5. CI 基线重算的必要性判断（本包只判断，不改表）

- [x] **T20** 只读复算 A 腿：当前闸门 `b8979ad2 → 79c0e598` ⇒ 命中
  `['.github/workflows/ci.yml', 'backend/alembic/versions/0235_business_object_release_publication.py']`（**与闸门报告逐字一致**）
- [x] **T21** 只读复算「下一 PR」：`79c0e598 → d9d1ffcd` ⇒ **命中集合 = ∅ ⇒ 不触发 exit 6**
- [x] **T22** 量化 `baseline.csv` 的陈旧度：46/51 `core-suite` + 630/676 `core-node` 分片列不符、6 个 unit 文件缺行；口径基点 = `f2e45d72`（567 文件）⇒ 当前 574 文件
- [x] **T23** 给出结论与重算做法（`design.md` §5.3、`verification.md` §5）—— **本包不改 `baseline.csv`**

## 6. 明确不做

- ❌ 不改生产代码 / `.github/workflows/` / `.github/ci-core-test-set.json` / `baseline.csv`
- ❌ 不写 5433
- ❌ 不代签、不自动发布、不合并、不推 main、不开 PR
- ❌ 不在 `backend/app/tests/integration/` 新增文件（会轮转分片归属）
