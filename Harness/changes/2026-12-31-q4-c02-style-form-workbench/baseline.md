# Q4-C02 · 共用样式、表单与对象工作台 · baseline（基线与差异清单）

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C02_共用样式、表单与对象工作台.md`
> 分支 `feat/q4-c02-style-form-workbench` ｜ 基点 `7d521874`（= main，第四批 W0 全量已合入）
> 候选环境：本 worktree `backend/.env` → PG `localhost:5434/qa_metadata_test_q4c02`（**本包专用库**，alembic `0235`）
> 共享栈（**只读、禁写**）：5433 `qa_metadata` / 8000 backend / 5173 frontend
> 日期 2026-12-31 ｜ **本包不代签、不发布、不合并、不推 main、不开 PR**

---

## 0. 一句话基线

**以 V31 样板（`/business-objects`）为准的「按差异开发」**：
本包只登记并补齐**样板与其它页面之间的差异**，样板已正确的部分（通栏 64px / 一级 #B8CBE0 /
二级 18px·16px·#2563C5 / 工作区标题 20px·600·#161B22 / 卡片 16px·14px·13px·#21966A /
DEV-07 双视角一组 / DEV-18 只读无建模入口 …）**一律不重做**。

三块差异面：**共用样式**（三态）、**表单**（字段/校验/错误提示/输入态重置）、**对象工作台**。

---

## 1. 上游输入（W0 · 本包的既有事实，不重复核销）

| 来源 | 结论 | 本包处置 |
|---|---|---|
| Q4-D02（`84167252`，`Harness/changes/2026-12-31-q4-d02-signoff-baseline/`） | **G1 签认属实**（签认单 §6，2026-12-30）⇒ **样板版本锁定**；UI-V14 开启；C01-g（分组首排 274px）暂时保持 | 直接引用，不重签 |
| Q4-D02 · **DRIFT-Q4D02-02（存量口径，硬要求）** | `03_七中心路由与验收矩阵.csv` 的「静态隐藏」按**基线**标 **7** 码；**5433 存量实测有效隐藏 20 个叶、可见叶 51**（非基线 7/61）。基线 7 码中 6 码存量也隐藏；**`item.procurementBindings` 反向**（基线隐藏、存量可见）。额外隐藏 14 码：`item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` / `item.kpiGovernance` / `item.opsDashboard` / `item.reports` / `item.researchCompare` / `item.researchSession` / `item.retrievalEval` / `item.supplier360` / `item.supplierRisk` / `item.wikiGraph` / `item.wikiImport` / `item.wikiPages` | **本包现场核验一律按存量口径**（可见 51 / 隐藏 20），**不得**按 03 表基线 7/61 推导差异，否则得出假差异。与 Q4-C07「17 隐藏」口径**差 3 码**（统计范围不同）⇒ 归 **Q4-D09** 存量口径待对账，本包只记录 |
| Q4-D02 · **DEF-Q4D02-01** | `docs/nav/tools/verify_nav_baseline.py` 在 HEAD **exit 1**（`KeyError: 'SECTIONS'`，#349 NAV-07 改名 `LEGACY_SECTIONS` 所致） | **只出建议、不改该工具**（NAV-01 / 批次末基线包主责）。本包用只读替代 |
| Q4-C07（`6fb6b3ee`） | 双视角覆盖 8 身份；同资产 `SUPPLIER` 620 字段逐行读数一致（唯一差异 `editable`）；采购五场景 ①–⑤ 全部有实测回执；平台无采购/只读/业务签核角色；**待到货 422 = fail-closed 正确拒绝**（源表无行状态列），**不是缺陷** | 直接引用；不把 fail-closed 记成缺陷 |
| 共享栈现状 | alembic `0235`、193 表、`business_object` 10 行、`semantic_release` 9 行、`business_object_release_publication` **0 行**、`published_release_id` 全空 ⇒ 10 个对象 `publishStatus` 全「未知」 | 本包只读 |
| `frontend/src/i18n/*.ts` | **控制器专属，本包不得改**；C01 的 9 个中英文键已在 `zh-CN.ts` 的 `businessObject` 下按嵌套结构实现 | 本包**只做运行回归**；新文案一律**复用既有键** |
| 不得改（他人主责 / 共用 SSOT） | `docs/nav/evidence/UI-V15.md`、`UI-V15-G1-签认单.md`、`NAV-R07.md`、`02_四线派单与交付台账.csv`、`docs/nav/tools/verify_nav_baseline.py`、`.github/workflows/`、CI 基线文件 | 本包**只出结论与建议**，不落笔 |

---

## 2. 判据口径（"共用样式"到底是什么）

以 `frontend/src/theme/navSampleScope.ts` 为唯一事实源，共用样式 = **三层**：

| 层 | 内容 | 事实源 |
|---|---|---|
| **L1 外壳** | 通栏 `--header-height` / `--topbar-divider-color`、一级 `--nav-rail-text`、二级 `--nav-panel-title-color` / `--nav-panel-title-font-size` / `--nav-group-font-size` / `--nav-text-active` | `components/layout/centers.module.css`（新壳）+ `components/layout/layout.module.css`（旧壳） |
| **L2 页头** | `--page-title-font-size` / `--page-title-color` | `components/layout/pageHeader.module.css`（**仅 `PageHeader` 组件消费**） |
| **L3 卡片** | `--card-name-font-size` / `--card-name-color` / `--card-body-font-size` / `--card-aux-font-size` / `--nav-published-color` | `pages/business-object/BusinessObjectCardGrid.module.css`（**仅样板卡片栅格消费**） |

**实测消费者**（`grep -rl -- "var(--xxx"`，排除测试目录）：

| 变量 | 消费文件数 | 消费方 |
|---|---|---|
| `--header-height` / `--topbar-divider-color` / `--nav-rail-text` / `--nav-text-active` | 各 2 | `centers.module.css` + `layout.module.css` |
| `--nav-panel-title-color` / `--nav-panel-title-font-size` | 各 1 | `centers.module.css` |
| `--nav-group-font-size` | 1 | `layout.module.css` |
| `--page-title-font-size` / `--page-title-color` | 1 | `pageHeader.module.css` |
| `--card-*` / `--nav-published-color` | 1 | `BusinessObjectCardGrid.module.css` |

⇒ **结论**：共用样式目前只有「外壳层」是全站共享；**页头层与卡片层只被样板页消费**。
「哪些页面还没用上共用样式」的真实答案就在这两层。

### 2.0 ⚠️ CSS Modules 作用域分裂（既有教训，本包判作用域的唯一依据）

`components/layout/centers.module.css` 与 `components/layout/layout.module.css` **各有一条 `.topBar`**（CSS Modules 作用域独立）
⇒ **改一处 ≠ 样板生效**。
判「样板作用域是否生效」**只能看作用域专属变量**：`--topbar-divider-color` / `--nav-panel-title-color` / `--card-name-color` 等；
`--header-height` / `--page-title-font-size` / `--nav-text-active` 是**全局 token**，任何路由上都有值，**不能**作为生效判据。

---

## 3. 共用样式差异（三态：已用 / 未用 / 用了但不一致）

> 判定单元 = **路由（03 表 76 场景）**。三态定义：
> - **已用** = 该路由同时命中「外壳层」+ 至少一层内容层（`PageHeader` 或样板卡片栅格），且取值为样板标准值；
> - **未用** = 该路由**不含**任何共用样式消费点（自己的 `<h2>`/`<Typography.Title>`/自有卡片）；
> - **用了但不一致** = 命中了共用样式消费点，但**取值/结构与样板不一致**（如标题非 `PageHeader`、卡片非 `CardSurface`、自带 `padding: 24`）。

### 3.1 已用（且与样板一致）

| 路由 | 依据 |
|---|---|
| `/business-objects`（V31 样板，03 表 V31） | `PageHeader`（`pages/BusinessObjectPage.tsx:574`）+ `BusinessObjectCardGrid`（`:685`）+ `BusinessObjectToolbar`（`:610`）+ `BusinessObjectFormModal`（`:734`）；命中批次 `v31-business-objects` ⇒ L1+L2+L3 全中 |
| `/business-objects/:code`（V73 上下文） | 命中同批次（L1 中），**L2/L3 未用**（工作台详情自有 `<h2>`）⇒ 见 3.3 |

### 3.2 未用（该路由自身不走共用内容层）

**关键计数口径**：`PageHeader` 全仓仅 **7 个页面**在用（`AdminMenusPage` / `DatasourcePage` / `AdminRolesPage` / `DocumentsPage` / `BusinessObjectPage` / `AgentTaskPage` / `AdminAuditPage`）；
`CardSurface` 仅 **3 个页面**（`DocumentsPage` / `BusinessObjectPage` / `ApplicationDirectoryPage`）在用。
⇒ **68 个菜单码里，绝大多数页面标题是裸 `<h2>` / `<Typography.Title>`（全仓 60+ 处）**，不吃 `--page-title-*` ⇒ 标题字号 22px、标题色随 antd 默认 ⇒ **与样板不一致**。

按中心统计（三态见 §3.4 表）：

| 中心 | 路由数 | 典型「未用」表现 |
|---|---|---|
| 智能问答 | V01–V02 | `/chat` `/home` 自有标题与自有输入区 |
| 应用 | V03–V16、V69–V70 | `/admin/ai-applications:227` `Typography.Title level=3`；`/procurement/*` 裸 `<h2>` |
| 企业知识 | V17–V29、V75 | `/admin/wiki-*` 裸 `<h2>`（`AdminWikiPagesPage:535`、`AdminWikiCategoriesPage:262`、`AdminWikiGraphPage:166`…）；`/documents` **已用** `PageHeader`+`CardSurface` |
| 数据 | V30–V47、V73–V74 | `/data-domains:176`、`:kpi-governance:153`、`:semantic-release:350`、`:ontology` 等裸 `<h2>`；**V31 已用** |
| 配置运维 | V48–V61 | `:workflow/definitions:340`、`:workflow:260`、`:workflow/approvals:180` 裸 `<h2>`；**`/datasource` 已用** `PageHeader` |
| 安全 | V62 | **`/admin/audit` 已用** `PageHeader`（+ 自有筛选表单） |
| 系统管理 | V63–V68、V72 | `:admin/users:434` `Typography.Title level=5`、`:admin/wiki-*` 等；**`/admin/roles`、`/admin/menus` 已用** `PageHeader` |

### 3.3 用了但不一致

| # | 路由 | 不一致点 | 依据 |
|---|---|---|---|
| **S-1** | `/business-objects/:code`（对象工作台**详情**） | 命中样板批次 ⇒ L1 生效，但**标题是裸 `<h2>`**（`pages/object-workbench/ObjectWorkbenchIntro.tsx:101`）⇒ L2 未生效 ⇒ 标题不是 20px/600/#161B22；且页面**自带 `padding: 24`**（`ObjectWorkbenchPage.tsx:416`），与 `PageHeader.tsx:11`「页面根节点不得再叠加自身 padding」相悖 |
| **S-2** | `/object-workbench`（对象工作台**列表**，V34） | 裸 `<h2>`（`ObjectWorkbenchListPage.tsx:96`）+ 自带 `padding: 24`（`:85`）+ 自绘 antd `Card` 栅格（`:175`，非 `CardSurface`）+ 自绘工具条（无域/状态/分组筛选）⇒ **L1/L2/L3 全未用** |
| **S-3** | `/admin/audit`（V62，安全） | `PageHeader` 已用，但**筛选区与详情自绘**，与样板「宽搜索占剩余宽度 / 筛选不换行」不一致；审计详情无越权（03 表检查重点） |
| **S-4** | `/admin/roles`（V65/V72） | `PageHeader` 已用；**授权弹窗**（V72）用页内 `Alert`/`Checkbox` 自绘，非共用表单外壳 |
| **S-5** | `/documents`（V17，企业知识） | `PageHeader` + `CardSurface` 已用，但**文档新建/编辑弹窗**（`DocumentsPage.tsx:1018`）无样板级「阻塞项前置 / 字段级 tooltip+extra / 分组标题」 |

### 3.4 三态计数（本包口径：按 03 表 76 场景逐条归类）

| 三态 | 条数 | 说明 |
|---|---|---|
| **已用** | **7** | V31（`/business-objects`）、V17（`/documents`）、V51（`/datasource`）、V62（`/admin/audit`）、V65（`/admin/roles`）、V66（`/admin/menus`）、V14（`/agent-tasks`） |
| **未用** | **67** | 走自定义标题/自有栅格/自有工具条的路由 |
| **用了但不一致** | **2**（S-1、S-2，对象工作台详情/列表） | S-3/S-4/S-5 为**局部**不一致（弹窗/筛选区），不单列为路由级不一致，但记入 §5 差异清单 |
| 合计 | **76** | 与 03 表 76 场景对齐（68 菜单码 + 8 上下文） |

> ⚠️ **计数口径声明**：本表的「已用/未用」是**路由级**归类；**S-3/S-4/S-5** 属路由内局部不一致，
> 已单列于 §5 差异清单（D-06/D-07/D-08），**不重复计入 3.4 的「用了但不一致」**。
> 若按「局部差异条目」计，「用了但不一致」为 **5 条**（S-1…S-5）。

### 3.5 本包**只改**哪几处（不动样板已正确的部分）

| 优先级 | 差异 | 本包是否改 | 理由 |
|---|---|---|---|
| S-1/S-2 | 对象工作台标题未走共用页头 | **改** | §2.3 明确要求工作台对齐样板；且它是「数据」中心、与样板同族 |
| 其它 65 条未用 | 其它六中心 | **不改** | 属 C04/C05/C06 的分轮推广范围（U1/U2/U3）；本包按「按差异开发」只登记 |
| 样板自身 | 样板页样式 | **不改** | G1 已签认、DEV-01…DEV-20 全部闭合 |

---

## 4. 表单差异（字段 / 校验 / 错误提示 / 输入态重置）

> 样板 = `frontend/src/pages/business-object/BusinessObjectFormModal.tsx`（表单实例由**页面**持有并以 props 传入）。

### 4.1 样板的既有能力（**不重做**）

| 能力 | 依据 |
|---|---|
| 字段分组（标识 / 归属 / 本体 / 说明）+ `GroupTitle` 分隔 | `BusinessObjectFormModal.tsx:287/321/378/412` |
| 每字段 `tooltip` + `extra`「归属：xxx / 留空 = …」 | `:289-291,313-315,323-325,349-351,380-382,401-403,414-416` |
| **阻塞项前置**：代码必填/格式/重复、名称必填、主域必填、主附域互斥、本体类占用、参考清单加载失败 ⇒ 逐条列在 `Alert type="warning"` + **保存按钮前置置灰** | `:183-224`、`:258-261`、`:271-285` |
| `Form.useWatch` 驱动阻塞项（**全仓唯一**） | `:117-121` |
| 依赖显式：主域变更 ⇒ 附域里同项失效；选本体类 ⇒ 自动派生 `graphLabel` | `:335-345`、`:393-397` |
| 只读编码（编辑态 `Input disabled`） | `:302-309` |
| 本体类占用**前置禁用**（`disabled: occupiedBy !== undefined`） | `:161` |
| 校验：antd `rules` + `attachedDomainIds` 自定义 `validator`（与后端 `_assertAttachedNotPrimary` 同规则镜像） | `:293-300`、`:353-369` |

### 4.2 与样板的差异（四维）

#### (a) 字段维度差异

样板 **7 字段**（`code`/`name`/`primaryDomainId`/`attachedDomainIds`/`headerClassId`/`graphLabel`/`description`）。
其它页面字段集各不相同 ⇒ **不共用字段契约**（这是设计现实，不是缺陷）。逐中心要点：

| 中心 | 代表表单 | 与样板的差异 |
|---|---|---|
| 数据（样板同族） | `DataDomainPage.tsx:249`（5 字段）、`KpiCatalogFormModal.tsx:159`（**20 字段**）、`FeatureCatalogPage.tsx:390`（12）、`EntityMappingPage.tsx:329`（9）、`AdminFeatureRulesPage.tsx:324`（9 + `Form.List`）、`ClassTab.tsx:858`（本体类，含**责任部门/责任人**）、`PropertyTab.tsx:363`、`MetricTab.tsx:472`、`JoinTab.tsx:324`、`SemanticRelationTab.tsx:278`、`OntologyPropertyAdminPage.tsx:350`、`SemanticReleasePage.tsx:564`/`:604`、`DataQualityPage.tsx:1153`（**13**）、`DataQualityRuleParamsPage.tsx:309`（11）、`DataQualityReportCreatePage.tsx:391`、`LineagePage.tsx:460`（12）、`ObjectFieldDrawer.tsx:256`（5）、`ObjectModelingWizard.tsx`（手写，5）、`ObjectActionsPanel.tsx:314`（手写原生表单，5） | **责任字段写能力落在本体类**（`ClassTab` 的 `responsibleUser`/`responsibleDepartment`）⇒ **业务对象表单不写责任**是**契约正确**，不是缺失 |
| 应用 | `AiApplicationsPage.tsx:351`（手写，4）、`AiApplicationDetailPanel.tsx:459`/`:505`（灰度/回滚）、`AiAppDesignerWizard.tsx:187`（**17 字段**手写）、`AgentRegistryPage.tsx:441`/`:572`、`:701` 策略、`OrchestrationProfileForm.tsx:54`、`ProcurementRfqPage.tsx:271`、`ProcurementChasePage.tsx:448`、`ProcurementBindingsPage.tsx:424`（**无 form 实例**） | 大量**手写**（`useState` + 自绘），无 `Form`/`rules` |
| 企业知识 | `DocumentsPage.tsx:1028`/`:1150`、`DocumentUploadModal.tsx:348`、`AdminWikiPagesPage.tsx:664`、`AdminWikiCategoriesPage.tsx:378`/`:419`、`WikiLinksPage.tsx:603`/`:713`、`ContractClauseReviewPage.tsx:302`、`AdminWikiImportPage.tsx`（手写向导）、`TermDictionaryFormModal.tsx:55` | 无「阻塞项前置」、无字段级 tooltip/extra、无分组 |
| 配置运维 | `DatasourceFormModal.tsx:82`（11）、`DictionaryConfigPage.tsx:274`、`AdminSystemConfigPage.tsx:171`（key/desc 只读）、`ModelConfigPage.tsx:338`（10）、`EmbeddingProvidersPage.tsx:235`（6）、`AdminToolsPage.tsx:256`（8）、`AiAssistModal.tsx:112`（5）、`WorkflowDefinitionsPage.tsx:442`（含 2 个 `Form.List`）、`WorkflowInstancesPage.tsx:309`、`WorkflowApprovalsPage.tsx:214` | `WorkflowDefinitionsPage` **故意不用 `destroyOnHidden`**（`:414-416` 注释） |
| 智能问答 | `TermDictionaryFormModal.tsx:55`（4）、`WikiChatInput` | 无分组/无阻塞项 |
| 安全 | 无新建/编辑表单（仅审计查询筛选，**非 Form**） | — |
| 系统管理 | `AdminUsersPage.tsx:328`（7）、`AdminRolesPage.tsx:404`（3）、`AdminOrganizationsPage.tsx:332`（5）、`AdminMenusPage.tsx:703`（8）、`ChangePasswordPage.tsx:59`（3）、`MenuGrantModal.tsx:427` | — |

#### (b) 校验维度差异

| 差异 | 数量 | 名单 |
|---|---|---|
| **零 `rules`（连必填都没有）** | **12** | `ObjectFieldDrawer.tsx:262-315`、`ObjectModelingWizard.tsx:289-406`、`ObjectActionsPanel.tsx:314-400`、`AiApplicationsPage.tsx:387-417`、`AiAppDesignerStepFields.tsx`（全部）、`MetricTechniqueForm.tsx`（多数）、`ProcurementBindingsPage.tsx:425-482`、`ProcurementChasePage.tsx:449`、`ContractClauseReviewPage.tsx:318`、`OntologyPropertyAdminPage.tsx:352-402`、`DocumentUploadModal.tsx:380-410`、`components/dq/RuleBatchStepBasic.tsx:33-94` |
| **无 form 实例（不受控 + 无校验）** | **2** | `components/dq/RuleBatchStepBasic.tsx:32`、`pages/ProcurementBindingsPage.tsx:424` |
| **只用 `required` 属性、不用 `rules`** | 若干 | `DataQualityRuleParamsPage.tsx:357/370`（datasource/className/targetTable）、`RuleBatchStepBasic.tsx` |
| **有 blockers 前置置灰** | **2** | 样板（唯一带 `Alert type="warning"` 逐条列原因）、`AiApplicationsPage.tsx:357` |
| **服务端错误进表单内联 `Alert`** | **约 8** | `AiApplicationsPage.tsx:362`、`AiApplicationDetailPanel.tsx:477/520`、`OrchestrationProfileModal.tsx:54`、`AdminWikiCategoriesPage.tsx:266`、`ObjectActionsPanel.tsx:404`、`OntologyImportModal.tsx:323/426`、`AiAssistModal.tsx:193` 等 |
| **服务端错误只走全局 toast（拦截器）** | 其余全部 | `frontend/src/api/client.ts:208-227`；样板亦然（`BusinessObjectPage.tsx:464-473`）⇒ **样板口径 = toast** |

#### (c) 错误提示维度差异

- 样板：**保存失败 ⇒ 弹窗**保持打开（用户输入不丢）+ 页面 `message.error`（中文 + 可操作 + 附原始信息，`businessObject.errors.*` 12 类）。
- 其它页面：`message.error(err.message)` / `message.error(detail)` 居多；**大量 `catch {}` 静默吞掉**（依赖拦截器 toast）⇒
  典型：`TermDictionaryFormModal.tsx:39`、`AdminWikiPagesPage.tsx:275-277`、`AgentRegistryPage.tsx` 各处、`DataQualityRuleParamsPage.tsx`。
- ⇒ 差异集中在**「静默吞错 + 无字段级定位」**，样板是**唯一**做了「阻塞项前置 ⇒ 不许填完才炸」的表单。

#### (d) 输入态重置维度差异

| 口径 | 名单 |
|---|---|
| **取消即重置**（3 个，稀有） | `components/admin/AiAssistModal.tsx:107`、`pages/DataQualityPage.tsx:1133`、`components/dq/*` |
| **打开即重置**（多数） | `resetFields()` + `setFieldsValue(EMPTY_*)`（`KpiCatalogFormModal.tsx:83-84`、`DataDomainPage.tsx:91-92`、`AgentRegistryPage.tsx:181`、`AdminUsersPage.tsx:101`…） |
| **成功即重置** | `DataQualityPage.tsx:298/320`、`DictionaryConfigPage.tsx:96`、`ModelConfigPage.tsx:109`… |
| **样板** | **只在「新建打开」重置**（`BusinessObjectPage.tsx:430`）；**取消不重置**（`:739` 仅 `setModalOpen(false)`）、**成功不重置**（`:504/509`）⇒ **样板自己也有输入态残留缺口** |
| `destroyOnHidden` / `destroyOnClose` | `destroyOnHidden` 76 处；`destroyOnClose`（**antd v5 已废弃**）10 处（`ProcurementRfqPage.tsx:269/318`、`BulkImportModal.tsx:324`、`OpsFeedbackPanel.tsx:472`…）；**样板两者皆无** ⇒ Form 常驻挂载 ⇒ 取消后字段残留 |
| `key=` 重挂载技巧 | **全仓未使用** |

#### (e) 责任字段「实际写能力」逐项确认（§2.2 明列）

| 字段 | 落点 | 写能力 | 结论 |
|---|---|---|---|
| `responsibleUser`（责任人） | `ontology_class.responsible_user` | `components/ontology/ClassTab.tsx:917`（本体类新建/编辑表单 `Form.Item`） | **可写**（本体类入口） |
| `responsibleDepartment`（责任部门） | `ontology_class.responsible_department` | `components/ontology/ClassTab.tsx:904` | **可写**（本体类入口） |
| 业务对象表单 | `business_object` **无**这两列 | `BusinessObjectFormModal` **无**责任字段（有意） | **一致**：责任是**本体类维护元数据**，业务对象只**只读展示**（`businessObjectColumns.responsibility` / `nav05.objectCard.responsibility`，缺项显示「待维护」，部门不冒充责任人） |
| 服务端 | `business_object_responsibility.py` + `ontology_class_grouping_service.py` 解析部门/用户显示名 | 只读解析 | 一致 |

⇒ **「责任字段实际写能力」确认结论：写在本体类表单（`ClassTab`），业务对象侧只读展示 —— 与样板契约一致，不需改。**

---

## 5. 对象工作台差异（§2.3）

### 5.1 「工作台仅一组业务/技术页签」

| 项 | 实测 | 依据 | 判定 |
|---|---|---|---|
| 有几组页签 | **1 组**（左侧分组导航，`ObjectWorkbenchNav.tsx:94-104` 固定 5 项 + `:105-117` 条件扩展项）；**全页无 antd `Tabs`** | `ObjectWorkbenchPage.tsx:74-83`（`SECTION_KEYS` = definition / data / capability / governance / version） | **「仅一组」成立** ✅ |
| 视角切换入口 | 壳内**唯一**（二级栏导航）；页内 `PerspectiveSwitcher` 在壳提供时**让位不渲染** | `PerspectiveSwitcher.tsx:41-47` + `useShellPerspectiveSwitch.ts:16-19` | **成立** ✅（DEV-07） |
| **业务/技术看到的分区是否不同** | **完全相同**（`SECTIONS` 是模块级常量，不按视角过滤） | `ObjectWorkbenchPage.tsx:82`、`:488-498` | **不成立** ❌ ⇒ 任务书「业务看定义/指标/知识；技术看类/映射/血缘/版本」**未实现** |

### 5.2 视角可达性（决定技术视角能否看到工作台）

`backend/app/nav/nav_config_v1.json`：`item.objectWorkbench` 与 `item.businessObjects` 的 `presentations` **只有 `perspective: "business"`**（`#business` canonical）。
`frontend/src/pages/data-perspective/dataPerspective.ts:425-478`（`resolvePerspectiveSwitchTarget`）：当前路径在目标视角**无权** ⇒ **重定向到该视角首个有权叶子**。
⇒ **技术视角下工作台不可达**（`/business-objects/:code`、`/object-workbench` 都不在技术叶子集合里）。
类/映射/血缘在技术视角分别落在 `/ontology`、`/entity-mapping`、`/lineage`（`item.ontology#technical` / `item.entityMapping#technical` / `item.lineage#technical`）。

> ⇒ **本包可做**：在工作台内部按视角**过滤分区** + 技术视角给「类/映射/血缘」**跳转入口**（复用既有 i18n 键）。
> ⇒ **本包不可做**（SSOT / 他人主责）：给 `item.objectWorkbench` 加技术视角 presentation ⇒ 改 `backend/app/nav/nav_config_v1.json`（导航 SSOT，NAV/B 线主责）⇒ **只出建议**。

### 5.3 建模入口（admin 闸门）

| 入口 | 客户端闸门 | 服务端 | 判定 |
|---|---|---|---|
| `/object-workbench` 列表「新建对象并建模」 | ✅ `canMaintainObjects`（角色含 `admin`）`ObjectWorkbenchListPage.tsx:44-46,133-139,222-236` | `POST /business-objects` → `requireMaintenanceGrant`（403）`backend/app/api/v1/business_object.py:112-119` | ✅ 一致 |
| `/business-objects` 列表「新建」下拉 | ✅ `canModel = canMaintainObjects` `BusinessObjectPage.tsx:105-107,113,588-593` | 同上 | ✅ 一致 |
| **工作台**详情**页「建模向导」按钮** | ❌ **无闸门**（`ObjectWorkbenchIntro.tsx:170-172` 无条件渲染；`ObjectWorkbenchIdentityProps` 无权限 prop `:57-66`；向导本体无条件挂载 `ObjectWorkbenchPage.tsx:569-576`） | `POST /ontology/classes`、`/ontology/properties` → `requireAdmin`（403）`backend/app/api/v1/ontology.py:133-136,269-276` | ❌ **违反验收「普通账号看不到管理员建模向导」** ⇒ **本包修** |

> ⚠️ **文档漂移**：`BusinessObjectPage.tsx:583-587` 的注释称「`ObjectWorkbenchListPage` 的『新建对象并建模』按钮**仍是无条件的**」⇒ **已过时**（列表页早已按 admin 闸门收口）⇒ 本包一并更正注释。

### 5.4 上下文保留（刷新 / 后退）

| 上下文 | 机制 | 保留 |
|---|---|---|
| 视角 | URL `?perspective=`（`DataPerspectiveContext.tsx:141-145`） | ✅ 刷新/后退 |
| 当前对象 | 路径 `/business-objects/:code` | ✅ |
| **切到同域/相关对象** | `BusinessObjectPage.tsx:421-423` `navigate("/business-objects/"+code)` **不带 `perspective`** | ❌ **丢视角** ⇒ **本包修** |
| 向导创建成功后跳转 | `BusinessObjectPage.tsx:751-754` 不带 `perspective`（列表页版本 `:228-233` 带） | ❌ 不一致 ⇒ **本包修** |
| 选中的工作台分区 | 仅 React state（`ObjectWorkbenchPage.tsx:100`） | ❌ 刷新即丢（**记为待验/不在本包**） |
| 字段筛选（类 / 关键词） | 仅 React state（`:117,:119`） | ❌ 同上 |

### 5.5 工作台与样板的共用组件复用度

| `pages/business-object/*` 模块 | 工作台是否复用 |
|---|---|
| `BusinessObjectCardGrid`（+css） | ❌ 自绘 antd `Card` 栅格（`ObjectWorkbenchListPage.tsx:175`） |
| `BusinessObjectToolbar`（+css） | ❌ 无域/状态/分组筛选 |
| `BusinessObjectToolbarActions` | ❌ 独立按钮 |
| `BusinessObjectFormModal` | ❌ 自有 `ObjectModelingWizard` + `ObjectFieldDrawer` |
| `BusinessObjectGroupSections`（+css） | ❌ |
| `businessObjectFieldVisibility` | ❌ ⇒ **工作台列表在业务视角仍显示「对象代码 / 域码」**（样板业务视角**隐藏**这两项，`BusinessObjectPage.tsx:116`）⇒ 违反 DEV-20 的字段分离口径 |
| `businessObjectCardMeta` | ✅ 唯一复用 |
| `components/layout/PageHeader` | ❌ |
| `components/common/CardSurface` | ❌ |

### 5.6 未保存守卫

| 项 | 状态 |
|---|---|
| 工作台用 `useUnsavedChangesGuard`（`navigation/unsavedChangesGuard.ts`） | ❌ **不用** ⇒ 壳的离页守卫（`CentersShell.tsx:215-225,313-329`）**对工作台不生效**；也无 `beforeunload` |
| 工作台用 `dialogDirty.hasOpenDialog` | ❌ 不用 |
| 页内局部保护 | ✅ `ObjectFieldDrawer` 自带 dirty + 关闭确认（`ObjectFieldDrawer.tsx:93-118`），dirty 经 `onDirtyChange` 抬到页（`ObjectWorkbenchPage.tsx:101,515`）⇒ **只喂给视角切换器**（`:448`） |
| 工作台**列表**页 | ❌ `<PerspectiveSwitcher />` **无 `isDirty`**（`ObjectWorkbenchListPage.tsx:105`）⇒ 无任何脏确认 |

---

## 6. 差异清单（改什么 / 判据 / 谁受益 / 风险）

| # | 差异 | 改什么 | 判据（截图或断言） | 谁受益（中心） | 风险 |
|---|---|---|---|---|---|
| **D-01** | 样板变量不能按路由批次启用（§2.1） | `theme/navSampleScope.ts`：加**批次登记表** `NAV_SAMPLE_SCOPE_BATCHES` + **启用清单** `NAV_SAMPLE_SCOPE_ENABLED_BATCHES`；`isNavSamplePath` 改为「命中任一已启用批次」 | 断言：`isNavSamplePath("/business-objects")===true`；`isNavSamplePath("/object-workbench")===true`（启用后）；**未启用批次路由 `===false`**；全局 token 未被改动（`LAYOUT_CSS_VARS["--header-height"]==="72px"` 不变） | 全站（为 C03/C04 的分批推广开路） | 低：默认清单只含已迁批次 ⇒ 未迁页面零影响 |
| **D-02** | 样板表单**桌面双列 / 移动单列**（§2.2） | `BusinessObjectFormModal.tsx`：引入 `useNarrowViewport()`；桌面用 `Row gutter={16}` + `Col span={12}`（标识：代码|名称；归属：主域|附域；本体：头表类|图标签；说明：描述整行），窄屏退回单列 | 断言：宽屏（jsdom 默认 wide）`form` 内出现 2 个 `ant-col-12`；窄屏（matchMedia 命中 mobile）无 `ant-col-12`；字段标签仍可 `getByLabelText("代码")` 定位 | 数据（业务对象管理） | 低-中：改 DOM 结构 ⇒ 需回跑既有表单测试 |
| **D-03** | 样板表单**取消无保护**（§2.2 / UI-V09） | `BusinessObjectFormModal.tsx` 加 `isDirty?: () => boolean`；取消时若脏 ⇒ 弹**未保存确认**（复用 `appLayout.unsavedTitle/unsavedContent/unsavedOk/unsavedCancel`，**不改 i18n**）；`BusinessObjectPage.tsx` 传 `isDirty` 并在关闭时 `form.resetFields()` | 断言：改过字段后点「取消」⇒ 出现确认弹窗且**弹窗不关闭**；确认后关闭且字段已重置；未改字段时取消**直接关闭不弹窗** | 数据 | 低 |
| **D-04** | 工作台**详情页建模向导无 admin 闸门**（§5.3） | `ObjectWorkbenchIntro.tsx` 加 `canModel` prop + 按角色隐藏按钮；`ObjectWorkbenchPage.tsx` 传 `canModelObjects`（与列表页**同口径**：角色含 `admin`） | 断言：普通身份渲染工作台详情 ⇒ **无「建模向导」按钮**；admin 身份 ⇒ 有；服务端仍 403（**fail-closed 正确，不记缺陷**） | 数据 | 低（客户端收口，服务端不变） |
| **D-05** | 工作台**分区不按视角区分**（§5.1/§5.2） | `ObjectWorkbenchPage.tsx`：加 `WORKBENCH_SECTIONS_BY_PERSPECTIVE`（业务：定义 / 业务能力(指标) / 数据与知识；技术：数据与知识(映射) / 权限治理 / 版本与运行）+ 技术视角补「类 / 映射 / 血缘」**跳转入口**（复用 `nav05.groups.techOntology` / `nav05.workbench.technicalMapping` / `nav05.groups.techLineage` 既有键） | 断言：业务视角分区集合 = {definition, capability, data}；技术视角 = {data, governance, version}；技术视角出现 3 个技术入口链接 | 数据 | 中：改导航结构 ⇒ 需回跑工作台既有测试 |
| **D-06** | 安全中心 `/admin/audit` 筛选区与样板不一致 | （**本包不改**，登记给 C06/U3） | — | 安全 | — |
| **D-07** | 系统管理授权弹窗（V72）非共用表单外壳 | （**本包不改**，登记给 C06/U3） | — | 系统管理 | — |
| **D-08** | 企业知识文档弹窗缺「阻塞项前置 / 字段级提示」 | （**本包不改**，登记给 C05/U2） | — | 企业知识 | — |
| **D-09** | 工作台列表在业务视角仍显示「对象代码 / 域码」 | （**本包不改**：涉及 `businessObjectFieldVisibility` 的字段可见性口径，跨 C07 双视角口径 ⇒ 归 D09 对账） | — | 数据 | — |
| **D-10** | 工作台**列表**页无脏确认；工作台不用共用未保存守卫 | （**本包不做**：守卫接入涉及壳级离页语义，与 D03 的弹窗级取消保护不同层；登记为待办） | — | 数据 | — |
| **D-11** | 工作台分区/字段筛选状态刷新即丢 | （**本包不做**：需 URL 契约，跨 C04 的路由改造 ⇒ 登记） | — | 数据 | — |
| **D-12** | `BusinessObjectPage.tsx:583-587` 注释过时（称工作台列表页建模按钮「仍是无条件的」） | 更正注释 | 断言：注释与 `ObjectWorkbenchListPage.tsx:44-46` 现状一致 | 数据 | 极低 |

### 6.1 **不在本包范围**（只出建议）

| # | 建议 | 主责 |
|---|---|---|
| **R-01** | 给 `item.objectWorkbench` / `item.businessObjects` 增加技术视角 presentation，使技术视角可直达工作台 | 导航 SSOT（`backend/app/nav/nav_config_v1.json`）主责包（NAV/B 线） |
| **R-02** | 修 `docs/nav/tools/verify_nav_baseline.py` 的 `KeyError: 'SECTIONS'`（#349 改名 `LEGACY_SECTIONS` 所致） | NAV-01 / 批次末基线包 |
| **R-03** | 存量口径对账：03 表「静态隐藏」基线 7 vs 5433 存量实测 20（可见 51）；与 C07「17 隐藏」差 3 码 | Q4-D09 |
| **R-04** | `docs/nav/evidence/UI-V15.md` §5 判定表 68 行已全 PASS（67 PASS + 1 用户决定不修 DEV-17），本包不追加判定 | Q4-D02 维护 / D04 汇总 |
| **R-05** | 平台缺「采购 / 只读 / 业务签核」角色（C07 用菜单直授制造的等价组合） | Q4-D01 / D03 |
