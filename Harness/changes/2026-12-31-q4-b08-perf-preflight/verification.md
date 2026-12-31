# Q4-B08 · verification

> 任务包：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B08_四组性能资源与恢复预检.md`
> 本文件是本包的**证据汇总与判定登记**。所有数字/结论均标注来源（`evidence/xx` 文件名 + 章节，或「命令」）。
> **口径三层**：已验证可用 / 计划可用 / 待验 —— 逐项标注，**不混用**。

---

## 0　复现方式（不含任何口令）

```bash
# 工作目录：.worktrees/q4-b08
# ① 四组矩阵探针（只读：只调守卫/编排器入口，不连库、不起容器、不跑 pytest）
backend/.venv/bin/python Harness/changes/2026-12-31-q4-b08-perf-preflight/tools/q4b08_matrix_probe.py

# ② 编排器只读子命令
backend/.venv/bin/python scripts/ci/int08_group_runner.py plan --json
backend/.venv/bin/python scripts/ci/int08_group_runner.py --help

# ③ 守卫恢复默认值核对（只读环境变量）
env -i PATH="$PATH" backend/.venv/bin/python scripts/ci/b03_experiment_guard.py restore-check --json
env -i PATH="$PATH" QA_TEST_PG_RESET=selective \
  backend/.venv/bin/python scripts/ci/b03_experiment_guard.py restore-check --json   # 期望 exit 2
```

> 环境变量里的口令一律用占位符（`qa_user:***@`）书写；**任何真实口令不进入本目录**。

## 1　编排器与 12 运行位（只读）

| 项 | 值 | 来源 |
|---|---|---|
| CLI 子命令 | `plan` / `run` / `validate` | `evidence/01-runner-help.log` |
| 顺序 | `ABCD` / `DCBA` / `BADC`（3 顺序 × 4 组） | `evidence/02-plan-12-slots.log` |
| 运行位数 | **12** | 同上 |
| 键唯一性 | 12 个 `(round, group)` **全部唯一**；每轮 4 组各出现 1 次 | `evidence/11-plan-keys-and-fixture-precondition.log` |
| 每轮序列 | r1 `ABCD`、r2 `DCBA`、r3 `BADC`（position 1..4） | 同上 |
| `run` 的资源入口 | `--env-file <JSON>`，形如 `{"A":{...},"B":{...},"C":{...},"D":{...}}` | `int08_group_runner.py:78-110, 431-442` |
| 输出目录 | `--out`（已存在记录 ⇒ 拒绝覆盖，不混历史数据） | `int08_group_runner.py:_rejectExistingMatrix` |
| 单片超时 | 5400 s（90 min） | `int08_group_matrix.py:46` |

## 2　S1 四组资源预检结果

### 2.1 目标形态（协议正例，**不是真实四组运行**）

`evidence/03-matrix-probe-scenarios.json` S4 —— 四组全独立端口：

| 组 | pgIdentity | milvusIdentity | neo4jIdentity | environmentId | 判定 |
|---|---|---|---|---|---|
| A | `127.0.0.1:5437/qa_metadata_test_q4b08_a` | `127.0.0.1:19601/qa_v152_r20_a` | `127.0.0.1:17688` | `A-0f6be056e74a` | ACCEPT exit 0 |
| B | `127.0.0.1:5438/…_b` | `127.0.0.1:19602/qa_v152_r20_b` | `127.0.0.1:17689` | `B-cd4df41ec3a4` | ACCEPT exit 0 |
| C | `127.0.0.1:5439/…_c` | `127.0.0.1:19603/qa_v152_r20_c` | `127.0.0.1:17690` | `C-123e4c437807` | ACCEPT exit 0 |
| D | `127.0.0.1:5440/…_d` | `127.0.0.1:19604/qa_v152_r20_d` | `127.0.0.1:17691` | `D-028fe90e1018` | ACCEPT exit 0 |

`runtimeFingerprint` 四组同为 `8130edd103235b9f`；`imageDigest` 为空串（守卫允许全空，见 §3）。

> ⚠️ 这是**合成快照**，只证明「守卫协议接受该形态」。**本机并没有这 12 个端口的实例**（`baseline.md §4.2`）⇒ **计划可用，非已验证可用**。

### 2.2 本机真实资源形态（REJECT）

| 场景 | 形态 | 守卫消息 | exit | 来源 |
|---|---|---|---|---|
| S1 | 四组共用 5434 + 19530 + 7688 | `拒绝：不同组共用 PG 服务（pgService）：A,B,C,D` | 2 | `evidence/03` |
| R1 | 同上，走 `run` 命令端到端 | 同上；且 **`/tmp/q4b08_run_out` 不存在 ⇒ 未执行 pytest、未写任何记录** | 2 | `evidence/13-run-negative-shared.log` |

### 2.3 单组解析（本包 `.env` 口径）

| 场景 | 消息 | exit | 来源 |
|---|---|---|---|
| S6 | `拒绝：缺少 TEST_DATABASE_URL（必须显式指向独立测试库）` | 2 | `evidence/03` / `evidence/04` |
| S7 | `拒绝在非测试库 'q4b08' 上运行实验：必须匹配 qa_metadata_test*` | 2 | `evidence/03` |
| S8 | `拒绝非独占 Milvus 端口：19530（允许 [19531]）` | 2 | `evidence/03` |
| S5 | `拒绝：组 A 要求 QA_TEST_PG_RESET=full，实得 selective` | 2 | `evidence/03` |

## 3　守卫拒绝面归纳（哪几项会被拒、为什么）

| 守卫分支 | 触发条件 | 本包观察到的消息 | 来源 |
|---|---|---|---|
| `pgService` 共用 | 四组同一 PG **端口**（哪怕库名不同） | `不同组共用 PG 服务（pgService）：A,B,C,D` | `evidence/09` E3 |
| `pgIdentity` 共用 | 四组同一 PG **库** | `不同组共用 PG 库（pgIdentity）` | R20 `group-fingerprints.csv` `shared-local` 4 行 |
| `milvusService` 共用 | 四组同一 Milvus **端口**（哪怕逻辑库不同） | `不同组共用 Milvus 服务（milvusService）：A,B,C,D` | `evidence/09` E1 |
| `milvusIdentity` 共用 | 四组同一 Milvus **逻辑库** | `不同组共用 Milvus 逻辑库/集合（milvusIdentity）` | R20 CSV |
| `neo4jIdentity` 共用 | 四组同一 Neo4j **端口**（**库名不参与判定**） | `不同组共用 Neo4j 服务（neo4jIdentity）：A,B,C,D` | `evidence/09` E2 |
| 缺组 | 不是恰好 A/B/C/D | `四组矩阵必须恰好包含 A、B、C、D 各一组，缺组：D` | `evidence/03` S2 |
| 开关不符 | `QA_TEST_PG_RESET` / `WIKI_BATCH_VECTOR_DELETE_ENABLED` 与组定义不符 | `组 A 要求 QA_TEST_PG_RESET=full，实得 selective` | `evidence/03` S5 |
| 镜像不同版 | 四组 `imageDigest` 不一致 | `四组镜像 digest 不一致（imageDigest）` | `evidence/09` E4 |
| Milvus 非独占端口 | 端口不在白名单（默认非 CI 仅 `{19531}`） | `拒绝非独占 Milvus 端口：19530（允许 [19531]）` | `evidence/03` S8 |
| 非测试库 | 库名不匹配 `qa_metadata_test*` | `拒绝在非测试库 'q4b08' 上运行实验` | `evidence/03` S7 |
| Neo4j 默认端口 | 端口 = 7687 | `拒绝使用默认 Neo4j 端口 7687（生产/共享实例）` | `b03_experiment_guard.py:187-199` |

**只靠 `pgResetMode` 区分不了四组** —— A/C 同为 `full`、B/D 同为 `selective`；隔离**只**由独立实例（端口）提供（`design.md §3`）。

## 4　S2 恢复预检（**未执行任何恢复**）

### 4.1 备份存在性（只读盘点）

| 面 | 实测 | 覆盖到四组？ | 来源 |
|---|---|---|---|
| PG（共享栈 5433 `qa_metadata`） | `backups/pg/` 4 份 dump，各约 19 MB（`2026-12-29_1622` / `_1804` / `2026-12-30_1236` / `pre0235_2026-12-31_0849`） | ❌ 共享栈，非四组 | `evidence/06` / `evidence/08` |
| PG（测试实例 5434 `qa-pg-a1`） | 1 份 `qa_metadata_test_20261014_2322.dump`（2026-10-14） | ❌ 无 `qa_metadata_test_q4b08_*` 的备份 | `evidence/06` |
| Neo4j | `qa-neo4j`（**7687 共享**）目录 3 份 dump（约 20–21 MB）+ `backup.log` | ❌ **测试实例 7688 无备份目录**；脚本默认目标是共享容器 | `evidence/06` |
| Milvus | `backups/milvus/` 3 份卷归档（2026-12-21）：data 263 MB / etcd 9.1 MB / minio 143 KB | ❌ **仅共享栈卷** `qa-system_milvus_*` | `evidence/06` |
| 卷体量（`du`，只读） | `qa-system_pg_data` 3.0 G；`qa-system_neo4j_data` 821.2 M；`milvus_data` 434.3 M；`milvus_etcd` 125.2 M；`milvus_minio` 126.1 M | — | `evidence/06` |

⇒ **四组实例尚不存在 ⇒ 无可恢复对象**；本节结论是"流程可跑性 + 量级"，不是"四组已可恢复"。

### 4.2 恢复耗时量级（纯文件操作 / 丢弃输出，**不连库、不写库、不删数据**）

| 测量 | 命令形态 | 读数 | 来源 |
|---|---|---|---|
| PG dump（组级库 `qa_metadata_test_q4b08`） | `pg_dump` → stdout 丢弃 | **real 0.17 s** / **802 361 B** | `evidence/05` |
| PG dump（组级库 `qa_metadata_test_v152_r20`） | 同上 | **real 0.28 s** / **795 794 B** | `evidence/05` |
| PG dump（**共享** 5433 `qa_metadata`） | 同上 | **real 1.87 s** / **376 MB** | `evidence/05` |
| PG 恢复（SQL 展开，不连库） | `pg_restore -f -` → 丢弃 | 19 MB dump **real 0.13 s**；212 KB dump **real 0.01 s** | `evidence/10` |
| Milvus 卷归档（只读挂载） | `tar` → `/tmp` | data **6.58 s**（434 M→130 M）、etcd **0.88 s**（125 M→3.5 M）、minio **2.90 s**（126 M→120 M） | `evidence/08` |
| **Neo4j 恢复耗时** | — | **未测**（缺项，见 §7 待验 T-1） | — |

**量级结论**：单组 PG 库的"导出 + 恢复"在 **秒级**（< 1 s）；单组 Milvus 卷级恢复在 **十秒级**（≈ 10 s）；
共享栈 `qa_metadata`（376 MB）的 dump 在 **秒级**（1.87 s）。⇒ **恢复本身不是窗口瓶颈**；**窗口长度由 12 组串行实测决定**（`design.md §4.4`：**30–49 h**）。

### 4.3 恢复后默认开关（守卫口径）

| 场景 | 结果 | exit | 来源 |
|---|---|---|---|
| 默认（`full` / batch-off / vector-sync-on） | `ok=true`，`errors=[]` | 0 | `evidence/04` |
| 负例 `QA_TEST_PG_RESET=selective` | `ok=false`，`QA_TEST_PG_RESET 必须恢复 full，实得 'selective'` | 2 | `evidence/04` |

### 4.4 恢复窗口与授权

| 项 | 值 | 状态 | 谁能解 |
|---|---|---|---|
| 演练授权人 | **发布负责人**（待签） | 未签 | 发布负责人 |
| 恢复窗口（起止 UTC） | **未登记** | **待验** | 发布负责人 + 运维 |
| 批准记录 / 工单号 | **无** | 待验 | 发布负责人 |
| 回滚授权 | **未取得** | 待验 | 发布负责人 + 运维 |
| 窗口长度需求（本包估算） | **≥30 h 连续**（建议 48 h） | 估算 | 由发布负责人按可用窗口裁决 |
| 四组实例的备份/恢复验证 | 未做（对象不存在） | 待验 | 环境方 + B05 + 运维 |

来源：`Harness/changes/2026-12-27-v152-r18/恢复对账.md §1`（"未执行（待验）"）；
`Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/approval-checklist.csv:21`（`B5/B08-RESTORE` = **硬阻断 / 未授权 / 发布负责人 + 运维**）。

## 5　夹具与前置条件（只读）

| 项 | 读数 | 来源 |
|---|---|---|
| 本包专用库 `qa_metadata_test_q4b08` 行数 | `session_message=0`、`ontology_class=5`、`document_index_run=0`、`document_catalog=0`、`menu_config=0`、`users=0` | `evidence/11` |
| 迁移头 | `alembic_version` = **`0235`** | 本轮只读复核（`psql -tAc`，`qa_metadata_test_q4b08`） |
| PG 夹具 `_pg_reset`（**仅在本包专用库上**） | `full` **851.8 ms**（TRUNCATE 187 张 public 表，`alembic_version` 除外）；`selective` **61.8 ms**（空库 ⇒ 下界） | `evidence/12` |
| 与 CI 对照 | CI 注释记载 2026-12-30：`full` 413 ms、`selective` 23 ms（降幅约 94%） | `evidence/12` |
| Milvus flush 配额 | 本包**只引用** CI 既有行为级验证（连续两次 flush，第二次 ≤ 3 s 判据；出厂 0.1 qps ⇒ 拖到 70+ 分钟 ⇒ 撞 90 min job 上限 ⇒ merge-gate 基线不完整 ⇒ 门禁误报） | `evidence/12` |

## 6　S3 资源需求清单（逐项：已获准 / 未获准 + 谁能解）

### 6.1 实例与端口

| # | 需求 | 目标（沿用 R20 `isolated-synthetic`） | 本机现状 | 状态 | 谁能解 |
|---|---|---|---|---|---|
| 1 | PG 独立实例 ×4 | 5437 / 5438 / 5439 / 5440 | **无监听** | **未获准** | 环境方（配额）+ B05（登记） |
| 2 | Milvus 独立实例 ×4 | 19601 / 19602 / 19603 / 19604 | **无监听** | **未获准** | 环境方 + 运维 |
| 3 | Neo4j 独立实例 ×4 | 17688 / 17689 / 17690 / 17691 | **无监听** | **未获准** | 环境方 + 运维 |
| 4 | PG 库 ×4 | `qa_metadata_test_v152_r20_a/_b/_c/_d`（须匹配 `qa_metadata_test*`） | 不存在（可建） | 未获准（随实例） | 环境方 + DBA |
| 5 | Milvus 逻辑库 ×4 | `qa_v152_r20_a/_b/_c/_d`（非 `default`） | 19530 上不存在 | 未获准（随实例） | 运维 |
| 6 | Neo4j 逻辑库 | 每实例 1 个（守卫按 `host:port` 判定，不按库名） | — | 未获准（随实例） | 运维 |
| 7 | PG 账号 | 需对 4 个库有建库/读写权（现有本地 dev 账号 `qa_user` 可复用，**口令脱敏**） | 现有账号仅覆盖 5434 单实例 | **部分已获准**（账号可复用，**绑定新实例需确认**） | DBA / 环境方 |
| 8 | Neo4j 账号 | 4 个实例各自的 bolt 账号 | 现有账号仅覆盖 7688 | 未获准（随实例） | 运维 |
| 9 | Milvus 端口白名单 | `B03_ALLOWED_MILVUS_PORTS` = `19601,19602,19603,19604`，**写进每个组 env**（ambient 会被剥离） | 未设 | 未获准 | 环境方（本包给出取值） |
| 10 | 镜像 digest | `B03_IMAGE_DIGEST` 四组**一致**（或四组全空）；另需 `B03_DEPENDENCY_LOCK_SHA256` 一致 ⇒ runtimeFingerprint 一致 | 未取值 | **未获准** | 发布负责人（冻结候选镜像） |
| 11 | 四组 env 文件 | `--env-file` 的 JSON：4 组各自的 `TEST_DATABASE_URL` / `TEST_NEO4J_URI` / `MILVUS_URI` / `MILVUS_TEST_DB_NAME` / `QA_TEST_PG_RESET` / `WIKI_BATCH_VECTOR_DELETE_ENABLED` / `WIKI_VECTOR_SYNC_ENABLED=true` | 未产出 | 未获准 | 本包（资源到位后产出） |
| 12 | 恢复窗口 / 快照 / 回滚授权 | 独立窗口 + 快照目标 + 回滚权限 + 退出条件 + 审批人 | **无登记** | **未获准（硬阻断）** | **发布负责人 + 运维** |
| 13 | 恢复演练执行 | R18 `恢复对账.md` 的对账表逐行填写 | 未执行 | 待验 | 发布负责人 + 运维 + D 总控 |
| 14 | 12 键的实例绑定 | 每个键 ↔ 实例/数据集/配置指纹 | 键唯一性已过（`evidence/11`），**实例绑定未做** | **待补**（`B5/B08-KEYS`） | B08 执行 + 业务负责人确认语义 |

### 6.2 开关矩阵（与组定义一致，`evidence/03` S4 已按此通过）

| 组 | `QA_TEST_PG_RESET` | `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `WIKI_VECTOR_SYNC_ENABLED` |
|---|---|---|---|
| A | `full` | `false` | `true` |
| B | `selective` | `false` | `true` |
| C | `full` | `true` | `true` |
| D | `selective` | `true` | `true` |

> **缺口 #8 已裁决为「无冲突」**：CI 的 ambient `QA_TEST_PG_RESET=selective` **不影响**四组口径（`ISOLATION_ENV_VARS` 剥离 ambient ⇒ 按组 env 显式设值）。**四组设计不变。**

## 7　矛盾与差异登记（**如实登记，未改平**）

| # | 事项 | 观察 | 处置 |
|---|---|---|---|
| **C-1** | 场景 S3「重复组」未覆盖重复组分支 | `evidence/03` S3 标注意图为"validateMatrix 重复组"，但实际消息是 `不同组共用 PG 服务（pgService）` ⇒ **共享 PG 服务在 `validateMatrix` 之前就抛错**，重复组分支**未走到** | **待验**：该分支本轮未被覆盖；不改 `evidence/03`，在覆盖度表（`design.md §3.2`）登记为未覆盖 |
| **C-2** | 同一 dump 文件体量两处不一致 | `evidence/06` 目录清单：`qa_metadata_test_20261014_2322.dump` = **312 891 B**；`evidence/10` `pg_restore` 计时行：**212 311 B** | **待验**：可能是不同副本/不同格式（custom vs plain）；恢复量级估算按**更大的** 312 891 B 取（两者都 < 1 s，不影响结论） |
| **C-3** | 环境标识与 R20 冻结快照**不一致** | R20 CSV `isolated-synthetic`：库名 `qa_metadata_test_v152_r20_*`、neo4j 主机写法 `localhost`、`runtimeFingerprint` = `f7069bf1e48cb6eb`、environmentId `A-ef5eccc0dbcc`；本轮探针 S4：库名 `qa_metadata_test_q4b08_*`、neo4j `127.0.0.1`、`8130edd103235b9f`、`A-0f6be056e74a`。`switchFingerprint` 两边**一致**（A=`7b8ddf3ad533`） | **口径差异（非缺陷）**：正式实测必须**重新冻结 4 个 environmentId**（或严格复刻 CSV 的库名/主机写法 + 同一依赖版本），否则 `group-matrix.csv` 的 environmentId 与 R20 快照对不上。**待验** |
| **C-4** | PG 夹具耗时本机 vs CI | 本机 `full` 851.8 ms vs CI 注释 413 ms（`evidence/12`） | 已由 `evidence/12` 自注：**8 包同机并行 + 本机 PG 卷 7.1 G ⇒ 计时含排队**，非纯 TRUNCATE 成本 ⇒ **不可直接与 CI 数字比较** |
| **C-5** | 两处「PG 体量」不是同一对象 | `evidence/05` 的 376 MB 是**当场** `pg_dump` 共享 5433 的结果；`evidence/08` 的 19 MB ×4 是 `backups/pg/` 里的**历史备份文件** | **登记**：比较时勿混用；组级库口径以 `evidence/05` 的 0.8 MB 为准 |
| **C-6** | 探针脚本内含**明文本地口令** | `tools/q4b08_matrix_probe.py` 的 `LOCAL_PG` 字典写死了本地 dev 口令（与 `backend/.env` 的本地 dev 口令一致；`backend/.env` 本身在 `.gitignore` 内） | **脱敏待办**：正式执行前应改为环境变量注入。**本包不改已提交产物**（硬规则 2），登记于此并上报 |

## 8　待验项清单（缺证 ⇒ 明确写「待验」）

| # | 待验项 | 谁能补 |
|---|---|---|
| T-1 | **Neo4j 恢复耗时量级**（三面里唯一未测） | 运维（需窗口授权） |
| T-2 | 守卫分支：重复组 / `runtimeFingerprint` 不一致 / `environmentId` 重复或缺失 / 非回环主机旁路 | B08 执行（资源到位后补探针） |
| T-3 | **真实四组实例**的备份存在性与恢复脚本验证（`scripts/verify_backup_restore.sh` 当前只针对单库） | 环境方 + 运维（不改脚本属产品改动） |
| T-4 | 冻结候选镜像的 `B03_IMAGE_DIGEST` 与 `B03_DEPENDENCY_LOCK_SHA256` 取值 | 发布负责人 |
| T-5 | 恢复窗口授权、审批人、工单号、退出条件 | **发布负责人 + 运维** |
| T-6 | 四组 env JSON 的实际取值与注入方式（`--env-file`） | 环境方 + B08 |
| T-7 | 12 键 ↔ 实例/数据集/配置指纹的绑定（`B5/B08-KEYS` 收口） | B08 + 业务负责人 |
| T-8 | 12 组串行实测的**实际**墙钟（估算 30–49 h 未经实测） | 实测产出后回填 |

## 9　脱敏声明

- 本目录所有文档**不含任何口令**；连接串一律写作 `postgresql+asyncpg://qa_user:***@localhost:5434/<db>`。
- 引用的 `backend/.env` 内容**只取键名与非敏感值**；`SECRET_KEY` / `NEO4J_PASSWORD` / `MINIO_ROOT_PASSWORD` 等**未抄录**。
- `evidence/` 中的既有读数为抢救产物，本包**未改写**；其中若含敏感信息，以 `.gitignore` 与既有提交状态为准（本次核对未见明文口令出现在 13 份 evidence 中）。
- 探针脚本内的明文口令见 §7 C-6（**待办**）。
