# NAV-04 · 证据与结论（菜单编辑与授权树）

> 状态：**DONE_WITH_CONCERNS**（代码、定向测试、覆盖率与构建通过；Playwright E2E 因工作区专用联调服务未就绪标记「待验」，不影响逻辑验收）
> 日期：2026-12-28 ｜ 分支：`nav/nav-04` ｜ 实际 worktree：`.worktrees/nav-02/.worktrees/nav-04`（任务书写 `.worktrees/nav-04`，实际嵌套在 nav-02 worktree 下，全部命令在该目录执行）
> 开发基线（上游）：`dea93babc2fbfa51b5bd5c8f80d257cc07c4cb95`（`nav/nav-02` HEAD；包含 NAV-01 冻结提交 `0cbb37e6` 与 main 基线 `b63c7a93`）
> 候选代码提交：`bf7482f18fd3de17639868ba5cd4f2040a99a885`（后端 `feat(nav-04): 菜单编辑统一校验、删除守卫与授权树后端契约`）+ `f6a9d9f2862e102657f7d9abaed62ea6ff3f5540`（前端 `feat(nav-04): 管理端按中心预览、拖动确认与三层授权树`）；归档提交见本分支 HEAD
> 任务书核对基准：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（已过时；本包按总控「上游尚未合入时可在其明确提交上开发并标明依赖」基于 nav-02 HEAD 开发）。未 rebase/merge、未 checkout main、未 push、未开 PR、未动生产；**未改 alembic 迁移**（head 维持 `0233`）；未改 NAV-01/02 产物（`docs/nav/contract.md`、`menu-map.json`、fixtures、`backend/app/nav/nav_config_v1.json` 均未触碰）。

---

## 1. 复用项与缺口（按模块）

| 模块 / 文件 | 复用（已有能力） | 本包补齐的缺口 | 测试 |
|---|---|---|---|
| `backend/app/services/menu_config_service.py`（`MenuAdminService`） | 既有 CRUD、`OutboxService` 审计入队、`MenuConfigService.leaf_codes/list_sections/list_menu_tree`（NAV-02 修复） | 新增统一写路径校验（新建/编辑/移动均取提交后完整节点状态）；`SELECT pg_advisory_xact_lock` + 行锁串行化并在事务内重读重验；删除守卫（子项 / 授权引用 / 收藏引用，防 FK 级联误删）；`/admin`、`/tree` 增加 `kind` / `legacyRoot` / `hasGrants` / `favoriteCount` | 既有 9 + 新增 13（`test_menu_tree_api.py`）；既有 5 + 新增 6（unit）；既有 42 + 新增 5（`test_rbac_api.py`） |
| `backend/app/services/menu_admin_validation.py`（新增，纯函数） | 复用 `menu_structure.MenuRowData` 行投影（读路径分析模块不改） | 写路径统一校验：允许「中心→页」「中心→组→页」（根计 1 深度 ≤3），检查环、孤儿、叶子挂子项、非法 path、code 前缀/类型、目录深度、顶层中心上限 7（旧根存档不占额度） | 6 条单测（放在既有 `test_menu_config_delete_guard.py`） |
| `backend/app/schemas/menu_config.py` | `CamelModel`；既有 DTO 字段不变 | `MenuConfigUpdate.code` 显式占位以拦截 code 篡改（422）；`MenuRowRead` / `MenuConfigTreeNode` 增加可选字段 `kind/legacy_root/has_grants/favorite_count` | 既有接口兼容回归 |
| `backend/app/services/permission_service.py` | `replaceSubjectGrants` set-replace、`computeEffective`、只认叶码校验（`rbac_grant.py` 使用 `leaf_codes(only_visible=False)`）、Outbox 审计 | 写审计 `before` 不再是 `None`（记录旧授权）；同一事务内 `bumpPolicyVersion`（提交才 pg_notify ⇒ 跨进程缓存/数据权限缓存按版本失效，回滚不推进） | `test_permission_write_bumps_policy_version_and_audits` 等 |
| `backend/app/services/menu_visibility.py` / `nav_metadata.py` / `menu_structure.py` / `nav_service.py` | 有效叶码 `E(user)`、全祖先可见性、flag 过滤、新导航构树全部复用未改 | 管理端 `kind` 与导航契约 `center/group/page` 对齐；隐藏规则由前端授权树额外按「祖先 hidden ⇒ 后代不可见」过滤 | NAV-02 既有隐藏/导航用例回归（63 passed） |
| `frontend/src/components/rbac/menuTreeUtils.ts` | `buildMenuTree` / `findMenuNode` / `isDescendant` 保留原语义 | 新增 `resolveMenuNodeKind`、`isLegacyRootNode`、`countTopLevelCenters`、`canCreateTopLevelCenter`、`previewMenuMove`（目标层级/影响/拒绝原因）、`applyMenuMove`（不可变重建）、`filterMenuTreeByRoot`、`collectMenuSubtreeCodes`、`isValidMenuPath` | `menuTree.test.ts` 28 用例（原 13 + 新 15） |
| `frontend/src/components/rbac/MenuTree.tsx` | antd Tree 折叠/拖拽壳、错误提示 | 拖动前 `previewMenuMove` 校验并 `Modal.confirm` 展示目标层级/移动后层级/影响范围/最大层级；确认后乐观更新，失败立即恢复原 props 树且不触发刷新；全部展开；`titleRender` 显示中文节点类型标签、旧根（存档）、隐藏 | `AdminMenusPage.test.tsx` 2 条组件 DOM 拖拽用例 |
| `frontend/src/components/rbac/MenuGrantModal.tsx` | 授权弹窗、`buildMenuTree`/`pickLeafCodes`/`buildMenuLabelMap`、set-replace 保存 | 递归三层构树；隐藏规则（自身/祖先不可见 ⇒ 不在可勾选树）；保留未编辑隐藏授权（`splitGrantSelection`/`mergeGrantCodes`）；别名 `code#perspective` 归一与去重（`normalizeGrantCodes`）；`computeParentCheckStates` 递归全选/半选 + 汇总；`expandedKeys` 全展开 | `menuGrantModal.test.ts` 14 用例；`AdminMenusPage.test.tsx` 2 条模态 DOM 用例 |
| `frontend/src/pages/AdminMenusPage.tsx` | 既有列表/树 Tab、编辑表单 labelKey 预填、新建/编辑/删除 | 顶部说明与各列 tooltip/输入提示（界面规范）；按中心预览（Radio + 列表/树同步过滤 + 节点汇总）；节点类型列（中心/分组/页面 + 旧根存档）；删除按钮按子项/授权/收藏禁用 + 原因 tooltip；新建第八中心前端禁用；表单节点类型改为 center/group/page、父级选项按层级约束、path 格式校验、group 必须选中心 | `AdminMenusPage.test.tsx` 10 用例（原 2 + 新 8） |
| `frontend/src/api/menuConfig.ts` | 复用全部既有导出函数（**未新增 API 导出**） | — | 既有 API 测试不受影响 |
| `frontend/src/types/menuConfig.ts` | 既有类型 | `MenuNodeKind` + `MenuRow`/`MenuConfigTreeNode` 可选元信息字段（`kind/legacyRoot/hasGrants/favoriteCount`） | `tsc -b` 通过 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 既有 i18n；仅在文件**末尾**追加 `// --- NAV-04 ---` 块 | 新增 58 个键（两语言键集完全一致，见 §6） | `npm run build` 通过 |

---

## 2. 改动文件

后端：
- `backend/app/services/menu_admin_validation.py`（新增，276 行）
- `backend/app/services/menu_config_service.py`
- `backend/app/schemas/menu_config.py`
- `backend/app/services/permission_service.py`（为「授权变更审计与缓存更新」补齐 before 审计 + `bumpPolicyVersion`；不在任务书文件 owner 清单内，已在 §7 说明）
- `backend/app/tests/unit/test_menu_config_delete_guard.py`（追加 6 条校验单测）
- `backend/app/tests/integration/test_menu_tree_api.py`（追加 13 条集成用例）
- `backend/app/tests/integration/test_rbac_api.py`（追加 5 条授权集成用例）

前端：
- `frontend/src/components/rbac/menuTreeUtils.ts`
- `frontend/src/components/rbac/MenuTree.tsx`
- `frontend/src/components/rbac/MenuGrantModal.tsx`
- `frontend/src/pages/AdminMenusPage.tsx`
- `frontend/src/types/menuConfig.ts`（可选字段；非任务书 owner 清单，改动最小化）
- `frontend/src/i18n/zh-CN.ts`、`frontend/src/i18n/en-US.ts`（仅文件末尾追加）
- `frontend/src/tests/menuTree.test.ts`、`frontend/src/tests/menuGrantModal.test.ts`、`frontend/src/tests/AdminMenusPage.test.tsx`

未触碰：共享导航/外壳/主题/`App.tsx`、`frontend/src/api/menuConfig.ts`、alembic 迁移、NAV-01/02 契约与 fixtures、`nav_config_v1.json`、`menu-map.json`。
未新增 integration 测试文件（全部落在既有 3 个后端测试文件/既有前端 3 个测试文件；测试文件行数超过 800 的情况见 §7，供 B5 知悉）。

---

## 3. 命令 / 退出码 / 用例数

环境：独立测试库 `qa_metadata_test_nav04`（5434，**未碰 5433 `qa_metadata`**），`TEST_NEO4J_URI='bolt://localhost:7688'`，全部经 `python3 ~/.qa-tools/qa_pytest_lock.py` 互斥锁执行。

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | 任务书后端验证命令：`pytest -q app/tests/unit/test_menu_config_delete_guard.py app/tests/integration/test_menu_tree_api.py app/tests/integration/test_rbac_api.py` | **0** | **80 passed**, 1 warning（pymilvus 既有），109.88s |
| 2 | 关联回归：`pytest -q app/tests/integration/test_menu_config_api.py app/tests/integration/test_menu_config_service.py app/tests/integration/test_home_favorites_api.py app/tests/integration/test_menu_config_icon_alignment.py app/tests/integration/test_menu_baseline_snapshot.py app/tests/integration/test_identity_create_user_password.py app/tests/unit/test_menu_config_service.py` | **0** | **63 passed**, 2 warnings（既有） |
| 3 | `ruff check`（本包新增/改动的 6 个后端文件，不含 `test_rbac_api.py`） | **0** | All checks passed；`test_rbac_api.py` 的 4 条（I001 + F841×3）为基线既有，未新增 |
| 4 | `git diff --check` | **0** | 无空白错误 |
| 5 | 任务书前端验证命令：`npm test -- AdminMenusPage menuGrantModal menuTree` | **0** | **52 passed**（3 files：menuTree 28 / menuGrantModal 14 / AdminMenusPage 10） |
| 6 | `npm run build`（`tsc -b && vite build`） | **0** | 构建成功（仅既有 chunk size 提示） |
| 7 | `npm run test:coverage`（全量；先 `> log 2>&1` 后看退出码） | **0** | **364 files / 3738 passed**，exit 0；日志无 `Errors` 行；覆盖率 All files：Stmts 89.55% / Branch 83.05% / Funcs 83.24% / Lines 89.55%（functions ≥ 80%）；`MenuTree.tsx` Lines 89.17、`menuTreeUtils.ts` Lines 97.94；既有 flaky `ProcurementPendingDeliveryPage.test.tsx` 本次全量通过 |
| 8 | 任务书 E2E：`npm run test:e2e -- admin-menu-tree.spec.ts` | **未运行（待验）** | 见 §5 #1 |

后端用例增量（供 B5 重算 CI 基线）：**未新增 integration 测试文件**；既有文件内新增：
- `test_menu_config_delete_guard.py`：5 → **11**（+6：统一校验合法形状/四级与目录深度/第八中心与旧根不计额/环孤儿叶子子项非法 path 重复码/中心嵌套与根分组/kind 与 legacyRoot helper）
- `test_menu_tree_api.py`：9 → **22**（+13：中心→页与中心→组→页创建；四级与叶子挂子项拒绝且无写入；第八中心限制与旧根不计数；合法换组保持 id/code/visible/授权/收藏；环拒绝；分组嵌分组与中心移动拒绝；非法 path 与目录/页面互转拒绝；code 不可变；父级不存在 404 孤儿；删除守卫三类引用；管理树/行 kind 与旧根可查；并发移动+删除串行化与重验；并发新增中心不超 7）
- `test_rbac_api.py`：42 → **47**（+5：用户/角色/组织分别回读与去重；仅叶码拒绝目录码且无部分写入；隐藏叶码授权保留；策略版本推进与审计 before/after；非管理员三维度写入 403 且无副作用）
- 目标合计：56 → **80**（+24）。非测试新增模块 `menu_admin_validation.py` 不被 pytest 收集。

前端用例增量（供 B5 知悉）：定向 3 文件 19 → **52**（+33：menuTree 13→28、menuGrantModal 4→14、AdminMenusPage 2→10）。

---

## 4. 验收条件逐条结论

1. **合法换组后刷新仍保持，id/code/授权/收藏不变；环、超深、非法改 path、并发冲突均失败且无部分写入** — **通过**
   - 合法换组：`test_valid_move_persists_and_preserves_id_code_grants_favorites`（真实 PG + API）：`PUT /api/v1/menu-config/item.p {"parentCode":"group.g2"}` → 200；`/admin` 刷新后 `parentCode=group.g2`、`id` 不变、`visible=false` 保持；DB `permission_grant(USER:42,item.p)` 与 `user_menu_favorite(u1,item.p)` 各 1 条保持不变。
   - 环：`test_move_cycle_rejected_without_partial_write`（group.g1 → item.p 422，树与父级不变）；既有 `test_update_parent_self_cycle_rejected` 仍 422。
   - 超深/形状：`test_create_fourth_level_and_leaf_child_rejected_without_write`、`test_move_group_under_group_or_center_under_node_rejected`（均 422，库内无新增/父级不变）；纯函数单测覆盖 4 级与第 3 层目录。
   - 非法改 path：`test_invalid_path_updates_rejected_and_kind_flip_rejected`（`p-no-slash`、空白、`path=None` 清空页面、给目录加 path 全部 422；随后改合法 `/p2` 200）；`test_code_immutable_on_update`（PUT 带不同 `code` → 422，原行不变）；`test_missing_parent_orphan_rejected`（404，无孤儿行）。
   - 并发：`test_concurrent_move_and_delete_serialize_and_revalidate`（外部事务持 `FOR UPDATE` 行锁，两个请求排队；断言只允许一序成功：删除先成 ⇒ 移动 404 且无残余/无部分写入；或移动先成 ⇒ 删除 409；本次运行命中删除先成 204 + 移动 404，最终 `item.p.parent=group.g1`、`group.g2` 不存在、审计仅 `menu_deleted` 1 条）；`test_concurrent_center_creates_cannot_exceed_limit`（6 中心 + 两个并发 `POST center.c6/center.c7` ⇒ 状态集合 `[201,422]`，最终 `center.*` 恰 7 个）。
   - 第八中心：`test_create_eighth_top_level_center_rejected_legacy_roots_not_counted`（7 个 `center.*` + 旧根 `section.legacyA/ontologycon` 存在时，POST `center.eighth` 422；`section.legacyB` 仍 201；旧根不占额度）。

2. **非管理员写入被拒。勾选组仅提交叶码，隐藏项不会被静默授权或撤权** — **通过**
   - 非管理员：`test_permission_writes_403_for_non_admin`（用户/角色/组织三个 `PUT .../permissions` 均 403，策略版本不推进、无审计事件）；既有 `test_admin_crud_403_non_admin`（菜单 POST/PUT/DELETE 403）回归通过。
   - 仅叶码：`test_permission_only_accepts_leaf_codes_and_dedupes`（PUT 含一级类 `adminsys` → 422 且读回空；重复叶码 `[A,A,B,B]` → 读回 `[A,B]` 去重）；前端 `pickLeafCodes`/`splitGrantSelection` 过滤目录码与隐藏叶码；`normalizeGrantCodes` 将 `item.p1#alias` 别名归一回主 code 并去重。
   - 隐藏项保留：后端 `test_hidden_leaf_grant_accepted_and_not_silently_dropped`（隐藏 `menu_b` 后授权 `[menu_a,menu_b,menu_b]` 读回仍 `[menu_a,menu_b]`，不因隐藏被静默丢弃）；前端 `MenuGrantModal` 隐藏规则（自身/祖先隐藏 ⇒ 不在可勾选树）与 `splitGrantSelection` / `mergeGrantCodes`（初始值 `["item.p1","item.hidden"]` 保存结果仍为 `["item.p1","item.hidden"]`，未勾选隐藏项不会被静默授权，已存在隐藏授权不会被撤权）；组件 DOM 用例验证隐藏提示与保存。
   - 递归全选/半选：`computeParentCheckStates` 单测覆盖部分勾选（分组/中心均 indeterminate）、全选、未选；组件 DOM 断言 antd 父节点渲染 `ant-tree-checkbox-indeterminate` 且汇总文案「半选 2」。

3. **用户、角色、组织分别回读验证** — **通过**
   - `test_permission_readback_user_role_org_separately`：角色 `GET /roles/{id}/permissions` 读回 `[menu_a,menu_b]`；组织 `PUT [B,C,C]` → `GET /organizations/{id}/permissions` 读回 `[menu_b,menu_c]`；用户直接授权 `PUT [D,A,D]` → `GET /users/{id}/permissions` `directGrants=[menu_a,menu_d]`；绑定角色/组织后 `roleGrants=[menu_a,menu_b]`、`organizationGrants=[menu_b,menu_c]`、有效合集 `menuCodes=[menu_a,menu_b,menu_c,menu_d]`。
4. **变更审计与缓存更新** — **通过**
   - `test_permission_write_bumps_policy_version_and_audits`：角色/组织/用户三次授权写后 `permission_policy_version(global)` 单调递增（`before < role < org < user`）；`audit_outbox` 产生 3 条 `permission_grant_updated`（subject_type=ROLE/ORGANIZATION/USER，actor=`admin`），最近一条 `after.menu_codes=[menu_c]`、`before.menu_codes=[item.profile]`（用户创建默认直授）；`bumpPolicyVersion` 与业务同事务、提交才广播——回滚不推进。
5. **提交拖动前后树、授权差异和失败事务证据** — 见下方证据表。

### 4.1 拖动前后树证据（真实 PG API 链路测试断言）

来源：`test_valid_move_persists_and_preserves_id_code_grants_favorites`（换组合法）与 `test_move_cycle_rejected_without_partial_write`（失败）。

| 阶段 | 树结构（`/api/v1/menu-config/admin` ↔ `/tree`） | 引用/字段 |
|---|---|---|
| 换组前 | `center.c1` → [`group.g1` → [`item.p`], `group.g2`] | `item.p`: `id=X`（迁移前后相同）、`code=item.p`、`path=/p`、`visible=false`、`parentCode=group.g1`；`permission_grant(USER:42,item.p)=1`；`user_menu_favorite(u1,item.p)=1` |
| `PUT item.p {"parentCode":"group.g2"}` → **200** | `center.c1` → [`group.g1`（空）, `group.g2` → [`item.p`]] | `item.p`: `id=X`（同）、`code=item.p`、`visible=false`（同）、`parentCode=group.g2`；授权/收藏仍各 1 条且 `menu_code=item.p`（刷新后保持） |
| `PUT group.g1 {"parentCode":"item.p"}`（成环）→ **422** | 原树不变：`center.c1` → [`group.g1` → [`item.p`]] | `group.g1.parentCode=center.c1`，`item.p` 仍挂 `group.g1`，无审计事件（无部分写入） |
| `PUT item.p {"path":"p-no-slash"}` / `{"path":null}` / `PUT center.c1 {"path":"/center-as-page"}` → **422** | 原树不变 | `item.p.path=/p`、`center.c1.path=None`（随后合法 `path=/p2` 才 200） |

### 4.2 授权差异证据

| 维度 | 输入 | 回读 / 生效结果 |
|---|---|---|
| 角色 | `PUT /roles/{id}/permissions [menu_a, menu_b]` | `GET /roles/{id}/permissions` → `[menu_a, menu_b]` |
| 组织 | `PUT /organizations/{id}/permissions [menu_b, menu_c, menu_c]` | `GET /organizations/{id}/permissions` → `[menu_b, menu_c]`（别名/重复去重） |
| 用户直接 | `PUT /users/{id}/permissions [menu_d, menu_a, menu_d]` | `GET /users/{id}/permissions` → `directGrants=[menu_a, menu_d]`、`menuCodes=[menu_a, menu_d]`（无角色/组织时） |
| 用户合集 | 绑定上述角色 + 组织后 | `roleGrants=[menu_a,menu_b]`、`organizationGrants=[menu_b,menu_c]`、`menuCodes=[menu_a,menu_b,menu_c,menu_d]` |
| 目录码拒绝 | `PUT /roles/{id}/permissions [adminsys, menu_a]` | **422**；读回 `[]`（无部分写入） |
| 隐藏项 | 隐藏 `menu_b` 后 `PUT [menu_a, menu_b, menu_b]` | **204**；读回 `[menu_a, menu_b]`（隐藏叶码授权保留） |
| 前端授权树（隐藏保留） | 初始 `value=["item.p1","item.hidden"]`（`item.hidden` 位于 `visible=false` 的 `group.g2` 下） | 保存回调 `["item.p1","item.hidden"]`；`item.hidden` 不在可勾选树中（不会被静默授权/撤权） |
| 前端授权树（别名去重） | `["item.p1","","item.p1","item.p1#alias","item.p1#alias"]` | `normalizeGrantCodes` → `["item.p1"]` |
| 前端授权树（半选） | 勾选 `item.p1`（`group.g1` 下 2 个页面） | `computeParentCheckStates`：`group.g1` 与 `center.c1` 均 `indeterminate`（leafChecked=1/2）；DOM 出现 `ant-tree-checkbox-indeterminate`，汇总「父级全选 0 · 半选 2」 |

### 4.3 失败事务 / 并发证据

| 场景 | 请求 | 结果 | 落库/审计 |
|---|---|---|---|
| 并发：删除空分组 vs 移动页面到该分组 | 外部事务先 `SELECT ... FOR UPDATE` 锁全部 `menu_config`；T1 `DELETE group.g2`，T2 `PUT item.p {"parentCode":"group.g2"}` 排队 | 恰好一个成功（两序断言：`204+404` 或 `409+200`；本次运行 204+404） | 仅失败方无写入；审计仅 1 条（`menu_deleted` 或 `menu_updated`）；无孤儿/无级联误删 |
| 并发：第六个中心后双 POST | 6 个 `center.*` 已存在 + 两个并发 `POST center.c6/center.c7` | 状态集合 `[201,422]` | 最终 `center.*` 恰 7 个（advisory lock 在 SELECT 前取得 ⇒ 排队方读到新行并拒绝） |
| 删除守卫 | `DELETE group.g1`（含子项）/ `DELETE item.granted`（有授权）/ `DELETE item.fav`（有收藏） | 全部 **409**，错误文案分别含「子项」「授权」「收藏」 | 行/授权/收藏仍在；干净页 `item.clean` 204 删除 |
| 第八中心 | 7 个 `center.*` + 旧根存在时 `POST center.eighth` | **422**（文案含 `7`） | 未写入；旧根 `section.legacyB` 201 不占额度 |

---

## 5. 节点类型与隐藏规则对齐（NAV-07）

- **节点类型**：后端管理读接口 `/admin` 与 `/tree` 返回 `kind`（`center` / `group` / `page`）与 `legacyRoot`：
  - `page`：`path IS NOT NULL`（可授权叶子）；
  - `center`：`path IS NULL` 且 `parent_id IS NULL`（顶层目录；其中 code 前缀 `center.` 为产品轨道顶层中心，计入上限 7）；
  - `group`：`path IS NULL` 且 `parent_id IS NOT NULL`（中心下的分组）。
  - `legacyRoot=true`：`path IS NULL && parent_id IS NULL && !code.startsWith("center.")` 的迁移存档旧根 —— 可查询/可编辑字段，但**不能移动为子节点**（`PUT parentCode` 非空 → 422），且不计入 7 个顶层中心上限，不进入新导航产品轨（NAV-02 `OUTSIDE_CENTER` 语义未改）。
  - 写路径强校验（`validateMenuTree`）允许「中心→页面」「中心→分组→页面」（根计 1、深度 ≤3；目录不得在第 3 层；页面不得挂子项），并校验 code 前缀与类型一致（`center.` 必须顶层无 path；`group.` 必须有父且为目录；`item.` 必须有 path）。既有 2 层旧 `section.* → 叶子` 结构仍合法（兼容旧根与既有测试）。
- **隐藏规则**：完全沿用 NAV-01/02 冻结口径 —— `visible=false` 的节点及**任意深度后代**不可见；导航/旧接口/收藏的 `E(user)` 判定未改。前端 `MenuGrantModal` 新增同口径 `hiddenMenuCodes`（祖先 hidden ⇒ 后代排除出可勾选树；已有隐藏授权原样保留），管理列表/树保留原始 `visible` 字段供管理员编辑（避免把隐藏父级下的子项误显示为可授权）。
- **placement 不改 visible**：本包未写 `placement` / `nav_config_v1.json`；菜单移动/编辑只改显式提交字段，`visible` 不被重算（换组用例实测 `visible=false` 保持不变）。`nav_config_v1.json`、`menu-map.json`、`contract.md`、fixtures 只读消费、零改动。
- 未新增/修改 alembic 迁移（head 维持 `0233`）；未改导航 DTO。

---

## 6. 新增 i18n 键清单（`zh-CN.ts` / `en-US.ts` 末尾 `// --- NAV-04 ---`，两文件各 58 键，键集完全一致）

`nav04.menus.`：`guideTitle, guideDesc, createHint, refreshHint, editHint, deleteHint, codeHint, codePlaceholder, nodeTypeHint, pathHint, centerPreview, allCenters, previewSummary, columnKind, kinds.center, kinds.group, kinds.page, legacyRoot, hiddenTag, maxCentersReached, pathInvalid, groupParentRequired, parentGroup, parentPage, parentHint, deleteBlockedChildren, deleteBlockedGrants, deleteBlockedFavorites, colHint.code, colHint.label, colHint.kind, colHint.icon, colHint.parent, colHint.path, colHint.sortOrder, colHint.visible, colHint.hasChildren, colHint.actions, confirmMoveTitle, confirmMoveTargetLabel, confirmMoveAfterLabel, confirmMoveImpactLabel, confirmMoveImpactValue, confirmMoveMaxDepth, levelN, confirmMoveOk, moveReasons.notFound, moveReasons.sameLevel, moveReasons.cycle, moveReasons.legacyRootPinned, moveReasons.centerPinned, moveReasons.pageToPage, moveReasons.pageParent, moveReasons.tooDeep`

`nav04.grant.`：`treeHint, hiddenNotice, hiddenPreservedHint, selectionSummary`

---

## 7. 未通过项 / 阻塞 / 待验 / 说明

1. **Playwright E2E `frontend/e2e/admin-menu-tree.spec.ts`：待验（未运行）**
   - 原因：Playwright 浏览器已安装，但端口 5173/8000 被共享 docker 栈占用（`qa-frontend` / `qa-backend`，非本 worktree 分支服务，且可能是共享/生产数据面）；该 spec 不 mock `/api/v1`，会通过真实后端 `PUT /menu-config/{code}` 改写菜单 `sortOrder`/`parentCode`。为遵守「不动生产/共享数据、不伪造证据」，未对共享栈执行。
   - 责任人与复跑条件：责任人 **B（NAV-04）+ NAV-08**；复跑条件：停止/避开共享栈，在本 worktree 启动指向**独立测试库**（如 `qa_metadata_test_nav04`）且种子为旧两层基线的后端（8000）+ 本 worktree 前端（5173），再执行 `cd frontend && npm run test:e2e -- admin-menu-tree.spec.ts`，期待退出码 0。既有 spec 的旧两层断言（默认树视图/列表视图列头/`PUT item.agents` sortOrder/`parentCode`/叶子拖叶子 422）本包接口语义保持兼容。
2. **目标库迁移与生产切换**：仍受 NAV-01 结论②/NAV-07 阻塞（缺目标库授权快照）；本包未连接 5433 `qa_metadata`、未执行 seed/迁移/生产写入。
3. **后端测试文件行数**：按任务要求「优先放既有文件」，`test_menu_tree_api.py` 306 → 891 行、`test_rbac_api.py` 935 → 1170 行，超过 800 行风格建议（后者基线已超）；未新增 integration 文件。新增非测试模块 `menu_admin_validation.py`（276 行）不被 pytest 收集。
4. **ruff 基线**：`test_rbac_api.py` 仍有 4 条既有告警（I001 import 排序 + 3×F841 未使用变量，均来自基线代码），本包未顺手改动无关行；本包新增/改动其余 6 个后端文件 ruff 全绿。
5. **隐藏授权保留的作用域**：后端 `PUT .../permissions` 维持 set-replace 契约（显式提交的列表即最终授权；省略即撤销，前端负责把未编辑的隐藏授权合并进提交列表）；「保留本次未编辑的隐藏授权」由 `MenuGrantModal` 的 `splitGrantSelection`/`mergeGrantCodes` 实现并有纯函数 + DOM 测试。未改后端 set-replace 语义（否则无法通过 API 显式撤销隐藏授权）。
6. **文件 owner 偏离说明**：除任务书列出的 owner 文件外，为满足包内要求改了两处：① `backend/app/services/permission_service.py`（授权写审计 before/after + `bumpPolicyVersion` 缓存失效）；② `frontend/src/types/menuConfig.ts`（`MenuNodeKind` 与可选元信息字段）。未触碰共享导航/外壳/theme/`App.tsx`。
7. **前端全量覆盖率**：见 §3 #7（`vitest run --coverage` 退出码 0；摘要无 `Errors` 行；functions ≥ 80%）。既有 flaky `ProcurementPendingDeliveryPage.test.tsx` 本次全量未失败；若单独复跑需按仓库约定处理，本包未改该测试。

---

## 8. 交接

- **给 B5（CI 基线重算）**：未新增测试文件；既有文件用例数变化：`test_menu_config_delete_guard.py` 5→11、`test_menu_tree_api.py` 9→22、`test_rbac_api.py` 42→47（后端目标合计 56→80）；前端定向 3 文件 19→52。新增非收集模块 `backend/app/services/menu_admin_validation.py`。管理 API 响应新增字段（`kind/legacyRoot/hasGrants/favoriteCount`）与 `PUT` 请求新增可拦截字段 `code`（OpenAPI schema 变化，无新路由）。
- **给 NAV-07**：迁移后 DB 形状仍为 `center.* (path NULL, parent NULL)` → `group.* (path NULL, parent=center)` → `item.* (path 非空, parent=group)`；管理端可编辑/查询旧根（`legacyRoot=true`，不可移入产品轨、不占 7 中心额度）；删除守卫禁止级联删除被授权/收藏/含子项的节点；写路径使用 `pg_advisory_xact_lock(20260404)` + `FOR UPDATE` 串行化。旧根与 tombstone 行可继续保留。
- **给 NAV-08（联合验收）**：逻辑验收证据已在 §3/§4；E2E 按 §7 #1 条件复跑；Playwright 用例覆盖拖动确认内容（目标层级/影响范围）与失败恢复可通过新增纯函数/组件测试 + 真实环境 E2E 双重佐证。
- **给前端 A/C 线**：授权弹窗仍只消费 `listMenuRows()`（`/menu-config/admin`），未新增 API 导出；隐藏规则与节点类型口径在 `menuTreeUtils`/`MenuGrantModal` 中，可直接复用；`nav04.*` i18n 键已双语言落地。
