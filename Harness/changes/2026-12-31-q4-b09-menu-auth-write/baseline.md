# Q4-B09 · baseline

第四批 V1.3 ｜ B线 ｜ W0 ｜ 仅补证据 ｜ 来源 NAV-R04 ｜ 日期 2026-12-31
候选 SHA `84167252`（= main，第四批 W0 Wave 1 已合入）｜ 分支 `feat/q4-b09-menu-auth-write`

## 1　基线事实（只读实测）

| 项 | 值 | 来源 |
|---|---|---|
| 5433 `qa_metadata` alembic | **0235** | `alembic_version` |
| 5433 `menu_config` 行数 | **125**（NAV-07 迁移后 84 → 125） | SQL |
| 5433 `menu_config` `visible=false` | **22**（其中叶 20 / 非叶 2） | SQL |
| 5433 **可见叶**（`visible=true` 且 `path` 非空） | **51** | SQL |
| 5433 `menu_config` 有 `path` 的行 | 71 | SQL |
| `menu_config` 列 | `id, code, parent_id, label_key, path, icon_code, sort_order, permission_code, roles, visible, created_time, updated_time` | `information_schema` |
| ⚠️ **无 `kind` / `legacy_root` 列** | API 层的 `kind` / `legacyRoot` / `hasChildren` 是**由树结构派生**的，不是存储列 | 同上 |
| 七中心导航 | `ENABLE_NAV_CENTERS=true`（`docker/.env`，gitignored） | 容器 env |
| admin 实算导航 | **7 中心 / 29 组 / 53 页**；`warnings` **13** 条全为契约预期 `OUTSIDE_CENTER` | `GET /menu-config/navigation` |
| `ai_application_grant` | **0 行** | SQL |

## 2　存量口径 vs 基线口径（本包核心归因）

`03_七中心路由与验收矩阵.csv`（76 行）的「静态隐藏」列按**基线**标 **7** 码。
5433 **存量**实测：隐藏叶 **20**、可见叶 **51**。

### 2.1 基线 7 码逐个在 5433 的实际可见性

| 码 | 基线静态隐藏 | 5433 存量 `visible` | 判定 |
|---|---|---|---|
| `item.changePassword` | True | **false** | ✅ 一致 |
| `item.procurementKnowledge` | True | false | ✅ 一致 |
| `item.procurementRfq` | True | false | ✅ 一致 |
| `item.wikiConflicts` | True | false | ✅ 一致 |
| `item.wikiCoverage` | True | false | ✅ 一致 |
| `item.wikiSuggestions` | True | false | ✅ 一致 |
| **`item.procurementBindings`** | True | **true（可见）** | ❌ **反向差异** |

⇒ **7 码中 6 码一致、1 码反向**（`item.procurementBindings` 基线隐藏但存量可见）。

### 2.2 存量额外隐藏（基线未标隐藏，seed 可见但存量隐藏）—— **14 码**

`item.dataQualityGenerate` · `item.dataQualityReport` · `item.dataQualityRuleParams` ·
`item.kpiGovernance` · `item.opsDashboard` · `item.reports` · `item.researchCompare` ·
`item.researchSession` · `item.retrievalEval` · `item.supplier360` · `item.supplierRisk` ·
`item.wikiGraph` · `item.wikiImport` · `item.wikiPages`

### 2.3 归因结论

| 差异 | 数量 | 归因 |
|---|---|---|
| 基线标隐藏、存量也隐藏 | 6 | **一致** |
| 基线标隐藏、存量**可见** | 1 | `item.procurementBindings` —— seed 与存量漂移（NAV-07 改码名/seed 口径问题） |
| 基线**未**标隐藏、存量隐藏 | **14** | seed 可见但存量隐藏（存量侧的授权/可见性收窄） |

⇒ **下游 B09/C07/D09 的现场核验必须按存量口径（可见叶 51），不能按 03 表基线口径。**

⚠️ **口径差异待对账**：Q4-C07 报「存量实测有效隐藏 **17** 码」；本包按「`visible=false` 且 `path` 非空」计得 **20**。
两者差 3 码，**统计口径不同**（C07 可能排除 legacy root 或非叶）。⇒ **以本包 §2 的显式 SQL 口径为准，
C07 的 17 码口径待 D09 对齐**（已登记，不擅自统一）。
