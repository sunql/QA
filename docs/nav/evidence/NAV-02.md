# NAV-02 · 证据与结论（递归用户导航与授权兼容）

> 状态：**DONE**（代码、定向测试、样本与旧投影接口就绪；目标库迁移仍受 NAV-07 结论②阻断，本包不执行迁移/发版）
> 日期：2026-12-28 ｜ 分支：`nav/nav-02` ｜ worktree：`.worktrees/nav-02`
> 开发基线（上游）：`0cbb37e65f5e3dfd7ea2d5302e9f3673465dd67a`（`nav/nav-01` 契约冻结提交；其父 = `origin/main` 本地基线 `b63c7a93ec13d42e19a763e635ea518b5863f409`）
> 候选代码提交：`b940e2e9464d283e9ee83afb90442341331e54ad`（`feat(nav-02): 递归用户导航、授权兼容与旧接口投影`）；归档提交见分支 HEAD（`docs(nav-02): ...`）
> 任务书核对基准：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（已过时）。`git diff --stat fe2fe77e..origin/main -- frontend backend` = 82 files changed, 9954 insertions(+), 2356 deletions(-)，与 NAV-01 记录一致。未 fetch/改远端、未 rebase/merge、未 push/开 PR、未动生产。

---

## 1. 复用项与缺口（按模块）

| 模块 / 文件 | 复用（已有能力） | 本包补齐的缺口 | 已有/新增测试 |
|---|---|---|---|
| `app/services/menu_config_service.py` | `MenuConfigService.leaf_codes` / `list_sections` / `list_menu_tree` / `list_admin_rows`；重复码守卫 | `leaf_codes` 改完整任意深度祖先链（修复 path NULL 置 parent=None 导致的三级截断）、环/缺父/重复码隔离；`list_sections` 保持两层扁平叶 DTO（不下沉/拍平嵌套组）；`list_menu_tree` 孤儿不提升为根 | 既有 + `test_menu_config_service.py`（+6）；unit `test_menu_config_service.py` |
| `app/services/menu_visibility.py` | `resolveVisibleMenuCodes`（首页/收藏/旧接口唯一判定落点）+ `PermissionService.computeEffective` direct∪role∪org | 新增 `resolveMenuAccess`（有效叶码 E(user)：grant ∩ 全祖先 visible ∩ 结构健康 ∩ 功能开关）与 `loadMenuStructure`；未知 flag fail-closed 告警；admin/stub 仍受 visible/开关约束；空集≠全部 | 既有收藏同口径回归 + 新增授权并集/撤权/开关用例 |
| `app/api/v1/menu_config.py` + `app/schemas/menu_config.py` | 旧 `GET /api/v1/menu-config`、管理 CRUD、`/admin`、`/tree`；`getCurrentUser`/`getAdminOnlyActor`；`CamelModel` | 新增 `GET /api/v1/menu-config/navigation`（`nav-v1`，`Cache-Control: no-store`，开关关闭 404 `NAV_CENTERS_DISABLED`，异常 500 `NAV_INTERNAL_ERROR`）；旧接口迁移前后双态（迁移前沿用旧 `list_sections`；迁移后 `legacyParents` 投影 + 同一 E(user) 实时重建） | 既有 4 条 + 新增 API/异常/投影/样本比对用例 |
| `app/config.py` | 现有 `ENABLE_*` 开关模式、请求期 `getSettings()` | 新增 `enableNavCenters`（alias `ENABLE_NAV_CENTERS`，默认 `false`） | 开关关闭 404 / 开启 200 用例 |
| `app/services/permission_service.py` | `computeEffective` 合集语义（不新增/不改授权规则） | 复用，无改动 | 既有 + 并集回归 |
| `app/services/home_favorites_service.py`、`api/v1/home.py` | 收藏读写复用 `resolveVisibleMenuCodes`；首页缓存精确失效 | 无需改判定代码；随 `resolveVisibleMenuCodes` 自动获得开关过滤与结构异常防御 | 既有 + 新增开关/撤权/同口径用例 |
| `app/tests/_nav_menu_support.py` | — | 新增**非 test_*.py 测试支撑模块**（不被 pytest 收集）：真实 PG 造数、异常约束临时放开/恢复、fixtures 读取 | — |

新增模块：
- `backend/app/nav/nav_config_v1.json`（版本化元数据：68 leaves / 7 centers / 34 groups / 71 legacyParents / 13 legacySections；无 alembic 迁移，head 维持 `0233`）
- `backend/app/services/nav_metadata.py`（只读加载、`flagPolicy`、`readLegacyProjection`、`missingLegacyProjectionCodes`）
- `backend/app/services/menu_structure.py`（纯函数结构分析：重复码/缺父/环/环后代/完整祖先链）
- `backend/app/services/nav_service.py`（新导航构树、中心/分组/投影/utilities/warnings、服务端异常日志 code/reason/rowIds）
- `backend/app/services/legacy_menu_projection.py`（迁移检测 + 旧两层 DTO 投影）
- `backend/app/schemas/navigation.py`（`NavigationRead` 等 DTO；可选 `focusTarget` 空值省略）

---

## 2. 命令 / 退出码 / 用例数

环境：独立测试库 `qa_metadata_test_nav02`（5434，**未碰 5433 `qa_metadata`**），`TEST_NEO4J_URI=bolt://localhost:7688`，全部经 `python3 ~/.qa-tools/qa_pytest_lock.py` 互斥锁执行。

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | 任务书验证命令：`pytest -q app/tests/integration/test_menu_config_api.py app/tests/integration/test_menu_config_service.py app/tests/integration/test_home_favorites_api.py app/tests/integration/test_menu_tree_api.py` | **0** | **57 passed**, 1 warning（pymilvus 既有）, 70.39s（终版代码含异常日志） |
| 2 | 关联回归：`pytest -q app/tests/unit/test_menu_config_service.py app/tests/integration/test_menu_baseline_snapshot.py app/tests/integration/test_app_wiring.py` | **0** | **17 passed**, 18.07s（路由去重/真实 app 装配/种子基线未回归） |
| 3 | `ruff check`（本包新增文件 + 改动 API/config/测试） | **0** | 新增与改动文件 0 error；`menu_config_service.py` 余 2 条为基线既有（B904/UP017，已用 HEAD 原文件复核同 2 条，未顺手改无关行） |
| 4 | `git diff --check` | **0** | 无空白错误 |
| 5 | `python3 -I docs/nav/tools/verify_nav_baseline.py` | **0** | ALL BASELINE CHECKS PASSED（fixtures/映射未被破坏） |
| 6 | 查询计数实测脚本（真实 APP 链路 + SQLAlchemy `before_cursor_execute`） | **0** | 3 leaves → **3** 条 SQL；30 leaves → **3** 条 SQL（2 条 users 身份解析 + 1 条 `menu_config` SELECT；索引/权限查询固定，无逐节点 SQL） |
| 7 | 样本生成：`/tmp/gen_nav02_samples.py`（`pgApiClient` + `seedBusinessMigratedTree`，真实 HTTP） | **0** | 产出 `docs/nav/fixtures/nav02/*.response.json`；v1 与 NAV-01 `navigation.business.json`（去 `_synthetic/_note`）逐字段相等 |

用例增量（供 B5 基线重算）：**未新增 integration 测试文件**；在既有 4 个文件内新增用例（函数定义 29→54，含 1 个 4 参数化用例，收集数 +28 → 57）：
- `test_menu_config_service.py` +6：三级隐藏祖先链、环+缺父、重复码、孤儿不提升、旧两层扁平 DTO、旧投影元数据完整性；
- `test_menu_config_api.py` +18：开关 404、业务/技术样本逐字段比对、双视角投影/别名、授权并集与空授权、admin 可见/开关、4 份异常 fixture 参数化、隐藏根、无路径畸形节点、迁移前 seed `OUTSIDE_CENTER`、查询计数、500 结构化、旧接口迁移后投影/撤权/缺失投影 fail-closed；
- `test_home_favorites_api.py` +3：开关统一过滤与恢复、撤权实时生效、新树/旧接口/收藏/可见码同一 E(user) 口径（含重叠 direct∪role∪org 与仅技术视角）；
- `test_menu_tree_api.py` +1：`/tree` 孤儿不提升。
- 新增非测试支撑模块 `backend/app/tests/_nav_menu_support.py`（不会进入 pytest 收集/基线分片，如需登记请 B5 按非 test 文件处理）。

---

## 3. v1 / v2 响应样本（合成，真实链路生成）

| 文件 | 接口 | 要点 |
|---|---|---|
| `docs/nav/fixtures/nav02/navigation.business.v1.response.json` | `GET /api/v1/menu-config/navigation`（`ENABLE_NAV_CENTERS=true`） | `version:"nav-v1"`、`configVersion:"nav-config-v1"`、`centers:[center.data]`（business 视角）、`utilities:[item.home]`、`warnings:[]`；与 NAV-01 冻结 `navigation.business.json` 逐字段相等（路径/标题/排序/投影字段一致） |
| `docs/nav/fixtures/nav02/menu-config.legacy.v2.response.json` | `GET /api/v1/menu-config`（迁移后旧父级投影） | `version:"2026-09-01"`、两层 `sections`：`section.aiAgent`(1)/`section.bizConfig`(4)/`serviceconfig`(1)，children 为扁平叶，叶字段取 DB 当前值；section 元数据取旧 seed 冻结值 |

样本说明见 `docs/nav/fixtures/nav02/README.md`；**未覆盖 NAV-01 既有样本**。技术视角与异常树响应已由测试逐字段比对 NAV-01 fixtures（`test_navigation_matches_technical_fixture_exactly` 与 4 个 abnormal 参数化用例）。

---

## 4. 验收条件逐条结论

1. **隐藏根/中间组/空授权/管理员/管理树** — **通过**
   - 隐藏根中心（visible=false）与隐藏中间组子树均不泄漏叶，warnings 无告警；隐藏祖先为正常过滤不产生 warning（`test_navigation_hidden_root_does_not_leak_leaves`、`test_navigation_admin_still_subject_to_visibility_and_flags`、`abnormal/hidden-ancestor.json`）。
   - 空授权（真实 DB 用户无任何 grant）⇒ `centers:[]`、`utilities:[]`，不回退全部（`test_navigation_user_grants_union_and_empty_auth_is_empty`）。
   - 管理员仍受 `visible` 与功能开关限制（隐藏叶/组 + `ENABLE_AI_APPLICATIONS` 开/关回归）。
   - 普通用户读 `/api/v1/menu-config/tree` 仍 403（既有 `test_tree_non_admin_forbidden` 回归）。
2. **新树叶码 / 可收藏 / 旧版有效集合一致性** — **通过**
   - `test_new_nav_old_menu_favorites_and_visible_codes_share_one_effective_set`：同一 DB 用户（direct+role+org 重叠授权）下，新导航去重叶码 = 旧 `/menu-config` 叶码 = 收藏 accepted = `resolveVisibleMenuCodes` = 预期 E(user)；未授权/隐藏/不存在的收藏码被忽略且不重复计数；只有技术叶时视角仅 `["technical"]`，业务投影不单独解锁 business 视角。
   - 撤权后下一请求立即生效：旧投影实时重建，不从旧快照恢复撤权入口（`test_old_menu_config_projection_does_not_restore_revoked_grant`；收藏撤权同用例 `test_grant_change_invalidates_visibility_across_favorites_and_old_menu`）。
   - 合法例外：投影节点同一 `code` 多 `presentationId`，去重后仍是一个权限叶；`placement=workspace` 叶保留在中心树中、`utility` 叶只进 `utilities`，二者仍在 E(user)/收藏集合中；缺失 `legacyParents` 的自定义叶在新导航可出现但旧投影 fail-closed 跳过（不猜归属）。
3. **样本 / 异常树 / 查询计数** — **通过**
   - v1/v2 样本见 §3；异常树 4 份 NAV-01 fixtures 逐项断言 `centerCodes/leafCodes/omittedLeafCodes/warnings`（环 CYCLE/CYCLE_DESCENDANT、缺父不提升、重复码全排除、隐藏祖先无告警）；额外覆盖无路径畸形节点（OUTSIDE_CENTER 告警并隔离子树）。
   - 查询计数：3→30 节点保持 3 条 SQL（见 §2 #6），集成用例断言 `countWith3 == countWith30 < 10`。

---

## 5. 契约澄清 / 实现口径（给 A/C 与下游；契约未改字段，仅补细节）

1. **元数据文件补充字段**：`nav_config_v1.json` 在契约 §3.2 根字段外增加 `legacySections`（旧 section 冻结元数据），leaf 增加 `order`（同组顺序），presentation 增加 `order`；center 元数据含 `perspectives`（数据中心的 `["business","technical"]`）。原因：冻结 fixtures 的叶 `sortOrder` 是**同级排序**（10/20…），契约示例元数据 leaf `sortOrder: 3001` 保留为全局排序值；响应 Page.sortOrder 取 presentation/leaf `order`（缺省回退 DB `sort_order`）。
2. **旧 section 元数据取值**：按契约 §6(1)「旧 seed 冻结的 code/labelKey/iconCode/sortOrder」，`legacySections` 使用旧 `seed_menu_config.SECTIONS` 的 `label_key`（如 `section.bizConfig` → `本体配置`、`serviceconfig` → `数据治理`、`ontologycon` → `本体治理`），**不是** `menu-map.json.legacySections` 里的简写 `labelKey`；`section.analytics` 取旧 seed（`智能分析`/`fund`/200，隐藏墓碑）。迁移前后旧接口响应字段保持一致。
3. **迁移前后旧接口判定**：`isMigratedMenuTree` = DB 中存在任一注册中心根行（`center.*`, `path=NULL`, `parent_id=NULL`）。迁移前走原 `list_sections`（行为与旧测试一致）；迁移后走 `legacyParents` 投影（旧分区行即使隐藏/墓碑也不依赖）。
4. **旧父级投影读取契约（给 NAV-07）**：`app.services.nav_metadata` 提供 `readLegacyProjection()`（只读 `{configVersion, legacyParents, legacySections}`）与 `missingLegacyProjectionCodes(codes)`（升序缺口）。**缺失时禁止切换**：07 切换/启用前须对迁移叶码集合校验返回空元组，否则中止切换；运行时旧接口对缺口叶 fail-closed 跳过并记 warning 日志，不猜旧分区。
5. **异常告警粒度**（reason 仅用契约冻结枚举）：重复码每个重复 code 一条 `DUPLICATE_CODE`（全部行+子树排除）；缺父每行 `MISSING_PARENT`（子树排除）；环节点 `CYCLE`、其后代 `CYCLE_DESCENDANT`；非注册根/畸形无路径结构按节点一条 `OUTSIDE_CENTER`（子树静默排除，不逐叶刷屏）；未知 flag 仅对已授权且可见候选报 `UNKNOWN_FLAG` 并排除；隐藏祖先为正常过滤无 warning。服务端日志记录 `code/reason/rowIds`。
6. **无路径节点**：path=NULL 的注册中心根为合法中心；中心下的一级 path=NULL 节点视为分组（允许自定义 group，label/order 取 DB，视角取元数据若有）；更深的 path=NULL 畸形节点按「无路径叶」隔离并告警 `OUTSIDE_CENTER`（契约枚举无独立 NO_PATH code）。
7. **元数据缺失的新叶**（如管理员新增自定义叶）：按 canonical fallback 输出（`presentationId=<code>#<placement>`、perspective=null、placement=global、label 取 DB、flag=null），不产生授权（授权仍以 DB LEAVES + grant 为准）。
8. **功能开关过滤统一落点**：`resolveVisibleMenuCodes` 现对旧接口/新接口/首页收藏统一应用 `FLAG`（已知 flag：`ENABLE_AI_APPLICATIONS`、`ENABLE_AGENT_ORCHESTRATION`；映射见 `nav_metadata.FLAG_SETTING_ATTRS`；其他声明 flag 未知 fail-closed）。默认 seed 不含可选灰度码，因此迁移前默认行为 100% 不变；开启/关闭开关立即在下一请求生效（无模块级菜单缓存；元数据文件缓存为只读常量）。首页 dashboard 30s 缓存仍由既有收藏写路径精确清理。
9. **`/tree` 与 `/admin`**：`/tree` 仍仅 admin 且含不可见项；孤儿及子树不返回不提升；`/admin` 未改。
10. **夹具/样本版本**：新接口 DTO 版本 `nav-v1`；旧接口 version 保持 `2026-09-01`；`configVersion=nav-config-v1`。

---

## 6. 给 03/04/05/06/07 的接口说明

- **NAV-03（A）**：新接口路径 `GET /api/v1/menu-config/navigation`，鉴权 `getCurrentUser`（401/403 沿用现有认证结构）；`ENABLE_NAV_CENTERS=false` ⇒ 404 `{"detail":{"code":"NAV_CENTERS_DISABLED","message":"新导航未启用"}}`，前端按契约回退旧接口；成功响应带 `Cache-Control: no-store`；非预期错误 500 `{"detail":{"code":"NAV_INTERNAL_ERROR","message":"导航服务内部错误"}}`（无内部细节）。响应逐字段对齐 `docs/nav/fixtures/navigation.*.json`（含 `focusTarget` 可选字段省略规则、`presentations` 单元素数组、`canonical/aliasOf`）；`items` 排序稳定。可立即用样本 mock 并接真实接口。
- **NAV-04（B）**：服务层落点：`menu_structure.analyzeMenuStructure`（结构校验）、`menu_visibility.resolveMenuAccess`（权限口径）、`nav_service.buildNavigation`（构树）。三层菜单数据驱动；新增/编辑中心与分组时需同步 `nav_config_v1.json` 的 centers/groups/leaves 展示元数据（否则按第 5 节 fallback）；管理 `/tree` 已修复孤儿不提升，`/admin` 未变。视图/投影字段仍不落 DB 列（契约 C-04）。
- **NAV-05（C）**：数据中心视角可用性只由有效叶的 canonical presentation perspective 推导（业务视角需至少一个有效 business canonical 叶），业务投影（`item.ontology#business-semantics` / `item.ontology#business-relation` / `item.ontologyProperties#business-property`）共享原 code 授权、`canonical:false` + `aliasOf:<code>`，不新增叶数/授权；`focusTarget` 提供页签深链，但权限/路由由页面既有守卫裁决（视角不是授权）。
- **NAV-06（C）**：`placement=workspace` 叶保留在所属中心分组树中（不占二级侧栏，按契约由前端用于应用卡片/局部导航）；`placement=utility` 仅出现在 `utilities`，对应中心不因 utility 叶单独出现；采购最小样本与技术样本形状一致。
- **NAV-07（D）**：
  - 读取接口：`from app.services.nav_metadata import readLegacyProjection, missingLegacyProjectionCodes, loadNavConfig`。
  - **切换前置校验**：迁移后计划叶码集合调用 `missingLegacyProjectionCodes(codes)` 必须返回 `()`；非空 ⇒ 禁止切换并补齐/回退。
  - 迁移后 DB 形状：`center.*`（path NULL, parent NULL）→ `group.*`（path NULL, parent=center）→ `item.*`（path 非空, parent=group）；叶/组/中心的 `visible`/`label_key`/`icon_code`/`sort_order` 沿用 DB 实时值；旧 section 行保留为墓碑不参与旧接口投影。
  - 灰度开关：`ENABLE_NAV_CENTERS`（默认 false）；已知功能开关映射见 `nav_metadata.FLAG_SETTING_ATTRS`；旧根未迁移时即使误开新接口也只返回 `centers:[]` + `OUTSIDE_CENTER` warnings。
  - 回退：关 `ENABLE_NAV_CENTERS`；旧接口迁移前/后两态均可用且有效叶码同 E(user) 口径。

---

## 7. 未通过项 / 阻塞 / 已知说明

1. **目标库迁移**：仍阻塞于 NAV-01 结论②（缺当前目标库授权脱敏快照/现场冲突确认）；本包仅用独立测试库合成数据验证，不连接 5433 `qa_metadata`、不执行 seed/迁移/生产切换。
2. **前端与联合验收**：NAV-03/05/06 的真实前端联调、NAV-07 实库 dry-run/apply、NAV-08 签收不在本包范围；本包已冻结并交付响应样本与读取契约。
3. **旧接口迁移后判定**：以「存在注册中心根行」为迁移完成标志（部分迁移的脏库会进入投影模式，缺口叶 fail-closed 且有日志）；按契约保守口径处理，见第 5 节 #3/#4。
4. **测试资产**：未新增 integration 测试文件；新增非收集支撑模块 `backend/app/tests/_nav_menu_support.py`（B5 如需登记请按非 test 文件处理）；`test_menu_config_api.py` 为 708 行（<800）。
5. **契约变更**：未修改 `docs/nav/contract.md` / `menu-map.json` / NAV-01 fixtures；新增元数据字段与告警粒度均在本文第 5 节声明，若下游需要，可在契约变更流程中回填。

---

## 8. 下游可启动范围

- **可立即启动/继续**：NAV-03 前端新壳与真实接口联调（端到端），NAV-04 三层菜单编辑/授权树（基于已落地的结构/可见性服务与元数据文件），NAV-05/06 局部组件与真实接口对接，NAV-07 迁移脚本/投影校验（使用本包读取接口与 `missingLegacyProjectionCodes`），NAV-08 用例补全（02 P0 代码与定向证据已就绪）。
- **仍阻塞**：目标库真实迁移与生产切换（NAV-07 现场核对 + 授权副本）、任何生产数据写入。
