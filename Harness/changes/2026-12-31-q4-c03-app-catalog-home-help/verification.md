# Q4-C03 · verification（验证与证据）

> 环境：worktree `.worktrees/q4-c03`，基点 `430080a7`；
> 前端依赖 `frontend/node_modules` 软链到主仓库；后端 `backend/.venv`。
> **真实页验收**：隔离后端 `127.0.0.1:8025`（`ENABLE_NAV_CENTERS=true ENABLE_AI_APPLICATIONS=true`）
> + 专用库 `localhost:5434/qa_metadata_test_q4c03` + Vite `localhost:5185` + Playwright Chromium。
> 共享栈 `5433 / 8000 / 5173`：**零访问、零写入**。
> 日期 2026-12-31 ｜ **本包不代签、不发布、不合并、不推 main、不开 PR**

## 1　静态检查与定向回归

| 检查 | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 类型检查 | `cd frontend && npx tsc -b` | 0 | **零错误** ✓ |
| 定向单测 | `cd frontend && npx vitest run src/tests/applicationDirectory.test.tsx src/tests/applicationDirectoryNavigation.test.tsx src/tests/applicationDirectoryModel.test.tsx src/tests/applicationDirectoryWorkspace.test.tsx src/tests/applicationDirectoryChase.test.tsx src/tests/HomeDashboardPage.test.tsx src/tests/navSampleScope.test.tsx src/tests/navSampleScopeApply.test.tsx src/tests/HelpDrawer.test.tsx src/tests/navigationRouteIntegration.test.tsx src/pages/__tests__/v152_app02_entry.test.tsx` | 0 | **11 文件 / 131 用例全过** ✓ |
| 空白检查 | `git diff --check` | 0 | 干净 ✓ |

> 遵循并行纪律：**只跑本包相关用例文件，未跑全量**（同机另有 A04/C01 在跑）。

## 2　真实页面实拍（非 mock）

**起栈**（均在专用库/本地端口，取证后已停）：

1. 专用库 seed（幂等脚本，仅写 5434/qa_metadata_test_q4c03）：
   `.venv/bin/python -m scripts.seed_rbac` → `3 rows ensured`
   → `.venv/bin/python -m scripts.seed_menu_config` → `106 rows upserted`
   → `.venv/bin/python -m scripts.seed_ai_applications_menu` → `1 rows inserted`
   → 专用库内 `UPDATE users SET must_change_password=false WHERE username='admin'`（仅供本地实拍登录）
2. 后端：`.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8025`（env 开启 `ENABLE_NAV_CENTERS`、`ENABLE_AI_APPLICATIONS`）
3. 前端：`vite --config .vite.q4c03.config.mjs`（端口 5185，`/api` 代理到 8025；临时配置取证后已删除）
4. 浏览器：Playwright Chromium（`playwright-core`），真实登录 `admin` → 真实 API → 真实页面

### 2.1 应用目录（`/applications`，1440×900，zh-CN 浅色）

证据：`evidence/shots/applications-admin-1440x900.png`、`evidence/probe-c03.json`

| 判据 | 实测 | 结论 |
|---|---|---|
| 页标题 / 副标题 / 帮助入口 | `h1 = 应用目录`；副标题可见；`ui02-app-directory-help-trigger` 存在 | ✓ |
| **自适应网格 / 单卡不拉满整行** | 采购网格 `display: grid`，`grid-template-columns: 346.656px 346.672px 346.672px`（网格宽 1068px）；单卡宽 **346.656px**（≠ 1068px） | ✓（D-01） |
| 各分区卡片入网格 | testid：`procurement-grid` / `design-grid` / `agents-grid` / `research-grid` 均在；Agent 管理 2 卡同排 | ✓（D-01） |
| **工程文案清理** | 页面文本无「沿用原」「ENABLE_AGENT_ORCHESTRATION」「应用标识」；入口卡仅名称 + `进 入` | ✓（D-04） |
| 采购协同仅一张授权卡 | `application-directory-procurement-card` ×1；「已授权子功能 4 项」；子页标签 Copilot/智能体目录/待到货/催货管理 | ✓（D-09） |
| 设计 / Agent / 研究分区 | `应用设计中心`、`Agent 注册/管理`、`Agent 运行`、`研究分析`、`研究对比` | ✓（D-08 分区） |
| 帮助正文为操作步骤 | 抽屉文本：`这里显示什么 / 已发布应用 → 进入应用 / 采购协同 → 进入采购协同 / 应用设计 / Agent 管理 / 研究分析 → 进入` | ✓（D-05） |
| HelpDrawer 焦点返回 | 打开帮助 → Esc 关闭后 `document.activeElement = ui02-app-directory-help-trigger` | ✓（D-18） |
| 控制台 | `consoleErrors = []` | ✓ |

### 2.2 应用目录 暗色 / 窄屏（390×844）

证据：`evidence/shots/applications-dark-1440x900.png`、`evidence/shots/applications-390x844.png`、`probe-home-favorites.json`

| 判据 | 实测 | 结论 |
|---|---|---|
| 暗色渲染 | 卡片/文字/导航正常，未出现白底刺眼块（图） | ✓ |
| 390 窄屏 | `grid-template-columns: 342px`（单列）；`scrollWidth = 390 = innerWidth`（无横向溢出） | ✓ |
| 暗色不挂样板作用域 | 由 `useNavSampleScope`（`!isDark`）既有契约保证，样式走主题变量 | ✓ |

### 2.3 首页（`/home`，1440×900，zh-CN）

证据：`evidence/shots/home-admin-1440x900.png`、`home-favorites-collapsed/expanded-1440x900.png`、`home-dark-1440x900.png`、`evidence/probe-home-favorites.json`、`evidence/probe-c03.json`

| 判据 | 实测 | 结论 |
|---|---|---|
| 问答入口 | `home-qa-entry` 存在，文案「智能问答」，点击跳转 `/chat`（单测 `HomeDashboardPage.test.tsx` 断言路由） | ✓（D-11） |
| 收藏与最近使用分开 | 「常用功能」卡与「近期提问」卡并存、数据独立 | ✓（D-13） |
| **常用默认 8 项可展开** | 真实 API `PUT /api/v1/home/favorites` 写入 12 个菜单码（HTTP **200**）→ 首页折叠态 `linkCount = 8`，按钮「显示全部 12 项」`aria-expanded=false` → 点击后 `linkCount = 12`，按钮「只看前 8 项」`aria-expanded=true` → 再点回 8 | ✓（D-10） |
| 无待办紧凑 | 「流程待办」仅一行「暂无待办」；收藏卡在 8 项上限内不再撑高整行 | ✓（D-14） |
| 首页应用与目录同源 | 同 admin 身份：首页「我的 AI 应用=暂无可用应用」，目录无「已发布应用」分区但有采购等菜单入口 ⇒ 同一 store/端点，差异仅口径（只有已发布 AI 应用 vs 菜单授权入口） | ✓（D-15） |
| 指标行按权限 | 真实 `/home/overview` 下发值渲染（文档 0/待办 0/质量 0/本体资产 5/数据源 0）；后端按可见数据源/密级过滤（代码审查） | ✓（D-16，受限账号实拍待验） |
| 暗色 | 图 `home-dark-1440x900.png` | ✓ |
| 控制台 | 出现 `429 /messages/unread-count`（连续多次登录+刷新触发本地限流，属消息铃铛轮询，**与本包改动无关**；页面功能不受影响） | 如实记录 |

> ⚠️ 上述 429 噪音来自本地反复重载，非本包功能缺陷；正式复拍由 C04/D 线单次会话取证时应无此现象。

## 3　既有测试按新口径更新（**按任务书要求，不是掩盖**）

| 文件 / 用例 | 旧断言 | 新断言 | 依据 |
|---|---|---|---|
| `applicationDirectory.test.tsx`「UI-02：页面说明…」 | 帮助含「这里汇总你已获权使用的应用与入口」工程说明 | 帮助含 3 条操作步骤（`listitem` ×3）且无「服务端运行目录/有效菜单授权叶」 | 任务书 §2.3 / UI-V11 §3.3「帮助改为用户操作步骤」 |
| `applicationDirectory.test.tsx`「全部为空…」 | `leaves=[]` ⇒ `application-directory-empty`「暂无可用应用」 | `leaves=[]` ⇒ `application-directory-unauthorized`「暂无授权菜单」；另新增 `leaves=[item.chat]` ⇒ `application-directory-empty`「暂无可用应用」 | 任务书 §2.1「区分目录空、无权与加载失败」 |
| `applicationDirectoryNavigation.test.tsx`「navigation 无授权空叶…」 | 同上旧断言 | 改 `application-directory-unauthorized`「暂无授权菜单」；另加空目录用例 | 同上 |

> 其余既有用例（采购单卡、授权互不推导、开关矩阵、请求次数、HelpDrawer 5 用例、
> `v152_app02_entry` 21 用例、`navigationRouteIntegration` 8 用例等）**原样通过**。

## 4　UI-V12 帮助与提示分类登记（范围页）

| 页面 | 工程文案 | 操作帮助 | 就地风险 / 失败提示 |
|---|---|---|---|
| `/applications` | **已清理**：入口卡去掉「沿用原…/ENABLE_*」，已发布卡去掉内部 appKey | 抽屉内 3 步操作步骤（D-05） | 菜单/已发布应用/编排/叶加载失败 → 错误 Alert + 重试（保留）；未授权 vs 空目录 vs 失败三态区分（D-06）；无删除/共享写入 |
| `/home` | 无开关名/内部配置键；角色码标签为既有原型展示 | 无长篇说明（无需抽屉） | 待办降级「需使用正式账号查看」；收藏保存失败 toast；overview 失败整页重试；应用加载失败独立重试（保留） |
| `/procurement/*`（引用，不改） | 叶描述为业务说明；仅 `错误详情：` 原始错误串（排障信息）保留 | 无长说明 | 越权 `procurement-workspace-out-of-scope` 警告、无权 Result 403、菜单失败重试（保留；归 C04 复拍） |

> 删除/授权变更/共享写入影响与表单校验提示位于管理页（C04/C06 轮次）；本包三块页面
> 无这些写入口，未改动其既有提示。**D-08（企业知识文档弹窗）不属本包**（C05/U2）。

## 5　下游交接（C04）

- 可复用的**模板事实**：V31 样板网格/页头/卡片变量 + C02 批次机制；
  本包新增批次 id `v33-applications-home`（`/applications`、`/home`）。
- **应用入口清单**（模型 `applicationDirectoryModel.ts`，未改）：已发布应用（`/me/ai-applications`）、
  采购协同（`item.procurement*` 7 叶，默认隐藏 3 叶）、设计（`item.aiApplications`）、
  Agent（`item.agents` / `item.agentRuntime` / `item.agentOrchestration` / `item.agentTasks`）、
  研究（`item.researchSession` / `item.researchCompare`）。
- 权限口径：设计/使用互不推导；无授权叶 × 开关关闭 ⇒ 入口隐藏；导航来源以服务端 E(user) 为准。
- 未做项（待 C04/D 线复拍）：英文态、受限账号、完整键盘巡检、五档逐视口图（`tasks.md` §2）。

## 6　越界核查

| 项 | 结论 |
|---|---|
| 产品代码 | 仅 `frontend/src/components/applications/ApplicationDirectoryPage.tsx`（+新 `.module.css`）、`components/home/HomeFavoritesCard.tsx`、`components/home/HomeGreetingBar.tsx`、`pages/HomeDashboardPage.module.css`、`theme/navSampleScope.ts` |
| 测试 | `tests/applicationDirectory.test.tsx`、`tests/applicationDirectoryNavigation.test.tsx`、`tests/HomeDashboardPage.test.tsx`、`tests/navSampleScope.test.tsx` |
| `frontend/src/i18n/*.ts` | **未改** ✓（全部复用既有键） |
| 共用 SSOT / CI 文件 | **未改** ✓ |
| 5433 / 共享栈 | **零写入** ✓（仅 5434 专用库 + 本地后端 8025；服务已停） |
| 凭据 | 产物无口令/token；截图只含本地 seed 的 `admin` 显示名；`probe-*.json` 不含 accessToken |
