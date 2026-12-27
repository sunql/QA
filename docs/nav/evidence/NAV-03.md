# NAV-03 · 证据与结论（七中心外壳与三级导航）

> 状态：**DONE_WITH_CONCERNS**（代码/组件测试/构建通过；真实后端联调、五档实机截图与 Playwright 导航用例待后续环境/NAV-08 验收）
> 日期：2026-12-28 ｜ 分支：`nav/nav-03` ｜ worktree：`.worktrees/nav-03`（绝对路径 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-03`）
> 基线：`origin/main` = `b63c7a93ec13d42e19a763e635ea518b5863f409`（NAV-01 已核对，任务书 `fe2fe77e` 已过时）
> 本包直接依赖（未 rebase/merge）：NAV-01 契约冻结提交 `0cbb37e65f5e3dfd7ea2d5302e9f3673465dd67a`（`nav/nav-01`，其父为 `b63c7a93`）
> 本包候选 SHA：**代码 `b69f2d60a6053c2b48ea5413531c8ae9b9c8b9da`**（feat）+ **测试 `2787b1794872ec48ab0840c8c33bdd556bf5ded8`**（test）；文档归档提交位于其后
> 约束遵守：仅改 `frontend/` 与 `docs/nav/evidence/NAV-03.md`；未改后端、未改/新增 alembic 迁移（head 维持 `0233`）；未 push、未开 PR、未合并、未动生产；未新增 `nav-centers.spec.ts`（归 NAV-08）。

---

## 1. 复用项与缺口（实现边界）

| 能力 | 复用（既有资产） | 本包增量 |
|---|---|---|
| 外壳/布局 | `AppShell`、`FloatingSidebar`、`SecondaryNav`、`NavGroup`、`NavItem`、`TopBar`、`MobileNavigation`、`UserDock`、`BrandLogo`、`PageWorkspace` | 新增 `LegacyShell`（原样保留旧壳路径）与七中心新壳 `CentersShell` / `CenterTopBar` / `CenterRail` / `CenterSecondaryNav` / `CenterNavGroup` / `CenterBreadcrumb` / `MobileCenterNavigation` / `DataPerspectiveSwitch`；`NavItem` 放宽为最小 `NavItemData` 投影（旧 `MenuItem` 与新 `NavPage` 均兼容） |
| 菜单加载 | 旧 `useMenuConfig` / `fetchMenuConfig` 语义不变（仍供首页与旧壳回退使用） | 新增 `useNavigationShell`：新接口成功/404 回退/5xx 错误重试/空授权/换人取消与清理；`api/menuConfig.ts` 新增 `fetchNavigationConfig`（**直接 import 真实现、仅 mock httpClient 测试**，未绕过覆盖率规则） |
| 路由匹配 | `normalizePath` / `isRouteMatch` 路径边界与最长匹配 | 新增 `centerRouteMatcher`：注册重定向、query 页签深链、详情/内页映射、已知路由守卫（无授权不回落父叶）、视角 presentation 选择、面包屑；`knownRoutes.ts` 冻结 68 条有效叶路径并与 `docs/nav/menu-map.json` 有同步守卫测试 |
| 导航模型 | 不可变排序/过滤；`resolveActiveNavigation` 旧壳语义保留 | 新增 `centerNavigationAdapter`：七大中心/分组/叶子排序、空节点剔除、视角过滤、单页中心判定、默认入口（含采购 workspace 优先级 D3）、默认落地（D1/D2/D3/D9）、路由叶子展开、初始展开组 |
| 主题/尺寸 | `layoutTokens.ts`、`tokens.ts`、`cssVariables.ts`、CSS 变量输出机制 | 目标 token：顶栏 72、一级轨 88、侧栏 236、双层 324；颜色：轨底 `#172C48`、轨选中 `#3267A2`、轨文字 `#B9C9DD`、侧栏 `#F4F8FC`、叶子选中 `#DCE9FA`、叶子选中文字 `#215BA4`、正文 `#526780`、brand `#316BBA`；新增 `--nav-rail-active-bg` / `--nav-rail-text` / `--nav-rail-active-text` |
| 响应式 | `useResponsiveLayout` / `layoutStore` / 断点常量 | `BREAKPOINTS.wide` 1440 → **1280**；1024–1279 图标轨可折叠/浮层，768–1023 覆盖浮层，<768 Drawer；保留 chat/canvas/dashboard/form/standard 页面布局模式 |
| 收藏/国际化 | `useHomeFavorites`、`homeFavoritesStore`、`i18n` 双语机制、`LanguageSwitch` | 收藏仍以旧叶 `code` 为键；新增 `nav.center.*` / `nav.centerShort.*` / `nav.group.*` 与 `appLayout` 新文案（zh-CN / en-US 键集对等测试）；`navigationI18n.ts` 解决 `nav.center.X` 与 `nav.center.X.short` 在 i18next 嵌套键下的前缀冲突 |
| 偏好/守卫 | 既有页面未保存弹窗机制 | 新增 `navigationPreferences`（按 `user:<id>` + 中心记忆最近有权页、失效回退、跨用户隔离）与 `unsavedChangesGuard`（引用计数 + `beforeunload` + 外壳离开确认 Modal） |
| C 线接入 | — | 新增 `navigationSlots.tsx`（`NavigationSlotsProvider` / `useNavigationSlots`），内置视角切换兜底；应用工作区默认仅占位提示，不注册空入口 |

### 旧壳开关（`ENABLE_NAV_CENTERS`）
- 前端不读取构建期 env：`useNavigationShell` 先请求 `GET /api/v1/menu-config/navigation`。
- **200** ⇒ 七中心新壳；**404**（`NAV_CENTERS_DISABLED` 或旧后端普通 404）⇒ 调用旧 `GET /api/v1/menu-config`，渲染 `LegacyShell`，旧壳行为（含 `DEFAULT_OPENED_SECTIONS` 默认展开 AI Agent、旧收藏、旧顶栏、旧移动 Drawer）保持不变。
- **5xx/网络错误/401** ⇒ 显式错误面板 + 重试；**不**回退旧接口、不展示静态假菜单。
- 新壳完全不依赖 `section.aiAgent` / `DEFAULT_OPENED_SECTIONS`（有源码守卫测试）；该常量仅保留在旧壳路径。

---

## 2. 改动文件清单

### 2.1 生产代码（feat `b69f2d60`）
| 文件 | 说明 |
|---|---|
| `frontend/src/types/menuConfig.ts` | 新增 `NavigationConfig / NavCenter / NavGroup / NavPage / NavPresentation / NavWarning / NavFocusTarget` 等冻结契约类型（保留旧 `MenuConfig`） |
| `frontend/src/api/menuConfig.ts` | 新增 `fetchNavigationConfig()`（`GET /menu-config/navigation`，`silentErrors: true`，由导航层处理 404/5xx） |
| `frontend/src/hooks/useNavigationShell.ts` | 新接口加载器：loading/centers/legacy/error 分支、404 回退旧接口、重试、换人清空与竞态取消、warnings 透传 |
| `frontend/src/navigation/centerNavigationAdapter.ts` | 七中心排序/过滤/视角/默认入口/默认落地/路由叶子/初始展开组 |
| `frontend/src/navigation/centerRouteMatcher.ts` | URL/query/redirect/详情/别名/授权路由匹配、视角 presentation 选择、面包屑、`isPathForCenter` |
| `frontend/src/navigation/knownRoutes.ts` | 68 条冻结有效叶路由表（与 `docs/nav/menu-map.json` 同步守卫） |
| `frontend/src/navigation/navigationI18n.ts` | `resolveNavLabelKey` / `translateNavLabel`（中心短名映射 `nav.centerShort.*`） |
| `frontend/src/navigation/navigationPreferences.ts` | 按身份+中心记忆最近有权页（localStorage，损坏兜底、不可变更新） |
| `frontend/src/navigation/unsavedChangesGuard.ts` | `useUnsavedChangesGuard` / `hasUnsavedChanges` / `beforeunload` |
| `frontend/src/navigation/navigationSlots.tsx` | C 线插槽类型/Provider/默认空槽 |
| `frontend/src/navigation/navigationContext.ts` | AppLayout → 路由子元素（默认落地）导航上下文类型 |
| `frontend/src/components/common/AppLayout.tsx` | 接入 `useNavigationShell`，按模式渲染 `CentersShell` / `LegacyShell`，共用收藏与换人清理 |
| `frontend/src/components/common/DefaultLandingRedirect.tsx` | `/` 落地重定向：旧壳保持 `/home`；新壳按 D1/D2/D3/D9 |
| `frontend/src/components/layout/CentersShell.tsx` | 七中心外壳状态/交互/焦点/浮层/Drawer/未保存确认/记忆最近页/根路径纠正 |
| `frontend/src/components/layout/LegacyShell.tsx` | 旧壳既有布局原样抽取（开关关闭/404 回退时行为不变） |
| `frontend/src/components/layout/CenterTopBar.tsx` | 72px 全宽顶栏：品牌→授权首页、侧栏/抽屉开关、主题/语言/通知/首页快捷/用户菜单 |
| `frontend/src/components/layout/CenterRail.tsx` | 88px 一级中心轨（图标+短名、`aria-current`） |
| `frontend/src/components/layout/CenterSecondaryNav.tsx` | 236px 二级栏：中心名、视角切换、搜索（仅授权树）、分组折叠、workspace 插槽/占位 |
| `frontend/src/components/layout/CenterNavGroup.tsx` | 分组可折叠（`aria-expanded` / `aria-controls`） |
| `frontend/src/components/layout/CenterBreadcrumb.tsx` | 工作区面包屑（中心可点） |
| `frontend/src/components/layout/DataPerspectiveSwitch.tsx` | 业务/技术视角切换（`aria-pressed`，单视角不渲染） |
| `frontend/src/components/layout/MobileCenterNavigation.tsx` | <768 Drawer：全部授权中心 + 所选中心分组/叶子 |
| `frontend/src/components/layout/NavItem.tsx` | 叶子项最小投影类型 + i18n 标签解析；收藏/`aria-current` 语义沿用 |
| `frontend/src/components/layout/layout.module.css` | 旧壳复用样式的导航 token 适配与 focus-visible |
| `frontend/src/components/layout/centers.module.css` | 七中心新壳样式（尺寸/颜色全部走 CSS 变量，主区独立滚动） |
| `frontend/src/theme/tokens.ts` / `layoutTokens.ts` / `cssVariables.ts` | 目标 token 与 CSS 变量（72/88/236/324 + 设计色值） |
| `frontend/src/hooks/useResponsiveLayout.ts` | `wide` 阈值 1440 → 1280 与注释 |
| `frontend/src/App.tsx` | 挂载 `NavigationSlotsProvider`；index 路由改为 `DefaultLandingRedirect`；其余路由未改动 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 新增 `nav.center/centerShort/group.*` 与 `appLayout` 导航/视角/未保存/加载文案（双语键集对等） |

### 2.2 测试（test `2787b179`，交 B5）
| 文件 | 状态 | 用例数 | 说明 |
|---|---|---:|---|
| `frontend/src/tests/AppLayoutCenters.test.tsx` | 新增 | 24 | 七中心顺序/token 尺寸色值、分组折叠/面包屑/未知不高亮、单页直达、双视角与 URL 视角恢复、搜索（隐藏项不可搜）、workspace 插槽/占位与采购默认入口、仅首页权限、空态、5xx 错误+重试、404 旧壳回退、换人清空/取消旧请求/焦点、按身份记忆与失效回退、收藏旧叶码、未保存确认、1024 浮层键盘/Esc/焦点、1280 折叠三栏 + 390 Drawer、品牌到授权首页、前进后退/旧书签 query+草稿 draftKey、键盘无障碍、C 线插槽 |
| `frontend/src/tests/AppLayoutCentersExtra.test.tsx` | 新增 | 4 | 顶栏主题/首页快捷/面包屑中心/根路径默认落地；采购-only 根路径落地；浮层内视角切换与点击外部关闭；旧壳回退交互（旧导航/顶栏/移动 Drawer/错误态） |
| `frontend/src/tests/navShellHelpers.tsx` | 新增 | — | 测试共享夹具/渲染辅助（非产品代码、不进覆盖率分母） |
| `frontend/src/tests/navTestFixtures.ts` | 新增 | — | 直接读取 `docs/nav/fixtures/navigation.*.json`（不复制样本） |
| `frontend/src/tests/useMenuConfigNavigation.test.tsx` | 新增 | 11 | `useNavigationShell`：200/404（业务码与普通 404）/5xx/网络/401/旧接口失败/空授权/warnings/换人取消/loading 无残留 |
| `frontend/src/tests/navigationAdapterCenters.test.ts` | 新增 | 23 | 归一化排序/空剔除/不可变、视角过滤、单页中心、默认入口 D3 优先级、记忆有效/失效、默认落地 D1/D2/D9、路由叶子、初始展开组、新版不依赖 `section.aiAgent` 源码守卫 |
| `frontend/src/tests/navigationAdapterPreferences.test.ts` | 新增 | 7 | 用户+中心隔离、持久化 key、不可变更新、损坏 JSON/形状兜底、写失败不抛错、清空 |
| `frontend/src/tests/navigationAdapterI18n.test.ts` | 新增 | 45 | zh/en `nav` 键集对等、7 中心全名/短名、34 分组、short 键解析、`appLayout` 新文案、`KNOWN_LEAF_ROUTES` 与 `menu-map.json` 同步守卫 |
| `frontend/src/tests/navigationAdapterUnsaved.test.ts` | 新增 | 5 | 守卫引用计数、isDirty 切换、`beforeunload` 拦截/不拦截 |
| `frontend/src/tests/routeMatcherCenters.test.ts` | 新增 | 32 | 路由矩阵（见 §4）、未授权不回落父叶、重定向、query 深链、详情映射、视角 presentation、workspace/utility、面包屑 |
| `frontend/src/tests/menuConfigApi.test.ts` | 修改 | +2（共 9） | `fetchNavigationConfig` 直接 import 真实现、仅 mock `httpClient`（相对路径 + `silentErrors` + 错误 status 透传） |
| `frontend/src/tests/AppLayout.test.tsx` | 修改 | 14 | 既有旧壳回归保留；mock 补 `fetchNavigationConfig` 404 回退旧壳 |
| `frontend/src/tests/useMenuConfig.test.tsx` | 修改（无逻辑改） | 5 | 旧 `useMenuConfig` 语义保持不变 |
| `frontend/src/tests/useResponsiveLayout.test.ts` | 修改 | 20 | `BREAKPOINTS.wide=1280` 与 query 断言；其余档位回归保留 |
| `frontend/src/tests/App.test.tsx` / `brandingRender.test.tsx` / `pages.test.tsx` | 修改 | — | mock 补 `fetchNavigationConfig` 404，保证旧壳回退路径回归；路由/品牌/旧导航断言不变 |
| `frontend/src/tests/ThemedRoot.test.tsx` / `ChartRenderer.test.tsx` / `frontend/src/theme/cssVariables.test.ts` | 修改 | — | 同步新品牌主色 `#316bba`（rgb(49,107,186)）与目标 nav token/尺寸断言 |

未新增 `nav-centers.spec.ts`（NAV-08 归属）；未新增/修改 `ProcurementPendingDeliveryPage.test.tsx`。

---

## 3. 执行清单对照

- [x] **保留旧壳开关 + 新用户树适配器**：`GET /menu-config/navigation`（httpClient 已含 `/api/v1`）；独立 loading/empty/error/retry；失败不回填静态全量菜单（旧接口仅在 404 回退时调用）；换人取消旧请求并清空导航、视角、展开、搜索、焦点、待确认动作。
- [x] **布局与主题**：全宽顶栏 72、一级轨 88、侧栏 236；轨底 `#172C48`、轨选中 `#3267A2`、侧栏 `#F4F8FC`、叶子选中 `#DCE9FA`（CSS 变量测试断言）；七中心顺序按 `sortOrder`；品牌→授权首页（无首页权限→首个授权入口，无授权入口时非可点击）；单页中心直达；分组可折叠；主区独立滚动（`.workspaceScroll { overflow: auto }`）；面包屑在工作区。
- [x] **响应式**：`BREAKPOINTS.wide=1280`；≥1280 默认三栏；1024–1279 可折叠/浮层；768–1023 浮层（`resolveLayoutMode` 回归）；<768 Drawer（全部授权中心+分组可访问）；保留 chat/canvas/dashboard/form/standard 布局模式（组件测试断言 `data-page-mode`）；新版无 `section.aiAgent` 默认依赖（源码守卫）。
- [x] **路由与面包屑**：按 URL/query/别名/授权决定中心、祖先、面包屑；已验证 `/workflow/definitions`、`/research/compare`、质量 `generate/reports` 重定向与 query、`/ontology?tab=…`（含 draftKey）、对象详情、`/preview`；未知/未授权不误高亮且不回落父叶；未就绪视角/应用不注册空入口（C 线插槽）。
- [x] **文案/焦点/键盘/收藏/未保存/记忆**：zh-CN + en-US 键集对等；`aria-expanded` / `aria-current` / `aria-pressed` / 真实按钮；Tab 可达、Enter/Space、Esc 关闭浮层并恢复焦点；收藏以旧叶码为键；未保存离开确认 Modal + `beforeunload`；按身份+中心记忆最近有权页，失效回落默认入口。

---

## 4. 路由矩阵（测试覆盖，`routeMatcherCenters.test.ts` + 组件测试）

| URL / 场景 | 命中叶 / 行为 | 测试 |
|---|---|---|
| `/workflow/definitions`、`/workflow`、`/workflow/approvals` | 最长路径：定义页优先于 `/workflow` 实例页 | 纯函数 + AppLayout 旧回归 |
| `/research/compare` vs `/research/history`、`/research/:id`、`/research/:id/report` | compare → `item.researchCompare`；其余 → `item.researchSession` | 纯函数 |
| `/data-quality?tab=generate/reports/rules/scores/governanceQuality/缺省/非法` | generate→`item.dataQualityGenerate`；reports→`item.dataQualityReport`；其余→`item.dataQuality` | 纯函数 |
| `/data-quality/generate`、`/data-quality/reports` | 重定向到 query tab 后归属对应叶 | 纯函数 |
| `/data-quality/reports/{new,compare,:id,share/:token}`、`/data-quality/rules/batch-create` | 报告类→`item.dataQualityReport`；批量创建→`item.dataQuality` | 纯函数 |
| `/ontology?tab=class|property|metric|join|semanticRelation|canvas|drafts`（含 `draftKey`） | 归属 `item.ontology`；业务视角 `tab=property` 且 `item.ontology` 不在树而 `item.ontologyProperties#business-property` 在树时命中投影 | 纯函数 + 组件（技术 fixture `/ontology?tab=drafts&draftKey=abc`） |
| `/business-objects/:code` | `item.businessObjects`（详情内页不新增权限叶） | 纯函数 |
| `/documents/workbook-review/:catalogId` | `item.documents` | 纯函数 |
| `/preview` | `item.documents`；该叶不在有效导航时 `null` | 纯函数 |
| `/` | 重定向 `/home`（匹配层）；落地规则由 `DefaultLandingRedirect` + 外壳纠正实现 | 纯函数 + 组件 |
| `/login` | 无导航匹配 | 纯函数 |
| 未知路径 / 已知路径但叶未授权或隐藏 | `activeLeafCode=null` / 中心分组全空，不回落父叶或首项，不误高亮 | 纯函数 + 组件 |
| workspace（采购子功能） | 命中 `center.app` 下 workspace 叶并带祖先；不渲染进全局二级栏；默认入口顺序 copilot > agents > pending > chase | 纯函数 + 组件（空 fixture/槽位/默认入口） |
| utility（`item.home`） | 命中有 `activeLeafCode=item.home`，`activeCenter=null`，仅叶子面包屑 | 纯函数 + 组件（仅首页权限） |
| 双视角/多投影 | 按视角与 query focusTarget 选择 `presentationId`；无对应投影回落 canonical；单视角不显示切换 | 纯函数 + 组件 |
| 前进/后退/刷新/旧书签 | URL 变化后高亮与面包屑恢复；MemoryRouter back/forward 组件测试 | 组件测试 |

---

## 5. 命令、退出码、用例数与覆盖率

在 worktree 根 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-03/frontend` 执行：

| # | 命令 | 退出码 | 结果摘要 |
|---|---|---:|---|
| 1 | `npm test -- AppLayout useMenuConfig useResponsiveLayout pageLayoutConfig routeMatcher navigationAdapter` | **0** | **14 test files / 231 tests passed**；摘要无 `Errors` 行 |
| 2 | `npm run build` | **0** | `tsc -b && vite build` 成功（vite built in 4.25s；仅有 chunk 体积提示） |
| 3 | `npm run test:coverage`（全量前端） | **0** | **372 test files / 3858 tests passed**；摘要无 `Errors` 行；**All files: Statements 89.53% / Branch 83.10% / Functions 83.55% / Lines 89.53%**（functions ≥ 80%） |
| 4 | 定向覆盖率（23 个与本包相关测试文件，`--coverage.include` 覆盖 nav/hook/api/组件/theme 产品文件） | **0** | **23 files / 350 tests passed**；**All files: Stmts 96.30% / Branch 87.48% / Functions 94.88% / Lines 96.30%**；新增/关键文件：`CentersShell.tsx` funcs 90.90%、`CenterTopBar.tsx` 100%、`CenterSecondaryNav.tsx` 100%、`CenterRail.tsx` 100%、`CenterNavGroup.tsx` 100%、`CenterBreadcrumb.tsx` 100%、`DataPerspectiveSwitch.tsx` 100%、`MobileCenterNavigation.tsx` 100%、`AppLayout.tsx` 100%、`DefaultLandingRedirect.tsx` 100%、`useNavigationShell.ts` 100%、`centerNavigationAdapter.ts` 100%、`centerRouteMatcher.ts` 100%、`knownRoutes.ts` 100%、`navigationI18n.ts` 100%、`navigationPreferences.ts` 100%、`navigationSlots.tsx` 100%、`unsavedChangesGuard.ts` 100%、`menuConfig.ts` 100%、`layoutTokens.ts`/`tokens.ts`/`cssVariables.ts` 100%；`LegacyShell.tsx` 66.66%（剩余为旧壳隐藏/非交互回调，旧壳回归行为均由 `AppLayout.test.tsx` 覆盖） |
| 5 | `npx vitest run src/tests/ProcurementPendingDeliveryPage.test.tsx`（既有 flaky 单独复跑） | 首次 **1**（1 failed / 4 passed），随后连续 3 次 **0**（5/5 passed） | 确认既有 flaky（与本包无关，未改该测试/页面） |

补充：
- 后端/迁移未改动，未运行后端 pytest（本包无后端差异；`test_nav_migration.py` 归 NAV-07）。
- 未跳过任何指定测试；`nav-centers.spec.ts` 归 NAV-08，本包未新增。

---

## 6. 五档宽度与视觉证据（待验说明）

已由自动化测试覆盖的宽度/布局证据：
- **1280 / 1440（wide，默认三栏）**：`BREAKPOINTS.wide=1280` + `VIEWPORT_QUERIES.wide="(min-width: 1280px)"` 断言；组件测试在 wide 视口确认默认停靠二级栏、可折叠到一级轨并可再次展开、一级轨常驻。
- **1024–1279（medium）**：`resolveLayoutMode(medium, auto/rail/expanded)` 单元测试；组件测试在 1024 视口确认无停靠栏、点击中心打开浮层、Esc 关闭并恢复焦点、Enter/Space 键盘操作。
- **768–1023（overlay）**：`resolveLayoutMode(overlay, *)` 恒为 overlay，`canHoverExpand=false` 单元测试；新壳浮层交互与 1024 档共用同一 `layout.mode !== "expanded" && !== "drawer"` 分支。
- **<768（390×844 Drawer）**：组件测试在 mobile 视口确认不渲染一级轨、顶栏「打开菜单」打开 Drawer、全部授权中心可切换、分组可展开、叶子可跳转并关闭 Drawer。
- **尺寸/颜色 token**：`cssVariables.test.ts` 断言 `--header-height:72px`、`--rail-width:88px`、`--nav-panel-width:236px`、`--sidebar-width:324px`、`--nav-rail-bg:#172c48`、`--nav-rail-active-bg:#3267a2`、`--nav-panel-bg:#f4f8fc`、`--nav-active-bg:#dce9fa`、`--nav-text:#526780`、`--nav-text-active:#215ba4`；组件测试在渲染后读取根变量复核。

**待验（五档截图 / 浏览器实机）**：
- 现状：本机无已就绪的真实浏览器环境（Playwright 浏览器/测试服务未在本次执行，未伪造截图）；`nav-centers.spec.ts` 按总控归 NAV-08。
- 待验项：1920×1080、1440×900、1280×800、1024×768、390×844 五档实际渲染截图与视觉对照（含浮层/抽屉、长文本省略、宽表/图谱/对话容器滚动）。
- 责任人：**NAV-08（D 线主导）+ A 线复核视觉**。
- 复跑条件：候选版本（含 NAV-02 新接口或测试服务 404 回退旧壳）部署到测试环境或 `npm run dev` + Playwright 浏览器可用；提供测试身份（仅业务视角/仅技术视角/双视角/仅首页/采购-only/无授权）与脱敏夹具，按五档尺寸截图并归档到 NAV-08 证据。

---

## 7. 未通过项 / 阻塞 / 待验

1. **真实后端联调待 NAV-02**：本包用 NAV-01 冻结 fixtures 完成开发与单测；`GET /api/v1/menu-config/navigation`、`ENABLE_NAV_CENTERS` 与旧接口旧父级投影由 NAV-02 实现并合入后，才能做真实接口联调与开关切换验证（当前 404 回退旧壳路径已按契约模拟测试）。
2. **五档实机截图与 Playwright 导航用例**：见 §6，待验（NAV-08）。
3. **C 线视角/应用组件接入**：已提供插槽（见 §9），C 线组件未合入前，应用工作区仅显示非可点击占位提示，不注册空入口；数据中心视角切换由内置兜底组件工作。
4. **上游依赖**：基线基于 `0cbb37e6`（`nav/nav-01` 契约冻结）；合入前需按总控同步最新 main（本包未 rebase/merge）。
5. **旧壳既有 flaky**：`ProcurementPendingDeliveryPage.test.tsx` 单独重跑首跑失败、随后连续 3 次通过（未修改该测试/页面；全量覆盖率运行中该文件通过）。
6. **无后端/迁移阻塞**：未新增/修改 alembic 迁移（head `0233`）；未改后端接口/权限/seed；生产开关默认 `false`，不改生产行为。

---

## 8. 下游可启动范围

- **NAV-05（C，数据中心双视角）**：可直接开发 `dataPerspectiveSwitch` 插槽组件（props：`center / perspective / availablePerspectives / onChange`）以及业务视角组件；可复用 `filterCenterByPerspective`、`resolveInitialExpandedGroups`、`resolveCenterEntryPath`、`isPathForCenter`。未提供插槽时内置 `DataPerspectiveSwitch` 保证双视角壳可用；单视角中心不渲染切换。
- **NAV-06（C，应用目录与采购工作区）**：可实现 `applicationWorkspace` 插槽组件（props：`center / pages / onNavigate`，`pages` 为当前视角下 workspace 叶）；插件提供前外壳显示非可点击占位、不注册空入口；采购默认入口遵循 D3 优先级，由 `resolveCenterEntryPath` 提供。应用目录/卡片权限由 C 线调用既有可见性/发布接口实现。
- **NAV-08（D，联合验收）**：可基于本候选人机路径编写 `nav-centers.spec.ts` 与五档截图；测试身份矩阵与上述路由矩阵可直接复用；e2e `mockApi` 对 `/menu-config/navigation` 未实现时返回 404，可自动验证旧壳回退（新导航用例需新增 mock 响应，建议直接用 `docs/nav/fixtures/navigation.*.json`）。
- **NAV-04 / NAV-07**：不依赖本包前置；新接口真实响应就绪后按 NAV-02 联调。

---

## 9. 给 C 线的插槽说明（NAV-03 提供）

实现位置：`frontend/src/navigation/navigationSlots.tsx`；挂载点：`frontend/src/App.tsx` 的 `NavigationSlotsProvider slots={DEFAULT_NAVIGATION_SLOTS}`；消费点：`CenterSecondaryNav.tsx`。

```ts
export interface DataPerspectiveSwitchProps {
  center: NavCenter;
  perspective: NavPerspective | null;
  availablePerspectives: readonly NavPerspective[];
  onChange: (perspective: NavPerspective) => void;
}
export interface ApplicationWorkspaceProps {
  center: NavCenter;
  pages: readonly NavPage[]; // 当前视角下 placement=workspace 的叶
  onNavigate: (path: string) => void;
}
export interface NavigationSlots {
  dataPerspectiveSwitch?: ComponentType<DataPerspectiveSwitchProps>;
  applicationWorkspace?: ComponentType<ApplicationWorkspaceProps>;
}
```

接入方式：
1. C 线将组件导出后，由 A 线在 `DEFAULT_NAVIGATION_SLOTS` 登记（或包装 `NavigationSlotsProvider` 传入）；**不要**在 `App.tsx` 之外私自修改共享菜单结构。
2. `dataPerspectiveSwitch` 未提供时使用内置 `DataPerspectiveSwitch`（仅 `center.perspectives.length > 1` 渲染；按钮 `aria-pressed`；切换逻辑由外壳处理：当前叶在新视角仍存在则保留上下文，否则按记忆/默认入口跳转并校验授权）。
3. `applicationWorkspace` 接收当前中心与 workspace 叶列表；未提供时：若中心存在 workspace 叶但全局侧栏无可见项，仅显示「应用工作区导航由应用中心提供」占位文案（`data-testid="workspace-slot-placeholder"`），**不渲染可点击空入口**；workspace 叶永不进入全局二级侧栏（仍参与路由匹配、面包屑、中心默认入口与收藏/权限语义）。
4. 路由/高亮由 `centerRouteMatcher` 唯一计算，插槽组件只需调用 `onNavigate(path)`（外壳统一走未保存确认守卫与 Drawer/浮层关闭）；不要重复解析菜单或另建权限映射。
5. 插槽组件测试可参考 `AppLayoutCenters.test.tsx` 中 `NavigationSlotsProvider slots={...}` 用法。

---

## 10. 合规声明

- 交付文件均为代码、测试、fixtures 读取与脱敏证据；`docs/nav/fixtures/*.json` 为 NAV-01 合成样本（`_synthetic: true`），不含生产/用户明细。
- 未提交令牌、生产快照或真实用户数据；未 push/开 PR/合并/动生产；未修改 `raw/` 或后端/迁移。
