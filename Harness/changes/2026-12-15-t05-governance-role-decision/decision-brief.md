# T05 治理授权与普通管理员分开 —— 决策书（decision brief）

> **性质**：决策材料，**不含实现**。决策人是仓库负责人（签署人）。
> **来源任务**：P0-08 任务书 T05「公共示例和新写约束」中的待决项
> （`docs/1211/1214/QA_Batch1_9_Harness_V1.2/02_P0-08_历史会话隔离_Harness_V1.2.md` §3 T05）。
> **上游结论**：`Harness/changes/2026-12-15-p0-08-batch1/design.md` §3「治理授权与普通管理员分开（T05）｜后置/待决」、
> `Harness/changes/2026-12-15-p0-08-batch1/summary.md`「未解除阻塞 1」、
> `Harness/changes/2026-12-15-p0-09-batch1/G1-checklist.md` §4 待决 1。
> **起草日期**：2026-12-15 · **工作区 HEAD**：`b76a5c9f`（分支 `docs/v12-batch1-handover`）
> **本文只做一件事**：把「谁能做什么、越权在哪、怎么分、代价多大」摆清楚，供签署人拍板。
> **本文不做**：不替签署人选方案、不写代码、不改测试、不改配置。

---

## 1. 问题陈述

1. 仓库当前的 RBAC **只有一个内置角色 `admin`**（`backend/app/models/rbac.py:35`），所有需要「超出本人范围」的权力——读他人会话、读历史无主会话、管理治理数据、管理用户与角色——都挂在同一个 `admin` 角色上，**没有第二种身份能把「治理授权」与「普通运维管理员」区分开**。
2. 越权点集中在会话归属守卫：`backend/app/api/v1/session_guard.py:130` 的 admin 分支让 `admin` 可以读取**任意他人会话**与**历史无主会话**，唯一的约束是「写一条 `SESSION_ACCESS` 审计」，且该审计对**有主**会话是 best-effort（写失败只记日志、不阻断），对**无主**会话才 fail-closed 503（`backend/app/api/v1/session_guard.py:143-148`）。
3. 也就是说：**「谁批准我读这一条无主/他人正文」这件事在系统里没有任何记录载体**——审计只回答「admin 读过了」，不回答「谁授权他读」「这次授权覆盖哪条会话」「授权是否仍然有效」。
4. `admin` 一肩挑的风险是：把**日常运维权限**（账号管理、菜单管理、字典/指标维护、数据表授权）与**敏感数据放行权**（跨用户读正文、无主正文放行）绑在同一个角色上 ⇒ 一旦该角色的账号被盗或被误授，暴露面是「全量公司会话正文 + 全量治理数据」；反过来，若为了收紧而直接收回 `admin` 的读权限，又会让排障能力归零。
5. 叠加一个现实约束：**`createPublicExample`（公共示例副本）目前没有任何生产 HTTP 入口**（`backend/app/services/public_example_service.py:40` 只被两个测试文件引用，`backend/app/api/v1/` 下无对应路由）⇒ 「谁能授权创建公共示例」这个治理动作，今天**在产品上根本不存在入口**，缺的不是角色，是**动作面**。

---

## 2. 现状事实与代码定位

> 每条都经过实读核对；未核实的一律写「未核实」。行号以 HEAD `b76a5c9f` 为准。

### 2.1 角色与主体模型

| # | 事实 | 位置 | 出处/备注 |
|---|---|---|---|
| F1 | 内置角色只有 `admin` 一个常量 | `backend/app/models/rbac.py:35` `ADMIN_ROLE_CODE = "admin"` | 全部角色判定都硬编码这个字符串 |
| F2 | `Role` 表是通用的（code 唯一，任意 code 合法），并非只允许 admin | `backend/app/models/rbac.py:137-153` | `code` 为 `String(64)` unique，无枚举约束 |
| F3 | 角色**创建接口允许任意非 admin 的 code** ⇒ 新增 `governance` 角色**不需要数据库迁移** | `backend/app/api/v1/roles.py:68`（docstring「code='admin' → 422」）、`backend/app/services/identity_service.py:308`（`if dto.code == ADMIN_ROLE_CODE: raise ValidationError`） | 只有 `admin` 被拒；其余 code 走 `uq_roles_code` 冲突检查 |
| F4 | 角色删除守卫也只保护 `admin` | `backend/app/services/identity_service.py:358` `if row.code == ADMIN_ROLE_CODE: raise ConflictError` | 非 admin 角色可被任意 admin 删除 |
| F5 | 前端已有完整角色 CRUD 页（可创建任意 code 的角色） | `frontend/src/pages/AdminRolesPage.tsx`（276 行）、`frontend/src/api/roles.ts` | `RoleCreate.code` 后端正则 `^[a-z][a-zA-Z0-9_]*(\.[a-z][a-zA-Z0-9_]*)*$`（`backend/app/schemas/rbac.py:22,85`）⇒ `governance` 合法 |
| F6 | 三主体授权体系存在两套：菜单级 `permission_grant` 与表级 `data_permission_grant` | `backend/app/models/rbac.py:225`（`PermissionGrant`）、`backend/app/domain/models.py:1069`（`DataPermissionGrant`） | 主体枚举 `GrantSubjectType ∈ {USER, ROLE, ORGANIZATION}`（`backend/app/domain/enums.py:452-463`） |
| F7 | **`permission_grant` 的授权粒度是 `menu_code`（FK→`menu_config.code`）** ⇒ 它**无法表达「治理授权」这种非菜单能力** | `backend/app/models/rbac.py:225-260`；写入前用「全部叶子菜单 code」校验入参：`backend/app/api/v1/rbac_grant.py:31` `valid = await MenuConfigService(session).leaf_codes(only_visible=False)` | 未知 code → `ValueError` → 422 |
| F8 | 菜单授权合集**只作用于菜单可见性**，不做逐 API 403 | 合集计算 `backend/app/services/permission_service.py:153 computeEffective`；生产调用方仅 `backend/app/services/menu_visibility.py:62`、`backend/app/services/home_favorites_service.py:180`、`backend/app/api/v1/home.py:73`、`backend/app/api/v1/menu_config.py:57`、`backend/app/api/v1/users.py:312` | 这与「RBAC 底座只管菜单可见性」的历史决策一致 |
| F9 | admin 在两套授权里都是**旁路全量** | `backend/app/services/permission_service.py:86` `is_superuser = any(code == ADMIN_ROLE_CODE ...)`；`backend/app/services/data_permission_contract.py:222-230` `isAdminSubject` | |
| F10 | 种子只建 admin 角色 + admin 用户 + 绑定，**没有任何其他角色行** | `backend/scripts/seed_rbac.py:48-118` `seedRbacBaseline` | 全仓 `INSERT INTO roles` 只此一处；`alembic/versions/` 下无任何插入 roles 的迁移 |
| F11 | 非 admin 角色**已有可用先例**（`compliance_officer` / `restricted_viewer`），且是「额外能力」而非「admin 替代」 | `backend/app/services/document_clearance.py:44` `_hasRole`、`:68` `hasComplianceRole`、`:71` `if _hasRole(user,"admin") or hasComplianceRole or inL3Acl`、`:83` `restricted_viewer` | 这两个角色**未种子化**，只在测试里手工 INSERT（`backend/app/tests/integration/test_documents_clearance.py:544`）⇒ 仓内已有「角色码当能力位」的既成模式 |
| F12 | 角色码字符串解析有 SSOT（逗号串↔列表） | `backend/app/domain/role_codes.py`（`parse_role_codes` / `join_role_codes`） | 角色码**大小写敏感**，不归一（该文件 docstring 明示） |

### 2.2 admin 门禁面（硬编码 `"admin"` 字符串，共 27 个文件 / 35 处）

| # | 事实 | 位置 |
|---|---|---|
| F13 | 两个共享 admin 守卫，都硬编码字符串判定 | `backend/app/dependencies.py:543` `getAdminOnlyActor`（`if "admin" not in (user.roles or [])` → 403）、`:566` `requireAdmin`（→ `PermissionDenied`） |
| F14 | 治理写入口全部走 `requireAdmin` / `getAdminOnlyActor` | 计数（`grep -rn ... backend/app/ \| grep -v "/tests/"`）：`requireAdmin` 134 处、`getAdminOnlyActor` 96 处；其中落在 `backend/app/api/` 下的分别为 116 / 90 处（**粗略计数，未逐文件核对用途**） |
| F15 | 治理写入口有**生产装配守卫**测试，新写入口必须登记 | `backend/app/tests/integration/test_governance_write_route_auth.py:34` `_WRITE_ROUTES`；该守卫直接构建生产 app（`app.main.createApp()`） |
| F16 | 规则文件已把「治理写入口」写成制度，并留了已知缺口 | `Harness/rules/权限与安全规范.md:9-35`（§「治理写入口（admin 门禁）」；第 29-35 行明确「类/属性与数据源导入的 REST 写路由仍只要求登录」「统一到 admin 还是补齐 owner ACL 属产品决策，需另立项」） |
| F17 | 前端按 admin 隐藏治理写按钮，判定同样是硬编码 | `frontend/src/components/chat/TermDictionaryManager.tsx:15`、`frontend/src/components/ontology/ClassTab.tsx:94`、`frontend/src/components/ontology/MetricTab.tsx:171` |

### 2.3 会话归属守卫（P0-08/P0-09 已落地部分）

| # | 事实 | 位置 |
|---|---|---|
| F18 | 归属事实源 = `session_ownership` 登记表 ∪ `session_message.user_id` 并集；无主/冲突 ⇒ 拒绝 | `backend/app/services/session_ownership_service.py:56` `loadSessionOwnershipFacts`、`:119` `claimSessionOwnership`、`:146` `claimSessionOwnershipInSession` |
| F19 | 归属判定唯一落点 `assertSessionOwnership`，三种口径 `claim` / `write` / `copy` | `backend/app/api/v1/session_guard.py:93`（函数定义）、`:94-116`（签名与 docstring） |
| F20 | 读 / 复制 / 写三种口径的实际调用点各 1 处 | `backend/app/api/v1/session.py:163`（usage）、`:181`（usage/list）、`:215`（messages）、`:354`（export.pdf）= 读；`:263` fork = `copy=True`；`:300` delete = `write=True` |
| F21 | 公共示例（`is_public`）**读放行、写/删/续问一律 403**（管理员同） | `backend/app/api/v1/session_guard.py:122-128` + `backend/app/services/messages_zh.py:839` `MSG_PUBLIC_EXAMPLE_READ_ONLY` |
| F22 | **admin 分支：读任何会话都放行**；只要不是「本人独占」就写一条 `SESSION_ACCESS` 审计 | `backend/app/api/v1/session_guard.py:130-142` |
| F23 | 审计对**有主**会话 best-effort（写失败只记日志不阻断），对**无主**会话 fail-closed 503 | `backend/app/api/v1/session_guard.py:143-148`；`backend/app/services/messages_zh.py:842` `MSG_SESSION_AUDIT_UNAVAILABLE`；审计写入在独立短会话 `backend/app/api/v1/session_guard.py:55` `_auditAdminSessionAccess` |
| F24 | admin **复制**他人/无主会话被拒（复制口径比读严） | `backend/app/api/v1/session_guard.py:149-150` `if copy and facts.has_records and not isSoleOwner: raise` |
| F25 | 审计动作 `SESSION_ACCESS` 已在 DB CHECK 白名单里 | `backend/app/domain/models.py:2143`（`ck_audit_log_action` 含 `'SESSION_ACCESS'`）、`backend/app/services/audit_service.py:43` `_VALID_ACTIONS` |
| F26 | 归属登记表模型 | `backend/app/domain/models.py:1561-1606` `SessionOwnership`（`source` CHECK ∈ claim/backfill/public/fork，`:1594`；`is_public` 列 `:1586`） |
| F27 | 公共示例归属哨兵是假用户 `public-example` | `backend/app/services/public_example_service.py:27` `PUBLIC_EXAMPLE_OWNER = "public-example"` |

### 2.4 公共示例的入口缺口

| # | 事实 | 位置 |
|---|---|---|
| F28 | `createPublicExample` 只在**服务层**存在，**没有任何生产 HTTP 入口** | 定义 `backend/app/services/public_example_service.py:40`；引用方只有 `backend/app/tests/integration/test_p0_08_acceptance.py:39` 与 `backend/app/tests/integration/test_p0_09_t03_public_example.py:30`；`backend/app/api/v1/` 下无任何 public-example 路由 |
| F29 | 前端没有公共示例流程 | `frontend/src/` 全量 grep「公共示例 / public-example / publicExample」无命中 |
| F30 | 公共示例能力本身是完整且已测试的（脱敏副本 + 只读 + fork） | `backend/app/services/public_example_service.py:46-52` docstring；测试 `backend/app/tests/integration/test_p0_09_t03_public_example.py`（19 条） |

### 2.5 可复用的既有「治理/审批」机制（若走审批路线）

| # | 事实 | 位置 |
|---|---|---|
| F31 | P5 工作流定义带 `domain_code` / `capability_code`（**仓内已存在「能力码」概念**） | `backend/app/domain/workflow_models.py:113-129` |
| F32 | 审批任务是**开放对象模型**（`subject_type` + `subject_id` 引用被审对象），docstring 明写「WP-ONT-AI A4 的『四眼审核』可直接复用这张表」 | `backend/app/domain/workflow_models.py:378-430`（`:409` `subject_type`、`:412` `subject_id`、`:423` `approver_role`） |
| F33 | 审批决策要求**已校验身份**（JWT 验签过，`isRealIdentity`）⇒ 现成的「四眼 + 审计可信」机制 | `backend/app/api/v1/workflow.py:21-25`；`backend/app/dependencies.py:111` `isRealIdentity` |
| F34 | ⚠️ 整个 workflow 子系统**默认关闭**（`ENABLE_WORKFLOW` 默认 false），关闭时整组路由不注册（404） | `backend/app/config.py:268` `enableWorkflow: bool = Field(default=False, alias="ENABLE_WORKFLOW")`；`backend/app/main.py:905-913` 条件注册 |
| F35 | 全局能力开关有现成载体：`system_config` KV 表 + admin 可改 + 写审计 | `backend/app/models/system_config.py:30` `SystemConfig`；`backend/app/services/system_config_service.py:46` `updateValue`（写 audit_log）；样例 `backend/scripts/seed_system_config.py:55` `CHART_CONFIG_SEEDS` |

### 2.6 迁移头（用于第 4 节迁移号推算）

| # | 事实 | 位置 |
|---|---|---|
| F36 | Alembic **当前唯一 head = `0213`**（`0213_business_object_header_class_nullable.py`，`down_revision = "0212"`），链长 211、无第二个 head | 用 AST 解析 `backend/alembic/versions/*.py` 的 `revision` / `down_revision` 实测：head 集合 = {`0213`}（注意：`0091_wiki_ontology_link` 只是链上节点，`0092` 的 `down_revision` 指向它） |
| F37 | 迁移文件名前缀序号串行占号、文件名 ≤ 32 字符（`alembic_version.version_num varchar(32)`） | `backend/alembic/versions/0072_evaluation_report.py:9`、`:0074_dq_eval_report_progress.py:10`、`:0076_data_quality_rule_params.py:12` |
| F38 | **下一个可用迁移号 = `0214`**（`0214` 尚不存在，`0213` 是 head） | `ls backend/alembic/versions/ \| grep 0214` ⇒ 无 |

---

## 3. 目标与非目标

### 3.1 目标（本次决策要解决的）

- **G1**：让「**治理授权**」（放行跨用户/无主正文的授权能力）与「**普通管理员**」（日常运维与治理数据维护）**在权限模型上可区分**。
- **G2**：给「治理授权」一个**可查、可撤、可审计的载体**——谁、对哪条会话、依据什么、在什么时间被放行。
- **G3**：明确「**创建/授权公共示例**」这类动作的归属主体与门禁口径（今天该动作**无入口**，需要同时决定是否开入口）。
- **G4**：保持与既有 `session_ownership` 归属模型、**三主体授权体系**（USER/ROLE/ORGANIZATION 并集）、`data_permission_grant` 表级授权的既有语义**不打架**。

### 3.2 非目标（本次决策**明确不做**）

| # | 不做项 | 理由（出处） |
|---|---|---|
| N1 | **不改数据权限模型**（`data_permission_grant` 的表级授权语义、源级开关 `table_acl_enabled`） | 该模型是执行层唯一边界，语义已收口（`Harness/wiki/data-permission.md`）；本决策与之无关 |
| N2 | **不做细粒度策略引擎**（ABAC / 规则表达式 / 策略 DSL） | YAGNI；仓内没有策略引擎先例（`capability_code` 只是工作流定义的字段，不是策略引擎） |
| N3 | **不改 `session_ownership` 的归属语义**（无主/冲突仍拒绝、公共示例仍只读） | P0-08/P0-09 已交付并有 56+92 条回归锁定（`Harness/changes/2026-12-15-p0-08-batch1/summary.md`） |
| N4 | **不顺带收口其他治理写入口缺口**（`POST /ontology/classes` 等仍只要求登录） | 那是独立立项（`Harness/rules/权限与安全规范.md:29-35`），与 T05 无关 |
| N5 | **不新建第二套授权服务 / 第二套主体表** | 任务书硬约束（`02_P0-08...md` §2「禁止重复创建公共表、独立授权服务或并行抢占迁移号」） |
| N6 | **不生产执行存量回填 / 不发版** | 任务书硬约束；本包只出决策材料 |
| N7 | **不把 `createPublicExample` 的 HTTP 入口当作本次交付物** | 入口设计是独立产品决策（见 OQ-3）；本决策只决定「若开入口，授权口径是什么」 |

---

## 4. 三个候选方案（+ 一个补充方案）

### 方案一：新增独立 `governance` 角色（角色码当能力位，沿用三主体**绑定**机制）

**机制**
新增角色 code `governance`（`Role` 表新行）。持此角色者可执行「治理动作」；`admin` 保留原有全部能力。守卫侧从「`"admin" in roles`」扩展为「`"admin" in roles or "governance" in roles`」的**并集**判定（对**读/放行类**动作），写类动作仍只 admin。

**角色 / 权限数据模型怎么落**
- `roles` 表**加一行**即可（F3：`POST /api/v1/roles` 允许任意非 admin code ⇒ **零迁移**）。落地方式是：在 `backend/scripts/seed_rbac.py` 的 `seedRbacBaseline` 旁新增一个幂等 `seedGovernanceRole()`（沿用同款 `pg_insert(...).on_conflict_do_update` 模式），lifespan 调用（种子 §1 注释「加 seed 函数记得同步 lifespan」是本仓既有教训）。
- 用户↔角色绑定走**既有** `user_roles` 表 + 既有 `PUT /api/v1/users/{id}/roles`（`backend/app/api/v1/users.py:229`）。
- ⚠️ **三主体并集在这里只能覆盖「角色绑定」这一层**：组织维度要生效必须给 `organizations` 主体也授角色，而 `permission_grant` 只能授**菜单 code**（F7）⇒ **「治理授权」无法用 `permission_grant` 表达**。若要按组织批量授权治理能力，需要**新表**（见下）。

**需要哪些迁移**
- **零迁移**版本（推荐给最小落地）：角色行靠 seed 脚本 + 角色绑定靠 `user_roles`；守卫侧代码按角色码判定（沿 F11 `compliance_officer` 先例）。**下一个可用迁移号 `0214` 不需要动**。
- **需要迁移**版本（若要求「按组织/按用户授予治理能力、且可审计授权记录」）：新增 `governance_grant(subject_type, subject_id, capability_code, granted_by, granted_at, revoked_at)` ⇒ **迁移 `0214_governance_grant.py`**（文件名 24 字符 ≤ 32，符合 F37；`down_revision = "0213"`）。
- 若新增审计动作（如 `GOVERNANCE_ACCESS`），须同步放宽 `ck_audit_log_action`（先例：`backend/alembic/versions/0205_session_ownership.py:153-155`）⇒ 也归入 `0214`。

**对现有 API / 前端 / 测试的影响面**
- API：改 `backend/app/api/v1/session_guard.py:51-52` `_isAdmin` ⇒ 拆成 `_isAdmin` / `_isGovernance` 两判；改 `backend/app/dependencies.py:543,566` 两个共享守卫（是否让 governance 继承 `requireAdmin` **需拍板**，见 OQ-2）；受影响端点 = `backend/app/api/v1/session.py` 的 6 个调用点 + `backend/app/api/v1/chat.py:54,80,111,253`、`backend/app/api/v1/documents.py:1390`、`backend/app/api/v1/wiki.py:1393`、`backend/app/api/v1/evidences.py:55`。
- 前端：治理入口按角色隐藏的判定从 `.includes("admin")` 扩为 `.includes("admin") || .includes("governance")`（`frontend/src/components/chat/TermDictionaryManager.tsx:15` 等 3 处）。
- 测试：`backend/app/tests/integration/test_session_guard_api.py`（25 条，含 `test_admin_bypasses_guard`）需新增 governance 维度对应用例；`backend/app/tests/integration/test_p0_09_t03_public_example.py`（19 条）需补 governance 主体行；`backend/app/tests/integration/test_governance_write_route_auth.py` 的 `_WRITE_ROUTES` 需按新守卫口径调整。

**变更规模估计**
零迁移版：后端 ~6 文件 / ~120 行 + 前端 ~4 文件 / ~20 行 + 测试 ~2 文件 / ~10 条用例；**1 个迁移版**：后端 ~10 文件 / ~300 行 + 迁移 1 + 前端同上 + 测试 ~4 文件 / ~20 条用例。

**风险与回退**
- 风险 R1：**admin 旁路仍在**（F9）⇒ 只要还有 admin 账号，「治理授权可追溯」的目标被 admin 路径绕开；必须同时决定 admin 是否也要走授权记录（OQ-1）。
- 风险 R2：治理角色**无人可授**时 ⇒ 全系统退化回今天的行为（静默失败）。需在发布检查单里列「至少 N 个 governance 绑定」核对项。
- 风险 R3：角色码硬编码散落（今天 admin 判定已散落 27 文件 / 35 处）⇒ 新增第二套判定会复制同一技术债。**缓解：判定收敛到一个模块**（如 `backend/app/services/role_capability.py`），不新增散落点。
- 回退：`git revert` 该提交即可（无数据写入）；若已发版需 `alembic downgrade 0213`（若用了 `0214`）；角色行与 `user_roles` 绑定可保留（不影响 admin 语义）。

---

### 方案二：能力开关（capability / feature flag，不新增角色）

**机制**
不新增角色。定义一组「治理能力码」（如 `session.cross_user.read`、`session.unowned.read`、`public_example.authorize`），能力是否生效由**运行时开关**决定：开关开 ⇒ 命中者放行；开关关 ⇒ 一律按普通用户拒绝。放行全程写审计。

**角色 / 权限数据模型怎么落**
- 开关落 `system_config` KV（`backend/app/models/system_config.py:30`），key 形如 `GOVERNANCE_CAPABILITY_SESSION_CROSS_USER_READ`；admin 可改、写审计（F35）。**零迁移**（表已存在；行由 seed 脚本或 admin UI 写）。
- ⚠️ **全局开关不区分「普通管理员」与「治理授权人」**：开关一开，**所有 admin** 都获得该能力 ⇒ **G1（身份可区分）未达成**，只达成 G2（可审计）与部分 G4。
- 若要求**按人**开关 ⇒ 需要给 `users` 加列（如 `governance_capabilities JSONB`）⇒ **迁移 `0214_user_gov_caps.py`**（22 字符 ≤ 32；`down_revision = "0213"`）。⚠️ 文件名不能超 32 字符：`0214_user_governance_capabilities.py` = 36 字符，**超限**，须缩短（DB 侧 `alembic_version.version_num` 本身也是 `varchar(32)`）。

**需要哪些迁移**
- 全局版：零迁移。
- 按人版：`0214`（新增列 + 索引 + CHECK）；若要「授权记录 + 撤销」历史，则另需一张表 ⇒ `0214` 内一并建或拆 `0215`（`0215` 视 `0214` 是否已被别的包占用而定；**当前 `0214` 空闲**，见 F38）。

**对现有 API / 前端 / 测试的影响面**
- API：守卫里每个治理动作点各查一次 `system_config`（**注意热路径成本**：session 读端点每次请求都要判 ⇒ 必须做进程内缓存 + 失效策略，否则引入新的性能回归；参照 P0-07 的缓存身份隔离教训 `Harness/changes/2026-12-15-p0-07-batch1/design.md` §2）。
- 前端：几乎无改动（开关是后端语义）。
- 测试：需要「开关开/关」两套夹具；`system_config` 改值是**全局**的 ⇒ **测试互相污染风险**（同一测试库并发）⇒ 需专用库或事务内回滚。

**变更规模估计**
全局版：后端 ~5 文件 / ~150 行（含缓存与失效）+ 测试 ~3 文件 / ~15 条用例；按人版：+ 迁移 1 + `users` 读写面 + 前端 ~2 文件 / ~40 行（若要做用户管理 UI）。

**风险与回退**
- 风险 R1：**无法区分身份**（上节）⇒ 这是本方案最致命的短板，与 G1 冲突。
- 风险 R2：**全局开关的爆炸半径**：一个开关影响所有 admin，回退成本高（且开关状态漂移难排查）。
- 风险 R3：`system_config` 改动写 audit 但**不是权限授权记录** ⇒ 事后无法回答「谁在什么时候被允许了什么」。
- 回退：关开关即回到今天行为（秒级），代码 revert 亦可；迁移按 `downgrade 0213` 回滚。

---

### 方案三：保持 admin 单角色，用**操作范围**约束（受限入口 + 全量审计）

**机制**
角色不变（仍只有 admin）。但把「治理授权」从「一个角色能干什么」改成「**从哪个入口、走哪条受控通道**」：
1. 「创建/授权公共示例」走**独立受限入口**（当前无入口 ⇒ 需新建一条，权限只认 admin + 强制填授权理由 + 强制写审计）；
2. 「跨用户/无主正文放行」只允许在**排障专用入口**（如 `/admin/sessions/{id}/inspect`）发生，会话普通读端点对 admin **不再放行**；
3. 其余一切走全量审计。

**角色 / 权限数据模型怎么落**
- 角色：零变化。
- 授权记录：新表 `governance_access_grant(session_id, granted_by, reason, granted_at, expires_at, revoked_at)` ⇒ **迁移 `0214_governance_access_grant.py`**（`down_revision = "0213"`）。这是本方案唯一的迁移。

**需要哪些迁移**
- **`0214_governance_access_grant.py`**（31 字符 ≤ 32）；若新增审计动作 `GOVERNANCE_ACCESS`，同批放宽 `ck_audit_log_action`（先例 0205）。

**对现有 API / 前端 / 测试的影响面**
- API：**改动最重**——admin 在**普通会话读端点**的放行要被收走 ⇒ `backend/app/api/v1/session_guard.py:130-151` 的 admin 分支要改成「有有效授权记录才放行」，并新增授权/撤销/查询接口；`backend/app/api/v1/session.py` 6 个调用点 + `chat.py` 4 处 + `documents.py` / `wiki.py` / `evidences.py` 各 1 处全部受影响。
- 前端：需新增「排障/治理」页面与授权表单（无现成页可复用；`frontend/src/pages/` 下无同类页）。
- 测试：`test_session_guard_api.py` 的 admin 用例（`test_admin_bypasses_guard`）**语义要改**（admin 不再无条件放行）⇒ 属于**行为破坏性变更**，须重写既有断言并同步 `Harness/changes/2026-12-15-p0-08-batch1/routes.csv` 的 `guard_after_p008` 列。

**变更规模估计**
后端 ~14 文件 / ~600 行 + 迁移 1 + 前端 ~6 文件 / ~400 行 + 测试 ~6 文件 / ~30 条用例（**本方案规模最大**）。

**风险与回退**
- 风险 R1：**排障能力被削弱**（admin 也要先申请授权）⇒ 故障时可能因审批流程卡住；这是本方案最大的**运营风险**。
- 风险 R2：**行为破坏性变更** ⇒ 现有 25 + 19 条守卫测试的 admin 断言需重写 ⇒ 回归面大、易引入假绿。
- 风险 R3：授权记录若不能自动过期，会变成「一次性开后长期有效」⇒ 等价于没分离（须强制 `expires_at`）。
- 回退：`git revert` + `alembic downgrade 0213`；但**生产已收紧的会话读权限**需人工回滚配置，运营成本高。

---

### 方案四（补充）：治理授权走既有 P5 审批面（`domain_code` / `capability_code` + 四眼）

**机制**
不新增角色表语义，而是复用 P5 工作流/审批底座：把「放行某条会话正文」建模为一条**审批工单**（被审对象 = `subject_type='session'` + `subject_id=<sessionId>`，与 F32 的开放对象模型同构），审批人按 `approver_role` 判定；审批通过 ⇒ 生成一条 `governance_access_grant`（同方案三的表）⇒ 守卫按该记录放行。能力码用 `WorkflowDefinition.capability_code`（F31）。

**角色 / 权限数据模型怎么落**
- 工作流定义行（`workflow_definition`）按 `domain_code='session_governance'` / `capability_code='cross_user_read'` 落一条 PUBLISHED 定义；审批任务落 `approval_task`（既有表，F32）。
- 授权结果落 `governance_access_grant` ⇒ **迁移 `0214_governance_access_grant.py`**（与方案三同一张表，**可与方案三合并**）。

**需要哪些迁移**
- **`0214`**（`governance_access_grant` 表；`workflow_definition` / `approval_task` 表已存在，不需动）。

**对现有 API / 前端 / 测试的影响面**
- API：同方案三（守卫要认授权记录），但**额外**依赖 workflow 子系统的 `ENABLE_WORKFLOW` 开关（F34）⇒ **默认关闭时治理面整体不可用** ⇒ 必须在项目里显式打开该开关并处理 `workflowAuthMisconfiguration` 告警（`backend/app/config.py:596`）。
- 前端：审批与待办页在 P5 已有 ⇒ **可复用**（比方案三少造页面）。
- 测试：需同时跑 workflow 子系统夹具；`backend/app/tests/` 里 workflow 相关套件不在 P0-08 核心集合内。

**变更规模估计**
后端 ~14 文件 / ~600 行 + 迁移 1 + 前端 ~3 文件 / ~150 行（复用审批页）+ 测试 ~6 文件 / ~30 条用例。

**风险与回退**
- 风险 R1：**强依赖一个默认关闭的子系统**（F34）⇒ 治理能力随 `ENABLE_WORKFLOW` 开关起落，是「没开 = 没有这个面」的运营陷阱。
- 风险 R2：**审批时延**成为排障瓶颈（同方案三 R1）。
- 风险 R3：P5 的审批决策要求 `isRealIdentity`（F33）⇒ 排障者必须走 JWT 登录，不能用 stub 头 ⇒ 现场排障可能因此不可用。
- 回退：同方案三；但**额外**要处理 `ENABLE_WORKFLOW` 开关复位。

---

## 5. 方案对比表

| 维度 | 方案一 `governance` 角色 | 方案二 能力开关 | 方案三 操作范围约束 | 方案四 走 P5 审批面 |
|---|---|---|---|---|
| **分离强度**（G1 身份可区分） | **强**：admin 与 governance 是两个可分别授予的角色码 | **弱**：全局开关不区分主体；按人版才达「中」 | **中**：靠「走哪个入口」而非「你是谁」区分 | **强**：授权人与被授权人天然分离（审批四眼） |
| **迁移成本** | 零迁移版≈0；带授权表版 = `0214` | 全局版 = 0；按人版 = `0214` | `0214`（授权记录表必需） | `0214`（与方案三同一张表） |
| **前端改动** | 中（~4 文件 / ~20 行，扩角色判定） | 极小（全局版）→ 中（按人版需管理 UI） | **大**（~6 文件 / ~400 行，新治理页） | 中（~3 文件 / ~150 行，复用审批页） |
| **测试改动** | 中（~2 文件 / ~10 条，扩主体维度） | 中（~3 文件 / ~15 条，开关两态；**全局开关有串扰风险**） | **大**（~6 文件 / ~30 条；**admin 断言需重写**） | 大（~6 文件 / ~30 条 + workflow 夹具） |
| **生产运维影响** | 低-中：需在生产授 N 个 governance 绑定，否则能力不生效（静默退化） | **高**：一个全局开关影响全体 admin，爆炸半径大 | **高**：排障流程改变，故障时可能被授权流程卡住 | **高**：额外依赖默认关闭的 `ENABLE_WORKFLOW` |
| **可回退性** | **最好**：`git revert` 即可，无数据写入（零迁移版）；带表版可 `downgrade 0213` | 好：关开关秒级回退 | 差：权限已收紧，回退需人工恢复 | 差：同方案三 + 开关复位 |
| **与既有 `session_ownership` 契合度** | **高**：不碰归属语义；只是「谁能读」多一个角色位（先例 F11 `compliance_officer`） | 高：不碰归属语义 | 中：需要新增授权记录表与归属表并行 ⇒ 两套状态需一致性纪律 | 中高：授权记录与归属记录并行，同上；但审批天然带时间与四眼 |
| **与三主体授权体系契合度** | **中**：角色绑定可用既有 `user_roles`；但「按组织/按用户授权治理能力」因 `permission_grant` 只认菜单 code（F7）而**无法复用**，需新表 | 低：开关不参与三主体 | 低-中：需自建主体列 | 低-中：需自建主体列（`approval_task.approver_role` 是**单角色**，非三主体并集） |
| **可审计性**（G2） | 中：有动作审计（`SESSION_ACCESS`），**无授权记录** | 中：有动作审计，无授权记录 | **强**：有授权记录（谁/对谁/何时/为何/何时失效） | **最强**：授权记录 + 审批链 + 四眼 |
| **是否满足「公共示例授权」诉求**（G3） | 可：开入口后按 governance 角色判定 | 可：按开关 | 可：按受限入口 | 可：按审批面（最贴「授权」语义） |
| **是否需开新 HTTP 入口** | 是（公共示例创建入口缺失，F28/F29） | 是 | 是 | 是 |

---

## 6. 推荐方案 + 理由

**推荐：方案一（新增独立 `governance` 角色）+ 零迁移落地（角色行走 seed，绑定走既有 `user_roles`）**，
并**把「授权记录」作为该方案的下一期（可与方案三的 `governance_access_grant` 表合并实现）**。

**理由**

1. **它是唯一在「零迁移」前提下达成 G1 的方案**。F3 已确认 `POST /api/v1/roles` 允许任意非 admin code ⇒ `governance` 角色不需要任何 schema 变更；F11 证明「角色码当能力位」在本仓**已有既成模式**（`compliance_officer` / `restricted_viewer`），不是新发明。
2. **它最贴合本仓的授权心智模型**。三主体并集（USER/ROLE/ORGANIZATION）已经在 `permission_grant` 与 `data_permission_grant` 两处跑通（F6），`user_roles` 的 set-replace 语义、版本 bump（`bumpPolicyVersion`）、审计 outbox 都现成。用「角色」表达「能力集合」比新造能力表更一致。
3. **变更规模最小、回退最干净**。零迁移版只动守卫判定与前端角色判定；回退 = `git revert`，没有数据写入、没有 `downgrade`、没有行为破坏性变更（对比方案三要重写 25 条既有 admin 断言）。
4. **它不与既有治理面打架**。`requireAdmin` / `getAdminOnlyActor`（F13）保持不变 ⇒ 134 + 96 处治理写入口**零影响**（F14）；新增的 governance 只影响**会话读/放行**这一窄面，爆炸半径可控。
5. **它把「授权记录」这一缺口显式留成第二期而不是硬塞进第一期**。今天的 `SESSION_ACCESS` 审计（F25）已经能回答「admin 读过了」，只是回答不了「谁授权的」；方案一的角色层解决了「**谁具备这类能力**」，授权记录解决「**这一次具体放行是谁批的**」——两层分开做，符合 KISS，也避免第一期就把审批时延引入排障路径。

**该推荐成立的前提（必须同时满足，否则推荐不成立）**

- **P1**：签署人接受「admin 仍保留跨用户读权限」这一现状（即 admin 不进授权记录体系）。若不接受，方案一被降级为「只解决一半」，须直接走方案三/四。
- **P2**：签署人接受「治理能力的第一版只覆盖会话读/放行面」，不覆盖其他治理写入口（那 134 + 96 处 `requireAdmin` 保持原样）。
- **P3**：生产上**至少能授出 1 个 governance 绑定**，否则功能静默退化（须在发布检查单里列为阻塞项）。
- **P4**：`createPublicExample` 的 HTTP 入口**是否开放**另行拍板（OQ-3）。本推荐**不依赖**该入口存在；入口不开，governance 角色先只用于会话读面。
- **P5**：能力判定**必须收敛到一个模块**（如 `backend/app/services/role_capability.py`），不得把第二套角色判定散落进 27 个文件（F11/R3）。

---

## 7. 需要人拍板的开放问题

> 决策人 = 仓库负责人。以下每条给「问题 / 选项 / 影响 / 不决策的后果」，**不预设答案**。

### OQ-1　admin 本身要不要进「授权记录」体系？

- **问题**：今天 admin 可以读任何会话（F22），只留一条 `SESSION_ACCESS` 审计；无主会话审计失败才 fail-closed（F23）。分离出 governance 之后，**admin 这条路要不要也变成「需逐次授权」**？
- **选项**：
  - **A（推荐）** admin 保持现状（排障能力不受影响），治理记录只覆盖 governance 角色。
  - **B** admin 也逐次授权（等价于方案三的操作范围约束，admin 排障需先拿授权）。
  - **C** admin 保持现状，但增加一条「admin 批量跨用户读取」的批量操作入口 + 强制理由，作为事后审计的替代。
- **影响**：选 A ⇒ 方案一即可闭环，改动最小；选 B ⇒ 强行走方案三/四，变更规模翻倍且**排障可能被审批卡住**；选 C ⇒ 多一条批量入口与审计字段，属额外工作量。
- **若不决策的后果**：实施方会默认按 A 做（最小改动），但**事后无法追责 admin 的跨用户读取**（只有「读过了」没有「为什么」）；这个缺口会以「审计只有一条流水」的形式长期留在系统里。

### OQ-2　governance 角色是否继承 `requireAdmin`（即能否写治理数据）？

- **问题**：仓库现有两个 admin 门禁 `requireAdmin` / `getAdminOnlyActor`（F13）。新增 governance 后，它**只读会话**、还是**也能写治理数据**（词条/指标/本体/数据表授权等 134 + 96 处，F14）？
- **选项**：
  - **A（推荐）** governance **不继承** `requireAdmin` ⇒ 治理写面完全不变（T05 只动会话读面）。
  - **B** governance 继承 `requireAdmin` ⇒ 治理写面出现「两种管理员」，需逐处审计 134 + 96 处守卫语义。
  - **C** governance 继承一部分（如数据表授权 `data_permission.py:14`）⇒ 需要逐条列举「治理写」的边界。
- **影响**：选 A ⇒ 变更面窄、可控；选 B/C ⇒ 触发 `Harness/rules/权限与安全规范.md` §「治理写入口」的整表复核，并可能与 N4（不顺带收口其他缺口）冲突。
- **若不决策的后果**：实施方会按「角色隔离 ⇒ 顺便也管写面」的自然倾向做，**隐性扩大改动面**，且与本决策书的非目标 N2/N4 冲突。

### OQ-3　`createPublicExample` 是否开放 HTTP 入口？开放的话授权口径是什么？

- **问题**：F28/F29 已确认公共示例**今天无生产入口**（只有服务层 + 测试，前端也没有流程）。T05 原始表述包含「公共示例仅公开脱敏副本」，但「授权创建公共示例」这个动作**在产品上不存在**。
- **选项**：
  - **A（推荐）** 本次**不开**入口；governance 角色先只用于会话读/放行面，公共示例待有真实使用场景再单独立项。
  - **B** 开入口，授权口径 = governance 角色（或 admin）+ 强制填「脱敏理由」+ 强制写审计（`createdBy` 字段已存在，`public_example_service.py:44`）。
  - **C** 开入口但走**审批**（方案四）。
- **影响**：选 A ⇒ 交付面最小、0 迁移可闭环；选 B ⇒ 需新增路由 + 审计动作 + 前端流程（`0214` 很可能要一并落），且**脱敏规则需复核**（现实现只去 URL 与源 sessionId，`public_example_service.py:33-37` `_redactContent`，正文里的业务标识/人员姓名/金额是否需要更强脱敏 **未核实**）；选 C ⇒ 引入审批时延。
- **若不决策的后果**：实施方要么「顺手开一个入口」（绕过治理评审），要么留下一个「治理能力已备好但无处可用」的悬空角色。

### OQ-4　governance 能力是「角色」还是「角色 + 授权记录」两层都要？

- **问题**：方案一只做角色层（回答「谁具备能力」）；授权记录层（回答「这一次放行是谁批的、覆盖哪条会话、何时失效」）需要一张新表（`governance_access_grant`）⇒ 迁移 `0214`。
- **选项**：
  - **A（推荐）** 第一版只做角色层；授权记录列为第二期（与方案三/四共用同一张表，届时一并落 `0214`）。
  - **B** 第一版就做两层（角色 + 逐条授权记录 + 有效期）。
- **影响**：选 A ⇒ 零迁移、可快速上线；选 B ⇒ 第一版即需 `0214`、需定义授权有效期与撤销语义、需处理「授权过期后正在进行的读」的行为（**当前守卫无此概念**）。
- **若不决策的后果**：实施方容易一次性做完两层（范围膨胀），或只做角色层却对外宣称「治理授权已落地」（宣称大于交付 ⇒ G2 名存实亡）。

### OQ-5　未使用的 governance 角色被删除时，正在生效的放行怎么办？

- **问题**：F4 确认角色删除守卫只保护 `admin` ⇒ 非 admin 角色（含 `governance`）可被任意 admin 删除，删除会级联清理 `user_roles` 与授权（`backend/app/api/v1/roles.py:104` docstring「级联清理授权与用户绑定」）。
- **选项**：
  - **A（推荐）** 把 `governance` 加入「内置角色」保护名单（与 `admin` 同款守卫：`is_builtin` 判定 `backend/app/api/v1/roles.py:46` 需扩判定）⇒ 删除返回 409。
  - **B** 允许删除，但删除前必须确认无人持有；删除即等于**全体回收**该能力（一次误删 = 全系统失去治理面）。
  - **C** 不特殊处理（沿现状）。
- **影响**：选 A ⇒ 需改 1 处守卫 + 1 处 `is_builtin` 判定 + 前端 `isBuiltin` 展示；选 B ⇒ 需二次确认流程；选 C ⇒ 误删风险原样保留。
- **若不决策的后果**：一次误删 `governance` ⇒ 所有治理能力**静默消失**且守卫不报错（角色判定是「不在 roles 里就不放行」，不会 500，只会 403）⇒ 故障表现为「排障权限凭空没了」，排查成本高。

### OQ-6　stub 鉴权默认角色怎么处理？

- **问题**：`DEFAULT_STUB_ROLES = ("user", "admin")`（`backend/app/dependencies.py:68`）⇒ dev/test 默认即 admin。生产靠 `AUTH_STUB_ENABLED=0` + 反代剥头兜底。
- **选项**：
  - **A（推荐）** 沿现状（governance 不进 stub 默认角色），但**新增用例**明确断言「stub 默认身份拿不到 governance」。
  - **B** stub 默认角色加上 governance（便于本地开发体验）⇒ 需确认生产 stub 已关闭，否则**默认即治理授权**。
- **影响**：选 A ⇒ 本地开发要手工造 governance 账号（略繁琐但安全）；选 B ⇒ 本地顺手，但任何生产 stub 漏关的部署会**默认获得治理能力**（与 F13 docstring 记录的同类踩坑一致）。
- **若不决策的后果**：实施方为「好测」而把 governance 加进 stub 默认 ⇒ 生产若漏关 stub，等于全量用户都是治理授权人（严重）。

### OQ-7　治理能力是否需要「有效期 / 到期自动回收」？

- **问题**：若走授权记录路线（OQ-4 选 B / 方案三 / 方案四），必须有有效期语义，否则一次授权永久有效 = 等于没分离。当前守卫（`session_guard.py`）**没有有效期概念**。
- **选项**：
  - **A（推荐）** 若第一版只做角色层（OQ-4 选 A），则**不需要**有效期；等授权记录落地时再定。
  - **B** 第一版即引入有效期（需定义时钟源、过期后正在进行的请求行为、续期入口）。
- **影响**：选 A ⇒ 无额外成本；选 B ⇒ 需额外 ~1 个迁移列 + 缓存/时钟处理 + 续期接口。
- **若不决策的后果**：授权记录上线时没有有效期字段 ⇒ 事后补列需要数据回填与灰度 ⇒ 成本远高于首次设计时带上。

### OQ-8　本决策的落地形态：另开一个包，还是并入现有批次？

- **问题**：当前工作区在 `docs/v12-batch1-handover` 分支，P0-08/P0-09 已合入 main（`bf480f0e` 等）。T05 的落地是**另开变更包**（`Harness/changes/<日期>-<短名>/`）还是并入下一个 V1.2 批次？
- **选项**：
  - **A（推荐）** 另开包（例如 `Harness/changes/<日期>-t05-governance-role/`），任务书按 §8 的验收清单草稿新写。
  - **B** 并入下个批次的既有任务书（在 P0-08 或 P0-09 包内追加 T0x）。
- **影响**：选 A ⇒ 边界清晰、可独立回退、独立归档；选 B ⇒ 与已完成包的历史基线混在一起，且 P0-08/P0-09 的「未解除阻塞 1」需要回溯修订（该两份 summary 已是已归档事实）。
- **若不决策的后果**：实施方倾向 B（省事）⇒ 归档口径混乱，`Harness/changes/` 的 SSOT 纪律（`Harness/rules/变更记录强制规范.md`）被绕过。

---

## 8. 若决策为「另开一个包」——验收清单草稿（可直接抄进新任务书）

> 参照 `docs/1211/1214/QA_Batch1_9_Harness_V1.2/` 其它任务书的写法与粒度（§3 可勾选增量任务 + §4 最小验收矩阵 + §5 验证命令 + §6 回退归档）。
> **包名建议**：`Harness/changes/<YYYY-MM-DD>-t05-governance-role/`
> **任务书建议路径**：`docs/1211/1214/QA_Batch1_9_Harness_V1.2/10_T05_治理授权与普通管理员分开_Harness_V1.2.md`

### 8.1 可勾选增量任务（草稿）

```
### T05.T01　固化现状基线（R1）【核对】

逐条记录当前 admin 在会话面的放行口径、审计写入点、菜单/数据表授权的 admin 旁路点，
以及"治理授权"相关缺口清单。

- [ ] 完成判据　输出现状能力矩阵（操作 × 主体 × 判定点 × 审计点 × 文件:行号），
      与本决策书 §2 一致；差异逐条标注。

### T05.T02　落地 governance 角色（R2）【开发】

按决策选定形态落地角色与绑定（零迁移版：seed 脚本 + 既有 user_roles；
带授权记录版：迁移 0214）。

- [ ] 完成判据　角色行幂等可重建；至少一个测试主体持有该角色；
      admin 既有行为零变化（既有套件全绿）。

### T05.T03　收口能力判定（R2）【开发】

治理能力判定收敛到单一模块；会话守卫按决策口径区分 admin 与 governance。

- [ ] 完成判据　判定逻辑不在路由层散落；admin 与 governance 的放行差异
      在守卫单点可读；拒绝路径零副作用（不加载正文、不调模型、不生成文件）。

### T05.T04　公共示例入口口径（R2）【按决策】

按 OQ-3 决策结果落地或明确不落地；若落地，授权判定与审计同步。

- [ ] 完成判据　若落地：创建路径有授权判定与审计，脱敏规则经复核；
      若不落地：无任何生产入口（服务层调用点仅测试），并在归档中写明。

### T05.T05　前端按角色收敛（R3）【接入导航】

治理相关写/读入口按角色隐藏或展示，与后端口径一致。

- [ ] 完成判据　隐藏仅为体验层；直链仍由服务端拒绝；刷新后身份恢复不丢失收敛。

### T05.T06　验证主体维度（R3）【补证】

对 admin / governance / 普通用户三主体 × 读 / 复制 / 写 / 导出四动作做矩阵验证。

- [ ] 完成判据　矩阵每格都有节点、输入与输出；无权请求副作用均为 0；
      本人正常读写仍成功。

### T05.T07　回退演练（R4）【交付】

在隔离库演练回退（零迁移版：revert；带表版：downgrade 0213）。

- [ ] 完成判据　回退后 admin 行为与决策前逐字节一致；无残留角色/授权行影响判定。
```

### 8.2 最小验收矩阵（草稿，编号可沿用 P0-08 风格）

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| T05.C01 | admin 读他人会话 | 维持现状（放行 + `SESSION_ACCESS` 审计） | 待复验 |
| T05.C02 | admin 读历史无主会话 | 放行 + 审计；审计写失败 ⇒ 503 | 待复验 |
| T05.C03 | governance 读他人会话 | 按决策口径放行，并留痕（动作 + 授权依据） | 待验证 |
| T05.C04 | governance 读历史无主会话 | 按决策口径放行/拒绝，且可解释 | 待验证 |
| T05.C05 | 普通用户读他人/无主会话 | 403，不回显归属者、标题、费用、附件地址 | 待复验 |
| T05.C06 | governance 复制他人/无主会话 | 与 admin 同口径（复制比读严） | 待验证 |
| T05.C07 | 公共示例副本读/写/删 | 读放行、写删 403（管理员与 governance 同） | 待复验 |
| T05.C08 | 公共示例创建入口 | 按 OQ-3 决策：有入口则校验授权+审计，无入口则 404 | 待验证 |
| T05.X01 | 无权请求（读/复制/写/导出四动作） | 模型调用 0、SQL 业务查询 0、文件生成 0、业务写入 0 | 待验证 |
| T05.X02 | 撤掉 governance 绑定后重试同一请求 | 立即 403（绑定撤销即时生效，不依赖缓存过期） | 待验证 |
| T05.X03 | 删除 governance 角色（若 OQ-5 选 A） | 409 拒绝删除 | 待验证 |
| T05.X04 | stub 默认身份请求治理面 | 拒绝（不因 stub 默认 admin 而放行治理能力） | 待验证 |

### 8.3 建议验证命令（草稿）

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(
    app/tests/integration/test_session_guard_api.py
    app/tests/integration/test_p0_09_t03_public_example.py
    app/tests/integration/test_p0_08_acceptance.py
    app/tests/integration/test_governance_write_route_auth.py
  )
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

> ⚠️ 执行纪律（`Harness/rules/测试规范.md`）：后端测试必须用**真实 PostgreSQL**（专用可销毁库，禁用 sqlite），
> 走完整 API 链路；本地/执行体**禁止**跑全量 unit 套件（会挂死），只跑定向 + 相关回归；
> 禁止后台轮询等待循环。

### 8.4 专项交付物（草稿）

- `Harness/changes/<日期>-t05-governance-role/roles-matrix.csv` — 主体 × 操作 × 判定点 × 审计点矩阵。
- `Harness/changes/<日期>-t05-governance-role/route-inventory.csv` — 受影响路由清单（沿用 P0-08 `routes.csv` 的列格式）。
- `Harness/changes/<日期>-t05-governance-role/evidence/` — 命令、退出码、通过/失败/跳过、环境别名（**只存去敏样本、计数与相对路径，不写凭据或生产正文**）。

---

## 9. 回退与归档

### 9.1 本决策书本身的归档

- 位置：`Harness/changes/2026-12-15-t05-governance-role-decision/decision-brief.md`（本文件）。
- 性质：**决策材料**，不是变更记录（无代码、无迁移、无测试）。若签署人拍板「另开一个包」，本文件应作为该包的**上游输入**被引用（`Harness/rules/变更记录强制规范.md` §一 要求 summary.md 至少 1 条跨文件链接 —— 链接指向本文件即满足）。
- 若签署人拍板「不拆包、维持现状」，请在本文件追加一节「**决策结果**」，写明：选了哪个方案 / 否决理由 / OQ-1..OQ-8 各自的裁定 / 生效日期，避免本文件变成无结论的悬空文档。

### 9.2 落地后的变更记录目录与必备文件

若落地为独立包，目录：`Harness/changes/<YYYY-MM-DD>-t05-governance-role/`
（命名沿用同批格式：`2026-12-15-p0-08-batch1` / `2026-12-15-ont-01` / `2026-12-15-p1-03-batch1`）

| 文件 | 必须记录（内容要求参照同批 P0-08/P0-09/P1-03 的同名文件） |
|---|---|
| `baseline.md` | SHA、工作区、既有实现位置与复用依据、治理能力现状矩阵、失败复现 |
| `design.md` | 唯一改动归属、接口、兼容性、**迁移或无需迁移的明确说明**（含 head 与迁移号）、能力判定收敛落点 |
| `tasks.md` | 逐项 T 编号、已复用 / 仅补测 / 新增开发 / 阻塞或后置、证据链接 |
| `verification.md` | 每个验收编号（§8.2）对应的节点、输入与输出、运行结果、未测原因与复跑命令 |
| `rollback.md` | 回退触发条件、恢复前后核对、耗时、遗留风险、回退命令（`git revert` / `alembic downgrade 0213`） |
| `summary.md` | 按 `Harness/changes/_template/summary.md` 的 **9 段**填齐（需求 / 设计评审 / 数据模型变更 / 接口契约变更 / 实现要点 / 测试 / 安全审查 / 部署验证 / 关联），**不允许 `TBD / TODO / 待补` 占位** |

补充：
- `summary.md` 的 frontmatter 必填「日期 / 作者 / Phase / 状态（draft→in-review→done）/ 关联变更 / 迁移版本 / MEMORY」。
- `Harness/rules/变更记录强制规范.md` §一 的 5 项合并前必填项（summary 9 段 / 跨文件链接 / MEMORY 索引 1 行 / 相关 wiki 更新 / 真实数据验证脚本）**全部适用**；其中「相关 wiki」建议更新 `Harness/wiki/data-permission.md`（三主体一节）与 `Harness/rules/权限与安全规范.md`（治理写入口一节）—— **是否更新由签署人按本决策范围裁定**。
- 若使用迁移 `0214`：落地后须在 `Harness/changes/<…>/summary.md` 的「数据模型变更」段写明 **head 由 `0213` 推进到 `0214`**，并把 `0214` 记入 `alembic/versions/`；**不得并行抢占 0214**（任务书硬约束）。

---

## 10. 附：本文引用的文件清单

**任务书与变更记录**
`docs/1211/1214/QA_Batch1_9_Harness_V1.2/02_P0-08_历史会话隔离_Harness_V1.2.md`、
`Harness/changes/2026-12-15-p0-08-batch1/{design,summary,baseline,verification,routes.csv,tasks,rollback}.md`、
`Harness/changes/2026-12-15-p0-09-batch1/{G1-checklist,design,summary}.md`、
`Harness/changes/2026-12-15-p0-07-batch1/{design,summary}.md`、
`Harness/changes/2026-12-13-p009-t03-public-copy/summary.md`

**后端代码**
`backend/app/models/rbac.py`、`backend/app/models/menu_config.py`、`backend/app/models/system_config.py`、
`backend/app/domain/models.py`、`backend/app/domain/enums.py`、`backend/app/domain/role_codes.py`、
`backend/app/domain/workflow_models.py`、`backend/app/schemas/rbac.py`、`backend/app/schemas/menu_config.py`、
`backend/app/dependencies.py`、`backend/app/api/v1/session.py`、`backend/app/api/v1/session_guard.py`、
`backend/app/api/v1/roles.py`、`backend/app/api/v1/rbac_grant.py`、`backend/app/api/v1/users.py`、
`backend/app/api/v1/data_permission.py`、`backend/app/api/v1/workflow.py`、`backend/app/api/v1/chat.py`、
`backend/app/api/v1/documents.py`、`backend/app/api/v1/wiki.py`、`backend/app/api/v1/evidences.py`、
`backend/app/services/session_ownership_service.py`、`backend/app/services/public_example_service.py`、
`backend/app/services/permission_service.py`、`backend/app/services/menu_visibility.py`、
`backend/app/services/data_permission_contract.py`、`backend/app/services/datasource_service.py`、
`backend/app/services/document_clearance.py`、`backend/app/services/acl_service.py`、
`backend/app/services/audit_service.py`、`backend/app/services/system_config_service.py`、
`backend/app/services/messages_zh.py`、`backend/app/config.py`、`backend/app/main.py`、
`backend/scripts/seed_rbac.py`、`backend/scripts/seed_menu_config.py`、`backend/scripts/seed_system_config.py`、
`backend/alembic/versions/0205_session_ownership.py`、`backend/alembic/versions/0208_session_ownership_fork_source.py`、
`backend/alembic/versions/0213_business_object_header_class_nullable.py`、
`backend/app/tests/integration/test_session_guard_api.py`、
`backend/app/tests/integration/test_p0_09_t03_public_example.py`、
`backend/app/tests/integration/test_p0_08_acceptance.py`、
`backend/app/tests/integration/test_governance_write_route_auth.py`、
`backend/app/tests/integration/test_documents_clearance.py`

**前端**
`frontend/src/pages/AdminRolesPage.tsx`、`frontend/src/api/roles.ts`、`frontend/src/types/rbac.ts`、
`frontend/src/components/chat/TermDictionaryManager.tsx`、`frontend/src/components/ontology/ClassTab.tsx`、
`frontend/src/components/ontology/MetricTab.tsx`

**规则与 wiki**
`Harness/rules/权限与安全规范.md`、`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`、
`Harness/wiki/data-permission.md`、`Harness/changes/_template/summary.md`

---

## 9. 决策结果（2026-12-16 拍板）

> 决策人 = 仓库负责人。以下是**已生效的裁定**，实施方按此执行；未列出的开放问题仍为开放。

### D-1　OQ-1 裁定：**admin 也要进授权记录体系**

- admin 的跨用户读取**保留现状能力**（排障不受阻），但**必须留下「谁授权、为什么」的记录**，
  而不是只有一条「读过了」的流水。
- ⇒ 对实施方的要求：治理写面（含 admin 的治理动作）都要能追到**授权来源**；
  排障类读取保留 admin 直通，但需可事后追责。
- 落在 T05 实施清单里：授权记录需要覆盖 admin 侧（**不阻断** admin 排障读取）。

### D-2　OQ-2 裁定：**governance 不继承 `requireAdmin`**

- governance **只管本体 / 对象治理面**，**不继承** `requireAdmin` 的其余 admin 专属能力
  （用户 / 菜单 / 系统配置 / 审计等仍属 admin）。
- ⇒ 变更面收窄：T05 不需要逐处复核 134 + 96 处治理写守卫的语义。
- **与 ONT-02 的衔接**：ONT-02 的工作台写入口径（字段写入 / 指标挂载）当前是 **admin**。
  本裁定**不改变**该实现（governance 角色尚未落地），但**登记为 TODO**：
  等 T05 真正落地 governance 后，ONT-02 的治理写面应改为「admin 或 governance」，
  改动面 = `backend/app/api/v1/object_workbench.py` 的两个写端点 + `backend/app/api/v1/business_object.py` 的写端点
  + `backend/app/services/object_workbench_service.py` 的权限判定（**集中在 3 个文件**，不散落）。

### D-3　ONT-02「共享类禁写」：**先保持现状**

- 口径不变：**类出现在 ≥2 个对象的作用域内 ⇒ 该类字段在工作台只读**，须回 `/ontology` 原入口维护。
- 理由：本体表没有草稿层，改一个被多处引用的类 = 替别人改了生效版且对方无感知。
  （这条比「头表类唯一」是**另一个维度**的风险，见 ONT-02 `decisions.md`。）
- **后续优化条件（登记）**：当出现下列任一情况时重新评估 ——
  ① 用户反馈「订单头行场景字段改不了」成为高频阻塞；
  ② 本体侧引入草稿层 / 生效版分层（那时共享字段可在工作台安全编辑）；
  ③ 出现「共享类只读」导致的工单量超过可接受阈值。
- 复核触发时按 `Harness/changes/2026-12-15-ont-02-batch2/decisions.md` 的口径清单执行。
