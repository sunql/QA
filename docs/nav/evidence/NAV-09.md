# NAV-09 · A/C 线集成接线（证据与结论）

> 状态：**DONE_WITH_CONCERNS**（代码、定向/全量单测、覆盖率、tsc、build 全部通过；NAV-08 浏览器 spec 有 1 处 URL 断言需随 URL 视角同步更新，见 §5；未 push / 未开 PR / 未合并 / 未动生产）
> 日期：2026-12-28 ｜ 分支：`nav/nav-09` ｜ worktree：`.worktrees/nav-09`
> 基线：`3b03b9ac`（`origin/main`，含 NAV-01/02/03/04/05/06 与 NAV-08 验收用例 #351）
> 本包实现起点：`7a2be183` 已有未提交草稿（`navigationLeaves.ts` / `perspectiveSync.ts` / `mswprobe.test.ts`）；已评估、沿用、补齐并纳入本包提交
> 未改后端与 alembic（head 仍 `0233`）；未新增 `api/*.ts` 导出函数；未新增 i18n 键；未新增硬编码分页列表；未连接/写入 5433 / 生产

---

## 1. 提交清单

| 提交 | 说明 |
|---|---|
| `04ff706d` | `feat(nav-09)`：导航叶转换与视角 URL 同步纯函数及单测（RED：3 failed → GREEN） |
| `93957336` | `feat(nav-09)`：接入 `/applications` 路由与采购工作区 layout/根重定向 |
| `d070a6e7` | `feat(nav-09)`：登记 `applicationWorkspace` 默认插槽适配器（采购工作区叶/收藏/高亮） |
| `732b0350` | `feat(nav-09)`：视角单一真值 — Provider 挂载、URL 双向同步与 NAV-05 类型对齐 |
| `6a1bf52a` | `feat(nav-09)`：UserMenu 消费 utilities，shell.warnings 开发期诊断 |
| `2b6d86d6` | `test(nav-09)`：真实响应样本契约与 httpClient 404/5xx 归一化测试 |
| `87c16edf` | `fix(nav-09)`：修正 TS 类型并补运维迁移前置注释 |
| `536b1cd6` | `feat(nav-09)`：换人清空 URL 视角并保留首次登录深链视角 |

---

## 2. 改动文件

### 产品代码（frontend/src）
- `navigation/navigationLeaves.ts`（新）：新导航树 → `ApplicationLeafInput[]`；按 `code` 去重且 **canonical 投影优先**；`applicationLeavesForShell` 仅在 `centers` 模式且导航已加载时转换，legacy/loading 返回 `undefined`。
- `navigation/perspectiveSync.ts`（新）：`perspective` 查询参数读取/写入/清理/路径拼接；`resolveCenterPerspectiveParam` 按中心 `perspectives` 校验并回落默认；保留 `tab/draftKey/view/domain/q/status/page`，不占用 `view=card|list`。
- `navigation/navigationRouteElements.tsx`（新）：`/applications`、`/procurement/*` layout、`/procurement` 根重定向的 Outlet 接线；loading 阶段返回 `null`，避免 centers 模式加载期误发旧 `/menu-config`。
- `navigation/ApplicationWorkspaceSlot.tsx`（新）：`applicationWorkspace` 默认插槽；`resolveProcurementLeaves` 契约顺序；`useLocation()` 当前路径高亮（最长路径边界，未授权不高亮）；`useHomeFavorites` 共享收藏。
- `navigation/navigationSlots.tsx`：`DEFAULT_NAVIGATION_SLOTS` 登记 `applicationWorkspace` 适配器。
- `navigation/navigationDiagnostics.ts`（新）：`shell.warnings` 经 `console.warn` 诊断输出，不展示给用户。
- `App.tsx`：新增受保护 `path="applications"`；无 path layout route 包裹保留字面量的七条 `path="procurement/..."`；新增 `path="procurement"` 根重定向。
- `components/common/AppLayout.tsx`：挂 `DataPerspectiveProvider`（centers 传归一化真实导航，legacy/loading 传 `null`）；消费 `shell.warnings`。
- `components/layout/CentersShell.tsx`：删除本地 `perspectiveByCenter` 状态，视角完全由 URL `?perspective=` 派生（非法/不属于该中心回落默认）；切换写入或清除视角并保留其它 query；换人清 URL 视角（首次登录 `null → 用户` 保留深链）；传 `utilities` 给顶栏。
- `components/layout/CenterTopBar.tsx`：透传 `navigation.utilities` 给 `UserMenu`。
- `components/common/UserMenu.tsx`：消费 `utilities`（改密/个人信息复用路径与文案、其余 utility 追加为菜单项、`item.home` 不重复；无 utilities 保持既有默认项）。
- `pages/data-perspective/dataPerspective.ts`：`DataPerspective` 对齐 `types/menuConfig.ts` 的 `NavPerspective`；`NavCenter.iconCode: string | null`；`NavGroup.perspectives: DataPerspective[]`。
- `hooks/useNavigationShell.ts`：补充「先完成 NAV-07 迁移再开 `ENABLE_NAV_CENTERS`」运维前置注释。

### 测试（frontend/src/tests）
- 新增：`navigationLeaves.test.ts`、`perspectiveSync.test.ts`、`navigationContract.test.ts`、`navigationRouteIntegration.test.tsx`、`navigationWorkspaceSlot.test.tsx`、`navigationPerspectiveIntegration.test.tsx`、`navigationDiagnostics.test.ts`。
- 更新：`UserMenu.test.tsx`（utilities 消费用例）；`AppLayoutCenters.test.tsx` / `AppLayoutCentersExtra.test.tsx`（视角切换后 URL 断言纳入 `?perspective=technical`）。
- 删除：上一代理留下的未跟踪探针 `mswprobe.test.ts`（其 404 归一化能力已转为正式 `navigationContract.test.ts`）。

> 注：`docs/nav/evidence/NAV-09.md` 为本包唯一文档产物。

---

## 3. 8 条缺口逐条落地结论

| # | 缺口 | 落地结论 | 证据 |
|---|---|---|---|
| 1 | 导航树 → `ApplicationLeafInput[]` | **DONE**：按 `code` 去重、canonical 优先、保序；`applicationLeavesForShell` 只在 centers 且有导航时转换，legacy/loading 返回 `undefined`；空授权 centers 返回 `[]`（不回落旧菜单） | `navigationLeaves.ts`；`navigationLeaves.test.ts`（6）；`navigationContract.test.ts`（逐键真实样本） |
| 2 | `App.tsx` 路由接线 | **DONE**：`/applications` 经 Outlet context 取 nav（centers 传 `leaves` + `leavesSource="navigation"`，legacy 不传）；`/procurement/*` 由无 path layout route 包裹且保留七条字面量路由，`ProcurementWorkspaceLayout` 持有唯一 Outlet；`/procurement` 根重定向（优先级 copilot → 仅催货 → chase）；loading 不回退旧请求 | `App.tsx`；`navigationRouteElements.tsx`；`navigationRouteIntegration.test.tsx`（8，含唯一 Outlet、根重定向、非法直达、legacy 回退） |
| 3 | `navigationSlots.tsx` 登记应用工作区适配器 | **DONE**：`DEFAULT_NAVIGATION_SLOTS.applicationWorkspace`；内部用 `resolveProcurementLeaves` 渲染有效工作区叶；`currentPath` 取 `useLocation()`；收藏走共享 `useHomeFavorites`；自定义插槽仍可覆盖 | `navigationSlots.tsx`；`ApplicationWorkspaceSlot.tsx`；`navigationWorkspaceSlot.test.tsx`（4） |
| 4 | 视角单一真值 + URL 同步 + 类型统一 | **DONE**：`AppLayout` 挂 `DataPerspectiveProvider`（centers 真实导航 / legacy null）；`CentersShell` 无本地视角状态，读 URL 并按该中心 `perspectives` 校验否则回落默认；切换写非默认 `?perspective=`、切回默认清除，保留 `tab/draftKey/view/domain/q/status/page` 且不占用 `view=card|list`；换人清 URL 视角、首次登录保留深链；NAV-05 类型对齐主契约 | `AppLayout.tsx`；`CentersShell.tsx`；`perspectiveSync.ts`；`dataPerspective.ts`；`navigationPerspectiveIntegration.test.tsx`（11）；`perspectiveSync.test.ts`（5） |
| 5 | `UserMenu` 消费 `navigation.utilities` | **DONE（风险可控）**：`item.profile` / `item.changePassword` 若在 utilities 则复用其路径与文案（缺省仍保留既有硬编码项，避免 mustChangePassword 流程缺口）；其它 utility 追加为菜单项；`item.home` 仍由品牌/首页快捷入口承载不重复 | `UserMenu.tsx`；`CenterTopBar.tsx`；`CentersShell.tsx`；`UserMenu.test.tsx`（4）；shell 集成用例 |
| 6 | `shell.warnings` 开发期诊断消费 | **DONE**：`reportNavigationWarnings` 经 `console.warn` 输出 tag + 原 warnings；`AppLayout` 仅 centers 模式消费；不向用户展示、不阻断导航 | `navigationDiagnostics.ts`；`navigationDiagnostics.test.ts`（3）；`navigationPerspectiveIntegration.test.tsx` warnings 用例 |
| 7 | 真实样本契约测试 + 404/5xx 归一化 | **DONE**：读取 `nav02/navigation.business.v1.response.json` 与 `menu-config.legacy.v2.response.json` 逐键断言；MSW 在 HTTP 层拦截真实 `httpClient`：404 `NAV_CENTERS_DISABLED` 归一化为 `{status:404, code}` 并回退旧壳（legacy 调用 1 次），500 归一化为 `{status:500, code}` 进入显式错误且 legacy 调用 0 次 | `navigationContract.test.ts`（4） |
| 8 | 390 触控遮挡（移交项） | **不属本包**：已由 **NAV-R04（PR #353）** 完成；本包未触碰 `CenterTopBar` 390 布局/spec 断言，保持移交 | `docs/nav/evidence/NAV-08.md §3/§4`；本包 diff 不含移动端触控修复 |

---

## 4. 验证命令与结果

### 4.1 定向测试（NAV-09 + 受影响的 NAV-03）

命令：
```bash
cd frontend && npx vitest run \
  src/tests/navigationLeaves.test.ts \
  src/tests/perspectiveSync.test.ts \
  src/tests/navigationContract.test.ts \
  src/tests/navigationRouteIntegration.test.tsx \
  src/tests/navigationWorkspaceSlot.test.tsx \
  src/tests/navigationPerspectiveIntegration.test.tsx \
  src/tests/navigationDiagnostics.test.ts \
  src/tests/UserMenu.test.tsx \
  src/tests/AppLayoutCenters.test.tsx \
  src/tests/AppLayoutCentersExtra.test.tsx
```
结果：**10 files / 73 tests passed（exit 0）**；摘要无 `Errors` 行。

### 4.2 全量测试 + 覆盖率

命令：
```bash
cd frontend && npx vitest run --coverage > /tmp/nav09_cov.log 2>&1; echo EXIT=$?
```
结果：**exit 0**；`Test Files 385 passed (385)` / `Tests 4021 passed (4021)`；摘要**无 `Errors` 行**。
覆盖率（`All files`）：**Stmts 90.12% / Branch 83.35% / Funcs 83.96% / Lines 90.12%**（阈值 lines/functions/branches/statements 均 ≥ 80，通过）。
受影响文件覆盖摘要：`App.tsx` 100/100/100/100；`AppLayout.tsx` 97.97/97.43/100/97.97；`CentersShell.tsx` 94.54/86.28/91.3/94.54；`src/navigation` 94.59/87.64/95.83/94.59；`pages/data-perspective` 92.89/73.68/92.45/92.89。
（此前曾有一次与残留并行 vitest worker 同时运行的覆盖运行出现 13 条无关页面超时；已清进程后单跑这 10 个文件 297/297 passed，并在无并行进程下完成上述最终全量运行。）

### 4.3 类型与构建

| 命令 | 退出码 | 结果 |
|---|---|---|
| `cd frontend && npx tsc -b` | 0 | 无 TS 错误（含 NAV-05 类型对齐断言 `NavigationConfig → NavigationResponse`） |
| `cd frontend && npm run build` | 0 | `tsc -b && vite build` 成功（4637 modules，dist 产出） |

---

## 5. 遗留与给 NAV-08 的复跑清单

1. **浏览器 spec URL 断言随视角同步更新（不是产品缺陷）**：
   - `frontend/e2e/nav-centers.spec.ts:451` 在双视角切换后断言 `toHaveURL(/\/local-import$/)`；NAV-09 起 URL 视角为单一真值，切到非默认技术视角后 URL 为 `/local-import?perspective=technical`（切回默认业务视角会清除参数，`line 460` 的 `/data-domains$` 仍成立）。本包未修改 NAV-08 的 e2e 文件（避免与 NAV-R04 同文件冲突）；请 NAV-08/R04 复跑前把该断言改为允许/断言 `?perspective=technical`，再执行：
     ```bash
     cd frontend && npx playwright test -c e2e/nav-centers.playwright.config.ts
     ```
   - 390×844 顶栏遮挡由 NAV-R04 修复；需先合入/叠加 R04 后再确认 15/15。
2. **新增入口的真实环境走查**：`/applications` 与 `/procurement/*` 目前有组件/路由级单测与 mock 证据（本包 + NAV-06）；真实后端、真实身份/权限矩阵、真实浏览器走查仍需 NAV-R05/R06/R07/R08 在隔离部署复跑（含无权限、仅有催货权、设计权 vs 使用权、旧书签/刷新/收藏）。
3. **运维前置（必须遵守）**：`ENABLE_NAV_CENTERS=true` 前必须先完成 **NAV-07 存量迁移**。未迁移就开开关时新接口仍返回 200，但旧根会被判 `OUTSIDE_CENTER` 排除导致 `centers: []`，前端按合法空授权显示「暂无授权菜单」空态，**不会**回退旧壳（不是错误态）。
4. **本包未做（边界外）**：`components/applications/*` 内部逻辑（C 线 R05 在改）；`AdminMenusPage`/`components/rbac/*`/seed（#350/#349）；390 移动端触控修复（NAV-R04 #353）。
5. **构建警告**：vite 提示单 chunk > 500kB（既有问题，非本包引入，未改构建配置）。

---

## 6. 纪律与边界声明

- 未新增 `api/*.ts` 导出函数；未新增硬编码分页列表；未改覆盖率阈值/CI 基线/门禁；未改后端与 alembic（head 维持 `0233`）；未新增 i18n 键（无 `// --- NAV-09 ---` 增补）。
- 未 push、未开 PR、未合并；未连接/写入 5433 `qa_metadata`；未动生产/隔离迁移。
- 失败测试先行（新功能块先 RED 再 GREEN）；`docs/nav/fixtures/nav02/*` 仅作为读取样本，未修改。
