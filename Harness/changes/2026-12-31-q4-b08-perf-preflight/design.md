# Q4-B08 · design

> 任务包：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B08_四组性能资源与恢复预检.md`
> 性质：**只读预检设计**。本包不产生产品代码改动，只产出「四组资源可用性判定 + 恢复预检 + 资源需求清单 + 预检结论」。
> 依据：`baseline.md`（基线与本机实测）、`evidence/` 13 份只读取证（抢救产物，未改写）。

---

## 1　预检总览：四段式

| 段 | 目标 | 判定方式 | 产出 |
|---|---|---|---|
| **S1 四组资源预检** | A/B/C/D 四组各自的 pgIdentity / milvusIdentity / neo4jIdentity / imageDigest / 环境指纹，**哪些可用、哪些缺失、哪些会被守卫拒** | 以**守卫本身**为唯一判据（`b03_experiment_guard.validateMatrix` / `int08_group_runner.resolveGroupMatrix`） | `verification.md §2-§3` |
| **S2 恢复预检** | 恢复流程**能不能跑**：备份存在性、恢复耗时量级、窗口长度、**谁授权窗口** | 只读盘点 + 纯文件操作计时（不连库、不写库、不删数据、不执行恢复） | `verification.md §4` |
| **S3 资源需求清单** | 正式 12 组实测需要哪些实例/端口/库名/账号，逐项标 **已获准 / 未获准 + 谁能解** | 对照守卫硬约束逐条推导 | `verification.md §6` |
| **S4 预检结论** | **现在能不能开正式实测？差哪几项、缺了会怎样** | S1+S2+S3 汇总 | `summary.md §1-§4` |

## 2　S1 方法：为什么判据必须是守卫而不是"我算一算"

四组隔离是否成立，**由 `b03_experiment_guard` 单点判定**。理由：

1. 守卫是 R20 编排器的**真实前置闸**：`int08_group_runner.resolveGroupMatrix`（`:119-141`）先逐组调 `guard.resolveGroupEnv`，再调 `guard.validateMatrix`；任一不满足 ⇒ `GroupRunnerError` ⇒ **在执行任何 pytest 之前就退出**。
2. 守卫的隔离判定字段固定为 5 个（`b03_experiment_guard.py:294-312`）：`pgIdentity` / `pgService` / `milvusIdentity` / `milvusService` / `neo4jIdentity`；**任一字段两组相同即拒**。
3. ⇒ **不能手写"端口不同即通过"**：例如"4 个 PG 端口 + 1 个 Milvus 端口 + 4 个 Neo4j 端口"这种直觉组合会被 `milvusService` 拒；"同 PG 端口 4 个库名"会被 `pgService` 拒（本机当前正是这种形态）。

因此本包**不另写判定逻辑**，只构造输入 → 记录守卫的真实输出（拒绝原因 + 退出码）。探针脚本 `tools/q4b08_matrix_probe.py` 就是这个用途：**只调守卫与运行器的真实入口**，不连库、不起容器、不跑 pytest。

## 3　S1 场景矩阵设计

### 3.1 场景清单（13 份 evidence 的来源）

| 场景 | 构造意图 | 覆盖的守卫分支 | 结果 | 证据 |
|---|---|---|---|---|
| **S1** 本机真实资源（四组共用 5434/19530/7688） | 本机**当前唯一可得**的资源形态 | `_checkIsolation`（`pgService`） | REJECT exit 2 | `evidence/03` |
| **S2** 只给 A/B/C（缺 D） | 缺组 | `validateMatrix` 缺组分支 | REJECT exit 2 | `evidence/03` |
| **S3** 追加重复 A | 重复组 | `validateMatrix` 重复组分支 | REJECT exit 2（**但见 §3.2 差异登记**） | `evidence/03` |
| **S4** 全独立端口合成集（5437-5440 / 19601-19604 / 17688-17691） | 目标形态的**协议正例** | 全通过 | ACCEPT exit 0 | `evidence/03` |
| **S5** A 组 `QA_TEST_PG_RESET=selective` | 开关与组定义不符 | `resolveGroupEnv` 开关分支 | REJECT exit 2 | `evidence/03` |
| **S6** 单组用本包 `.env` 口径 | `.env` 只有 `DATABASE_URL` | `_parsePostgresTarget` 缺 `TEST_DATABASE_URL` | REJECT exit 2 | `evidence/03` / `evidence/04` |
| **S7** `TEST_DATABASE_URL` 指向 `q4b08`（非 `qa_metadata_test*`） | 非测试库 | `TEST_DB_PATTERN` | REJECT exit 2 | `evidence/03` |
| **S8** Milvus 19530 未设白名单/`CI=true` | 共享 Milvus 端口 | `_allowedMilvusPorts` | REJECT exit 2 | `evidence/03` |
| **E1** Milvus 同端口、仅逻辑库不同 | 隔离维度边界 | `milvusService` | REJECT exit 2 | `evidence/09` |
| **E2** Neo4j 同端口（仅库不同） | 隔离维度边界 | `neo4jIdentity` | REJECT exit 2 | `evidence/09` |
| **E3** PG 同端口、仅库名不同 | 隔离维度边界 | `pgService` | REJECT exit 2 | `evidence/09` |
| **E4** 四组独立端口但 C 组 `imageDigest` 不同 | 镜像同版 | `validateMatrix` digest 分支 | REJECT exit 2 | `evidence/09` |
| **E5** 四组独立端口 + digest 一致 | **目标形态** | 全通过 | ACCEPT exit 0 | `evidence/09` |
| **R1** `run` 命令在共享实例下的负例 | **编排器端到端负例** | 校验阶段 exit 2、**不执行 pytest、不写任何记录** | exit 2，`/tmp/q4b08_run_out` **不存在** | `evidence/13` |
| **G1/G2** `restore-check` 默认 / `selective` 负例 | 恢复后默认开关 | `validateRestoredDefaults` | exit 0 / exit 2 | `evidence/04` |

### 3.2 覆盖度自评（如实登记）

| 守卫分支 | 覆盖 | 备注 |
|---|---|---|
| 缺组 / 重复组 | 缺组 ✔；**重复组 ✘** | S3 的重复 A **未走到重复组分支**：共享 PG 服务在 `validateMatrix` 之前就被拒（消息为 `pgService` 而非「出现重复组」）⇒ 该分支**本轮未被覆盖**，登记为**待验**（`verification.md §7`） |
| `pgIdentity` / `pgService` | ✔ | S1、E3 |
| `milvusIdentity` / `milvusService` | ✔ | E1 |
| `neo4jIdentity` | ✔ | E2 |
| `imageDigest` 不一致 | ✔ | E4 |
| `runtimeFingerprint` 不一致 | **未覆盖** | 守卫允许为空或四组一致（S4 的 `8130edd103235b9f` 四组同值）；不一致分支**待验** |
| `environmentId` 重复/缺失 | **未覆盖** | 同上 |
| Milvus 端口白名单 | ✔ | S8 |
| 非回环主机 | **未覆盖** | 本包全部回环 |
| `QA_TEST_DB_ALLOW_REMOTE=1` 旁路 | **未覆盖** | 同上 |

## 4　S2 恢复预检设计

### 4.1 三条硬边界

1. **不执行恢复**：不 `pg_restore` 入库、不 `neo4j-admin database load`、不 `tar -x` 覆盖卷、不 `dropdb`。
2. **不删数据**：不删容器卷、不删备份文件、不 `TRUNCATE` 非本包专用库。
3. **只测量量级**：允许的写操作仅限**仓库外临时目录**（`/tmp`）与**丢弃输出**的纯文件操作（`pg_dump` 输出丢弃、`pg_restore -f -` 输出丢弃、卷打包输出丢弃）。

### 4.2 三段量级测法

| 段 | 测法 | 得到什么 |
|---|---|---|
| ① dump 侧 | `pg_dump` 到 stdout 并丢弃，计时 | **单组库导出**耗时与体量（组级库 vs 共享栈库的差别） |
| ② 恢复侧（PG） | `pg_restore -f -` 把 dump 展开成 SQL 文本、丢弃（**纯文件操作，不连库**） | **单组库恢复**耗时量级 |
| ③ 恢复侧（Milvus/卷） | 只读挂载卷并打包到 `/tmp`，计时 | **卷级恢复**耗时量级（untar 可比） |

### 4.3 明确**没有**测到的（缺口）

| 缺口 | 影响 | 处置 |
|---|---|---|
| **Neo4j 恢复耗时未测** | 三面里唯一没有量级的 ⇒ 窗口估算缺一角 | 登记为**待验**；不得用 PG/Milvus 的数字代填 |
| **真实四组实例的备份** | 四组库/实例尚不存在 ⇒ **无可恢复对象** | 资源到位后补做（见 §6 清单） |
| **恢复脚本未在四组形态上验证** | `scripts/verify_backup_restore.sh` 默认目标是 `backend/.env` 的库（单库），非四组 | 登记为**待验**（不改脚本；改脚本属产品改动，超本包授权） |
| **恢复窗口授权** | 无窗口、无审批人、无工单号 | **硬阻断**，解 = 发布负责人 + 运维 |

### 4.4 窗口长度估算（**估算，非承诺**）

| 依据 | 数值 | 来源 |
|---|---|---|
| CI integration 分片墙钟 | 38–61 分钟/片 | CI 参照 run `52864739358` |
| 分片数 | 4（排序后下标 mod 4） | `int08_group_matrix.py:190-207` |
| 每组（片串行） | 4 × 38–61 min ≈ **2.5–4.1 小时** | 计算 |
| 12 组（组串行） | **≈ 30–49 小时**（1.3–2.0 天连续） | 计算 |
| 单片超时上限 | 5400 s = 90 min | `int08_group_matrix.py:46` |

⇒ **恢复/实测窗口不能按"一个维护时段"批**：需要 **≥30 h 连续窗口**（建议 48 h），或由 D 线决策是否把片并行化（**属代码改动，不在本包授权内 ⇒ 登记为待决策项**）。

## 5　S3 资源需求清单设计

### 5.1 推导规则（逐条来自守卫硬约束）

| 需求 | 守卫依据 | 判定 |
|---|---|---|
| 4 个**不同** PG 端口 | `pgService` 比对（`:294-312`） | 每组 1 个 PG 服务 |
| 每组 1 个 `qa_metadata_test*` 库 | `TEST_DB_PATTERN`（`:45`、`:113-125`）；测试夹具 `_assertTestDatabase`（`_pg_support.py:55-73`） | 库名 `qa_metadata_test_<组>` |
| 4 个**不同** Milvus 端口 | `milvusService` 比对 | 每组 1 个 Milvus 实例（etcd+minio+standalone） |
| 每组 1 个 Milvus 逻辑库（非 `default`） | `_requireNonDefaultDb`（`:113-125`） | `qa_v152_r20_<组>` 之类 |
| 4 个**不同** Neo4j 端口（**不得 7687**） | `_parseNeo4jTarget`（`:187-199`）拒绝默认端口 7687 | 每组 1 个 Neo4j 实例 |
| 4 组 `imageDigest` **一致** | `validateMatrix` digest 分支（`:328-370`） | 四组同镜像同 digest（或全空） |
| 4 组 `runtimeFingerprint` **一致** | `validateMatrix`（`:328-370`） | 四组同依赖版本 ⇒ 同镜像同 lock |
| 开关与组定义一致 | `resolveGroupEnv`（`:223-285`） | A(full,false) B(selective,false) C(full,true) D(selective,true)，`WIKI_VECTOR_SYNC_ENABLED` 恒 true |
| 白名单/远端开关写进组 env | `ISOLATION_ENV_VARS` 剥离 ambient（`int08_group_runner.py:41-57`） | `B03_ALLOWED_MILVUS_PORTS` 等**必须**在 `--env-file` 里 |

### 5.2 状态三分（每项都标）

- **已获准**：有授权记录且本轮只读复核通过；
- **未获准**：无授权记录（硬阻断/待补）；
- **谁能解**：责任角色（沿用 D01 审批清单的「谁能批（角色）」口径）。

## 6　S4 结论设计

结论只允许三种，且必须落到**可执行的下一步**：

| 结论 | 含义 |
|---|---|
| **可开跑** | 四组资源全部到位且守卫 ACCEPT、恢复窗口已授权 ⇒ 给出开跑前置清单 |
| **不可开跑（差 N 项）** | 逐项列出缺什么 + 缺了会怎样 + 谁能解 ⇒ 本包实际结论 |
| **待验** | 证据不足以下结论 ⇒ 写明补证动作与补证人 |

**禁止**的写法：把"端口通"写成"获准可用"；把合成快照的 ACCEPT 写成"四组可跑"；把"计划可用"写成"已验证可用"。
