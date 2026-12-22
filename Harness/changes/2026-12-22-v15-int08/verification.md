# INT-08 · B03-QA 性能归因与发布恢复 · verification

> 环境：基线 `c3acbdc1`（`feat/v15-int08`）；PG `127.0.0.1:5434/qa_metadata_test_v151b`；
> Neo4j `bolt://localhost:7688`；Milvus `http://127.0.0.1:19531` / `qa_v151b`（`milvusdb/milvus:v2.4.6`）；
> Python 3.12.14 / `pymilvus 2.4.15` / SQLAlchemy 2.0.51 / asyncpg 0.31.0；`alembic heads = 0225`。
> pytest 一律经 `python3 /tmp/qa_pytest_lock.py` 串行。

## 1. 既有结果核对（复用）

| 证据 | 位置 | 结论（仅登记，不作为本轮全量实测） |
|---|---|---|
| B03-PG 归档 | `Harness/changes/2026-12-18-v14-b03-pg/` | `full/shadow/selective` 各 49 passed；151 表稀疏单表清理 371.0ms → 119.1ms；PG01–PG08 PASS |
| B03-MV 归档 | `Harness/changes/2026-12-18-v14-b03-mv/` | `flag=true` 95 passed / 219.88s；200 页既有用例 163.71s → <2.97s；10 页真实 15.62s → 7.86s；MV01–MV08 PASS；M3.3 检索保护 |
| #279 客户端对齐 | `77962359` | `pymilvus 2.4.15` 可连 `qa-milvus-b03:19531`（本轮真实小样复验） |
| 旧三轮（仅诊断） | `Harness/changes/2026-12-17-v13-three-round-g1/` | 旧 SHA `29e189eb`，三轮偏斜 +16.1% / +59.1% / +48.1%；**不得拼入本轮/候选三轮** |
| 迁移头 | `backend/.venv/bin/python -m alembic heads`（exit 0） | `0225 (head)` 单头；`evidence/alembic-heads.txt` |

**开关核对**：`QA_TEST_PG_RESET`（默认 `full`，未知值运行时告警回退 `full`；实验守卫严格拒绝未知值）、
`WIKI_BATCH_VECTOR_DELETE_ENABLED`（默认 `false`）、`WIKI_VECTOR_SYNC_ENABLED`（默认 `true`，总开关优先）。

## 2. PG 清理小样（T03 / A vs B，真实 PostgreSQL）

命令（退出码 0）：

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:...@localhost:5434/qa_metadata_test_v151b"
backend/.venv/bin/python Harness/changes/2026-12-22-v15-int08/tools/measure_pg_reset.py
```

原始输出：`evidence/pg-reset-samples.json`（5 轮交替；每轮先 full 清空，再写 1 行 `wiki_page` 稀疏态）。

| 模式 | 中位 total ms | 中位 wall ms | 中位清理表数 | 说明（5 轮观测） |
|---|---:|---:|---:|---|
| `full`（A） | **372.89** | 372.91 | **170** | 全表 `TRUNCATE … RESTART IDENTITY CASCADE` |
| `selective`（B） | **118.92** | 118.95 | **11** | direct 1（`wiki_page`）+ FK 闭包 10；probe ≈42.57ms / lock ≈2.8ms / truncate ≈24.57ms |

- 单次稀疏清理耗时 **−68.1%**（`1 - 118.92/372.89`），清理表数 170 → 11。
- **边界**：这是单库单次清理微基准，不是全分片累计执行器耗时；B03-QA 要求的「累计执行器降幅 ≥15% + 最慢片不增」
  需四组全分片三轮（**阻塞**，见 §6）。
- 序列/闭包/审计一致性由定向回归用例覆盖（见 §3）；完整 PG01–PG08 复用既有归档（当时 151 表；本轮 main 迁移后为 170 表）。

## 3. 本轮定向回归与 Wiki 真实 Milvus 小样

命令（从 `backend/` 执行；经串行锁；2026-12-22 实测）：

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:...@localhost:5434/qa_metadata_test_v151b"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v151b" MILVUS_URI="http://127.0.0.1:19531"
export WIKI_VECTOR_SYNC_ENABLED=true
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_int08_experiment_guard.py \
  app/tests/unit/test_v14_b05_three_rounds.py \
  app/tests/integration/test_b03_pg_reset.py::test_baseline_fullTruncatesAllTablesEvenWhenMostlyEmpty \
  app/tests/integration/test_b03_pg_reset.py::test_pg01_unknownModeWarnsAndFallsBackToFull \
  app/tests/integration/test_b03_pg_reset.py::test_pg02_pgApiClientClearsApiAndNativeCommits \
  app/tests/integration/test_b03_pg_reset.py::test_pg03_sequenceResetParityWithFull \
  app/tests/integration/test_b03_pg_reset.py::test_pg03_nextPrimaryKeyMatchesFullAfterApiCreate \
  app/tests/integration/test_b03_pg_reset.py::test_pg04_reverseFkClosureAndReservedIdentifiers \
  app/tests/integration/test_b03_pg_reset.py::test_pg07_orderingSeedAuditAndNextPkParity \
  app/tests/integration/test_b03_pg_reset.py::test_pg08_emptySparseAndDenseCostMeasurement \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv01_empty_list_422_and_zero_vector_calls \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv01_all_missing_does_not_create_collection \
  'app/tests/integration/test_b03_wiki_vector_delete.py::test_mv02_actual_hit_chunking_and_flush_counts[200]' \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv04_multi_chunk_scope_and_inbound_relations_untouched \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_int08_cross_domain_same_name_only_target_removed \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv08_real_milvus_sample_timing \
  -s --durations=30
```

结果：**45 passed, 1 warning in 109.36s，exit 0**（原始日志 `evidence/pytest-targeted.log`，末行 `EXIT_CODE=0`）。
（注：`QA_TEST_PG_RESET` / `WIKI_BATCH_VECTOR_DELETE_ENABLED` 未显式导出 ⇒ 顶层为默认 `full` / `false`；
`test_b03_wiki_vector_delete.py` 自身 autouse 夹具按用例开启批量开关；真实向量同步主开关全程 `true`。）

组成：守卫单测 **12** + B05 三轮分析器单测 **17** + PG 定向真实库 **9** + Wiki 真实 Milvus **7**。

### 3.1 PG 定向回归（真实 PG）

- 覆盖：基线契约（旧路径对 170 表仍全量 TRUNCATE）、未知模式告警回退 `full`、
  API/原生 SQL 提交后清理无残留（PG02）、序列重置 parity 与 API 后下一主键（PG03）、
  反向 FK 闭包与保留字（PG04）、正序/逆序/固定种子乱序的种子/审计/下一主键 parity（PG07，2 参数）、
  全空/稀疏/接近全量计量（PG08）。全部 passed。
- 既有 `full/shadow/selective` 三模式 49 passed 证据见 `2026-12-18-v14-b03-pg/verification.md`（原 151 表，本轮回移 0225 后为 170 表）。

### 3.2 Wiki 真实 Milvus 小样（T04 / C03）

| 用例 | 模式 | 真实输出（`-s` 打印 / 断言） | 结论 |
|---|---|---|---|
| `test_mv02_actual_hit_chunking_and_flush_counts[200]` | 批量开（真实 Milvus） | `MV02_COUNTS n=200 mode=batch-real delete=1 flush=1 elapsed_sec=1.593`；`refreshCollection` 后目标 `page_id` 残留为 0（新增断言） | ✅ 200 页 = **1 delete + 1 flush**，残留 0 |
| `test_mv08_real_milvus_sample_timing[False]` | 批量关（逐页） | `MV08_SAMPLE batchFlag=False pages=10 elapsed_sec=9.958`（call 16.56s 含 seed+refresh） | ✅ 逐页路径 |
| `test_mv08_real_milvus_sample_timing[True]` | 批量开 | `MV08_SAMPLE batchFlag=True pages=10 elapsed_sec=1.700`（call 7.90s 含 seed+refresh） | ✅ 10 页请求耗时 **9.958s → 1.700s（−82.9%）** |
| `test_mv01_empty_list_422_and_zero_vector_calls` / `test_mv01_all_missing_does_not_create_collection` | 空命中/全缺失 | passed（零命中零 flush、缺失页不删向量、不建集合） | ✅ |
| `test_mv04_multi_chunk_scope_and_inbound_relations_untouched` | 多 chunk/前缀近似/保留页 | passed（仅目标消失、保留页向量与入站关系不变） | ✅ |
| `test_int08_cross_domain_same_name_only_target_removed`（**本包新增**） | 同标题跨维度（`PROCESS` vs `RULE`）/近似 ID | passed（call 9.03s；仅目标删、保留页向量/PG 行不变、审计仅目标 1 行、目标残留 0） | ✅ 跨域同名无旁路误删 |

- `test_mv08` 的 `elapsed_sec` 为**同一请求测试内 HTTP 耗时**；`call` 同时包含造数与 refresh，二者分开看。
- 200 页**关闭批量**的真实 Milvus 逐页三对未在本轮重跑（旧归档 `2026-12-18-v14-b03-mv/runs.csv`：200 页 legacy 163.71s，仅旧证据；
  MV02 的 flag=false 分支是 SDK 边界计数替身以防本地千次 flush）。200 页真实 merge 证据以本轮 `flag=true` 的
  1 delete + 1 flush + 残留 0 为准；全量三对属 B1 阻塞。
- **测试日志中的首次挂死已排除**：`evidence/pytest-targeted.log` 为干净 Milvus 重跑结果（见 §5）；
  第一次挂死运行 exit 143 被中止，未计入任何通过数。

### 3.3 静态检查

`backend/.venv/bin/python -m ruff check scripts/ci/b03_experiment_guard.py backend/app/tests/unit/test_v15_int08_experiment_guard.py backend/app/tests/integration/test_b03_wiki_vector_delete.py Harness/changes/2026-12-22-v15-int08/tools/measure_pg_reset.py`
⇒ `All checks passed!`（exit 0）；`git diff --check` 无输出（exit 0）。

> 注：45 passed 运行之后仅对守卫脚本补了 `B03_ALLOWED_MILVUS_PORTS` 非法值的显式拒绝（CLI 实测 exit 2，错误 `拒绝：B03_ALLOWED_MILVUS_PORTS='abc' 不是合法端口列表`）；改后 ruff 复跑通过，未改变已测路径语义。

### 3.4 迁移 0225 恢复对账小样（T07 / C06，部分）

命令（真实测试库 → 临时恢复库；不使用生产）：

```bash
./scripts/verify_backup_restore.sh \
  "postgresql+asyncpg://qa_user:...@localhost:5434/qa_metadata_test_v151b" \
  qa_metadata_test_v151b_restore \
  Harness/changes/2026-12-22-v15-int08/evidence/restore-check-0225.csv
```

结果（`evidence/restore-check-0225.log` / `.csv`）：**exit 1**；
- `pg_dump` 515,510 字节 → 临时库 `CREATE DATABASE` + `psql` 恢复成功。
- 迁移头：源 `0225` = 恢复 `0225` ⇒ 一致。
- 57 项对账：**53 PASS / 3 SKIP / 1 FAIL**。
  - FAIL 仅 `P-01`（发布指针逐行）：源/恢复两侧都**没有**已发布文档（空集），脚本按「非空且相等」判为 FAIL；
    不是两侧不一致，而是缺少已发布文档夹具 ⇒ 判为**未取证**，不写 PASS。
  - SKIP：`O-01` 会话归属、`E-01` 证据链、`V-02` 向量可检索性（源库无对应样本）。
  - 表计数与内容校验和非零项（`ontology_class` 5、`business_object` 5 等）两侧一致。
- 权限/授权面（旧权限不得重新授予）本轮**未取证**；C06 仍为阻塞/未签，需带撤权样本的独立恢复演练（B3）。
- 临时恢复库对账后已 DROP（不留在共享测试实例）。

## 4. 环境守卫实测（C01 / C09 / C08）

命令与输出（真实 CLI，无外部连接；退出码见表）：

| 命令 | 退出码 | 输出 / 证据 |
|---|---:|---|
| `group --group A|B|C|D --json`（本机同一隔离库，按组开关） | 0 / 0 / 0 / 0 | 4 个独立脱敏 `environmentId`：`A-fc06c5046874` / `B-ca8a12475d3c` / `C-2e3a90616596` / `D-ce95f15cfb5a`；`evidence/group-snapshots/A..D.json`（无账号/口令/连接串） |
| 上述 4 份快照组成 `matrix --groups-dir`（共享同一 PG/Milvus） | **2** | `拒绝：不同组共用 PG 库（pgIdentity）：A,B,C,D`；`evidence/matrix-shared-refusal.err` |
| 合成四组独立库/服务/端口 `matrix` | 0 | `ok: true`；四个独立环境标识；`evidence/matrix-isolated-synthetic-accept.json` |
| `restore-check --json`（干净 env） | 0 | `effective {QA_TEST_PG_RESET: full, WIKI_BATCH_VECTOR_DELETE_ENABLED: false, WIKI_VECTOR_SYNC_ENABLED: true}`；`evidence/restore-check-default.json` |
| `restore-check --json`（`QA_TEST_PG_RESET=selective`） | **2** | `ok:false`，错误：必须恢复 full；`evidence/restore-check-selective.json` |

单测 `backend/app/tests/unit/test_v15_int08_experiment_guard.py` 覆盖：四组映射/开关拒绝、主开关关闭拒绝、
共享 PG 库/服务、Milvus 库/集合/服务、Neo4j 服务拒绝、缺组/重复组、依赖指纹不一致、镜像 digest 不一致、
冻结三轮缺轮/重复/未完成/混 SHA/混依赖/混清单/混开关拒绝、CLI 退出码、默认保守值契约。

## 5. Milvus 隔离实例状态（过程发现，非验收项）

- 初始 `qa-milvus-b03`（2 天前退出状态）重启后：QueryCoord 无限打印 `create channel task ... [from=-1]`，
  `Collection.load()` 挂住（与仓库已记录的「实例损坏」现象一致；非版本错配）。
- 隔离重置：停止并重命名旧容器（`qa-milvus-b03-old`，保留不删）→ 用相同镜像
  `milvusdb/milvus:v2.4.6` 与相同配置（`ETCD_USE_EMBED=true`、`COMMON_STORAGETYPE=local`、
  `docker/milvus-user.yaml` 只读挂载、`127.0.0.1:19531->19530`、`19091->9091`）启动新 `qa-milvus-b03`。
- 重置后探针：`ensure+load 1.142s`、`insert+flush 3.035s`、`query rows=1`、drop 成功；创建逻辑库 `qa_v151b`。
- 首次挂死那次 pytest 运行（exit 143 被中止）**不采信**，已重跑（见 §3）。

## 6. 阻塞与未测清单

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| 四组全分片三轮（ABCD / DCBA / BADC，12 份） | ⛔ 未跑 | 本机无四组独立 PG/Milvus/Neo4j 服务与远程 runner 调度权限；按 `runbook.md` §4 在四组隔离环境复跑 |
| 冻结候选同 SHA 连续三轮完整 CI | ⛔ 未跑 | 无 CI 触发权限、候选未冻结、固定镜像/依赖 digest 未冻结；按 `runbook.md` §5 跑并 `rounds --manifest` 校验 |
| 计时开销开关对照 ≤3% | ⛔ 未测 | 需完整分片三轮 + `QA_PHASE_LOG` 开/关对照 |
| 仓库覆盖率 ≥80% / 核心节点 / skip-xfail / 独立门禁 | ⛔ 未测 | 依赖冻结三轮 CI；既有归档模块覆盖（MV 81%）仅旧证据 |
| 迁移 0225 恢复后对账（元数据/索引/授权，旧权限不重授） | ◐ 部分（测试库小样 exit 1） | 源 0225 = 恢复 0225；53 PASS / 3 SKIP / 1 FAIL（P-01 空发布指针夹具）；授权/撤权未取证；需独立恢复实例与 D07 配合（见 §3.4） |
| 全量恢复后关键正反例重跑 | ⛔ 未跑 | 阻塞解除后按 `runbook.md` §6 执行 |
| 生产侧数字 | unknown | 未触碰生产；不得写 0 |

## 7. CI 基线重算声明（不改 baseline.csv / 分片）

- **未新增 integration 文件** ⇒ 四分片文件清单与排序取模不变。
- 新增 unit 文件 1 个：`backend/app/tests/unit/test_v15_int08_experiment_guard.py`（12 节点）。
- 既有 integration 文件 `backend/app/tests/integration/test_b03_wiki_vector_delete.py` 新增 1 节点：
  `test_int08_cross_domain_same_name_only_target_removed`（该文件节点数 +1）。
- 由 INT-08 在冻结候选前统一重算 CI 基线（节点/核心检查读数）；本包不改 `.github/ci-core-test-set.json`、
  `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` 或 CI 分片配置。

## 8. 验收矩阵（INT-08.C01–C09）

| 编号 | 任务 | 结果 | 证据 / 说明 |
|---|---|---|---|
| INT-08.C01 | T02 不同组共用库或向量集合 | ✅ 通过（本地守卫） | 单测 `test_matrix_rejects_shared_pg_milvus_or_neo4j`；CLI 共享本机库 `matrix` exit 2 `拒绝：不同组共用 PG 库...`；合成隔离四组 exit 0 输出四个独立 `environmentId`；`evidence/group-snapshots/`、`evidence/matrix-*` |
| INT-08.C02 | T03 跨用例残留/未触及表/失败回滚 | ◐ 部分（小样通过；全分片指标阻塞） | 真实 PG 定向 9 passed（PG02/03/04/07/08）；小样 full 372.89ms/170 表 vs selective 118.92ms/11 表（−68.1%）；全分片累计降幅/最慢片未复算（B1） |
| INT-08.C03 | T04 200 页命中/空命中/跨域同名 | ✅ 小样通过 | MV02[200] 真实 Milvus **1 delete + 1 flush**（1.593s，残留 0）；MV01 空命中 passed；新增跨域同名 passed；证据 `evidence/pytest-targeted.log`；全分片 A/C 对照阻塞（B1） |
| INT-08.C04 | T05 三轮 ABCD/DCBA/BADC | ⛔ 阻塞 | 12 份分组记录未产出（无四组隔离服务/远程 runner）；已交 `runbook.md` §4、`tools/run_b03_group.sh`、`runs_template.csv` |
| INT-08.C05 | T06 相同 SHA 连续三轮完整 CI | ⛔ 阻塞 | 无 CI 权限/冻结候选/固定镜像；`rounds --manifest` 守卫与负例单测已交付；缺轮/混版拒绝、不拼历史 |
| INT-08.C06 | T07 迁移恢复后复查元数据/索引/授权 | ◐ 部分 / 阻塞 | 测试库 0225 备份恢复：源=恢复 0225，53 PASS / 3 SKIP / 1 FAIL（P-01 空指针夹具）；授权旧权限撤权样本未取证（B3） |
| INT-08.C07 | T08 权限不足/依赖不可用重复场景 | ✅ 通过（守卫拒绝） | 非白名单库/非回环主机/Milvus default/非独占端口/Neo4j 7687 均拒绝（单测 + CLI）；依赖缺失项全部登记阻塞，不写 0/不扩权 |
| INT-08.C08 | T08 恢复 full + 原默认开关 + 向量同步开 | ✅ 本地通过（全量待阻塞） | `restore-check` 默认 `full/false/true` exit 0；`selective` exit 2；默认环境定向回归 45 passed；`rollback.md` 已登记；全量恢复复跑待 B1–B3 |
| INT-08.C09 | Δ 四组环境指纹与冻结三轮同版 | ◐ 守卫通过 / 真实四组阻塞 | 四组快照 runtime 指纹一致（`f7069bf1e48cb6eb`）、只批准开关不同；共享资源矩阵被拒；冻结三轮同版/缺轮/混版校验通过单测；真实四组与三轮待 B1/B2 |

**汇总**：可合入=是；可启用=**否**（未达标默认保持 `full`/`false`，四组全量与冻结三轮未取证）；可发布=不涉及生产（生产数字 `unknown`）。
