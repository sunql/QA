# B6 文档删除授权缺口 · V1.5.1 INT-07.Δ —— 任务与执行清单（tasks）

**基线**：`origin/main` `c3acbdc1`　**分支**：`fix/v15-b6-delete-auth`（worktree `.worktrees/v15-d`）

## 1. 任务书对照

| 项 | 任务书要求 | 本包动作 | 状态 |
|---|---|---|---|
| **Δ-1** | 优先处理 B6，追踪 DELETE→`deleteDocument` 身份传递，在服务层核验操作权限、组织与密级，记录拒绝审计 | 路由改 `requireAdmin` + 服务层 `_requireAdminActor` + `getDocument(user=actor)` 密级闸；拒绝发生在任何副作用/审计之前 | ✅ 完成 |
| **Δ-2** | 隔离夹具依次测试有权、他人无权、跨组织、撤权、无身份服务调用；实际结果写入 C09 | 新增 7 个用例项：admin 正例（含 L3）、owner 部门成员（本人）、他人、跨组织、admin 撤权后、无身份服务调用、无 DB 身份 admin 密级闸；拒绝后元数据/索引/原件/审计不变对账 | ✅ 完成（见 `verification.md`） |
| **Δ-3** | 若现有能力已满足 C09，保留复用结论并跳过；否则最小修复 | 起点不满足（RED）：非 admin 可删（204）；已最小修复（GREEN） | ✅ 已验证 |
| **禁用项** | 禁止生产试删；禁止「软告警后补闸」静默放行；不擅自发明新权限体系；产品策略待裁定写明 | 全程未触碰生产；沿用 `requireAdmin` / `PermissionDeniedError` / 既有密级服务；待裁定 D-B6-01～04 已登记 | ✅ 遵守 |

## 2. 实施记录（TDD）

1. **RED**：先在既有 `backend/app/tests/integration/test_document_delete_v2_shadow.py` 追加 B6 用例，
   运行修复前代码 ⇒ 非 admin 删除返回 204、密级闸未生效、服务层 `actor=None` 走异常路径；
   仅修测试夹具 admin 角色种子问题后确认 RED 命中生产缺口。
2. **GREEN**：修改 `documents.py` / `document_service.py` / `messages_zh.py`；
   同步 `unit/test_document_service.py` 的 actor mock 形状（断言不变）。
3. **回归**：见 `verification.md`（受影响文档套件 + unit）。
4. **归档**：本目录六件套。

## 3. 新增用例清单（7 项，全在既有 integration 文件内）

| # | 用例节点 | 身份/入口 | 断言要点 |
|---|---|---|---|
| 1 | `test_delete_document_denied_for_non_admin_identity_keeps_state[owner_member]` | 文档 owner 部门成员（本人，role=user） | 403；DB 全表/关联/审计/原件/向量/图/产物计数不变 |
| 2 | `test_delete_document_denied_for_non_admin_identity_keeps_state[other_user]` | 同表他人（role=user，不同部门） | 同上 |
| 3 | `test_delete_document_denied_for_non_admin_identity_keeps_state[cross_org]` | 跨组织（role=user，ORG-B） | 同上 |
| 4 | `test_delete_document_denied_after_admin_role_revocation` | admin 撤权（同一 Bearer 会话，撤权后 roles=()） | 撤权前同身份可删（前置对照）；撤权后 403 且状态不变；只读仍 200 |
| 5 | `test_delete_document_service_requires_admin_actor` | 后台入口直调 `DocumentService.deleteDocument`：`actor=None` / 非 admin | 两例均 `PermissionDeniedError`；状态不变 |
| 6 | `test_delete_document_fail_closed_when_admin_lacks_clearance` | 无 DB 身份的 stub admin（仅 L0/L1）对 L3 | 403（密级闸生效）；状态不变 |
| 7 | `test_admin_can_delete_document_with_metadata_index_and_audit` | 真实 DB admin 删 L3 | 204；catalog/version/parse/block/index_run/relation 清；Milvus v1/v2、图、产物清理被调用；审计 DELETE=admin；源对象保留 |

既有 4 条 delete 用例（v2 影子清理/失败容错/恶意 id）在本文件继续全绿。

## 4. CI 基线

- **未新增 integration 文件**；用例追加于既有文件 ⇒ 分片顺序不变 ⇒ **无需重算** `baseline.csv`。
- 本包不改 `baseline.csv`。

## 5. 提交

- 见 `summary.md` §5（本地 commit，未 push/未开 PR/未合并）。
