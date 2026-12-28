# NAV-07 · 存量迁移与回滚演练（证据与结论）

> 状态：**DONE_WITH_CONCERNS**（工具、种子适配、集成测试与隔离库演练完成；**目标库 apply 未执行**，阻塞于 NAV-01 结论②现场核对，见 §7）
> 日期：2026-12-28 ｜ 分支：`nav/nav-07` ｜ worktree：`.worktrees/nav-02/.worktrees/nav-07`（嵌套 worktree 实际路径）
> 开发基线（上游）：`dea93babc2fbfa51b5bd5c8f80d257cc07c4cb95`（`nav/nav-02` HEAD；链含 NAV-01 冻结 `0cbb37e6`、main 基线 `b63c7a93`）
> 候选代码提交：`b7d12b8a18768646840987b82c259e882d779f88`（`feat(nav-07): 存量菜单迁移、回滚演练与种子目标树适配`）；本归档提交见分支 HEAD
> 任务书核对基准 `fe2fe77e` 已过时（与 NAV-01/02 记录的基线漂移一致：实测 main 基线 `b63c7a93` = 12 类 65 项）。
> **未连接/未写入 5433 `qa_metadata`**；未改 alembic（head 维持 `0233`）；未改 NAV-02 `nav_config_v1.json`/服务逻辑（只读消费）；未动前端；未 push / 开 PR / 合并。

---

## 1. 交付物与改动文件

### 新增

| 文件 | 说明 |
|---|---|
| `backend/scripts/migrate_menu_centers_v1.py` | 迁移 CLI/入口：`dry-run`（默认，只读）/ `apply` / `verify` / `rollback`；库标识守卫（复用 `assertSafeTarget` + `assertNoTargetOverride`，默认拒绝 `qa_metadata`）、版本/哈希核对、事务咨询锁 + `FOR UPDATE` 复核、冲突列出并停止写入、故障注入点 `before_commit`、写后指纹、批次快照（存 `system_config` 的 `nav07.v1.*` 键，无迁移/无新表） |
| `backend/scripts/nav_migration_core.py` | 迁移核心：配置校验、结构/重复/未知定制/引用/旧投影检查、隐藏祖先等效隐藏计划、逐用户授权/有效叶码/收藏快照、指纹与差异比对 |
| `backend/app/tests/integration/test_nav_migration.py` | **新增集成测试（16 用例）**：dry-run 零写入、apply 重挂 id、二次 apply 幂等、verify、故障注入、rollback→verify、未知定制、缺灰度项、开关差异单列、祖先隐藏、并发编辑、旧客户端撤权、缺失旧投影禁止切换、重复/悬空引用、新装 seed 与可选 seed 目标组 |
| `backend/app/tests/_nav_migration_fixture.py` | 非 test_*.py 测试支撑（旧 12/13 类升级输入夹具、真实 PG 造数、约束放开/恢复） |
| `docs/nav/evidence/NAV-07.md` | 本文件 |
| `docs/nav/migration-manifest.md` | 迁移映射/检查/快照/回滚/目标库复跑清单 |

### 修改

| 文件 | 说明 |
|---|---|
| `backend/scripts/seed_menu_config.py` | 新装目标树：从 `nav_config_v1.json` 只读派生 7 中心 + 34 分组 + 65 叶子（旧叶码/字段不变）；存量旧分区库检测为 legacy 路径，只补旧 12 类缺失行、不在启动时半迁移；`LEGACY_SECTIONS`/`LEGACY_ITEMS` 保留为升级夹具 |
| `backend/scripts/seed_ai_applications_menu.py` | 目标组 `group.app.design`；缺父级明确失败；仍不并入默认 seed（默认关）；insert-only 不覆盖管理员编辑 |
| `backend/scripts/seed_agent_orchestration_menu.py` | 目标组 `group.app.agents`；缺父级明确失败；默认关；insert-only；文档数字校正为 108 行（106+2） |
| `backend/scripts/seed_permission_grant.py` | 旧分区码 `ontologycon`/`serviceconfig` 改为目标分组码 `group.data.tech.ontology`/`group.data.tech.quality`（非叶子授权，不改变有效叶码语义；避免新装库 FK 悬空） |
| `backend/app/tests/integration/test_menu_baseline_snapshot.py` | 新增目标树断言（7/34/65）、旧 13 类升级夹具断言、保留旧叶码/灰度隔离/授权守卫 |
| `backend/app/tests/integration/test_seed_menu_config.py` | 新装目标树 + 旧库不半迁移 + 幂等/UI 优先/路由对齐更新 |
| `backend/app/tests/integration/test_home_menu_seed.py` | 首页父级改为 `group.utility.brand` |
| `backend/app/tests/integration/test_agent_orchestration_menu_seed.py` / `backend/app/tests/unit/test_agent_orchestration_menu_seed.py` | 目标组 `group.app.agents` |
| `backend/app/tests/integration/test_menu_config_api.py` | 迁移前用例改用旧升级夹具；旧分区计数由 `legacy_parent` 推导 |
| `backend/app/tests/integration/test_menu_tree_api.py` | 旧 2 层管理树用例改用旧升级夹具 |
| `backend/app/tests/integration/test_home_favorites_api.py` | 可选灰度叶挂到目标分组 `group.app.design` |
| `backend/app/tests/unit/test_seed_menu_research.py` / `backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py` | 文档数字与目标树断言从程序定义推导更新 |

未改 `nav_config_v1.json` / NAV-02 服务逻辑 / 前端 / alembic；未删除任何 `menu_config` / `permission_grant` 行（删除守卫通过）。

---

## 2. 迁移语义（实现口径）

1. **检查**：库名白名单 + DSN query 覆写检查 + 实际 `current_database()` 复核；`configVersion=nav-config-v1` 与 `nav_config_v1.json` SHA-256（本版 `7b4d42fd7c9c361b03beaf2293942d276e32b9619fd202fe8077e67ce565961f`）；结构异常（重复码/缺父/环）冲突；未知定制行冲突（不删除/不改名）；退役 3 行须隐藏（若可见且有效可见 ⇒ `RETIRED_VISIBLE` 冲突，先执行 collapse）；授权悬空 / 收藏悬空（忽略 `__cleared__` 哨兵）冲突；未知 flag 冲突；`missingLegacyProjectionCodes` 非空冲突；所有冲突列出并停止写入。
2. **锁定并复核**：`apply` 单事务 + `pg_advisory_xact_lock` + 全量 `menu_config ... FOR UPDATE`，锁定后再构图/检查；失败/故障注入整体回滚（零部分提交）。
3. **创建与重挂**：创建 7 个 `center.*` 根 + 34 个 `group.*` 分组（label/icon/sort 取 `nav_config_v1.json`），按 `code` 重挂原叶子 `id` 到目标分组（canonical presentation `groupCode`）；retired 3 行重挂 `group.app.retired` 且保持隐藏；**不改** code/id/path/label/icon/sort_order/授权/收藏；不删除旧根（旧 section 行原样保留）。
4. **隐藏语义**：`placement` 不改变 `visible`；原 7 个自隐藏 + 退役隐藏行保持 `visible=false`；原祖先隐藏导致有效隐藏但自身 `visible=true` 的叶（如旧 `section.analytics` 隐藏下的 `adminFeatureRules`/退役 3 项）在迁移时置 `visible=false` 以**保留等效隐藏**（记录在批次 `hiddenAncestorLeaves` 与 warning `HIDDEN_ANCESTOR_PRESERVED`）。
5. **快照与指纹**：迁移前全量行（含旧父链投影 `readLegacyProjection()`）、变更前/后字段、创建行、逐用户（匿名 key）granted/effective 叶码与收藏、开关状态、grants/favorites/menu 指纹写入 `system_config` 的 `nav07.v1.batch.<id>` 与 `nav07.v1.latest`（无 alembic 迁移）。
6. **幂等**：二次 apply 无净变化返回 `netChanges=0`，不新增批次/快照、不改行。
7. **回滚**：按批次 + 写后指纹，仅反向恢复本批字段（parent_id / 因祖先隐藏降级的 visible）；逐列比对写后值，并发改动列冲突**跳过不覆盖**；仅删除本批创建、未被并发修改且无子行的分组/中心（先分组后中心，避免级联）；`system_config` 批次标记 `rolledBack` 并记录冲突；`verify` 回滚态允许并列出保留的合法并发变更。
8. **verify**：比对目标父级/退役隐藏/隐藏祖先等效/旧根保留/定制字段/旧路径/逐用户原始授权与有效叶码/收藏/旧父级投影完整性；**开关差异单列**（`switchDifferences`，按 apply 时开关与当前开关计算），授权/收藏并发变更单列（`concurrentAuthorizationDiffs`/`authorizationChanged`）。
9. **旧根告警说明**：按任务保留旧根行 ⇒ 新导航 `GET /menu-config/navigation` 会对旧分区根产生 `OUTSIDE_CENTER` 告警（契约 C-07 预期行为，不阻塞迁移/verify；无 MISSING_PARENT/DUPLICATE/CYCLE/UNKNOWN_FLAG）。

---

## 3. 命令 / 退出码 / 用例数

环境：独立测试库 `qa_metadata_test_nav07`（5434，**未碰 5433 `qa_metadata`**），`TEST_NEO4J_URI=bolt://localhost:7688`，全部经 `python3 ~/.qa-tools/qa_pytest_lock.py` 互斥锁执行。

| # | 命令 | 退出码 | 结果 |
|---|---|---|---:|
| 1 | 任务书验证命令：`pytest -q app/tests/integration/test_menu_baseline_snapshot.py app/tests/integration/test_seed_menu_config.py app/tests/unit/test_menu_config_delete_guard.py app/tests/integration/test_nav_migration.py` | **0** | **38 passed**（9 + 8 + 5 + 16；1 warning 为 pymilvus 既有），25.26s |
| 2 | `.venv/bin/python -m scripts.migrate_menu_centers_v1 --help` | **0** | 打印用法（子命令 dry-run/apply/verify/rollback，默认只读） |
| 3 | 关联回归：`pytest -q app/tests/integration/test_menu_config_api.py app/tests/integration/test_menu_tree_api.py app/tests/integration/test_home_favorites_api.py app/tests/integration/test_home_menu_seed.py app/tests/integration/test_agent_orchestration_menu_seed.py app/tests/integration/test_menu_config_icon_alignment.py` | **0** | **57 passed**（22+9+15+3+6+2），70.90s；1 warning（既有 icon 白名单提示 `alert` 未被新种子引用，非失败） |
| 4 | 种子/删除/文档对齐单测：`pytest -q app/tests/unit/test_menu_config_delete_guard.py app/tests/unit/test_seed_menu_research.py app/tests/unit/test_v14_d10_menu_seed_alignment.py app/tests/unit/test_agent_orchestration_menu_seed.py` | **0** | **129 passed**，67.76s |
| 5 | 关联回归（配置服务/收口/密码/首页）：`pytest -q app/tests/integration/test_menu_config_service.py app/tests/integration/test_collapse_analytics_menu.py app/tests/integration/test_admin_user_password.py app/tests/integration/test_home_dashboard_end_to_end.py` | **0** | **29 passed**，22.95s |
| 6 | `ruff check`（本包新增/修改文件） | **0** | All checks passed |
| 7 | `git diff --check` | **0** | 无空白错误 |

说明：测试文件清单（交 B5 重算基线）：**新增 integration 测试文件 1 个** `app/tests/integration/test_nav_migration.py`（16 用例）；新增非 test 支撑模块 2 个 `app/tests/_nav_migration_fixture.py`、`scripts/nav_migration_core.py`（不进入 pytest 收集）；既有 12 个测试文件按目标树/旧夹具更新（`test_menu_baseline_snapshot.py` 9、`test_seed_menu_config.py` 8 等）。

---

## 4. 隔离库迁移演练记录（`qa_metadata_test_nav07` @5434）

夹具：旧 12 类 65 项（77 行；7 个自身隐藏）+ 1 合成 DB 用户（3 条直接授权含隐藏码、2 条收藏）；**不含生产数据**。演练命令统一 `DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_nav07 .venv/bin/python -m scripts.migrate_menu_centers_v1 <subcommand>`。

| 步骤 | 命令/动作 | 退出码 | 结果/指纹（sha256 前 12 位） | 耗时 ms |
|---|---|---|---:|---:|
| 0 | 夹具落库（psql 聚合核对） | 0 | menu 77 行 / 旧根 12 / grants 3 / favorites 2；preMenu=`e4e6d7192cbb` grants=`dd3274d0d71e` favorites=`44eab33e42ee` | — |
| 1 | `dry-run` | **0** | ok=true，conflicts=[]，计划 createCenters=7 / createGroups=34 / moves=65 / visibleDowngrades=0；**零写入**（menu/grants/favorites/system_config 不变，无 `nav07.v1.*` 行） | 66.45 |
| 2 | `apply` | **0** | ok=true，batchId `20261227T191453-b53282`；created=41，menu 77→118，netChanges=65；postMenu=`daa392c109be`；grants/favorites 指纹不变 | 100.74 |
| 3 | `verify`（applied） | **0** | ok=true，state=applied，currentMenu=postMenu=`daa392c109be`；row/effective/grant/favorite/path diffs 全空；switchDifferences 无 | 76.35 |
| 4 | `apply`（二次） | **0** | ok=true，netChanges=0，batchId 复用 `20261227T191453-b53282`，menu 仍 118 行、指纹仍 `daa392c109be`，未新增批次 | 70.36 |
| 5 | 故障注入（`rollbackMigration(..., failPoint="before_commit")`） | 注入抛错（脚本捕获，外层 0） | 抛 `injected failure before commit`；事务回滚，随后 `verify` 仍 ok=true state=applied conflicts=[]（无部分提交） | — |
| 6 | `rollback` | **0** | ok=true，conflicts=[]；restoredColumns=65，deletedCreatedRows=41；afterRollbackMenu=`e4e6d7192cbb` == preMenu；menu 77 行 | 122.38 |
| 7 | `verify`（rolledBack） | **0** | ok=true，state=rolledBack，currentMenu=`e4e6d7192cbb` == preMenu；row/effective/grant/favorite/path diffs 全空，retainedConcurrentDiffs=[] | 74.36 |

回滚后聚合核对：menu_rows=77、centers=0、legacy_roots=12、grants=3、favorites=2、system_config `nav07.v1.*`=2（批次快照已标记 rolledBack + latest 指针）。

**脱敏差异汇总**：apply 后旧叶码 65/65 保留、ID 不变、无额外/丢失授权或收藏引用；7 个自隐藏保持隐藏；旧路径无变化；新导航 7 中心；旧接口仍 12 个旧分区两层投影。开关差异在 `test_flag_switch_effects_are_reported_separately` 中单列（开启 `ENABLE_AI_APPLICATIONS` 后 `switchDifferences` 仅新增 `item.aiApplications`，`grantDiffs=[]`）。仓库未提交任何真实用户明细/令牌/生产快照。

---

## 5. 验收条件逐条结论

1. **dry-run 零写入，失败无部分提交，二次 apply 净变化为零；无未解释授权增减，无丢失引用** — **通过**
   - `test_dry_run_zero_writes_and_lists_plan` 断言菜单/授权/收藏不变且 `system_config` 为空；`test_fault_injection_before_commit_leaves_zero_partial_state` 断言注入失败后行数/内容不变、无中心行、无快照；`test_second_apply_is_idempotent_zero_net_change` 断言 `netChanges=0`、指纹与批次不变；`test_apply_reattaches_by_code_preserving_ids_and_references` 断言 65 叶 id/code/path/label/sort/visible 不变、grants/favorites 完全一致且引用保留。
2. **单独演练新库、定制旧库、缺灰度项、祖先隐藏、并发编辑和旧客户端撤权；回滚后快照一致或逐项保留合法并发变更** — **通过（隔离库 + 集成用例）**
   - 新库：`test_new_install_seed_and_optional_seeds_target_groups`（7 中心/34 分组/65 项 + 可选组 + 缺父明确失败 + 不覆盖编辑）；
   - 定制旧库：`test_unknown_custom_item_stops_write_without_partial_commit`（未知定制冲突不写）、已知定制字段在 apply 保留；
   - 缺灰度项：`test_missing_optional_gray_leaves_migrate_cleanly`；开关差异：`test_flag_switch_effects_are_reported_separately`；
   - 祖先隐藏：`test_hidden_ancestor_items_keep_equivalent_hidden`（4 项等效隐藏，回滚恢复原 visible/parent）、`test_retired_visible_without_hidden_ancestor_stops_write`；
   - 并发编辑：`test_rollback_preserves_concurrent_edits_without_overwriting`（冲突列不覆盖、其余回滚、verify 允许 retainedConcurrentDiffs）；
   - 旧客户端撤权：`test_old_client_revoke_grant_after_apply_not_restored`（旧接口实时消失、回滚不恢复授权）；
   - 缺失旧投影禁止切换：`test_missing_legacy_projection_blocks_switch_and_apply`（直接调用 `missingLegacyProjectionCodes` 与 apply 冲突拦截）。
3. **提交可复现命令、脱敏报告、前后指纹和耗时；本包不执行生产写入** — **通过**
   - 命令/退出码/用例数/耗时/指纹见 §3–§4；目标库未连接未写入，见 §7。

---

## 6. 复用项

- 复用 `scripts/kpi_metric_db_guard.assertSafeTarget` / `maskDsn`、`scripts/db_snapshot_guard.assertNoTargetOverride`（库标识/目标覆写守卫）。
- 复用 NAV-02 `app/services/nav_metadata.py` 的 `loadNavConfig` / `readLegacyProjection` / `missingLegacyProjectionCodes`（只读；未改服务逻辑/元数据文件）。
- 复用 `menu_structure.analyzeMenuStructure`（结构异常/可见祖先链）、`menu_config` / `permission_grant` / `user_menu_favorite` / `system_config` 现有表（无 alembic 迁移）。
- 复用既有 `test_menu_config_delete_guard.py` 删除守卫与 `test_menu_baseline_snapshot.py` 集合不变量；旧 12/13 类断言改为升级输入夹具。

---

## 7. 遗留阻塞与复跑条件（目标库 `qa_metadata` @5433）

**本包未连接 5433、未执行生产迁移（按要求）**。目标库 apply 仍阻塞于 **NAV-01 结论②**：

1. 缺目标库当前授权/收藏/菜单全量**脱敏快照**（仅本机 2026-12-27 参考备份早于 #343，非授权副本）；
2. 现场冲突未关闭：自定义 `item.aiapplication` 与 `item.aiApplications` 同路由与收藏引用、隐藏状态漂移（21 vs 7、`section.research`/`item.procurementBindings`）、`item.adminFeatureRules` 是否已收口、退役码授权引用（`supplier360`×2/`supplierRisk`×2）、生产开关 `ENABLE_AI_APPLICATIONS`/`ENABLE_AGENT_ORCHESTRATION` 状态；
3. 未决产品/授权项 P-01～P-06。

**复跑条件与责任人**：D（迁移）+ 授权管理员/运维完成 NAV-01 现场核对与脱敏快照导出、确认冲突处置（含自定义项归属签字）、目标库当日备份后，按序执行：

```bash
cd backend
# 目标库先只读 dry-run（需 --allow-prod-write 仅用于显式确认；本包未执行）
python -m scripts.migrate_menu_centers_v1 dry-run
# 确认 conflicts=[] 后 apply（先备份）
python -m scripts.migrate_menu_centers_v1 apply --allow-prod-write
python -m scripts.migrate_menu_centers_v1 verify
# 回退优先关闭 ENABLE_NAV_CENTERS；数据回滚按批次：
python -m scripts.migrate_menu_centers_v1 rollback --allow-prod-write
python -m scripts.migrate_menu_centers_v1 verify
```

切换前置：`missingLegacyProjectionCodes(迁移叶码集合)` 必须返回 `()`；先完成迁移再开启 `ENABLE_NAV_CENTERS`。回退顺序：先关新壳 `ENABLE_NAV_CENTERS=false`，旧接口投影仍可用；再按批次 + 写后指纹 rollback（并发改动列冲突保留）。责任人：D（执行/演练与指纹复核）+ B（复核/授权口径）+ 运营/授权管理员（备份与现场确认）。

---

## 8. 已知说明

1. 旧根保留策略 ⇒ 新导航响应带 `OUTSIDE_CENTER` 告警（预期；不影响授权/叶码；如后续决定清理旧根需单独评审并遵守删除守卫）。
2. 迁移快照存入 `system_config` 的 `nav07.v1.*` 键（无新表/无迁移）；admin 系统配置列表会看到这两行，请勿手工编辑。
3. `seed_permission_grant` 中 4 个旧分区码（`ontologycon`/`serviceconfig`）改为目标分组码；因两处均为非叶子码，不改变任何有效叶码/授权语义，仅修复新装库 FK。
4. `seed_menu_config` 检测到存量旧分区库时走旧 12 类只补缺失行路径，避免启动时出现「中心已建、叶子仍挂旧分区」的半迁移；物理迁移必须由 `migrate_menu_centers_v1 apply` 显式执行。
5. 新增非 test 支撑模块 `app/tests/_nav_migration_fixture.py` 与 `scripts/nav_migration_core.py`；如 CI 基线统计需登记请按非测试文件处理。
6. 未执行任何生产写入/未 push/未开 PR/未合并；本归档不包含真实用户明细。
