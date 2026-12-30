# D01 · 角色 / 权限 / 数据域 / 撤权 / 回滚 矩阵（隔离环境实测）

- **环境**：隔离后端 `http://127.0.0.1:18001` → PG `5434/qa_metadata_test_d01`（alembic `0234`）+ MySQL demo `wms_demo`（`qa_readonly` 只读）
- **证据**：`identity-matrix.json`、`role-verification.json`、`role-matrix.csv`、`evidence/role-verification.log`
- **工具**：`tools/provision_identities.py`、`tools/provision_datasource.py`、`tools/verify_identity_matrix.py`
- **实测结果**：身份开通 6/6 PASS；角色/权限/撤权/回滚检查 **14/14 PASS**（真实 HTTP + 真实 PG，非 mock）
- **口令纪律**：口令只经环境变量 `D01_PW_*` 注入；脚本不生成/不落盘/不打印；本文件与所有产物不含口令/token。

## 1. 身份与权限矩阵

| 别名 | 用户名 | userId | 角色码（roleId） | 组织（orgId） | 菜单码数（实测） | 数据源可见 | 业务源读取 | 职责/边界 |
|---|---|---:|---|---|---:|---|---|---|
| admin_a | d01_admin_a | 2 | `admin` (1) | `d01_org_admin` (1) | 70 | `d01_mysql_demo_ro` | ALLOWED | 管理员甲：发起/执行（隔离业务动作） |
| admin_b | d01_admin_b | 3 | `admin` (1) | `d01_org_admin` (1) | 70 | `d01_mysql_demo_ro` | ALLOWED | 管理员乙：复核/签认（不同凭证/会话；流程分离） |
| buyer_proc | d01_buyer_proc | 4 | `d01_buyer_proc` (2) | `d01_org_proc` (2) | 17 | `d01_mysql_demo_ro` | ALLOWED | 采购数据域；表级全量授权 |
| legal_proc | d01_legal_proc | 5 | `d01_legal_proc` (3) | `d01_org_legal` (3) | 12 | — | DENIED | 法务数据域；与采购角色码分叉，不互串 |
| user_plain | d01_user_plain | 6 | `d01_user_plain` (4) | `d01_org_plain` (4) | 5（item.* 仅 chat/home/profile） | — | DENIED | 普通角色最小权限；不得代用 admin |
| reviewer_b | d01_reviewer_b | 7 | `d01_reviewer` (5) | `d01_org_review` (5) | 10 | — | DENIED | 受限复核员（非 admin、无用户/角色/菜单管理面） |

> 角色码按组织分叉：`roles.code` 全局唯一而授权按 `role_id` 生效，共用角色码会让一个组织的
> 授权落到另一组织成员身上（沿用 V1.4 D01 既有口径）。管理员甲乙技术同权（平台无第二档超管），
> 责任分离为**流程性**（甲发起/乙复核/审计留痕）；需要技术分离时用 `d01_reviewer_b`（非 admin）。

## 2. 菜单 / 可见性 / 数据域实测（14/14 PASS）

| 检查 | 结果 |
|---|---|
| 各角色菜单集合互不相同（≥4 种） | PASS（5 种） |
| 普通角色菜单为最小集（item.* 仅 chat/home/profile） | PASS |
| 受限复核员无 item.adminUsers/adminRoles/adminMenus | PASS |
| 采购角色可见只读业务源 `d01_mysql_demo_ro` | PASS |
| 普通/法务/复核员均不可见该业务源（L0） | PASS |
| 只撤角色绑定时组织级授权仍生效（并集语义） | PASS（撤后 17 项不变） |
| 撤权（角色+组织）后菜单收缩 | PASS（17 → 2：item.profile/可管理的基线） |
| 撤权后看不到只读业务源 | PASS |
| 撤权后读业务源被拒（L0+L1/L2 双层守卫） | PASS（DENIED） |
| 回滚后菜单恢复 | PASS（17 项） |
| 回滚后重新看到只读业务源 | PASS |
| 回滚后可重新读业务源 | PASS（ALLOWED） |
| 撤销表级授权后读业务源被拒 | PASS（DENIED，fail-closed） |
| 恢复表级授权后可读业务源 | PASS（ALLOWED） |

数据源口径：`d01_mysql_demo_ro`（id=1，MySQL `127.0.0.1:3306/wms_demo`，只读账号 `qa_readonly`，
库侧 `GRANT SELECT ON wms_demo.*`；写探针 INSERT/UPDATE/DELETE/CREATE 均被库拒绝 1142）；
`visible_roles=["d01_buyer_proc"]`，`table_acl_enabled=true`；采购给全量 3 表，法务给子集 1 表，
普通/复核员无授权；introspect 成功（`schema_cache` 写入隔离库）。

## 3. 撤权 / 回滚操作手册（实测闭环）

| 层级 | 撤权动作 | 回滚动作 | 实测结论 |
|---|---|---|---|
| 角色绑定 | `PUT /api/v1/users/{id}/roles {"roleIds":[]}` | 重新 PUT 回角色 id | 只撤角色菜单不变（组织授权仍在）——有效权限 = USER ∪ ROLE ∪ ORGANIZATION 并集 |
| 角色+组织 | 同时 `PUT /api/v1/users/{id}/organizations {"organizationIds":[]}` | 还原角色 + 组织 | 菜单 17→2，数据源不可见、读取 DENIED |
| 表级授权 | `PUT /api/v1/data-permissions/roles/{roleId} {"datasourceId":1,"fullAccess":false,"tables":[]}` | 重新 PUT 回原授权（`fullAccess:true` + 原表清单） | 读取 DENIED → 恢复 ALLOWED |
| 管理员 | 不可移除最后一个 admin（平台守卫拦截） | 重新绑定 admin 角色 + 复核 `/auth/me` | 审批双岗：先恢复甲/乙之一 |

> 下游 D03/D04 撤权口径：要真正让身份失权，必须**同时**撤角色绑定与组织归属；仅撤角色不生效
> 是既有并集语义（不是缺陷）。撤权后旧链接/引用/报告/复制须重新鉴权（由下游路径实测）。

## 4. 反例与约束（已核对）

- 普通角色（`d01_user_plain`）菜单仅 5 项、无数据源可见、读业务源 DENIED —— 不默认用管理员替代。
- 法务角色无 `d01_mysql_demo_ro` 可见性；即便绕过 L0，其表级授权仅 1 张表（子集反例）。
- 复核员（非 admin）无用户/角色/菜单管理面，可用于验证「撤权后立即失效」。
- 以上均为**隔离环境合成测试身份**（`@example.invalid`），**不得**当作业务负责人签认或生产账号，
  也不替代 A-01/A-09/A-10 等真实授权（见 `approval-checklist.md`）。
