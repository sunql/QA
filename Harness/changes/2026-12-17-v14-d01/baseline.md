# D01 · V1.4 基线与复用清单

## 1. 基线

| 项 | 值 |
|---|---|
| 仓库 | `sunql/QA`（本仓 `qa-system`） |
| 基线提交 | `origin/main` = **`55a8f2db`**（`fix(fix-02): B04 · V1.4 特征规则缓存三层修复`） |
| 本包提交 | **`59507252`**（`feat(p0-01): D01 · V1.4 角色快照…`） |
| 分支 | `feat/v14-d01`（工作区 `.worktrees/v14-d01`；**未 push**） |
| 任务书基线声明 | `29e189eb`（任务书正文写的基线）⇒ 本包实际基于更新的 `55a8f2db`（V1.3 已合入） |
| 前序包（复用） | V1.3 D01 = **`7a1e23cf`**（P0-01 取证包，生产代码零改动） |

## 2. 复用（**不重做**）

### 2.1 V1.3 D01 的既有证据（直接引用，未重跑）

| 产物 | 位置 | 本包用途 |
|---|---|---|
| `scope-proof.json`（6/2/0 + `directoryHandoff`） | `Harness/changes/2026-12-16-v13-d01-p0-01/` | 冻结契约 `p0-01-scope-v1` 的**对照基线**；本包快照与其逐格对齐（`verification.md` §8） |
| `asset-check.csv` | 同上 | 单数据源逐条资产键台账 ⇒ 本包扩为**两组织**快照 |
| `identity-audit.csv` + `evidence/identity-audit-summary.json` | 同上 | 调度身份台账 ⇒ 本包改出**只读 + 脱敏**对偶（`identity-inventory.*`） |
| `dialect-execution.csv` / `.json`（15 行） | 同上 | 三方言 × 5 场景（编译 / 执行**分别记账**）⇒ 本包未改方言路径 ⇒ **不重跑** |
| `production-schedule-identity-steps.md` | 同上 | 生产只读步骤 ⇒ 本包由新脚本重新生成（`scripts/v14_d01_identity_inventory.py production-steps`） |

### 2.2 生产代码（**未改判定逻辑**）

| 模块 | 用途 |
|---|---|
| `data_permission_asset_service.resolveEffectiveAssets` | 有效授权集 + **解析来源**（本轮唯一改动点） |
| `data_permission_object_scope.deriveObjectScope` | 可见 / 可查 / 可维护判定 |
| `business_object_scope.resolveObjectDirectoryScope` | 目录统计面（生产权威口径） |
| `data_asset_key.canonicalAssetKey` / `foldIdentifier` / `parseAssetKeyReference` | 资产键与方言标识规则 |
| `data_asset_catalog.buildAssetCatalog` / `defaultOwnerFor` | 权威目录 → 目录条目解析 |
| `data_table_keys.extractReferencedRefs` / `extractReferencedTables` | SQL 引用抽取（owner 感知 / 裸名） |
| `recall_datasource_filter.applyTableAclRecallFilter` / `filterClassesByAssetKeys` | 模型上下文面（纵深第二层） |
| `data_access_guard.assertTablesAllowed` | 执行层守卫（真边界） |
| `policy_version_service.readVersion` | 组织权限版本 |
| `data_permission_grant_service.replaceSubjectTableGrants` | 授权写面（**未改**） |
| `p0_01_schedule_identity_audit._audit` | 只读身份核对（复用，**未改**） |
| `p0_01_asset_key_backfill._buildPlan` | 只读资产歧义计划（复用，**未改**） |
| `p0_01_schedule_identity_drill._purgeDrillRows` | 演练行清场（复用，**未改**） |

### 2.3 测试支撑（复用 V1.3 的 `_p001_v13_support`）

`mkDatasource` / `seedCatalog` / `mkObject` / `mkOntologyClass` / `grantAsset` /
`buildObjectAssetRows` / `objectAssetKeyMap` / `resetBusinessObjects` / `userScope`
⇒ **未改一行**；本包新增 `_v14_d01_support.py` 只做**增量**（组织 / 角色 / 用户
的幂等建法 + 两组织世界 + 脱敏 + 证据落盘）。

## 3. 与并行包的文件边界（**零重叠，已核**）

对 `feat/v14-*` 全部 10 个分支逐一比对（`git diff --stat 55a8f2db..<branch>`）：

| 并行分支 | 是否触及本包文件 |
|---|---|
| `feat/v14-a01` / `a04` / `b01` / `b04` / `b05` / `c01` / `c02` / `d02` / `d08` / `d09` | **否**（`data_permission_asset_service.py` / `business_object_scope.py` / `data_permission_object_scope.py` 零差异） |

⇒ 本包改动**不与任何并行包冲突**。

## 4. 未改动的 D01 边界文件（**逐个说明**）

| 文件 | 为何未改 |
|---|---|
| `data_table_keys.py` | 标识规则已由 `test_v14_d01_asset_key_dialects.py` 固化，**无缺陷** ⇒ 不改 |
| `data_access_guard.py` | 执行层判定正确（九套件全绿）⇒ 不改 |
| `data_permission_service.py` | 旧裸名口径与新资产口径**并存**（按源开关切换）⇒ 不改 |
| `policy_decision_recorder.py` | 权限指纹落库口径正确 ⇒ 不改 |
| `data_permission_object_scope.py` | 可见范围判定正确 ⇒ 不改 |

## 5. 环境与隔离

| 依赖 | 本包取值 | 纪律 |
|---|---|---|
| PG（测试） | `localhost:5434/qa_metadata_test_v14d01` | **专属可销毁**；5434 = 测试库 SSOT（5433 是开发库，已退役） |
| Neo4j | `bolt://localhost:7688` | 独立测试实例（生产是 7687 ⇒ 绝不可混） |
| Milvus | 库名 `qa_v14d01` | 共享实例、**库名隔离**（根 conftest 会覆写 `MILVUS_DB_NAME` ⇒ 用 `MILVUS_TEST_DB_NAME`） |
| MySQL | `127.0.0.1:3306` | **只读**，不建表不改数据 |
| Oracle | **无实例** | 标待验，不填零 |
| 并发 | `fcntl` 互斥锁 | 同机**只允许一个** pytest |

⚠️ **守卫**：测试代码**不读** `settings.databaseUrl`（R3）、**不硬编码**退役 DSN
组合（R4）；脚本**不含**生产主机 / 生产账号 ⇒ 守卫套件 **22 passed**。
