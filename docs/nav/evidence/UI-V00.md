# UI-V00 · 运行环境、菜单快照、开关与迁移版本

> 状态：**仅补验收证据（C01）** ｜ 候选 **`430080a7`**（worktree `.worktrees/q4-c01`，分支 `feat/q4-c01-sample-integration-0235`）
> 日期：2026-12-31 ｜ 责任：Q4-C01 ｜ 上游：B02（0235） ｜ 下游：C04 / D02 / B04
> 本文件只补索引证据，**不改产品代码、不写 5433、不代签**。

## 1. 运行环境（隔离栈，本包专用）

| 项 | 值 | 证据 |
|---|---|---|
| 候选 SHA | **`430080a773c2ac21b1ff8854958c957dfb823460`**（= main，W1 三包已合入） | `git rev-parse HEAD` |
| worktree / 分支 | `.worktrees/q4-c01` / `feat/q4-c01-sample-integration-0235` | — |
| 前端 | **vite dev `http://127.0.0.1:5191`**（最新候选源码，**非**共享栈 5173 旧 bundle） | `logs/frontend-5191.log` |
| 后端 | **uvicorn `127.0.0.1:8041`**（最新候选源码） | `logs/backend-8041-excerpt.log`、`GET /api/v1/health` → 200 |
| 元数据库 | **`localhost:5434/qa_metadata_test_q4c01`**（本包专用；由 0235 存量的测试克隆 `qa_metadata_test_q4c07` 重建） | `evidence/00-env-snapshot.json` → `dedicated` |
| Neo4j | `localhost:7688`（测试实例） | `tools/q4c01_run_stack.sh` |
| 共享栈（**未触碰**） | 5433 `qa_metadata` / 8000 backend / 5173 frontend | 本包**只读 SELECT**；未启动/重建任何容器 |
| 端口独占 | 8041 / 5191（避开共享栈 8000/5173 与并行包 8017/5179/8019/5178/18000） | `lsof` |

- 后端启动：`bash tools/q4c01_run_stack.sh backend`（`AUTH_MODE=real`；`DATABASE_URL` 断言含 `qa_metadata_test_` 才启动）。
- 身份（合成，口令只经环境变量 `Q4C01_PASSWORD` 传入，**不落盘/不进证据**）：
  `q4c01_admin`（admin）/ `q4c01_user`（user，业务+技术视角授权 + 全数据源资产授权）/ `q4c01_noauth`（user，无有效授权；另直授 1 个存量隐藏叶 `item.dataQualityReport` 用于验证「授权隐藏」）。

## 2. 迁移版本（**0235 实际生效**）

| 项 | 专用库 5434 `qa_metadata_test_q4c01` | 共享库 5433 `qa_metadata`（只读） |
|---|---|---|
| `alembic_version` | **`0235`** | **`0235`** |
| `alembic current` | **`0235 (head)`**（`logs/alembic-current.log`） | — |
| public 表数 | **193** | 193 |
| `business_object` 行数 | 13（10 存量 + 3 B02 承接对象） | 10 |
| `semantic_release` 行数 | 15（9 存量 + 6 本包 `q4c01-*`） | 9 |
| `business_object_release_publication` 行数 | **10**（本包真实触发写路径后） | **0** |
| `published_release_id` 非空数 | **2**（B02OBJ01/02） | **0**（10 对象全「未知」） |
| `menu_config` 行数 / `visible=false` | 125 / 22 | 125 / 22 |
| 证据 | `evidence/00-env-snapshot.json`、`evidence/09-http-trace.json` | `evidence/00-env-snapshot.json` → `shared5433ReadOnly` |

> **5433 现状如实说明**：关系表 0 行 + 指针全空 ⇒ 5433 上 10 个对象 `publishStatus` 均为「未知」，
> **0235 写路径在生产态从未被真实触发**（B03-6）。本包**只在隔离库**真实触发了发布动作（见 `UI-V06.md` §4）。

## 3. 开关清单（采集期间）

`tools/q4c01_run_stack.sh` + `evidence/00-env-snapshot.json`：

| 开关 | 值 |
|---|---|
| `ENABLE_NAV_CENTERS` | `true` |
| `ENABLE_SEMANTIC_RELEASE` | `true` |
| `ENABLE_AI_APPLICATIONS` / `ENABLE_AI_APP_DESIGNER` | `true` / `true` |
| `ENABLE_AGENT_ORCHESTRATION` | `true` |
| `ENABLE_WORKFLOW` | `true` |
| `AUTH_MODE` | `real`（真实登录 / JWT） |
| `RATE_LIMIT_ENABLED` | `false`（仅隔离栈，避免探针触发限流） |
| `WIKI_VECTOR_SYNC_ENABLED` / `KNOWLEDGE_VECTOR_SYNC_ENABLED` | `false` / `false` |
| `DOCS_EMBEDDING_ENABLED` | `false` |

## 4. 菜单快照（`GET /api/v1/menu-config/navigation`，真实响应）

快照原文：`evidence/01-nav-snapshot.json`（admin / user / noauth 三身份，HTTP 200）。
`warnings` = 13 条（与 B09 一致，均 OUTSIDE_CENTER 类告警）。

| 身份 | 中心数 | 中心 code（按 sortOrder） | 有效叶条目 / 去重码 | `utilities` |
|---|---:|---|---:|---|
| `q4c01_admin` | **7** | `center.qa(10) → center.app(20) → center.knowledge(30) → center.data(40) → center.ops(50) → center.security(60) → center.system(70)` | 53 / **50** | `item.home` |
| `q4c01_user` | **1** | `center.data(40)` | 13 / **10** | `item.home` |
| `q4c01_noauth` | **0** | —（空树） | 0 / 0 | — |

- 与 `docs/nav/menu-map.json`（68 个菜单码）对照：admin 中心叶去重 50 个 + `utilities.item.home` 1 个 = **51 个可见入口**；
  未出现 18 个码 = **17 个存量隐藏叶** + `item.home`（作为 utility 出现，非隐藏）。
  17 个隐藏叶：`item.changePassword` / `item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` /
  `item.kpiGovernance` / `item.opsDashboard` / `item.procurementKnowledge` / `item.procurementRfq` / `item.researchCompare` /
  `item.researchSession` / `item.retrievalEval` / `item.wikiConflicts` / `item.wikiCoverage` / `item.wikiGraph` /
  `item.wikiImport` / `item.wikiPages` / `item.wikiSuggestions`。
  ⇒ **按存量口径（可见 51 / 隐藏 17）**，与 C07 一致；`item.procurementBindings` 存量可见。
- 注意 `item.ontology` / `item.ontologyProperties` 各有多条 presentation（admin：3 / 2 条；user：2 / 2 条）⇒ 条目数 > 去重码数。

## 5. 结论

| 判据 | 结论 |
|---|---|
| 候选 SHA / 环境可追溯 | **PASS**（`430080a7`；隔离栈 5191/8041/5434/7688；共享栈零写入） |
| 迁移版本 = 0235（专用库 + 5433 只读） | **PASS**（`alembic_version=0235`；`alembic current` = `0235 (head)`） |
| 开关可核对 | **PASS**（§3） |
| 菜单快照三身份可复现 | **PASS**（`evidence/01-nav-snapshot.json`） |
| 0235 写路径在 5433 是否被触发 | **否**（B03-6 既有事实；本包只在隔离库触发，见 UI-V06） |

## 6. 相关

- `docs/nav/evidence/UI-V02.md`（通栏外框 + 边距）
- `docs/nav/evidence/UI-V03.md`（七中心次序与授权隐藏）
- `docs/nav/evidence/UI-V04.md`（二级菜单 + 唯一当前视角）
- `docs/nav/evidence/UI-V06.md`（标题/帮助/工具栏/列表 + 发布状态联合实测）
- `Harness/changes/2026-12-31-q4-c01-sample-integration-0235/`（六件套 + 工具 + 原始读数）
