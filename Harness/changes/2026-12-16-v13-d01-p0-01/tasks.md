# D01 · P0-01 授权范围与调度身份复核 — V1.3 任务清单

任务书 §3 的 D01.01–D01.04 逐项登记。每项标注
**已有证据 / 仅补测 / 需修改 / 外部待验**。

| 编号 | 任务书要求 | 登记 | 动作与证据 |
|---|---|---|---|
| **D01.01** | 复跑全权、两个对象、无权夹具。主附域不得扩大授权，未绑定类沿原维护语义。记录主体、资产键、授权时点和可见集合。 | **仅补测**（无生产缺陷） | 新增 `test_p0_01_v13_scope_proof.py`（8 例）：① 对象→资产键映射与冻结夹具逐字一致；② 全权 6（可查 5，NCR 仅维护）；③ 两对象 2；④ 无权 0；⑤ 同名异 owner 授权不扩权；⑥ 异 database（同 owner+表名）不扩权；⑦ 附属域只表归属 + 未绑类维护/可查询分开；⑧ 落盘 `scope-proof.json` + `asset-check.csv` |
| **D01.02** | 在只读测试数据源执行同名异 owner、异 database、视图解析失败、列掩码和范围收窄，对比 PG、Oracle、MySQL 实际行与列。 | **仅补测 + 部分外部待验** | 新增 `test_p0_01_v13_dialect_execution.py`（3 例）：3 方言 × 5 场景 = 15 行台账，**编译与执行分列记账**。PG/MySQL **真实执行**（行数 + 列名）；Oracle **无实例 ⇒ `not_executed` + 原因 + 复跑命令**（外部待验） |
| **D01.03** | 对隔离副本启用调度任务按有效、缺失、停用、冲突、待补录计数，核对总数与资产歧义。生产只输出只读核对步骤，缺数据不得填零。 | **仅补测**（复用既有 CLI） | 新增 `scripts/p0_01_schedule_identity_drill.py`：隔离副本造数 → 复用 `p0_01_schedule_identity_audit._audit` + `p0_01_asset_key_backfill._buildPlan` → 落盘 `identity-audit.csv` + `evidence/identity-audit-summary.json`（计数 + 对账 + 资产歧义）→ 清场（幂等）；`production-steps` 子命令只输出只读步骤，**生产数未知不写零** |
| **D01.04** | 验证权限系统异常时受限内容不进入生成、重排或导出。向目录提供稳定键与三组期望，不直接修改目录页面。 | **仅补测**（零覆盖缺口） | 新增 `test_p0_01_v13_failure_isolation.py`（7 例）：生成面（权威源异常 ⇒ 0 行 + 未连业务库）；重排面（召回层必须披露 `acl_unavailable`，执行层仍拒绝）；导出面（`recheckExportDelivery` **此前零覆盖** ⇒ 补权威不可用/引用解析不出/已撤权/放行四条）。**目录页面与接口零改动**；稳定键与三组期望在 `scope-proof.json` 的 `directoryHandoff` 段交付给 D02 |

## 验收矩阵（任务书 §4）逐项落点

| 编号 | 本轮落点 | 状态 |
|---|---|---|
| P0-01.C01 | `test_p0_01_acceptance.py::test_c01_*`（既有）+ `test_p0_01_v13_dialect_execution.py::same_name_other_owner`（真实执行层） | 复验（已有证据 + 补执行层） |
| P0-01.C02 | `test_c02_*`（既有） | 复验（已有证据） |
| P0-01.C03 | `test_p0_01_execution_wiring.py::test_two_buyers_same_supplier_amounts_and_rowcounts`（既有，真实 PG 行） | 复验（已有证据） |
| P0-01.C04 | `test_c04_join_with_unauthorized_denied`（既有） | 复验（已有证据） |
| P0-01.C05 | `test_agent_scheduler_identity.py` + `test_t02_schedule_identity_audit_breakdown_and_source_conflict`（既有）+ 本轮 `identity-audit.csv` | 复验 + 补台账 |
| P0-01.C06 | `test_c06_*`（既有）+ **本轮补「真实业务表读不到数据（0 行 + 未连业务库）」** | 复验 + 补缺口 |
| P0-01.X01 | `test_x01_disabled_amount_column_cannot_be_aggregated`（既有） | 复验（已有证据） |
| P0-01.X02 | `unit/test_p0_01_object_scope_fixtures.py`（既有）+ 本轮真实行版（附属域 / 未绑类） | 复验 + 补真实行 |
| **P0-01.V13-01** | `test_p0_01_v13_scope_proof.py`（8 例）+ `scope-proof.json` + `asset-check.csv` | **本轮取证（完成）** |
| **P0-01.V13-02** | `test_p0_01_v13_dialect_execution.py`（3 例）+ `dialect-execution.csv` / `.json` | **本轮取证（完成，Oracle 执行列外部待验）** |

## 未执行 / 待外部条件

| 项 | 原因 | 复跑命令 |
|---|---|---|
| Oracle 真实执行（行/列） | 本机无 Oracle 实例（1521 未监听）；业务源只读且不外发 | 见 `dialect-execution.csv` 的 `rerunCommand` 列 |
| 生产调度身份核对 | 生产数**未知**；只读核对需维护窗口 + 责任人确认 | `production-schedule-identity-steps.md` |
| 生产灰度 / 放行 | 本包只做隔离演练；启用任务 `pending` 的真实值未取得 | 同上（门槛：`byActive.active.pending == 0`） |
| CI 全量门禁与覆盖率 | 本包未 push | 合并后由 CI 跑（80% 门槛不变） |
