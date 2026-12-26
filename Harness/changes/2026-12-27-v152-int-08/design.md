# B5 · INT-08 性能、门禁及候选恢复 · design

## 1. 范围与交接契约

本包不新增业务功能、不改 API/权限/审计语义、不改迁移、不改 CI 分片算法/超时/门槛。交付四类可机读证据（协议版本 `v1.5.2-int08.1`）：

| 文件 | 用途 | 主要消费者 |
|---|---|---|
| `baseline-diff.csv` | #305 以来基线差异（文件/节点/分片轮转/并行包已知新增 integration 文件） | B5 汇总、合并负责人、CI 基线重算 |
| `matrix.csv` | C01–C09 验收矩阵（处置、输入、必须断言、结论、证据、阻塞/复跑条件） | D1（G1）、D4、发布负责人 |
| `rounds.json` | 冻结候选三轮清单（实际只有 main@31f910ee 1 轮完整 CI；缺轮标 `complete=false`，守卫拒绝拼接） | 发布负责人、D1、D4 |
| `restore.md` | 0232 恢复演练：执行前/拒绝时/恢复后记录 + 授权/撤权对账 | D1、发布负责人 |
| `evidence/` | SHA/环境/角色/开关/命令/输入摘要/预期/实际/退出码/原始日志 | 复核方 |

**独立门禁与本包自测分开记**：`merge-gate / failure-set-diff` 与 `check_core_test_set` 的远程结论记在 `evidence/remote-runs.csv` 与 `verification.md`；本地 pytest/守卫只作本包自测，不冒充独立门禁。

## 2. T01/T02 盘点与差异

- **不重算基线**：`958d3513..31f910ee` 无新增测试文件、无核心节点变化、分片 0 轮转（逐项见 `baseline-diff.csv` 与 `evidence/core-collect.txt`）。
- **#305 后实际变化**：仅 #306/#307 在 3 个既有非核心测试文件追加 11 个节点（7 个 integration + 1 个 integration + 3 个 unit），不改变 `baseline.csv` 行。
- **并行包**：`v152-d1` 未提交新增 `test_v15_int_07_permission_matrix.py` 1 个 integration 文件 ⇒ 合并前由 B5 统一重算（模拟：索引 517 插入后 33 个非核心文件轮转，core 行不变）；其它包当前仅改既有文件。
- **协议与拒绝样例**：`b03_experiment_guard.py` 的 `group/matrix/rounds/restore-check` 子命令输出 JSON 契约与 `拒绝：...`（退出码 2）。证据在 `evidence/guard/`。

## 3. 四组设计（C01/C09）

| 组 | `QA_TEST_PG_RESET` | `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `WIKI_VECTOR_SYNC_ENABLED` | 角色 |
|---|---|---|---|---|
| A | `full` | `false` | `true`（强制） | 原始对照 |
| B | `selective` | `false` | `true` | 单看 PG 清理 |
| C | `full` | `true` | `true` | 单看 Wiki 向量合并删除 |
| D | `selective` | `true` | `true` | 组合 / 交互 |

守卫约束：每组仅批准变量可不同；四组 PG 库/服务、Milvus 逻辑库/集合/服务、Neo4j 服务必须互不共享；`runtimeFingerprint` 与可选 `imageDigest` 必须一致；输出脱敏独立 `environmentId`（不含账号/口令/连接串）。

- **真实四组**：本机只有 1 个 PG 实例（5434）、1 个可用 Milvus（19530）、1 个 Neo4j 测试实例（7688）⇒ 四组共享时守卫必须拒绝（C01 负例已实测）。**因此 C04 的 12 份分组记录保持阻塞**，不伪造。
- **隔离判定（C09）**：本轮用 `group` 生成两组快照：共享本机资源的 A–D 快照（被 `matrix` 拒绝）；以及端口/库名互异的四组合成快照（`matrix` exit 0、`runtimeFingerprint` 相同、仅批准开关不同、4 个独立标识）。后者只能证明守卫协议，不冒充真实四组运行。
- **交错顺序**：ABCD、DCBA、BADC（共 12 份分组记录）需四个独立服务；执行入口与记录列沿用旧归档 `runbook.md` §4 与 `tools/run_b03_group.sh`，本轮不修改。

## 4. Milvus 旧行负例（#934 / C03 / C1 联调输入）

- **既有负例**：`backend/app/tests/integration/test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published`（integration shard 0，索引 340）。
- **远程证据核对**：
  - #934（run 51478835728，main push `05bd638d`）：integration shard 0 失败 1 条（该用例），shard 结束标记 `INTEGRATION_SHARD_DONE shard=0 status=1`，调用耗时 9.27s；独立门禁失败 `NEW_FAILURES`（基线 run 51377385311 失败 0，净新增 1），核心集合检查 `OK`（该套件不在 core 集合）。失败形态：`AssertionError: {'state': 'VERIFIED', 'published': True, ...}`。
  - #963（run 51889771764，PR `f0b33a5d`）同用例调用 8.68s，shard 0 `1339 passed / 16 skipped` 全绿、gate exit 0（#964 为 `1340 passed / 16 skipped`）；#964（run 51890508331，PR `8ce1021c`）8.73s 全绿、gate exit 0。
- **根因分析（代码路径）**：用例先 `_writeRun` 写入版本 B 的 3 行（`insertDocumentChunksV2` = delete+insert+flush），再用同一 `vector_id` 重写为「第 1 行 `version_id=0`」。`_reconcileForPublish` 的查询走 collection 默认 **Bounded** 一致性；若查询命中重写前的快照，3 行仍是版本 B ⇒ 条数/chunk_id 集合/归属全部「匹配」⇒ 误判 `VERIFIED` 并 `published=True`（即 #934 失败形态）。仓库既有实测（`test_milvus_refresh_collection.py`、`milvus_client.py` 注释）记录：`consistency_level="Strong"`/`flush()` 不能保证 delete 后的即时可见，**唯一**已证明机制是 `refreshCollection`（release+load+wait）。
- **本地复核**：`evidence/milvus-visibility-probe.txt`（独立逻辑库 `qa_v152_b5_probe` 重复 8 次：默认与 Strong 查询均立即看到 `[0,5,5]`，本地空闲实例 0/8 复现；CI 负载下才出现 Bounded 快照滞后）。
- **最小修复（若本轮采纳，见 verification §Milvus 修复）**：只修用例的**可见性前提**（写入后调用仓库既有 `refreshCollection(..., waitForLoad=True)` 再断言发布被拒），不放宽任何断言（仍断言 `published=False`、状态 `WRITTEN`、错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH`、旧版本指针不变）。生产发布链不因测试改写同一 `vector_id`（生产每次新 `index_run_id`；旧快照条数 0 ⇒ 走既有 3 次退避重查），本轮不改生产语义；若判定为上游 Milvus 可见性缺陷，则按「上游缺陷只交复现与消费端契约测试」登记。
- **旧版仍有效**：`_assertBlocked` 断言 `pointerBefore=runA` 不变；同模块 `test_b0103_four_states_through_real_read_path` / `test_b0103_old_version_high_similarity_does_not_override` 覆盖旧版仍交付。

## 5. 冻结三轮与门禁差异（C05 / C09）

- **协议**：`rounds --manifest` 要求恰好轮 1/2/3、`complete=true`、`sha`/`runtimeFingerprint`/`manifestSha256`/`switchFingerprint` 与可选 `imageDigest` 三轮一致；缺轮/重复/未完成/混版一律退出码 2，失败/跳过/退出码原样保留（`failuresPreserved=true`）。
- **本轮实际**：`rounds.json` 仅含 1 轮真实完整 CI（main push run 51965449760，sha `31f910ee`，全部 8 分片带完成标记 status=0，独立门禁 success）；轮 2/3 标 `complete=false`。守卫对该清单退出码 2（拒绝拼轮）；混入 #934 `05bd638d` 的拼接样例也被拒（不同 SHA）。合成三轮同版仅用于协议正例（文件名标注 protocol-only，**不是外部证据**）。
- **门禁与工作流结论差异**（`evidence/remote-runs.csv`）：
  - 工作流 `cancelled` → 独立门禁 `failure`（exit 3，`STALE_RUN`/cancelled job 不可用）：如 main push `cee36030` 被下一次 push 取消（run 51965417927 → gate 51965472759），PR #308 旧 head `c8bfceac`（run 51971675504 → gate 51979302554）。
  - 工作流 `success` → 独立门禁 `failure`（exit 1，`NEW_FAILURES`）：#934（run 51478835728 → check-run 159125366584）。
  - 工作流 `success` → 独立门禁 `success`：main `31f910ee`（run 51965449760 → gate 51975356792）、#963/#964、#309。
  - 结论：门禁的 fail-closed 行为符合设计；工作流绿不等于门禁绿（#934），`cancelled` 的 run 不可作基线/轮次。

## 6. 恢复演练（C06 / C08）

- 独立恢复库 `qa_metadata_test_v152_b5_restore`（源库只读备份；`scripts/verify_backup_restore.sh` + 本包 `tools/restore_auth_reconcile.sh`）。
- 夹具：`seed_restore_fixture.py`（会话归属/证据链/文档发布指针/向量）＋ `tools/seed_auth_revocation_fixture.sql`（活动授权 + 两次撤权：删除授权行 + 不可变 `audit_log` DELETE `outbox_id=990501/990502`）。
- 记录三段：**执行前**（`evidence/restore/before-source.txt`）、**拒绝时**（负例注入：恢复库重新授予已撤销权限 ⇒ 对账 exit 1，`auth-reconcile-negative-regrant.*`）、**恢复后**（重跑备份恢复 + 对账 exit 0；`verify-backup-restore-0232-*.csv/log`、`auth-reconcile-*.csv/log`）。

## 7. 风险与不做的事

- 不 push / 不触发远程 CI / 不开 PR / 不合并 / 不碰生产；不擅起停容器；不改 `baseline.csv`/CI 配置/核心集合。
- 缺四组隔离环境与远程 CI 权限 ⇒ C04/C05 保持待验（阻塞），不降级、不写 0、不拼历史轮次（#934/#963/#964/旧 `29e189eb` 仅作诊断）。
