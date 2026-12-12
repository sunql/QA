# P0-01 统一数据权限 — 验证记录

## 0. 环境与执行纪律

```bash
cd backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_p001'
export TEST_NEO4J_URI='bolt://localhost:7688'
uv run pytest -q -p no:randomly <单个测试文件>
```

- 真实 PostgreSQL 专用库 `qa_metadata_test_p001`（alembic `0206`）；integration conftest 每用例 TRUNCATE。
- **同库串行**：每个测试文件单独一次 pytest 调用（本仓硬规则）。
- 未连接真实业务库（本包只验证判定层；见 `tasks.md` T06 受阻项）。

## 1. 必测场景 C01–C06

命令：

```bash
uv run pytest -vv -p no:randomly app/tests/integration/test_p0_01_acceptance.py
```

实际结果：**14 passed, 0 failed, 0 skipped；退出码 0**（10.23s）。

| 编号 | 用例节点 | 实际结果 | 判定 |
|---|---|---|---|
| C01 仅授权 PURCHASE.ORDER_DETAIL → FINANCE 同名表拒绝 | `test_c01_same_name_other_owner_denied` | 通过：PURCHASE 放行；FINANCE 返回 `DENIED_TABLE` | **通过** |
| C01 补充：未限定引用按连接身份 owner 解析 | `test_c01_unqualified_reference_resolves_to_granted_owner` | 通过 | 通过 |
| C01 补充：歧义引用拒绝而不是随便挑一个 owner | `test_c01_ambiguous_reference_is_rejected_not_expanded` | 通过（`unresolved=("ORDER_DETAIL",)`） | 通过 |
| C02 计划源 A、执行源 B → 不触发数据库调用 | `test_c02_plan_source_mismatch_denies` | 通过：`DENIED_PLAN_SOURCE_MISMATCH`，`referencedAssets=∅`（读授权前短路） | **通过** |
| C02 补充：计划源缺失 | `test_c02_missing_plan_source_denies` | 通过 | 通过 |
| C02 补充：执行层作用域源≠执行源 ⇒ 503 | `test_c02_guard_blocks_mismatched_execution_source` | 通过（`TableAclUnavailable`，连接业务库前抛错） | 通过 |
| C03 同一供应商两名采购员 → 仅汇总本人可见订单 | `test_c03_row_predicate_scopes_buyer` | 通过：两名采购员谓词值 `BUYER_A` / `BUYER_B`，互不重叠 | **通过（判定层）** |
| C03 补充：自由 SQL 片段行谓词被丢弃 | `test_c03_row_predicate_rejects_free_sql_fragment` | 通过 | 通过 |
| C04 授权表再关联未授权表 → 拒绝整条查询 | `test_c04_join_with_unauthorized_denied` | 通过：解析出 2 张表，整条 `DENIED_TABLE` | **通过** |
| C04 补充：UNION 分支逐个核对 | `test_c04_union_branch_unauthorized_denied` | 通过（解析出 2 张表） | 通过 |
| C05 缺失调度身份 → 不执行且产生告警 | `test_c05_schedule_without_identity_skips` | 通过：runtime 调用 0 次，`status=error`，`error` 含「身份」 | **通过** |
| C06 权威元数据不可用 → 受控失败，无数据 | `test_c06_metadata_unavailable_fails_closed` | 通过：`ERROR_METADATA_UNAVAILABLE`，`catalogMissing=True` | **通过** |
| C06 补充：系统故障映射 503 而非 403 | `test_c06_guard_raises_controlled_error_not_403` | 通过（`TableAclUnavailable`） | 通过 |
| 折叠口径：引号/方言 | `test_fold_identifier_respects_quoting_and_dialect` | 通过 | 通过 |

> **C03 执行层证据**：本文件只证明「行谓词被正确解析且两人不重叠」。**真实金额/行数隔离**
> 由 `test_p0_01_execution_wiring.py` 通过 `business_db_pool.execute_read_only` 对真实
> PostgreSQL 业务表断言（见 §9）：买家 A 2 行 / 150.00，买家 B 1 行 / 200.00。

## 2. T04 迁移证据（dry-run → shadow → apply）

命令（在 `backend/`，专用库，脱敏结构夹具）：

```bash
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_p001'
uv run python -m scripts.p0_01_asset_key_backfill dry-run      # 退出码 0
uv run python -m scripts.p0_01_asset_key_backfill shadow       # 退出码 0
uv run python -m scripts.p0_01_asset_key_backfill apply --operator p001-cli --i-understand  # 退出码 0
```

夹具：数据源 `p001-shadow-oracle`（Oracle，`THBI`）；目录含 `PURCHASE.ORDER_DETAIL` +
`FINANCE.ORDER_DETAIL` + `THBI.{PURCHASE_ORDER, PURCHASE_ORDER_LINES, SUPPLIER}`；
旧授权 6 行（3 唯一匹配、1 多匹配、1 零匹配、1 全表 `NULL`）。

### dry-run（只读预演）

```json
{"mode":"dry-run","resolved":3,"pending":2}
```

| 旧裸名 | 结论 | owner / 候选 |
|---|---|---|
| `PURCHASE_ORDER` | resolved（唯一匹配） | `THBI` |
| `PURCHASE_ORDER_LINES` | resolved（唯一匹配） | `THBI` |
| `SUPPLIER` | resolved（唯一匹配） | `THBI` |
| `ORDER_DETAIL` | **multi_match** | `FINANCE, PURCHASE` |
| `GHOST_TABLE` | **zero_match** | — |
| `NULL`（全表） | 迁移跳过（资产口径同样按全表） | — |

### shadow（新旧差异逐项）

```json
{"mode":"shadow","plannedResolved":3,"plannedPending":2,"differenceCount":2,
 "differences":[
   {"legacyName":"ORDER_DETAIL","resolution":"multi_match",
    "candidates":["FINANCE","PURCHASE"],"oldAllowed":true,"newAllowed":false,
    "note":"旧口径放行、新口径拒绝（多匹配：歧义不扩权）"},
   {"legacyName":"GHOST_TABLE","resolution":"zero_match",
    "oldAllowed":true,"newAllowed":false,
    "note":"旧口径放行、新口径拒绝（零匹配：目录无此对象）"}]}
```

**差异解释**：

- 3 条唯一匹配：新旧一致放行（不计差异）。
- 1 条多匹配：旧裸名口径放行 FINANCE/PURCHASE 两个同名表；新口径**不写授权**、落待认领 ⇒ 拒绝（收紧，非扩权）。
- 1 条零匹配：旧口径放行目录中不存在的对象；新口径拒绝 ⇒ **未映射受限对象拒绝**。
- 全表授权行迁移跳过（语义不变）。

### apply（写路径）

```json
{"mode":"apply","resolved":3,"pending":2,"grants":3,"claims":2}
```

落库核对：`data_permission_asset_grant` 3 行（`THBI` 三张表），`data_permission_asset_claim` 2 行
（`ORDER_DETAIL`/`multi_match` 候选 `["FINANCE","PURCHASE"]`；`GHOST_TABLE`/`zero_match`，均 `pending`）。
**歧义行没有写入授权表 ⇒ 不扩权。**

## 3. T02/T08 调度执行身份核对证据

命令：

```bash
uv run python -m scripts.p0_01_schedule_identity_audit audit   # 退出码 0
uv run python -m scripts.p0_01_schedule_identity_audit apply --operator p001-cli --i-understand  # 退出码 0
uv run python -m scripts.p0_01_schedule_identity_audit audit   # 退出码 0
```

夹具：4 条启用调度 —— 1 条有效身份；2 条空值（agent owner 分别是组织 code、enabled 用户名）；
1 条指向停用用户。

| 阶段 | total | ok | nullIdentity | invalidUser | pending | 其它 |
|---|---|---|---|---|---|---|
| audit | 4 | 1 | 2 | 1 | **3** | — |
| apply | 4 | 1 | 2 | 1 | 3 | `updated=1, unresolved=1` |
| re-audit | 4 | 2 | 1 | 1 | **2** | — |

**结论**：

- 组织 code 不能当用户名的路径保持 `NULL`（`unresolved=1`），该调度继续被跳过（fail-closed）。
- 指向停用用户的身份不会被自动改写（`invalidUser=1`）。
- 放行门槛：**未确认身份数必须为 0**；本次演练为 **2 ≠ 0 ⇒ 阻止放行**。
- **生产存量未核对**：上述数字只代表专用测试库夹具，**不代表生产**。任务书要求生产环境未核对时
  不得宣称「启用任务缺身份为 0」——本包未宣称。

## 4. T07 跨入口回放证据

命令：

```bash
uv run pytest -q -p no:randomly app/tests/integration/test_p0_01_cross_entry_matrix.py
```

实际结果：**9 passed, 0 failed, 0 skipped；退出码 0**（7.13s）。

| 用例 | 覆盖 | 实际结果 |
|---|---|---|
| `test_t07_cross_entry_decision_and_reason_parity` | Chat/导出/Agent/MCP/定时任务同主体同 SQL | 五入口 `(允许原因码, 拒绝原因码, policyVersion)` 三元组完全一致 |
| `test_t07_cross_entry_guard_raises_same_denial` | 执行层守卫 | 五入口都放行授权表、都抛 `TableAccessDenied` 拒绝未授权表 |
| `test_t07_denial_message_excludes_business_values` | 越权响应不含业务数据 | 拒绝消息不含 WHERE 里的业务值 `TOP-SECRET-VALUE-8f3a` |
| `test_t07_grant_subject_matrix` | 用户/角色/组织/组合 | 用户直授、角色授权、组织授权均生效；挂在无关角色上的授权不生效 |
| `test_t07_policy_service_unavailable_all_entries` | 策略服务不可用 | 空目录 ⇒ 五入口 `ERROR_METADATA_UNAVAILABLE`；目录读取异常 ⇒ 五入口 `TableAclUnavailable`（503） |
| `test_t07_execution_source_change_all_entries` | 执行源改变 | 五入口 `DENIED_PLAN_SOURCE_MISMATCH`（`referencedAssets=∅`）；作用域源≠执行源 ⇒ 503 |
| `test_t07_table_acl_disabled_preserves_visibility` | 关闭表级开关 | 不做表校验（任意表不报错）；L0 不可见源仍 403 |

## 5. T08 灰度/恢复证据

同属上表命令（9 passed）：

- `test_t08_canary_single_source_then_rollback`：asset 源拒绝 `FINANCE.ORDER_DETAIL`、放行
  `PURCHASE.ORDER_DETAIL`；legacy 源放行 `FINANCE.ORDER_DETAIL`（行为不变）；把 asset 源切回
  `legacy` 后 `FINANCE.ORDER_DETAIL` 恢复放行；另一源始终不变。
- `test_t08_schedule_identity_audit_gate`：有效/空值/失效身份分别计数，`pendingCount=2`，
  断言放行门槛必须为 0 ⇒ 阻止放行。

## 6. T06 SQL 改写层证据

命令：

```bash
uv run pytest -q -p no:randomly app/tests/unit/test_p0_01_query_rewrite.py
```

实际结果：**11 passed, 0 failed, 0 skipped；退出码 0**（6.72s）。

覆盖：谓词进入源关系 WHERE（聚合前）、别名限定、多谓词 AND、非法列名拒绝、`*` 按允许列展开、
显式/聚合未授权列拒绝、未限制表保留原投影、结果层脱敏返回新行且不改入参。

> 本批已把该模块接入执行层（`data_access_guard` → `business_db_pool`），并把列检查扩展到
> WHERE / ORDER BY / GROUP BY / HAVING / JOIN ON 与 `t.*`；真实执行断言见 §9。

## 7. T01 授权矩阵一致性

命令：

```bash
uv run pytest -q -p no:randomly app/tests/unit/test_p0_01_access_matrix.py
```

实际结果：**8 passed, 0 failed, 0 skipped；退出码 0**（5.07s）。

校验：40 条入口 id 唯一；每行有允许/拒绝用例与两个检查点；调用点文件与符号真实存在；
引用的测试节点真实存在；回退到默认活跃源的入口显式标注；覆盖全部入口族。

## 8. 汇总

| 文件 | 结果 | 退出码 |
|---|---|---|
| `app/tests/integration/test_p0_01_acceptance.py` | 15 passed / 0 failed / 0 skipped | 0 |
| `app/tests/integration/test_p0_01_cross_entry_matrix.py` | 9 passed / 0 failed / 0 skipped | 0 |
| `app/tests/integration/test_p0_01_execution_wiring.py` | 12 passed / 0 failed / 0 skipped | 0 |
| `app/tests/integration/test_table_acl_end_to_end.py` | 9 passed / 0 failed / 0 skipped | 0 |
| `app/tests/integration/test_agent_scheduler_identity.py` | 4 passed / 0 failed / 0 skipped | 0 |
| `app/tests/integration/test_l0_entry_guards.py` | 24 passed / 0 failed / 0 skipped | 0 |
| `app/tests/integration/test_data_access_guard.py` | 13 passed / 0 failed / 0 skipped | 0 |
| `app/tests/unit/test_p0_01_query_rewrite.py` | 11 passed / 0 failed / 0 skipped | 0 |
| `app/tests/unit/test_p0_01_access_matrix.py` | 8 passed / 0 failed / 0 skipped | 0 |
| **合计（T01–T08 + 回归）** | **105 passed / 0 failed / 0 skipped** | 0 |
| `git diff --check` | 无空白错误 | 0 |

**未执行/受阻**：生产调度身份核对、生产灰度、跨进程版本传播（P0-07）。这三项不属于本包执行面。
真实业务库对照**已完成**（真实 PostgreSQL，见 §9）。

## 9. T06 执行层落地证据（本批收尾）

命令（专用库，单文件串行）：

```bash
uv run pytest -q -p no:randomly app/tests/integration/test_p0_01_execution_wiring.py
```

实际结果：**12 passed, 0 failed, 0 skipped；退出码 0**（9.72s）。

夹具：真实 PostgreSQL 测试实例上的独立 schema（`p001_t06_*`）+ 真实表；4 行订单
（买家 A：100 OPEN + 50 CLOSED；买家 B：200 OPEN；买家 C：999）。A/B 同属供应商 `SUP1`。
执行路径为真实 `business_db_pool._SqlaAdapter.execute_read_only`（守卫 + 只读事务 + 真实查询）。

| 判据 | 用例 | 实际结果 |
|---|---|---|
| 两个采购员同供应商不同订单 ⇒ 金额/总行数 | `test_two_buyers_same_supplier_amounts_and_rowcounts` | A：`cnt=2, total=150.00`；B：`cnt=1, total=200.00`；同属 SUP1 |
| 禁用列参与聚合 ⇒ 拒绝（含 SUM / GROUP BY） | `test_forbidden_column_in_aggregate_is_rejected` | `SUM(SALARY)`、`GROUP BY SALARY` 均抛 `TableAccessDenied`；`_ensureEngine` 未被调用 ⇒ 底层查询 **0 次** |
| 星号只展开授权列 | `test_star_expands_only_authorized_columns` | `SELECT *` 返回键仅 `{id, amount}`（SALARY/BUYER_CODE/STATUS 未出现） |
| WHERE/ORDER/GROUP/HAVING 未授权列拒绝 | `test_unauthorized_columns_in_clauses_are_rejected`（5 参数） | 5/5 抛 `TableAccessDenied` |
| 原有固定查询过滤不丢 | `test_existing_fixed_filter_is_preserved` | 改写后 SQL 同时含 `SUPPLIER_CODE` / `STATUS` / `BUYER_CODE`；A 在 SUP1+OPEN 仅 `cnt=1, total=100.00`（丢固定过滤会是 2/150，丢行谓词会是 2/300） |
| `table_acl_enabled=false` 零回归 | `test_acl_disabled_source_is_byte_identical_and_unfiltered` | `AuthorizedQuery.sql == 原 SQL`（逐字节）、`maskedColumns=∅`；结果 `cnt=4, total=1349.00`（完全不受策略影响） |
| 结果层脱敏 | `test_masked_column_is_masked_in_result_rows` | `SALARY` 全部 `***`，`ID` 原值 |
| 调度 run 的 SELF 行谓词按发起人用户名生效 | `test_scheduler_scope_username_binds_self_row_predicate` | 调度 `scope.username=SCHED_BUYER`、`application=scheduler`；`resolveEffectiveAssets` 产出谓词值 `("SCHED_BUYER",)` |

补充：`test_agent_scheduler_identity.py::test_schedule_runs_with_owner_user_scope` 新增断言
`scope.username == "sched-user"`、`scope.application == "scheduler"`（4 passed）。

### 接线不变式（本批新增）

- **唯一安全边界不变**：仍是 `business_db_pool.execute_read_only` 首行 → `assertTablesAllowed`；
  新增返回 `AuthorizedQuery(sql, maskedColumns)`，适配器执行返回的 SQL 并对结果行脱敏。
- **零回归顺序**：`system` / `table_acl_enabled=false` / `legacy` 三条路径**不解析、不改写**，
  返回入参 SQL 原文；只有 `asset` 口径才走 sqlglot 改写。
- **列检查点**：投影（含聚合/派生）、WHERE、ORDER BY、GROUP BY、HAVING、JOIN ON、`t.*`。
- **脱敏**：结果层替换为 `***`（空值保持空）；脱敏列被别名/表达式改写 ⇒ 拒绝（无法保证脱敏）。
- **知识上下文**：未授权列不会进入 SQL/结果（显式引用拒绝、星号裁剪），脱敏列在任何
  结果消费者（含会话上下文/导出）之前已被替换 ⇒ 禁用字段不进入知识上下文。
