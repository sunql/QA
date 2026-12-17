# D06 · P0-08 —— 正文读取审批依据与审计证明（专项交付 → D07）

2026-12-16 ｜ 包号 **D06 · P0-08** ｜ 基线 SHA `993e7718`
配套：`role-matrix.csv`（四类主体 × 六操作可见集合）· `ownership-counts.csv`（隔离副本只读盘点）

## 1. 谁凭什么能读到正文（审批依据）

| 主体 | 审批依据 | 判定实现 | 拒绝时的响应 |
|---|---|---|---|
| 普通用户 · **本人**会话 | ① 归属事实（`session_ownership` 登记表 ∪ `session_message.user_id` 并集）② **当前**数据权限复核（`revalidateSessionReadAccess` → 权威源重算）③ 逐条可见性（`HistoryVisibility`：引用按当前文档状态、SQL 按当前表授权 + 执行时指纹比对） | `session_guard.assertSessionOwnership` → `session_access_revalidation` → `history_visibility.isolateUnverifiableHistory` | 失权 ⇒ 403；权威库不可用 ⇒ 503；无法归因 ⇒ 该条回答被**隔离**（中性占位，不删行） |
| 普通用户 · **他人 / 混合 / 无主** | **无依据** ⇒ 拒绝 | 守卫在加载正文、继承上下文、调模型、生成文件、删除台账**之前**抛错 | 403 / 422，detail 中性（`MSG_SESSION_NOT_OWNED`），**不回显**归属者 / 标题 / 费用 / 附件地址 |
| 普通管理员 · 他人 / 无主 / 混合 | ① `admin` 角色（治理排障）② **无主**场景：**以审计写成功为前提**（审计写不进去 ⇒ 503 fail-closed） | 守卫 admin 分支 + `_auditAdminSessionAccess`（独立短会话 commit） | 放行 + 一条 `SESSION_ACCESS` 审计；审计写失败（无主）⇒ 503 `MSG_SESSION_AUDIT_UNAVAILABLE` |
| 普通管理员 · **写入 / 复制 / 删除**他人或无主会话 | **无依据** ⇒ 拒绝（D06 新增，见 §4） | 守卫 admin 分支 `isWrite` / `copy` 判定 | 403 `MSG_SESSION_ADMIN_WRITE_FORBIDDEN`（**先写审计再拒绝**） |
| 公共示例副本（任意登录用户） | `session_ownership.is_public` 登记（内容已脱敏、无原件引用、无费用台账） | 守卫 `facts.is_public` 分支 | 读（含导出 / 复制）放行；**写 / 删除 / 续问**拒绝（`MSG_PUBLIC_EXAMPLE_READ_ONLY`） |

## 2. 审计写在哪、写了什么

| 触发 | 动作 | 载荷 | 落点 |
|---|---|---|---|
| 管理员跨用户访问（有主 / 无主 / 混合） | `SESSION_ACCESS` | `entity_type=session`、`entity_id_str=<sessionId>`、`actor=<admin userId>`、`before_json={"ownerUserId": <归属者或 null>}`、`after_json={"adminUserId": <admin userId>}` | `audit_log`（**独立短会话 commit** —— 复用请求会话会随请求结束被回滚） |
| 管理员读**公共示例** | **不写** | — | 公共副本对所有人都是普通读，不产生跨用户访问噪音 |
| 普通用户被拒（读 / 写 / 复制 / 导出 / 删除） | **不写** | — | 避免审计噪音掩盖真实越权尝试 |
| 管理员**被拒的写入**（D06 新增） | **写**（同 `SESSION_ACCESS`） | 同上 | 跨用户访问**尝试**本身必须留痕 |

自动化节点：

- 管理员读无主会话 ⇒ 恰好 1 条 `SESSION_ACCESS`，`before_json == {"ownerUserId": null}`
  → `test_session_guard_api.py::TestD06RoleMatrix::test_admin_read_of_ownerless_session_is_audited`、
  `test_p0_09_t03_public_example.py::TestAdminUnownedAudit::test_admin_access_to_unowned_session_is_audited`
- 管理员读他人会话 ⇒ 1 条，`before_json == {"ownerUserId": "alice"}`
  → `test_p0_09_t03_public_example.py::...::test_admin_access_to_other_users_session_is_still_audited`
- 管理员读公共副本 ⇒ **0 条**
  → `test_p0_09_t03_public_example.py::...::test_admin_reading_public_copy_is_not_audited`
- 管理员**写入被拒** ⇒ 仍 1 条（actor=root-admin）
  → `test_session_guard_api.py::TestD06AdminWriteBoundary::test_admin_write_is_still_audited`
- 拒绝路径零副作用 + 审计按既有规则
  → `test_session_guard_api.py::TestD06V13_01ZeroSideEffect::test_reject_paths_create_no_messages_tasks_or_copies`

## 3. 审计失败的口径（D06.03「审计失败不能返回受限内容」）

| 场景 | 口径 | 依据 | 自动化节点 |
|---|---|---|---|
| 管理员读**无主**会话，审计写失败 | **503 fail-closed**，不放行（这条审计就是管理员可读的唯一依据） | `session_guard.py`：`if not auditOk and ownerRef is None: raise 503` | `test_p0_09_t03_public_example.py::...::test_unowned_session_denied_when_audit_write_fails` |
| 管理员读**有主**会话，审计写失败 | 仍放行（授权依据是 admin 角色，审计只是留痕）；写失败 `logger.exception` 留痕 | `session_guard.py::_auditAdminSessionAccess` docstring | 口径登记（无独立用例：需故障注入审计表写入） |
| 普通用户被拒 | 不写审计 | — | `TestD06V13_01ZeroSideEffect` |

⇒ 「审计失败不能返回受限内容」在**授权依据就是审计**的场景（无主会话）已强制
fail-closed；其余场景的授权依据不是审计。

## 4. D06 新增：治理通道**只读**（附实测前后对比）

| 动作（管理员） | 修复前 | 修复后 | 后果说明 |
|---|---|---|---|
| 往**他人**会话续问（`POST /api/v1/chat`） | **200**（写入 2 行，`user_id=root-admin`） | **403** `MSG_SESSION_ADMIN_WRITE_FORBIDDEN` | 修复前：该会话归属变 `{alice, root-admin}` ⇒ 冲突态 ⇒ **alice 对自己的会话 403（被治理操作锁死）**；且这次**写**在审计里长得像一次**读** |
| 往**无主**会话续问 | **200** | **403** | 修复前：归属变 `{None, root-admin}` ⇒ 该会话**永久**失去回填 / 认领路径（回填分类恒为 `conflict`） |
| 删除**他人 / 无主**会话 | **204** | **403** | 修复前：破坏性写，销毁的正是排障证据本身 |
| 复制他人 / 无主会话 | 403（既有） | 403（不变） | 复制会生成自己名下的会话，丢失来源可信度 |
| 读他人 / 无主 / 混合会话 | 200 + 审计（既有） | 200 + 审计（**不变**） | 治理排障只读通道保留 |

改动落点：`backend/app/api/v1/session_guard.py`（admin 分支新增 `isWrite` 判定，22 行含注释）
+ `backend/app/services/messages_zh.py`（1 条文案常量）。**无迁移、无 DDL、无接口路径变更。**

## 5. 缺失历史依赖 ⇒ 不伪造执行时权限（D06.03）

| 情形 | 处理 | 标记 | 自动化节点 |
|---|---|---|---|
| 消息行**有**执行时指纹（`policy_fingerprint`），与当前重算一致 | 可展示 | `policy_status=complete` | `test_p103_t02_legacy_baseline.py`（complete 用例） |
| 有执行时指纹，但当前重算**不一致**（范围收窄） | **隔离** | `policy_status=narrowed` | `test_p103_t02_legacy_baseline.py` / `test_p103_dependency_contract.py` |
| 消息行**无**执行时指纹（存量行 / 无身份路径 / 无数据执行） | **不默认有权**；能归因到唯一数据源且当前有权则展示，否则隔离 | `policy_status=unknown`（**不可证**） | `test_p103_t02_legacy_baseline.py:752`「缺失依赖不得标记 complete」、`test_p103_dependency_contract.py:752` |
| 历史 SQL **无法归因**到数据源 | 隔离该条回答（中性占位，保留行） | `policy_status=unknown` | `test_p0_08_c05.py::test_c05_undeterminable_scope_isolates_sql_answer` |
| 复制（fork） | **不制造**执行时权限：副本不复制 `session_query_state` ⇒ 副本数据回答读时按「无法归因 ⇒ 隔离」处理；`sql_generated` 与执行时指纹只作**可复核的依赖证据**保留 | — | `test_p0_09_batch1_recheck.py`（副本继承执行快照用例） |

## 6. 生产核对单（**只读**，本包未执行生产）

发布负责人执行；**只读、不写生产**；**未知数字不得填 0**。

```bash
# ① 归属分类盘点（只读预演：不写任何表；输出只含脱敏 sessionId 与计数）
cd backend
DATABASE_URL=<生产只读连接> python -m scripts.session_ownership_backfill dry-run --output /tmp/p008-dryrun.json

# ② 审计面核对（只读）：管理员跨用户访问留痕是否齐全
PGPASSWORD=<pwd> psql -h <host> -p 5432 -U <user> -d <meta_db> -c \
 "SELECT action, count(*) FROM audit_log WHERE action='SESSION_ACCESS' GROUP BY action;"
PGPASSWORD=<pwd> psql -h <host> -p 5432 -U <user> -d <meta_db> -c \
 "SELECT entity_id_str, actor, created_at FROM audit_log WHERE action='SESSION_ACCESS' ORDER BY created_at DESC LIMIT 50;"
```

判据：

1. `dry-run` 退出码 `0`；
2. `counts.total` = `personal + organization + public + unknown + conflict`（互斥完备）；
3. `unknown` / `conflict` **不为 0 是正常的**（存量无主 / 混合会话本就该隔离）——
   **不得为了好看填 0**；若 `personal` 占比接近 100%，停下来复核是否存在历史批量打标；
4. `SESSION_ACCESS` 的行数与「管理员跨用户访问次数」量级相符；某条会话**只有读审计、
   却有写入痕迹**（消息行 `user_id` 出现管理员身份）⇒ 说明该会话在 D06 修复前被管理员
   写入过（归属已冲突）⇒ 列入人工复核清单（**本包不代为修复**）。

## 7. 证据文件位置

| 文件 | 内容 |
|---|---|
| `ownership-counts.csv` | 隔离副本只读盘点（脱敏 sessionId + 分类 + 计数块） |
| `evidence/dry-run-1.json` / `dry-run-2.json` | 两次只读预演输出（逐字一致 ⇒ 可重复） |
| `evidence/apply-1.json` / `apply-2.json` | 回填与重复执行（幂等） |
| `evidence/rollback.json` | 回退结果（reverted / conflict） |
| `evidence/ownership-after-apply.txt` / `ownership-after-rollback.txt` | 回填后 / 回退后的登记表快照 |
| `evidence/rollback-items.txt` / `batches.txt` | 回退批次台账与逐会话状态 |
| `verification.md` | 全部命令、退出码、逐项结论 |
