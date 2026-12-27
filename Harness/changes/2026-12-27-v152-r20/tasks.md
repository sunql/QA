# B5 · R20 · tasks

状态：✅ 通过｜◐ 部分（本地/协议完成，外部依赖待验）｜⛔ 待验/阻塞（外部资源或权限）｜↻ 复用既有证据

## R20.T01 固定基线

- [x] 保存版本、身份、输入、现状、前置回执与第一处与预期不符的位置（`baseline.md`；`evidence/baseline-git.txt`、`evidence/environment.txt`）。
- [x] 依赖不足继续独立项并标明解锁人（C04 环境方/D 线；C05 发布负责人/CI）。
- [x] 复用证据登记（守卫、三轮分析器、旧归档、CI 基线）；本轮实际 HEAD/差异清单可复核（`baseline.md` §1–§4）。

## R20.T02 复核守卫与矩阵

- [x] 复核 4 组定义、开关矩阵与指纹字段（`evidence/guard/groups*/`、`matrix-isolated.out`）。
- [x] 3 种顺序（ABCD、DCBA、BADC）在编排器中显式定义并由测试固定（`evidence/pytest-final-guard-analyzer.log`）。
- [x] 复跑守卫单测（原 12 节点全部通过；与新增 7 节点合计 19 passed）与三轮分析器 17 passed（36 passed / exit 0）。
- [x] 复跑共享实例拒绝（`matrix` 共享 exit 2：不同组共用 PG 库）/ 隔离合成快照接受（exit 0）。
- [x] 配置矩阵与守卫**只复用不改口径**；新增失败断言只针对新编排器，未改守卫/分析器（`evidence/unchanged-check.txt`）。

## R20.T03 补分组编排器

- [x] 先写失败测试（RED：`ModuleNotFoundError: int08_group_runner`，`evidence/pytest-red.log`）。
- [x] 最小实现 `scripts/ci/int08_group_matrix.py` + `scripts/ci/int08_group_runner.py`：3 顺序 × 4 组调用现有分片/CI 命令，逐次写计时、环境指纹、最慢片、退出码到 `group-matrix.csv` 行。
- [x] 缺组、缺轮、混 SHA、共享实例、未完成、缺片、非 4 分片/混分片数/混 `snapshot_set`/汇总计时篡改直接拒（复用 `validateMatrix` / `validateFrozenRounds` / `EXPECTED_SHARD_COUNT`；`evidence/pytest-green3.log`、`evidence/synthetic/`）。
- [x] 不混历史数据（已有非空输出目录拒绝覆盖）；不造 12 行（归档 `group-matrix.csv` 仅注明待验）。
- [x] 明确标注合成的 fixture 验证编排逻辑（`snapshot_set=synthetic-r20-fixture-NOT-REAL`，`sha=synthetic-not-a-candidate`；`evidence/synthetic/`）。

## R20.T04 四组实机执行

- [ ] 在 4 套隔离 PG/Milvus/Neo4j（或远程 runner）按 ABCD、DCBA、BADC 交错跑，保留 12 份分组记录 ⇒ ⛔ **待验**：本机仅 1 套 PG(5434)/Milvus(19530)/Neo4j(7688)，守卫拒绝共享（`evidence/docker-ps.txt`；`matrix-shared.err`）。**未造 12 行**。
- [ ] 核验 12 份齐全、四组指纹仅批准变量不同、最慢片与计时开销可读 ⇒ ⛔ 待验（依赖上项；守卫协议与合成 fixture 已证逻辑）。

## R20.T05 冻结三轮

- [ ] 冻结 SHA/镜像/依赖/配置后由发布负责人触发三轮完整 CI，与 12 份分组记录分开保存；每轮填 `rounds.json` ⇒ ⛔ **待验**：不 push/不触发远端 CI、候选未冻结（`rounds.json` 三轮均 missing；`evidence/guard/rounds-pending-reject.err` exit 2）。
- [ ] 独立门禁结果单列；失败、跳过与取消分别记录 ⇒ ⛔ 待验（待同版三轮运行）。

## R20.T06 交互与计时

- [ ] 分离单项开销与四组交互影响、核最慢分片、与 `main` 分片耗时对照 ⇒ ⛔ **待验**（依赖 12 份记录；**不据单组或小样外推**；编排器已按行记录 `shardSeconds`/`slowestShard`/`timerOverheadSeconds` 供后续计算）。

## R20.T07 回退与恢复

- [x] 恢复默认开关并核对（`restore-check` 默认 exit 0 / selective exit 2；`evidence/guard/restore-check-*`）。
- [x] 确认未新建/销毁服务与快照；测试库仍可查且迁移头 0233（`evidence/restore-db-check.txt`、`evidence/docker-ps.txt`）。
- [x] 确认原守卫、三轮分析器与既有证据不变（`git diff fe2fe77e -- ...` 为空；`evidence/unchanged-check.txt`）。
- [x] 回退路径明确：`git revert` 代码提交即可；新增工具保持在关闭态（未接入 workflow；`evidence/unchanged-check.txt`）。
- [ ] 四组隔离实例恢复/快照对账演练 ⇒ ⛔ 待验（四组实例未供给，随 T04）。

## R20.T08 回退与移交

- [x] 交 R12 冻结候选与 R18 G1 的交接件与待验清单：本归档六件套 + `group-matrix.csv`（注明待验）+ `rounds.json` + `group-fingerprints.csv` + `restore.md` + `evidence/`。
- [ ] 12 份分组记录与三轮 CI 结果 ⇒ ⛔ 待验（T04/T05）；下游可按 `summary.md` §6 定位原始记录与复跑命令。
