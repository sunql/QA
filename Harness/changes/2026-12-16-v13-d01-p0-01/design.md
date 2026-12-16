# D01 · P0-01 授权范围与调度身份复核 — V1.3 设计

## 1. 本轮性质与改动归属

D01 是**复验 + 取证**包：V1.2 批次（P0-01 T01–T08）已把授权范围、调度身份、
执行守卫落地。本轮按任务书 §3 的 D01.01–D01.04 逐项复跑并补齐**取证缺口**，
**只有确认缺陷后才最小改动**。结论：**未发现需要改生产代码的缺陷 ⇒ 生产代码零改动**。

| 文件 | 改动 | 归属 |
|---|---|---|
| `backend/app/tests/_p001_v13_support.py`（新） | D01 共享夹具：真实数据源/目录/主体/资产授权/业务表 + 对象→资产键推导 + 证据落盘 | D01 |
| `backend/app/tests/integration/test_p0_01_v13_scope_proof.py`（新） | D01.01 / V13-01：三组夹具 + 两种扩权反证 | D01 |
| `backend/app/tests/integration/test_p0_01_v13_dialect_execution.py`（新） | D01.02 / V13-02：三方言 × 五场景，编译与执行分别记账 | D01 |
| `backend/app/tests/integration/test_p0_01_v13_failure_isolation.py`（新） | D01.04：生成 / 重排 / 导出三面 | D01 |
| `backend/scripts/p0_01_schedule_identity_drill.py`（新） | D01.03：隔离副本演练 CLI（造数→只读核对→落盘→清场）+ 生产只读步骤 | D01 |

无迁移、无数据写入（隔离库内）、无接口契约变更、无生产发布。

## 2. 口径沿用（冻结契约 `p0-01-scope-v1`）

### 2.1 对象 → 完整资产键（目录稳定键）

```
BusinessObject.header_class_id
  → OntologyClass.source_table            （"OWNER.TABLE"）
  → parseAssetKeyReference(source_table, dialect=…)   （按方言折叠 + 去引号）
  → AssetCatalog.resolve(name, owner=…)   （权威目录 schema_cache）
  → canonicalAssetKey(AssetKey(dsId, database, owner, objectType, name))
  → "v1:<objectType>:<database>:<owner>:<name>"
```

⚠️ **映射是「按数据源上下文」的**：`ontology_class` 没有「类 → 数据源」绑定列，
同一个 `source_table` 在不同数据源下解析出**不同的资产键**（`database` 段不同）。
⇒ 目录必须显式选定上下文数据源后再算范围；这正是「数据源交叉不扩权」成立的前提。
调用方（D02 目录接口）必须显式选定上下文数据源后再算范围；这正是「数据源交叉不扩权」成立的前提。

### 2.2 可见范围判定（复用 `deriveObjectScope`）

- `queryable`：对象资产键非空 且（`fullAccess` 或 全部必需键 ∈ 有效授权集）；
- `maintenance`：主体具备维护权限即可维护（与可查询**分开**判定）；
- `visible` = 可查询 ∪ 可维护；
- **附属域不参与判定**（主域/附域只表归属）；
- **未绑类**（`header_class_id IS NULL` 或头类未绑源表）⇒ 资产键为空 ⇒ 不可查询。

### 2.3 执行层口径（未改动）

`data_access_guard.assertTablesAllowed` 仍是唯一安全边界：
scope 缺失 ⇒ 503；计划源 ≠ 执行源 ⇒ 拒绝；目录缺失/解析失败 ⇒ 503；
未授权资产 ⇒ 403；未授权列 ⇒ 403；脱敏列被表达式/别名改写 ⇒ 403；
行谓词在**聚合前**注入源关系。

## 3. D01.01 —— 授权范围复验（V13-01）

### 3.1 V1.2 的缺口（本轮补什么）

| 缺口 | 证据 | 本轮补法 |
|---|---|---|
| 三组夹具是**纯函数 + 静态 JSON**，没有任何**真实授权行**参与 | `unit/test_p0_01_object_scope_fixtures.py` | 用真实 `data_permission_asset_grant` 行 + 真实目录 + 真实主体复跑 |
| 「数据源交叉」**未覆盖** | 夹具只有单一数据源别名 `fixture-thbi` | 加第二个数据源（同 owner + 表名、**不同 database**）做反证 |
| 「同名异 owner」只到**判定层** | `test_c01_same_name_other_owner_denied` | 额外授予同名异 owner 的资产键 ⇒ 断言可见集合**不变** |
| 「主体 / 资产键 / 授权时点 / 可见集合」**无落盘台账** | 无 | `scope-proof.json` + `asset-check.csv` |

### 3.2 隔离副本（真实行）

- 两个 Oracle 口径数据源：`THBI`（契约夹具的库）与 `THBI2`（**同 owner + 同表名**）；
- `THBI` 的目录额外含 `FINANCE.PURCHASE_ORDER`（与 `PURCHASE.PURCHASE_ORDER` **同名异 owner**）；
- 六个目录对象按冻结夹具重建（`resetBusinessObjects` 把仓内 seed 的 SUPPLIER/MATERIAL/PO/GR/IQC 换成契约那 6 个，避免计数污染）；
- 头类的 `source_table` 被**改写**为契约口径（仓内 seed 是 PG 口径 `PORDER` 等，唯一约束不允许重名类）。

### 3.3 反证（关键两条）

| 反证 | 断言 |
|---|---|
| 同名异 owner | `twoUser` 额外持有 `v1:UNKNOWN:THBI:FINANCE:PURCHASE_ORDER` ⇒ 可见集合仍是 `{PO, PO_LINE}`（2），且该键**不属于任何对象的必需键** |
| 异 database | `twoUser` 在 `THBI2` 上下文里可见集合为 **空**（同名同 owner 也不可见）；`crossUser` 在 `THBI2` 上下文里可见 `{PO}`（授权确实生效）⇒ 两个上下文的资产键 `database` 段不同 |

## 4. D01.02 —— 三方言「编译」与「真实执行」分别记账（V13-02）

### 4.1 两个记账维度

| 维度 | 含义 | 三方言可否得 |
|---|---|---|
| `compile` | 方言解析（sqlglot）+ 守卫判定 + 改写后 SQL（**离线**） | 都可以 |
| `execution` | 真实业务库上的**实际行数与列** | 只有有实例的方言 |

### 4.2 五场景（任务书 §3 D01.02）

| 场景 | 期望 |
|---|---|
| `same_name_other_owner` | 同名异 owner 的表未授权 ⇒ 拒绝（403），**连接前**拒绝 |
| `other_database` | 另一数据源（database 段不同）的同一张表 ⇒ 拒绝 |
| `view_unresolved` | 目录里标 VIEW 但无基表依赖 ⇒ fail-closed 拒绝 |
| `column_mask` | 放行；真实结果行里该列被脱敏为 `***` |
| `row_scope` | 放行；真实聚合**只含本人可见行**（谓词在聚合前生效） |

### 4.3 环境现实（不造假）

- **PostgreSQL**：真实执行（业务表建在隔离测试库，两个 schema 同名 `orders` ⇒ 同名异 owner 的**物理存在性**成立）；
- **MySQL**：真实执行（`qa-mysql-demo` 的 `wms_demo.wms_order`，2 行，只读）；MySQL 的 owner 即 database ⇒「同名异 owner」与「异 database」同维，台账按各自写法分列记录；
- **Oracle**：本机无实例 ⇒ `executed=no` + `notExecutedReason=本地无 oracle 实例（1521 未监听）` + 复跑命令 ⇒ **不填零**。

## 5. D01.03 —— 调度身份核对（隔离副本）

### 5.1 复用

- 只读核对：`scripts/p0_01_schedule_identity_audit.py` 的 `_audit`（**不改**该脚本）；
- 资产歧义：`scripts/p0_01_asset_key_backfill.py` 的 `_buildPlan`（只读计划，**不改**该脚本）。

### 5.2 隔离副本形状

3 用户（1 启用 / 1 启用 / 1 停用）+ 2 Agent（owner 为组织 code / owner 为另一个启用用户名）
+ 6 调度（启用 4 + 停用 2）+ 1 数据源（同名跨 owner 目录）+ 2 条旧裸名授权。

### 5.3 对账口径

- **总数对账**：`total == ok + null + invalid + conflict`；`active + inactive == total`；
- **放行门槛**：`byActive.active.pending > 0 ⇒ BLOCK`（来自隔离副本，**不是**生产数）；
- **资产歧义**：`multi_match`（同名跨 owner）+ `zero_match`（目录里没有）分别计数。

### 5.4 生产

**只输出只读核对步骤**（`production-schedule-identity-steps.md` 与 CLI 的
`production-steps` 子命令）；生产启用任务缺身份的真实数量**未知**，不写零、不放行。

## 6. D01.04 —— 权限系统异常时受限内容不进入生成 / 重排 / 导出

### 6.1 三个面与故障注入

| 面 | 接线点 | 故障注入 | 断言 |
|---|---|---|---|
| 生成 | `business_db_pool.execute_read_only`（所有入口的**唯一**数据入口） | 守卫自开会话建不出来 | 受控失败（`TableAclUnavailable`）、**0 行**、**未建立业务连接** |
| 重排 | `recall_datasource_filter.applyTableAclRecallFilter` | 资产授权解析抛错 | 披露 `acl_unavailable`；执行层仍拒绝 |
| 导出 | `export_delivery_recheck.recheckExportDelivery`（**此前零覆盖**） | 权威版本源不可用 / 引用解析不出 / 授权已撤 | 不交付字节（503 / 503 / 403）；授权有效时放行（对照） |

### 6.2 口径差异留痕（不改，只登记）

召回层是**纵深第二层**（fail-open + 披露），**不是**安全边界：
权限系统异常时它**不**收窄候选类 ⇒ 未授权类的 `source_table` **可能**进入 LLM 上下文。
本包**只登记**该既有口径（属召回层口径，D03/D04 范围），**不**在本包改动；
真边界（执行层）在同样故障下**仍然拒绝** ⇒ 受限**数据**不进入重排后的结果。

## 7. 兼容与边界

- 生产代码零改动 ⇒ 无回归面；新测试只读既有实现（不新增生产依赖）。
- 新测试对仓内 seed 的两处**用例内**调整（目录重置为契约 6 对象、头类 `source_table` 改写）：
  仓内 `seedBusinessObjects` / `seedHeaderOntologyClasses` 每用例 TRUNCATE 后重建 ⇒ 调整被用例隔离。
- 新测试**不**调用 `pool.reset_pool()`（进程级注册表会把别的文件在已关闭事件循环里建的适配器一起 dispose）。
- MySQL 演示源**只读**：只跑 SELECT，不建表、不改数据、不 drop 任何东西。
- Oracle 真实执行**未做**（无实例）⇒ 台账 `not_executed` + 复跑命令，**不**用编译结论冒充执行结论。
