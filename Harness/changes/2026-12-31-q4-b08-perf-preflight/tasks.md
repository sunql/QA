# Q4-B08 · tasks

> 任务包：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B08_四组性能资源与恢复预检.md`
> 承接：Q4-D01 交接件 §2（`handoff-b05-b08-environments.md`）。
> 本包**只做预检与登记**：不产产品代码、不执行恢复、不代签、不发布。

---

## 0　任务登记总表

| # | 任务项 | 状态 | 证据 | 缺口 / 承接人 |
|---|---|---|---|---|
| T1 | 读并承接 D01 交接件（不重做环境盘点） | **DONE** | `baseline.md §1-§2`；交接件 §2 | — |
| T2 | 抢救产物清点与完整性核对（13 份 evidence + 1 份探针） | **DONE** | `evidence/`（`01`–`13`）、`tools/q4b08_matrix_probe.py`；抢救提交 `5520eb97` | — |
| T3 | 四组规格复核（`group-fingerprints.csv` + 守卫 `GROUPS`） | **DONE** | `baseline.md §3` | — |
| T4 | 本机资源只读实测（容器/端口/库清单/迁移头） | **DONE** | `baseline.md §4`；`evidence/06`、`evidence/10`、`evidence/11` | — |
| T5 | 四组资源可用性判定（守卫为唯一判据） | **DONE** | `evidence/03`（S1–S8）、`evidence/09`（E1–E5）、`evidence/13`（编排器负例） | 重复组分支、runtimeFingerprint 分支、环境标识重复分支 **未覆盖** ⇒ 待验 |
| T6 | 守卫拒绝面归纳（哪几项会被拒、为什么） | **DONE** | `baseline.md §4.4`；`verification.md §3` | — |
| T7 | 恢复预检：备份存在性 | **DONE** | `evidence/06-backup-coverage.log`；`baseline.md §5` | 四组实例的备份对象**不存在**（资源未到位） |
| T8 | 恢复预检：恢复耗时量级（**不执行恢复**） | **DONE（部分）** | `evidence/05`、`evidence/08`、`evidence/10` | **Neo4j 恢复耗时未测** ⇒ 待验 |
| T9 | 恢复窗口长度估算 | **DONE** | `design.md §4.4`（30–49 h 估算，依据 CI 参照 run 分片墙钟） | 属**估算**，非承诺 |
| T10 | 恢复窗口授权责任人定位 | **DONE（登记）** | `baseline.md §6`（R18 `恢复对账.md §1` + D01 `approval-checklist.csv:21`） | 授权本身**未取得** ⇒ 发布负责人 + 运维 |
| T11 | 资源需求清单（实例/端口/库名/账号，逐项已获准/未获准 + 谁能解） | **DONE** | `verification.md §6` | — |
| T12 | 12 键唯一性与顺序复核 | **DONE** | `evidence/11-plan-keys-and-fixture-precondition.log`（12 键唯一 / 每轮 4 组各 1 次） | 键的**实例绑定**仍待资源到位（`B5/B08-KEYS` 收口项） |
| T13 | 正式 12 组实测的启动前置与结论 | **DONE** | `summary.md §1-§4` | **结论：不可开跑，差 4 项** |
| T14 | 补齐六件套归档 | **DONE** | 本目录 6 份 md | — |
| T15 | 矛盾/差异登记（不静默改平） | **DONE** | `verification.md §7` | — |
| T16 | 提交（只提交本包目录） | **DONE** | `summary.md §8` | 不 push、不开 PR、不合并 |

## 1　T5 明细：四组判定覆盖表

| 组 | 目标形态（端口/库/开关） | 本机可得 | 守卫判定 |
|---|---|---|---|
| A | PG 5437 / `qa_metadata_test_v152_r20_a` / Milvus 19601 / `qa_v152_r20_a` / Neo4j 17688 / `full`+batch-off | **不可得** | 合成快照下 ACCEPT（`evidence/03` S4）；**本机形态下 REJECT**（S1） |
| B | PG 5438 / `_b` / Milvus 19602 / `_b` / Neo4j 17689 / `selective`+batch-off | **不可得** | 同上 |
| C | PG 5439 / `_c` / Milvus 19603 / `_c` / Neo4j 17690 / `full`+batch-on | **不可得** | 同上 |
| D | PG 5440 / `_d` / Milvus 19604 / `_d` / Neo4j 17691 / `selective`+batch-on | **不可得** | 同上 |

## 2　T11 明细：资源需求清单的字段（每项一条）

| 字段 | 说明 |
|---|---|
| 实例 | PG / Milvus / Neo4j 各几个独立实例 |
| 端口 | 宿主端口（PG、Milvus gRPC、Neo4j bolt） |
| 库名 | PG 库（须匹配 `qa_metadata_test*`）、Milvus 逻辑库（须非 `default`） |
| 账号 | PG 账号（须有该库建库/读写权）、Neo4j 账号 |
| 开关 | `QA_TEST_PG_RESET` / `WIKI_BATCH_VECTOR_DELETE_ENABLED` / `WIKI_VECTOR_SYNC_ENABLED`（按组） |
| 指纹 | `B03_IMAGE_DIGEST`（四组一致）、`B03_DEPENDENCY_LOCK_SHA256`（四组一致 ⇒ runtimeFingerprint 一致） |
| 白名单 | `B03_ALLOWED_MILVUS_PORTS`（**必须写进每个组 env**，ambient 会被剥离） |
| 状态 | 已获准 / 未获准 |
| 谁能解 | 环境方 + B05 / 发布负责人 + 运维 / DBA … |

完整清单见 `verification.md §6`。

## 3　明确不做（本包硬边界）

| 不做 | 原因 |
|---|---|
| 起新容器 / 占端口 | 并行包多，端口会撞；本包只做**可用性判定** |
| 执行恢复 / 删数据 / 删卷 / 停共享栈容器 | 硬规则 5；且未获授权 |
| 跑全量测试 | 只跑本包相关；本包无测试用例（纯文档 + 只读探针） |
| 改生产代码 / 改 `.github/workflows/` / 改 `.github/ci-core-test-set.json` | 硬规则 3 |
| 写 5433 | 硬规则 4（只读 SELECT） |
| 用 mock 替代真实验收 | 硬规则 6；本包结论一律基于真实读数或明确标"待验" |
| 代签 / 自动发布 / 合并 / 推 main / 开 PR | 硬规则 1 |
| 改写已落盘的 13 份 evidence | 硬规则 2；矛盾在 `verification.md §7` 登记 |
