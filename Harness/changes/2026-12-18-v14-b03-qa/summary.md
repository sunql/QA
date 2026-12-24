# B03-QA 统一性能对照与合并评审（进行中）

## 当前状态摘要

- **B03-PG（PR #248）**：分支已 rebase 到最新 `origin/main` `12077da8` 并推送（head `c9455aca`，修正 CI shard 0 误伤后台读任务的预检）；新增夹具风险加固与 `ci-surface-ruling.md`，最新 CI 已排队；`merge-gate` 因修改 `backend/app/tests/_pg_support.py` 触发 `CI_SURFACE_CHANGED`，需人工书面豁免。
- **B03-MV（PR #249）**：分支已 rebase 到 `12077da8` 并推送（head `17a587ef`；含 `d0ce9c3a` flush 超时分块核验、`6c032ae3` 只读脚本修复、`ci-surface-ruling.md`）；最新 CI 已排队；`merge-gate` 因修改 `backend/app/config.py` 触发 `CI_SURFACE_CHANGED`，需人工书面豁免。
- **B03-QA**：PR #246 已合并（`b1c0e5a7`）。已冻结最终组合候选与清单，完成本地四分片 **Round 1 A/B/C/D 全量 2×2 对照**、3 轮 26 用例小样、D→C→B→A 回退演练与只读孤儿对账联调。**Round 2/3 全分片三轮尚未跑完**（单机资源约束；按任务书资源不足条款如实登记，不宣称完成三轮中位数）。
- **默认值**：两项优化均保持关闭（`QA_TEST_PG_RESET=full` / `WIKI_BATCH_VECTOR_DELETE_ENABLED=false`）；未合并 main，未修改 `ci.yml`，未操作生产。

## 2026-12-19 main 推进到 `12077da8` 后的影响（重要）

- `origin/main` 从 `85d10606` 前进 7 个提交到 `12077da8`，包含：C02 `e6aec41b`（实际改 `backend/app/services/wiki_import_service.py` 删除重复 `syncPagesBestEffort`，并 +3 集成测试）、B01（+2 集成测试 +1 支持文件）、C03（+1 集成测试）、测试规范基线纪律与两次 baseline 重算。当前 `baseline.csv` 为 1319 行（1318 条数据）；main 集成测试文件 494 个。
- **C02 冲突面核查**：C02 未修改 `wiki_page_service.py` / `milvus_*`；#249 rebase 到 `12077da8` **零冲突**，语义无叠加。rebase 后本地：`ruff` 通过，MV 相关套件（含 C02 测试与 B01 publish recovery）103 passed / 7 skipped（7 skipped 为 B01 真实 embedding 外部待验）。
- **PG 夹具加固**：新增跨 schema 入向 FK 终止检测、同库活动会话/prepared transaction 预检拒绝、`RESTART IDENTITY CASCADE` 显式断言、实际行数 vs `reltuples` 守卫；rebase 后 full/shadow/selective 各 **48 passed**。
- **基线重算更正**：**#248 与 #249 各新增 1 个 integration 测试文件**（合计 +2，合并后 496 个）。按 `Harness/rules/测试规范.md`，应在两者都合并后统一重算一次 `baseline.csv`；D07 台账中“#248 未新增 integration 文件”为笔误，不应按“仅 #249 触发”处理。
- **QA 数据有效性声明**：本文件下方的全分片 Round 1 A/B/C/D 与 Round 2 D/C/B 结果均基于 pre-rebase 候选 `c3c7bd0e`（基线 `85d10606`、490 文件），在 main 前进到 `12077da8`、新增 6 个集成文件并改动 `wiki_import_service.py` 后，**只能作为方向性证据，不能用于最终启用/合并裁决**。需要在 `12077da8 + c9455aca + 17a587ef` 的组合候选（496 文件）上重建清单并重跑三轮全分片对照。Round 2 B 另有 1 个 600s 超时失败（`test_v13_a02_p101_contracts.py::TestV1304LegacySwitchOff...`）与 Neo4j 不可达跳过，属本地共享栈负载问题，也需在新候选上复核。
- **merge-gate exit 6**：两个 PR 分别修改 `_pg_support.py`（#248）与 `config.py`（#249），均已补 `ci-surface-ruling.md` 并在 PR 评论中给出书面裁决材料；需维护者/bypass 账号确认。
- **新组合候选已冻结**：`qa/v14-b03-final-r2` @ `c0d73a13`（`12077da8 + c9455aca + 17a587ef`，零冲突），集成清单 **496 文件**（四分片 124/124/124/124），节点 1219/1244/1321/1094（共 4878）；清单位于 `full-r2/manifest/`，SHA256 18 项全部校验通过。运行器已支持 `B03_QA_DIR=.../full-r2`。

## 前置状态与冻结基线

- PR #246（B05 三轮复算与归因）已合并，合并后主干 `b1c0e5a7`；本轮数据采集时的基底为 `85d10606`；当前 `origin/main` 已前进到 `12077da8`（见上方影响说明）。
- Q1 基线冻结于 `baseline/`：`ca419a56` 的 482 个集成文件清单与 SHA256、工具链指纹、SDK/主机信息。
- pre-rebase 组合候选：`qa/v14-b03-final` @ `c3c7bd0e`（`85d10606` + PG `36845dff` + MV `7152a980`；仅本地评估，未推送、未合并）。
- 冻结集成清单（pre-rebase）：**490 个文件**，四分片 123/123/122/122（`full/manifest/`）；节点数 1214/1278/1139/1208，共 4839。新候选（`12077da8 + c9455aca + 17a587ef`）为 496 个文件，需重新冻结。

## 本地实验环境与口径

- 4 套独立分片栈：4 个 PG 容器（5437–5440，库名均为 `qa_metadata_test`）、4 个 Neo4j（17688–17691）、4 个 MinIO（9002–9005，CI 同款镜像）、Milvus v2.4.6（19531，挂载 5 QPS flush 配额）下 4 个独立逻辑库 `qa_test_b03_s0..s3`。
- 约束说明：本地 32GB 主机无法为 4 个分片各起一个 Milvus 容器（且测试守卫只允许端口 19531），因此四分片共享同一 Milvus 服务进程但使用独立逻辑库/集合；这与 CI 的每分片独立 Milvus 存在资源争用差异，绝对耗时仅用于本地相对对照，不冒充标准 CI 结果。
- 每分片命令与 `ci.yml` 一致：`pytest <shard files> -q -p no:randomly -p ci_phase_times --durations=50 --durations-min=1`，输出 CI 目录结构；`full/run_full_shard.sh` 可复跑。

## 全分片 Round 1（pre-rebase 组合候选 `c3c7bd0e`，490 文件；仅方向性证据）

| 组 | PG | Wiki | job_sum_s（4 片合计） | pytest_sum_s | 最慢分片(s) | PG reset(s) | PG probe/lock(s) | Milvus flush 次数/耗时(s) | passed/failed/skipped |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | full | false | 9404.973 | 9352.544 | 2611.179 | 4699.643 | 0.789 / 0.495 | 988 / 966.412 | 4808 / 0 / 31 |
| B | selective | false | 5936.090 | 5884.557 | 1761.019 | 1284.109 | 243.437 / 20.045 | 988 / 952.054 | 4807 / 1 / 31 |
| C | full | true | 9290.103 | 9235.470 | 2473.689 | 4628.671 | 0.773 / 0.494 | 782 / 861.768 | 4808 / 0 / 31 |
| D | selective | true | 5554.167 | 5502.744 | 1596.504 | 1290.332 | 245.024 / 20.233 | 782 / 854.019 | 4808 / 0 / 31 |

### Round 1 归因

- **PG 累计执行器收益（B vs A）**：`job_sum` 下降 **36.88%**（9404.973 → 5936.090s），`pytest_sum` 下降 **37.08%**；`pg.truncate` 下降 **72.68%**（4699.643 → 1284.109s）；探测+锁开销合计 263.482s，净收益仍远超 15% 门槛。
- **最慢分片**：2611.179 → 1761.019s，下降 **32.56%**（不退化）；但 B 组偏斜 18.67% 高于 A 组 11.06%，主要来自 B shard 1 的一次约 5 分钟 Milvus `Collection.load` 等待（faulthandler 仅打印不中断）。
- **Wiki 单因子（C vs A / D vs B）**：C 累计执行器 9290.103s（相对 A **-1.22%**），原因是全套件中 200 页重 flush 用例只占约 1.7%，但 200 页请求本身由 200 次 flush/163.155s 降到 1 次/1.617s，flush 总数 988→782，flush 累计耗时 **-10.83%**；在 PG selective 底座上（D vs B）累计执行器 **-6.43%**、flush 耗时 **-10.30%**。
- **组合收益（D vs A / D vs B）**：D 累计执行器 5554.167s，相对 A 下降 **40.94%**，相对 B 再下降 **6.43%**；最慢分片 1596.504s（较 A **-38.86%**）；200 页用例实测 **1 次 delete + 1 次 flush（0.51s），call 1.355s**（A 为 200 次、163.155s）；D 组 4808 passed / 0 failed / 31 skipped，偏斜 14.98%。Milvus flush 总数 988→782，flush 累计 952.054 → 854.019s（D vs B **-10.30%**）。
- **2×2 交互核对**：PG 效应在 Wiki 关（B vs A）为 -36.88%，在 Wiki 开（D vs C）为 -40.21%；Wiki 效应在 PG 关（C vs A）为 -1.22%，在 PG 开（D vs B）为 -6.43%；两项优化方向一致，组合未掩盖单项收益。绝对耗时为本地共享 Milvus 诊断值，不是标准 CI 三轮中位数。
- **B 组唯一失败**：`test_p0_07_acceptance.py::test_c03_t06_lost_notification_under_5s`（worker `listen` 子进程提前退出，stderr 为空）。同环境无并发单独复跑 **1 passed（33.22s）**，判定为共享资源/并发负载下的偶发抖动；原失败保留在 `runs.csv`（`failed=1`、`exit_code=1`），未写零。
- **200 页批量删除**：A/B（`WIKI_BATCH_VECTOR_DELETE_ENABLED=false`）均 200 次 delete + 200 次 flush（flush 约 101.7–101.9s，call 约 163s）；C/D（`true`）1 次 delete + 1 次 flush（0.51s，call 1.617s / 1.355s）。

## 3 轮 A/B/C/D 小样（组合候选 `789ae718`，每轮 26 用例）

3 轮 × 4 组共 12 次运行全部 `exit_code=0`、零失败。该小样早于 D09 rebase 与 `_verifyPendingChunks` 分块修复，仅作 Wiki/组合方向性证据。

| 组 | PG | Wiki | 墙钟中位数(s) | pytest 中位数(s) | pg.truncate 中位数(s) | flush 次数 | flush 中位数(s) |
|---|---|---|---:|---:|---:|---:|---:|
| A | full | false | 322.909 | 320.690 | 11.609 | 261 | 163.628 |
| B | selective | false | 314.987 | 312.832 | 6.824 | 261 | 162.370 |
| C | full | true | 156.691 | 154.464 | 11.726 | 62 | 62.897 |
| D | selective | true | 149.986 | 147.770 | 6.573 | 62 | 60.899 |

- PG 清理：B vs A **-41.22%**，D vs C **-43.95%**。
- Wiki 合并 flush：C vs A 耗时 **-61.56%**，D vs B **-62.49%**；200 页用例在 `flag=true` 下 <2.97s（基线 163.71s）。
- 组合：D vs A 墙钟 **-53.55%**，方向一致、无互相掩盖。

## 回退演练（Q5）

- D（selective/true）→ C（full/true）→ B（selective/false）→ A（full/false），每步新进程并核对有效开关：四状态各 **19/19 passed**（约 83–88s/状态）。
- 只读孤儿对账脚本在真实 PG/Milvus 测试库跑通（修复后 rc=0，输出分类，不执行 delete/flush/drop）；修复了 `audit_log.created_at` 列名与 `collectVectorPageIds` 同步调用两个真实缺陷（见 PR #249 `6c032ae3`）。

## 判定与未完成项

1. **B03-PG**：本地 Round 1 A/B/C/D 全分片满足“累计执行器下降≥15%（B vs A -36.88%；D vs C -40.21%）且最慢分片不退化”；待补 Round 2/3 与标准 CI 原生四分片确认后再评审默认启用。
2. **B03-MV**：Round 1 C/D 全分片实测 200 页 200→1、flush 988→782、请求耗时 163.155s→1.617s/1.355s；小样 3 轮方向一致；M3.3 检索保护与 MV01–MV08 通过、覆盖率 98%；待补 Round 2/3 后正式判定启用。
3. **可合入**：两个 PR 测试检查 9/9 通过、代码与归档可评审；`merge-gate` 的 `CI_SURFACE_CHANGED` 需人工确认/豁免；保持 draft，不自动合并。
4. **可发布**：不在本专项，由 D07 按生产门禁核验。
5. **未完成清单**：Round 2/3 全分片（建议 DCBA / BADC 交错）、标准 CI 全分片三轮、D07 生产门禁。下一条命令：`bash Harness/changes/2026-12-18-v14-b03-qa/full/run_full_shard.sh 2 D`（随后 `2 C/B/A`、`3 B/A/D/C`）。
