# P0-07 权限撤销与缓存 — 基线

## 基线与当前 SHA

| 项 | 值 |
|---|---|
| 任务书评估基线 | `05042c6d800ff046c85a8766e2c7e9b4fdf5bbfb` |
| 开发起点（main） | `fc1d554a661d3c710f220c6f510fe84e33d89b7d` |
| 工作分支 | `feat/p007-phase-a`（从 `fc1d554a` 切出；未 push） |
| 迁移起点 | `0206`（专用测试库实测 `alembic current = 0206`） |
| 新增迁移 | `0207_permission_policy_version.py` |

工作区既有未跟踪文件（`backend/scripts/eval/results/*.json`、`docs/1211/**`）**未触碰**；
本包只改下列文件与新增 Harness 目录。

## 环境别名（不记录凭据）

| 别名 | 实际指向 |
|---|---|
| 专用元数据库 | `qa_metadata_test_p007` @ `localhost:5433` |
| 测试 Neo4j | `bolt://localhost:7688` |
| 测试执行方式 | `TEST_DATABASE_URL` / `DATABASE_URL` 同指上库；同库串行、一次一个 pytest |

## 旧行为（实测）

1. `data_permission_service.resolveEffective` 进程内缓存 `(user_id, datasource_id)`，
   **TTL 60s**；`clearCache()` 只清本进程。
2. **无持久化版本计数器**：`PermissionDecision.policyVersion` 是纯函数指纹
   （`computePolicyVersion`），不可比较大小；授权写路径不递增任何版本。
3. `AccessRequest.expectedPolicyVersion` 已定义但全仓**从未读取**。
4. 多进程部署下撤权最坏 60s 才生效；无 PG NOTIFY、无跨进程失效、无权威复核。
5. `data_access_guard` 的 legacy 口径调用 `resolveEffective`（命中缓存）；
   写路径 `commitGrantWrite` = commit + 清本进程缓存。

基线证据：
`pytest -q app/tests/integration/test_table_acl_end_to_end.py` → 9 passed；
其中第 8 项断言 `DEFAULT_CACHE_TTL_SECONDS == 60.0`（本包已改为 `< 5.0`）。

## 可复用范围（已验证再改）

| 复用项 | 位置 | 本包动作 |
|---|---|---|
| 决策契约 | `app/services/data_permission_contract.py` | **不改语义**；版本字段作为输入 |
| 版本指纹 | `computePolicyVersion`（同文件） | 保留，不替代单调计数器 |
| 统一守卫 | `app/services/data_access_guard.py` | legacy 执行改为 authoritative 读 |
| 资产口径 | `data_permission_asset_service.resolveEffectiveAssets`（无缓存） | 敏感复核的资产分支复用 |
| 授权写面 | `data_permission_grant_service.py` | 事务内加 `bumpPolicyVersion` |
| 迁移 0206 | `data_permission_asset_grant` | 不冲突；0207 纯新增版本表 |
| P0-08 会话归属 | `session_guard.assertSessionOwnership` | 不改；导出在其之后做权限复核 |

## 旧测试影响

- `test_table_acl_end_to_end.py`：TTL 断言 60 → `< 5`；其余 8 项逐字保留。
- `unit/test_data_permission_service.py`：TTL 注入 60 → 2，推进 61 → 3；语义不变。
