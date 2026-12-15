# P0-01 V1.2 验证记录

环境别名：PG `localhost:5433/qa_metadata_test`（head 0212）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；pytest 串行执行（同一测试库）。命令从 `backend/` 运行。

```bash
BASE=$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2-)
export TEST_DATABASE_URL="${BASE%/qa_metadata}/qa_metadata_test"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j \
  NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' .env | head -1 | cut -d= -f2-) \
  MILVUS_TEST_DB_NAME=qa_test
```

## 1. 基线与 RED

| 阶段 | 命令 / 节点 | 结果 | 退出码 |
|---|---|---|---|
| 改动前起始回归 | `uv run pytest -q -p no:randomly test_table_acl_end_to_end.py test_agent_scheduler_identity.py test_p0_09_t01_asset_key_gate.py` | **26 passed** | 0 |
| 改动前 P0-01 套件 | `... test_p0_01_acceptance.py test_p0_01_cross_entry_matrix.py test_p0_01_execution_wiring.py unit/test_p0_01_access_matrix.py unit/test_p0_01_query_rewrite.py` | **55 passed** | 0 |
| RED | `... test_p0_01_acceptance.py -k "t04_backfill or t05_dialect"` | **4 failed, 15 deselected**：T04 判定仍 `DENIED_TABLE`（键 `v1:UNKNOWN:THBI:...` 未授权）；T05 oracle/postgresql/mysql 未解析视图 `allowed=True` | 1 |
| 最小修复后 | 同上 | **4 passed** | 0 |

## 2. 最终套件结果

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_01_acceptance.py \
  app/tests/integration/test_p0_01_cross_entry_matrix.py \
  app/tests/integration/test_p0_01_execution_wiring.py \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_agent_scheduler_identity.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/unit/test_p0_01_access_matrix.py \
  app/tests/unit/test_p0_01_query_rewrite.py \
  app/tests/unit/test_p0_01_object_scope_fixtures.py
```

结果：**93 passed in 70.41s**（exit 0）。

相关回归（依赖 resolver/资产键的 P0-07/P0-08）：

```bash
uv run pytest -q -p no:randomly app/tests/integration/test_p0_07_acceptance.py app/tests/integration/test_p0_08_c05.py
→ 18 passed in 82.68s (exit 0)
```

### 2.1 最小验收矩阵

| 编号 | 用例节点 | 实测 | 说明 |
|---|---|---|---|
| C01 仅授权 PURCHASE.ORDER_DETAIL → FINANCE 同名表拒绝 | `test_c01_same_name_other_owner_denied`、`test_c01_*`、`test_t05_dialect_sql_shapes_and_unresolved_view[*]` | PASS | 同名跨 owner 拒绝；未限定引用按连接身份解析；歧义拒绝 |
| C02 计划源 A、执行源 B → 不触发数据库调用 | `test_c02_plan_source_mismatch_denies`、`test_c02_missing_plan_source_denies`、`test_c02_guard_blocks_mismatched_execution_source` | PASS | 计划源缺失/不同均拒绝；守卫在连接前 503 |
| C03 同一供应商两名采购员 → 仅汇总本人可见订单 | `test_p0_01_execution_wiring.py::test_two_buyers_same_supplier_amounts_and_rowcounts`、`test_t06_group_by_and_totals_scoped_before_aggregation` | PASS | 真实 PG 业务表：A 2 行/150.00，B 1 行/200.00；分组各只返回本人组 |
| C04 授权表再关联未授权表 → 拒绝整条查询 | `test_c04_join_with_unauthorized_denied`、`test_c04_union_branch_unauthorized_denied` | PASS | JOIN/UNION 全部引用逐个核对 |
| C05 缺失调度身份 → 不执行且产生告警 | `test_c05_schedule_without_identity_skips`、`test_schedule_skips_when_identity_unrestorable`、`test_t02_schedule_identity_audit_breakdown_and_source_conflict` | PASS | runtime 调用 0；error 日志含「身份」；审计按启用状态拆分 + 来源冲突 |
| C06 权威元数据不可用 → 受控失败，无数据 | `test_c06_metadata_unavailable_fails_closed`、`test_c06_guard_raises_controlled_error_not_403` | PASS | `ERROR_METADATA_UNAVAILABLE` / 503 |
| X01 授权保留但金额列被禁用 | `test_x01_disabled_amount_column_cannot_be_aggregated` | PASS | SUM/GROUP BY/WHERE 涉及 AMOUNT 均 TableAccessDenied，且 `_ensureEngine` 未调用 |
| X02 未绑类对象与附属域 | `test_p0_01_object_scope_fixtures.py`（3 条） | PASS | full 6 / two 2 / none 0；SUPPLIER 附 QUALITY 不授权不可见；NCR 仅维护可见、不可查询 |

### 2.2 本批新增节点

| 用例 | 对应 | 结果 |
|---|---|---|
| `test_t02_schedule_identity_audit_breakdown_and_source_conflict` | T02 | PASS |
| `test_toggle_schedule_preserves_identity` | T02 编辑重放 | PASS |
| `test_t04_backfill_apply_key_matches_resolver_database` | T04（RED→修） | PASS |
| `test_t05_dialect_sql_shapes_and_unresolved_view[oracle/postgresql/mysql]` | T05（RED→修） | PASS |
| `test_t05_guard_rejects_before_business_query_and_allows_cte_nested` | T05 执行前拒绝 | PASS |
| `test_t06_group_by_and_totals_scoped_before_aggregation` | T06 分组 | PASS |
| `test_x01_disabled_amount_column_cannot_be_aggregated` | X01 | PASS |
| `test_p0_01_object_scope_fixtures.py`（3 条） | T03/X02 | PASS |

## 3. 覆盖与检查

| 检查 | 结果 |
|---|---|
| 定向覆盖率（acceptance + execution_wiring + cross_entry + object_scope 单测，`--cov-fail-under=0`） | 47 passed；`data_permission_object_scope.py` 100%、`data_permission_resolver.py` 70%、`p0_01_asset_key_backfill.py` 52%、`p0_01_schedule_identity_audit.py` 49%（合计 59%）；**非门禁命令**，全量 80% 门禁由 CI 分片给出 |
| `git diff --check` | exit 0 |

## 4. T04 / T08 隔离库演练（`qa_metadata_test_p001b1`，合成数据）

资产迁移（旧裸名 5 行 + 1 全表授权行；目录 PURCHASE/FINANCE/THBI）：

```bash
export DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_p001b1
python -m scripts.p0_01_asset_key_backfill dry-run --output ...
python -m scripts.p0_01_asset_key_backfill shadow  --output ...
python -m scripts.p0_01_asset_key_backfill apply --operator p001-drill --i-understand
python -m scripts.p0_01_asset_key_backfill apply --operator p001-drill --i-understand
```

| 步骤 | 结果 | 退出码 | 证据 |
|---|---|---|---|
| dry-run | `resolved=3, pending=2`（ORDER_DETAIL 多匹配、GHOST_TABLE 零匹配） | 0 | `evidence/asset-dry-run.json` |
| shadow | `differenceCount=2`：旧口径放行、新口径拒绝（multi_match/zero_match 均收紧） | 0 | `asset-diff.csv`、`evidence/asset-shadow.json` |
| apply #1 | `grants=3, claims=2` | 0 | `evidence/asset-apply-1.json` |
| apply #2 | `grants=0, claims=0`（不重复迁移） | 0 | `evidence/asset-apply-2.json` |

调度身份核对（启用 4 / 停用 2；合成用户/Agent/调度）：`scheduler-check.md` 与
`evidence/scheduler-audit.json`、`scheduler-plan.json`；active pending=2 >0 ⇒ 不放行建议；
**生产启用任务缺身份数未知**（仅隔离库演练，不写零）。

## 5. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| 生产调度身份核对 / 补录 | 生产数未知；补录写操作需审批与备份，本包仅隔离库预演 | T02/T08 |
| 生产灰度 | 仅在测试库验证单源灰度与回滚 | T08 |
| 真实 Oracle/MySQL 业务库执行对照 | 三方言仅判定层验证；真实 PG 业务表执行已验 | T05/T06 |
| ONT-01 目录接口接入 `deriveObjectScope`/`scope-fixtures.json` | 由 ONT-01 消费（P0-01 提供契约与夹具） | T03 交接 |
| CI 全量分片 / 覆盖率门禁 | 本包未 push；合并后由 CI 跑 | — |
