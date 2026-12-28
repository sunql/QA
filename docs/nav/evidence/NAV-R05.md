# NAV-R05 · 应用目录与采购工作区挂接（C 线：应用组件侧局部适配）— 证据与交接

> 状态：**READY**（组件侧代码 / 测试 / 覆盖率 / 构建全部通过；A 线 `App.tsx` 路由挂接与真实浏览器/多身份实测未在本包范围内，登记待验）
> 日期：2026-12-28 ｜ 分支：`nav/nav-r05` ｜ worktree：`.worktrees/nav-r05`
> 基线：`origin/main = 3b03b9ac67fc500b13cafd918383b847b468fe7a`（本分支已 fast-forward 合并 `origin/main`，无合并提交）
> 代码提交：`de1e81b4`（契约补强）+ `2fd2da91`（navigation 来源实现）
> 测试提交：`8427ef79`（RED）+ `d81008a6` + `3603f63f`（拆分）
> 说明：本包**只改** `frontend/src/components/applications/*` 与 `frontend/src/tests/applicationDirectory*.test.tsx`，并新增本报告；**未改** `App.tsx`、`navigation/*`、`components/layout/*`、`components/common/*`、`hooks/*`、`pages/data-perspective/*`、`AdminMenusPage.tsx`、`components/rbac/*`、seed 脚本、后端与迁移；**未新增 i18n 键**（全部复用 NAV-06 `applicationDirectory.*` 既有键，无 `// --- NAV-R05 ---` 块）；**未 push / 未开 PR / 未合并 / 未动生产**。

---

## 1. 启动核对

| 项 | 实际值 |
|---|---|
| worktree | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-r05` |
| 起始 HEAD | `7a2be183`（接续上一代理；已有未提交改动 2 文件） |
| `git fetch origin && git merge origin/main` | 成功（fast-forward 到 `3b03b9ac`），无冲突 |
| 基线实核 | `git merge-base origin/main HEAD = 3b03b9ac`；`origin/main..HEAD` 仅本包 5 个提交 |
| 复用项 | #346 `ac31c5ad` 的 `ApplicationDirectoryPage.tsx` / `ProcurementWorkspace.tsx` / `applicationDirectoryModel.ts`（原样复用，增补受控导航叶能力）；`App.tsx` 未挂接 `/applications` 与 `/procurement` 工作区（按边界交 A 线）；`useNavigationShell` / `NavPage` 类型只读消费，未改动 |
| 未复用/未依赖 | 未依赖 #348 新导航服务运行时（组件按 `ApplicationLeafInput` 结构兼容 `NavPage` 契约实现并单测） |

---

## 2. 改动文件

代码提交 `de1e81b4` + `2fd2da91`：

| 文件 | 说明 |
|---|---|
| `frontend/src/components/applications/applicationDirectoryModel.ts` | 新增 `LeavesSource` / `LeavesLoadStatus` 导出；`buildApplicationDirectoryModel` 支持 `leavesSource`；**navigation 来源不以本地开关二次否决**（known flag 以叶在为准），legacy 来源仍按探测开关裁决；未知 flag 两来源 fail-closed；叶自带 `path` 作为路由事实源（采购子页/目录入口/高亮）；placement 语义（workspace 仅采购、global 仅入口、utility 全部剔除）与重复叶去重 |
| `frontend/src/components/applications/ApplicationDirectoryPage.tsx` | `leavesStatus/leavesError/onRetryLeaves` 生效：loading 显式加载态、error 显式错误 + 重试（`application-directory-leaves-loading` / `-leaves-error` / `-leaves-retry`），不冒充空结果；navigation 来源零旧菜单/零编排探测请求、不按本地 `flags` 否决入口与已发布目录挂载；`useAgentOrchestrationFlag` 在 navigation 返回 enabled（先于 explicit） |
| `frontend/src/components/applications/ProcurementWorkspace.tsx` | `ProcurementWorkspaceLayout` / `ProcurementWorkspaceRedirect` 支持 `leavesSource/leavesStatus/leavesError/onRetryLeaves`；受控加载中/失败不冒充无权（不渲染 403/不重定向），错误复用 `procurement-workspace-error` / `-retry` 与 `procurement-workspace-redirect-error` / `-retry`；未传 `leaves` 且未传 `leavesStatus` 时按 loading 处理（不回落旧菜单） |

测试提交 `8427ef79` + `d81008a6` + `3603f63f`：

| 测试文件 | 用例数 | 新增覆盖 |
|---|---:|---|
| `frontend/src/tests/applicationDirectoryNavigation.test.tsx`（新，拆分自 `applicationDirectory.test.tsx` 以保持单文件 < 800 行） | 9 | navigation 来源：开关不二次否决（设计/编排/任务叶在即显示、不探测）、仅催货卡片 1 项直达 `/procurement/chase`、加载中、缺省 loading、加载失败显式错误 + 重试恢复、loading→ready 请求次数与重复渲染不重复请求、空叶明确空态、重复叶码去重、placement 语义、重复点击进入不重复/不预解析 |
| `frontend/src/tests/applicationDirectoryModel.test.tsx` | 14（+6） | navigation 开关语义、legacy 本地开关裁决（pending/error 不下发）、未知 flag 双来源 fail-closed、叶 path 事实源、placement + 去重、路径边界最长匹配与未授权 null |
| `frontend/src/tests/applicationDirectoryWorkspace.test.tsx` | 21（+8） | navigation 叶只渲染 workspace 叶（utility/global 不入局部导航）、契约顺序、旧路径/高亮/返回目录/收藏交集、直达未授权不高亮不回落、加载中/缺省 loading、加载失败不冒充无权 + 重试恢复、重复渲染不重复请求、重复叶码去重、重定向 loading/error/ready（仅催货直达、无叶无权） |
| `frontend/src/tests/applicationDirectory.test.tsx` | 13（不变） | NAV-06 legacy 回归保持全绿 |
| `frontend/src/tests/applicationDirectoryChase.test.tsx` | 3（不变） | 催货隔离替身回归 |
| `frontend/src/tests/procurementMenu.test.ts` / `procurementPermissions.test.ts` | 4 / 8（不变） | 回归 |

---

## 3. 命令 / 退出码 / 用例数 / 覆盖率

均在 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-r05/frontend` 执行：

| # | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `npm test -- applicationDirectory procurementMenu procurementPermissions` | **0** | 7 test files passed；**72 tests passed**（`applicationDirectory.test` 13 + `applicationDirectoryNavigation` 9 + `applicationDirectoryModel` 14 + `applicationDirectoryWorkspace` 21 + `applicationDirectoryChase` 3 + `procurementMenu` 4 + `procurementPermissions` 8） |
| 2 | `npm run test:coverage`（全量 `vitest run --coverage`，日志 `/tmp/nav-r05-coverage2.log`） | **0** | 379 test files / **4003 tests** passed；无 `Errors` 行；All files：stmts 90.17% / branch 83.27% / **funcs 83.98%** / lines 90.17%（门槛 80%）；`components/applications`：stmts 96.92% / branch 90.62% / **funcs 95.23%** / lines 96.92%；`ApplicationDirectoryPage.tsx` 99.6/94.89/92.59、`ProcurementWorkspace.tsx` 91.68/85.36/95.23、`applicationDirectoryModel.ts` 98.58/89.1/100 |
| 3 | `npm run build`（`tsc -b && vite build`，日志 `/tmp/nav-r05-build2.log`） | **0** | 4629 modules transformed；仅既有 chunk > 500 kB 提示（无新增错误） |
| 4 | 未新增 `api/*.ts` 导出函数、未新增硬编码分页、未改 `ProcurementPendingDeliveryPage.test.tsx`、未碰 5433 | — | 符合前端纪律 |

TDD 记录：先新增失败用例并实跑 RED（模型 3 失败 / 页面与工作区 10 失败，提交 `8427ef79`），再实现转 GREEN（`2fd2da91`）。

---

## 4. 身份 × 开关矩阵结论（组件侧）

### 4.1 叶来源差异（核心契约）

| 来源 | 开关裁决 | 请求 |
|---|---|---|
| `leavesSource="navigation"` | 叶来自服务端 `E(user)`（授权 ∩ 全祖先可见 ∩ 开关开启）。**已知 flag 叶在即视为开关开启，本地 `flags` 不得二次否决**；未知 flag 叶本地再次 fail-closed 丢弃 | 零旧 `/menu-config`、零 `listOrchestrations` 探测；已发布应用目录由 `/me/ai-applications` 自身状态裁决（404=关闭、error=显式错误+重试） |
| `leavesSource="legacy"`（旧 `/menu-config`，含未传 leaves 的回退） | 本地开关裁决：`ENABLE_AI_APPLICATIONS` 由 `/me/ai-applications` 探测（ready=enabled / loading=idle=pending / 404=disabled / error=error，显式 `flags.enableAiApplications=false` 零请求）；`ENABLE_AGENT_ORCHESTRATION` 仅在含编排叶时探测一次（成功=enabled / 404=disabled / 其他=error 显式可重试）；`pending/error` 不下发 | 旧菜单 / 已发布目录 / 编排探测各最多一次（除重试） |

### 4.2 三个开关 × 三态

| 开关 | 关闭（叶不存在 / 开关关） | 开启但未授权（叶不存在） | 开启且有权（叶存在） |
|---|---|---|---|
| `ENABLE_AI_APPLICATIONS` | navigation：服务端过滤 `item.aiApplications` 叶，设计入口与已发布目录不出现（API 404 按关闭，不报错）；legacy：显式 false 零请求或 API 404 隐藏设计入口与已发布区；**采购/研究/Agent 照常** | 无 `item.aiApplications` 叶 ⇒ 无设计入口；已发布应用区按 `/me/ai-applications` 实际返回（与设计权互不推导） | 设计入口（`/admin/ai-applications`）+ 已发布应用区出现；navigation 来源忽略本地 stale false |
| `ENABLE_AI_APP_DESIGNER` | 只闸设计器向导端点，**不隐藏**原管理页目录入口（组件不以该开关隐藏/否决设计入口；navigation 与 legacy 一致） | 同左：无叶即无入口 | 同左：叶在即入口在；已测 `enableAiAppDesigner:false` 不隐藏 |
| `ENABLE_AGENT_ORCHESTRATION` | navigation：服务端过滤 `item.agentOrchestration` / `item.agentTasks` 叶；legacy：显式 false 或探测 404 隐藏编排/任务，`item.agents` / `item.agentRuntime` 保留 | 无编排/任务叶 ⇒ 隐藏（即使开关开、显式 true） | 编排/任务入口出现；navigation 来源不探测且不按本地 false 否决；legacy 来源需探测开启 |
| 未知 flag | 两来源 fail-closed：该叶（含采购叶/入口叶）一律丢弃 | 同左 | 同左 |

### 4.3 四身份（与 R07 对接口径）

- 视角不是授权：组件只消费有效叶，不读取业务/技术视角决定可见性；同一 `code` 多投影重复叶按 `code` 去重（卡片子项、局部导航、目录入口均不重复）。
- 仅业务 / 仅技术 / 双视角：仅按各自 `E(user)` 叶集合渲染；目录与工作区无视角专属分叉。
- 无权（`E(user)=∅`）：目录明确空态（`application-directory-empty`）、无采购卡片；工作区 `procurement-workspace-no-access`（不渲染导航与子页）；重定向 `procurement-workspace-redirect-no-access`（不重定向、不渲染子页）。

### 4.4 采购五场景（组件可观测结论）

| 场景 | 目录卡片 | 工作区局部导航 | 根重定向 | 其它 |
|---|---|---|---|---|
| 仅催货（`item.procurementChase`） | 卡片「已授权子功能 1 项」，仅催货标签，无源绑定；进入直达 `/procurement/chase` | 仅 `item.procurementChase` 一项，高亮 chase | 跳 `/procurement/chase` | 无隐藏三项注入；无 redesign |
| 仅运行（如 copilot/agents/pending，无设计叶） | 卡片含对应有效叶（默认 Copilot / 无 Copilot 时按契约顺序首个合法子页）；无设计入口 | 仅有效 workspace 叶，按契约顺序；当前地址最长边界匹配高亮 | 默认 Copilot 或首个合法子页 | 设计权与使用权互不推导 |
| 仅设计（仅 `item.aiApplications`） | 仅设计入口；**无采购卡片** | 无授权叶 ⇒ 无权页（不渲染导航/子页） | 重定向无权页（不跳转） | 设计入口不因 `enableAiAppDesigner` 真假改变 |
| 无权（无任何叶） | 空态、无卡片 | 无权页 | 重定向无权页 | 加载失败不冒充此态（见下） |
| 撤权（叶子从 E 消失） | 卡片/标签/入口即时消失（无注入、无回落首个） | 撤权子页不渲染、不高亮、不回落首个；已撤权收藏不暴露（收藏与有效叶交集） | 按剩余叶重选或无权页 | 直达撤权路径显示 `procurement-workspace-out-of-scope` 且无 `aria-current` |

### 4.5 失败不冒充空结果 / 无权

| 状态 | 目录 | 工作区 | 重定向 |
|---|---|---|---|
| 加载中 | `application-directory-leaves-loading`；不发 `/me/ai-applications` 请求；无空态/卡片 | `procurement-workspace-loading`；不渲染无权/导航/子页 | `procurement-workspace-redirect-loading`；不重定向/不无权 |
| 加载失败 | `application-directory-leaves-error`（`错误详情：<leavesError>`）+ `application-directory-leaves-retry`（有 `onRetryLeaves` 时） | `procurement-workspace-error`（含详情）+ `procurement-workspace-retry` | `procurement-workspace-redirect-error` + `procurement-workspace-redirect-retry` |

---

## 5. 需 A 线配合项（最终组件契约，NAV-R05 A：`App.tsx` 挂接）

### 5.1 `ApplicationDirectoryPageProps`（`frontend/src/components/applications/ApplicationDirectoryPage.tsx`）

```ts
interface ApplicationDirectoryPageProps {
  leaves?: readonly ApplicationLeafInput[];
  leavesSource?: "navigation" | "legacy";
  flags?: ApplicationFlags; // { enableAiApplications?, enableAgentOrchestration?, enableAiAppDesigner? }，仅 legacy 来源参与门控
  leavesStatus?: "loading" | "ready" | "error";
  leavesError?: string | null;
  onRetryLeaves?: () => void;
}
```

`ApplicationLeafInput`（元素类型，`applicationDirectoryModel.ts` 导出）：

```ts
interface ApplicationLeafInput {
  code: string;                              // 必填，item.*
  path?: string | null;                      // 路由事实源（navigation 来源传服务端 menu_config.path）
  labelKey?: string;                         // 仅诊断
  visible?: boolean;                         // 缺省 true；显式 false 丢弃
  placement?: "global" | "workspace" | "utility" | null;
  flag?: string | null;                      // navigation 传服务端 flag；未知 flag 本地 fail-closed
  sortOrder?: number;
}
```

- `NavPage` 与本类型**结构兼容**（同名同型字段直接传入，`kind/presentationId/canonical/aliasOf/presentations/focusTarget/iconCode/sortOrder` 多余字段被忽略）。
- 建议 A 线从 `navigation.centers` 递归收集全部 `Page` 节点（含 `Group.children` 与中心直属 `Page`）作为 `leaves`；`utilities` 可不传（`utility` 也会被组件剔除）。重复 `code` 由组件去重。
- `leavesSource="navigation"` 行为边界：
  - 以服务端 `E(user)` 为准：不按本地 `flags` 否决设计/编排/任务入口，不探测 `/menu-config` 或 `/listOrchestrations`；未知 flag 叶仍 fail-closed 丢弃。
  - `leavesStatus` 缺省推断：有 `leaves` ⇒ `ready`；`leaves` 未传且 `leavesSource="navigation"` ⇒ `loading`（**不回落 legacy**）。
  - 加载失败：传 `leavesStatus="error"`、`leavesError`（字符串）、`onRetryLeaves=reload`；组件显示显式错误 + 重试，不冒充空/无权，且不请求 `/me/ai-applications`。
  - 已发布应用区：除 legacy + 显式 `flags.enableAiApplications === false` 外，挂载共享 `useAiAppDirectory`（一次请求），按接口状态显示/404 关闭/错误重试。
- legacy 回退（`useNavigationShell` 404 分支）：两种接法任选 — ① 不传 `leaves`/`leavesSource`，组件自行调用旧 `/menu-config`（多一次旧菜单请求）；② A 线用 `menuItemsToLeaves(legacySections.flatMap(s => s.children))` 转换后传 `leaves` + `leavesSource="legacy"`（零额外请求）。
- 与外壳 `useNavigationShell` 状态映射建议：`mode==="loading"` ⇒ `leavesStatus="loading"`；`mode==="centers"` ⇒ 叶 + `ready`；`mode==="error"` ⇒ `leavesStatus="error"` + `leavesError=error` + `onRetryLeaves=reload`；`mode==="legacy"` ⇒ 上述 legacy 接法之一。

### 5.2 `ProcurementWorkspaceProps`（`frontend/src/components/applications/ProcurementWorkspace.tsx`）

```ts
interface ProcurementWorkspaceProps {
  leaves?: readonly ApplicationLeafInput[];
  leavesSource?: "navigation" | "legacy";
  leavesStatus?: "loading" | "ready" | "error";
  leavesError?: string | null;
  onRetryLeaves?: () => void;
  directoryPath?: string;                    // 默认 "/applications"（返回目录目标）
  currentPath?: string;                      // 测试/受控挂载用；缺省 useLocation().pathname
  favoriteCodes?: readonly string[];         // 不传走共享 useHomeFavorites store
  onToggleFavorite?: (code: string) => void; // 同上
  children?: ReactNode;                      // 缺省渲染 <Outlet />
}

interface ProcurementWorkspaceRedirectProps {
  leaves?: readonly ApplicationLeafInput[];
  leavesSource?: "navigation" | "legacy";
  leavesStatus?: "loading" | "ready" | "error";
  leavesError?: string | null;
  onRetryLeaves?: () => void;
  directoryPath?: string;
}
```

- 挂接方式（A 线独占 `App.tsx`）：`<Route path="applications" element={<ApplicationDirectoryPage ... />} />`；`<Route path="procurement" element={<ProcurementWorkspaceLayout ... />}>` 下挂 `<Route index element={<ProcurementWorkspaceRedirect ... />} />` 与七条旧子路由（copilot/agents/pending-delivery/chase/rfq/bindings/knowledge）原样保留，布局内部渲染唯一 `<Outlet />`；目录与工作区/重定向传**同一份** `leaves`/`leavesSource`/`leavesStatus`/`leavesError`/`onRetryLeaves`。
- `leavesSource="navigation"` 边界：受控 loading/error 不显示无权 403、不重定向、不渲染子页与导航、不回落 legacy（`leaves` 未传且未传 status ⇒ loading）；`leavesStatus="ready"` 时才按有效 workspace 叶渲染导航与 `<Outlet />`；无有效叶 ⇒ 无权页/403 页。
- 无权限时组件不渲染子页 `<Outlet />`，但**直达 URL 的数据安全仍由各子页/后端接口鉴权**，菜单隐藏不是安全边界（契约 §5.2）。
- 路由集成测试（直接访问、旧书签、返回、撤权、无权、无重复嵌套/循环跳转）属 A 线真实路由树职责；本包只交付组件级测试。

### 5.3 观测点清单（交 A 线/R07 断言用）

- 目录：`application-directory-page`、`application-directory-procurement-card`、`application-directory-procurement-enter`、`application-directory-procurement-leaf-<code>`、`application-directory-entry-<code>`、`application-directory-entry-open-<code>`、`application-directory-published*`、`application-directory-empty`、`application-directory-leaves-loading|error|retry`、`application-directory-menu-error|retry`（legacy）、`application-directory-orchestration-error|retry`。
- 工作区：`procurement-workspace`、`procurement-workspace-nav`、`procurement-workspace-nav-<code>`（`data-workspace-leaf=<code>`、`data-active=true|false`、`aria-current="page"`）、`procurement-workspace-favorite-<code>`（`aria-pressed`、`data-nav-favorite=<code>`）、`procurement-workspace-back`、`procurement-workspace-no-access`、`procurement-workspace-out-of-scope`、`procurement-workspace-loading|error|retry`。
- 重定向：`procurement-workspace-redirect-loading|error|retry|no-access`。

---

## 6. R07 准备清单（组件侧可观测点）

| R07 身份 / 场景 | 建议输入（有效叶/开关） | 组件侧可观测断言 |
|---|---|---|
| 仅业务 | 恒仅有业务视角所属 global 叶（如对象/业务域），无采购/设计叶 | 目录：仅对应 `application-directory-entry-<code>`；无采购卡片；无权采购时工作区 `procurement-workspace-no-access` |
| 仅技术 | 恒仅有技术视角所属 global 叶（如本体/质量/血缘），无采购/设计叶 | 同上；不得因视角切换出现额外入口（视角不是授权） |
| 双视角 | 业务 + 技术叶同时存在（含同 code 多投影重复叶） | 目录各入口按 code 去重各出现一次；工作区/目录无重复项、无重复请求 |
| 无权 | `leaves=[]`、`leavesStatus="ready"` | `application-directory-empty`；无卡片/入口；工作区 `procurement-workspace-no-access`；重定向 `procurement-workspace-redirect-no-access`；位置留在 `/procurement` |
| 采购·仅催货 | `[item.procurementChase]` | 卡片 1 项且无「采购源绑定」；进入 `/procurement/chase`；工作区仅 chase 导航且 `aria-current="page"`；重定向 `/procurement/chase` |
| 采购·仅运行 | 如 `[item.procurementCopilot, item.procurementPendingDelivery]`（或 agents/pending 任意组合），无 `item.aiApplications` | 卡片按授权计数；默认 `/procurement/copilot`（无 copilot 时 pending）；无设计入口；工作区导航仅这些项 |
| 采购·仅设计 | `[item.aiApplications]`（`enableAiAppDesigner` 开/关各测） | 有设计入口；**无采购卡片**；工作区无权页；重定向无权页 |
| 采购·无权 | `[]` | 目录空态、无卡片；工作区无权页；重定向无权页 |
| 采购·撤权 | 一次注入含 `item.procurementChase` 的叶，随后移除该叶 | 卡片计数减少/消失；工作区导航移除该项且不高亮；`favoriteCodes` 含该码时 `procurement-workspace-favorite-*` 不渲染；直达 `/procurement/chase` 显示 `procurement-workspace-out-of-scope` 且无 `aria-current`；收藏仍保留在 store 侧但界面不暴露 |
| 加载/失败/重试（横切） | `leavesStatus="loading"` → `"error"` + `leavesError` → 点击重试 → `"ready"` | 加载中无空态/无权/无已发布请求；失败显式错误含详情且无 403/空态；重试回调恰一次，恢复后正常渲染 |

> 真实浏览器 / 真实 `GET /menu-config/navigation` 服务（R01 #348）+ 真实四身份与采购五场景联调未具备环境，属 R06/R07 执行范围；本包不伪造实测截图或服务请求证据。

---

## 7. 未通过项 / 待验 / 阻塞

- 代码、定向测试、全量覆盖、构建：**无未通过项**。
- **待 A 线配合**：
  1. `App.tsx` 挂接 `/applications` 与 `/procurement` 工作区布局/重定向，并按 §5.1/§5.2 传入 `leaves` 等 props；本包不得改 `App.tsx`。
  2. 真实路由树集成测试（直接访问、旧书签、返回、撤权、无权、无重复嵌套/循环跳转）与浏览器界面证据归 A 线；组件级用例已就绪。
- **阻塞/待验**：真实导航接口（#348/NAV-R01）与真实多身份服务联调、目标库/生产无关；`#348/#350` 等 PR 门禁结论以 R02/R08 为准。
- 无未确认的入口策略（采购默认顺序、开关矩阵、省略回落均按 `docs/nav/contract.md` §5.1/§5.3 既有冻结口径，不扩大授权、不新增授权码）。
