# NAV-06 · 应用目录与采购协同工作区（证据与结论）

> 状态：**DONE_WITH_CONCERNS**（P0 代码、定向测试、全量覆盖率与构建全部通过；真实浏览器/多身份实测与 NAV-03 运行时挂接待验，P1 单列）
> 日期：2026-12-28 ｜ 分支：`nav/nav-06` ｜ worktree：`.worktrees/nav-06`
> 任务书核对基准：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（已过时，按 NAV-01 基线漂移说明处理）
> 实际基线（`origin/main`）：`b63c7a93ec13d42e19a763e635ea518b5863f409`
> 本包开发基点（NAV-01 契约冻结提交 / `HEAD~2`）：`0cbb37e65f5e3dfd7ea2d5302e9f3673465dd67a`
> 本包代码候选：`71892547`（feat）+ `a55b5c43`（test）；本证据随 `docs(nav-06)` 提交
> 未 git push / 未开 PR / 未合并 / 未动生产；未改后端代码/迁移（alembic head 仍 `0233`）；未改 `App.tsx`、共享导航/布局、theme、`api/menuConfig.ts`；未改 #338 运行时规则逻辑。

---

## 1. 复用项（只读核对，未改原逻辑）

| 复用对象 | 用途与复用方式 | 核对结论 |
|---|---|---|
| `GET /api/v1/me/ai-applications`（`me_ai_applications.py` / `listMyApplications`） | 已发布且当前用户可运行的目录：复用现有 `listMyAiApplications` + `useAiAppDirectory` / `useAiAppDirectoryStore`（按身份隔离、404=能力关闭、失败显式 error、批量一次请求） | **复用**；目录不新增 API 导出函数、不新增应用实体/授权码；未改 `api/aiApplications.ts` |
| `GET /api/v1/menu-config` + `useMenuConfig` | 未传 `leaves` 时回退旧菜单取有效叶（EMPTY/loading/error/retry 语义沿用）；`menuItemsToLeaves` 仅做 placement/flag 标注 | **复用**；未改 `api/menuConfig.ts` / `hooks/useMenuConfig.ts` |
| `AiApplicationsPage.tsx`（`/admin/ai-applications`） | 应用设计入口指向原管理页；设计器向导仍在页内 | **复用**；实核 `backend/app/api/v1/ai_applications.py::requireDesignerEnabled` 仅闸 `/designer/*` 向导端点，原管理页与已存草稿保留 ⇒ 目录设计入口按 `ENABLE_AI_APPLICATIONS` + 原授权叶 `item.aiApplications` 控制，不因 `ENABLE_AI_APP_DESIGNER` 隐藏 |
| `ProcurementCopilotPage` / `ProcurementAgentCatalogPage` / `ProcurementPendingDeliveryPage` / `ProcurementChasePage` / `ProcurementRfqPage` / `ProcurementBindingsPage` / `ProcurementKnowledgePage` | 采购七条旧路径与页面原样复用 | **复用**；本包未改任何 `Procurement*` 页面/路由 |
| `utils/procurementPermissions.ts` | 既有采购写操作/审批角色裁剪继续生效 | **复用**；未改 |
| `src/pages/research/*`、`AgentRegistryPage` / `AgentRuntimePage` / `AgentOrchestrationPage` / `AgentTaskPage` | 研究历史/对比/报告与 Agent 管理原上下文保留；目录按有效叶给出沿用原入口链接 | **复用**；未改原页面/路由 |
| 首页/侧栏收藏（`useHomeFavorites` / `login` 菜单码） | 工作区收藏复用同一收藏码（菜单 code），与有效叶取交集 | **复用**；已撤权收藏不渲染、不暴露应用 |
| `api/agentOrchestrationApi.ts::listOrchestrations` | 仅 legacy 菜单来源且有效叶含编排/任务叶时作为 `ENABLE_AGENT_ORCHESTRATION` 探测（登录可调只读）：404=关闭，成功=开启，其他错误显式报错可重试；新导航来源（已按开关过滤）不探测 | **复用**；未新增 api 函数、未改该文件 |

> 未修改文件核对：`git diff --stat 0cbb37e6..HEAD -- backend` 为空；`git diff --name-only 0cbb37e6..HEAD` 仅下列本包文件。

---

## 2. 改动文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `frontend/src/components/applications/applicationDirectoryModel.ts` | 新增（425 行） | 纯模型：采购工作区子页定义与契约顺序（copilot > agents > pending > chase > rfq > bindings > knowledge）、目录卡片/设计/Agent/研究入口组装、路径边界高亮、旧菜单叶映射、隐藏/未授权过滤、`ENABLE_*` flag 门控 |
| `frontend/src/components/applications/ApplicationDirectoryPage.tsx` | 新增（592 行） | 可独立挂载的应用目录页（候选 `/applications`）：复用已发布应用目录 + 单一采购协同卡片 + 设计/Agent/研究入口；身份×开关矩阵；loading/error/retry/empty；显式 leaves 零旧菜单请求 |
| `frontend/src/components/applications/ProcurementWorkspace.tsx` | 新增（454 行） | 采购协同工作区局部导航壳 `ProcurementWorkspaceLayout` 与入口重定向 `ProcurementWorkspaceRedirect`：按有效工作区叶渲染、默认 Copilot/首个合法子页、保留旧路径/收藏/高亮/返回目录/应用内深链；无授权 403；legacy 回退 |
| `frontend/src/i18n/zh-CN.ts` | 修改（仅文件末尾 `// --- NAV-06 ---` 块，+88 行） | 新增 70 个 `applicationDirectory.*` 键（见 §7）；未改其他区块 |
| `frontend/src/i18n/en-US.ts` | 修改（仅文件末尾 `// --- NAV-06 ---` 块，+99 行） | 与 zh-CN 键集合逐键同步（70 个），未改其他区块 |
| `frontend/src/tests/applicationDirectory.test.tsx` | 新增（598 行） | 目录组件身份×开关矩阵、404 关闭、失败态/重试、空态、legacy 编排开关探测、请求次数、navigation 来源 |
| `frontend/src/tests/applicationDirectoryModel.test.tsx` | 新增（313 行） | 纯模型聚合/隐藏三项/高亮、设计/使用互不推导、编排开关矩阵、旧路由与 seed 路径回归、NAV-06 i18n 同步 |
| `frontend/src/tests/applicationDirectoryWorkspace.test.tsx` | 新增（424 行） | 工作区局部导航顺序/高亮/深链/返回目录、撤权收藏过滤、无授权、legacy 加载/错误/重试、请求次数、入口重定向 |
| `frontend/src/tests/applicationDirectoryChase.test.tsx` | 新增（194 行） | 催货确认（approve）与取消（cancel + 意见弹窗）用模块级隔离测试替身，不向真实 SRM 发单 |
| `docs/nav/evidence/NAV-06.md` | 新增 | 本文件 |

未改动：`frontend/src/App.tsx`、共享导航/布局/theme、`frontend/src/api/*.ts`（含 `api/menuConfig.ts`）、后端与 alembic 迁移、任何既有测试文件（含 flaky `ProcurementPendingDeliveryPage.test.tsx` 未修改）。

---

## 3. 命令、退出码与用例数

执行目录：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-06/frontend`

| # | 命令 | 退出码 | 结果摘要 |
|---|---|---:|---|
| 1 | `npm test -- applicationDirectory procurementMenu procurementPermissions` | **0** | 6 test files passed；**47 tests passed**：`applicationDirectory.test.tsx` 13、`applicationDirectoryModel.test.tsx` 8、`applicationDirectoryWorkspace.test.tsx` 11、`applicationDirectoryChase.test.tsx` 3（NAV-06 新增 = **35**）；`procurementMenu.test.ts` 4；`procurementPermissions.test.ts` 8 |
| 2 | `npm run build` | **0** | `tsc -b && vite build` 成功（4603 modules transformed，`built in 6.20s/9.64s`；仅既有 chunk 体积提示） |
| 3 | `npm run test:coverage`（全量 `vitest run --coverage`） | **0** | 368 test files / **3740 tests** passed；摘要无 `Errors` 行；All files：stmts 89.48% / branch 83.06% / **funcs 83.26%** / lines 89.48%（门槛 80%）；NAV-06 `components/applications`：stmts 95.3% / branch 93.14% / **funcs 92.98%** / lines 95.3%（Page funcs 91.66%、Workspace 89.47%、Model 100%） |
| 4 | `npm test -- ProcurementPendingDeliveryPage`（既有 flaky 单独重跑） | **0** | 1 file / 5 tests passed（未修改该测试） |
| 5 | `npm test -- listPaginationTemplate i18n.test v152_app02_entry FeatureAccessGating ProcurementChaseExport ProcurementRfqPage procurementChaseApi AppLayout navigationAdapter menuI18n` | **0** | 14 files / 215 tests passed（守卫、既有采购/应用/路由回归） |
| 6 | `npx tsc -b` | **0** | 类型检查通过 |
| 7 | `git diff --stat 0cbb37e6..HEAD -- backend` | **0** | 空输出（后端/迁移零改动） |

> 脱敏日志：上述命令输出摘要已记录；原始日志保留在本机 `/tmp/nav06_*.log`（不含令牌/生产数据）。无真实浏览器截图（见 §8 待验）。

---

## 4. 身份 × 开关矩阵（测试覆盖）

| 身份/有效叶场景 | 开关 | 目录与工作区表现 | 用例位置 |
|---|---|---|---|
| 仅催货叶（`item.procurementChase`） | `ENABLE_AI_APPLICATIONS` 关闭 / 开启未授权（`/me/ai-applications` 200 空；未传显式开关且服务端 404 亦按关闭） | 采购协同卡片显示（“1 项”），进入直达 `/procurement/chase`；不显示源绑定（bindings）；无已发布应用卡、无设计/Agent/研究入口；无越权卡片 | `applicationDirectory.test.tsx`「开启未授权…」「服务端 404…」「ENABLE_AI_APPLICATIONS 关闭…」 |
| 全授权（设计叶 + 采购 4 叶 + Agent 注册/运行 + 编排/任务 + 研究会话/对比） | `ENABLE_AI_APPLICATIONS=true`、`ENABLE_AGENT_ORCHESTRATION=true` | 已发布应用卡片（版本 v{n}）→ `/chat?appKey=…` 深链；采购协同默认 Copilot；设计/Agent/研究入口按授权出现 | `applicationDirectory.test.tsx`「开启有权…」 |
| 只有设计授权叶 | AI 开关关闭 / 开启（含 `ENABLE_AI_APP_DESIGNER=false`） | 开关关闭 ⇒ 无设计入口且无采购卡片（空态）；开关开启 ⇒ 设计入口显示（设计器旗标关闭不影响原管理页入口）；不推导采购卡片 | `applicationDirectory.test.tsx`「设计权与使用权互不推导…」 |
| 只有采购授权叶 | `ENABLE_AI_APPLICATIONS=false` | 采购卡片照常显示并可进入（关闭设计开关不阻断采购使用），设计入口隐藏 | 同上 |
| Agent 注册/运行/编排/任务叶 | 编排开关：关闭 / 开启未授权（无编排叶）/ 开启有权 | 关闭 ⇒ 编排/任务隐藏，Agent 注册/运行保留；开启无授权叶 ⇒ 隐藏；开启有权 ⇒ 显示；legacy 来源探测 404=关闭、200=开启、其他=显式错误+重试；navigation 来源不探测 | `applicationDirectory.test.tsx`「ENABLE_AGENT_ORCHESTRATION 矩阵…」「legacy 菜单来源 + 编排开关未知…」「navigation 来源…」；`applicationDirectoryModel.test.tsx` |
| 无任何授权 / 菜单失败 / 应用目录失败 | 任意 | 无授权且全空 ⇒ 「暂无可用应用」空态；菜单失败/应用目录失败 ⇒ 中文错误 + 重试（不冒充空结果，采购卡片保留） | `applicationDirectory.test.tsx`「失败不冒充空结果」相关 3 例 |
| 已撤权收藏（`favoriteCodes` 含 `item.procurementBindings`，有效叶仅催货） | 任意 | bindings 不渲染导航/星标，不暴露应用；仅催货收藏星标可用 | `applicationDirectoryWorkspace.test.tsx`「只有催货叶…」；legacy 收藏 store 测试 |

---

## 5. 采购核心链路与旧链接回归

1. **卡片直达 / 默认子页 / 无权取首个合法子页**
   - 契约顺序 `copilot > agents > pending-delivery > chase > rfq > bindings > knowledge`；`resolveProcurementEntryPath` 与 `ProcurementWorkspaceRedirect` 均按此顺序：默认 Copilot；仅催货 ⇒ `/procurement/chase`；有 pending + chase ⇒ pending；无授权叶 ⇒ 403（不重定向）。
   - 隐藏三项（rfq/bindings/knowledge）仅在有效叶真实存在时才出现，聚合不注入；入参 `visible=false` 被过滤。
2. **旧采购链接回归**
   - `App.tsx` 旧路由逐条断言仍在：`procurement/{rfq,chase,bindings,knowledge,agents,copilot,pending-delivery}`、`research`、`research/history`、`research/compare`、`research/:id`、`research/:id/report`、`agents`、`agents/run`、`agent-orchestrations`、`agent-tasks`、`admin/ai-applications`。
   - `seed_menu_config.py` 中 7 个采购叶 code/path 与模型路径逐字一致；工作区导航点击仍跳旧路径 `/procurement/*`；返回目录跳 `/applications`；应用内深链 `/procurement/pending-delivery?supplierKeys=F109` 保留 query 并高亮待到货；未知/未授权路径不高亮、不回落首个（未授权已知采购路径给出中文提示）。
   - 研究历史/对比/报告与 Agent 管理页面/路由未改，原上下文保留。
3. **业务确认、数据范围、来源、锁定版本复用**
   - 未改 `ProcurementChasePage` / `useFeatureAccess` / `ProcurementCopilotPage`（数据范围/来源/引用/场景确认逻辑原样）。
   - 已发布应用卡仅跳 `/chat?appKey=<key>`（既有聊天页进入时重新 resolve、按会话锁定版本），目录不预解析、不缓存版本号当授权；`applicationDirectory.test.tsx` 断言 `resolveMyAiApplication` 0 次。
   - 回归命令 #5 覆盖 `FeatureAccessGating`（表级数据范围）、`v152_app02_entry`（应用 resolve/sessions/锁定版本/撤权提示）、`ProcurementChaseExport`、`ProcurementRfqPage` 等 215 用例。
4. **催货确认与取消（隔离测试替身，不向真实 SRM 发单）**
   - `applicationDirectoryChase.test.tsx` 以 `vi.mock("../api/procurementChase")` 替换全部催货 API（含 `sendChaseDraft` / `createChaseFromPending`），并用测试身份 admin/operator：
     - `READY_TO_SEND` 取消：打开意见弹窗、输入意见 ⇒ `decideChase(id, "cancel", "先暂停")`；`sendChaseDraft` 未调用；`listChaseDrafts` 3 次（初始 1 + 既有 `runAction` reload + 意见弹窗 `onOk` reload，**现有页面行为未改**）。
     - `PENDING_APPROVAL` 审批确认：点击「审批通过」⇒ `decideChase(id, "approve")`；`sendChaseDraft` / `createChaseFromPending` / `downloadChaseDraft` 均未调用。
     - 非管理员只有只读：详情不出现审批/取消/发送动作，`decideChase` / `sendChaseDraft` 未调用。
   - 无真实网络/SRM 调用：整组用例仅访问模块级替身。
5. **无权直达与接口调用按既有权限拒绝**
   - 本包未新增/放宽任何后端接口或授权码；后端既有守卫保持（如 `procurement_chase.py` / `procurement_bindings.py` 的 `requireAdmin`，`menu_config` 的 `resolveVisibleMenuCodes`）。
   - 前端仅做入口聚合与呈现：无授权叶不渲染导航/卡片/星标；工作区无授权叶返回 403 占位且不渲染子页；未授权直达路径不高亮、不回落；未在客户端伪造授权或绕过 API。

---

## 6. 模拟请求次数（测试断言）

| 场景 | 断言 |
|---|---|
| 目录（显式 leaves + 显式开关 + 1 个已发布应用） | `listMyAiApplications` **1** 次；`resolveMyAiApplication` **0** 次；旧 `fetchMenuConfig` **0** 次；`listOrchestrations` **0** 次 |
| 目录（`ENABLE_AI_APPLICATIONS` 显式关闭 + 采购叶） | `listMyAiApplications` **0** 次；采购卡可用 |
| 目录（legacy `/menu-config` + 编排叶 + 开关未知） | `fetchMenuConfig` **1** 次；`listOrchestrations` **1** 次；其他错误重试后 **2** 次；404/失败不冒充空结果 |
| 目录（navigation 来源 + 编排叶，新导航已按开关过滤） | `listOrchestrations` **0** 次 |
| 应用目录失败重试 | `listMyAiApplications` 初始 1 次 + 重试 1 次 = **2** 次 |
| 工作区（显式 leaves + 显式收藏） | `fetchMenuConfig` **0** 次；`fetchHomeFavorites` **0** 次；`saveHomeFavorites` **0** 次 |
| 工作区（legacy 菜单 + 默认收藏 store） | `fetchMenuConfig` **1** 次；`fetchHomeFavorites` **1** 次；撤权收藏被交集过滤 |
| 工作区（legacy 菜单失败重试） | `fetchMenuConfig` 初始 1 次 + 重试 1 次 = **2** 次 |
| 催货取消动作 | `listChaseDrafts` 初始 1 + 动作后现有双 reload = **3** 次；`decideChase` 1 次；`sendChaseDraft` 0 次 |

---

## 7. 挂接说明与依赖 NAV-03（A 线）

> 本包**未改 `App.tsx`**；以下为 NAV-03 接入所需的插槽与 props 说明，组件均可独立挂载。

1. **应用目录路由（候选 `/applications`）**
   - NAV-03 在受保护 `AppLayout` 子路由中挂接：`<Route path="applications" element={<ApplicationDirectoryPage />} />`。
   - 建议将 `GET /menu-config/navigation` 的有效叶转为 `ApplicationLeafInput[]`（`{code, path, placement, flag, visible}`）传入 `leaves`，并传 `leavesSource="navigation"`；`flags` 可按需显式传入 `{enableAiApplications, enableAgentOrchestration}`（不传时：AI 应用开关由 `/me/ai-applications` 状态推断，legacy 编排开关仅在含编排叶时探测一次）。
   - 不传 `leaves` 时组件自带 legacy 回退（调用旧 `/menu-config`，1 次请求），因此新导航开关关闭时也能独立工作；不额外要求设计权限或新增目录授权。
   - 目录内设计入口 `/admin/ai-applications`（受 `ENABLE_AI_APPLICATIONS` + 原授权叶 `item.aiApplications` 控制）；Agent 编排/任务入口受 `ENABLE_AGENT_ORCHESTRATION`；研究与 Agent 原入口链接按有效叶展示。
2. **采购协同工作区布局（保留旧路径）**
   - 推荐挂接（旧 URL 不变）：
     ```tsx
     <Route path="procurement" element={<ProcurementWorkspaceLayout />}>
       <Route index element={<ProcurementWorkspaceRedirect />} />
       <Route path="copilot" element={<ProcurementCopilotPage />} />
       <Route path="agents" element={<ProcurementAgentCatalogPage />} />
       <Route path="pending-delivery" element={<ProcurementPendingDeliveryPage />} />
       <Route path="chase" element={<ProcurementChasePage />} />
       <Route path="rfq" element={<ProcurementRfqPage />} />
       <Route path="bindings" element={<ProcurementBindingsPage />} />
       <Route path="knowledge" element={<ProcurementKnowledgePage />} />
     </Route>
     ```
     `ProcurementWorkspaceLayout` 内含 `<Outlet />`；`ProcurementWorkspaceRedirect` 用于默认 Copilot / 首个合法子页 / 无授权 403。
   - 可传入 `leaves`（同目录，`leavesSource="navigation"`）与 `directoryPath`（默认 `/applications`）；收藏默认使用共享 `useHomeFavorites` store（与旧侧栏同一收藏码；如 03 外壳已加载可传 `favoriteCodes`/`onToggleFavorite` 避免重复订阅请求）。
   - 若不包裹旧路由，也可单独挂 `<ProcurementWorkspaceRedirect />` 在 `/procurement` 根；局部导航组件支持 `currentPath`/props 受控挂载。
3. **依赖关系**
   - 与 NAV-02（B）：新导航 `leaves`/`flag` 形状联调；在 02 合入前 legacy 回退可用（旧 `/menu-config` 不含 flag 过滤，因此前端按 `KNOWN_LEAF_FLAGS` 做开关门控/探测）。
   - 与 NAV-03（A）：`/applications` 路由与 `/procurement` 布局/重定向接入由 03 统一修改 `App.tsx`；本包交付可独立挂载组件与测试。本包未改 `api/menuConfig.ts`、共享导航/布局/theme。
4. **i18n 键清单（zh-CN / en-US 同步，共 70 个，集中在 `// --- NAV-06 ---` 块）**
   - 顶层：`applicationDirectory.{title, subtitle, introTitle, introDescription, loading, retry, empty, menuError, publishedLoading, publishedError, appsRetry, orchestrationError, orchestrationRetry, backToDirectory}`
   - 分组：`applicationDirectory.sections.{published, procurement, design, agents, research}`
   - 已发布：`applicationDirectory.published.{version, enter, enterHint, noDescription, total, appKeyLabel}`
   - 采购卡片：`applicationDirectory.procurement.{name, description, enter, authorizedCount, leavesLabel}`
   - 工作区：`applicationDirectory.workspace.{title, navLabel, outOfScope, favoriteAdd, favoriteRemove, favoriteError, noAccessTitle, noAccessDescription}`
   - 子页：`applicationDirectory.leaf.{copilot, copilotDesc, agents, agentsDesc, pendingDelivery, pendingDeliveryDesc, chase, chaseDesc, rfq, rfqDesc, bindings, bindingsDesc, knowledge, knowledgeDesc}`
   - 入口：`applicationDirectory.entries.{design, designDesc, agents, agentsDesc, agentRuntime, agentRuntimeDesc, agentOrchestration, agentOrchestrationDesc, agentTasks, agentTasksDesc, research, researchDesc, researchCompare, researchCompareDesc, enter}`
   - 重定向：`applicationDirectory.redirect.{checking, noAccessTitle, noAccessDescription}`

---

## 8. 待验 / 未通过项 / P1 单列

### 待验（未阻塞本包代码与单测）
1. **真实浏览器 + 多身份实测**：当前环境未具备真实浏览器/多身份联调；未伪造截图或实测证据。
   - 待验内容：普通采购用户 / 仅催货用户 / 设计授权用户 / 无权限用户 × 两开关（关、开未授权、开有权）走查 `/applications`、采购工作区、旧采购链接、收藏、返回目录、深链。
   - 责任人：C（NAV-06）+ A（NAV-03 挂接）+ D（NAV-08 联合验收）。
   - 复跑条件：NAV-02 新导航与 NAV-03 `App.tsx` 挂接合入候选版本后，启动测试服务与测试库/测试身份（禁生产），按 §4 矩阵执行浏览器用例；已有单测可用 `npm test -- applicationDirectory` 复跑。
2. **NAV-03 运行时挂接**：`/applications` 路由与 `/procurement` 工作区布局/重定向尚未接入 `App.tsx`（按边界由 03 负责）；当前候选路由在真实应用中尚不可达。复跑条件：03 挂接后执行浏览器走查 + `npm run build`。
3. **NAV-02 新导航联调**：`leavesSource="navigation"` 的真实响应形状联调待 02 合入后复跑（legacy 回退已测）。

### 未通过项
- 代码、定向测试、全量覆盖、构建：**无未通过项**。
- 上述真实浏览器/多身份与下游挂接属**验证受阻/待下游**，不计入已通过。

### P1 单列（未在本包扩展）
- **P1-1 其他应用发布状态**：研究与 Agent 管理当前在目录中以“沿用原入口”快捷链接呈现（按有效叶/开关门控）；后端对研究/Agent 无发布/版本/灰度契约，正式“发布状态徽标”未实现（不伪造状态、不改后端）。
- **P1-2 其他应用快捷入口完善**：除采购与已发布 AI 应用外的其他运行契约应用，如后续提供发布/运行目录接口，可按同一授权入口聚合模式补卡片；本包未新造应用实体或授权码。
- **P1-3 其他**：真实浏览器 E2E 脚本落地（`nav-centers.spec.ts` 归 NAV-08；本包未新增 e2e）。

---

## 9. 下游可启动范围与阻塞

- **NAV-03（A）**：可立即按 §7 挂接 `ApplicationDirectoryPage` 与 `ProcurementWorkspaceLayout`/`ProcurementWorkspaceRedirect`；props 与路由说明已冻结于本文件。
- **NAV-08（D）**：可按 §4 矩阵编写/执行浏览器用例；已有 NAV-06 单测 35 例作为回归基线。
- **NAV-02（B）**：合入后请将新导航叶（含 `placement/flag`）传入 `leaves`；无需改本包组件。
- **阻塞**：无代码阻塞；仅真实浏览器/多身份与下游挂接待验。P1 需产品确认后另行排期。

---

## 10. 新增测试文件 / 节点清单（交 B5）

| 测试文件 | describe 节点 | it 数 |
|---|---|---:|
| `frontend/src/tests/applicationDirectory.test.tsx` | `NAV-06 应用目录身份×开关矩阵`（6）；`NAV-06 应用目录失败态与请求次数`（7） | 13 |
| `frontend/src/tests/applicationDirectoryModel.test.tsx` | `NAV-06 应用目录模型（授权入口聚合）`（5）；`NAV-06 旧采购/研究/Agent 链接回归与 i18n 同步`（3） | 8 |
| `frontend/src/tests/applicationDirectoryWorkspace.test.tsx` | `NAV-06 采购协同工作区局部导航`（5）；`NAV-06 采购协同工作区 legacy 回退与请求次数`（3）；`NAV-06 采购协同工作区入口重定向`（3） | 11 |
| `frontend/src/tests/applicationDirectoryChase.test.tsx` | `NAV-06 催货确认与取消（隔离测试替身）`（3） | 3 |
| **合计** | 9 个 describe | **35** |

> 既有测试 `procurementMenu.test.ts`（4）、`procurementPermissions.test.ts`（8）未修改，随验证命令一并回归；`ProcurementPendingDeliveryPage.test.tsx` 未修改，单独重跑通过。
