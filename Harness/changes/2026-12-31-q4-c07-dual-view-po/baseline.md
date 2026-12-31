# Q4-C07 · baseline ｜ 双视角及采购五场景真实业务联调

> **性质**：仅补验收证据（任务书「仅补证据」）。**不改产品代码、不改迁移、不改 CI 面、不代签、不发布、不合并、不推 main、不开 PR。**
> 唯一需求来源：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C07_双视角及采购五场景真实业务联调.md`
> 历史边界项（**只补证据，不重做**）：NAV-05 / NAV-06 / NAV-R05 / NAV-R07 / D04 / UI-V04 / UI-V10 / UI-V11

## 1. 执行基线

| 项 | 值 | 取证方式 |
|---|---|---|
| 分支 | `feat/q4-c07-dual-view-po` | `git rev-parse --abbrev-ref HEAD` |
| 基点 HEAD（接管时） | `84167252`（`docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）`） | `git log -1` |
| 抢救提交 | `fd452d36`（`docs(q4-c07): 抢救提交 —— 双视角与采购五场景的探针与实拍证据（缺六件套）`，80 files / +72785） | `git show --stat fd452d36` |
| 工作区（接管时） | clean（`git status --short` 空） | `git status --short` |
| 采集日期 | 2026-12-31 | — |
| 上游 main 关系 | `#403` 已合入 main（`79c0e598`）；W0 Wave 1 四包已合入（`84167252`） | 任务书背景事实 + `git log` |

### 1.1 接管说明：前一个代理的 429 中断与产物边界

- 前一个代理于 **2026-12-31 被 429（Token Plan 用量上限）中断**，**取证产物已抢救提交**（`fd452d36`）。
- 本包**只补齐六件套**，**不重跑、不改写**已落盘的 `evidence/`（`01`–`04` + `shots/`）。
- 本包**新增**的取证（均为**新文件**，与前代理产物不冲突、不覆盖）：
  - `evidence/shots/06-browser-revoked.json` + `revoked__*.png` —— 场景⑤「撤权后**全量**失去采购授权」
  - `evidence/shots/revoke-po-run/06-browser-revoked.json` + `revoked__*.png` —— 场景⑤「**部分**撤权」（保留 copilot、撤 pending-delivery）⇒ 命中 NAV-R05 §4.4⑤ 的 `procurement-workspace-out-of-scope`
  - `evidence/shots/navcenters-off/06-browser-navcenters-off.json` + `navcenters-off__*.png` —— `ENABLE_NAV_CENTERS=false` 态
  - `evidence/shots/perspective/07-browser-perspective-switch.json` + `perspective__*.png` —— NAV-05「**同一资产** business→technical 切换」
  - `logs/seed-failure-8017.log`（采购本体绑定 seed 启动失败，已脱敏）、`logs/toggle-nav-centers.log`（开关双态）
  - `tools/q4c07_browser_perspective.mjs`（新增）；`tools/q4c07_revoke.py` / `tools/q4c07_browser_v2.mjs` **参数化**（身份/菜单码/路径改为环境变量，行为不变）

## 2. 环境与运行栈

| 项 | 值 | 说明 |
|---|---|---|
| 共享栈（**未触碰**） | 5433 `qa_metadata` / 8000 backend / 5173 frontend | 本包**只读**访问 5433；不占用共享栈端口 |
| 本包隔离栈 | **8017** backend / **5177** frontend（本机 uvicorn + vite，**不启动任何容器**） | 前一个代理已起，接管时仍在运行（8017 pid 56831 / 5177 pid 60889） |
| 隔离栈数据库 | `localhost:5434/qa_metadata_test_q4c07`（5433 的**只读克隆**），alembic **0235**、**193 表** | `backend/.env` 的 `DATABASE_URL` |
| 开关态 | `ENABLE_NAV_CENTERS=true`（8017）、`ENABLE_AI_APPLICATIONS=true` / `ENABLE_AI_APP_DESIGNER=true` / `ENABLE_AGENT_ORCHESTRATION=true` / `ENABLE_SEMANTIC_RELEASE=true` / `ENABLE_WORKFLOW=true` | `tools/q4c07_run_stack.sh` |
| 开关对照态（本包临时起，已停） | **8018** backend / **5178** frontend，`ENABLE_NAV_CENTERS=false` | 本包为「功能开关联调」实跑；取证后已 kill（`lsof -t` 复核 8018/5178 无监听） |
| Neo4j | `localhost:7688` | — |
| 5433 访问方式 | **仅 SELECT**（asyncpg 直连，只读查询） | 无任何 INSERT/UPDATE/DELETE |

### 2.1 为什么用隔离栈而不是共享栈（**如实记录，便于复核**）

`tools/q4c07_run_stack.sh` 头部注释已写明：共享栈（8000/5173）连的是 5433/`qa_metadata`，其 **admin 口令非默认值**，而**本批无授权重置他人口令** ⇒ 无法在共享栈取得可登录身份。故按任务书「测试用你的专用库」在 5434 克隆库上起**同一份后端代码**与前端页面，**避免对 5433 做任何写入**。
本包复核：脚本内 `assert_test_dsn()` 断言 `DATABASE_URL` 必须含 `qa_metadata_test_` 否则拒绝启动；实测**未对 5433 产生任何写入**。

## 3. 5433 只读核对（**存量口径的现场事实**）

> 取证：`backend/.venv/bin/python` + asyncpg 直连 `postgresql://<user>:<pw>@localhost:5433/qa_metadata`，**全部为 SELECT**。

| # | 观测项 | 5433 实测 | 取证命令（脱敏） |
|---|---|---|---|
| B1 | `alembic_version` | **`0235`** | `select version_num from alembic_version` |
| B2 | public 表数 | **193** | `information_schema.tables where table_schema='public'` |
| B3 | `menu_config` 行数 | **125** | `select count(*) from menu_config` |
| B4 | `menu_config` 中 `visible=false` 行数 | **22** | `select count(*) from menu_config where visible=false` |
| B5 | **18 个关键码**逐码 `visible` | **17 码 `visible=false`**：`item.changePassword` / `item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` / `item.kpiGovernance` / `item.opsDashboard` / `item.procurementKnowledge` / `item.procurementRfq` / `item.researchCompare` / `item.researchSession` / `item.retrievalEval` / `item.wikiConflicts` / `item.wikiCoverage` / `item.wikiGraph` / `item.wikiImport` / `item.wikiPages` / `item.wikiSuggestions`；**1 码 `visible=true`**：`item.procurementBindings` | `select code, visible from menu_config where code = any($1::text[])` |
| B6 | `business_object` | **10** 行 | `select count(*) from business_object` |
| B7 | `semantic_release` | **9** 行 | `select count(*) from semantic_release` |
| B8 | `business_object_release_publication` | **0** 行 | 同上 |
| B9 | `published_release_id` 非空 | **0** ⇒ 10 个对象 `publishStatus` **全为「未知」(`None`)** | `evidence/02-read-probes.json` → `businessObjectsRaw[*].publishStatus` 全 `None` |
| B10 | `ai_application_grant` | **0** 行 ⇒ 两个真实应用（`procurement-readonly` / `production-plan-attainment`）**不存在** | `select count(*) from ai_application_grant` |
| B11 | `roles` | **仅 2 行**：`admin`(id 1) / `user`(id 36) ⇒ **五类业务签核角色无可登录身份** | `select code from roles order by id` |

### 3.1 ⚠️ 存量口径 vs 03 表基线口径（**硬要求：现场核验必须按存量口径**）

| 口径 | 静态隐藏码数 | admin 有效叶 | 来源 |
|---|---|---|---|
| **03 表基线口径**（`03_七中心路由与验收矩阵.csv` 的「静态隐藏」= True，共 **7** 行：V08 `item.procurementRfq` / V09 `item.procurementBindings` / V10 `item.procurementKnowledge` / V25 `item.wikiConflicts` / V26 `item.wikiSuggestions` / V27 `item.wikiCoverage` / V68 `item.changePassword`） | **7** | 68 − 7 = **61** | 任务书 + CSV |
| **5433 存量实测口径** | **17** | 68 − 17 = **51** | `evidence/03-nav-drift.json`（产品代码 `menu_visibility` + `nav_metadata` 逐叶核算）＋ 本包 5433 只读复核（B5） |

**差异归因（逐条、可核销）**：

| 类别 | 码 | 数 | 归因 |
|---|---|---:|---|
| ① seed 隐藏 **且** 存量隐藏 | `item.changePassword` / `item.procurementKnowledge` / `item.procurementRfq` / `item.wikiConflicts` / `item.wikiCoverage` / `item.wikiSuggestions` | 6 | 基线与存量一致，不产生差异 |
| ② **seed 可见但存量隐藏** | `item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` / `item.kpiGovernance` / `item.opsDashboard` / `item.researchCompare` / `item.researchSession` / `item.retrievalEval` / `item.wikiGraph` / `item.wikiImport` / `item.wikiPages` | **11** | 存量 `menu_config.visible=false`（`VISIBLE_CHAIN_FALSE`）⇒ **存量口径多隐藏 11 码** |
| ③ **seed 隐藏但存量可见** | `item.procurementBindings` | 1 | 存量 `menu_config.visible=true` ⇒ **存量口径比基线多 1 码可见** |
| 合计 | | **17 = 6 + 11** | 有效叶 **51** |

⇒ **若按 03 表基线口径核验，会得出「多 10 个有效叶 / 少 10 个隐藏码」的假差异。** 本包全部现场核验**一律按存量口径（51 叶 / 17 隐藏）**，归因见 `evidence/03-nav-drift.json`（每叶含 `visible` / `flag` / `placement` / `perspectives` / `exclusionReasons`）。

**实测复核（接管后重跑，非重算）**：隔离库 5434 的 `menu_config` 逐码 `visible` 与 5433 **逐码一致**（17 隐藏 + `item.procurementBindings` 可见），`menu_config` 总行数 125 / `visible=false` 22 **两库相同** ⇒ 后端启动时的 `menu_config seed: 106 rows upserted` **未覆盖**存量的 `visible` 标记（详见 `logs/seed-failure-8017.log`）。

## 4. 角色与授权现状（**「待建角色」的事实依据**）

| 项 | 实测 | 影响 |
|---|---|---|
| `roles` 表 | 只有 `admin` / `user` | **采购角色、只读角色、业务签核角色在本平台不存在** ⇒ 本包**记「待建角色」，不硬造** |
| 本包可用身份 | `users` 表中 `q4c07%` 共 **8** 个（id 994–1001），角色码只有 `admin`/`user` | 「采购角色 / 只读角色」**以「菜单直授组合」实现**，而非角色码 |
| 直授机制 | `permission_grant`（`subject_type='USER'` → `menu_code`） | 视角/采购场景由**直授菜单码**制造，可复现、可撤销 |
| `ai_application_grant` | **0 行** | 两个真实应用不存在 ⇒ 「应用授权」维度**待验**（不可造） |
| 资产 ACL | `GET /api/v1/business-objects/SUPPLIER` 非 admin 一律 **403「无权访问该业务对象」** | 对象级 ACL 与菜单级授权**两道闸**并存（实测） |

### 4.1 本包 8 身份与直授矩阵（`tools/q4c07_setup_identities.py`，可幂等复跑）

| 身份 | 角色码 | 直授菜单码 | 归类 |
|---|---|---|---|
| `q4c07_admin` | `admin` | （无，超管旁路） | 管理员视角 |
| `q4c07_user_biz` | `user` | `item.dataDomains` / `item.businessObjects` / `item.kpiCatalog` / `item.kpiGovernance` / `item.objectWorkbench` | 仅业务视角 |
| `q4c07_user_tech` | `user` | `item.localImport` / `item.discoveryReview` / `item.semanticRelease` / `item.features` / `item.entityMapping` / `item.adminFeatureRules` / `item.dataQuality` / `item.dataQualityRuleParams` / `item.dataQualityGenerate` / `item.dataQualityReport` / `item.lineage` | 仅技术视角 |
| `q4c07_user_dual` | `user` | 上面两组 + `item.ontology` / `item.ontologyProperties` | 业务+技术双视角 |
| `q4c07_noauth` | `user` | （无） | 无权 |
| `q4c07_po_chase` | `user` | `item.procurementChase` | 采购·仅催货 |
| `q4c07_po_run` | `user` | `item.procurementCopilot` / `item.procurementPendingDelivery` | 采购·仅运行 |
| `q4c07_po_design` | `user` | `item.aiApplications` | 采购·仅设计 |

> ⚠️ 直授里含 `item.kpiGovernance`（business）与 `item.dataQualityGenerate/Report/RuleParams`（technical），但**存量 `visible=false`** ⇒ 这 5 个直授**在导航中不出现**。这正是 §3.1 ②类差异的**行为侧印证**（用户有授权、但叶在存量被隐藏）。

## 5. 证据清单（全部 md5 可核）

| 文件 | md5 | 内容 | 产出者 |
|---|---|---|---|
| `evidence/01-nav-matrix.json` | `8505e971…` | 8 身份的 `GET /menu-config/navigation` 有效叶 / legacy 叶 / byPerspective / 收藏 / 导航告警 | 前代理 |
| `evidence/02-read-probes.json` | `514cd782…` | 8 身份 × 11 个只读探针 + **620 行字段矩阵** + `businessObjectsRaw`(10) | 前代理 |
| `evidence/03-nav-drift.json` | `fa43c961…` | 68 叶逐叶有效/排除判定 + **存量 vs 03 表基线**差异归因 | 前代理 |
| `evidence/04-write-boundary.json` | `b0844afb…` | 写边界 5 步（白名单保存 / 技术键同提 / 三身份越权 403 / 409 版本冲突 / 回滚）+ 四身份 capabilities | 前代理 |
| `evidence/shots/05-browser-walkthrough.json` | `c41379e5…` | 8 身份 × 8 页面真实浏览器遍历（`probes` 文本 + `dynamicTestIds`） | 前代理 |
| `evidence/shots/06-browser-shell.json` | `6dc27ce8…` | 8 身份七中心壳层观测（中心栏 / 二级栏 / 收藏 / 视角切换器） | 前代理 |
| `evidence/shots/06-browser-revoked.json` | `b1946886…` | **本包**：撤权后全量失去采购授权 | 本包 |
| `evidence/shots/revoke-po-run/06-browser-revoked.json` | `af185062…` | **本包**：部分撤权（保留 copilot） | 本包 |
| `evidence/shots/navcenters-off/06-browser-navcenters-off.json` | `556da55f…` | **本包**：`ENABLE_NAV_CENTERS=false` 态 | 本包 |
| `evidence/shots/perspective/07-browser-perspective-switch.json` | `6e73c7c5…` | **本包**：同一资产 business→technical 切换 | 本包 |
| `evidence/shots/*.png` | （64 张实拍，含 3 组新增） | 见 `summary.md` §7 清单 | 前代理 + 本包 |
| `logs/seed-failure-8017.log` | `95b28b75…` | 采购本体绑定 seed 启动失败（脱敏） | 本包 |
| `logs/toggle-nav-centers.log` | `ae33c400…` | 开关双态实测 | 本包 |

## 6. 已知缺口与「不算本包缺陷」的边界（**不得记成我的缺陷**）

| # | 事实 | 定性 | 归属 |
|---|---|---|---|
| G1 | `GET /api/v1/procurement/pending-delivery/summary` 与 `/lines` 一律 **422 `BINDING_MISSING_STATUS`**（8 身份同值） | **fail-closed 的正确拒绝**（源表**无行状态列** ⇒ 无法排除关闭行 ⇒ 保持歧义数据不可操作） | 用户已决定先不处理；**不是本包缺陷** |
| G2 | 后端启动时 `采购本体绑定 seed 失败`：`DWD_PURCHASE_ORDER_DTL: 缺少查询口径必需属性（候选之一）：['LINE_STATUS','ORDER_STATUS','STATUS_CODE','ORDER_LINE_STATUS']` ⇒ 待到货 / 到货跟踪 / 基地过滤不可用 | **既有缺口**（5433 上的既有数据状态） | **不是本包缺陷**；本包仅**留档** |
| G3 | 5433 上 10 个对象 `publishStatus` 全为「未知」（`business_object_release_publication` 0 行 + `published_release_id` 全空） | **B03-6 数据治理缺口**，非本包范围 | 数据治理 / 发布负责人 |
| G4 | 两个真实应用 `procurement-readonly` / `production-plan-attainment` 不存在（`ai_application_grant` 0 行） | 平台侧事实 | 应用授权责任人 |
| G5 | 五类业务签核角色**无可登录身份**（`roles` 只有 `admin`/`user`） | 平台侧事实 ⇒ 本包**记「待建角色」** | 授权方案责任人（P-06） |
| G6 | 入口可用性未把「口径能力」计入（待到货 422 时入口仍可见） | 用户已决定先不处理 | 产品/UX |

## 7. 脱敏与纪律自查

| 项 | 结论 |
|---|---|
| 口令 | 8 身份的登录口令**只从环境变量读**（`Q4C07_PASSWORD`），**未落盘、未进任何产物**；本包执行期使用的临时口令亦未写入本目录 |
| 令牌 | 全部在内存中使用；产物只存 HTTP 状态码与响应体（响应体本身不含 `accessToken`） |
| 5433 | **只读 SELECT**，无写入 |
| 采购写入 | **零真实采购写入**；仅在**隔离克隆库**做了一次**对象字段白名单**保存 + 回滚（非采购业务数据），且已回滚复原（`evidence/04-write-boundary.json` → `afterRollback.restored=true`） |
| 产品代码 | **未改** `backend/` / `frontend/` 任何产品文件；本包只新增/参数化 `tools/` 下的取证脚本 |
| CI 面 | **未改** `.github/workflows/` 与任何 CI 基线文件 |
