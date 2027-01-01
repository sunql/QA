# 授权决定 · 落库实施记录（2026-12-31 · 批次 1）

> 对应：`decision-authorization-batch.md` 的 **D-01 / D-02 / D-14**
> 目标库：5433 `qa_metadata`（**dev/prod 同库**）· 用户授权「现在做 ①」
> 备份：`backups/pg/qa_metadata_pre_authz_2026-12-31_2315.dump`（19.8MB，pg_restore --list 2064 条目可读）
> 回滚：`pg_restore` 该备份；或删掉下面列出的行（`id >= 965` 的角色 / `id >= 996` 的用户 / 6 条 grant）

## 1　D-01 · 五类业务签核角色 + 5 个可登录账号（`INSERT 0 5 / 0 6 / 0 6`）

### 角色（`roles`，id 965–969）

| id | code | name |
|---|---|---|
| 965 | `procurement_business` | 采购业务签核 |
| 966 | `legal_contract` | 法务合同签核 |
| 967 | `security_permission` | 安全权限签核 |
| 968 | `data_semantics` | 数据口径签核 |
| 969 | `session_product` | 会话产品签核 |

### 账号（`users`，id 996–1000）—— 签核人 孙启琳（兼任）

| id | username | display_name | 角色 |
|---|---|---|---|
| 996 | `sign_procurement` | 采购业务签核（孙启琳） | procurement_business |
| 997 | `sign_legal` | 法务合同签核（孙启琳） | legal_contract |
| 998 | `sign_security` | 安全权限签核（孙启琳） | security_permission |
| 999 | `sign_data` | 数据口径签核（孙启琳） | data_semantics |
| 1000 | `sign_session` | 会话产品签核（孙启琳） | session_product |

- 密码：**随机 16 位**，bcrypt(rounds=10) 存入 `users.password_hash`；**明文不进仓库**（只在主控会话里口头给出）
- `enabled=true`；`must_change_password=false`；`restricted_access=false`

## 2　D-02 · L2 密级身份（`users`，id 1001）

| id | username | display_name | role | restricted_access |
|---|---|---|---|---|
| 1001 | `l2_reader` | L2 密级读取（评测用） | `user` | **true** |

⇒ clearance 变为 `[L0/L1/L2]`；仍是**普通用户**（保住普通身份对照）—— 走的是 D03 说的「唯一免新增角色码的 L2 路径」。

## 3　D-14 · 补齐 6 张表授权（`data_permission_grant` 54 → 60）

`subject_type='ROLE'`, `subject_id=36` (user), `datasource_id=1`：

`DIM_DATE` · `DWD_ARRIVAL_NOTICE_LINE` · `DWD_CARRIER` · `DWD_COST_REDUCE_INV_DTL` ·
`DWD_COST_REDUCE_RCV_DTL` · `DWD_CUSTOMER`

⇒ ROLE user 的授权表 36 → **42**；建模 scope 20 表 **全部** 已授权。

## 4　验证

| 检查 | 结果 |
|---|---|
| `roles` 2 → **7** | ✓ |
| `users` 17 → **23** | ✓ |
| `user_roles` 13 → **19**（`INSERT 0 6`） | ✓ |
| `data_permission_grant` 54 → **60** | ✓ |
| `l2_reader.restricted_access` | **t** ✓ |
| **端到端登录** `POST /api/v1/auth/login`（sign_procurement） | **HTTP 200**，`roles: ['procurement_business']` ✓ |

## 5　未做 / 备注

- 密码明文只在主控会话给出；如需写进受控位置由用户定
- `users` id 996–1001、`roles` id 965–969 是新序列值（跳过了 1000 之前的一些历史空洞）
- 本次**未**动 `l3_acl`（0 行保持）；未动既有 admin/user 角色绑定
