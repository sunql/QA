# UI-V14 · 七中心模板分批推广 · 第一轮（数据中心与应用中心）

> 状态：**已执行（DONE_WITH_CONCERNS）** ｜ 责任：**Q4-C04**（U1，第一轮）｜ 日期：**2027-01-01**
> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C04_第一轮：数据中心与应用中心.md`
> 上游：C01（0235 实拍）、C02（样式批次化）、C03（应用目录/首页）、C07（双视角与采购五场景）
> 下游：**C05（U2）→ C06（U3）→ D04（全站汇总）**｜ **本轮未通过不放行下一轮**：本轮 4 项核心路由与回归项全部通过；concerns 见 §7（不阻断放行，如实登记）
> 候选：基点 `b8305d86`（= main）+ 本轮代码提交 **`2193b1f5`** + **`4374ff62`**（worktree `.worktrees/q4-c04`，分支 `feat/q4-c04-data-center-apps`）
> 纪律：真实浏览器 + 真实后端 + 真实数据（**禁止 mock**）；不写 5433（只读 SELECT）；不改 `frontend/src/i18n/*.ts`；不改共用 SSOT / CI 文件；不代签、不发布、不合并、不推 main、不开 PR

---

## 1. 本轮范围、候选与环境

### 1.1 范围（任务书「本批路由及检查点」中本轮核心四项 + 回归项）

| 类别 | 路由 |
|---|---|
| 本轮核心（模板推广 + 检查点：应用入口唯一 / 局部导航不重复 / 返回保留状态） | **V03** `/admin/ai-applications`、**V04** `/procurement/copilot`、**V05** `/procurement/agents`、**V06** `/procurement/pending-delivery` |
| 同批上下文（矩阵 C04 行） | V07 `/procurement/chase`、V08 `/procurement/rfq`、V09 `/procurement/bindings`、V10 `/procurement/knowledge`、V69 `/applications`、V70 `/procurement`、V73 `/business-objects/:code`、V74 `/ontology?tab=drafts`、V76 设计器打开态 |
| 回归重点（任务书 §2.1） | V31 原样板、V34 对象工作台、本体画布（V36 技术视角）、规则草稿（V74）、指标（V32）、血缘（V47）、采购工作区返回原应用（V70）、应用设计器画布（V76）、运行者不可进入设计面 |
| 8 项 C01 待复拍 | V31 1280×800、1024×768(+full)、883×912(+full)、长名、多域、空态、暗色、390 默认态 |

### 1.2 隔离环境（候选 + 0235；共享栈零写入）

| 项 | 值 | 证据 |
|---|---|---|
| 前端 | `http://127.0.0.1:5211`（vite dev，最新候选源码） | `logs/frontend-5211.log` |
| 后端 | `http://127.0.0.1:8061`（uvicorn，最新候选源码；`GET /api/v1/health` → 200） | `evidence/00-env-snapshot.json` |
| 元数据库 | `localhost:5434/qa_metadata_test_q4c04`（**本包专用**；由 5433 存量 0235 只读克隆重建） | `evidence/00-env-snapshot.json` → `dedicated` |
| 迁移 / 表数 | **alembic 0235** / **193 表** | `evidence/00-env-snapshot.json` |
| 端口独占 | 8061 / 5211（避开共享栈 8000/5173 与并行包 8017/5179/5185/8019/8041/5191） | `lsof` |
| 共享栈（**未触碰**） | 5433 `qa_metadata` / 8000 / 5173（K 冻结镜像，alembic 0235 / 193 表 / menu 125 / bo 10 / sr 9 / 关系表 0） | `evidence/00-env-snapshot.json` → `shared5433ReadOnly`（只读 SELECT） |
| 开关（与共享栈容器 env 只读核对一致，非密钥项） | `ENABLE_NAV_CENTERS=true`、`ENABLE_AI_APPLICATIONS=true`、`ENABLE_AI_APP_DESIGNER=true`、`ENABLE_AGENT_ORCHESTRATION=true`、`ENABLE_SEMANTIC_RELEASE=true`、`ENABLE_WORKFLOW=true`、`ENABLE_KNOWLEDGE_FACADE=true`、`ENABLE_KNOWLEDGE_DRAFT=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false` 等 | `tools/q4c04_run_stack.sh` |

**存量口径（硬要求）**：专用库复制自 5433 存量 0235（菜单逐行一致：`menu_config` **125 行**、`visible=false` **22**（20 个 item + 2 个 section）、7 中心 / 34 分组 / 71 item 行、`item.procurementBindings` **可见**（存量反向））。导航实测：`q4c04_admin` 有效叶去重 **50** + `utilities.item.home` 1 = **51 可见入口**；**20 个隐藏 item 码**不出现在 admin 导航（含 3 个退役 tombstone：`item.reports` / `item.supplier360` / `item.supplierRisk`）。证据：`evidence/01-nav-snapshot.json`、`evidence/02-probes.json`。

### 1.3 合成身份（口令只经环境变量，**不落盘、不进产物**）

| 身份 | 角色 | 直授（节选） | 用途 |
|---|---|---|---|
| `q4c04_admin` | admin | 超管旁路（51 可见入口） | V03–V06、V70、V76、V69 |
| `q4c04_data` | user | 数据中心业务+技术叶 14 码 + 全数据源资产授权 8 行 | V31/V34/V36/V47/V32/V73 |
| `q4c04_biz` / `q4c04_tech` | user | 仅业务 4 码 / 仅技术 7 码 | 单视角回归（画布/草稿在技术视角） |
| `q4c04_po_run` | user | `item.procurementCopilot/Agents/PendingDelivery` 3 码 | V04–V06 采购运行身份；直达设计面拒绝 |
| `q4c04_po_chase` | user | `item.procurementChase` 1 码 | V70 仅催货权限 |
| `q4c04_po_design` | user | `item.aiApplications` 1 码 | 设计/运行权限互不推导复核 |
| `q4c04_noauth` | user | 无授权 | 未授权空态 |

> 合成对象（仅隔离库、脱敏）：`Q4C04LONG`（长名）、`Q4C04MULTI`（多域：主域 PROCUREMENT + 附域 QUALITY/LOGISTICS），由 `tools/q4c04_setup.py` 幂等写入。

---

## 2. 路由变更（本轮代码改动）

| # | 变更 | 文件 | 说明 |
|---|---|---|---|
| R-01 | **新增并启用样式批次 `v34-data-center-app-center`** | `frontend/src/theme/navSampleScope.ts` | 登记前缀：数据中心 13 个（`/data-domains`、`/kpi-catalog`、`/kpi-governance`、`/local-import`、`/ontology`、`/ontology-properties`、`/discovery-review`、`/semantic-release`、`/features`、`/entity-mapping`、`/admin/feature-rules`、`/data-quality`、`/lineage`）+ 应用中心 6 个（`/admin/ai-applications`、`/procurement`、`/agents`、`/agent-orchestrations`、`/agent-tasks`、`/research`）。`/business-objects`（v31）、`/object-workbench`（v32）、`/applications`+`/home`（v33）沿用既有批次。**回退 = 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `v34-data-center-app-center`** |
| R-02 | **移除二级侧栏的 workspace 局部导航重复渲染** | `CenterSecondaryNav.tsx`、`navigationSlots.tsx`（删除 `ApplicationWorkspaceSlot.tsx`） | 契约 §4.2 步骤 6 / NAV-03 §9：`placement=workspace` 叶**永不渲染进二级侧栏**，只用于应用卡片、工作区局部导航与路由匹配。修复前 V03–V06 侧栏同时列出采购 Copilot 等叶（与页面内 `ProcurementWorkspace` 局部导航**重复**）；修复后侧栏仅渲染 `global` 叶与分组，局部导航唯一来源 = 工作区页面。**无路由/授权变更** |
| R-03 | **V03 模板对齐 + 403 设计面收口** | `AiApplicationsPage.tsx` | 页头改共享 `PageHeader`（唯一 `h1`、20px/600/#161B22、副标题进 toolbar、按钮/帮助同排）；服务端 403（非管理员）时只渲染标题 + 拒绝 Alert，**不再渲染新建应用/刷新/帮助/设计器/新建弹窗** ⇒ 运行者不可进入设计面（界面不挂写面 + 服务端 403 fail-closed） |
| R-04 | **V04 模板对齐** | `ProcurementCopilotPage.tsx` | 页内标题改共享 `PageHeader`（唯一 `h1`）；场景视图的返回按钮（「场景」）放入 `actions` 槽 |
| R-05 | **V05 模板对齐** | `ProcurementAgentCatalogPage.tsx` | 去掉页面自身 `padding:24`（外壳已提供 24 ⇒ 消除 48 双留白）；标题 `PageHeader`；卡片改共享 `CardSurface`（白底 / 1px #DFE6EF / 10px 圆角；名称消费 `--card-name-font-size`） |
| R-06 | **V06 模板对齐** | `ProcurementPendingDeliveryPage.tsx` | 去掉双留白；标题/副标题改 `PageHeader` + toolbar（原 18px `Text strong` 标题移除）；筛选卡与表格保持原业务逻辑 |
| R-07 | **V07 模板对齐 + raw key 修复** | `ProcurementChasePage.tsx` | 补 `PageHeader`（标题复用既有键 `applicationDirectory.leaf.chase`「催货管理」/ 刷新入 actions）；列头 `t("common.action")` → `t("common.actions")`（**未改 i18n**；修复前页面显示原始 key `common.action`） |

**路由未变（核对）**：`App.tsx` 路由表零改动；`/procurement` 根重定向保持（默认 → `/procurement/copilot`，仅催货 → `/procurement/chase`）；旧路径 `/admin/ai-applications`、`/procurement/{copilot,agents,pending-delivery,chase,rfq,bindings,knowledge}`、`/business-objects[/:code]`、`/ontology?tab=drafts` 全部保留；菜单持久化数据零改动（未写菜单表）。

**测试**（随代码提交）：`navSampleScope.test.tsx`（v34 登记/启用/命中/不误命中/前批仍命中）、`navigationWorkspaceSlot.test.tsx`（重写为「侧栏不重复渲染 workspace 叶」契约测试）、`AppLayoutCenters.test.tsx`（更新侧栏占位/自定义槽断言）、`p1_08.test.tsx`（+403 设计面收口用例）、`ProcurementCopilotPage.test.tsx`（+PageHeader h1）、`ProcurementPendingDeliveryPage.test.tsx`（+PageHeader h1；补 `vi.clearAllMocks()` 修用例间调用计数串扰）、新 `procurementAgentCatalogPage.test.tsx`（标题/CardSurface/空态/失败）、`chasePageDirtyMarker.test.tsx`（+raw key/h1）。

---

## 3. 逐行核对表（真实路由 / 角色 / 开关 / 模板 / 旧收藏 / 重定向）

> 证据：`Harness/changes/2027-01-01-q4-c04-data-center-apps/evidence/03-capture.json`（实测）、`01-nav-snapshot.json`（导航接口）、`02-probes.json`（API）、截图 `docs/nav/ui/shots/q4-c04/`（52 张）。所有截图为真实浏览器 + 真实后端；**未 mock**。

### 3.1 本轮核心四项（V03–V06，检查点：应用入口唯一 / 局部导航不重复 / 返回保留状态）

| 行 | 路由 | 角色 / 开关 | 改前（f15ac59c 基线） | 改后实测（`2193b1f5`+`4374ff62`） | 结论 | 图证 |
|---|---|---|---|---|---|---|
| **V03** 应用设计中心 | `/admin/ai-applications` | admin；`ENABLE_AI_APPLICATIONS=true` | 侧栏「应用设计」=`item.aiApplications`（唯一），但**侧栏底部还渲染 4 个采购 window 叶**（局部导航重复）；页标题 `H3` 24px `rgb(15,23,42)`、无 PageHeader | 唯一 h1「AI 应用管理」**20px/600 `rgb(22,27,34)`**；`pageHeader=1`、`h1Count=1`；侧栏仅 `item.aiApplications` 1 叶（`wsSlot=0`）；无局部导航（`wsNav=0`）；无横滚（`scrollWidth=clientWidth=1116/1596`）；403 时仅标题+拒绝（`authDenied=true`，无新建/设计器） | **PASS** | `V03_ai_applications_1440x900/1920x1080/dark_1440x900/en_1440x900/390x844.png`、`V03_run_designer_denied_1440x900.png` |
| **V04** 采购 Copilot | `/procurement/copilot` | admin / `q4c04_po_run`（3 叶）；无 flag | 侧栏渲染采购 4 叶 + 页内 `procurement-workspace-nav` 4 叶（**局部导航重复**）；页标题 `H2` 21px/700 | 侧栏 `wsSlot=0`（无采购局部叶）；页内 `wsNav=1`（admin 5 叶 / `po_run` 3 叶，按有效叶渲染）；h1「采购 Copilot」20px/600 `rgb(22,27,34)`；场景视图 h1「采购 Copilot · 待到货 / 逾期未到」，返回按钮「场景」回到 home（h1 回「采购 Copilot」）；无横滚 | **PASS**（返回保留：场景视图返回后 h1/状态复原；见 §7 C4 跨路由说明） | `V04_procurement_copilot_1440x900/1920x1080/dark/en/scenario_1440x900.png`、`V04_..._390x844[_menu].png` |
| **V05** 采购智能体目录 | `/procurement/agents` | admin / `po_run` | 双留白（内容 x=372 = 24 外壳 + 24 页内）；标题 `H2` 21px/700；侧栏重复 4 叶 + 页内导航重复 | 去双留白（内容 x=348）；h1「采购 Agent 场景目录」20px/600；卡片 `CardSurface` 7 张；侧栏 `wsSlot=0`；页内 `wsNav=1`（admin 5 / po_run 3）；目录接口 200（7 项）；无横滚 | **PASS** | `V05_procurement_agents_1440x900/1920x1080/dark/en_1440x900.png` |
| **V06** 待到货跟踪 | `/procurement/pending-delivery` | admin / `po_run` | 双留白；标题为 18px `Text strong`；侧栏重复 4 叶 + 页内导航重复；422 提示 fail-closed | 去双留白；h1「待到货明细」20px/600 + 副标题 toolbar；筛选卡/表格保持；`wsSlot=0`、`wsNav=1`；**422 `BINDING_MISSING_STATUS` 为 fail-closed 正确拒绝**（C07 既有结论、用户决定先不处理，**不记缺陷**）；无横滚 | **PASS**（数据态 = fail-closed，不伪造成功） | `V06_procurement_pending_delivery_1440x900/1920x1080/dark/en_1440x900.png` |

**逐项检查点实测**

| 检查点 | V03 | V04 | V05 | V06 |
|---|---|---|---|---|
| 应用入口唯一 | 导航有效叶 `item.aiApplications` ×1；应用目录「应用设计」入口 ×1（`V69_applications_*`） | 应用目录**只有一张采购协同卡**（`procurementCards=1`）；工作区局部导航只渲染一次 | 同 V04（同一采购卡 + 子页标签） | 同 V04 |
| 局部导航不重复 | 0 个局部导航；侧栏无 workspace 叶 | `wsSlot=0` × **`wsNav=1`**（唯一） | 同 V04 | 同 V04 |
| 返回保留状态 | 设计器打开 → 「取消」→ 详情仍打开、`已选中` 标签仍为 1（`flows.v03_designer_close_state`：`detailOpen=true`、`selectedTags=1`、`designerOpen=false`） | 进入场景 → 返回「场景」→ 回卡片墙（`h1` 复原）；**返回应用目录** → `/applications`（`< 返回应用目录`） | `< 返回应用目录` → `/applications`；工作区局部导航点击保持旧路径 | 同 V05 |

### 3.2 同批上下文行（V69/V70/V73/V74/V76 + 隐藏项 V07–V10）

| 行 | 路由 | 实测 | 结论 | 图证 |
|---|---|---|---|---|
| **V69** 应用目录 | `/applications` | admin：h1「应用目录」20px/600；采购协同卡 **1** 张（存量 5 个子页标签）；应用设计入口 1 张；无横滚。`q4c04_po_design`：**无采购卡**（`procurementCards=0`）、只有应用设计入口 ⇒ 设计/运行互不推导 | **PASS** | `V69_applications_admin_1440x900.png`、`V69_applications_design_only_1440x900.png` |
| **V70** 采购工作区入口 | `/procurement` | admin/`po_run` → 实际落地 **`/procurement/copilot`**（记录重定向）；`q4c04_po_chase` → **`/procurement/chase`**，局部导航仅 `item.procurementChase` 1 项 | **PASS** | `V70_procurement_redirect_admin_1440x900.png`、`V70_procurement_chase_only_1440x900.png` |
| **V73** 对象详情与列表返回 | `/business-objects` → `/business-objects/Q4C04LONG?perspective=business` → 后退 | 搜索 `Q4C04LONG` → 1 卡 → 详情 → 浏览器后退 → `/business-objects?q=Q4C04LONG`，搜索值 `Q4C04LONG` 保留、1 张卡片保留（`flows.V73_back`） | **PASS** | `V73_object_detail_Q4C04LONG_1440x900.png`、`V73_object_detail_back_1440x900.png` |
| **V74** 草稿页签 | `/ontology?tab=drafts` | 技术视角（`q4c04_tech`）落地 `/ontology?tab=drafts&perspective=technical`，活动 Tab=「草稿管理」；`GET /knowledge-drafts?limit=20&offset=0` → **200**（空列表 `[]`）；业务视角下该页签属于技术视角（按契约分离）；见 §7 C3 关于开发模式 StrictMode 中止提示噪音 | **PASS**（附观察 C3） | `V74_ontology_drafts_technical_1440x900.png` |
| **V76** 设计器打开态 | `/admin/ai-applications` | 点「查看详情」→「进入设计器」→ `ai-designer-wizard` 打开；8 步 Steps 宽度 **1042/1042**（1440）、**1522/1522**（1920）无横向裁切；工作区 `scrollWidth=clientWidth=1116/1596`；设计页与运行目录分离（`/applications` 运行目录 vs 本页设计面）；取消后详情/选中保留（同 V03） | **PASS** | `V76_designer_open_1440x900[_full].png`、`V76_designer_open_1920x1080[_full].png` |
| **V07** 催货管理 | `/procurement/chase` | `q4c04_po_chase` 落地 `/procurement/chase`；补 `PageHeader` 后 h1「催货管理」、raw key `common.action` 已消除（`rawKeys=[]`）；列表接口对非 admin 403（C07 既有身份闸门，未改）；`wsSlot=0`、`wsNav=1`（仅 chase） | **PASS**（既有 403 闸门留档） | `V70_procurement_chase_only_1440x900.png` |
| **V08** 询价草稿 | `/procurement/rfq` | 导航不可见（`visible=false`，admin 导航 51 可见入口不含此码）；直达：`outOfScope=true`（「当前地址不在采购协同授权范围内」），无高亮、无局部导航项；页面 API 仍按 `requireAdmin` 鉴权（菜单隐藏不是安全边界，契约 §5.2-3） | **PASS**（隐藏不可见 + 直达越范围提示；按契约不新增阻止） | `V08_rfq_direct_1440x900.png` |
| **V09** 采购源绑定 | `/procurement/bindings` | **存量口径反向**：`item.procurementBindings` 在 5433 存量为 **visible=true** ⇒ admin 导航/工作区局部导航中**可见**（按存量口径核验，不作为隐藏项判失败） | **PASS（按存量口径）** | `evidence/03-capture.json` → `V09_bindings_stock_visible` |
| **V10** 采购知识检索 | `/procurement/knowledge` | 导航不可见（`visible=false`）；直达 `outOfScope=true` + 无高亮；API 鉴权保持 | **PASS** | `V10_knowledge_direct_1440x900.png` |

### 3.3 开关与旧收藏 / 重定向

| 项 | 实测 | 结论 |
|---|---|---|
| 样式开关（批次） | 命中 v34 的 `/procurement/copilot`、`/admin/ai-applications`、`/kpi-catalog`、`/lineage`、`/ontology`：`--header-height=64px`、`--page-title-font-size=20px`、`--topbar-divider-color=transparent`（顶栏实测 64px）；未纳入的 `/chat`、`/documents`、`/datasource`、`/admin/audit`、`/admin/menus`：仍 `72px/22px/空`（**未迁移零影响**）；前批 `/business-objects`(v31)、`/object-workbench`(v32)、`/applications`(v33) 仍命中 | **PASS**（`evidence/05-scope-isolation.json`） |
| 角色 / 权限 | `po_run`、`po_design`、`noauth` 访问 `/ai-applications` → **403「需要管理员权限」**；`po_run` 直达 V03 → `authDenied=true`（无设计面入口/弹窗）；`noauth` `/procurement/copilot` → `center-empty`（「暂无授权菜单」）；`po_design` `/applications` → 无采购卡 | **PASS（fail-closed）** |
| 旧收藏 | 工作区收藏复用菜单码（`useHomeFavorites`）；`wsNav`/收藏星标按有效叶交集渲染（既有测试 20 文件 244 用例通过）；`po_chase` 仅 chase 星标 | **PASS** |
| 重定向 | `/procurement` → `/procurement/copilot`（admin/`po_run`）；`po_chase` → `/procurement/chase` | **PASS** |
| 首屏 / 无挡层 | 四路由 1440/1920 `scrollWidth == clientWidth`（无横向溢出）；暗色/英文渲染正常（英文标题：AI Application Management / Procurement Copilot / Procurement Agent Scenarios / Pending delivery lines）；无 pageerror（console error 逐类归因见 §6） | **PASS** |

### 3.4 回归项（任务书 §2.1）

| 回归项 | 实测 | 结论 | 图证 / 证据 |
|---|---|---|---|
| **V31 原样板** | 1440/1920/1280/1024/883 五档：h1「业务对象管理」20px/600 `rgb(22,27,34)`，顶栏 64px，`wsSlot=0`；1280/1440/1920 侧栏含数据中心业务叶；`scrollWidth==clientWidth`；1024 内容宽 936、883 内容宽 795 无溢出；卡片 10 张 | **PASS** | `V31_business_{1440x900,1920x1080,1280x800,1024x768,883x912}.png`（+1024/883 `_full`） |
| **V31 8 项待复拍** | 1280×800 ✅；1024×768(+full) ✅；883×912(+full) ✅（双列卡片、无横滚）；长名 ✅（`Q4C04LONG` 卡片标题省略截断，无溢出）；多域 ✅（`Q4C04MULTI` 显示「物流域 / 质量域」标签）；空态 ✅（`ZZ_NO_SUCH_OBJECT_999` → 0 卡空态）；暗色 ✅（作用域不生效：顶栏 72、h1 22px `rgb(241,245,249)`，符合「暗色不受试验样式影响」）；390 默认态 ✅（10 卡，无 rail/secondary，`scrollWidth=390`） | **PASS**（8/8 补齐） | `V31_business_{1280x800,1024x768[_full],883x912[_full],longname_1440x900,multidomain_1440x900,empty_1440x900,dark_1440x900,390x844}.png`、`evidence/06-recapture-v31-390.json` |
| **V34 对象工作台** | `/object-workbench` 200：共 10 对象列表，h2「对象工作台」；无横滚 | **PASS** | `V34_object_workbench_1440.png` |
| **本体画布（V36）** | `/ontology?perspective=technical` → Tab「多视图画布」→ 子视图「画布」：画布渲染（节点/拖动布局控件），`scrollWidth=clientWidth=1116`；另有列表子视图截图 | **PASS** | `V36_ontology_canvas_view_technical_1440x900.png`、`V36_ontology_canvas_technical_1440x900.png`、`evidence/07-ontology-canvas.json` |
| **规则草稿（V74）** | 见 §3.2 V74：草稿管理 Tab 可达，`GET /knowledge-drafts` 200；空列表真实空态 | **PASS**（观察 C3） | `V74_ontology_drafts_technical_1440x900.png` |
| **指标（V32）** | `/kpi-catalog` 200：表格 **12 行**，h1 无（既有页面无 PageHeader；业务/技术分离说明保留）；**既有横向溢出** `scrollWidth=1564 > clientWidth=1116`（既有，非本轮引入；见 §7 C2） | **PASS（功能）/ 既有布局问题留档** | `V32_kpi_catalog_1440.png` |
| **血缘（V47）** | `/lineage` 200：109 条边、SVG + canvas 渲染，层级筛选 7/7，无横滚 | **PASS** | `V47_lineage_1440.png` |
| **采购工作区返回原应用** | 工作区标题行「< 返回应用目录」→ `/applications`；工作区局部导航保留旧路径 `/procurement/*`（逐条测试 + 实测） | **PASS** | `V04_..._1440x900.png`、`applicationDirectoryWorkspace.test.tsx` |
| **应用设计器画布可操作** | V76：设计器 8 步向导渲染、Steps 无裁切、下一步/保存草稿/发布按钮在标题行；进入设计器后页面可操作 | **PASS** | `V76_designer_open_*` |
| **运行者不可进入设计面** | 导航不含 `item.aiApplications`；直达 `/admin/ai-applications` → 页面仅「AI 应用管理」标题 + 拒绝 Alert（`authDenied=true`），无新建/刷新/帮助/设计器/弹窗；API `GET /ai-applications`、`/designer/catalog`、`/ai-applications/001` → 403 | **PASS** | `V03_run_designer_denied_1440x900.png`、`evidence/02-probes.json` |

---

## 4. 改前 / 改后对照与逐视口记录

- 改前基线（只引用，未改旧图）：`docs/nav/ui/shots/before/V0{3,4,5,6}_default_*_before_f15ac59c.png`（UI-06，f15ac59c）与 C01 的 0235 实拍 `docs/nav/ui/shots/q4-c01-0235/`。
- 改后新图（**新目录，未改写任何旧图**）：`docs/nav/ui/shots/q4-c04/`（**52 张**；逐文件见 `evidence/04-shot-manifest.csv` 与 `docs/nav/ui/run-q4-c04.json`）。
- 逐视口记录：`evidence/03-capture.json`（50 组 `measurements`：标题字号/字重/色、pageHeader 数、侧栏叶、`wsSlot`、`wsNav`、`activeWorkspaceLeaf`、顶栏高度、滚动宽 vs 客户宽、告警/toast、溢出等）。

| 场景 | 1440×900 | 1920×1080 | 其他视口 / 主题 |
|---|---|---|---|
| V03 | ✅ `V03_ai_applications_1440x900.png` | ✅ `..._1920x1080.png` | 暗色 ✅ / 英文 ✅ / 390 ✅ |
| V04 | ✅ `V04_procurement_copilot_1440x900.png` | ✅ `..._1920x1080.png` | 暗色 ✅ / 英文 ✅ / 390 默认 ✅ / 390 菜单展开 ✅ |
| V05 | ✅ `V05_procurement_agents_1440x900.png` | ✅ `..._1920x1080.png` | 暗色 ✅ / 英文 ✅ |
| V06 | ✅ `V06_procurement_pending_delivery_1440x900.png` | ✅ `..._1920x1080.png` | 暗色 ✅ / 英文 ✅ |
| V31（8 项待复拍） | 长名/多域/空态/暗色 ✅ | — | 1280 ✅ / 1024(+full) ✅ / 883(+full) ✅ / 390 默认 ✅ |
| V69 / V70 / V73 / V74 / V76 | ✅ | V76 1920 ✅ | V70 仅催货 ✅ |

**窄屏菜单（390）**：`V04_procurement_copilot_390x844_menu.png` —— 点击菜单按钮展开移动导航（七中心 chips + 应用中心二级），`V04_..._390x844.png` 为展开前默认态；V31 390 默认态无 rail / 二级栏（`scrollWidth=390`）。
**暗色**：`V03/V04/V05/V06_*_dark_1440x900.png`、`V31_business_dark_1440x900.png`；暗色下样板作用域不生效（顶栏 72、标题 22px `rgb(241,245,249)`），符合「暗色模式不受试验样式影响」。
**英文**：`V03/V04/V05/V06_*_en_1440x900.png`；标题与操作区英文正常、无溢出；二级叶/面包屑名称为中文 = **DEV-17 用户决定保留中文**（G1 已记，不修）。

---

## 5. 冒烟结论

| 判据 | 结论 |
|---|---|
| 本轮核心四项（V03–V06）检查点（应用入口唯一 / 局部导航不重复 / 返回保留状态） | **PASS**（V03 页内返回保留选中/详情；V04–V06 局部导航唯一、入口唯一、返回目录/重定向正常） |
| V31 样板 / 工作台回归 + 8 项待复拍 | **PASS**（8/8 已补拍） |
| 本体画布 / 规则草稿 / 指标 / 血缘 回归 | **PASS**（C3/C2 观察项单列） |
| 采购工作区返回原应用 / 应用设计器画布可操作 / 运行者不可进入设计面 | **PASS** |
| 开关 / 角色 / 隐藏项 / 重定向 / 旧路径 | **PASS**（按存量口径：可见叶 51 / 隐藏叶 20 / `item.procurementBindings` 反向可见） |
| 窄屏菜单 / 英文 / 暗色 | **PASS**（390 菜单展开；英文标题/操作正常；暗色正常且样板作用域不生效） |
| 未迁移路由零影响（旧壳回退成立） | **PASS**（`/chat` 等保持 72/22）；**回退 = 移除 v34 批次 id** |
| 是否放行下一轮（U2 / C05） | **放行**（本轮核心无阻断；concerns C1–C5 不阻断，责任在下游/D 线） |

---

## 6. 负面用例与 console error 归因

| 现象 | 归因 / 定性 | 是否缺陷 |
|---|---|---|
| V06 `GET /procurement/pending-delivery/lines` **422 `BINDING_MISSING_STATUS`** + 页面提示 | 源表无行状态列 ⇒ 无法排除关闭行 ⇒ **fail-closed 正确拒绝**（C07 G1 既有结论；用户决定先不处理）。未绕开、未伪造成功 | **否**（正确拒绝） |
| `po_run` / `po_design` / `noauth` `GET /ai-applications` **403 需要管理员权限** | 设计面 admin-only（服务端 fail-closed）；`po_design` 仅设计叶仍 403 = C07 已登记的既有缺口（服务端未开放非 admin 设计权限） | 否（既有缺口，登记） |
| `po_chase` `GET /procurement/chase/drafts` **403** | 催货写面 `requireAdmin`（C07 既有身份闸门）；页面显示「请求失败 (HTTP 403)」，未越权 | 否（既有缺口，登记） |
| `Q4C04LONG` 详情页 `GET /ontology-actions/capabilities` **404** | `ENABLE_ONTOLOGY_ACTIONS=false`（与共享栈容器一致）；客户端按预期 404 静默分支 | 否 |
| 草稿页 `GET /knowledge-drafts` **200** 但 console 记 `status=0 网络异常 ×2` + toast | 开发模式 `React.StrictMode` 下 `DraftManagementTab` 的 effect 清理中止首轮请求（AbortController）⇒ axios 无响应（status=0）走网络异常提示；后端实测 200（`GET /knowledge-drafts?limit=20&offset=0 200`，`[]`）。**既有行为**（非本轮引入），生产无 StrictMode 双跑；仍建议 C05/D 关注（见 §7 C3） | 观察项（既有） |
| `antd Modal destroyOnClose deprecated` 警告 | antd 版本弃用提示（非功能错误） | 否 |
| 无 pageerror | 0 条 `pageerror` | — |

---

## 7. 待验 / 观察 / concerns（如实登记，不代签）

| # | 事项 | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | **V32 指标页既有横向溢出**（1440 下 `scrollWidth=1564 > clientWidth=1116`；`/features` 1326、`/data-quality` 1331 同类） | 既有页面布局问题（非本轮引入；本轮只做回归，不改业务页布局） | 登记 D04 / 后续 UI 包；复验条件：1440 无横滚 |
| C2 | **数据中心多个页面仍为「双留白」/无 PageHeader**（如 `/object-workbench`、`/data-domains`、`/semantic-release`、`/ontology-properties`、`/discovery-review`、`/admin/feature-rules` 内容 x=372，48px 留白；多页无 h1） | UI-01 §4 已登记的 48 页既有遗留（本轮只迁 4 项核心 + V07 标题；未批量改动） | 登记 D04/D09；后续按批次清理 |
| C3 | **草稿页开发模式 StrictMode 中止首轮请求 ⇒ 「网络异常，请稍后重试 ×2」提示噪音**（接口实测 200 `[]`） | 既有 `DraftManagementTab` 清理中止行为（非本轮引入）；不影响数据/功能 | 建议 C05/U2 或控制器评估；复验条件：草稿页无假错误 toast |
| C4 | **跨路由返回的组件本地筛选状态不持久**：如 V06 改筛选 → 切 V05 → 浏览器后退 ⇒ 页面重挂载（URL 保留、筛选状态回默认）；V04 场景视图切换/返回保留（页内状态保留）；V03 设计器关闭保留选中/详情；V73 返回保留 `q=`（URL） | 既有行为；本轮「返回保留状态」按页内返回 + 重定向 + 详情返回 URL 筛选验证通过 | 如需跨路由持久化，属新需求（C02 D-11 同族）→ D09 裁定 |
| C5 | **`q4c04_po_design` 仅设计叶仍被服务端 403**（C07 场景③既有缺口；设计面 `requireAdmin`）；`po_chase` 列表接口 403（C07 既有身份闸门） | 既有权限缺口（服务端未按设计叶放开；非本轮引入，未改） | 归 B 线/D09 裁定；本轮只确认「运行者不可进入设计面」fail-closed 成立 |
| C6 | **V03 / V05 / V06 卡片/表格样式未逐项改造成 V31 卡片契约**（V03 仍 antd `Card`，仅页头迁 PageHeader；V05 已改 `CardSurface`；V06 筛选卡仍 antd `Card`） | 按差异最小修改；V03/V06 数据结构为管理/筛选卡，非「已发布对象卡」契约 | 如 D04/用户要求统一卡片外观，另开差异项 |
| C7 | `item.aiApplications` 的菜单叶标签在 5433 存量为「应用设计器」（面包屑/侧栏），页标题为「AI 应用管理」 | 存量菜单数据（未改菜单/未改 i18n）；非本轮引入 | 记录口径；如需统一走菜单数据流程（D 线） |
| — | 隔离库合成身份/对象只存在 `qa_metadata_test_q4c04`；共享 5433 全程只读 SELECT、零写入 | 纪律确认 | — |

---

## 8. 回退点（任务书 §5：仅关闭当前批次范围，前批仍可用）

1. **最小回退（样式批次）**：编辑 `frontend/src/theme/navSampleScope.ts`，从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v34-data-center-app-center"` ⇒ 数据中心与应用中心路由立即回到旧壳变量（72/22/无透明分隔线）；`v31`/`v32`/`v33` 前批不受影响（`evidence/05-scope-isolation.json` 证明隔离）。
2. **代码回退**：`git revert 4374ff62`（V07 补齐）与/或 `git revert 2193b1f5`（R-01～R-06 + 测试）。两提交均在 `feat/q4-c04-data-center-apps`，不改 main。
3. **数据/菜单**：无菜单/库结构改动（未跑迁移/未写菜单表）；隔离库 `qa_metadata_test_q4c04` 可丢弃重建；共享栈 5433 零写入。
4. **回退后复核**：`cd frontend && npx tsc -b` 0；`npx vitest run src/tests/navSampleScope.test.tsx src/tests/navigationWorkspaceSlot.test.tsx src/tests/AppLayoutCenters.test.tsx src/pages/__tests__/p1_08.test.tsx src/tests/ProcurementPendingDeliveryPage.test.tsx src/tests/procurementAgentCatalogPage.test.tsx src/tests/chasePageDirtyMarker.test.tsx` 全过（注：若连同测试 revert，则回到旧断言）。

---

## 9. 证据索引

| 类 | 路径 |
|---|---|
| 六件套 | `Harness/changes/2027-01-01-q4-c04-data-center-apps/{baseline,design,tasks,verification,rollback,summary}.md` |
| 证据 JSON | `.../evidence/00-env-snapshot.json`（0235/193 表/5433 只读对照）、`01-nav-snapshot.json`（8 身份导航）、`02-probes.json`（API 200/403/422 矩阵 + 隐藏叶口径）、`03-capture.json`（50 组实测 + flows + console 归因）、`04-shot-manifest.csv`（52 张）、`05-scope-isolation.json`、`06-recapture-v31-390.json`、`07-ontology-canvas.json`、`08-v07-chase-recheck.json` |
| 截图（52 张） | `docs/nav/ui/shots/q4-c04/`（新目录；未改写任何既有截图） |
| 运行清单 | `docs/nav/ui/run-q4-c04.json` |
| 工具 | `.../tools/{q4c04_setup.py,q4c04_run_stack.sh,q4c04_snapshot.py,q4c04_probe.py,q4c04_capture.mjs}` |
| 日志（脱敏） | `.../logs/{backend-8061-excerpt.log,frontend-5211.log,capture.log}` |

---

# UI-V14 · 七中心模板分批推广 · 第二轮（智能问答与企业知识）

> 状态：**已执行（DONE_WITH_CONCERNS）** ｜ 责任：**Q4-C05**（U2，第二轮）｜ 日期：**2027-01-01**
> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C05_第二轮：智能问答与企业知识.md`
> 上游：C04（v34 批次 / 侧栏局部导航去重）、C03（v33 `/home`）、C02（批次机制）、C01/UI-01/UI-03（V17）、C07（存量口径）
> 下游：**C06（U3）→ D04（全站汇总）**｜ **本轮未通过不放行下一轮**：本轮检查点全部通过；concerns 见 §10.7（不阻断放行，如实登记）
> 候选：基点 `f263f3dd`（= main）+ 本轮代码提交（`feat/q4-c05-chat-knowledge`，SHA 见本轮 `summary.md` §3）
> 纪律：真实浏览器 + 真实后端 + 真实数据（**禁止 mock**）；不写 5433（只读 SELECT）；不改 `frontend/src/i18n/*.ts`；不改共用 SSOT / CI 文件；不代签、不发布、不合并、不推 main、不开 PR

## 10. 第二轮分表（智能问答与企业知识）

### 10.1 范围（任务书「本批路由及检查点」）

| 类别 | 路由 |
|---|---|
| 本轮检查点（13 个页面 + 2 个上下文） | **V01** `/chat`、**V02** `/home`、**V17** `/documents`、**V18** `/admin/wiki-pages`、**V19** `/wiki-chat`、**V20** `/admin/wiki-categories`、**V21** `/admin/wiki-links`、**V22** `/admin/wiki-graph`、**V23** `/admin/document-relations-review`、**V24** `/retrieval-evals`、**V28** `/admin/wiki-import`、**V29** `/contract-clauses`；**V71** 答案与授权引用（`/chat` 上下文）、**V75** 已授权文档预览（`/preview` 上下文） |
| 隐藏项（只查不可见 + 直达页） | V25 `/admin/wiki-conflicts`、V26 `/admin/wiki-suggestions`、V27 `/admin/wiki-coverage` |

### 10.2 隔离环境（候选 + 0235；共享栈零写入）

| 项 | 值 | 证据 |
|---|---|---|
| 前端 | `http://127.0.0.1:5212`（vite dev） | `logs/frontend-5212.log` |
| 后端 | `http://127.0.0.1:8062`（uvicorn；`GET /api/v1/health` → 200） | `evidence/00-env-snapshot.json` |
| 元数据库 | `localhost:5434/qa_metadata_test_q4c05`（**本包专用**；由 5433 存量 0235 只读克隆重建） | `evidence/00-env-snapshot.json` → `dedicated` |
| 迁移 / 表数 | **alembic 0235** / **187 表**（5433 的 6 张历史 `*_20260930` 备份表不复制） | `00-env-snapshot.json` |
| 端口独占 | 8062 / 5212（避 C04 的 8061/5211 与共享栈 8000/5173） | `lsof` |
| 共享栈（**未触碰**） | 5433 `qa_metadata`（alembic 0235 / 193 表 / menu 125 / users 23） | `00-env-snapshot.json` → `shared5433ReadOnly`（只读 SELECT） |
| 开关 | `ENABLE_NAV_CENTERS=true`、`ENABLE_KNOWLEDGE_FACADE=true`、`ENABLE_ANSWER_SAMPLES=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false` 等 | `tools/q4c05_run_stack.sh` |

**存量口径（硬要求）**：专用库复制自 5433 存量 0235（`menu_config` 125 行 / `visible=false` 22 = 20 item + 2 section / 7 中心 / 34 分组 / 71 item）。导航实测：`q4c05_admin` 有效叶去重 **50** + `utilities.item.home` 1 = **51** 可见入口；**20 个隐藏 item 码**不出现在 admin 导航。**C05 相关 7 个叶存量为隐藏**：`item.wikiPages`(V18)、`item.wikiGraph`(V22)、`item.retrievalEval`(V24)、`item.wikiImport`(V28)、`item.wikiConflicts`(V25)、`item.wikiSuggestions`(V26)、`item.wikiCoverage`(V27) ⇒ 按 05 规则「按实际路由补动态页，不开放隐藏菜单，不恢复下线菜单」记为存量口径（见 §10.7 C1）。证据：`01-nav-snapshot.json`、`02-probes.json`。

### 10.3 合成身份与合成会话（口令只经环境变量，**不落盘、不进产物**）

| 身份 | 角色 | 直授 | 用途 |
|---|---|---|---|
| `q4c05_admin` | admin | 超管旁路（50 叶 + home） | V01/V02/V17–V29/V71/V75、暗色/英文、隐藏项直达 |
| `q4c05_know` | user | 7 可见 C05 叶（chat/documents/wikiChat/wikiCategories/wikiLinks/documentRelationReview/contractClauses） | 角色边界：导航 7 叶；admin-only 接口 403 |
| `q4c05_noauth` | user | 无授权 | 未授权空态「暂无授权菜单」 |

> 合成会话（专用库、脱敏，`tools/q4c05_seed.py`）：`q4c05-chat-001`（chat，含 2 条制度引用 → V01/V71）；
> `q4c05-docqa-001`（doc_qa，citations 指向 `SAMPLE-EVAL-001` + `versionId=20` + `blockIds` → V75）。

### 10.4 路由变更（本轮代码改动）

| # | 变更 | 文件 | 说明 |
|---|---|---|---|
| R-01 | **新增并启用样式批次 `v35-chat-knowledge`** | `frontend/src/theme/navSampleScope.ts` | 登记 15 前缀（`/chat`、`/documents`、`/wiki-chat`、`/admin/wiki-pages`、`/admin/wiki-categories`、`/admin/wiki-links`、`/admin/wiki-graph`、`/admin/document-relations-review`、`/retrieval-evals`、`/admin/wiki-conflicts`、`/admin/wiki-suggestions`、`/admin/wiki-coverage`、`/admin/wiki-import`、`/contract-clauses`、`/preview`）；`/home` 仍归 v33（不重复登记）。**回退 = 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除该 id** |
| R-02 | **模板对齐（PageHeader，唯一 h1）** | `ChatPage.tsx`、`WikiChatPage.tsx`、`AdminWikiPagesPage.tsx`、`AdminWikiCategoriesPage.tsx`、`WikiLinksPage.tsx`、`AdminWikiGraphPage.tsx`、`DocumentRelationReviewPage.tsx`、`RetrievalEvalPage.tsx`、`AdminWikiImportPage.tsx`、`ContractClauseReviewPage.tsx`、`DocumentPreviewPage.tsx` | 原 `<h2>` / `<strong>` / `Title level=4/5` → 共享 `PageHeader`（唯一 h1，作用域内 20px/600 `#161B22`）；复用既有 i18n 键（**未改 i18n**） |
| R-03 | **去双留白** | 同上（除 `AdminWikiGraphPage`（canvas 模式外壳 padding 0 保留自身 24）、`ChatPage`/`WikiChatPage`（chat 模式外壳 padding 0 自持 24）） | 页面级 `padding:24` 去掉（外壳 `.workspaceScroll` 已 24 ⇒ 原 48 双留白） |
| R-04 | **V01 `/chat` 布局** | `ChatPage.tsx`、`components/chat/AiAppModeView.tsx` | 根容器 `height: calc(100vh - 160px)` → `height:100% + padding:24 + boxSizing:border-box`；标题行 `Title level=4` → `PageHeader`（actions=新对话/导出 PDF/术语词典） |

**路由未变（核对）**：`App.tsx` 路由表零改动；旧路径 `/chat`、`/documents`、`/wiki-chat`、`/admin/wiki-*`、`/admin/document-relations-review`、`/retrieval-evals`、`/contract-clauses`、`/preview` 全部保留；菜单持久化数据零改动（未写菜单表）。

**测试**（随代码提交）：`navSampleScope.test.tsx`（v35 登记/启用/命中 15 前缀/前批仍命中/`/home` 仍 v33/相似前缀不误命中；3 处旧断言按新口径更新）。

### 10.5 逐行核对表（真实路由 / 角色 / 开关 / 模板 / 旧收藏 / 重定向）

> 证据：`Harness/changes/2027-01-01-q4-c05-chat-knowledge/evidence/03-capture.json`（57 组实测）、`01-nav-snapshot.json`（导航接口）、`02-probes.json`（API）、`05-chat-layout.json`（聊天布局）；截图 `docs/nav/ui/shots/q4-c05/`（58 张）。真实浏览器 + 真实后端；**未 mock**。

| 行 | 路由 | 角色 / 开关 | 改后实测（v35 批次启用） | 结论 | 图证 |
|---|---|---|---|---|---|
| **V01** 智能问答 | `/chat` | admin / know；`item.chat` 可见 | h1「AIChatService」20px/600 `rgb(22,27,34)`、`pageHeaderCount=1`、`h2=[]`；5 档 `scrollWidth==clientWidth`；**输入栏不遮最后一条消息**：5 档 `lastMessage.bottom < inputPanel.y`（692/872/592/560/548 vs 806/986/706/674/662）、`scrolledToBottom=true` | **PASS** | `V01_chat_{1440x900,1920x1080,1280x800,1024x768,390x844}.png`、`V01_chat_390x844_menu.png`、`V01_chat_dark_1440x900.png`、`V01_chat_en_1440x900.png`、`05-chat-layout.json` |
| **V02** 首页 | `/home` | admin；`item.home` utility（v33 已覆盖） | 问候 h1 20px/600 `rgb(22,27,34)`；7 行指标/卡片；无横滚（1116/1596）；本轮未改（回归） | **PASS** | `V02_home_1440x900.png`、`V02_home_1920x1080.png` |
| **V17** 文档管理 | `/documents` | admin；`item.documents` 可见 | h1「文档中心」20px/600；20 行目录；4 Tab（文档目录/文档关联/语义检索/知识问答）；**分类/版本/状态/引用**列齐；上传弹窗（提示 Alert）、解析块抽屉（70 行）、知识问答引用卡（版本 + 位置） | **PASS** | `V17_documents_*.png`（1440/1920/1280/1024/390/dark/en）、`V17_documents_upload_modal_1440x900.png`、`V17_documents_parse_drawer_1440x900.png`、`V17_docqa_citations_1440x900.png` |
| **V18** 知识条目 | `/admin/wiki-pages` | admin；**存量隐藏**（`visible=false`，直达可渲染） | h1「知识条目」20px/600；4 行；无横滚 | **PASS（存量口径）** | `V18_wiki_pages_1440x900.png`、`.._1920x1080.png`、`.._dark/en` |
| **V19** 知识问答 | `/wiki-chat` | admin；`item.wikiChat` 可见 | h1「Wiki Chat」20px/600；`padding:24`；无横滚 | **PASS** | `V19_wiki_chat_1440x900.png`、`.._1920x1080.png`、`.._dark/en` |
| **V20** 知识分类管理 | `/admin/wiki-categories` | admin；`item.wikiCategories` 可见 | h1「Wiki 分类管理」20px/600 + 说明 toolbar；分类树；无横滚 | **PASS** | `V20_wiki_categories_1440x900.png`、`.._1920x1080.png` |
| **V21** 知识链接管理 | `/admin/wiki-links` | admin；`item.wikiLinks` 可见 | h1「Wiki ↔ Ontology 链接管理」20px/600；类/属性/指标；无横滚 | **PASS** | `V21_wiki_links_1440x900.png`、`.._1920x1080.png` |
| **V22** 知识图谱 | `/admin/wiki-graph` | admin；**存量隐藏**（直达可渲染） | h1「知识图谱」20px/600；隐藏/重算按钮入 actions；图谱空态 + 知识社区/图洞察；无横滚（canvas 模式保留自身 24） | **PASS（存量口径）** | `V22_wiki_graph_1440x900.png`、`.._1920x1080.png` |
| **V23** 文档关系复核 | `/admin/document-relations-review` | admin；`item.documentRelationReview` 可见 | h1「文档关联待复核」20px/600；10 行；无横滚 | **PASS** | `V23_document_relations_review_1440x900.png`、`.._1920x1080.png` |
| **V24** 检索评估 | `/retrieval-evals` | admin；**存量隐藏**（直达可渲染） | h1「检索评估」20px/600 + toolbar 对比提示 + actions；35 行；无横滚 | **PASS（存量口径）** | `V24_retrieval_evals_1440x900.png`、`.._1920x1080.png` |
| **V25** 冲突检测 | `/admin/wiki-conflicts` | 隐藏（存量 `visible=false`） | 导航不可见（不在 admin 50 叶 / 隐藏 20 码）；直达页渲染、**空结果** 0 行「没有符合条件的冲突」 | **PASS（不可见 + 直达）** | `hidden_V25_wiki_conflicts_direct_1440x900.png` |
| **V26** 结构化建议 | `/admin/wiki-suggestions` | 隐藏 | 导航不可见；直达页渲染、0 行「没有符合条件的建议」 | **PASS** | `hidden_V26_wiki_suggestions_direct_1440x900.png` |
| **V27** 覆盖度看板 | `/admin/wiki-coverage` | 隐藏 | 导航不可见；直达页渲染（528 格全部缺失，提示 4 条知识未挂业务对象） | **PASS** | `hidden_V27_wiki_coverage_direct_1440x900.png` |
| **V28** 知识导入 | `/admin/wiki-import` | admin；**存量隐藏**（直达可渲染） | h1「知识导入」20px/600；4 步 Steps + 3 任务行；无横滚 | **PASS（存量口径）** | `V28_wiki_import_1440x900.png`、`.._1920x1080.png` |
| **V29** 合同条款复核 | `/contract-clauses` | admin；`item.contractClauses` 可见 | h1「合同条款候选复核」20px/600；**空结果** 0 行（筛选/刷新在） | **PASS** | `V29_contract_clauses_1440x900.png`、`.._1920x1080.png`、`.._dark/en` |
| **V71** 答案与授权引用 | `/chat`（上下文） | admin + 合成会话 `q4c05-chat-001` | 回答卡 +「证据 · 制度条款」2 条：`采购与供应商控制程序.pdf 版本 17`（`1 · 供应商准入` / `2 · 合格供方管理`）+「打开」；显式降级 `REAL_RUN_FIELDS_MISSING`；无客户文本 | **PASS** | `V71_answer_citations_{1440x900,1920x1080,1280x800,1024x768,390x844}.png` |
| **V75** 已授权文档预览 | `/preview`（上下文） | admin + 合成会话 `q4c05-docqa-001` | 从 `/documents`「知识问答」引用点击 → 弹窗**实际路由 `/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001`**；h1「文档预览」；iframe 命中 `blk-0001`、高亮 1 处；直开 1440/1920 正常 | **PASS** | `V75_preview_from_test_doc_1440x900.png`、`V75_preview_1440x900.png`、`V75_preview_1920x1080.png`、`03-capture.json` → flows |

**逐项检查点实测**

| 检查点 | 实测 | 结论 |
|---|---|---|
| 聊天输入不遮最后一条消息 | `05-chat-layout.json`：5 档 `inputCoversLastMessage=false`、`scrolledToBottom=true` | **PASS** |
| 流式中止及重试无重复 | `chatStore` `streamGen` 代次锁 + `retryMessage` 原地重试；`v15_chat_01.test` 用例全过（257 + 242 用例集） | **PASS**（既有实现 + 用例） |
| 引用页码可定位 | 引用卡「第 N 页 · 章节名」+ 版本徽标；V71 证据 `1 · 供应商准入`；V75 `#blk-0001` 命中 | **PASS** |
| 切换版本及撤权后预览受控 | `/documents/SAMPLE-EVAL-001/preview?html=1&versionId=20` 200；`versionId=21` 404；`/documents/288/preview?html=1` admin 200 / know 403 / noauth 403；`q4c05_know` 读 `q4c05-chat-001` 403 | **PASS** |
| 文档上传 / 解析状态 | 上传弹窗 + 提示 Alert；解析块抽屉 70 行 | **PASS** |
| Wiki / 冲突 / 空结果 | V18 4 行；V20 分类树；V21 链接；V22 图谱空态；V25 冲突 0；V26 建议 0；V27 528 格全缺失；V29 0 行 | **PASS** |
| 角色 / 隐藏项 / 开关 | `q4c05_know` 7 叶；`q4c05_noauth` 0 叶「暂无授权菜单」；admin-only 接口 403；隐藏 20 码不在导航 | **PASS（按存量口径）** |
| 窄屏菜单 / 英文 / 暗色 | 390 `scrollWidth=390`、`V01_chat_390x844_menu` 菜单展开；英文 h1 英文；暗色作用域不生效（22px `rgb(241,245,249)`） | **PASS** |

### 10.6 冒烟结论

| 判据 | 结论 |
|---|---|
| 本轮 13 页面 + 2 上下文（V01/V02/V17–V29/V71/V75） | **PASS**（隐藏项 V25–V27 按不可见 + 直达证据；存量隐藏 V18/V22/V24/V28 直达核验） |
| 核心检查点（聊天输入不遮最后消息 / 流式中止及重试无重复 / 引用页码可定位 / 切换版本及撤权受控） | **PASS** |
| 文档上传 / 解析状态 / Wiki / 冲突 / 空结果 | **PASS**（冲突/合同条款/建议为空=真实数据 0 行，未伪造） |
| 模板（PageHeader 唯一 h1 20px/600 #161B22）、去双留白 | **PASS**（V17/V02 既有达标，只回归） |
| 开关 / 角色 / 隐藏项 / 旧路径 | **PASS**（按存量口径：可见叶 51 / 隐藏 20 / 7 个 C05 相关隐藏叶保持隐藏） |
| 窄屏菜单 / 英文 / 暗色 | **PASS** |
| 是否放行下一轮（U3 / C06） | **放行**（本轮核心无阻断；concerns §10.7 不阻断，责任在下游/D 线） |

### 10.7 待验 / 观察 / concerns（如实登记，不代签）

| # | 事项 | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | **存量隐藏与矩阵口径差**：`item.wikiPages`(V18)/`item.wikiGraph`(V22)/`item.retrievalEval`(V24)/`item.wikiImport`(V28) 在 5433 存量 `visible=false`（03 矩阵标「授权测试角色」而非隐藏）。按 05 规则按存量口径核验：导航不可见 + 直达页渲染；**未恢复/未放开隐藏菜单** | 存量数据口径（非本轮引入，同 C04 V09 先例） | D 线/D09 裁定；复验条件：若放开则导航可见 |
| C2 | 隐藏页 V25/V26/V27 未做模板对齐（仍 `<h2>` 无 PageHeader）；`/admin/wiki-graph` 保留自身 `padding:24`（canvas 模式外壳 padding 0，非双留白） | 本轮不做 | D04 裁定是否统一 |
| C3 | `/chat` 页标题 `AIChatService`（`pages.chat`）与侧栏叶标签「SI智脑」文案不同（存量 i18n + 菜单数据） | 存量口径（同 C04 C7 族） | 菜单数据/控制器 i18n 流程 |
| C4 | antd `Tabs.TabPane`（9 条）/ `Modal destroyOnClose`（2 条）弃用告警（既有） | 既有，未改 | 后续 UI 包统一清理 |
| C5 | 上轮 UI-06 的 V71/V75 BLOCKED 本轮用**脱敏合成会话**在专用库补取（非 mock、真实链路）；回答卡显式降级 `REAL_RUN_FIELDS_MISSING`（未调用真实 LLM，不伪装完整） | 已补取（隔离库） | 如需真实模型答案证据，另在获准模型/问题环境复拍 |
| C6 | 隔离库由 5433 只读克隆（`pg_dump --data-only`）后只写本包身份/合成会话；5433 零写入；本地 `.env` 补一换行（gitignore，不入库） | 纪律确认 | — |

### 10.8 回退点（任务书 §5：仅关闭当前批次范围，前批仍可用）

1. **最小回退（样式批次）**：编辑 `frontend/src/theme/navSampleScope.ts`，从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v35-chat-knowledge"` ⇒ 智能问答与企业知识路由立即回到旧壳变量（72/22/无透明分隔线）；`v31`–`v34` 前批不受影响。
2. **代码回退**：`git revert <feat(q4-c05) 提交 SHA>`（R-01～R-04 + 测试）。
3. **数据/菜单**：无菜单/库结构改动（未跑迁移/未写菜单表）；隔离库 `qa_metadata_test_q4c05` 可丢弃重建；共享栈 5433 零写入。
4. **回退后复核**：`cd frontend && npx tsc -b` 0；`npx vitest run src/tests/navSampleScope.test.tsx src/tests/ChatPage.test.tsx src/tests/DocumentPreviewPage.test.tsx src/pages/__tests__/AdminWikiPagesPage.test.tsx src/pages/__tests__/AdminWikiCategoriesPage.test.tsx src/pages/__tests__/WikiLinksPage.test.tsx src/tests/AdminWikiImportPage.test.tsx` 全过。

### 10.9 证据索引（第二轮）

| 类 | 路径 |
|---|---|
| 六件套 | `Harness/changes/2027-01-01-q4-c05-chat-knowledge/{baseline,design,tasks,verification,rollback,summary}.md` |
| 证据 JSON | `.../evidence/00-env-snapshot.json`、`01-nav-snapshot.json`、`02-probes.json`、`03-capture.json`、`04-shot-manifest.csv`、`05-chat-layout.json` |
| 截图（58 张） | `docs/nav/ui/shots/q4-c05/`（新目录；未改写任何既有截图） |
| 运行清单 | `docs/nav/ui/run-q4-c05.json` |
| 工具 | `.../tools/{q4c05_setup.py,q4c05_seed.py,q4c05_snapshot.py,q4c05_probe.py,q4c05_capture.mjs,q4c05_chat_layout.mjs,q4c05_run_stack.sh,q4c05_explore.mjs}` |
| 日志（脱敏） | `.../logs/{backend-8062-excerpt.log,frontend-5212.log,capture.log}` |

# UI-V14 · 七中心模板分批推广 · 第三轮（配置运维、安全与系统管理）

> 状态：**已执行（DONE_WITH_CONCERNS）** ｜ 责任：**Q4-C06**（U3，第三轮）｜ 日期：**2027-01-01**
> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C06_第三轮：配置运维、安全与系统管理.md`
> 上游：C05（v35 批次）/ C04（v34 批次）/ C03（v33）/ C02（批次机制）/ B09（菜单授权写入与权限）
> 下游：**D04（全站汇总）**｜ **本轮未通过不放行下一轮**：本轮 22 检查点全部通过；concerns 见 §11.7（不阻断放行，如实登记）
> 候选：基点 `ca2fcfe2`（= main）+ 本轮提交（`feat/q4-c06-config-ops-security`，SHA 见本轮 `summary.md` §3）
> 纪律：真实浏览器 + 真实后端 + 真实数据（**禁止 mock**）；不写 5433（只读 SELECT）；不改 `frontend/src/i18n/*.ts`；不改 `App.tsx` 路由表；不改菜单种子；不代签、不发布、不合并、不推 main、不开 PR

## 11. 第三轮分表（配置运维、安全与系统管理）

### 11.1 范围（任务书「本批路由及检查点」）

| 类别 | 路由（22 检查点） |
|---|---|
| 配置运维（V48–V61） | **V48** `/workflow/definitions`、**V49** `/workflow`、**V50** `/workflow/approvals`、**V51** `/datasource`、**V52** `/dictionaries`、**V53** `/admin/system-config`、**V54** `/models`、**V55** `/embeddings`、**V56** `/admin/tools`、**V57** `/graph`、**V58** `/vectors`、**V59** `/status`、**V60** `/usage`、**V61** `/ops-dashboard` |
| 安全与系统管理（V62–V68） | **V62** `/admin/audit`、**V63** `/admin/organizations`、**V64** `/admin/users`、**V65** `/admin/roles`、**V66** `/admin/menus`、**V67** `/profile`、**V68** `/change-password`（隐藏） |
| 上下文（V72） | **V72** 授权弹窗（`/admin/roles` 上下文） |

### 11.2 隔离环境（候选 + 0235；共享栈零写入）

| 项 | 值 | 证据 |
|---|---|---|
| 前端 | `http://127.0.0.1:5213`（vite dev，独占） | `logs/frontend-5213.log` |
| 后端 | `http://127.0.0.1:8063`（uvicorn；`GET /api/v1/health` → 200） | `evidence/00-env-snapshot.json` |
| 元数据库 | `localhost:5434/qa_metadata_test_q4c06`（**本包专用**；由 5433 存量 0235 只读克隆） | `evidence/00-env-snapshot.json` → `dedicated` |
| 迁移 / 表数 | **alembic 0235** / **187 表**（5433 的 6 张 `*_20260930` 历史备份表不复制） | `00-env-snapshot.json` |
| 端口独占 | 8063 / 5213（避共享 8000/5173、C04 8061/5211、C05 8062/5212） | `lsof` |
| 共享栈（**未触碰**） | 5433 `qa_metadata`（alembic 0235 / 193 表 / menu 125 / users 23 / roles 7） | `00-env-snapshot.json` → `shared5433ReadOnly`（只读 SELECT） |
| 开关 | `ENABLE_NAV_CENTERS=true`、`ENABLE_WORKFLOW=true`、`ENABLE_OPS_METRICS=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false` 等 | `tools/q4c06_run_stack.sh` |

**存量口径（硬要求）**：专用库复制自 5433 存量 0235（`menu_config` 125 行 / `visible=false` 22 = 20 item + 2 section / 7 中心 / 34 分组 / 71 item）。导航实测：`q4c06_admin` 有效叶去重 **50** + `utilities.item.home` 1；`q4c06_ops` **19** 叶；`q4c06_noauth` **0** 叶（「暂无授权菜单」）。**C06 相关 21 码中 `item.changePassword`(V68) 与 `item.opsDashboard`(V61) 存量为隐藏**（`visible=false`）⇒ 导航不可见 + 直达页核验（见 §11.7 C1）。证据：`01-nav-snapshot.json`、`02-probes.json`。

### 11.3 合成身份（口令只经环境变量 / 本机临时文件，**不落盘、不进产物**）

| 身份 | 角色 | 直授 | 用途 |
|---|---|---|---|
| `q4c06_admin` | admin | 超管旁路（50 叶 + home） | V48–V68/V72、暗色/英文、隐藏项直达、V72 授权弹窗 |
| `q4c06_ops` | user | C06 21 码直授（授权测试角色） | 角色边界：导航 19 叶；非 admin 调管理 API 403（V62–V67） |
| `q4c06_noauth` | user | 无授权 | 普通用户：导航 0 叶「暂无授权菜单」；直达管理入口无数据/被拒 |
| `q4c06_grantdemo`（合成角色） | — | 部分菜单授权（`item.workflowInstances` + `item.models`） | V72 授权弹窗父节点半选演示 |

> 合成角色仅存于隔离库（`tools/q4c06_setup.py`），不进共享 5433。V72 保存反馈实测对它有真实写入（隔离库内，随库丢弃）。

### 11.4 路由变更（本轮代码改动）

| # | 变更 | 文件 | 说明 |
|---|---|---|---|
| R-01 | **新增并启用样式批次 `v36-config-ops-security`** | `frontend/src/theme/navSampleScope.ts` | 登记 19 前缀（`/workflow`（覆盖 `/workflow/definitions`、`/workflow/approvals`）、`/datasource`、`/dictionaries`、`/admin/system-config`、`/models`、`/embeddings`、`/admin/tools`、`/graph`、`/vectors`、`/status`、`/usage`、`/ops-dashboard`、`/admin/audit`、`/admin/organizations`、`/admin/users`、`/admin/roles`、`/admin/menus`、`/profile`、`/change-password`）。**回退 = 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除该 id** |
| R-02 | **模板对齐（PageHeader，唯一 h1）** 17 页 | `WorkflowDefinitionsPage.tsx`、`WorkflowInstancesPage.tsx`、`WorkflowApprovalsPage.tsx`、`DictionaryConfigPage.tsx`、`AdminSystemConfigPage.tsx`、`ModelConfigPage.tsx`、`EmbeddingProvidersPage.tsx`、`AdminToolsPage.tsx`、`Neo4jGraphPage.tsx`、`MilvusVectorsPage.tsx`、`ServiceStatusPage.tsx`、`UsagePage.tsx`、`OpsDashboardPage.tsx`、`AdminOrganizationsPage.tsx`、`AdminUsersPage.tsx`、`ProfilePage.tsx`、`ChangePasswordPage.tsx` | 原 `<h2>` / `Title level=4` / 无标题 / Card 标题 → 共享 `PageHeader`（唯一 h1，作用域内 20px/600 `#161B22`）；**全部复用既有 i18n 键（未改 i18n）** |
| R-03 | **去双留白** 8 页 | 同上（V48/V49/V50/V52/V53/V56/V63/V64） | 去掉页面级 `padding:24`（外壳 `.workspaceScroll` 已 24） |
| R-04 | **布局修复** | `AdminUsersPage.tsx`（列宽显式化 + `scroll.x`，修 1440 溢出）；`AdminMenusPage.tsx`（中心预览 `Radio.Group` 换行，修 390 溢出）；`OrganizationTree.tsx` / `MenuTree.tsx`（`maxHeight:60vh; overflow:auto` 树滚动容器） | 详见 §11.4.1 |
| R-05 | **V62 审计 500 修复** | `backend/app/domain/schemas.py`（`AuditLogRead.entity_id: int \| None = None`）、`frontend/src/types/audit.ts`（`number \| null`）、`AdminAuditPage.tsx`（null 显示 `—`） | 存量 `audit_log` 有 219 行 `entity_id IS NULL` ⇒ 原 `int` 必填导致整响应 500 |

**路由未变（核对）**：`App.tsx` 路由表零改动；旧路径全部保留；菜单持久化数据零改动（未写菜单表）；未知路由 `*` 仍重定向着陆页（实测 `/no-such-q4c06-route` → `/home`）；旧收藏保留（`GET /home/favorites` → 200 `["item.home","item.chat","item.documents"]`）。

#### 11.4.1 核心检查点对应修复（实测）

| 检查点 | 实测 |
|---|---|
| 图表缩放 | `06-chart-resize.json`：同一页面实例（不刷新）1440→1280→1024→390，V60 两个 canvas 宽 `592→499→487→169` / `412→345→337→110`，`horizontalOverflow=false`（echarts `autoResize` 默认 true） |
| 表头分页 / 防溢出 | V62 `scroll.x=930`、V51 `scroll.x=1360`、V64 `scroll.x=1210`（修 1440 溢出）、V66 390 换行（修 390 溢出）；五档视口全部 `scrollWidth==clientWidth` |
| 权限半选 | `flows.V72_grant_modal_1440`：`checkboxCount=103`、`indeterminate=3`、`checked=2`；树滚动 `overflowY=auto` `maxHeight=450px` `scrollHeight=2884 > clientHeight=450` `canScroll=true`；`containsRealAccount=false`（无真实账号）；保存反馈 toast「授权已保存」且弹窗关闭 |
| 审计过滤 | V62 筛选（实体类型/动作/日期时间范围/操作人/更多筛选/重置）+ 分页；400/1024/390 无横滚；展开行详情 `preCount=1`（`变更后: { "jti": ... }`）；非 admin `GET /audit*` 403 |
| 个人资料 / 密码表单 | V67/V68 在 1440/1920/1024/390 均 `overflow=false`；V68 三个 `input[type=password]` |
| 普通用户不可访问管理入口 | `q4c06_noauth` 导航 0 叶（「暂无授权菜单」）；直达 `/admin/users|audit|menus` 无数据/被拒；`q4c06_ops` 非 admin 调 `/audit`、`/users`、`/roles`、`/organizations`、`/menu-config/*` 一律 **403**，`/ops-dashboard/summary` 403（顶部「需要管理员权限」） |
| 日志和错误不显示秘密 | API 响应 `secretHits=[]`；`sensitiveFieldScan` 全空（无 `password`/`api_key`/`secret` 字段）；数据源测试连接失败不回显口令（`passwordInResponse=false`，后端日志 0 命中）；87 组页面 `bodyContainsSecret=false`；证据+截图 197 文件全量扫描口令/密文 0 命中 |

**测试**（随代码提交）：`navSampleScope.test.tsx` 新增 v36 段（登记/启用/21 路由命中/前批仍命中/相似前缀不误命中）；4 处旧断言（`/datasource`、`/admin/audit`、`/admin/menus` 仍 `null`）按本轮启用 v36 更新为新口径（改以 `*-other` 断言不误命中），未删弱任何既有断言。

### 11.5 逐行核对表（真实路由 / 角色 / 开关 / 模板 / 旧收藏 / 重定向）

> 证据：`Harness/changes/2027-01-01-q4-c06-config-ops-security/evidence/03-capture.json`（87 组实测）、`01-nav-snapshot.json`、`02-probes.json`、`06-chart-resize.json`、`07-audit-favorites-redirect.json`；截图 `docs/nav/ui/shots/q4-c06/`（改后 90 张 + 改前 82 张）。真实浏览器 + 真实后端；**未 mock**。

| 行 | 路由 | 角色 / 开关 | 改后实测 | 结论 | 图证 |
|---|---|---|---|---|---|
| **V48** 流程定义 | `/workflow/definitions` | admin；`ENABLE_WORKFLOW=true`；`item.workflowDefinitions` 可见 | h1「工作流定义」20px/600 `rgb(22,27,34)`、`pageHeaderCount=1`、`h2=[]`；1 行（真实数据）；无横滚；英文标题本地化 | **PASS** | `V48_workflow_definitions_{1440x900,1920x1080}.png`、`_en_1440x900.png` |
| **V49** 流程实例 | `/workflow` | admin；`item.workflowInstances` 可见 | h1「工作流实例」20px/600；20 行；无横滚 | **PASS** | `V49_workflow_instances_{1440x900,1920x1080}.png` |
| **V50** 流程审批 | `/workflow/approvals` | admin；`item.workflowApprovals` 可见 | h1「我的待办审批」20px/600；0 行（真实无待办）；无横滚 | **PASS** | `V50_workflow_approvals_{1440x900,1920x1080}.png` |
| **V51** 数据源管理 | `/datasource` | admin（ops 同见 8 行）；`item.datasource` 可见 | h1「数据源管理」20px/600；8 行；**5 档视口**（1440/1920/1280/1024/390）无横滚；暗色/英文正常；无口令/密钥 | **PASS** | `V51_datasource_*.png`（1440/1920/1280/1024/390 + dark + en + 390_menu） |
| **V52** 字典管理 | `/dictionaries` | admin；`item.dictionaryConfig` 可见 | h1「字典配置」20px/600；12 行；无横滚 | **PASS** | `V52_dictionaries_{1440x900,1920x1080}.png` |
| **V53** 系统参数 | `/admin/system-config` | admin；`item.adminSystemConfig` 可见 | h1「系统参数」20px/600；20 行；无横滚；表格 `scroll.x` 本地滚动 | **PASS** | `V53_admin_system_config_{1440x900,1920x1080}.png` |
| **V54** 模型管理 | `/models` | admin；`item.models` 可见 | h1「模型配置管理」20px/600；7 行；暗色正常；无横滚；`apiEndpoint` 无凭据 | **PASS** | `V54_models_{1440x900,1920x1080}.png`、`_dark_1440x900.png` |
| **V55** Embedding 服务管理 | `/embeddings` | admin；`item.embeddings` 可见 | h1「Embedding 服务管理」20px/600；3 行；无横滚 | **PASS** | `V55_embeddings_{1440x900,1920x1080}.png` |
| **V56** 工具管理 | `/admin/tools` | admin；`item.adminTools` 可见 | h1「工具配置管理」20px/600；17 行；无横滚 | **PASS** | `V56_admin_tools_{1440x900,1920x1080}.png` |
| **V57** Neo4j 图库 | `/graph` | admin；`item.graph` 可见；Neo4j 测试实例空库 | h1「Neo4j 图库」20px/600；0 行（真实空库，未伪造）；无横滚 | **PASS** | `V57_graph_{1440x900,1920x1080}.png` |
| **V58** Milvus 向量库 | `/vectors` | admin；`item.vectors` 可见 | h1「Milvus 向量库」20px/600；分页 20 行（共 10229）；无横滚 | **PASS** | `V58_vectors_{1440x900,1920x1080}.png` |
| **V59** 服务状态 | `/status` | admin；`item.status` 可见 | h1「服务状态」20px/600；13 行（PG/Neo4j/Milvus/Embedding 端点脱敏：`qa_user:***@…`）；暗色正常；无横滚 | **PASS** | `V59_status_{1440x900,1920x1080}.png`、`_dark_1440x900.png` |
| **V60** 用量看板 | `/usage` | admin；`item.usage` 可见 | h1「用量看板」20px/600；30 行；图表随视口缩放（592→169）；暗色正常；无横滚 | **PASS** | `V60_usage_{1440x900,1920x1080}.png`、`V60_usage_chart_*.png`、`_dark`、`06-chart-resize.json` |
| **V61** 运行看板 | `/ops-dashboard` | admin；**存量隐藏**（`visible=false`，直达可渲染）；`ENABLE_OPS_METRICS=true` | h1「运行看板」20px/600；30 行；导航不可见 + 直达页渲染；非 admin 403「需要管理员权限」 | **PASS（存量口径）** | `V61_ops_dashboard_{1440x900,1920x1080}.png`、`hidden_V61_ops_dashboard_direct_1440x900.png`、`role_ops_ops_dashboard_403_1440x900.png` |
| **V62** 审计安全 | `/admin/audit` | admin；`item.adminAudit` 可见 | h1「审计日志」20px/600；**20 行（修 500 后真实加载）**；筛选齐全、分页、无横滚（1440/1920/1280/1024/390）；展开行详情完整（`preCount=1`）；非 admin 403 | **PASS** | `V62_admin_audit_*.png`（5 档 + dark + en）、`V62_admin_audit_detail_1440x900.png`、`role_ops_audit_403_1440x900.png` |
| **V63** 组织管理 | `/admin/organizations` | admin；`item.adminOrganizations` 可见 | h1「组织管理」20px/600；树形视图 + 列表视图 Tab；树 `maxHeight:60vh; overflow:auto`；无横滚 | **PASS** | `V63_admin_organizations_{1440x900,1920x1080}.png` |
| **V64** 用户管理 | `/admin/users` | admin；`item.adminUsers` 可见 | h1「用户管理」20px/600；20 行；**1440 溢出修复**（1129/1116 → 1116/1116）；暗色/英文正常 | **PASS** | `V64_admin_users_{1440x900,1920x1080}.png`、`_dark`、`_en` |
| **V65** 角色管理 | `/admin/roles` | admin；`item.adminRoles` 可见 | h1「角色管理」20px/600；8 行（含合成半选角色）；暗色/英文正常；无横滚 | **PASS** | `V65_admin_roles_{1440x900,1920x1080}.png`、`_dark`、`_en` |
| **V66** 菜单管理 | `/admin/menus` | admin；`item.adminMenus` 可见 | h1「菜单管理」20px/600；树/列表 Tab；**390 溢出修复**（452/390 → 390/390）；1280/1024 无横滚；暗色正常 | **PASS** | `V66_admin_menus_*.png`（5 档 + dark + 390_menu） |
| **V67** 个人信息 | `/profile` | admin；`item.profile` 可见 | h1「个人信息」20px/600；Card 表单无溢出（1440/1920/1024/390）；英文 `Profile` | **PASS** | `V67_profile_{1440x900,1920x1080}.png`、`V67_profile_form_{1024x768,390x844}.png`、`_en_1440x900.png` |
| **V68** 修改密码 | `/change-password` | **隐藏**（`visible=false`，验证不可见 + 直达） | 导航无该叶；直达页 h1「修改密码」20px/600；3 个密码框；无溢出（1440/1920/1024/390）；英文 `Change Password` | **PASS（隐藏项 + 直达）** | `V68_change_password_{1440x900,1920x1080}.png`、`hidden_V68_change_password_direct_1440x900.png`、`V68_change_password_form_{1024x768,390x844}.png` |
| **V72** 授权弹窗 | `/admin/roles`（上下文） | admin；合成角色 `q4c06_grantdemo` 部分授权 | 弹窗标题「菜单授权: Q4-C06 授权半选验证」；`indeterminate=3`、`checked=2`（半选生效）；树可滚动（2884 > 450）；**不暴露真实账号**（`containsRealAccount=false`）；保存 toast「授权已保存」 | **PASS** | `V72_grant_modal_1440x900.png`、`V72_grant_modal_1920x1080.png`、`V72_grant_saved_1440x900.png` |

**逐项检查点实测**

| 检查点 | 实测 | 结论 |
|---|---|---|
| 连接信息脱敏 | 响应无 `password`/`api_key`/`secret` 字段；`/system/status` 端点脱敏（`qa_user:***@`）；数据源测试连接失败无口令回显；表单密码/密钥 `input[type=password]` | **PASS** |
| 长参数和图表不撑破布局 | 长文本列 ellipsis + 表格 `scroll.x`；V60 图表随视口缩放；全部视口 `horizontalOverflow=false` | **PASS** |
| 筛选与时间清楚 | V62 常用筛选 + 日期时间范围 + 更多筛选 + 重置；时间列 `toLocaleString`；5 档无横滚 | **PASS** |
| 审计详情完整且无越权 | 展开行渲染 `beforeJson/afterJson`（`preCount=1`）；非 admin `GET /audit*` 403 | **PASS** |
| 授权半选、禁用、保存反馈清楚，树可滚动 | 半选 `indeterminate=3`；内置角色删除按钮 disabled；保存 toast「授权已保存」；授权树 `canScroll=true` + 组织树/菜单树滚动容器 | **PASS** |
| 普通用户不可访问管理入口 | 导航 0 叶；直达 `/admin/*` 无数据/被拒；非 admin 管理 API 403 | **PASS** |
| 日志和错误不显示秘密 | 探针/页面/日志/证据全量扫描 0 命中 | **PASS** |
| 隐藏/下线项不可见证据 | `changePasswordInNav=false`、`opsDashboardInNav=false`；直达页截图 `hidden_*` | **PASS** |
| 窄屏 / 英文 / 暗色 | 390 菜单可展开（V51/V62/V66）；英文 h1 本地化；暗色作用域不生效（22px `rgb(241,245,249)`）且页面正常 | **PASS** |

### 11.6 冒烟结论

| 判据 | 结论 |
|---|---|
| 本轮 22 检查点（V48–V68 共 21 页 + V72 上下文） | **PASS**（V61/V68 按存量隐藏口径：不可见 + 直达；V57 空库为真实数据） |
| 核心检查点（图表缩放 / 表头分页 / 权限半选 / 审计过滤 / 表单不溢出） | **PASS** |
| 连接信息脱敏；普通用户不可访问管理入口；日志/错误不显示秘密 | **PASS**（负面用例全部通过） |
| 模板（PageHeader 唯一 h1 20px/600 #161B22）、去双留白 | **PASS**（V51/V62/V65/V66 既有达标，只回归） |
| 开关 / 角色 / 隐藏项 / 旧路径 / 旧收藏 / 重定向 | **PASS**（按存量口径：可见叶 50 + home、ops 19、noauth 0；V61/V68 保持隐藏） |
| 窄屏菜单 / 英文 / 暗色 | **PASS** |
| 是否放行下一轮（U4 / D04） | **放行**（本轮核心无阻断；concerns §11.7 不阻断，责任在下游/D 线） |

### 11.7 待验 / 观察 / concerns（如实登记，不代签）

| # | 事项 | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | **存量隐藏与矩阵口径差**：`item.opsDashboard`(V61) 在 5433 存量 `visible=false`（03 矩阵标「授权测试角色」而非隐藏）；`item.changePassword`(V68) 矩阵明确隐藏，存量一致 | 存量数据口径（非本轮引入，同 C04/C05 先例） | D 线/D09 裁定；若放开则导航可见 |
| C2 | **V62 审计 500 根因在存量数据+必填 schema**：`audit_log.entity_id` 列可空（219 行 NULL，如 `research_checkpoint`），原 `AuditLogRead.entity_id: int` 必填 ⇒ 分页窗口覆盖 NULL 行即整响应 500。本轮已最小修（`int \| None = None` + 前端 `—`） | 已修（最小后端口径变更） | B 线复核；如担心响应契约变更，可改回并用 DB 清洗 NULL 别名（不推荐） |
| C3 | **开发模式 SQLAlchemy `echo` 会把绑定参数写进日志**（`database.py: echo=not settings.isProduction`）—— 启动 seed 时 `users.password_hash` 的 bcrypt 哈希曾进日志（证据摘录已脱敏）。**生产（APP_ENV=production）echo 关闭**；业务请求口令/密钥不入日志（0 命中） | 既有 dev-only 行为 | 若要 dev 也脱敏：另开小包在 `echo` 下过滤 parameters；本轮不动 |
| C4 | `q4c06_ops` 有菜单叶（如 `/admin/roles`）但后端 admin-only ⇒ 页面渲染空表/403 提示（既有设计，非本轮引入） | 既有权限模型 | B 线复核；不改权限语义 |
| C5 | 5 个页面仍是硬编码分页白名单欠账（V63/V64/V56/V54/V55：`pagination={{ pageSize: N }}`，`useTablePagination` 未接） | 既有 | 后续 UI 包统一迁移（本轮不扩大改动面） |
| C6 | 本地 `backend/.env`（gitignore，不入库）：`NEO4J_URI` 内嵌凭据导致 Neo4j driver 报错（已改 `bolt://localhost:7688` + `NEO4J_USER/PASSWORD`）；`ORACLE_ZJTH_PASSWORD` 与 `TEST_DATABASE_URL` 粘连行（已拆分，同 C05 C7 先例） | 本地环境修复 | — |
| C7 | 基线改前有 168 条 console error（162 console + 6 pageerror），改后 70（64 + 6）：全部来自 `q4c06_ops`/`q4c06_noauth` 负面用例的 403 + 既有 antd 静态 `message` 警告；**admin 正常页 0 错误** | 负面用例预期 | 已归因，不阻断 |
| C8 | V57 图库为空（Neo4j 测试实例无节点）为真实数据；V50 待办 0 行、V65 含合成角色 | 隔离库数据口径 | 如需非空图证据，另环境复拍 |

### 11.8 回退点（任务书 §5：仅关闭当前批次范围，前批仍可用）

1. **最小回退（样式批次）**：编辑 `frontend/src/theme/navSampleScope.ts`，从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v36-config-ops-security"` ⇒ 配置运维/安全/系统管理路由立即回到旧壳变量（72/22/默认分隔线）；`v31`–`v35` 前批不受影响。
2. **代码回退**：`git revert <feat(q4-c06) SHA>`（R-01～R-04 + 测试）；`git revert <fix(q4-c06) SHA>`（R-05 后端空 entity_id + 前端 `—`，可独立回退）。
3. **数据/菜单**：无菜单/库结构改动（未跑迁移/未写菜单表）；隔离库 `qa_metadata_test_q4c06` 可丢弃重建；共享栈 5433 零写入。
4. **回退后复核**：`cd frontend && npx tsc -b` 0；`npx vitest run`（32 文件 289 用例）全过（v36 段用例随回退同步移除）。

### 11.9 证据索引（第三轮）

| 类 | 路径 |
|---|---|
| 六件套 | `Harness/changes/2027-01-01-q4-c06-config-ops-security/{baseline,design,tasks,verification,rollback,summary}.md` |
| 证据 JSON | `.../evidence/00-env-snapshot.json`、`01-nav-snapshot.json`、`02-probes.json`、`03-capture.json`、`03-capture-before.json`、`04-shot-manifest.csv`、`04-shot-manifest-before.csv`、`06-chart-resize.json`、`07-audit-favorites-redirect.json` |
| 截图（改后 90 张 + 改前 82 张） | `docs/nav/ui/shots/q4-c06/`（新目录；未改写任何既有截图；`before_*` 为改前基线） |
| 运行清单 | `docs/nav/ui/run-q4-c06.json` |
| 工具 | `.../tools/{q4c06_setup.py,q4c06_run_stack.sh,q4c06_snapshot.py,q4c06_probe.py,q4c06_capture.mjs,q4c06_resize_check.mjs,q4c06_extra_checks.mjs,q4c06_manifest.py}` |
| 日志（脱敏） | `.../logs/{backend-8063-excerpt.log,frontend-5213.log,capture.log}` |
