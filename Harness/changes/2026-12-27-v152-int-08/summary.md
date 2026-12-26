# B5 · INT-08 性能、门禁及候选恢复 · summary（V1.5.2 第 1 批）

- **包号**：V1.5.2 · INT-08（B 线 · 数据与语义 · 第 1 批 · P0）
- **分支 / 基线**：`feat/v152-b5` ← `origin/main` `31f910ee`（未 rebase/merge；未 push/开 PR/合并）
- **归档**：`Harness/changes/2026-12-27-v152-int-08/`（六件套 + `baseline-diff.csv` + `matrix.csv` + `rounds.json` + `restore.md` + `group-matrix.csv` + `evidence/` + `tools/`）
- **状态**：**部分完成 / 有明确阻塞**（C01/C03/C06/C07 通过；C02/C08 部分通过；C04/C05/C09 真实四组与冻结三轮因无四组隔离服务/远程 CI 权限阻塞；不降级、不拼轮）

## 1. 结论先行

| 项 | 结论 |
|---|---|
| 已复用 | 四组环境守卫 `scripts/ci/b03_experiment_guard.py`、B03-PG 清理、B03-MV 批量向量删除、P0-02 真实 Milvus 归属负例、B05 三轮分析器、备份恢复脚本（均为既有实现，未重写） |
| 实际修改 | 仅 `backend/app/tests/integration/test_p0_02_v13_real_milvus.py`：`test_b0102_legacy_row_without_version_is_not_published` 增可见性前置 `refreshCollection(..., waitForLoad=True)` + 显式断言缺归属行已可见（#934 根因＝Milvus Bounded 快照可见性窗口；**断言未放宽、生产语义零改动、未新增文件/节点**） |
| 基线重算 | **不需要**：`958d3513..31f910ee` 无新增/删除测试文件、核心节点差集 0/0、分片 0 轮转；#306/#307 仅既有非核心文件 +11 节点；未改 `baseline.csv`/CI 配置 |
| 并行包汇总 | 已知新增 integration 文件：`v152-d1` 未提交 `test_v15_int_07_permission_matrix.py`（1 个；合并前统一重算）；其余包/#308/#309 仅改既有文件或无 backend 测试；详见 `baseline-diff.csv` |
| Milvus 旧行负例 | #934（`05bd638d`）integration shard 0 失败 1 条（`INTEGRATION_SHARD_DONE shard=0 status=1`；9.27s；`published: True`）；#963/#964 同用例通过（8.68s/8.73s；shard 0 status=0；gate exit 0，但不同 SHA，不拼轮）；本地隔离集合 P0-02 全文件 13 passed + 旧行负例重复 5/5 passed（call ~11.5s） |
| 独立门禁差异 | cancelled→gate exit 3 `STALE_RUN`；#934 workflow failure→gate exit 1 `NEW_FAILURES`（核心集合 OK）；main `31f910ee` workflow success→gate success（`净新增 0`）；#963/#964 gate success |
| 恢复演练（0232） | 独立恢复库 57/57 PASS（含向量可检索性）；授权/撤权对账 PASS（撤销授权两库均 0 行、审计保留）；负例注入重新授予旧权限 ⇒ exit 1；重恢复 ⇒ PASS；临时恢复库已 DROP |
| 测试跳过单列 | 本地选定套件无 skip（以日志为准）；远程 main `31f910ee` run 51965449760 各 job 合计 skipped=59（unit 4 + integration 55，原样保留不写 0） |
| **是否可合并** | **是**（仅测试可见性前置 + 归档证据；零生产语义/迁移/CI 配置变更；未新增测试文件/节点） |
| **是否可联调** | **是**（守卫协议/环境指纹/拒绝样例/旧行负例/恢复对账可直接被 D1、D4、发布负责人、C1 引用） |
| **是否可验收** | **否**（C04 12 份分组记录、C05 同 SHA 三轮完整 CI、C02 全分片累计/最慢片、C08 全量恢复复跑仍缺证据 ⇒ 不代签 G1/G5） |
| **是否可启用** | **否**（不改变默认：`full` / `false` / 向量同步 `true`；新默认未批准） |

## 2. 已复用 / 实际修改 / 交付物

- **复用（未重写）**：`scripts/ci/b03_experiment_guard.py`（+ 12 单测）、`test_b03_pg_reset.py`、`test_b03_wiki_vector_delete.py`、`test_p0_02_v13_real_milvus.py`、`scripts/ci/analyze_three_rounds.py`（17 单测）、`scripts/verify_backup_restore.sh`、`seed_restore_fixture.py`。
- **实际修改**：`backend/app/tests/integration/test_p0_02_v13_real_milvus.py`（既有节点内增加可见性屏障与断言）；无生产代码/迁移/CI 配置改动。
- **新增（仅本包归档）**：`Harness/changes/2026-12-27-v152-int-08/`（含 `tools/seed_auth_revocation_fixture.sql`、`tools/restore_auth_reconcile.sh`）。
- **交付四件**：`baseline-diff.csv`、`matrix.csv`、`rounds.json`、`restore.md`（另附 `group-matrix.csv`、`evidence/remote-runs.csv`、`evidence/milvus-visibility-probe.txt`）。

## 3. 验收矩阵结果（详见 `matrix.csv` / `verification.md` §8）

- **通过**：C01（共享库/集合拒绝 exit 2，独立标识；单测+CLI）、C03（隔离集合 200 页 1 delete+1 flush/残留 0、空命中、跨域同名；本地实测）、C06（0232 恢复库 57/57 + 授权/撤权对账 + 负例注入检出）、C07（守卫拒绝与待验登记，不扩权/不写 0）。
- **部分通过**：C02（PG 真实库 24 passed / 1 环境名失败 + 小样 full 407.29ms/185 表 vs selective 86.37ms/11 表 −78.8%；全分片累计降幅/最慢片待四组）、C08（restore-check 默认 exit 0/selective exit 2；默认恢复后关键正反例本地重跑；全量恢复复跑待 C04/C05）、C09（守卫指纹/缺轮/混版拒绝通过；真实四组环境指纹待隔离资源）。
- **阻塞（待验）**：C04（ABCD/DCBA/BADC 12 份分组记录：本机仅单 PG/Milvus/Neo4j，守门拒共享）、C05（冻结候选同 SHA 连续三轮完整 CI：不 push/不触发远程 CI，仅 1 轮现存 main@31f910ee 完整结论 `rounds.json`；缺轮拒绝）。

## 4. 剩余阻塞（责任人 / 缺件 / 复跑条件）

| # | 阻塞 | 影响 | 责任人 | 复跑条件 / 命令 |
|---|---|---|---|---|
| B1 | 四组隔离服务不足（仅 1 个 PG 5434、1 个可用 Milvus 19530、1 个 Neo4j 7688；`qa-milvus-b03` 19531 为 Exited 且未擅起停） | C04/C02 全分片/C09 真实四组/C08 全量 | B5 + D 线（资源）/ CI | 准备 4 套独立 PG/Milvus/Neo4j（端口/库名见旧归档 `runbook.md` §1），保持分片算法/门槛；按 `runbook.md` §4 跑 ABCD/DCBA/BADC 共 12 份并由 `matrix` 复验 |
| B2 | 冻结候选三轮完整 CI 无权限/未冻结（不 push；镜像/依赖 digest 未固定） | C05/C09 冻结三轮、交互影响、计时开销、覆盖率 | 发布负责人 + CI | 冻结 SHA/镜像/依赖后由负责人连续触发三轮同版 CI；每轮填 `rounds.json` 并 `b03_experiment_guard.py rounds --manifest`；不得拼 #934/#963/#964/旧 `29e189eb` |
| B3 | 后端仓库级覆盖率报告未在 CI 产出（pytest 未带 `--cov`；frontend job 有 80% gate） | C02/C05 覆盖率证据 | CI 负责人 | 冻结三轮 CI 同轮产出覆盖率报告；不降低门槛 |
| B4 | 生产侧真实备份窗口/真实授权样本签署 | C06 生产面、G1/G5 签署 | D1/发布负责人 | 生产只读/受控窗口另签；本包不触碰生产、不代签 |
| B5 | 接收方（D1/D4/发布负责人）回执未收 | T07 联验闭环 | D1/D4/发布负责人 | 本分支归档推送后回执；协作方未就绪时独立验证已完成 |
| B6 | 本地 `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 失败（硬编码断言库名 `qa_metadata_test`，与包隔离库名 `qa_metadata_test_v152_b5` 不符） | 本地 PG 套件 1 failed / 24 passed | 环境约束（非本包改动） | CI 库名 `qa_metadata_test` 下该用例属通过的 shard 1；不跳过/不改断言；本地复跑用 CI 同名库或接受该 1 条环境差异单列 |

## 5. 下游接收人与回执

- **D1（INT-07）**：`matrix.csv`、`rounds.json`（缺轮拒绝）、`restore.md`（授权/撤权恢复对账）、`evidence/remote-runs.csv`（#934/#963/#964 与门禁差异）。回执：待收。
- **D4（OPS-02）**：分片耗时（main31f：3243/3528/4765/3870s，最慢 s2）、`evidence/pg-reset-samples-0232.json`、Milvus 可见性探针；生产数字 `unknown`。回执：待收。
- **发布负责人 / C1（Milvus 旧行）**：`test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published`（可见性前置修复）、`evidence/milvus-visibility-probe.txt`、#934/#963/#964 时序与失败原件。回执：待收。

## 6. 复跑条件（摘要）

```bash
# 本地自测（独占库/集；经串行锁）
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_b5' \
MILVUS_URI='http://127.0.0.1:19530' MILVUS_TEST_DB_NAME='qa_v152_b5' CI=true WIKI_VECTOR_SYNC_ENABLED=true \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_int08_experiment_guard.py app/tests/unit/test_v14_b05_three_rounds.py \
  app/tests/integration/test_b03_pg_reset.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py
# 基线差异重算（只在文件/节点变化时由 B5 统一执行；本轮不重算）
#   gen_baseline.py 既有流程见 Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py
```

> 本包未 push、未开 PR、未合并、未触碰生产；不代签 G1–G5。
