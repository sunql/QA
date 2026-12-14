# P0-01 V1.2 任务清单（T01–T08）

| T | 状态 | 本批动作 | 证据 |
|---|---|---|---|
| T01 建立授权矩阵（R1） | 完成 | 新建 `access.csv`（41 行）：补 `BO01` 目录入口（对象→资产映射/两检查点/一正一负）；补齐 X01–X03、M01 缺口用例；矩阵一致性单测切到新文件并加 `directory` 族 | `access.csv`；`test_p0_01_access_matrix.py`（11 passed） |
| T02 核对存量调度（R1） | 完成（隔离演练；**生产数未知单列**） | 扩展审计按启用状态拆分 + `source_conflict`；新增 T02 拆分用例与 toggle 保持身份用例；隔离库 `qa_metadata_test_p001b1` 跑 audit/plan（active 4: ok1/null1/invalid1/conflict1；inactive 2: ok1/null1；pending 3）；仅给预演不 apply | `scheduler-check.md`；`evidence/scheduler-audit.json`、`scheduler-plan.json`；`test_t02_schedule_identity_audit_breakdown_and_source_conflict`、`test_toggle_schedule_preserves_identity` |
| T03 冻结权限契约（R2） | 完成（契约+夹具；未绑类仅维护可见） | 新增 `data_permission_object_scope.deriveObjectScope`；输出 `scope-fixtures.json`（full 6 / two 2 / none 0；SUPPLIER 附域不授权；NCR 仅维护）；单测校验三份夹具与附域/未绑类规则 | `scope-fixtures.json`；`test_p0_01_object_scope_fixtures.py`（3 passed） |
| T04 迁移资产键（R2） | 完成（隔离演练 + 修复） | RED：回填 apply 写入空 database 段导致判定不命中 → 修 `_applyPlan` 用 `DataSource.database_name`；隔离库 dry-run resolved 3/pending 2、shadow differenceCount 2（multi_match/zero_match 均收紧）、apply 3 grants+2 claims、重复 apply 0/0 | `asset-diff.csv`；`evidence/asset-*.json`；`test_t04_backfill_apply_key_matches_resolver_database` |
| T05 接入执行服务（R2） | 完成（判定层三方言 + 执行前拒绝） | RED：未解析 VIEW 被放行 → `_resolveRef` fail-closed；新增三方言参数化（合法 CTE/嵌套放行、同名真实表拒绝、无效语法 503、未解析视图拒绝）；adapter 级用例验证拒绝前不连接业务库 | `test_t05_dialect_sql_shapes_and_unresolved_view[oracle/postgresql/mysql]`、`test_t05_guard_rejects_before_business_query_and_allows_cte_nested` |
| T06 落实行列与脱敏（R2） | 完成（补证） | 新增两采购员分组聚合隔离用例（GROUP BY/COUNT/SUM 各自只看本人可见行）；X01 禁用金额列聚合拒绝（SUM/GROUP BY/WHERE 均拒绝且不执行） | `test_t06_group_by_and_totals_scoped_before_aggregation`、`test_x01_disabled_amount_column_cannot_be_aggregated`；既有 execution_wiring 用例 |
| T07 跨入口回放（R3） | 完成（复用既有） | 复跑五入口判定/拒绝码/版本一致、用户/角色/组织/组合、权威故障、执行源变化、开关关闭；拒绝响应不含业务值 | `test_p0_01_cross_entry_matrix.py`（9 passed） |
| T08 灰度与恢复（R4） | 完成（隔离演练；生产灰度未开始） | 复跑单源灰度+回滚、调度身份闸门；本批交付资产差异清单（asset-diff.csv）、身份核对（scheduler-check.md）、策略夹具（scope-fixtures.json）；生产启用任务未核对数**未知**不写零 | `test_t08_canary_single_source_then_rollback`、`test_t08_schedule_identity_audit_gate`；`scheduler-check.md` |
