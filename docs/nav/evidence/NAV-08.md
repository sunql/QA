# NAV-08 · 联合验收与发布判定（证据与结论）

> 状态：**DONE_WITH_CONCERNS**（用例与验收台账就绪；正式签收**未具备条件**，不代签 G1–G5、不自动发布；本轮浏览器 mock 用例 14 passed / 1 failed，失败为 390×844 顶栏遮挡缺陷，退 A 线 NAV-03）
> 日期：2026-12-28 ｜ 分支：`nav/nav-08` ｜ worktree：`.worktrees/nav-08`
> 候选基线（分支 HEAD）：`ac31c5adecd096294a149608f86d3c930da496d1`（= 当前 main，含 NAV-01/03/06）
> 任务书核对基准：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（已过时；`git diff --stat fe2fe77e..HEAD -- frontend backend` = 137 files changed, 19624 insertions(+), 2532 deletions(-)）
> 交付：`docs/nav/acceptance.md`、`docs/nav/evidence/NAV-08.md`、`frontend/e2e/nav-centers.spec.ts`、`frontend/e2e/nav-centers.playwright.config.ts`、`frontend/e2e/support/navCentersMock.ts`
> 约束遵守：未改后端/迁移（head 维持 `0233`）；未改 `App.tsx`/共享导航/theme/其他包代码；未新增 `api/*.ts` 导出；未改覆盖率/基线/门禁/既有 spec/配置；未 push/开 PR/合并；**未连接/未写入 5433 `qa_metadata`**；未动生产；未提交令牌/生产快照/真实用户明细。

---

## 1. 启动核对（任务书 §启动与交接）

在 worktree 根 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-08` 执行：

| 命令 | 结果 |
|---|---|
| `git status --short` | 起始 clean（仅后续本包新增 e2e spec/config/support 3 文件与 2 个 docs 文件，提交后 clean） |
| `git rev-parse HEAD` | `ac31c5adecd096294a149608f86d3c930da496d1`（分支 `nav/nav-08`） |
| `git branch --show-current` | `nav/nav-08` |
| `git diff --stat fe2fe77e0ed325085945ef8c921f41dd30149e36..HEAD -- frontend backend` | 137 files changed, 19624 insertions(+), 2532 deletions(-)（含 NAV-01/03/06 与 V1.5.2 补单，相对任务书基准已漂移） |

未执行 `git fetch origin main`（不覆盖工作区、未动远端）；本地 `origin/main` 引用与 HEAD 同为 `ac31c5ad`。

### 1.1 包 / PR 合入状态核实（按 git 记录，不把 PR 标题当已合入）

| 包 | 状态 | 证据 |
|---|---|---|
| NAV-01 `#344` | **已合入** | `0c51b4f7 docs(nav-01): 基线盘点与导航契约冻结`；`docs/nav/{contract.md,menu-map.json,fixtures/,tools/}` |
| NAV-03 `#347` | **已合入** | `2089a597 feat(nav-03): 七中心外壳、三级导航与路由匹配` |
| NAV-06 `#346` | **已合入** | `ac31c5ad feat(nav-06): 应用目录与采购协同工作区局部组件`（局部组件；`App.tsx` 未挂接 `/applications` 与 `/procurement` 工作区布局，见 `docs/nav/evidence/NAV-06.md §7/§8`） |
| NAV-02 `#348` | **未合入（在途 PR）** | 并行 worktree `.worktrees/nav-02` 证据：代码 `b940e2e9`；`57 passed` + `17 passed`；本分支不含其提交 |
| NAV-05 `#345` | **未合入（在途 PR）** | `.worktrees/nav-05` 证据：`83515589`/`760b0522`/`970bd52d`；定向 160 passed（新增 52） |
| NAV-04 `#350` | **未合入（在途 PR）** | `.worktrees/nav-02/.worktrees/nav-04` 证据：`bf7482f1`/`f6a9d9f2`；后端 80 passed + 关联 63 passed；前端 52 passed；`admin-menu-tree.spec.ts` 未执行 |
| NAV-07 `#349` | **未合入（在途 PR）** | `.worktrees/nav-02/.worktrees/nav-07` 证据：`b7d12b8a`；`test_nav_migration.py` 16 例 + 相关 38/57/129/29 passed；隔离库演练完成，**目标库 apply 未执行** |
| `#334/#337/#338/#339/#342` | **已合入 main** | `7bb420f0`(#334)、`24f0e513`(#337)、`fd303918`(#338)、`d17921ab`(#339)、`ddf96084`(#342)（在 main 历史中） |

> 上述未合入包的工作树证据**只作前置先验**；对应 AC 在 `docs/nav/acceptance.md` 中一律标 `待验（待 PR 合并后重测…）`，**不写 PASS**。

---

## 2. 复用项与缺口（按能力）

| 能力 | 复用（只读/既有） | 本包增量 / 缺口 |
|---|---|---|
| 导航契约与样本 | `docs/nav/contract.md`、`menu-map.json`、`fixtures/navigation.{business,technical,procurement,empty}.json`、`fixtures/abnormal/*` | 用例直接读取这些文件（fixtures 原样；七中心树由 `menu-map.json` 的 68 个有效项推导，排除隐藏/退役/非 canonical），不复制第二份菜单映射 |
| 七中心外壳与路由 | `CentersShell` / `CenterRail` / `CenterSecondaryNav` / `CenterNavGroup` / `MobileCenterNavigation` / `CenterBreadcrumb` / `DataPerspectiveSwitch` / `NavItem`（NAV-03，已合） | 新增浏览器层桌面/窄屏用例，逐档验证 `[data-mode]`、`[data-rail-center]`、`[data-nav-group]`、`[data-nav-item]`、`aria-current`、`aria-expanded`、`aria-pressed`、`data-nav-favorite`、`data-testid` 等真实渲染属性 |
| 旧壳回退 | `useNavigationShell`（404 → 旧 `GET /menu-config`）、`LegacyShell` | 新增 404 回退用例 + 旧收藏星标断言 |
| 应用目录 / 采购工作区 | `ApplicationDirectoryPage` / `ProcurementWorkspace*`（NAV-06 已合组件） | `/applications` 路由与 `/procurement` 工作区布局未挂接 `App.tsx` ⇒ 真实联调待验（`NAV-06.md §7/§8`） |
| 双视角 | `DataPerspectiveSwitch`（NAV-03 内置兜底，单视角隐藏） | NAV-05 `DataPerspectiveProvider` 未合入 ⇒ 本包仅验证壳内视角切换与单视角隐藏（非真实业务页面双视角/字段权限） |
| 管理树 / 授权 | `admin-menu-tree.spec.ts` 既有 E2E（需真实后端，未运行） | 不新增/不改既有 spec；真实管理树 E2E 待 NAV-04 合入 + 隔离后端复跑（`NAV-04.md §7 #1`） |
| 迁移 / 回滚 | NAV-07 工具/证据（未合） | 本包仅台账引用，不执行/不修改迁移；目标库 apply 阻塞（`NAV-07.md §7`） |
| 旧壳 E2E 配置 | `playwright.config.ts`（5173，复用共享栈）、`e2e/ont10.playwright.config.ts`（5174 先例） | **新增** `e2e/nav-centers.playwright.config.ts`（5175、`reuseExistingServer:false`、仅匹配 `nav-centers.spec.ts`）；**未改**根配置/既有配置 |
| 验收口径与既有台账 | 参考方案 §8 AC-01～13；R17 `summary.md`/`pending-signatures.md`/`disputes.csv`；R18 `summary.md`/`blockers.md`/`G1-G5.md`/L1–L3 CSV | 本包建立 `docs/nav/acceptance.md` 逐 AC 台账与 §4 阻塞清单；引用 R17/R18 实际数字（40 题批准 0/40、12 争议未裁、G1–G5 未签） |

---

## 3. 改动文件与交付清单

| 文件 | 类型 | 说明 |
|---|---|---|
| `frontend/e2e/nav-centers.spec.ts` | 新增（**e2e，不被 vitest 收集**） | 13 个 `test` 定义（三档桌面视口参数化 → 15 个执行用例）；基于 `mockApi` + 浏览器层路由 mock + 仓库 fixtures/menu-map；覆盖五档视口、三级导航选中态、抽屉/浮层键盘焦点、路由高亮、旧收藏、视角切换、空/错/重试、404 旧壳回退 |
| `frontend/e2e/nav-centers.playwright.config.ts` | 新增（专用配置） | 端口 5175、`reuseExistingServer:false`、仅匹配 `nav-centers.spec.ts`；原因：5173 被共享 docker `qa-frontend` 占用（`lsof` 确认 `docker` 监听 5173），复用会跑旧构建/共享数据面；沿用 `ont10.playwright.config.ts` 先例 |
| `frontend/e2e/support/navCentersMock.ts` | 新增（测试支撑，非 spec） | 共享脚手架：读取 NAV-01 fixtures/menu-map（只读）、合成七中心/双视角/旧两层响应、登录态、浏览器层路由 mock 与请求计数；不进 vitest 收集与覆盖率分母；仅因单文件超 800 行风格上限而拆分（spec 599 行 / 支撑 405 行） |
| `docs/nav/acceptance.md` | 新增 | AC-01～AC-13 逐条表（前置/输入/预期/实际/证据/责任人/重测 SHA/状态）、阻塞/待核清单 ①～⑦、发布/退回判定与正式启动结论 |
| `docs/nav/evidence/NAV-08.md` | 新增 | 本文件 |

未改动：`frontend/src/**`、`backend/**`、`alembic/**`、`frontend/playwright.config.ts`、`frontend/e2e/tsconfig.json`、任何既有 spec，以及 `docs/nav/{contract.md,menu-map.json,fixtures/}`。

---

## 4. 命令 / 退出码 / 用例数（本轮执行）

执行目录：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-08/frontend`（除注明外）。

| # | 命令 | 退出码 | 结果摘要 |
|---|---|---:|---|
| 1 | `npm run build`（`tsc -b && vite build`） | **0** | 构建成功（4622 modules transformed，built in 4.11s；仅既有 chunk >500kB 提示） |
| 2 | `npx tsc -b --pretty false` | **0** | 类型检查通过 |
| 3 | `npm test -- ...`（实际 `npx vitest run src/tests/AppLayoutCenters.test.tsx src/tests/AppLayoutCentersExtra.test.tsx src/tests/routeMatcherCenters.test.ts src/tests/useMenuConfigNavigation.test.tsx src/tests/navigationAdapterCenters.test.ts`） | **0** | **5 test files / 94 tests passed**（NAV-03 相关回归；stderr 有既有 jsdom `getComputedStyle(elt, pseudoElt)` 告警，非失败） |
| 4 | `npx tsc -p e2e/tsconfig.json --noEmit --pretty false` | 1（**既有错误**） | 仅既有 `e2e/p1_08.spec.ts`、`e2e/v13-d03-ontology-class-card.spec.ts` 等历史类型错误；`grep nav-centers` **无输出**（新增文件无类型错误）。根 `tsc -b` 只含 `src`（e2e 不参与构建） |
| 5 | `npx playwright test -c e2e/nav-centers.playwright.config.ts` | **1** | **14 passed / 1 failed**（15 用例，21.3s）；失败为 §5 新发现缺陷（390×844 顶栏遮挡），**未跳过/未删断言** |

补充：
- 运行 #5 前确认 5173 被共享 docker 栈占用、5174/5175 空闲；未对共享栈执行任何测试/写入；专用配置在 5175 启动本 worktree vite dev（`webServer` 自动启停）。
- 未跑后端 pytest（本包无后端改动；任务书验证命令中的后端用例依赖 NAV-02/04/07 未合入代码与独立测试库，本轮未执行/不伪造）。未跑全量 `npm run test:coverage`（无 `src/**` 改动，覆盖率分母/阈值不变；NAV-03/05/06 已记录各自全量覆盖率证据）。
- 未修改覆盖率阈值、CI 基线、门禁或保护规则；未跳过任何指定测试后报告通过。

---

## 5. 浏览器用例结果（15 执行用例，浏览器层 mock）

命令：`npx playwright test -c e2e/nav-centers.playwright.config.ts`（exit 1：14 passed / 1 failed）

| # | 用例 | 结果 |
|---|---|---|
| 1 | 三栏布局 1920×1080：七中心轨、三级导航与选中态 | PASS |
| 2 | 三栏布局 1440×900：七中心轨、三级导航与选中态 | PASS |
| 3 | 三栏布局 1280×800：七中心轨、三级导航与选中态 | PASS |
| 4 | 1024×768：图标轨浮层、Tab 顺序、Esc 恢复焦点与 Enter/Space 键盘操作 | PASS |
| 5 | 390×844：Drawer 导航覆盖全部授权中心、分组可展开、选中叶子跳转并关闭（键盘打开/Esc 关闭） | PASS |
| 6 | 390×844：顶栏「打开菜单」按钮可被指针点击（不被他控件遮挡） | **FAIL（缺陷）** |
| 7 | 路由高亮：重定向、query 页签深链、详情内页与旧书签均定位到正确叶子 | PASS |
| 8 | 未授权/隐藏路径不高亮、不回落父叶或首个菜单 | PASS |
| 9 | 旧收藏：旧叶 code 星标高亮、点击切换并全量保存，退役码不渲染 | PASS |
| 10 | 双视角：默认业务、切换技术不重复实体、切回业务保留导航上下文 | PASS |
| 11 | 单视角：不渲染视角切换器，仅显示授权视角分组 | PASS |
| 12 | 空授权：展示空态，不伪造中心/菜单，也不回退旧壳 | PASS |
| 13 | 5xx 错误：显式错误态 + 重试后恢复新壳，不静默回退旧壳 | PASS |
| 14 | 网络错误：同样进入显式错误态，不回退旧壳 | PASS |
| 15 | 404 旧壳回退：ENABLE_NAV_CENTERS 关闭时调用旧接口并渲染旧壳与旧收藏 | PASS |

### 5.1 缺陷登记（新发现，退 A 线 NAV-03）

- **位置**：`frontend/src/components/layout/CenterTopBar.tsx` / `centers.module.css`（`.topBar` / `.topBarRight{flex-shrink:0}`；`centers.module.css` 仅有 `prefers-reduced-motion` 媒体查询，无移动端顶栏收敛规则）。
- **复现**：1920/1440/1280/1024/390 五档中仅 390×844；打开 `/business-objects`（`data-mode="drawer"`），尝试指针点击顶栏「打开菜单」按钮。
- **实际**：390 宽下右侧控件（antd Switch、LanguageSwitch、MessageBell、首页快捷、UserMenu）总量超出可用宽度且 `flex-shrink:0`，向左覆盖菜单按钮/品牌；Playwright 点击报：
  `<div class="ant-switch-handle"></div> from <div class="_topBarRight_1t0zg_39">…</div> subtree intercepts pointer events`（5s 超时）。
- **影响**：390×844 档 Drawer **无法用指针打开**（键盘 Enter 可打开），不符合方案 §2.4「≤767 顶栏菜单按钮打开 Drawer；移动操作不依赖 hover」与 §8.2 分辨率验收。截图见运行期 `frontend/test-results/.../test-failed-1.png`（未入库）。
- **处置**：本包不改共享导航/theme（A 线 owner）；保留该失败用例作为缺陷回归守卫；修复后复跑本配置期望 15/15 通过。
- **注意**：本轮 `npm run build` 的 dev server 为 React StrictMode（挂载 effect 双触发），用例对请求计数采用 `>= 1` / 行为断言而非精确 1 次，避免把 dev 双触发误判为缺陷；生产构建不受此影响。

---

## 6. 新增测试文件 / 节点清单（交 B5）

| 文件 | 是否 vitest 收集 | 说明 |
|---|---|---|
| `frontend/e2e/nav-centers.spec.ts` | **否**（`frontend/vitest.config.ts` 明确 `exclude: ["e2e/**", ...]`） | Playwright E2E，15 执行用例（13 `test` 定义 × 三档视口参数化）；**不进** vitest 覆盖率分母、**不进** unit/integration CI 基线 |
| `frontend/e2e/nav-centers.playwright.config.ts` | 否 | Playwright 专用配置（新增文件，非测试节点；不进基线） |
| `frontend/e2e/support/navCentersMock.ts` | 否 | 测试支撑模块（非 `*.spec.ts` / 非 `*.test.ts`；不被 vitest 收集，不进覆盖率/基线） |
| `docs/nav/acceptance.md`、`docs/nav/evidence/NAV-08.md` | 否 | 文档 |

- 本包**未新增** backend 测试文件/节点；**未改**任何既有测试文件；无 integration/unit 节点变化 ⇒ 按现行 CI 基线规则**无需重算基线**（请 B5 复核确认）。
- 是否把 `nav-centers.spec.ts` 纳入远端 CI：本包未改 `.github/workflows/*`；由 B5/主控决定（若纳入需提供测试服务/专用配置与基线裁决；当前仅有本地浏览器 mock 运行证据）。

---

## 7. 阻塞 / 待核摘要（详见 `docs/nav/acceptance.md §4`）

1. 目标库脱敏快照缺失；自定义 `item.aiapplication` 与 `item.aiApplications` 同路由冲突；隐藏漂移（备份 21 vs seed 7、`section.research`、`item.procurementBindings`）；`item.adminFeatureRules` 旧挂载；退役码授权引用；生产功能旗标状态未知（`NAV-01.md §6 结论②`、`menu-map.json.conflicts.onSiteVerification`、`NAV-07.md §7`）。
2. NAV-07 目标库 apply 阻塞（**未执行；未经确认不得迁移生产库**）；隔离库演练通过仅作先验。
3. 真实浏览器 / 真实身份 / 真实模型 / MCP 环境缺失（`R18 blockers.md` B-01–B-09）。
4. 40 题业务批准 **0/40**、12 项争议 **未裁**（R17 `pending-signatures.md` / `disputes.csv`）；G1–G5 **未签**（R18 `G1-G5.md` 通过列全 0）。
5. 导航加载性能 p95 基线未锁（方案 §8.2；NAV-01 未含性能基线；NAV-02 仅有 3→30 节点 3 条 SQL 断言）。
6. J07/J08、P-01～P-06 待确认（R18 B-14；`menu-map.json.conflicts.pendingDecisions`）。
7. 本轮新缺陷：390×844 顶栏遮挡（退 A 线 NAV-03）。

**正式启动/签收结论**：**不具备正式签收条件**。可先继续用例/预演/缺陷修复；待 02～07 P0 合入**同一候选 SHA**、07 演练证据完整（含获授权后的目标库流程）、真实环境就绪、业务签认与 G1–G5 签署、候选 CI 必需检查通过后，再按同 SHA 重测本台账全部 AC。

---

## 8. 下游可启动范围与复跑条件

- **A 线（NAV-03 owner）**：修复 390×844 顶栏遮挡；复跑：
  `cd frontend && npx playwright test -c e2e/nav-centers.playwright.config.ts`（期望 15/15 通过）。
- **B 线 / C 线**：待本文与 `acceptance.md` 核对各自包证据；PR 合并后按新候选 SHA 重测受影响链路（AC-01～AC-08）。
- **D 线（NAV-07）**：按 `NAV-07.md §7` 关闭现场阻塞后执行目标库 `dry-run/apply/verify/rollback`（需单独授权与备份），回填 AC-12 证据与指纹。
- **B5/主控**：确认新增 e2e 文件不进 vitest/CI 基线；候选冻结后登记重测 SHA 并跑必需检查（`merge-gate / failure-set-diff`、Frontend typecheck+coverage、Backend unit/integration shards）。
- **正式验收复跑条件**：隔离部署 + 真实测试身份（仅业务/仅技术/双视角/仅首页/采购-only/无授权）+ 真实库/模型/MCP + 业务签认；补拍五档实机截图并归档关键截图/脱敏日志。
- **本包复跑命令（本地）**：
  ```bash
  cd frontend
  npm run build
  npx tsc -b
  npx vitest run src/tests/AppLayoutCenters.test.tsx src/tests/AppLayoutCentersExtra.test.tsx src/tests/routeMatcherCenters.test.ts src/tests/useMenuConfigNavigation.test.tsx src/tests/navigationAdapterCenters.test.ts
  npx playwright test -c e2e/nav-centers.playwright.config.ts
  ```

---

## 9. 脱敏与合规声明

- 交付物仅含合成 fixtures / `menu-map.json` 公开映射 / 聚合计数 / 测试名与路径；无令牌、无生产快照、无真实用户明细。
- 用例全部在浏览器层 mock `/api/v1`，未连接真实后端/DB；`loginAsMock` 仅写入假 token 与虚构测试用户。
- 未 push / 未开 PR / 未合并 / 未动生产 / 未连接或写入 5433 `qa_metadata`；未代签 G1–G5；未将未执行项写为 PASS。
