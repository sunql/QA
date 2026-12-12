# P0-01 统一数据权限 — 回滚与恢复

## 1. 触发条件

出现以下任一情况，停止扩大灰度并回滚**对应数据源**：

- asset 口径下出现合法请求被误拒（403），影响业务可用性；
- 出现越权放行（应当拒绝却执行）—— 立即回滚并升级安全复核；
- 权威目录（`schema_cache`）缺失/大面积过期导致 `ERROR_METADATA_UNAVAILABLE`（503）激增；
- 迁移 0206 造成结构异常或迁移复核要求撤销。

## 2. 恢复前提

- 旧表 `data_permission_grant` **未被本包修改**（迁移 0206 纯新增）⇒ 切回 `legacy` 即恢复旧读面。
- 已确认目标数据源在切换前可正常使用 `legacy` 口径。
- 具备元数据库写权限（`data_source.table_acl_asset_mode`）与迁移回退权限。
- 同库串行，避免与正在执行的回填/核对 CLI 并发写。

## 3. 操作顺序（优先「切口径」，必要时「退迁移」）

### 3.1 第一选择：按源切回 legacy（无需发版、授权数据不动）

```sql
-- 只回滚被灰度的一个测试源；先确认当前值
SELECT id, name, table_acl_asset_mode FROM data_source WHERE id = <ds_id>;

UPDATE data_source
   SET table_acl_asset_mode = 'legacy'
 WHERE id = <ds_id>;
```

- 影响面：仅该数据源。其它已灰度源需逐个显式回滚。
- 立即生效：`data_access_guard` 每次判定都重新读 `data_source` 行，无进程内缓存。
- 语义：恢复旧裸名口径（`data_permission_service.resolveEffective`），**不是**「无限制」——
  仍受旧表 `data_permission_grant` 约束。

### 3.2 第二选择：退迁移 0206（结构回退）

> 仅在切口径不足以恢复、或迁移复核要求时执行。**先停写**。

```bash
cd backend
export DATABASE_URL='<目标库，禁止误连生产>'
uv run alembic downgrade 0205
```

`downgrade()` 会：删 `data_permission_asset_claim`、`data_permission_asset_grant`、
`data_source.table_acl_asset_mode`。

⚠️ 后退迁移会**删除结构化授权与待认领台账**。若后续要重新启用 asset 口径，需要重跑
`p0_01_asset_key_backfill.py dry-run/shadow/apply`（旧 `data_permission_grant` 仍在，可重建）。
执行前对两张表做逻辑备份：

```sql
CREATE TABLE data_permission_asset_grant_bak_20261212 AS SELECT * FROM data_permission_asset_grant;
CREATE TABLE data_permission_asset_claim_bak_20261212 AS SELECT * FROM data_permission_asset_claim;
```

### 3.3 调度身份补录的回滚

`p0_01_schedule_identity_audit.py apply` 会把可唯一解析的调度 `user_id` 落到 enabled 用户。
回滚 = 把这些行的 `user_id` 置回 `NULL`（该调度随即被跳过，fail-closed）：

```sql
UPDATE agent_schedule SET user_id = NULL WHERE id IN (<apply 时更新的 id>);
```

> 执行前先从运行记录/apply 输出取回被更新的调度 id 清单；脚本输出只含结构化 id，不含用户名。

## 4. 恢复后复验

1. **单测**（每个文件单独跑，同库串行）：
   ```bash
   uv run pytest -q -p no:randomly app/tests/integration/test_p0_01_cross_entry_matrix.py
   ```
   预期：`test_t07_table_acl_disabled_preserves_visibility` 与 legacy 相关用例通过；
   asset 相关用例在切回 legacy 后语义应表现为 legacy。
2. **手工判定**：对已回滚源执行一条原本被 asset 口径拒绝的 SQL（如 `FINANCE.ORDER_DETAIL`），
   确认 `legacy` 下按旧授权放行。
3. **迁移状态**：若执行了 3.2，`alembic current` 应为 `0205`；重新升级前先确认 0206 未占用其它分支头。
4. **服务健康**：确认无 503 激增、无越权告警。

## 5. 残留与风险

- **残留数据**：选择 3.1（只切口径）时，`data_permission_asset_grant` /
  `data_permission_asset_claim` 仍留在库中（不再被读取）；重新灰度可直接复用。
- **未覆盖**：本包未实现跨进程版本传播/缓存失效（P0-07）⇒ 若后续引入缓存，回滚还必须清理
  该缓存，否则旧版本结果可能继续生效。
- **未回滚项**：`RequestScope` 新增字段、契约模块、测试与脚本为纯新增，保留不影响旧口径。
- **T06 已接线**：回滚只涉及口径开关 —— 把源切回 `legacy`（或 `table_acl_enabled=false`）后，
  守卫对 `asset` 策略的改写路径不再进入，`AuthorizedQuery` 返回原 SQL，行为恢复上线前。
  `data_query_rewrite.py` 本身无需回滚（纯函数，未持久化任何状态）。
- **生产回填**不在本包执行范围；若生产已回填，回滚口径后仍需保留旧表直到确认不再需要回切。
