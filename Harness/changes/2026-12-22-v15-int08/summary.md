# INT-08 · B03-QA 性能归因与发布恢复 · summary

- **包号**：V1.5.1 · INT-08（B 线 · 数据与语义 · 第 1 批）
- **分支 / 基线**：`feat/v15-int08` ← `c3acbdc1`（`origin/main`）；代码提交 `3150e6d7`（归档随后提交）
- **状态**：**部分完成 / 有明确阻塞**（既有结果核对 + 环境守卫 + 小样实测 + 运行手册/记录表 + 部分恢复到账已交付；四组全分片三轮与冻结三轮完整 CI 因无四组隔离服务/远程 CI 权限未跑）
- **归档**：`Harness/changes/2026-12-22-v15-int08/`
  （六件套 `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`，
  `runs.csv` + `runs_template.csv` + `runbook.md` + `tools/` + `evidence/`）

## 1. 结论先行

| 项 | 结论 |
|---|---|
| 复用 | B03-PG `69b36a5b`（#248）与 B03-MV `178f33e0`（#249）已在 main，默认保守（`QA_TEST_PG_RESET=full` / `WIKI_BATCH_VECTOR_DELETE_ENABLED=false` / `WIKI_VECTOR_SYNC_ENABLED=true`）直接复用，未重写；#279 `pymilvus 2.4.15` 本轮真实 Milvus 复验可用 |
| 新增差异 | ① `scripts/ci/b03_experiment_guard.py`（四组 A/B/C/D 开关校验、共享库/集合拒绝、独立脱敏环境标识、冻结三轮同版/缺轮/混版拒绝、恢复默认检查）+ 12 个单测；② 跨域同名真实向量用例；③ MV02[200] 真实残留断言与计数输出；④ 运行手册/单组驱动脚本/记录表 |
| 小样实测 | PG 稀疏态 full 中位 **372.89ms/170 表** vs selective **118.92ms/11 表**（**−68.1%**，5 轮）；Wiki 200 页真实 Milvus **delete=1 / flush=1 / 1.593s / 残留 0**；10 页开关交替 **9.958s → 1.700s（−82.9%）**；定向回归 **45 passed / 109.36s / exit 0** |
| 四组对照 | **未完成全量**：`ABCD` / `DCBA` / `BADC` 共 12 份分组记录未产出（阻塞）；D 交互未测；只交单组/小样与守卫 |
| 冻结三轮 CI | **未跑**：无 CI 触发权限、候选未冻结、镜像/依赖 digest 未固定（阻塞）；校验守卫与 `rounds.json` 模板已交付 |
| 迁移恢复 | 测试库 0225 备份→恢复对账：源=恢复 `0225`，**53 PASS / 3 SKIP / 1 FAIL**（FAIL = P-01 空发布指针夹具，不是两侧不一致）；授权/撤权与完整恢复仍阻塞 |
| **是否可合入** | **是**（默认保守、不改业务行为；新增 1 unit 文件 + 既有 integration 文件 +1 节点 ⇒ 需统一重算 CI 基线；未改 `baseline.csv`/分片/超时/迁移） |
| **是否可启用** | **否**（四组全量与冻结三轮未取证 ⇒ 保持 `full` / `false`，不启用新默认） |
| **是否可发布** | **不涉及生产发布**；生产侧数字 `unknown`，由 D07/发布负责人另门禁 |

## 2. 四组对照进展（A/B/C/D）

| 组 | 配置 | 已完成 | 未完成 |
|---|---|---|---|
| A | `full` / 关 | PG 小样（5 轮）+ 真实 PG 定向回归（默认环境） | 全分片三轮 |
| B | `selective` / 关 | 同库交替小样（真实 PG）+ selective 路径定向覆盖 | 全分片三轮 |
| C | `full` / 开 | Wiki 真实 Milvus 小样（200 页、空命中、跨域同名、10 页交替）+ 环境快照 | 全分片三轮 |
| D | `selective` / 开 | 环境守卫接受 D 快照并输出独立环境标识 | 组合小样与全分片三轮均未跑（阻塞） |

- 明确未完成：全分片累计执行器降幅 ≥15% 与最慢片中位数、D 对 B/C 交互、计时开销 ≤3%、仓库整体覆盖率 ≥80%、核心节点/独立门禁。
- **不得**把本小样或历史 `29e189eb` 三轮当作本轮全量/冻结验收；历史旧三轮仅诊断。

## 3. 既有结果核对与关键发现

- 复用证据：`2026-12-18-v14-b03-pg/`（49 passed；PG01–PG08）、`2026-12-18-v14-b03-mv/`（95 passed；MV01–MV08；200 页 163.71s→<2.97s）、
  `2026-12-16-v13-b03-ci-performance/`（采集插件/汇总器）、`2026-12-17-v13-three-round-g1/`（旧 SHA，禁止拼轮）。
- 真实开关名核对：`QA_TEST_PG_RESET`（默认 full）、`WIKI_BATCH_VECTOR_DELETE_ENABLED`（默认 false，总开关 `WIKI_VECTOR_SYNC_ENABLED` 默认 true 优先）。
- 迁移头 `0225 (head)` 单头；`git diff --check` 干净；ruff 全通过。
- **Milvus 实例损坏发现**：原 `qa-milvus-b03`（2 天前退出遗留）启动后 QueryCoord 无限 `create channel task ... from=-1`，
  `Collection.load()` 挂死；按隔离实例重置流程（停止并重命名旧容器 `qa-milvus-b03-old`，同镜像/配置新建干净 `qa-milvus-b03`）后正常
  （`ensure+load 1.142s`、`insert+flush 3.035s`）。挂死首跑（exit 143）不采信，已重跑得到 45 passed。

## 4. 小样实测命令与真实数字

- PG 小样：`backend/.venv/bin/python Harness/changes/2026-12-22-v15-int08/tools/measure_pg_reset.py`
  → `evidence/pg-reset-samples.json`：full 中位 372.89ms/170 表；selective 中位 118.92ms/11 表
  （probe 42.57ms / lock 2.8ms / truncate 24.57ms），单次 **−68.1%**（微基准，非全分片累计）。
- 定向回归（经 `python3 /tmp/qa_pytest_lock.py`）：**45 passed, 1 warning in 109.36s, exit 0**
  → `evidence/pytest-targeted.log`：
  - `MV02[200]` 真实 Milvus：`delete=1 flush=1 elapsed_sec=1.593`，refresh 后目标残留 0；
  - `MV08` 10 页：`batchFlag=False 9.958s` → `True 1.700s`（−82.9%）；
  - MV01 空命中/全缺失、MV04 多 chunk/保留页、新增跨域同名（9.03s call）全部 passed；
  - PG 定向 9 用例、守卫 12 单测、B05 三轮分析器 17 单测全部 passed。
- 迁移恢复小样：`scripts/verify_backup_restore.sh ... qa_metadata_test_v151b_restore .../restore-check-0225.csv`
  → exit 1（53 PASS / 3 SKIP / 1 FAIL=P-01 空指针夹具）；dump 515,510 字节，版本 0225=0225；临时恢复库已 DROP。
- 守卫 CLI：四组共享本机库 `matrix` exit 2 `拒绝：不同组共用 PG 库（pgIdentity）：A,B,C,D`；
  合成隔离四组 exit 0（四个独立环境标识）；`restore-check` 默认通过，`selective` exit 2。
  证据：`evidence/group-snapshots/`、`evidence/matrix-shared-refusal.err`、`evidence/matrix-isolated-synthetic-accept.json`、
  `evidence/restore-check-*.json`、`evidence/ruff.log`。

## 5. 验收矩阵结果

见 `verification.md` §8（C01–C09）：
- 通过：C01（隔离守卫）、C03（小样 200 页 1 delete+1 flush/残留 0/跨域同名）、C07（拒绝与待验不写 0）、C08（默认值本地恢复）；
- 部分：C02（PG 小样通过，全分片指标阻塞）、C06（0225 测试库恢复对账部分）、C09（守卫逻辑通过，真实四组阻塞）；
- 阻塞：C04（12 份分组记录）、C05（冻结三轮完整 CI）。

## 6. 真实阻塞（责任人 / 缺件 / 复跑条件）

| # | 阻塞 | 影响 | 责任人 | 复跑条件 / 命令 |
|---|---|---|---|---|
| B1 | 四组隔离服务不足且无远程 runner 调度权限（本机仅 1 个隔离 Milvus + 1 个本线 PG 库） | C04 / T05 12 份分组记录、全分片 A/B/C/D 对照无法执行 | B 线 INT-08 主责 + D 线（CI/OPS-02） | 准备 4 套独立 PG/Milvus/Neo4j（示例端口/库名见 `runbook.md` §1）并获准 4 分片运行；按 `runbook.md` §4 执行 |
| B2 | 冻结候选三轮完整 CI 无权限；候选/镜像/依赖 digest 未冻结 | C05 / T06 三轮同版、覆盖率 ≥80%、核心节点与独立门禁无法取证；INT-07 无候选三轮可引用 | CI/发布负责人（D07 复核） | 冻结候选 SHA、固定 `uv.lock`/镜像 digest（`B03_DEPENDENCY_LOCK_SHA256`/`B03_IMAGE_DIGEST`）、获准 `gh run rerun` 三轮；每轮填 `rounds.json` 后 `python3 scripts/ci/b03_experiment_guard.py rounds --manifest ...` |
| B3 | 迁移 0225 恢复后授权/撤权与完整恢复窗口未取证（本包只在测试库做空夹具小样） | C06 / T07 不可签；历史 `0216` 57/57 不可替代 | D 线 D07 + 发布负责人 | 独立可销毁恢复实例 + 授权/撤权样本；按 `runbook.md` §6 备份→恢复→`alembic current`→对账；禁止生产演练 |
| B4 | 全量恢复后关键正反例重跑未执行 | C08 / T08 全量恢复证据缺 | B 线 INT-08 | B1–B3 解除后执行 `runbook.md` §6 并回填 `verification.md` |
| B5 | 仓库整体覆盖率 ≥80% 无全量报告（本轮仅定向测试） | 覆盖率门禁未取证 | CI 负责人 | 与 B2 同轮 CI 产出覆盖率报告 |

## 7. 交接与回退

- **INT-07**：本包无候选冻结三轮结果（B2 阻塞）；不得引用旧 SHA `29e189eb` 归档；冻结后按 `runbook.md` §5 产出并校验后交接。
- **OPS-02**：性能原始数据见 `evidence/pg-reset-samples.json` 与 `evidence/pytest-targeted.log`（含 `MV02_COUNTS`/`MV08_SAMPLE`）；四组全量待 B1/B2；生产数字 `unknown`。
- **D07 / 验收**：建议保持默认 `full` / `false`；默认值恢复契约见 `rollback.md`，回退不自动修复历史向量残留（只读 `scripts/audit_wiki_vector_orphans.py`，不盲目重删）。
- **本包未 push、未开 PR、未合并、未触碰生产**；不代签 G1–G5。

## 8. 变更文件与基线声明

- 代码提交 `3150e6d7`：
  - 新增 `scripts/ci/b03_experiment_guard.py`
  - 新增 `backend/app/tests/unit/test_v15_int08_experiment_guard.py`
  - 修改 `backend/app/tests/integration/test_b03_wiki_vector_delete.py`（+1 节点，未新增 integration 文件）
- 归档提交（本目录）：六件套 + `runs.csv` + `runs_template.csv` + `runbook.md` + `tools/measure_pg_reset.py` + `tools/run_b03_group.sh` + `evidence/`
- **零迁移**；未改 `baseline.csv`、`.github/ci-core-test-set.json`、CI 分片/超时/门槛、其他线契约。
- **CI 基线需统一重算**：新增 1 unit 文件（12 节点）+ 既有 integration 文件 +1 节点；integration 文件清单不变 ⇒ 分片取模不变。
