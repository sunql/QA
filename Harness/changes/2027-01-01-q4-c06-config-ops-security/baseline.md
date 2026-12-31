# Q4-C06 · baseline（改前基线）

> 任务：Q4-C06 第三轮：配置运维、安全与系统管理（UI-V14 迭代第三轮 / U3）
> 分支：`feat/q4-c06-config-ops-security` ｜ 基点 `ca2fcfe2`（= main，含 C04 v34 + C05 v35）｜ worktree `.worktrees/q4-c06`
> 日期：2027-01-01 ｜ 性质：按差异开发 ｜ 不代签、不发布、不合并、不推 main、不开 PR

## 1　上游与复用

| 输入 | 用途 |
|---|---|
| `docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C06_第三轮：配置运维、安全与系统管理.md` | 任务书（V48–V68 / V72 共 22 检查点、验收与回退） |
| `00_总控与派单顺序.md` / `05_验收规则与证据模板.md` / `03_七中心路由与验收矩阵.csv` / `10_UI逐视口取证.csv` | 派单规则、验收模板、逐视口矩阵 |
| `Harness/changes/2027-01-01-q4-c04-data-center-apps/`（v34）、`2027-01-01-q4-c05-chat-knowledge/`（v35） | 批次机制、PageHeader 模板对齐、真实栈取证工具范式 |
| `Harness/changes/2026-12-31-q4-b09-menu-auth-write/` | 菜单授权写入与权限（存量口径：可见叶 51 / 隐藏 item 20；存量组织授权含旧根码不可 set-replace） |
| `frontend/src/theme/navSampleScope.ts` | 样式批次机制（已启用 v31–v35；本轮新增 `v36-config-ops-security`） |
| `Harness/rules/权限与安全规范.md`、`Harness/rules/数据与AI治理规范.md` | 权限/安全/脱敏约束 |

## 2　隔离环境（专用库 5434 / 栈 8063+5213；共享 5433 只读、零写入）

| 项 | 值 |
|---|---|
| 前端 | `http://127.0.0.1:5213`（vite dev，独占；避共享 5173、C04 5211、C05 5212） |
| 后端 | `http://127.0.0.1:8063`（uvicorn，独占；`GET /api/v1/health` 200） |
| 元数据库 | `localhost:5434/qa_metadata_test_q4c06`（**本包专用**） |
| 迁移 / 表数 | **alembic 0235** / **187 表**（与 C05 同口径：5433 的 6 张 `*_20260930` 历史备份表不复制） |
| 数据准备 | 由 5433 存量 0235 **只读** `pg_dump --data-only` → 5434 `qa_metadata_test_q4c06`（`session_replication_role=replica` 恢复；**5433 零写入**）：menu 125 / visible=false 22 / users 23 / roles 7 / data_source 8 / llm_config 7 / embedding_provider 3 / system_config 40 |
| 共享 5433（未触碰） | `qa_metadata`：alembic 0235 / 193 表 / menu 125 / visible=false 22 / users 23 / roles 7（只读 SELECT） |
| 合成身份（`tools/q4c06_setup.py`，口令只经环境变量/本机临时文件，不进产物） | `q4c06_admin`（admin）、`q4c06_ops`（user；C06 21 码直授）、`q4c06_noauth`（user；0 授权） |
| 合成角色（仅隔离库） | `q4c06_grantdemo`（部分菜单授权 `item.workflowInstances` + `item.models` ⇒ V72 授权弹窗父节点半选演示） |
| 开关 | `ENABLE_NAV_CENTERS=true`、`ENABLE_WORKFLOW=true`、`ENABLE_OPS_METRICS=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false` 等（`tools/q4c06_run_stack.sh`） |

**存量口径（硬要求）**：专用库复制自 5433 存量。C06 相关 21 个菜单码中 **`item.changePassword`(V68) 与 `item.opsDashboard`(V61) 存量为隐藏**（`visible=false`）⇒ 导航不可见、直达页核验（与 03 矩阵 V61 标「授权测试角色」的差异按 C04/C05 存量口径先例登记为 concern）。admin 可见叶去重 50 + `utilities.item.home` 1；`q4c06_ops` 19 叶；`q4c06_noauth` 0 叶。

## 3　改前基线（真实栈实测，`evidence/03-capture-before.json`）

改前截图：`docs/nav/ui/shots/q4-c06/before_*.png`（83 张）；改前 API 探针：`evidence/02-probes.json`（改后亦重跑覆盖，改前状态记录于本节与 `verification.md`）。

### 3.1 已达标（C04/C05 的 #364 落地：PageHeader / 去双留白 / 分页模板）

| 检查点 | 改前状态 |
|---|---|
| V51 `/datasource` | 已有 `PageHeader`（h1「数据源管理」），`scroll.x=1360`，390 无横滚（390/390） |
| V62 `/admin/audit` | 已有 `PageHeader`（h1「审计日志」）；筛选含更多筛选/防抖/竞态；`scroll.x=930` |
| V65 `/admin/roles` | 已有 `PageHeader`（h1「角色管理」）；筛选 + 模板分页 + `scroll.x` |
| V66 `/admin/menus` | 已有 `PageHeader`（h1「菜单管理」）+ 帮助 Drawer + 保留提示 Alert |

### 3.2 差异清单（按差异开发：仅改这些）

| # | 差异 | 证据（改前实测） | 处置 |
|---|---|---|---|
| C06-D-01 | **17 个页面缺 PageHeader**（无唯一 h1，仍是 h2 / Title level=4 / 无标题） | V48/V49/V50/V52/V53/V54/V55/V56/V57/V58/V59/V60/V61/V63/V64/V67/V68：`pageHeaderCount=0`、`h1Count=0`（V48/V49/V50 为 `<h2>`） | 对齐共享 `PageHeader`（复用既有 i18n 键，不改 i18n） |
| C06-D-02 | **双留白**：8 页根节点自带 `padding:24`（外壳 `.workspaceScroll` 已 24） | V48/V49/V50/V52/V53/V56/V63/V64 根 `padding:24` | 去掉页面级 padding（外壳独占 24） |
| C06-D-03 | **V64 用户管理 1440 横向溢出** | `V64_admin_users_1440x900` `scrollWidth=1129 > clientWidth=1116`（+13px） | 列宽显式化 + `scroll.x` 局部滚动（同 V65 角色页范式） |
| C06-D-04 | **V66 菜单管理 390 横向溢出** | `V66_admin_menus_390x844` `452 > 390`（+62px）；`390_menu` 同 | 中心预览 `Radio.Group` 允许换行（`flex-wrap: wrap`） |
| C06-D-05 | **V62 审计列表 500（admin 也打不开）** | `GET /api/v1/audit?limit=20&offset=0` → 500：`ValidationError: AuditLogRead.entity_id Input should be a valid integer, input_value=None`；`audit_log` 共 27138 行，`entity_id IS NULL` 219 行（如 `research_checkpoint`） | 后端 `AuditLogRead.entity_id: int \| None = None`；前端类型 `number \| null` + 空值显示 `—` |
| C06-D-06 | **V72 授权弹窗未取证**（改前采集未命中：antd 中文两字按钮渲染为「授 权」；且存量 `permission_grant` 无 ROLE 行 ⇒ 角色授权全空，无法展示半选） | 改前 `flows.V72_grant_modal_1440 = {error:"未找到授权按钮"}`；`permission_grant` 仅 USER 44 / ORGANIZATION 75 | 采集改正则匹配；隔离库增合成角色（部分授权）演示半选；保存反馈实测 |
| C06-D-07 | **组织树 / 菜单树无滚动容器**（授权弹窗树已有 `maxHeight:50vh; overflow:auto`） | `OrganizationTree.tsx` / `MenuTree.tsx` 直接渲染 `<Tree>` 无 `maxHeight/overflow` | 外包 `maxHeight:60vh; overflow:auto` 滚动容器 |
| C06-D-08 | **本地 `.env` 的 `NEO4J_URI` 内嵌凭据** 导致 Neo4j driver 报 `Username is not supported in the URI` ⇒ `/status` 与 `/graph` 500（仅隔离本地环境，gitignore 文件） | 后端日志 `neo4j.exceptions.ConfigurationError`；`GET /system/graph/nodes` 500；`/system/status` neo4j down | 只改本机 `backend/.env`（URI 去 userinfo，凭据留在 `NEO4J_USER/NEO4J_PASSWORD`）；**不入库** |

### 3.3 已达标项（只回归、不改）

- V51/V62/V65/V66 的 PageHeader 与布局已由 UI-05 样板落地（#364）；本轮仅做 V62 后端 500 修复 + V66 390 换行。
- 授权弹窗 `MenuGrantModal` 已具备：半选（`computeParentCheckStates`）、隐藏授权保留（`splitGrantSelection`/`mergeGrantCodes`）、树滚动（`maxHeight:50vh; overflow:auto`）、未保存关闭确认（`isGrantSelectionDirty`）、不展示任何真实账号。
- 图表（V60 UsagePage / OpsDashboard）：`echarts-for-react` `autoResize` 默认 true；改前多视口 canvas 随视口缩放（1440→592/412，390→169/110），无横滚。
- 「连接信息脱敏」：后端响应不含 `password`/`api_key`/`secret` 字段（`DataSourceRead`/`LlmConfigRead`/`EmbeddingProviderRead` 均无凭据列）；`/system/status` 端点经 `ops_health/sanitize` 脱敏；数据源连接失败文案不回显口令（改前探针 `passwordInResponse=false`）。

## 4　环境纪律

- 共享 5433 `qa_metadata` **只读、零写入**（仅 `pg_dump` + SELECT 对照）。
- 不写 `frontend/src/i18n/*.ts`（本轮零改动）；不改 `App.tsx` 路由表；不改菜单持久化数据（不恢复隐藏菜单）；不跑新迁移。
- 临时口令 `/tmp/q4c06_pw` 用完删除，不进仓库/证据/截图。
