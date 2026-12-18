# D01 · V1.4 数据授权与调度身份复验 — 验证记录

环境别名：PG `localhost:5434/qa_metadata_test_v14d01`（**专属可销毁**，5434 = 测试库
SSOT）+ Neo4j `bolt://localhost:7688`（独立实例）+ Milvus `qa_v14d01`（库名隔离）。
**MySQL** `127.0.0.1:3306`（只读）。**Oracle**：本机**无实例**（1521 未监听）⇒ 标待验。

命令统一走互斥锁（`/tmp/qa_pytest_lock.py`）⇒ 同机串行。

## 1. 命令与退出码

| # | 命令（`backend/` 下） | 结果 | 退出码 | 日志 |
|---|---|---|---|---|
| 1 | `./run_d01_tests.sh -q app/tests/unit/test_v14_d01_asset_key_dialects.py app/tests/unit/test_v14_d01_identity_inventory.py app/tests/integration/test_v14_d01_role_snapshot.py app/tests/integration/test_v14_d01_joint_surfaces.py` | **49 passed** | 0 | `evidence/v14-new-suites.log` |
| 2 | `./run_d01_tests.sh -q app/tests/integration/test_table_acl_end_to_end.py test_agent_scheduler_identity.py test_p0_09_t01_asset_key_gate.py test_p0_01_v13_scope_proof.py test_p0_01_v13_dialect_execution.py test_p0_01_v13_failure_isolation.py test_p0_01_acceptance.py test_p0_01_cross_entry_matrix.py test_p0_01_execution_wiring.py` | **89 passed** | 0 | `evidence/p001-nine-suites.log` |
| 3 | `./run_d01_tests.sh -q app/tests/unit/test_test_db_url_guard.py app/tests/unit/test_no_production_host_in_tests.py` | **22 passed** | 0 | `evidence/guards.log` |
| 4 | `uv run ruff check <本包 7 个文件>` | **All checks passed** | 0 | — |
| 5 | `git diff --check` | 无行尾空白 | 0 | — |
| 6 | `python -m scripts.p0_01_schedule_identity_drill run --evidence-dir <证据目录> --keep` | 退出码 0 | 0 | `evidence/`（随后清场 16 行） |
| 7 | `python -m scripts.v14_d01_identity_inventory inventory --evidence-dir <证据目录>` | 退出码 0 | 0 | `identity-inventory-summary.json` |
| 8 | `python -m scripts.v14_d01_identity_inventory production-steps` | 退出码 0 | 0 | `production-schedule-identity-steps.md` |

⚠️ **全量 unit 套件未跑**（已知 IO 挂起，不作门禁）⇒ 改用**定向套件**
（命令 #1/#3）。本包**未 push** ⇒ CI 全量门禁与覆盖率由合并后 CI 给出。

## 2. D01.01 —— 同名不同 Owner / 同名跨源 的完整映射

用例：`backend/app/tests/integration/test_v14_d01_role_snapshot.py`（9 例，全绿）。

| 断言 | 实测 | 结论 |
|---|---|---|
| **同名不同 Owner**：`PURCHASE.PURCHASE_ORDER` 与 `FINANCE.PURCHASE_ORDER` 是**两个键** | 授权行确实在表里（`v1:UNKNOWN:THBI:FINANCE:PURCHASE_ORDER` ∈ `grantedAssetKeys`），但**不兑现任何对象** ⇒ 可见集合仍是 {PO, PO_LINE} | PASS |
| **同名跨源**：`THBI` vs `THBI2`（同名同 owner 同表名，只有 database 段不同） | A 的主体在 `THBI2` 上可见集合 = **空**；且 A 的授权键**全部**含 `:THBI:`、**不含** `:THBI2:` | PASS |
| **跨组织**：A 的主体在 B 的数据源上什么都看不到 | `scopeAonB.visibleCodes == ()` | PASS |
| **角色码按组织分叉** | `v14_buyer_a` / `v14_buyer_b` ⇒ 角色授权不跨组织（`roles.code` 全局唯一，共用会让 A 的授权落到 B 成员身上） | PASS |

**完整映射落盘** → `role-snapshot.json` / `role-snapshot.csv`（见 §7）。

## 3. D01.02 —— 三方言标识规则 + 视图歧义 + 解析来源

### 3.1 标识规则（纯函数层，可离线复跑）

用例：`backend/app/tests/unit/test_v14_d01_asset_key_dialects.py`（28 例，全绿）。

| 断言 | 实测 | 结论 |
|---|---|---|
| 未加引号按方言折叠 | Oracle → `PURCHASE_ORDER`（大写）；MySQL / PostgreSQL → `purchase_order`（小写） | PASS |
| 同一字面量在 Oracle 与 PG 下折叠**不同** | `ORDER_DETAIL` vs `order_detail` ⇒ 键**不可跨方言复用** | PASS |
| 加引号原样保留 | `"Purchase_Order"` 在三个方言下均保留 | PASS |
| `OWNER.TABLE` / `"Owner"."Table"` / 裸名 / `db.owner.table` 四种形态 | owner + name 分别按方言折叠；裸名 owner 为空串；三段式取后两段 | PASS |
| 脏引用 ⇒ `None` | `""` / `"   "` / `"."` ⇒ `None`；**引号不配对**（`"`）⇒ 按未加引号处理、名字保留残缺引号（**刻意不返回 None**：残缺引号在目录里匹配不到任何条目 ⇒ 解析链按「无法唯一解析」fail-closed） | PASS |
| 规范键**不含 datasourceId** | `canonicalAssetKey` 对 ds1/ds2 **相同**；但 `sameAsset` 必须区分数据源 ⇒ 隔离靠 `datasource_id` 列 + 目录上下文 | PASS |
| 规范键段序可逆 | `v1:TABLE:THBI:PURCHASE:PURCHASE_ORDER` ⇒ `parseCanonicalAssetKey` 可逆 | PASS |
| 脏规范键 ⇒ `None` | 段数错 / 版本错 / 未知对象类型 ⇒ `None` | PASS |
| `VIEW` 与 `TABLE` 的键**不同** | 同名同库同 owner，类型不同 ⇒ 键不同（授权侧与引用侧口径一致） | PASS |
| owner 限定的引用被**保留** | `PURCHASE.PURCHASE_ORDER` 与 `FINANCE.PURCHASE_ORDER` 在 owner 感知口径下**可区分** | PASS |
| 裸名口径下同名跨 owner **不可区分** | 两表都塌成 `ORDER_DETAIL` ⇒ 这正是资产键存在的理由 | PASS |

### 3.2 视图歧义

**复用 V1.3 证据**：Oracle/MySQL/PG × 5 场景的台账
（`Harness/changes/2026-12-16-v13-d01-p0-01/dialect-execution.csv`，15 行）已含
`view_unresolved` 场景（目录标 `VIEW` 但无基表依赖 ⇒ **fail-closed 拒绝**）。

⚠️ 本轮**未改方言路径**（`git diff --stat 7a1e23cf..55a8f2db` 对
`data_table_keys` / `data_asset_key` / `data_permission_*` / `data_access_guard`
**零差异**）⇒ 按总控 §1「已有同版有效证据不重跑」**不重跑**该台账。

### 3.3 解析来源（**本轮唯一生产改动**）

用例：`test_v14_d01_role_snapshot.py::test_v14_d01_resolution_sources_cover_three_subject_types`
+ `..._resolution_source_records_only_three_subject_types`。

| 断言 | 实测 | 结论 |
|---|---|---|
| `PO` 的来源 = **并集** | `frozenset({"USER", "ORGANIZATION"})`（USER 直授 + 组织授权**共同**兑现同一键） | PASS |
| `PO_LINE` 的来源 | `frozenset({"ROLE"})` | PASS |
| 来源值域**只**是三类主体 | 每个键的来源 ⊆ `{USER, ROLE, ORGANIZATION}` | PASS |
| `full` 档（admin）**无**来源 | admin 提前返回 `fullAccess=True`，不读授权行 ⇒ 来源为空是**正确**的 | PASS |
| `none` 档**无**来源且无授权键 | `grantedAssetKeys == frozenset()` | PASS |

### 3.4 组织权限版本

每格快照记录 `policyVersion`（`readVersion(datasourceId=…)` 的全局/按源版本最大值）。
隔离库 `permission_policy_version` 无行 ⇒ 实测 **0**。

⚠️ **诚实登记**：`0` 表示「该表在隔离库没有基线行」，**不**表示「版本未变」，
**不得**据此推断生产版本。生产版本须在生产侧读取。

## 4. D01.02 —— 调度主体（D01-C02）

**复用 V1.3 证据**（`p0_01_schedule_identity_audit` + `test_agent_scheduler_identity.py`）：
身份不可还原（`user_id` 为 NULL / 用户被删 / 用户停用）⇒ **跳过该次执行并落
error 运行日志**，**不回落 system、不提升权限**。

本轮以**只读盘点**复验（命令 #6/#7），隔离副本实测：

| 启用状态 | total | ok | null_identity | invalid_user | source_conflict | pending |
|---|---:|---:|---:|---:|---:|---:|
| active | 4 | 1 | 1 | 1 | 1 | **2** |
| inactive | 2 | 1 | 1 | 0 | 0 | 1 |
| 合计 | 6 | 2 | 2 | 1 | 1 | 3 |

**总数对账**：`total == statusSum`（6 == 6）✅；`active + inactive == total`
（4 + 2 == 6）✅；`activePending == 2 > 0` ⇒ **`releaseGate = BLOCK`**（不放行）。

**资产歧义**：`multi_match` 1 + `zero_match` 1 = **2**（同名跨 owner / 目录里没有）。

**生产**：**数字未知**（未核对）⇒ 本包**不写零、不放行**；只读步骤见
`production-schedule-identity-steps.md`。

## 5. D01.02 —— 真实源缺失（**待验**，不填零）

| 方言 | 真实实例 | 状态 |
|---|---|---|
| PostgreSQL | 本地测试库（隔离 schema） | 可执行 ✅ |
| MySQL | `qa-mysql-demo` `127.0.0.1:3306`（**只读**） | 可执行 ✅ |
| **Oracle** | **本机无实例（1521 未监听）** | ⚠️ **待验**（外部） |

⚠️ Oracle 的执行结论**不能**用 PG / MySQL 推算（任务书 D01-C04）⇒ 沿用 V1.3
台账的 `notExecutedReason` + `rerunCommand` 列，**不填零**。

## 6. D01.03 —— 最小读取范围 + 分组数量 + 脱敏记录

### 6.1 读取范围（最小）

只读四张元数据表 + 两张授权台账：
`agent_schedule` / `agent_definition` / `users`（身份核对）、
`data_permission_grant` / `data_permission_asset_claim` / `schema_cache`（歧义盘点）。
**不读任何业务库**；**不造数、不清场** ⇒ 可指向只读副本。

### 6.2 脱敏（实测零泄漏）

`identity-inventory.csv` 逐条记录的 `schedule_id` / `agent_code` / `owner_code`
**全部哈希化**：

```
schedule_ref,agent_ref,owner_ref,is_active,status,status_label,needs_backfill
SCH-7902699b,AGT-9f9441c3,OWNER#5dbea10c,active,ok,有效,no
SCH-2c624232,AGT-9f9441c3,OWNER#5dbea10c,active,null_identity,缺失,yes
SCH-19581e27,AGT-9f9441c3,OWNER#5dbea10c,active,invalid_user,失效,yes
SCH-4a44dc15,AGT-00428376,OWNER#4e89310a,active,source_conflict,来源冲突,no
SCH-4fc82b26,AGT-9f9441c3,OWNER#5dbea10c,inactive,ok,有效,no
SCH-6b51d431,AGT-00428376,OWNER#4e89310a,inactive,null_identity,缺失,yes
```

实测 `grep -c "PROCUREMENT_DEPT\|drill-owner\|DRILL_ORG_OWNER"` ⇒ **0**（零泄漏）。
保留的只有**核对结论本身**（状态 + 启用标志），不含标识。

### 6.3 分组数量 + 对账

`identity-inventory-summary.json` → `groupedCounts`（见 §4 表）+ `reconciliation`。
**对账成立**：`totalMatchesStatusSum` ✅、`activePlusInactiveEqualsTotal` ✅、
`releaseGate = BLOCK`。

### 6.4 「空结果 ≠ 干净」

实测：盘点到 **0** 条时 `releaseGate = NOT_RECONCILED`（**不判 PASS**）⇒ 不会拿
「没查到」当「没问题」去放行。（用例 `test_empty_inventory_is_not_reconciled_not_pass`）

### 6.5 生产待验清单

`production-schedule-identity-steps.md`（命令 #8 生成）⇒ 只读步骤 + 四条判据 +
补录写操作需单独审批。**生产数字未知 ⇒ 不写零。**

## 7. D01.04 —— 三面联验（目录统计 / 模型上下文 / 执行层）

用例：`backend/app/tests/integration/test_v14_d01_joint_surfaces.py`（6 例，全绿）。

| 面 | 断言 | 实测 | 结论 |
|---|---|---|---|
| **目录统计** | `partial` 档统计 = {PO, PO_LINE} | `visible == ("PO","PO_LINE")`；MATERIAL / GR / SUPPLIER / NCR **均不在** | PASS |
| **目录统计** | `none` 档统计**全空** | `visible == ()`、`queryable == ()` | PASS |
| **模型上下文** | 无权对象的 **`source_table` 名字**不进候选类 | `PURCHASE.ITEM_MASTER` / `PURCHASE.GOODS_RECEIPT` 均**不在** `keptTables`；被收窄数记入 `tableAclFiltered` | PASS |
| **模型上下文（异常）** | 授权不可用 ⇒ **必须披露** `acl_unavailable` | `disclosure["tableAclSkipped"] == "acl_unavailable"`、`tableAclFiltered == 0` | PASS |
| **执行层** | 召回 fail-open 时执行层**仍拒绝**无权表 | `assertTablesAllowed` 抛 `TableAccessDenied` | PASS |
| **联验** | 三面口径**一致** | 目录 {PO, PO_LINE} ≡ 召回 {PURCHASE_ORDER, PURCHASE_ORDER_LINES}；ITEM_MASTER / GOODS_RECEIPT 两面都不在 | PASS |

⚠️ **口径留痕（只登记，不改）**：召回层在授权不可用时 **fail-open + 披露**
（既有设计，`recall_datasource_filter` 的 docstring 明写「不是安全边界」）⇒
此时无权对象的 `source_table` **可能**进候选类。本包**不改**该口径
（属 D03 / D04 范围）⇒ 记入 D07 差异台账。

## 8. 原包回归边界（6 / 2 / 0）

`role-snapshot.json` 逐格 `visibleCount`：

| 数据源 | 组织 | profile | 可见 | 可查 | 维护 |
|---|---|---|---:|---:|---:|
| `v14-d01-thbi-a` | ORG_A | full | **6** | 5 | 6 |
| `v14-d01-thbi-a` | ORG_A | partial | **2** | 2 | 0 |
| `v14-d01-thbi-a` | ORG_A | none | **0** | 0 | 0 |
| `v14-d01-thbi-b` | ORG_B | full | **6** | 5 | 6 |
| `v14-d01-thbi-b` | ORG_B | partial | **2** | 2 | 0 |
| `v14-d01-thbi-b` | ORG_B | none | **0** | 0 | 0 |

⇒ 与 V1.3 冻结契约 ``p0-01-scope-v1`` 的 6 / 2 / 0 **逐格对齐**
（`full` 档可查 5：NCR 无头类 ⇒ 不可查，仅维护可见）。

## 9. 回归与守卫

| 集合 | 结果 | 退出码 |
|---|---|---|
| 本轮新增四套件 | **49 passed** | 0 |
| P0-01 既有九套件（含 V1.3 三个取证套件） | **89 passed** | 0 |
| 守卫 R3/R4 + 生产主机/账号守卫 | **22 passed** | 0 |
| `ruff check`（本包 7 文件） | All checks passed | 0 |
| `git diff --check` | 无行尾空白 | 0 |

**生产改动的回归面**：`EffectiveAssetAccess` 新增字段是**纯增量**（末尾、有默认值）
⇒ 既有 2 个构造点与 8 处消费点（`recall_datasource_filter` /
`business_object_scope` / `sensitive_access_gate` / `history_visibility` /
`object_workbench_access` / `data_permission_resolver`）**均不改判定** ⇒
九套件全绿即证。

## 10. 未执行 / 待外部条件（**不得以空报表充数**）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| **Oracle 真实执行（行/列）** | 本机无实例（1521 未监听）；业务源只读且不外发 | 沿用 V1.3 台账 `dialect-execution.csv` 的 `rerunCommand` 列 |
| **生产调度身份核对（真实数）** | 生产数**未知**；需维护窗口 + 只读副本 | `production-schedule-identity-steps.md` |
| **生产补录写操作** | 需审批 + 备份，不在 D01 范围 | `p0_01_schedule_identity_audit apply`（审批后） |
| **全量 unit 套件** | 已知 IO 挂起（不作门禁） | 定向套件（§1 命令 #1/#3） |
| **CI 全量门禁与覆盖率** | 本包**未 push** | 合并后 CI 跑（80% 门槛不变） |
| **召回层 fail-open 残留面** | 既有口径，属 D03 / D04 范围 | **只登记**，本包不改（§7） |
