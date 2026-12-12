# P0-01 统一数据权限 — 任务清单

> 恢复任务先读本文件，核验上次 SHA 与未完成项。基线/实测 SHA 见 `baseline.md`。

## 状态总览

| 编号 | 状态 | 实际改动 | 证据路径 | 下一步 |
|---|---|---|---|---|
| T01 授权矩阵 | **完成** | `Harness/changes/2026-12-12-p001-phase-a/access.csv`（40 条入口，含身份/角色/组织/请求源/计划源/执行源/守卫/两检查点/允许与拒绝用例）；单元一致性校验 | `access.csv`；`backend/app/tests/unit/test_p0_01_access_matrix.py`（8 passed） | 复核人抽查矩阵与真实调用点 |
| T02 存量调度核对 | **完成（演练）** | `backend/scripts/p0_01_schedule_identity_audit.py`（audit/plan/apply；组织 code 不当用户名；输出不含用户名/正文） | 专用库实测：audit `pending=3` → apply `updated=1, unresolved=1` → re-audit `pending=2`（见 `verification.md` §3） | **生产存量未核对**（不在本包执行范围）；生产放行前必须使 `pending=0` |
| T03 冻结权限契约 | **完成** | `data_permission_contract.py`（AccessRequest/PermissionDecision/RowPredicate/ColumnMask/SubjectRef/policyVersion）；`request_scope`/`dependencies` 扩展 | `backend/app/tests/integration/test_p0_01_acceptance.py`（14 passed） | P0-07 接版本传播（见 `design.md` §6） |
| T04 资产键迁移 | **完成** | `data_asset_key` / `data_asset_catalog` / `data_permission_resolver`；迁移 `0206`；`p0_01_asset_key_backfill.py`（dry-run/shadow/apply） | dry-run `resolved=3/pending=2`；shadow `differenceCount=2`（多匹配+零匹配）；apply `grants=3/claims=2`（见 `verification.md` §2） | 生产回填不在本包范围；待认领台账需责任人认领 |
| T05 接入执行服务 | **完成（判定层）** | 复用 `data_table_keys` CTE 作用域遍历 + `extractReferencedRefs`；视图递归展开；只读单语句由既有漏斗保证 | `test_p0_01_acceptance.py` C01/C04（同名跨 owner、JOIN、UNION） | 反例（无效语法/未解析视图/三方言）由目录缺失与解析失败路径覆盖；真实业务库执行未跑 |
| T06 行列与脱敏 | **完成（执行层已接线）** | `data_query_rewrite.py` 扩展（方言映射、WHERE/ORDER/GROUP/HAVING/JOIN ON 列检查、`t.*`、脱敏输出名）；`data_access_guard.AuthorizedQuery` 返回最终 SQL + 脱敏列；`business_db_pool` 两个适配器执行改写后 SQL 并结果脱敏；调度/编排作用域补 `username` | `test_p0_01_execution_wiring.py`（12 passed，真实 PG 业务表）；`test_p0_01_query_rewrite.py`（11 passed）；`test_agent_scheduler_identity.py`（4 passed） | 复核人抽查改写顺序（先列校验后行谓词）与脱敏别名拒绝策略 |
| T07 跨入口回放 | **完成** | `backend/app/tests/integration/test_p0_01_cross_entry_matrix.py` | 9 passed：五入口判定/拒绝码/版本一致；用户/角色/组织/组合；策略不可用；执行源改变；关闭表级开关保持原可见范围 | 真实 HTTP 全链路（非判定层）与导出/Agent/MCP 端到端另批 |
| T08 灰度与恢复 | **完成（演练）** | 单源灰度 + 回滚测试；回滚步骤见 `rollback.md` | 单测：asset 源拒绝 `FINANCE.ORDER_DETAIL`、legacy 源放行、切回 legacy 恢复（9 passed 中的 `test_t08_*`）；身份核对 CLI 见 `verification.md` §3 | 生产灰度未开始；生产启用任务身份核对未做 |

## 明确未完成 / 受阻

1. **T02 生产存量核对**：只在专用测试库演练；生产 `agent_schedule.user_id` 实际为空的数量**未知**。
   任务书要求「未核对时不得宣称启用任务缺身份为 0」——本包**未宣称**。
2. **P0-07 版本传播**：跨进程缓存、PG 通知、原子递增、`expectedPolicyVersion` 比对均未实现
   （见 `design.md` §6）。
3. **生产灰度未开始**：单源灰度只在测试库演练。
4. **MCP 入口**：矩阵登记 `/mcp` 当前工具不读业务库；一旦新增读库工具需重新核对（access.csv M01）。
5. **真实 Oracle 执行未做**：T06 执行层已在**真实 PostgreSQL** 业务表上端到端验证；Oracle
   业务库执行未在本包做对照（守卫/改写层方言覆盖到 Oracle，但未连真实 Oracle 库）。

### T06 收尾（本批）已闭环

- 行谓词/允许列/脱敏已接入 `business_db_pool.execute_read_only`（唯一安全边界不变）。
- 列检查扩展到投影（含聚合/派生）、WHERE、ORDER BY、GROUP BY、HAVING、JOIN ON、`t.*`。
- 两名采购员同供应商不同订单：A `2 行 / 150.00`，B `1 行 / 200.00`（真实 PG 执行）。
- 禁用列参与聚合 ⇒ `TableAccessDenied`，底层查询 0 次；`table_acl_enabled=false` ⇒ SQL
  逐字节不变、结果不受策略影响。
- 调度 run 作用域补齐 `username`，`source=SELF` 行谓词按发起人用户名绑定；缺 username 的
  fail-closed 兜底保留。

## 提交

- rebase 后保留两个原提交：`c832c2df`（契约+资产键）、`3fbf2f32`（矩阵+CLI）。
- 收尾提交：见 `git log --oneline 0c367bcc..feat/p001-phase-a`。

## 复审（主会话，2026-12-12）

| 项 | 结论 |
|---|---|
| 独立复跑（本批收尾后） | 105 passed，逐文件跑，退出码 0（清单见 `verification.md` §8） |
| 红线（`business_db_pool` 未接线） | ✅ **已闭环**：守卫返回 `AuthorizedQuery`，两个适配器执行改写后 SQL 并结果脱敏 |
| **发现的 fail-open 缺陷** | ✅ 已修（`9e6a680c`）：行谓词声明了却绑不上（`source=SELF` 缺 `username`）时，原实现丢弃谓词、保留授权 ⇒ **全表读**。改为拒绝整条授权（歧义不扩权），TDD 实证 RED→GREEN，验收 15 passed |
| 调度作用域缺 username | ✅ **已修**：`agent_scheduler_service` / `agent_orchestration_runner` 的 `RequestScope` 补 `username`；缺 username 时的 fail-closed 兜底保留 |
| 给 P0-07 的交接 | `design.md` §6：版本号在 `PermissionDecision.policyVersion`（纯函数重算，**无持久化计数器**）；`AccessRequest.expectedPolicyVersion` 定义了但**全仓从未读取**；跨进程通知未实现 |
