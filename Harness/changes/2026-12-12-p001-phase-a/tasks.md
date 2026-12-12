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
| T06 行列与脱敏 | **部分 / 受阻** | 契约层已解析行谓词、允许列、脱敏（`data_permission_asset_service`）；SQL 改写层 `data_query_rewrite.py`（注入行谓词、`*` 展开、结果脱敏）+ 单测 | `backend/app/tests/unit/test_p0_01_query_rewrite.py`（11 passed）；`test_p0_01_acceptance.py::test_c03_*` | **未接入 `business_db_pool`**；列限制只覆盖 SELECT 投影（WHERE/ORDER/GROUP 未纳入）；「两名采购员真实金额与总行数」需真实业务库，**受阻** |
| T07 跨入口回放 | **完成** | `backend/app/tests/integration/test_p0_01_cross_entry_matrix.py` | 9 passed：五入口判定/拒绝码/版本一致；用户/角色/组织/组合；策略不可用；执行源改变；关闭表级开关保持原可见范围 | 真实 HTTP 全链路（非判定层）与导出/Agent/MCP 端到端另批 |
| T08 灰度与恢复 | **完成（演练）** | 单源灰度 + 回滚测试；回滚步骤见 `rollback.md` | 单测：asset 源拒绝 `FINANCE.ORDER_DETAIL`、legacy 源放行、切回 legacy 恢复（9 passed 中的 `test_t08_*`）；身份核对 CLI 见 `verification.md` §3 | 生产灰度未开始；生产启用任务身份核对未做 |

## 明确未完成 / 受阻

1. **T06 执行层接线**：本包只到判定层与 SQL 改写函数，没有把行谓词/允许列/脱敏接入
   `business_db_pool` 的 `execute_read_only`。原因：接线会改动执行漏斗，超出本包已锁定的
   「只做判定与契约」改动面，且验收需要真实业务库（两名采购员、同供应商不同订单）对照金额与行数。
   - 当前 `data_query_rewrite.py` 的列限制**只检查 SELECT 投影**；`WHERE` / `ORDER BY` /
     `GROUP BY` / `HAVING` 里引用未授权列尚未拒绝。
   - 该模块为新增、未被任何生产代码 import（无回归风险），但仍需下一批接线 + 真实库验收。
2. **T02 生产存量核对**：只在专用测试库演练；生产 `agent_schedule.user_id` 实际为空的数量**未知**。
   任务书要求「未核对时不得宣称启用任务缺身份为 0」——本包**未宣称**。
3. **P0-07 版本传播**：跨进程缓存、PG 通知、原子递增、`expectedPolicyVersion` 比对均未实现
   （见 `design.md` §6）。
4. **真实业务库执行**：C01–C06 的「底层查询调用 0 次」由守卫在连接业务库前抛错保证；
   但没有对真实 Oracle/PG 业务库执行查询做对照。
5. **MCP 入口**：矩阵登记 `/mcp` 当前工具不读业务库；一旦新增读库工具需重新核对（access.csv M01）。

## 提交

- rebase 后保留两个原提交：`c832c2df`（契约+资产键）、`3fbf2f32`（矩阵+CLI）。
- 收尾提交：见 `git log --oneline 0c367bcc..feat/p001-phase-a`。

## 复审（主会话，2026-12-12）

| 项 | 结论 |
|---|---|
| 独立复跑 4 个测试文件 | 42 passed（14 + 9 + 11 + 8），逐文件跑，退出码 0 |
| 红线（`business_db_pool` 未接线） | 属实：T06 只到改写层，执行层未接 ⇒ **不能宣称行/列/脱敏已生效** |
| **发现的 fail-open 缺陷** | ✅ 已修（`9e6a680c`）：行谓词声明了却绑不上（`source=SELF` 缺 `username`）时，原实现丢弃谓词、保留授权 ⇒ **全表读**。改为拒绝整条授权（歧义不扩权），TDD 实证 RED→GREEN，验收 15 passed |
| 给 P0-07 的交接 | `design.md` §6：版本号在 `PermissionDecision.policyVersion`（纯函数重算，**无持久化计数器**）；`AccessRequest.expectedPolicyVersion` 定义了但**全仓从未读取**；跨进程通知未实现 |
