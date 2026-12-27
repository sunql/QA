# 变更：2026-12-27-analytics-collapse —— 智能分析分区收口

- **日期**：2026-12-27
- **作者**：Claude
- **Phase**：菜单治理 · 智能分析收口（V1.5.2 后维护）
- **状态**：draft（已提交分支，未合并）
- **关联变更**：[2026-12-16-menu-baseline-seed](../2026-12-16-menu-baseline-seed/summary.md)
- **迁移版本**：无（只改菜单种子与数据行，无 alembic 迁移）
- **设计稿**：`docs/superpowers/specs/2026-12-27-analytics-collapse-design.md`
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-analytics-collapse.md`

## 1. 需求

背景：菜单基线中的「智能分析」分区（`section.analytics`，整区默认隐藏）挂 4 个定位混杂的入口：
供应商 360° / 供应商风险（与 `/chat` 意图卡片完全重复）、M4 报告页（模板化 + 审批，与问答报告隔离）、
Feature 规则（后台配置页，非分析功能）。

决策（负责人 2026-12-27 确认）：
- 研究分区（`section.research`）**保持现状，零改动**；
- 智能分析按方案收口：供应商 360°/风险由智能问答替代（**旧链接下线，不重定向**）；
  Feature 规则迁到「本体配置」；报告采用 **A：入口下线、后端 API 与数据保留**；
  `section.analytics` 从新装种子移除，存量库由脚本幂等收口（只隐藏/改挂，不删行）。

报告使用方只读核验（2026-12-27，本地开发库 `5433 / qa_metadata`）：
`SELECT template_code, count(*), max(created_time) FROM report_instance WHERE template_code NOT LIKE 'CHAT_%' GROUP BY template_code;`
⇒ 共 3 行，全部为 `monthly-ops-v1`（最新 2026-09-30）；均为历史数据。生产环境未核验（部署前只读复核）。负责人已确认按决策 **A**（下线入口、保留后端 API 与数据）。

验收标准（可测量）：
1. 种子不再含 `section.analytics` 及 supplier360/supplierRisk/reports；
   `item.adminFeatureRules` 的 parent 为 `section.bizConfig`（sort_order 365）；
2. 授权种子不再引用已下线菜单码（基线守卫绿）；
3. 前端 `/supplier-360`、`/supplier-risk`、`/reports` 路由与页面删除，`npm run build` 通过；
4. 存量库脚本 `collapse_analytics_menu.py` 幂等、UPDATE-only，不删 `menu_config` / `permission_grant`；
5. 定向后端 / 前端测试通过；研究相关文件零改动。

## 2. 设计评审

| 候选 | 做法 | 取舍 |
|---|---|---|
| A（选定，按方案） | 供应商两页下线、由 `/chat` 意图承接；Feature 规则迁到本体配置；报告入口下线（后端保留）；分区从种子移除 + 存量脚本收口 | ✓ 最小改动、零后端 API 变更；✓ 不触发菜单删除 CASCADE；✓ 研究零风险 |
| B | 把智能分析整体并入应用中心（AI 应用） | ✗ 应用中心清单只支持两种只读 query kind（`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`），承载不了供应商 360/风险与报告审批；成本高 |
| C（报告备选 B） | 报告页保留并迁到 `section.foundation` | 未采用：本轮确认按 A 下线入口（后端保留，数据不丢） |

## 3. 数据模型变更

无表结构变更（无 alembic 迁移）。存量 `menu_config` / `permission_grant` 行由
`backend/scripts/collapse_analytics_menu.py` 以 UPDATE 收口（`visible` / `parent_id` / `sort_order`）。

## 4. 接口契约变更

- 后端 API：**无变更**（`/api/v1/supplier-360`、`/api/v1/supplier-risk`、`/api/v1/reports`、
  `/api/v1/feature-rules` 全部保留）。
- 前端路由：删除 `/supplier-360`、`/supplier-risk`、`/reports` 三条（未知路径落入既有 `path="*"` → `/`）。
- 菜单种子：`seed_menu_config.py` 12 类 65 项 = 77 行（+编排灰度 2 = 79 行基线）；
  `seed_permission_grant.py` 71 行组织授权（移除 supplier 两个码的 4 条授权）。
- 新增运维脚本：`backend/scripts/collapse_analytics_menu.py`（幂等 UPDATE-only）。

## 5. 实现要点

- `backend/scripts/seed_menu_config.py`：删除 `section.analytics` 与 3 个叶子；`item.adminFeatureRules`
  改挂 `section.bizConfig`（sort_order 365）；docstring 计数更新为 12 类 65 项 / 77 行。
- `backend/scripts/seed_permission_grant.py`：移除组织 1、2 的 `item.supplier360` / `item.supplierRisk`。
- `backend/scripts/collapse_analytics_menu.py`：UPDATE-only；隐藏 `section.analytics`、
  supplier 两入口与 `item.reports`；仅当 `item.adminFeatureRules` 仍挂 analytics 时改挂 bizConfig；
  已被菜单管理挪走则跳过；不触碰授权行。
- `frontend/src/App.tsx`：移除 3 条路由与 import；删除 `Supplier360Page.tsx` / `SupplierRiskPage.tsx` /
  `ReportsPage.tsx`、`api/supplier.ts` / `api/supplierRisk.ts` / `api/reports.ts`、`types/reports.ts`
  及对应测试；`paginationBaselineAllowlist.ts` 移除 ReportsPage 条目；
  i18n 删除 `reportsPage` / `supplier360Page` / `supplierRiskPage` 两个语言包同名块
  （保留 `supplierRisk` 卡片文案与 `menu.item.*` 键，存量 DB 行仍引用）。
- 测试：新增 `backend/app/tests/integration/test_collapse_analytics_menu.py`（含幂等 / UI 优先 /
  已隐藏分区 / bizConfig 缺失 / dry-run / CLI main 等分支）；扩展 `test_menu_baseline_snapshot.py`
  （收口守卫）；更新 `test_v14_d10_menu_seed_alignment.py`（基线 83 → 79）、`test_seed_menu_config.py`
  （前端路由清单删除 3 项）。
- 审查后加固：`collapse_analytics_menu.py` 增加目标库守卫（复用 `kpi_metric_db_guard.assertSafeTarget`）、
  默认 dry-run + `--apply`、打码 DSN 打印、行锁 `FOR UPDATE`、目标分区缺失时保持分区可见；
  删除下线页面遗留的死代码 `EntityAutoComplete.tsx` 及其测试与两个失效的 `verify_*.mjs` 手工脚本。
- 文档：`Harness/wiki/system-capability-map.md`（移除 2.2 智能分析、Feature 规则挪入本体配置、计数更新）、
  `Harness/wiki/business-domain.md`（入口说明改为问答承接）。

## 6. 测试

| 范围 | 命令 | 结果 |
|---|---|---|
| 后端定向（菜单/种子/收口脚本/删除守卫/研究种子） | `./scripts/run_local_tests.sh app/tests/unit/test_v14_d10_menu_seed_alignment.py app/tests/unit/test_menu_config_delete_guard.py app/tests/integration/test_menu_baseline_snapshot.py app/tests/integration/test_seed_menu_config.py app/tests/integration/test_collapse_analytics_menu.py app/tests/integration/test_menu_config_api.py app/tests/unit/test_seed_menu_research.py` | **106 passed，退出码 0** |
| 收口脚本覆盖率 | `./scripts/run_local_tests.sh app/tests/integration/test_collapse_analytics_menu.py app/tests/unit/test_menu_config_delete_guard.py --cov=scripts.collapse_analytics_menu --cov-report=term-missing` | **15 passed；`scripts/collapse_analytics_menu.py` 覆盖率 100%**（≥80%） |
| 后端菜单相关回归 | `./scripts/run_local_tests.sh app/tests/integration/test_menu_config_api.py app/tests/integration/test_menu_config_icon_alignment.py app/tests/integration/test_menu_tree_api.py app/tests/integration/test_menu_config_service.py app/tests/integration/test_agent_orchestration_menu_seed.py app/tests/unit/test_agent_orchestration_menu_seed.py` | **43 passed，退出码 0** |
| 前端菜单/路由/i18n 定向 | `npm run test -- src/tests/menuI18n.test.ts src/tests/listPaginationTemplate.test.ts src/tests/AppLayout.test.tsx src/tests/useMenuConfig.test.tsx src/tests/navigationAdapter.test.ts`（审查后复跑） | **113 passed，退出码 0** |
| 智能问答供应商回归 | `./scripts/run_local_tests.sh app/tests/integration/test_chat_supplier_360.py app/tests/integration/test_chat_supplier_risk.py` | **9 passed，退出码 0** |
| 前端构建 | `npm run build` | 退出码 0 |
| Ruff（改动文件） | `uv run ruff check …` | 新改文件通过（`test_menu_baseline_snapshot.py` 的既有 I001/SIM300 未改动） |

> 备注：本地测试库 qa-pg-a1/qa_metadata_test 起始停在孤立 revision `0159`（不在 main 迁移链），
> 按 `docs/update/1118/M0/A1-本地栈同构核对表.md` §5 重建 SSOT 测试库后运行；未触碰开发库/生产。
>
> ⚠️ **CI 基线**：本包新增 integration 文件 `test_collapse_analytics_menu.py` ⇒ 按 `Harness/rules/测试规范.md`，
> 合并后需重算 CI 基线（`gen_baseline.py`）并复核分片轮转。

## 7. 安全审查

- **review 结论**：code-reviewer 与 security-reviewer 均无 CRITICAL / HIGH（APPROVE）。
- 已处理审查项：脚本目标库守卫 + 默认 dry-run + `--allow-prod-write` + 打码 DSN（安全 M1）；
  设计稿旧链接表述与 wiki 计数修正；报告使用方核验入档；CI 基线重算声明；死代码清理；测试补充分支与断言。
- 授权面：未放宽任何权限；未删除 `permission_grant` 行（删除守卫测试绿）；下线入口从种子授权移除。
  本地开发库只读核验：`item.adminFeatureRules` 仅组织 1（管理员）有授权；生产执行前需同样只读核验授权主体分布。
- 未新增用户输入处理 / SQL / 外部调用面；脚本只读菜单表并按 code 定向 UPDATE，无动态 SQL。
- `test_menu_config_delete_guard.py` 通过（scripts/ 与根 scripts/ 无删除受保护表）。
- 后续项（LOW，未阻塞）：删除守卫对 `session.delete` / 带 schema 的 DELETE 的 AST 盲区；
  wiki 中多处 `App.tsx:<行号>` 引用随删行继续漂移。

## 8. 部署验证

- 无 schema 迁移；`alembic_version` 无需变动。
- 存量环境（本地 5433 / 测试 5434 / 生产）部署后执行：
  1. 备份 `menu_config` 与 `permission_grant`；
  2. `cd backend && python -m scripts.collapse_analytics_menu`（重复执行幂等）；
  3. 校验 `GET /api/v1/menu-config` 不再返回「智能分析」，管理员可见「本体配置 → Feature 规则」；
  4. `/chat` 问供应商 360/风险仍返回卡片。
- 生产执行前需单独发版流程（本变更未部署、未发布）。
- **本地环境执行记录（2026-12-27，`qa_metadata@localhost:5433`）**：
  - 先备份 `menu_config` / `permission_grant` 到 `/tmp/qa_metadata_menu_backup_20261227.sql`；
  - 不加 `--allow-prod-write` 运行被守卫拒绝（目标库名 `qa_metadata` 与 prod 同名）；
  - `--allow-prod-write` dry-run：输出 `targetDb=qa_metadata dsn=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata mode=dry-run`，
    计划改挂 `item.adminFeatureRules` 并隐藏 3 个下线入口；
  - `--apply --allow-prod-write`：`item.adminFeatureRules` parent `section.analytics` → `section.bizConfig`、sort_order → 365；
    `item.supplier360` / `item.supplierRisk` / `item.reports` visible True → False；`section.analytics` 已隐藏跳过；
  - 二次运行全部为「跳过/已隐藏」，幂等；库内复核：`permission_grant` 仍 96 行（未删）、`menu_config` 仍 84 行（未删）。

## 9. 关联

- 设计稿：`docs/superpowers/specs/2026-12-27-analytics-collapse-design.md`
- wiki：`Harness/wiki/system-capability-map.md`、`Harness/wiki/business-domain.md`
- rules：`Harness/rules/开发流程规范.md`、`Harness/rules/变更记录强制规范.md`
- MEMORY：`qa-system-analytics-collapse.md`
