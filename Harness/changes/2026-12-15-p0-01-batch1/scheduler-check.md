# P0-01 存量调度身份核对（T02 · 隔离库演练）

> **生产数未知，未核对**：本文件只记录**隔离测试库**（合成数据）的核对与补录预演。
> 生产启用任务缺执行身份的真实数量**未知**，不得宣称 0；放行前须在生产（或恢复副本）
> 以只读 `audit`/`plan` 取得可信零值证据。生产补录/回填不在本包执行范围。

## 1. 环境

- 隔离库：`qa_metadata_test_p001b1`（PG `localhost:5433`，一次性可销毁，alembic head `0212`）。
- CLI：`backend/scripts/p0_01_schedule_identity_audit.py`（`audit` / `plan` 只读；
  `apply` 仅测试库 + `--i-understand` 护栏）。
- 合成数据：3 个用户（`sched-ok` 启用、`sched-owner` 启用、`sched-disabled` 停用）、
  2 个 Agent（`DRILL_ORG_OWNER` 的 owner=组织 code；`DRILL_USER_OWNER` 的 owner 恰为另一个启用用户名）、
  6 条调度（启用 4 + 停用 2）。

## 2. 核对结果（`audit`，退出码 0）

```bash
DATABASE_URL=.../qa_metadata_test_p001b1 python -m scripts.p0_01_schedule_identity_audit audit
```

| 启用状态 | total | 有效 ok | 缺失 null_identity | 停用 invalid_user | 来源冲突 source_conflict | 待补录 pending |
|---|---:|---:|---:|---:|---:|---:|
| 启用（active） | 4 | 1 | 1 | 1 | 1 | 2 |
| 停用（inactive） | 2 | 1 | 1 | 0 | 0 | 1 |
| 合计 | 6 | 2 | 2 | 1 | 1 | 3 |

- **来源冲突**判定：`agent_schedule.user_id` 指向启用用户，且 `agent_definition.owner`
  恰好也是**另一个**启用用户名（两来源指向不同主体）⇒ `source_conflict`，单列不计入
  `pending`（待人工确认）；组织 code（如 `PROCUREMENT_DEPT`）匹配不到用户 ⇒ 不构成冲突。
- 完整结构输出：`evidence/scheduler-audit.json`（含逐行 `scheduleId/agentCode/status/ownerCode/isActive`，
  不含用户名/正文/凭据）。
- 启用任务 `pending = null_identity + invalid_user = 2 > 0` ⇒ **不放行**（放行门槛必须为 0）。

## 3. 补录预演（`plan`，只读；退出码 0）

```bash
DATABASE_URL=.../qa_metadata_test_p001b1 python -m scripts.p0_01_schedule_identity_audit plan
```

- `plan` 与 `audit` 同口径只读输出（不写任何表）；`apply` 仅对「`owner` 恰好是
  启用用户名」的空值行生成补录建议，**组织 code 不猜**（落 unresolved，保持 NULL ⇒
  执行时跳过 fail-closed）。
- 本合成数据中两条 `null_identity` 的 owner 均为组织 code ⇒ 预演结论为待人工指定，
  不得自动补录。证据：`evidence/scheduler-plan.json`。
- 未在本演练执行 `apply`（「仅给出补录预演」）。

## 4. 新建 / 编辑 / 执行重放证据（自动化）

| 动作 | 节点 | 结果 |
|---|---|---|
| 新建默认落创建者身份 | `test_agent_scheduler_identity.py::test_create_schedule_defaults_to_creator_user` | PASS |
| 新建拒绝不可用身份 | `test_agent_scheduler_identity.py::test_create_schedule_rejects_unknown_identity_user` | PASS |
| 编辑（启停）不清空/不替换身份 | `test_agent_scheduler_identity.py::test_toggle_schedule_preserves_identity`（本批新增） | PASS |
| 执行：有效身份 → 以该用户作用域运行（含 username 绑定 SELF 谓词） | `test_agent_scheduler_identity.py::test_schedule_runs_with_owner_user_scope`、`test_p0_01_execution_wiring.py::test_scheduler_scope_username_binds_self_row_predicate` | PASS |
| 执行：缺身份 ⇒ 不执行 + error 告警（不回退管理员/system） | `test_agent_scheduler_identity.py::test_schedule_skips_when_identity_unrestorable`、`test_p0_01_acceptance.py::test_c05_schedule_without_identity_skips` | PASS |
| 审计按启用状态拆分 + 来源冲突 | `test_p0_01_acceptance.py::test_t02_schedule_identity_audit_breakdown_and_source_conflict`（本批新增） | PASS |

## 5. 生产待办（未执行）

1. 在维护窗口（或生产恢复副本）只读执行 `audit` / `plan`，记录启用任务
   `pending` 真实值（**当前未知**，禁止写零）。
2. 对 `null_identity` / `invalid_user` / `source_conflict` 由责任人确认补录身份。
3. 仅当启用任务 `pending = 0` 且有可复核证据时，才可建议生产开放；补录写操作
   （`apply`）需另行审批与备份。
