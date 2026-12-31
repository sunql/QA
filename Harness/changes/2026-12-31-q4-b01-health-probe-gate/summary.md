# Q4-B01 · 健康探测复测与合并门禁 — summary

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B01_健康探测复测与合并门禁.md`
> 来源历史号：**B03-F1**（在途复验）、**NAV-R02**（仅补验收证据）｜下游：**B04**｜旁影响：**C01**（告知范围）
> 本包**无产品改动**，只出证据。产物：本目录六件套。

## 1. 核心结论

1. **整轮 CI 通过。** main push run `52864739358`（head `79c0e598`，#403 的合并提交）**9/9 job 全绿**；
   PR #403 的 run `52788060042` **attempt 2** 同样 **9/9 全绿**。两侧都绿。
2. **独立门禁 = exit 5（NEEDS_REVIEW），且该 exit 是「修复生效」的结果，不是回归。**
   闸门报告原文：基线 run `52700568955`（head `b8979ad2`）失败 1 条 =
   `test_v15_ops_02_health_api.py::test_backlog_and_expired_lease_are_located_without_reclaiming`，
   本轮 run 失败 0 条 ⇒ **净新增 0 / 净丢失 1**。
   本包给出**六项人工确认材料**（用例仍在分片清单内并被执行、逐相 `passed`、用例总数与 skip 数未变、
   #403 未改任何采集面、核心集合未缩小）⇒ **不是「把失败藏起来」**。
   ⚠️ **最终放行裁决属人工职责，本包不代签。**
3. **分片 3 确实执行了那个测试 —— 有制品级实证行，不是「CI 绿了」。**
   CI 制品 `qa-perf-integration-52864739358-1-3` 的 `phases.jsonl` 第 3715–3717 行逐相记录
   `…::test_backlog_and_expired_lease_are_located_without_reclaiming` 的 setup/call/teardown **全 `passed`**
   （call 0.97s）；PR run attempt 2 的对应制品同样全 `passed`。
   本地按 CI 同口径复算分片归属：**144/144/143/143** 与 CI 日志的 `Shard N: … test files` **逐字一致**。
4. **真实超时仍显示超时（负面用例通过）。** 用**真实 `ACCESS EXCLUSIVE` 锁**（不是 mock）阻塞
   `document_processing_job` ⇒ `document_queue` / `background_task` 报 **`detail='探测超时'`**、`latencyMs≈5013`
   （5.0s 预算未被改软）；不碰该表的 `postgresql` / `migration` 仍 `normal`。
5. **隔离守卫通过。** `test_b03_pg_reset.py` 在**规范库名 `qa_metadata_test`** 的隔离实例上 **25 passed**（退出码 0），
   与 CI 注释所载口径一致。
6. **CI 基线重算：结论与任务书背景的假设不同 ——**
   - **「下一 PR 会因 CI 面变更判 exit 6 ⇒ 必须重算 CI 基线」不成立。**
     exit 6 的 A 腿是「基线 run 的 head → PR 派发时 main tip」的净变更；本轮之所以命中，是因为基线 run 还停在
     **修复前**的 `52700568955`。只读复算显示：基线 run 前移到 `52864739358`（head `79c0e598`）后，
     A 腿净变更只剩 1 个非 CI 面文件 ⇒ **CI 相关面命中 = ∅ ⇒ 不触发 exit 6**。闸门自己的标题即写明这一处置。
   - **但 `baseline.csv` 确实另有陈旧（与 exit 6 无关）**：其 integration 分片口径可复现于 `f2e45d72`（567 个文件），
     当前 HEAD 为 574 个 ⇒ 轮转 ⇒ **`core-suite` 46/51 行、`core-node` 630/676 行的分片列与 CI 实际分片不符**，
     另有 **6 个 unit 文件缺行**。⇒ **重算仍然必要，触发因素是「新增 integration 测试文件」，不是 #403。**
     本包**不改表**（批次末基线包的职责）。

## 2. 逐项验收登记（任务书 §6 模板）

| # | 期望 | 实际 | 状态 | 证据 |
|---|---|---|---|---|
| 1 | 取最新 head、Actions 与实际门禁 | HEAD `d9d1ffcd`（= origin/main）；#403 **MERGED**（merge `79c0e598`）；main run `52864739358` + PR run `52788060042` attempt 2 均有记录 | PASS | `verification.md` §2 |
| 2 | **最新整轮 CI 是否通过** | ✅ **9/9 全绿**（main `52864739358`；PR `52788060042` attempt 2） | PASS | `verification.md` §2.1、§2.4 |
| 3 | **独立门禁是否通过** | ❌ **exit 5（NEEDS_REVIEW）** = 净丢失 1 条（正是被修好的那条）；`core_check_exit_code=0`、核心集合 OK。**不代签**，已备人工确认材料 | **WAIT_USER** | `verification.md` §2.2、§2.3 |
| 4 | 分片 3 **确实执行**该测试 | ✅ 制品 `phases.jsonl` 第 3715–3717 行逐相 `passed`（main + PR attempt 2 两份制品） | PASS | `verification.md` §3.2 |
| 5 | 分片归属复算与 CI 一致 | ✅ 复算 144/144/143/143 = CI 日志逐字一致；该文件第 548 项 ⇒ shard 3 | PASS | `verification.md` §3.1 |
| 6 | 复测整文件 | ✅ 本地 25 passed（含 `…backlog_and_expired_lease… PASSED [52%]`）；full 25 passed / selective 25 passed | PASS | `verification.md` §1 #4–#6 |
| 7 | 复测分片（CI 侧） | ✅ shard 3 = `1373 passed, 9 skipped`；`timed out after` **0** 行（基线 9 行） | PASS | `verification.md` §3.2、§3.3 |
| 8 | 核查 `test_b03_pg_reset.py` 隔离守卫 | ✅ 规范库名隔离实例 **25 passed**；本包专用库 24 passed/1 failed（**仅**库名前置断言，详见 §6 说明） | PASS | `verification.md` §1 #2–#3、§6 |
| 9 | 比较 PG 锁等待 | ✅ 基线 9 个探针同时超 5.0s → 修复后 0；shard 3 墙钟 4802s → 2697.59s | PASS | `verification.md` §3.3 |
| 10 | 比较清理耗时 | ✅ 真实 PG/186 表：full **431.9ms** vs selective **9.1ms**（首次 166.2ms） | PASS | `verification.md` §1 #7 |
| 11 | 比较残留数据 | ✅ 两模式跑完均 **残留非空表 0 / 186** | PASS | `verification.md` §1 #7 |
| 12 | **单列真实超时反例** | ✅ 真实锁 ⇒ `detail='探测超时'`、`latencyMs=5013`；不相关探针仍 `normal` | PASS | `verification.md` §1 #8 |
| 13 | 积压与过期租约可定位且**不回收** | ✅ 用例本身断言 `rowsAfter == rowsBefore`（监控不重领任务/改租约），本地与 CI 双绿 | PASS | `verification.md` §3.2 |
| 14 | 真实超时仍显示超时 | ✅ 同 #12 | PASS | `verification.md` §1 #8 |
| 15 | 不得用取消或门禁成功替代 CI | ✅ 证据取自 **run/job 结论 + 制品原文 + 本地实跑**，无一依赖「取消」或「闸门成功」 | PASS | `verification.md` §2–§3 |
| 16 | 修复提交与对应 main 均有完整结果 | ✅ PR run attempt 2 + main push run 均 9/9 全绿（#401 已关闭，不单开重跑） | PASS | `verification.md` §2.1、§2.4 |
| 17 | 记录 PR 9 项 / Merge Gate / 人工决定 / 合并后 main 运行 | ✅ 四段齐备（人工决定段 = exit 5 的待裁决状态 + 六项确认材料） | PASS | `verification.md` §2、§2.3 |
| 18 | **NAV-R02 U1～U7 退出码与候选检查记录刷新** | ✅ U1/U2/U3/U4/U5/U6 = 已闭合；**U7 仍未触发**（近 5 轮 main 闸门退出码 6/6/6/1/5，无 exit 3） | PASS | `verification.md` §4 |
| 19 | **CI 基线重算必要性判断** | ✅ 结论：**exit 6 不需要重算**（基线 run 前移后 A 腿命中 = ∅）；**但表另有陈旧**（46/51 + 630/676 + 缺 6 个 unit 文件）⇒ **重算仍必要，触发因素是新增 integration 测试文件**。**本包不改表** | PASS | `verification.md` §5、`design.md` §5.3 |
| 20 | 失败时明确缺口 | ✅ 缺口 #23–#26 + NAV-R02 U7 已列（`verification.md` §7） | PASS | `verification.md` §7 |
| 21 | 交 B04 运行链接与失败集差异、告知 C01 受影响范围 | ✅ 运行链接见 §3；失败集差异 = 基线 {ops02 backlog} → 现 {空}；C01 受影响范围 = 无（本包零代码改动） | PASS | 本文件 §3、§4 |
| 22 | 本包不代签 / 不自动发布 / 不合并 / 不推 main | ✅ 仅本地提交，未 push、未开 PR | PASS | `tasks.md` §6、`rollback.md` |
| 23 | 不写 5433 | ✅ **全程未连 5433** | PASS | `baseline.md` §7 |

## 3. 运行链接（交 B04）

| 用途 | run / job / check |
|---|---|
| **合并后 main 整轮 CI** | run `52864739358`（head `79c0e598`，conclusion=success）｜https://github.com/sunql/QA/actions/runs/52864739358 |
| 合并后 main 的 **integration shard 3** | job `163654943779`（success，`1373 passed, 9 skipped`）｜https://github.com/sunql/QA/runs/163654943779 |
| **PR #403 的 CI（attempt 2）** | run `52788060042`（head `dba1b06a`，conclusion=success）｜https://github.com/sunql/QA/actions/runs/52788060042 |
| PR 侧 integration shard 3 | job `163438943864`（success）｜https://github.com/sunql/QA/runs/163438943864 |
| **合并后 main 的闸门（exit 5）** | check `163684396306`（= CI run 内附带的 `merge-gate / failure-set-diff`）｜https://github.com/sunql/QA/runs/163684396306 |
| 独立 merge-gate workflow run | run `52873339164`，job `163683985523`｜https://github.com/sunql/QA/actions/runs/52873339164 |
| **修复前的红（对照）** | run `52700568955`（head `b8979ad2`，conclusion=failure），shard 3 job `163098699080`｜https://github.com/sunql/QA/actions/runs/52700568955 |
| PR head 上的三轮闸门 | checks `163437039399`(1) → `163478984557`(1) → `163479583431`(5) |
| **分片 3 实证制品** | `qa-perf-integration-52864739358-1-3`、`qa-perf-integration-52788060042-2-3`（`phases.jsonl` + `files.txt`） |
| #349（NAV-07）闸门 | check `161804101468`（exit 6） |

**失败集差异**：基线 `52700568955` = **{ops02 backlog 用例}**（1 条）→ 本轮 `52864739358` = **{空}**（0 条）⇒ 差异 = **-1**（失败消失，且已由制品与本地复跑证明不是被藏起来）。

## 4. 与 C01 的受影响范围

**无。** 本包零代码改动、零数据写入（5433 未连、5434 仅测试库清理）、
未改 `.github/` 与判据文件 ⇒ **C01 不需要因本包重跑任何东西**。
仅需知悉：**main tip `d9d1ffcd` 目前没有对应的 CI run**（缺口 #25），
若 C01 的回归以 main tip 为基线，请以 `79c0e598` 的 run `52864739358` 为准。

## 5. 缺口 / 待下游

| 编号 | 内容 | 责任 |
|---|---|---|
| **#23** | merge-gate exit 5（净丢失 1 条）的**最终人工裁决** —— 本包只提供六项确认材料，**不代签** | 主控 / D09 |
| **#24** | `baseline.csv` 陈旧（`core-suite` 46/51、`core-node` 630/676 分片列不符；缺 6 个 unit 文件）⇒ 需在批次末做**第十八次重算**（`tools/gen_baseline.py`，判据文件 `.github/ci-core-test-set.json` 仍由基线包统一入集） | 基线包（B04 锁 K 后） |
| **#25** | `main` tip `d9d1ffcd` **无 CI run**（`check-runs` 为空、`run list` 最新仍是 `52864739358`）⇒ main tip 当前无 CI 证据 | 主控 |
| **#26** | 本地 Python **3.12** vs CI **3.13**（结论一致，差异未消除） | 记录项 |
| **NAV-R02 U7** | `NO_BASELINE_KIND` 仍无线上样本（近 5 轮 main 闸门退出码 6/6/6/1/5，无 exit 3） | 工具线 |

## 6. 诚实记录：一个失败项

`test_b03_pg_reset.py::test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 在本包**专用库**
（`qa_metadata_test_q4b01`）上**失败**（24 passed / 1 failed，退出码 1）——
该用例自己写死了 `assert current_database() == "qa_metadata_test"`，库名带 `_q4b01` 后缀 ⇒ 前置条件不成立。
为复现 CI 的**规范库名**口径，另起一次性隔离实例（`localhost:5435/qa_metadata_test`）重跑同一文件 ⇒ **25 passed**。
**这不是产品缺陷，也不是 #403 引入的回归**；两层结果都已记录（`verification.md` §1 #2–#3、§6）。

## 7. 回退

本包无产品改动 ⇒ 回退 = 撤掉本目录（`git revert <本包 SHA>`）。
一次性隔离容器 `q4b01-pg-iso` 用完即删。详见 `rollback.md`。

## 8. 提交记录

| SHA | 内容 |
|---|---|
| （本包） | `docs(q4-b01): 健康探测复测与合并门禁证据` —— 仅新增 `Harness/changes/2026-12-31-q4-b01-health-probe-gate/` 六件套 |

**未 push、未开 PR、未合并、未发布**（由主控统一处理）。
