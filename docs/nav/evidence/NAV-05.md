# NAV-05 · 数据中心双视角与业务对象 — 证据与交接

> 状态：**DONE_WITH_CONCERNS**（P0 局部组件 / 页面适配 / 测试 / 构建全部完成并通过；真实浏览器截图、真实多身份与真实服务/库联动未具备，登记待验）
> 日期：2026-12-28 ｜ 分支：`nav/nav-05` ｜ worktree：`.worktrees/nav-05`
> 基线（父提交）：`b63c7a93ec13d42e19a763e635ea518b5863f409`（main）
> 契约冻结提交（本分支基点）：`0cbb37e65f5e3dfd7ea2d5302e9f3673465dd67a`（nav/nav-01）
> 代码提交：`8351558915b57e64cceedc3764a6bb071811ecdb` + 补充 `760b052224c5be909542f0252e56c225c5890153`（ObjectWorkbenchListPage）
> 测试提交：`970bd52d58a64e6bb27e5c525e7938a8894e466c`（候选代码+测试基线）
> 文档提交：`c3aafd79`（本文件）；本补充提交在 `760b0522` 之后
> 说明：本包未改后端、未改迁移（alembic head 维持 `0233`）、未改 `App.tsx` / 共享导航布局 theme / `api/menuConfig.ts` / `types/menuConfig.ts`；未 push / 未开 PR / 未合并 / 未动生产。

---

## 1. 启动核对（任务书 §启动与交接）

在 worktree 根 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-05` 执行：

| 命令 | 结果 |
|---|---|
| `git status --short` | 起始工作区 clean（仅后续本包改动） |
| `git fetch origin main` | 成功（`From https://github.com/sunql/QA`，`FETCH_HEAD`） |
| `git rev-parse HEAD origin/main` | `HEAD=0cbb37e65f5e3dfd7ea2d5302e9f3673465dd67a`（nav/nav-01 契约冻结）；`origin/main=b63c7a93ec13d42e19a763e635ea518b5863f409` |
| `git diff --stat fe2fe77e0ed325085945ef8c921f41dd30149e36..origin/main -- frontend backend` | `82 files changed, 9954 insertions(+), 2356 deletions(-)`（与 NAV-01 记录一致） |

对照 `docs/nav/contract.md`、`docs/nav/menu-map.json`、`docs/nav/fixtures/navigation.{business,technical,empty}.json` 实现。未 rebase / 未 merge / 未 checkout main。

---

## 2. 复用项（不复制 CRUD / 不分叉实体）

| 资产 / 组件 | 复用方式 | 未做 |
|---|---|---|
| `pages/BusinessObjectPage.tsx`、`pages/business-object/*`（CardGrid / Toolbar / Columns / FormModal / Intro / Labels） | 业务视角默认卡片、显式 `view=list` 保留；卡片补责任/状态「待维护」；关联编辑仍走既有 `primaryDomainId`/`attachedDomainIds` 表单 | 未新增业务对象 CRUD/实体，未改 API 契约 |
| `pages/DataDomainPage.tsx` | 业务视角标题「业务域管理」+ 说明 + 视角切换器 | 未建新页面 |
| `pages/OntologyPage.tsx` + `ClassTab/PropertyTab/MetricTab/JoinTab/SemanticRelationTab/CanvasTab/DraftManagementTab` | 按视角控制页签可见与 `?tab=` 定位（`property`/`semanticRelation`/`join`/`drafts`）；复用同一资产 | 未改 `components/ontology/*`，未复制页签 |
| `pages/KpiCatalogPage.tsx` | 业务视角说明「指标定义=指标目录同页（item.kpiCatalog，P-02）」，写入口仍按既有服务端 admin 判定 | 未复制指标实体/路由 |
| `pages/object-workbench/*`（`ObjectWorkbenchPage` / `ObjectWorkbenchListPage` / `ObjectFieldTable` / `ObjectFieldDrawer` / `ObjectWorkbenchBody` / Identity / Nav / Sections） | 复用同一工作台与字段抽屉；新增业务字段白名单、技术字段只读保护、草稿阻塞提示、技术映射链接、P1 快捷入口 | 未改后端 `requireAdmin`、未重写字段编辑 |
| 既有对象目录 / 数据域 / 本体 / KPI API | 直接复用；**未新增 `api/*.ts` 导出函数** | 无后端改动 |
| `utils/governanceQualityLink.ts`（#337） | 复用 `QUALITY_FALLBACK_PATH`（`/data-quality?tab=governanceQuality`）作 P1 治理入口 | 未改 #337 代码 |

---

## 3. 改动文件

代码提交 `8351558915b57e64cceedc3764a6bb071811ecdb`（19 files, +1877/-51）+ 补充 `760b052224c5be909542f0252e56c225c5890153`（`ObjectWorkbenchListPage.tsx`，+26/-3）：

| 文件 | 说明 |
|---|---|
| `frontend/src/pages/data-perspective/dataPerspective.ts`（新） | 纯函数：视角推导/解析、授权投影分组、页签合法性、切换目标（保留查询参数/同对象 code/不可见回落）、路径/代码授权判定 |
| `frontend/src/pages/data-perspective/DataPerspectiveContext.tsx`（新） | `DataPerspectiveProvider` + `useDataPerspective`；URL `perspective` 解析、切换、独立滚动容器位置记忆/恢复 |
| `frontend/src/pages/data-perspective/PerspectiveSwitcher.tsx`（新） | 视角切换器：单视角隐藏，双视角可切；脏表单确认弹窗 |
| `frontend/src/pages/data-perspective/DataCenterNav.tsx`（新） | 按授权投影渲染业务/技术分组；无权空态；业务治理 P1（真实入口 + 受限说明） |
| `frontend/src/pages/data-perspective/BusinessQuickEntries.tsx`（新） | 工作台业务视角 P1 快捷入口（责任人/治理任务/指标定义，复用真实入口） |
| `frontend/src/pages/data-perspective/dialogDirty.ts`（新） | 既有子组件弹窗脏表单探测（本体/指标页切换前确认） |
| `frontend/src/pages/object-workbench/workbenchFieldPolicy.ts`（新） | `BUSINESS_FIELD_WRITABLE_KEYS`、`buildWorkbenchFieldUpdatePayload`、`describeDisallowedBusinessFieldChange` |
| `frontend/src/pages/business-object/businessObjectCardMeta.ts`（新） | 卡片责任/状态读取（缺失 `null`，展示「待维护」） |
| `frontend/src/pages/BusinessObjectPage.tsx` | 业务视角默认卡片/显式 view 优先；详情保留 perspective；非 admin 只读说明；切换器 |
| `frontend/src/pages/business-object/BusinessObjectCardGrid.tsx` / `.module.css` | 责任/状态展示（缺失待维护）、名称/主域缺失待维护、详情链接带 perspective |
| `frontend/src/pages/business-object/businessObjectColumns.tsx` | 列表详情链接带 perspective（旧链接为空保持原样） |
| `frontend/src/pages/DataDomainPage.tsx` | 业务视角标题/说明、切换器（模态脏表单确认） |
| `frontend/src/pages/OntologyPage.tsx` | 业务视角页签集（class/property/semanticRelation）、深链回落、`draftKey` 保留、非 admin 业务只读 fieldset、业务标题/说明 |
| `frontend/src/pages/KpiCatalogPage.tsx` | 视角切换器、业务视角 P-02 说明、弹窗脏表单确认 |
| `frontend/src/pages/object-workbench/ObjectWorkbenchPage.tsx` | 视角上下文、业务字段策略接入、草稿阻塞文案、业务视角提示、技术映射链接（同页 `Link`）、P1 快捷入口 |
| `frontend/src/pages/object-workbench/ObjectFieldDrawer.tsx` | 业务视角源列只读（技术字段不可改）、脏状态上报 |
| `frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx` | 切换器 + 详情/建模跳转保留 perspective |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 末尾 `// --- NAV-05 ---` 专属块，新增 `nav05.*` 81 键，两语言同步（键清单见 §11） |

测试提交 `970bd52d58a64e6bb27e5c525e7938a8894e466c`（2 files, +2037）：

| 测试文件 | 用例数 | 覆盖 |
|---|---:|---|
| `frontend/src/tests/dataPerspective.test.tsx`（新） | 34 | 视角解析/投影/路由纯函数；Provider/Switcher/DataCenterNav；四身份矩阵；深链/切换保留 view/domain/q/status/page/tab/draftKey；同对象 code；不可见回落；后退；脏表单；独立滚动容器；业务对象卡片默认/显式 list/责任状态/重试/只读/关联编辑；业务域/指标目录/对象工作台落地页；P1 与 GOV-01 质量治理链接；双语键集 |
| `frontend/src/tests/dataPerspectiveWorkbench.test.tsx`（新） | 18 | 业务字段白名单/技术字段保护纯策略；本体页签业务/技术定位与 draftKey；业务只读；字段抽屉业务保存 payload 不含 sourceColumn/dataType；REVISION_CONFLICT；#334 `DRAFT_BLOCKS_DIRECT_WRITE`；非 admin 只读；403 越权数据未变；同对象 code/版本；技术映射链接；卡片→详情/工作台→技术映射→后退两次回原筛选 |

新增测试清单（交 B5）：`frontend/src/tests/dataPerspective.test.tsx`、`frontend/src/tests/dataPerspectiveWorkbench.test.tsx`。

---

## 4. 命令 / 退出码 / 用例数 / 覆盖率

在 `frontend/` 执行：

| # | 命令 | 退出码 | 结果摘要 |
|---|---|---:|---|
| 1 | `npm test -- dataPerspective BusinessObject ObjectWorkbench ontologyTabLayout DraftManagementTab` | **0** | **10 files / 160 tests passed**（含新增 52；无 Errors 行） |
| 2 | `npm run build` | **0** | `tsc -b && vite build` 成功（4609+ modules；仅既有 chunk >500kB 提示，非错误） |
| 3 | `npx tsc -b --pretty false` | **0** | 类型检查通过 |
| 4 | `npm run test:coverage > log 2>&1; echo $?` | **0** | **366 test files / 3757 tests passed**；摘要无 `Errors` 行；`All files: Stmts 89.58% / Branch 82.77% / Funcs 83.08% / Lines 89.58%`（functions ≥ 80%） |
| 5 | `npx vitest run src/tests/ProcurementPendingDeliveryPage.test.tsx`（既知 flaky 单独复跑，不改它） | **0** | 1 file / 5 tests passed |

说明：本包未指定跳过任何用例；全量覆盖率日志在本地 `/tmp/nav05-cov-final.log`（不入库，含产物绝对路径），摘要已记录于此。

---

## 5. 身份矩阵结论（组件级测试 + 契约推导）

| 身份 | 可用视角 | 切换器 | 分组投影 | 深链 / 回落 | 对应测试 |
|---|---|---|---|---|---|
| 仅业务 | `["business"]`（`navigation.business.json`） | 隐藏 | 业务架构 / 业务语义（投影）/ 指标管理 / 对象工作台 / 业务治理（P1 受限入口）；无技术组 | `?perspective=technical` 非法 ⇒ 回落 `business`（`fallbackApplied=true`） | `dataPerspective.test.tsx`：fixtures 视角解析；仅业务视角 |
| 仅技术 | `["technical"]`（`navigation.technical.json`） | 隐藏 | 数据接入与初始化 / 本体管理 / 本体治理 / 语义与映射 / 数据治理 / 数据血缘；无业务组 | `?perspective=business` 无权 ⇒ 回落 `technical` | 同上：仅技术视角 |
| 双视角 | `["business","technical"]`（双 fixture 合并+投影） | 显示，首次默认业务 | 业务组（默认）↔ 技术组；本体内存同一 code 的投影不复制实体 | 合法深链（如 technical）优先；切换保留参数；不可见目标回落有权首叶 | 同上：双视角、深链、切换保留、同对象详情 |
| 无权 | `[]`（`navigation.empty.json`） | 隐藏 | 不伪造菜单，空态「暂无可用授权菜单」 | 无合法视角，`perspective=null` | 同上：无权（空导航） |

结论：
- 「视角不是授权」：视角可用性由服务端导航响应 `center.data` 已授权 leaf/presentation 推导；投影（`canonical=false`）不单独解锁视角；权限不足时业务页面只读，未放开任何 admin 判断。
- 「跨视角无重复实体」：业务对象同一 `code` 只出现一条叶子/一张卡片；工作台同一读模型（`code`/`revision`/`headerClass.version`）在切换后复用（`getObjectWorkbench` 始终按同一 code 请求），数据/本体/指标均复用既有页面与 API。
- 真实多身份浏览器验证**未执行**（见 §10 待验）。

---

## 6. 同 ID 版本与字段差异（业务 vs 技术）

测试资产：`SUPPLIER`（供应商）对象 + 工作台夹具 `headerClass.version=3`、`revision=obj-rev-1`、字段 `id=101 revision=field-rev-1`。

| 维度 | 业务视角（business） | 技术视角（technical） | 证据 / 说明 |
|---|---|---|---|
| 同一实体 | `SUPPLIER`（同一 code，不复制） | 同一 `SUPPLIER` | 切换后 URL 保留 `/business-objects/SUPPLIER`；`getObjectWorkbench("SUPPLIER")` 复用；头表类版本 v3 / revision 不变（测试「双视角切换同一对象保留 code 与版本」） |
| 实体版本 | 读取服务端当前读模型（`revision`/`headerClass.version`） | 同一读模型 | 前端不另存/不造版本；草稿由草稿流程持有 |
| 可写字段（白名单） | `businessName`(业务名)、`description`(说明)、`unit`(单位)、`allowedValues`(枚举值) | 既有全量（含 `sourceColumn` 等） | `workbenchFieldPolicy.ts`；payload 测试断言业务视角不含 `sourceColumn`/`dataType` |
| 技术字段（受保护） | 只读展示；抽屉「源列」禁用；草稿改动源列被显式拒绝 | 技术权限下可维护 | `describeDisallowedBusinessFieldChange` 返回 `nav05.workbench.technicalFieldsLocked`；业务保存 payload 省略技术键；技术字段值服务端读模型未被覆盖 |
| 版本冲突 | `409 REVISION_CONFLICT` 保留本地输入 + 展示服务端当前值 | 同 | 测试「版本冲突（REVISION_CONFLICT）…」 |
| 共享字段/草稿 | `SHARED_FIELD_BLOCKED` 拒绝；`DRAFT_BLOCKS_DIRECT_WRITE`（#334）提示 `draftKey` 且「未发布草稿不会进入问答」 | 同 | 测试「未发布草稿阻塞直写（#334）」 |
| 卡片字段 | 名称 / 主域 / 责任 / 状态按接口显示；缺失显示「待维护」（不伪造已发布） | 同（卡片为共用组件） | `businessObjectCardMeta.ts` + 测试；接口无责任/状态时显示「待维护」 |
| 权限不足 | 保持只读：非 admin 无写按钮；工作台 `editable=false` 保存禁用；本体业务页签 `<fieldset disabled>`；403 时数据未变 | 同 | 测试「非 admin…只读」「越权写入被服务端拒绝（403）后数据未变」；**只读降级未签为写入通过** |

### #334 / #337 合入差异核对
- 基线 `b63c7a93` 已包含 **#334**（`7bb420f0` 草稿 PUBLISHING 读模型/写面守卫/投影重放取消）与 **#337**（`24f0e513` 反馈回链 `gov01-quality-link/v1`）合入；本包未移植/未重写。
- #334：工作台字段写入沿用服务端 `assertNoOpenDraft`（未发布草稿 ⇒ 409 `DRAFT_BLOCKS_DIRECT_WRITE`），前端新增明确提示 `draftKey` 与「未发布草稿不会进入问答」；业务视角隐藏草稿页签，`draftKey` 参数在切换时保留（页签非法时清 `tab`），未新增任何提前消费草稿/未发布版本的路径。
- #337：P1 治理任务入口复用 `QUALITY_FALLBACK_PATH`（`/data-quality?tab=governanceQuality`）；仅在导航授权存在 `item.dataQuality` 时显示（测试断言 href=`/data-quality?tab=governanceQuality&perspective=business`），不转发任意查询串。

---

## 7. 执行清单逐项结论

| 任务书条目 | 结论 | 说明 |
|---|---|---|
| 五组业务 + 技术五组按 01 授权投影渲染；单视角隐藏切换器；双视角首次业务；深链优先合法目标 | **完成（组件/单测）** | `dataPerspective.ts` + `DataCenterNav.tsx` + `PerspectiveSwitcher.tsx`；`dataPerspective.test.tsx` |
| perspective 放 URL query（不占 view）；保留 view/domain/q/status/page/tab/draftKey；同对象保留 code；不可见回有权页；脏表单/后退/独立滚动容器 | **完成（组件/单测）** | Provider 切换保留查询；滚动容器 `[data-perspective-scroll]` 位置记忆恢复；后退 URL 驱动；脏确认 |
| 复用卡片；业务首次默认卡片、显式 list 优先；真实名称/主域/责任/状态、缺失待维护、失败重试；关联编辑 `primaryDomainId/attachedDomainIds` | **完成（单测）** | `BusinessObjectPage` / `BusinessObjectCardGrid` / `businessObjectCardMeta.ts` |
| property / semanticRelation / join 定位；业务字段编辑服务端动作/范围核验、字段白名单、版本冲突；权限不足只读登记缺口不放开 admin；不覆盖技术字段 | **完成（前端策略 + 服务端既有守卫核对）** | 服务端 `PUT /object-workbench/{code}/fields/{propertyId}` 仍 `requireAdmin` + 作用域 + `expectedRevision` + 共享禁写 + `assertNoOpenDraft`；前端只发白名单；无后端改动 |
| P1 责任人/治理任务/指标定义快捷入口（缺接口保留真实入口并说明） | **P1 交付（受限说明）** | `BusinessQuickEntries.tsx` + `DataCenterNav` P1 区；单列见 §8 |

---

## 8. P1 单列（受限动作与未完成原因）

| P1 项 | 当前实现 | 真实入口 | 受限动作 / 未完成原因 |
|---|---|---|---|
| 责任人管理 | 工作台业务视角快捷入口显示主类责任部门（`objectOwner`，缺失「待维护」）；可跳「权限治理」分区 | 对象工作台「权限治理」/ 对象详情（`/business-objects/:code`） | 独立责任人管理页/接口未提供（`menu-map.json` P-03）；不建空路由，不臆造写接口；编辑受 P-06 权限方案约束 |
| 治理任务 | 按导航授权只列真实入口：对象工作台（发布治理）、KPI 治理、语义发布、GOV-01 质量治理联查 | 上述既有页面（`/object-workbench`、`/kpi-governance`、`/semantic-release`、`/data-quality?tab=governanceQuality`） | 独立业务治理任务接口未提供（P-03）；仅显示有权入口；受限动作在 UI 标注「需技术视角或相应管理员权限」 |
| 指标定义 | 导航/工作台入口指向 `/kpi-catalog`；页面说明指标定义与指标目录同页 | `KpiCatalogPage`（同一 `item.kpiCatalog`，P-02） | 不复制指标实体；非 admin 只读，写入口仍由服务端 admin 校验守护；P-02 已按单页口径确认 |

---

## 9. 挂接说明（依赖 NAV-03 插槽，未合入）

1. **Provider**：把整站（或数据中心路由子树）包在 `DataPerspectiveProvider` 内（必须在 Router 内）：
   ```tsx
   <DataPerspectiveProvider navigation={navigationResponse}>
     <Routes>...</Routes>
   </DataPerspectiveProvider>
   ```
   `navigation` 为 NAV-02 冻结接口 `GET /api/v1/menu-config/navigation` 响应（`{version, configVersion, centers, utilities, warnings}`）；也可传 `perspectives` 显式覆盖（测试/独立挂载）。
2. **视角参数**：URL `?perspective=business|technical`，不占用 `view=card|list`；未挂 Provider 时页面保持旧壳行为（`perspective=null`），既有测试/旧壳不受影响。
3. **切换器**：`<PerspectiveSwitcher isDirty={...}/>`（单视角自动隐藏）。`BusinessObjectPage` / `DataDomainPage` / `OntologyPage` / `KpiCatalogPage` / `ObjectWorkbenchPage` / `ObjectWorkbenchListPage` 已内置页面级切换器；若 NAV-03 在中心外壳 header 已渲染切换器，二者是同一组件，建议只保留一处（推荐外壳 header 统一渲染；页面级可保留用于独立挂载或去掉）。缺失时页面可用 `useDataPerspective()` 读取上下文。
4. **分组导航**：NAV-03 可直接挂 `<DataCenterNav navigation={nav} perspective={active} activePath={location.pathname} activeTab={tab} onNavigate={...} showP1Shortcuts />`；组件只消费授权投影，输出分组/叶子链接（含 `perspective` 查询参数，叶子 `href` 已按投影 `focusTarget.query` 生成 `?tab=property|semanticRelation|join` 等）与业务治理 P1 区。当前叶子渲染为 `<a href>` 并支持 `onNavigate` 回调；外壳传入 `onNavigate={(href)=>navigate(href)}` 即 SPA 跳转。
5. **切换行为**：同一对象在目标视角可见则保留路径（含 `/business-objects/:code` 的 code 与全部查询参数）；不可见则落到目标视角首个有权叶子（仅保留其 focusTarget 查询 + `perspective`）；业务视角下非法本体 `tab`（`join`/`canvas`/`drafts`/`metric`）清理 `tab`，`draftKey` 保留。
6. **依赖**：NAV-03 的 CenterShell/路由/全局 i18n（`nav.center.*` / `nav.group.*` / 投影 `labelKey`）尚未合入；本包组件自带的 `nav05.*` 文案表可在未接入全局 `nav.*` 时以中文/英文兜底显示分组与叶子。真实导航响应联调依赖 NAV-02 + NAV-03。

---

## 10. 未通过 / 待验项（不伪造）

| 项 | 状态 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|---|
| 两视角浏览器截图 | **待验（未提交截图）** | 本包环境无可用测试服务/浏览器登录态与真实身份；不伪造截图 | NAV-08（联合验收）/ 环境提供方 | 部署测试环境（含 NAV-02 导航接口 + NAV-03 外壳）后，用仅业务/仅技术/双视角/无权四身份在真实浏览器补截图并归档 |
| 四身份真实运行验证（API + 权限） | **待验** | 同上；组件级身份矩阵单测已过 | NAV-08 + B（授权服务） | 在有独立测试库/测试服务的环境复跑身份矩阵与负向 403 |
| 真实库同 ID 版本差异与供应商资产 | **组件级已验证；实库待验** | 无实时后端/DB；使用冻结 fixtures 与 mock 读模型 | NAV-08 / D | 真实库导出或测试库 `SUPPLIER` 对象读取版本、字段差异并留存脱敏日志 |
| 真实业务负责人写权限（P-06） | **已登记缺口，未开放** | 服务端现有 `requireAdmin`/维护范围守卫；本包不放开 admin 判断 | B + 安全评审 | 权限方案评审并后端实现后回归 |
| 本体/指标页面既有弹窗脏表单探测 | **DOM 检测已实现** | 既有子组件弹窗不归本包文件 owner，采用只读 DOM 检测 `.ant-modal-wrap` | — | 若后续 NAV-03 统一弹窗管理可替换为显式回调 |
| `ProcurementPendingDeliveryPage.test.tsx`（既知 flaky） | **本次通过（未修改）** | 单独复跑 exit 0（5 tests）；全量覆盖率亦通过 | — | 如 CI 复现按既有跟踪处理 |

未发现接口破坏或后端回归；未跳过任何指定测试；只读降级（非 admin）明确未签为写入通过。

---

## 11. i18n 键清单（`// --- NAV-05 ---`，zh-CN / en-US 各 81 键，键集一致）

`nav05.perspective.*`(7): `switcherLabel, business, technical, dirtyTitle, dirtyContent, dirtyOk, dirtyCancel`
`nav05.groups.*`(11): `businessArchitecture, businessSemantics, businessMetrics, businessWorkbench, businessGovernance, techIngest, techOntology, techOntologyGov, techSemantics, techQuality, techLineage`
`nav05.nav.*`(15): `label, empty, p1Badge, p1Restricted, p1Owner, p1OwnerHint, p1GovernanceTask, p1GovernanceTaskHint, p1MetricDefinition, p1MetricDefinitionHint, noAuthorizedEntry, p1EntryWorkbench, p1EntryKpiGovernance, p1EntrySemanticRelease, p1QualityGovernance`
`nav05.leaves.item.*`(18): `dataDomains, businessObjects, kpiCatalog, kpiGovernance, objectWorkbench, localImport, ontology, ontologyProperties, discoveryReview, semanticRelease, features, entityMapping, adminFeatureRules, dataQuality, dataQualityRuleParams, dataQualityGenerate, dataQualityReport, lineage`
`nav05.objectCard.*`(6): `pending, responsibility, status, primaryDomain, attachedDomains, nameFallback`
`nav05.businessObject.*`(2): `readOnlyTitle, readOnlyDesc`
`nav05.ontology.*`(4): `businessTitle, businessReadOnlyTitle, businessReadOnlyDesc, businessTabHint`
`nav05.workbench.*`(14): `businessNoticeTitle, businessNoticeDesc, technicalFieldsLocked, draftBlocks, technicalMapping, technicalMappingHint, quickEntriesTitle, quickEntriesNote, quickOwnerLabel, quickOwnerAction, quickGovernanceLabel, quickMetricLabel, quickMetricAction, quickRestricted`
`nav05.kpiCatalog.*`(2): `businessNoticeTitle, businessNoticeDesc`
`nav05.dataDomain.*`(2): `businessTitle, businessNotice`

（总计 7+11+15+18+6+2+4+14+2+2 = 81 键；以双语键集单测 `dataPerspective.test.tsx > nav05 双语字典一致` 为准。）

---

## 12. 下游可启动范围

- **NAV-03**：可基于本包 `DataPerspectiveProvider` / `DataCenterNav` / `PerspectiveSwitcher` 接入七中心外壳插槽；接入后回归本包 `dataPerspective*` 测试与 `docs/nav/evidence/NAV-03.md`。
- **NAV-08**：页面级用例（本包两份测试）已覆盖双视角、字段白名单/冲突/草稿阻塞、筛选恢复；可在此基础上补真实浏览器 E2E（`nav-centers.spec.ts` 归 08）。
- **NAV-02**：本包契约消费与 `docs/nav/contract.md` §4/§7 对齐；联调时用真实 `/api/v1/menu-config/navigation` 替换 fixtures。
