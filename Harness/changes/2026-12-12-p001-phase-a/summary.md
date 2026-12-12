# P0-01 统一数据权限 — 总结与交接

## 变更清单

| 类别 | 路径 |
|---|---|
| 契约 | `backend/app/services/data_permission_contract.py` |
| 资产键/目录 | `backend/app/services/data_asset_key.py`、`data_asset_catalog.py` |
| 判定核心 | `backend/app/services/data_permission_resolver.py`、`data_permission_asset_service.py` |
| 守卫改造 | `backend/app/services/data_access_guard.py`（`AuthorizedQuery`）`、app/services/data_table_keys.py` |
| 身份/作用域 | `backend/app/infrastructure/request_scope.py`、`backend/app/dependencies.py`、`agent_scheduler_service.py`、`agent_orchestration_runner.py`（补 `username`） |
| 模型 | `backend/app/domain/models.py`（资产授权/待认领） |
| 迁移 | `backend/alembic/versions/0206_data_permission_asset_grant.py` |
| T06 执行层 | `backend/app/services/data_query_rewrite.py` + `backend/app/infrastructure/business_db_pool.py`（接线：改写后执行 + 结果脱敏） |
| CLI | `backend/scripts/p0_01_asset_key_backfill.py`、`p0_01_schedule_identity_audit.py` |
| 测试 | `app/tests/integration/test_p0_01_acceptance.py`、`.../test_p0_01_cross_entry_matrix.py`、`.../test_p0_01_execution_wiring.py`；`app/tests/unit/test_p0_01_access_matrix.py`、`.../test_p0_01_query_rewrite.py` |
| 证据 | `Harness/changes/2026-12-12-p001-phase-a/access.csv` 及本目录六份文档 |

## 负责人

- 开发：phase3-reconciler（原实现 Agent 中断后由收尾 Agent 续做）
- 待复核：测试负责人（用例与证据）、安全复核（权限决策与历史数据）、迁移复核（0206）

## 未决事项（逐条诚实登记）

1. **生产调度身份未核对**：只在专用测试库演练（`pending=3 → apply 后 pending=2`）。
   生产启用任务未确认身份数**未知**，不得宣称 0。
2. **生产灰度未开始**：单源灰度只在测试库演练。
3. **P0-07 版本传播未实现**：无持久化计数器、无原子递增、无跨进程缓存失效、无 PG 通知；
   `AccessRequest.expectedPolicyVersion` 定义但从未被比较。
4. **真实业务库执行对照**：T06 执行层已在**真实 PostgreSQL** 业务表端到端验证
   （两名采购员金额/行数、拒绝聚合、星号展开、零回归、脱敏）；**Oracle 业务库**未连真库对照。
5. **MCP** 当前不读业务库；新增读库工具需重新核对。

## T06 收尾结论（本批）

- 行谓词/允许列/脱敏已接入 `business_db_pool.execute_read_only`（唯一边界不变）。
- 两名采购员同供应商不同订单：A `2 行 / 150.00`，B `1 行 / 200.00`。
- 禁用列参与聚合 ⇒ `TableAccessDenied`（底层查询 0 次）。
- `SELECT *` 只展开授权列；WHERE/ORDER/GROUP/HAVING 未授权列一律拒绝。
- 原有固定过滤（`WHERE STATUS='OPEN'`）保留并与行谓词 AND。
- `table_acl_enabled=false` ⇒ SQL 逐字节不变、结果不受策略影响。
- 调度 run 作用域补 `username`，`source=SELF` 行谓词按发起人用户名绑定。

## 依赖交接

- **P0-07（策略版本与缓存）**：详见 `design.md` §6。要点：
  - 版本字段 `PermissionDecision.policyVersion`；计算 `computePolicyVersion`；
    契约版本 `CONTRACT_VERSION="p0-01/v1"`。
  - 需要新增**按 datasourceId 的原子递增**（grant 写入事务内），以及失效/通知契约。
  - `expectedPolicyVersion` 目前未被消费；跨进程传播与 PG NOTIFY 未实现。
  - 调度作用域缺 `username` ⇒ 行谓词 `source=SELF` 会被静默丢弃；若接线 T06 需补齐。
- **下一批 T06 接线**：引用 `data_query_rewrite.py` 的三个函数，并补 `WHERE/ORDER/GROUP/HAVING`
  的未授权列拒绝；验收需真实业务库（两名采购员、同供应商不同订单，对照金额与总行数）。
- **生产发版**：迁移 0206 可先部署（默认 `legacy`，零回归）；灰度按 `rollback.md` 的顺序与回退路径。

## 是否建议放行

**建议：不放行（待复核）**。理由：

- 判定层、迁移层与 T06 执行层自测通过（105 passed），结构可逆、默认零回归；
- 但生产调度身份与生产灰度未核对、P0-07 版本传播未实现；
- 任务书要求「启用任务未确认身份数必须为 0」与「先预演后影子对照」——前者生产未核对，
  后者测试库已完成；
- 需测试负责人、安全复核、迁移复核三方签字后再进入阶段 A 放行。

---

## 交接模板（任务书 §6）

```text
工作包  P0-01
基线 SHA / 实测 SHA / 工作区差异
  基线 05042c6（任务书）/ main 0c367bcc；分支 feat/p001-phase-a（未 push）
  收尾前 bcca55ba → rebase 后 3fbf2f32 → 收尾新增提交见 git log
  工作区：本包新增/修改；未动 business_db_pool / data_permission_grant_service /
          session_ownership / session_guard
已复用 / 已修改 / 已验证 / 受阻的 T 编号
  复用：守卫漏斗、RequestScope、L0、data_table_keys、0201/0202
  修改：见上「变更清单」
  已验证：T01 T02(演练) T03 T04 T05 T06 T07 T08(演练)
  受阻：生产调度身份核对、生产灰度、P0-07 版本传播（均不在本包执行面）
实测命令与 C 编号结果
  C01–C06：test_p0_01_acceptance.py 15 passed（exit 0），逐项见 verification.md §1
  T06 执行层：test_p0_01_execution_wiring.py 12 passed（exit 0），真实 PG 金额/行数见 §9
  T07/T08：test_p0_01_cross_entry_matrix.py 9 passed（exit 0）
  T06 改写：test_p0_01_query_rewrite.py 11 passed（exit 0）
  T01 矩阵：test_p0_01_access_matrix.py 8 passed（exit 0）
  回归：table_acl_end_to_end 9 / agent_scheduler_identity 4 / l0_entry_guards 24 / data_access_guard 13（exit 0）
  合计 105 passed / 0 failed / 0 skipped
数据迁移和回退演练结论
  0206 纯新增、可逆；dry-run resolved=3/pending=2；shadow differenceCount=2；
  apply grants=3/claims=2；回滚=切 table_acl_asset_mode 回 legacy（见 rollback.md）
证据相对路径
  Harness/changes/2026-12-12-p001-phase-a/{baseline,design,tasks,verification,rollback,summary}.md
  Harness/changes/2026-12-12-p001-phase-a/access.csv
跨包影响及待复核人
  P0-07：策略版本/缓存接口（design.md §6）；测试/安全/迁移复核人
结论  待复核 / 阻塞 / 已验收（附评审记录）
  待复核（不放行）：生产灰度/生产调度身份/P0-07 版本传播未完成；T06 执行层自测已通过
```
