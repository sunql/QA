# P0-01 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动归属 / 最小修复

| 文件 | 改动 | 原因 |
|---|---|---|
| `backend/scripts/p0_01_asset_key_backfill.py` | `_applyPlan` 按 `DataSource.database_name` 构造 canonical asset key（不再写空串） | T04：迁移后的资产键必须与判定核心同口径 |
| `backend/app/services/data_permission_resolver.py` | `_resolveRef`：目录条目 `objectType == VIEW` 且 `baseTablesOfView` 为空 ⇒ 记 unresolved 并返回 None | T05：未解析视图无法证明基表授权 ⇒ fail-closed（不把视图当普通表放行） |
| `backend/app/services/data_permission_object_scope.py`（新） | `DirectoryObject` / `ObjectScopeResult` / `deriveObjectScope` 纯函数 | T03：冻结「业务对象 → 完整资产键」映射；未绑类维护权限与可查询分开；附属域不参与授权 |
| `backend/scripts/p0_01_schedule_identity_audit.py` | 新增 `STATUS_CONFLICT` / `conflictCount` / `countsByActive()`；JSON 输出加 `sourceConflict` 与 `byActive` | T02：按启用状态统计有效/缺失/停用/来源冲突 |
| `backend/app/tests/integration/test_p0_01_acceptance.py` | + T02 审计拆分、T04 backfill 口径、T05 三方言（CTE/嵌套/同名/无效语法/未解析视图） | RED → GREEN |
| `backend/app/tests/integration/test_p0_01_execution_wiring.py` | + 分组隔离、X01 禁用金额列聚合、T05 拒绝前不触达业务库 + CTE/嵌套放行 | T05/T06/X01 |
| `backend/app/tests/integration/test_agent_scheduler_identity.py` | + toggle 保持身份（缺身份仍 NULL） | T02 重放编辑 |
| `backend/app/tests/unit/test_p0_01_object_scope_fixtures.py`（新） | 校验 `scope-fixtures.json` 全权 6 / 两对象 2 / 无权 0、附域不授权、未绑类仅维护 | T03/X02 |
| `backend/app/tests/unit/test_p0_01_access_matrix.py` | 矩阵路径切到 `2026-12-15-p0-01-batch1/access.csv`；`_TEST_FILES` 增补；正则支持类方法；必需族加 `directory` | T01 |

无迁移、无数据写入、无接口契约变更。

## 2. T03 契约（scope-fixtures.json / p0-01-scope-v1）

- **对象授权映射**：`BusinessObject.header_class_id` → `OntologyClass.source_table` →
  完整资产键（`v1:UNKNOWN:<database>:<owner>:<table>`）；由夹具 `objects[].assetKeys` 明示。
- **可查询**：对象资产键非空且（`fullAccess` 或全部 ∈ 有效资产键集合）。
- **未绑类维护权限**：`headerClassId` 为空（或头类未绑源表）⇒ `assetKeys=[]` ⇒
  不可查询；仅 `canMaintain=true` 的主体可在目录看到并维护。
- **附属域不自动授权**：`attachedDomainIds` / 主域不进入判定输入；SUPPLIER 挂
  QUALITY 但未授权其资产 ⇒ 两对象账号不可见。
- **三份夹具**：`full`（admin 全表 + 维护 → 6 个；NCR 仅维护可见）、`two`
  （仅 PO/PO_LINE 资产 → 2 个；搜索/联想不含 SUPPLIER）、`none`（0 个）。
- 消费方：ONT-01 目录 API（P0-07 负责失效，P1-03 只记录）。

## 3. T02 调度身份口径

- 状态：`ok` / `null_identity` / `invalid_user` / `source_conflict`。
- `pending = null_identity + invalid_user`（放行门槛必须为 0）；`source_conflict` 单列待人工确认。
- `byActive` 按 `is_active` 分组输出 total/ok/nullIdentity/invalidUser/sourceConflict/pending。
- 缺身份不回退管理员/system：`runSchedule` 跳过 + error 告警（既有实现，已有测试）。
- 组织 code 不当用户名：`apply` 仅补录 owner 恰为启用用户名的行；预演不写（`plan` 只读）。

## 4. 兼容与边界

- `database` 修复只影响回填落库的资产键（与解析器一致）；不改变既有授权行语义。
- 未解析视图 fail-closed：当前内省不产出 `object_type`（默认 UNKNOWN），对存量
  目录零影响；若目录显式标记 VIEW 且无依赖 ⇒ 拒绝（不放行授权通道）。
- T05 三方言在**判定层**验证（sqlglot 解析 + 目录/授权核对）；未连真实 Oracle/MySQL
  业务库执行（沿用既有边界，真实 PostgreSQL 业务表执行由 execution_wiring 覆盖）。
- `access.csv` 路径切换后，旧归档文件保留历史；新矩阵为当前单一事实源。
