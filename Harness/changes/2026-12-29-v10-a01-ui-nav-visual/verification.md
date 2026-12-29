# V1.0 A01 · UI 样板全局导航与视觉收口 · verification

- **候选 SHA**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（`origin/main` = 本分支基线；worktree `.worktrees/a01`）
- **分支**：`feat/a01-ui-nav-visual`
- **被测产品代码**：与 `origin/main` 完全一致（本包产品代码零改动；`frontend/src`、`backend/app` 未改）
- **环境**（A01 自建隔离栈，见 `baseline.md` §2/§2.1）：
  - 前端 `http://localhost:5182`（vite dev，worktree 源码）→ 后端 `http://127.0.0.1:18002`（uvicorn，worktree 源码）
  - PG `localhost:5434 / qa_metadata_test_a01`（alembic `0234`，真实库；无 mock）
  - 旧壳反例：前端 `5183` → 后端 `18003`（同库，`ENABLE_NAV_CENTERS=false`、`ENABLE_ONTOLOGY_MODELING=true`）
  - 开关：`ENABLE_NAV_CENTERS=true`、`APP_ENV=development`、`AUTH_MODE=real`、`WIKI_VECTOR_SYNC_ENABLED=false`、`RATE_LIMIT_ENABLED=false`；其余 AI/编排开关缺省关
- **浏览器 / 角色 / 缩放**：Chromium **151.0.7922.34**（Playwright bundled）；`d01_admin_a` / `d01_buyer_proc` / `d01_user_plain` 等合成隔离身份；浅色、中文、100%、DPR 1、1440×900
- **时间**：2026-12-29（UTC 记录）

---

## 1. 结果总览

| 验收项 | 实测结果 | 证据 | 状态 |
|---|---|---|---|
| 既有 58 项台账复核 | 54 项 PASS（本包 82 项独立实测 + 既有证据只读引用，见 §4）；4 项按外部依赖/用户口径登记： #4/#45 依赖 #381（PR #393）；#29 DEV-10 WAIT_USER；#51 DEV-17 用户决定保留中文 | §4、metrics JSON；外部只读：`origin/feat/v10-w0-batch-b03:docs/nav/evidence/UI-V15.md` | PASS（含 2 项外部依赖） |
| DEV-01–20 复核 | 16 项回归 PASS（本包实测 + 既有只读证据）；DEV-02/DEV-15 待 #393 的 #381；DEV-10 WAIT_USER；DEV-15 余项与 DEV-02 同一 #381；DEV-17 不修 | §5 | PASS（含外部依赖） |
| 七中心/29 组/页面注册 + 开关 | 7 中心 / 29 组 / 57 唯一页（60 呈现）+ 1 utility；warnings=0；`ENABLE_NAV_CENTERS=false` → 404 `NAV_CENTERS_DISABLED` + 旧壳；AI/编排默认关 | §6 | PASS |
| 路由刷新/返回/高亮/折叠展开/权限/无重复透视 | 刷新保高亮、菜单跳转+返回正确、折叠展开不改路由、双视角切换器唯一（1/0）、6 身份菜单矩阵、未授权路由无高亮 | §6、metrics JSON `checks`（82/82） | PASS |
| 1440×900 视觉测量 | 通栏 64px；首排卡片顶 239px；标题 20/600；工具栏 1 行；宽搜索 445.5px；无横向溢出；toast 常态 0；详情见 §3 | `evidence/a01-nav-visual-metrics-d3d6731a.json`、`evidence/A01_*.png` | PASS（#4/#45 外部依赖） |
| 普通用户不可越权 + 建模入口 | buyer/user_plain/reviewer 菜单收敛；全部写面 403；未授权路由无高亮；`/object-workbench` 建模入口可见但服务端 403（无越权，记 UI-V10 后续） | §6.4、metrics JSON | PASS |
| 开发版直连真实后端；前端单测/tsc/E2E/后端回归 | 见 §2 命令与退出码 | `evidence/*.log` | PASS |
| 未解决视觉差异 | DEV-10（待用户裁定）、#381 依赖项（合并 #393 后闭合）、DEV-17 用户决定保留中文 | §7 | WAIT_USER / 外部依赖 |

---

## 2. 命令、退出码与原始日志

| # | 命令（均在 `.worktrees/a01` 内执行；口令仅环境变量） | 退出码 | 结果 / 日志 |
|---|---|---:|---|
| 1 | `cd frontend && npx tsc -b` | **0** | 无错误；`evidence/frontend-tsc.log` |
| 2 | `cd frontend && npx vitest run --reporter=dot` | **0** | **409 files / 4239 tests passed**；`evidence/frontend-vitest-full.log` |
| 3 | 定向 vitest（37 文件：`navSampleScope`、`v13Dev07UniquePerspectiveSwitch`、`v13Dev18Dev20`、`AppLayoutCenters*`、`CenterTopBarCompact`、`menuConfig*`、`navigation*`、`dataPerspective*`、`BusinessObjectPage`、`ui02/ui03/ui07`、`globalErrorToast`、`navRetryRestoresIdentity` 等） | **0** | **37 files / 472 tests passed**；`evidence/frontend-vitest-targeted.log` |
| 4 | `cd frontend && npx playwright test -c e2e/nav-centers.playwright.config.ts --workers=1 --reporter=list` | **0** | **15 passed**（七中心壳逻辑回归：五档视口/高亮/折叠/视角/空态/5xx/404 旧壳）；`evidence/frontend-e2e-nav-centers.log` |
| 5 | `NAV_UI_BASE_URL=http://localhost:5182 NAV_UI_USERNAME=d01_admin_a NAV_UI_PASSWORD=<env> NAV_UI_SHA=d3d6731a NAV_UI_PHASE=after NAV_UI_ONLY=V31 NAV_UI_SHOTS_DIR=<abs evidence/shots> NAV_UI_RUN_FILE=<abs evidence/run-nav-ui-real-a01.json> npx playwright test -c e2e/nav-ui-real.playwright.config.ts --workers=1 --reporter=list` | **0** | **2 passed**（V31：5 视口真实截图 + 汇总）；`evidence/frontend-e2e-nav-ui-real-V31.log` |
| 6 | 同上 `NAV_UI_ONLY=V01,V02,V30,V32,V33,V34,V35,V36,V37,V38,V39`（分两批；首轮曾因后端默认限流 429 失败，已设 `RATE_LIMIT_ENABLED=false` 后重跑全绿） | **0** | **9 passed**（多余行合计 12 行 / 42 张原图）；`evidence/frontend-e2e-nav-ui-real-more.log`、`run-nav-ui-real-a01.json` |
| 7 | `A01_BASE_URL=http://localhost:5182 A01_LEGACY_BASE_URL=http://localhost:5183 … node Harness/changes/2026-12-29-v10-a01-ui-nav-visual/tools/a01_verify_nav_visual.mjs` | **0** | **82/82 checks PASS**；`evidence/a01-nav-visual-metrics-d3d6731a.json`、`evidence/a01-verify-stdout.log`、8 张 1440×900 原图 |
| 8 | 后端（隔离库 `qa_metadata_test_a01_pt`，pytest 锁；测试环境 unset `AUTH_MODE`/`AUTH_STUB_ENABLED` 沿用测试 stub 默认，`TEST_NEO4J_URI=bolt://localhost:7688`）`python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly`：`test_menu_config_api.py`、`test_menu_baseline_snapshot.py`、`test_nav_migration.py`、`test_seed_menu_config.py`、`test_governance_write_route_auth.py`、`test_v14_d10_menu_seed_alignment.py`、`test_agent_orchestration_menu_seed.py`、`test_menu_config_delete_guard.py` | **0** | **316 passed**（1 既有 pymilvus warning；`348.96s / 0:05:48`）；`evidence/backend-nav-pytest.log`、`backend-nav-pytest.exit` |

> 说明：命令 5/6 使用 `nav-ui-real` 既有断言，**不拦截 `/api/v1`**（真实浏览器 + 真实后端）；
> 其输出写入本包 `evidence/`（`run-nav-ui-real-a01.json`、`shots/`），**未覆盖**
> `docs/nav/ui/run-v13-after.json` / `shots/v13-after/**` 等历史证据。
> 过程失败如实记录：首轮真实 E2E 因 D01 共享库被并发清空（401/429）失败；改用自建隔离库并
> 关闭限流后重跑通过。首次 `nav-ui-real` 登录超时系 Vite 冷启动依赖重载（预热后通过）。

---

## 3. 1440×900 实测（真实部署入口 / 计算样式）

> 全部取自已登录真实浏览器（`getComputedStyle` / `getBoundingClientRect`，只读），
> 原始值在 `evidence/a01-nav-visual-metrics-d3d6731a.json` → `scenarios.admin.metrics`。
> 角色 `d01_admin_a`；路由 `/business-objects`；浅色/中文/100%/DPR1/1440×900；SHA `d3d6731a`；
> 浏览器 Chromium 151.0.7922.34。原图：`evidence/A01_1440x900_business_objects_admin_d3d6731a.png`
> （另有 `_full` 长页、`list` 列表视图、`local_import_technical`、`buyer_proc`、`object_workbench_buyer_proc`、
> `user_plain`、`legacy_switch_off` 共 8 张；`evidence/screenshot-manifest.json` 含 sha256）。

| 测点 | 预期（V1.3 标准） | 实测（main `d3d6731a`） | 结果 |
|---|---|---|---|
| 通栏高度 | 64±2px | **64px**（rect.height=64） | PASS |
| 通栏白底 / 无圆角 / 无投影 | #FFFFFF / 0 / none | rgb(255,255,255) / 0px / none | PASS |
| 通栏底边无灰缝 | 无可见分隔线 | **`1px solid rgb(226,232,240)`（灰缝，待 #381/PR #393）** | 外部依赖（#381 实测 `1px solid rgba(0,0,0,0)`，UI-V15.md §5.1 #4） |
| 一级轨宽 / 背景 | 88±2px / #172C48 | **88px** / rgb(23,44,72) | PASS |
| 一级普通文字 / 选中底 | #B8CBE0 / #3267A2 | rgb(184,203,224) / rgb(50,103,162)；字号 12px | PASS |
| 二级栏宽 / 背景 | 236±2px / #F4F8FC | **236px** / rgb(244,248,252) | PASS |
| 二级中心标题 | 18px / 600 | **18px / 600**；颜色 main=rgb(15,23,42)（待 #381 → #161B22） | 字号 PASS；色外部依赖 |
| 二级分组 / 叶 | 16px / 500；14px | 16px/500；14px | PASS |
| 叶选中底 / 字色 | #DCE9FA / #2563C5 | rgb(220,233,250) / rgb(37,99,197) | PASS |
| 双视角入口唯一 | 1 组（二级栏） | secondaryCount=1 / pageCount=0；按钮：业务视角/技术视角 | PASS |
| 工作区左内边距 | 20～24px | **24px**（contentLeftGap=24） | PASS |
| 页标题字号/字重/色 | 20px/600/#161B22 | **20px/600**；rgb(22,27,34)=#161B22 | PASS |
| 宽搜索占剩余宽度 | flex 占剩余 | 包装层 **445.5px**、input 405.5px、圆角 8px | PASS |
| 工具栏 1440 不换行 | 1 行 | rowCount=1，高 36px，`flex-wrap: nowrap` | PASS |
| 首排卡片顶部 | ≤260px（基线 239px） | **239px**（余量 21px） | PASS |
| 卡片网格 | 宽屏自适应 | 列数 3；gap 14px；数量 7（真实数据） | PASS |
| 卡片外观 | 白底 1px #DFE6EF / 圆角 8~10 / 无投影 | rgb(255,255,255) / 1px solid rgb(223,230,239) / 10px / none | PASS |
| 卡片字体 | 名称 16px 突出；正文 14 / 辅助 13 | 名称 16px/600（color main=#0F172A，待 #381）；域 14px；描述/责任/编码 13px；编码 #64748B | 字号 PASS；名称色外部依赖 |
| 真实已发布绿 | #21966A | `A01PUB`「已发布」color rgb(33,150,106)、bg rgb(234,247,240) | PASS |
| 真实责任人 | 显示名 | `A01PUB`「责任人：D01 采购角色」；无发布指针 `SUPPLIER`/`A01LONG` 仍「待维护」 | PASS |
| 长名 / 多域 | 截断可达 / 主+附域 | `A01LONG` 省略号 + tooltip；附域「物流域 LOGISTICS」「质量域 QUALITY」 | PASS |
| 业务视角列表字段 | 不露技术字段 | 表头：名称/主数据域/附加数据域/图标签/描述/操作（无「对象代码」）；首行 top=308 | PASS |
| 横向溢出 | 无 | docClientWidth=1440，docScrollWidth=1440 → false | PASS |
| 常态 toast | 无重复弹窗 | toasts.count=0；异常态单发见外部证据 UI-V15.md §5.7 #47（toasts.count=1） | PASS |
| 列表首屏 | 列表视图可读 | `evidence/A01_1440x900_business_objects_list_admin_d3d6731a.png`（7 行，无横滚） | PASS |

> 作用域隔离：`sampleScope.active=true`；根节点 inline `--header-height: 64px`、
> `--topbar-divider-color: transparent`、`--page-title-color: #161b22`；全局 `--color-border: #e2e8f0`
> 未改 ⇒ 普通路由/暗色不受影响（#381 补 `--nav-panel-title-color` / `--card-name-color`，
> 见 `baseline.md` §3；非样板路由/暗色隔离证据见外部 UI-V15.md §5.9）。

---

## 4. 既有 58 项台账（逐项回归 / 状态）

> 列「本包证据」= 本包 `evidence/a01-nav-visual-metrics-d3d6731a.json`（checks / metrics）与
> `evidence/A01_*.png`；列「UI-V15.md」= 外部只读证据
> `origin/feat/v10-w0-batch-b03:docs/nav/evidence/UI-V15.md`（PR #393，候选 `cd3eb943` = #381；**未重拍/未覆盖**）。
> 「改前」列引用只读 `docs/nav/evidence/UI-V15-A-before.md` §5。

| # | 判定点 | 预期 | 改前（UI-V15-A） | 本包 / 改后（main `d3d6731a` + 外部 #381） | 本包证据 | 结果 |
|---:|---|---|---|---|---|---|
| 1 | 通栏高度 | 64±2px | 72px（DEV-01） | **64px** | metrics.topbar.rect | ✅ PASS |
| 2 | 通栏白底 | #FFFFFF | ✔ | rgb(255,255,255) | metrics.topbar.style | ✅ PASS |
| 3 | 无圆角/无投影 | 0 / none | 0px / none | 0px / none | metrics.topbar.style | ✅ PASS |
| 4 | 无灰缝 | 无分隔线 | 1px #E2E8F0（DEV-02） | main 仍 `1px solid rgb(226,232,240)`；#381 已修（`1px solid rgba(0,0,0,0)`） | metrics.topbar.style.borderBottom；UI-V15.md §5.1 #4 | ⏳ **外部依赖 #393**（#381 已修） |
| 5 | 单品牌 | Easy AI Plat 唯一 | ✔ | ✔（截图 + 壳顶栏单品牌） | `A01_1440x900_business_objects_admin_d3d6731a.png`；UI-V15.md #5 | ✅ PASS |
| 6 | 通知/个人右对齐 | 右对齐 | ✔ | ✔（截图右端铃铛 + `d01_admin_a`） | 同上；UI-V15.md #6 | ✅ PASS |
| 7 | 一级宽 | 88±2px | 88px | **88px** | metrics.rail.rect | ✅ PASS |
| 8 | 一级背景 | #172C48 | ✔ | rgb(23,44,72) | metrics.rail.style | ✅ PASS |
| 9 | 图标上文字下 | 纵向 | ✔ | ✔（截图 + rail column 布局） | 截图；UI-V15.md #9 | ✅ PASS |
| 10 | 选中底/字色 | #3267A2 / 白 | ✔ | rgb(50,103,162) / rgb(255,255,255) | metrics.rail.activeItem.style | ✅ PASS |
| 11 | 普通文字色 | #B8CBE0 | #B9C9DD（DEV-03） | **rgb(184,203,224)** | metrics.rail.normalItem.labelStyle | ✅ PASS |
| 12 | 文字字号 | 12px | 12px | 12px | 同上 | ✅ PASS |
| 13 | 二级宽 | 236±2px | 236px | **236px** | metrics.secondary.rect | ✅ PASS |
| 14 | 二级背景 | #F4F8FC | ✔ | rgb(244,248,252) | metrics.secondary.style | ✅ PASS |
| 15 | 中心标题字号 | 18px | 16px（DEV-04） | **18px / 600** | metrics.secondary.title.style | ✅ PASS |
| 16 | 分组字号 | 16px | 14px（DEV-05） | **16px / 500** | metrics.secondary.groupLabelStyle | ✅ PASS |
| 17 | 叶字号 | 14px | 14px | 14px | metrics.secondary.activeLeaf.style | ✅ PASS |
| 18 | 文件夹+展开箭头 | 有 | ✔ | ✔（分组带箭头，`aria-expanded` 折叠实测） | `steps.collapse`；截图；UI-V15.md #18 | ✅ PASS |
| 19 | 选中底色 | #DCE9FA | ✔ | rgb(220,233,250) | metrics.secondary.activeLeaf.style | ✅ PASS |
| 20 | 选中文字色 | #2563C5 | #215BA4（DEV-06） | **rgb(37,99,197)** | 同上 | ✅ PASS |
| 21 | 双视角只一组 | 1 组 | 2 组（DEV-07） | **secondaryCount=1 / pageCount=0** | metrics.perspectiveSwitch | ✅ PASS |
| 22 | 连续白底 | 白 | ✔ | ✔（截图 + workspace 白底） | 截图；UI-V15.md #22 | ✅ PASS |
| 23 | 内边距 | 20～24px | 24px | **24px** | metrics.workspace.contentLeftGap | ✅ PASS |
| 24 | 标题字号/字重 | 20px / 600 | 22px（DEV-08） | **20px / 600** | metrics.pageHeader.title.style | ✅ PASS |
| 25 | 标题与操作同排 | 同排 | ✔ | ✔（标题左，「新建」+「使用帮助」右） | 截图；UI-V15.md #25 | ✅ PASS |
| 26 | 帮助默认收起 | 收起 | ✔ | ✔（行内触发，抽屉关闭；toasts=0） | 截图；UI-V15.md #26 | ✅ PASS |
| 27 | 正文字号 | 14px | 13px（DEV-09） | 域 **14px** | metrics.cards.typographyFirst.domain | ✅ PASS |
| 28 | 辅助字号 | 13px | 12px（DEV-09） | 描述/责任/编码 **13px** | metrics.cards.typographyFirst.* | ✅ PASS |
| 29 | 标题文案 | 「业务对象管理」 | 「业务对象」（DEV-10） | 仍「业务对象」 | metrics.pageHeader.title.text | ⚠️ **WAIT_USER**（不自行改） |
| 30 | 宽搜索占剩余 | 占剩余宽度 | 固定 240px（DEV-11） | **445.5px** 包装层 / 405.5px input | metrics.search.toolbarWrapper | ✅ PASS |
| 31 | 输入框圆角 | 8px | 8px | 8px | metrics.search.toolbarWrapper.style | ✅ PASS |
| 32 | 1440 筛选不换行 | 不换行 | 3 行（DEV-12 关联） | **1 行 / 36px / nowrap** | metrics.toolbar | ✅ PASS |
| 33 | 首排卡片顶部 | ≤260px | 423px（DEV-12） | **239px** | metrics.cards.first.topViewport | ✅ PASS |
| 34 | 白底 + 1px #DFE6EF | ✔ | ✔ | rgb(255,255,255) / 1px rgb(223,230,239) | metrics.cards.first | ✅ PASS |
| 35 | 圆角 | 8～10px | 10px | 10px | 同上 | ✅ PASS |
| 36 | 间距 | 14～16px | 14px | 14px | metrics.cards.gridGap | ✅ PASS |
| 37 | 图标与名称 16px | 16px | 名称 14px（DEV-13） | 图标 16px；名称 **16px/600** | metrics.cards.typographyFirst | ✅ PASS |
| 38 | 中文域 | 中文域 | ✔ | ✔（采购域/质量域/物流域 + 原码） | 截图 12 / `A01LONG` 附域 | ✅ PASS |
| 39 | 真实已发布绿 | #21966A | 灰标（BLOCKED-B03） | `A01PUB`「已发布」rgb(33,150,106) | metrics.cards.published | ✅ PASS |
| 40 | 责任信息 | 真实责任人 | 待维护（BLOCKED-B03） | 「责任人：D01 采购角色」；无指针对象仍待维护 | metrics.cards.published / pendingExample | ✅ PASS |
| 41 | 无装饰条/抬升 | ✔ | ✔ | boxShadow=none | metrics.cards.first | ✅ PASS |
| 42 | 宽屏自适应列数 | 自适应 | 1440→3 等 | 1440→**3**；V31 五视口原图见本包 shots；外部五档（3/5/3/3/2/1） | metrics.cards.gridColumns；UI-V15.md #42 | ✅ PASS |
| 43 | 长名 | 截断+可达 | ✔ | `A01LONG` 省略号 + tooltip 全名/编码 | 截图 11/13；UI-V15.md #43 | ✅ PASS |
| 44 | 多域 | 主域+附域 | ✔ | 主域采购 + 附域物流域/质量域标签 | `A01LONG.attachedText`；截图 | ✅ PASS |
| 45 | 标题色 | #161B22 | 三处 #0F172A（DEV-15） | 页标题 rgb(22,27,34)；二级标题/卡片名 main 仍 rgb(15,23,42)（#381 已修三处 #161B22） | metrics.pageHeader + pendingExternal381；UI-V15.md §5.1/#45 | ⏳ **外部依赖 #393**（#381 已修） |
| 46 | 辅助色 | #64748B | ✔ | 编码 rgb(100,116,139) | metrics.cards.typographyFirst.code | ✅ PASS |
| 47 | 无遮挡/越界/无意义横滚 | ✔ | 13 条 toast 堆叠（DEV-16） | 常态无横滚、toasts=0；失败态单发见外部（toasts.count=1） | metrics.overflow / toasts；UI-V15.md #47；单测 `globalErrorToast*` | ✅ PASS |
| 48 | 键盘可见 | ✔ | ✔ | 卡片 `role=link tabIndex=0`；既有焦点断言 | 代码 + UI-V15.md #48；`nav-centers.spec.ts` 键盘用例 | ✅ PASS |
| 49 | 触控目标 44px | 建议 | ✔ | 一级项 72×68；390 菜单按钮 44×44 | metrics.rail.activeItem.rect；UI-V15.md #49 | ✅ PASS |
| 50 | 暗色 | 可用 | ✔ | 未改；外部证据 darkAlgorithm 可用 | UI-V15.md #50（本包未重拍） | ✅ PASS（回归引用） |
| 51 | 英文 | 全英文 | 截断 + 叶/域名中文（DEV-17） | 外壳全英、视角不截断；叶标签/域名中文 —— **用户 2026-12-29 决定保留中文、不本地化** | UI-V15.md #51；本包不改 | ✅ PASS（用户决定不修） |
| 52 | 空态 | 空态 | ✔ | 无数据时同一空态文案（user_plain 0 卡片 / buyer 0 卡片） | `userPlain.ui.businessObjects`；UI-V15.md #52 | ✅ PASS |
| 53 | 只读 | 只读提示 | 仍露写入口（DEV-18） | buyer_proc：只读提示条、无「新建」/建模；rail 5 中心 | `buyerProc.ui.businessObjects`；截图 | ✅ PASS |
| 54 | 失败重试 | 有「重试」可恢复 | 身份未恢复（DEV-19） | 失败态「重 试」+ 恢复身份（既有真实断连证据） | UI-V15.md #54；单测 `navRetryRestoresIdentity`/`useRestoreUser` 全绿 | ✅ PASS（回归引用） |
| 55 | 列表视图字段 | 业务/技术分离 | 露对象代码（DEV-20） | 表头 名称/主数据域/附加数据域/图标签/描述/操作（无对象代码） | `admin.steps.listView`；`A01_..._list_admin.png` | ✅ PASS |
| 56 | 移动端菜单 | 折叠+展开图 | ✔ | 390 抽屉导航（V31 390 原图本包已采；交互见 nav-centers 用例） | `evidence/shots/V31_business_390x844_*`；UI-V15.md #56 | ✅ PASS |
| 57 | 883 同尺寸对照 | 与原型同尺寸 | 已采 | 已采（UI-V15-A/B 只读保留） | UI-V15-A / UI-V15.md #57（未重拍） | ✅ PASS（回归引用） |
| 58 | 原型顺序 | 一级→二级→工作区 | 一致 | 一致（截图：左轨/中二级栏/右工作区） | `A01_..._admin.png`；UI-V15.md #58 | ✅ PASS |

---

## 5. DEV-01–20 偏差闭合（复核结论）

| 偏差 | 本包实测/结论 | 证据 | 状态 |
|---|---|---|---|
| DEV-01 通栏 72px | 64px | metrics.topbar.rect | ✅ 已闭合 |
| DEV-02 通栏灰缝 | main 仍 `1px solid rgb(226,232,240)`；#381 `cd3eb943` 改走 `--topbar-divider-color: transparent` | `pendingExternal381`；UI-V15.md §5.1 #4 | ⏳ 待 #393 合入 |
| DEV-03 一级普通文字 | rgb(184,203,224) = #B8CBE0 | metrics.rail.normalItem | ✅ 已闭合 |
| DEV-04 二级中心标题 | 18px/600 | metrics.secondary.title | ✅ 已闭合 |
| DEV-05 二级分组 | 16px/500 | metrics.secondary.groupLabelStyle | ✅ 已闭合 |
| DEV-06 选中文字 | rgb(37,99,197) = #2563C5 | metrics.secondary.activeLeaf | ✅ 已闭合 |
| DEV-07 双视角两组 | 1/0 | metrics.perspectiveSwitch | ✅ 已闭合 |
| DEV-08 页标题 22px | 20px/600 | metrics.pageHeader | ✅ 已闭合 |
| DEV-09 卡片正文/辅助 | 14 / 13 | metrics.cards.typographyFirst | ✅ 已闭合 |
| DEV-10 页标题文案 | 「业务对象」 | metrics.pageHeader.title.text | ⚠️ WAIT_USER |
| DEV-11 搜索固定宽 | 445.5px | metrics.search.toolbarWrapper | ✅ 已闭合 |
| DEV-12 首排卡片顶 423px | 239px | metrics.cards.first.topViewport | ✅ 已闭合 |
| DEV-13 卡片名 14px | 16px/600 | metrics.cards.typographyFirst.name | ✅ 已闭合 |
| DEV-14 状态灰标 | `A01PUB` 已发布 #21966A；`SUPPLIER` 待维护 | metrics.cards.published/pendingExample | ✅ 已闭合（#370/B03） |
| DEV-15 标题色 #0F172A | 页标题 #161B22；二级/卡片名 main 仍 #0F172A（#381 已修） | pendingExternal381；UI-V15.md #45 | ⏳ 待 #393 合入 |
| DEV-16 13 条 toast | 常态 0；失败态单发 1（外部证据） | metrics.toasts；UI-V15.md #47；单测 | ✅ 已闭合（#380） |
| DEV-17 英文态中文 | 用户决定保留中文（不修） | UI-V15.md #51 | ✅ 用户决定 |
| DEV-18 只读露写入口 | buyer_proc 无新建/建模 | buyerProc.ui.businessObjects | ✅ 已闭合（#380） |
| DEV-19 重试身份未恢复 | 既有真实断连重试修复 + 单测全绿 | UI-V15.md #54；单测 | ✅ 已闭合（#380） |
| DEV-20 列表露技术字段 | 业务视角无对象代码列 | steps.listView | ✅ 已闭合（#380） |

---

## 6. 导航 / 路由 / 权限 / 开关矩阵

### 6.1 菜单注册（真实导航接口 `GET /api/v1/menu-config/navigation`，`warnings=0`）

- **7 中心**（顺序）：`center.qa`、`center.app`、`center.knowledge`、`center.data`、`center.ops`、`center.security`、`center.system`
- **29 组**；**57 个唯一页码** / **60 个页面呈现**（`item.ontology`：`business-semantics` + `business-relation` + `technical`；`item.ontologyProperties`：`business-property` + `technical`）；**1 utility**（`item.home`）
- 无重复 `presentationId`；`center.data` 视角 `[business, technical]`，默认 `business`
- 完整响应：`evidence/navigation-admin-a01.json`；摘要：metrics JSON `scenarios.admin.nav`
- 6 身份矩阵（真实登录 + 真实接口）：

| 身份 | 中心 | 组 | 页呈现 | 唯一页 | utility | warnings | 旧 `/menu-config` 码数 | `/business-objects` | GET `/users` |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| `d01_admin_a` | 7 | 29 | 60 | 57 | 1 | 0 | 70 | 200（7 对象） | 200 |
| `d01_admin_b` | 7 | 29 | 60 | 57 | 1 | 0 | 70 | 200（7） | 200 |
| `d01_buyer_proc` | 5 | 8 | 12 | 10 | 1 | 0 | 17 | 200（0，无数据授权） | **403** |
| `d01_legal_proc` | 4 | 7 | 7 | 7 | 1 | 0 | 12 | 200（0） | **403** |
| `d01_user_plain` | 2 | 2 | 2 | 2 | 1 | 0 | 5 | 200（0） | **403** |
| `d01_reviewer_b` | 4 | 5 | 5 | 5 | 1 | 0 | 10 | 200（0） | **403** |

- 非 admin 身份均**不含** `item.adminUsers` / `item.adminMenus` / `item.adminRoles`（admin-only 叶码）；
  `d01_user_plain` 不含 `item.businessObjects` / `item.objectWorkbench`。

### 6.2 路由 / 交互（真实浏览器 1440×900）

| 检查 | 实测 | 结果 |
|---|---|---|
| 一级轨 7 中心顺序 | 与注册顺序一致；DOM 7 个 `[data-rail-center]` | PASS |
| 当前中心高亮唯一 | `center.data` `aria-current=page` & `data-active=true`，全轨仅 1 个 | PASS |
| 二级栏当前中心/标题 | `data-center=center.data`，标题「数据中心」 | PASS |
| 当前叶高亮 | `item.businessObjects` `aria-current=page`；面包屑「数据中心/业务架构/业务对象」 | PASS |
| 分组折叠/展开 | 点击后 `aria-expanded: true→false`、叶消失（count 0）、URL 不变；再点恢复 | PASS |
| 刷新 | `reload` 后 URL `/business-objects`、当前叶/中心高亮保持、无横向溢出 | PASS |
| 返回 | 菜单切 `/data-domains`（高亮 item.dataDomains）→ 浏览器返回 `/business-objects`（高亮 item.businessObjects） | PASS |
| 技术视角深链 | `/business-objects?perspective=technical`：技术视角 `aria-pressed=true`；视角切换器唯一（1/0） | PASS |
| 其它数据页 | `/data-domains`、`/local-import?perspective=technical`、`/object-workbench`、`/ontology`、`/kpi-catalog`：均 secondaryCount=1 / pageCount=0，无横滚，叶高亮正确 | PASS |
| 列表视图 | 业务视角表头无「对象代码」；首行 top=308；无横滚 | PASS |

### 6.3 开关矩阵（正常 / 缺省 / 关闭反例）

| 开关 | 实测 | 结果 |
|---|---|---|
| `ENABLE_NAV_CENTERS=true`（常规栈） | 新导航 200；七中心壳渲染；7/29/57+1 | PASS |
| `ENABLE_NAV_CENTERS=false`（18003/5183） | `GET /menu-config/navigation` → **404** `{"code":"NAV_CENTERS_DISABLED","message":"新导航未启用"}`；前端回退旧壳（无 `center-rail`/`center-secondary`/`center-workspace`/`center-topbar`，`appShell` 存在，页面正常渲染业务对象，无横向溢出） | PASS |
| `ENABLE_ONTOLOGY_MODELING` 缺省关 | 常规栈 `POST /api/v1/ontology-modeling/runs` → **404**（整组路由不注册，fail-closed）；导航无 flag 叶 | PASS |
| `ENABLE_ONTOLOGY_MODELING=true` | 旧壳栈（18003）buyer_proc `POST /api/v1/ontology-modeling/runs` → **403** `PERMISSION_DENIED 需要 admin 角色` | PASS |
| `ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION` 缺省关 | nav 无 `item.aiApplications` / `item.agentOrchestration` / `item.agentTasks`；种子/导航按开关过滤（后端 pytest：`test_menu_config_api.py::test_navigation_admin_still_subject_to_visibility_and_flags` 覆盖开/关两态） | PASS |
| 后端 pytest 开关守卫 | `test_menu_config_api.py`（含 `ENABLE_NAV_CENTERS` 开/关、`ENABLE_AI_APPLICATIONS` 开/关的导航过滤）、`test_menu_baseline_snapshot.py`、`test_nav_migration.py`、`test_seed_menu_config.py`、`test_governance_write_route_auth.py`（写路由 `requireAdmin` 声明、含 `POST /ontology-modeling/runs`）、种子/删除守卫单测 | **316 passed / exit 0**（`evidence/backend-nav-pytest.log`） |

### 6.4 权限反例与普通用户建模入口

- `d01_buyer_proc`（非 admin，有 `item.businessObjects`/`item.objectWorkbench`）：
  - `/business-objects`：显示「业务视角只读说明」；**无**「新建」下拉 / 建模按钮；rail 5 中心；无横滚；0 卡片（未授权数据）；
  - `/object-workbench`：**可见**「新建对象并建模」按钮（既有已知项，页面注释已登记）；
  - 服务端写面全部 **403**：`POST /api/v1/business-objects`、`POST /api/v1/ontology/classes`、
    `POST /api/v1/ontology/properties`、`PUT /api/v1/object-workbench/A01PUB/fields/1`、
    `POST /api/v1/object-workbench/A01PUB/kpis`、`GET /api/v1/users`、`GET /api/v1/roles`、
    `GET /api/v1/menu-config/admin`；
  - `GET /api/v1/object-workbench/modeling-check` → 200（契约明确为登录可读，非写面）；
  - `/admin/users` 未授权路由：`activeRailCount=0`、`activeLeafCount=0`（无高亮），API 403；
  - 结论：**不构成越权**；入口可见性记 **UI-V10 后续**（不属 A01 最小修复范围）。
- `d01_user_plain`（最小权限）：
  - nav 仅 2 中心（`center.qa`/`center.system`）/ 2 组 / 2 页；`/business-objects` 未授权：无高亮、0 卡片、空态；
  - 管理面 API 403。

### 6.5 横向溢出 / 重复弹窗 / 重复透视入口

- 所有被测页（admin + buyer + user_plain + legacy）`documentElement.scrollWidth == innerWidth`，无横向溢出。
- 常态 `toasts.count=0`；重复弹窗单发证据见 UI-V15.md §5.7 #47 + 单测
  `globalErrorToast.test.ts` / `clientGlobalErrorToast.test.ts`（全量 vitest 全绿）。
- 所有数据页 `nav05-perspective-switcher`（页头）计数 0，二级切换器计数 ≤1；无重复透视入口。

---

## 7. 未解决视觉差异 / 待决事项（逐条登记）

| 编号 | 差异 | 本包实测 | 处置 / 归属 |
|---|---|---|---|
| DEV-10 | 页标题「业务对象」vs 原型「业务对象管理」 | 「业务对象」 | **WAIT_USER**（控制器/用户裁定；原型为风格延展；不自行修改） |
| DEV-02 | 通栏底边 1px 灰缝 | main：`1px solid rgb(226,232,240)` | **外部依赖**：修复已存在于 `#381 cd3eb943`（PR #393 未合）；期望 `1px solid rgba(0,0,0,0)`；合并后自动闭合 |
| DEV-15（余项） | 二级中心标题 / 卡片名标题色 | main：`rgb(15,23,42)` | 同上（#381 已修 → `rgb(22,27,34)`）；页标题已 #161B22 |
| DEV-17 | 英文态叶标签/数据域名中文 | 保持中文 | **用户已决定不保留本地化**（非缺口）；若将来要改需先改菜单种子（`label_key` 为中文面量） |
| OBS-01 | 非 admin 在 `/object-workbench` 可见建模按钮 | 可见；服务端写面全 403 | **UI-V10 后续**（页面既有注释已登记；无越权） |
| OBS-02 | 旧壳回退态下业务对象列表出现「对象代码」列 | 旧壳仅做结构回退冒烟（非样板验收） | 记录为后续观察项（样板只在七中心壳验收；旧壳不改） |

- **无其它未解决视觉差异**；**未发现新引入偏差**。
- **提交前后**：本包无产品代码/样式/路由改动，提交前后均为 `d3d6731a`（视觉零差异）；「改前/改后」历史实拍以只读的 `UI-V15-A-before.md` 与 PR #393 的 `UI-V15.md` 为准（本包未重拍/未覆盖）。
- 说明：`#381` 的两项（DEV-02/15）在 `origin/feat/v10-w0-batch-b03`（PR #393）有改后实拍
  `UI-V15.md`（59 PASS / 1 WAIT_USER / 1 用户决定保留中文）；本包按控制器要求**未重复实现、未重拍**。

---

## 8. i18n 诉求清单

**无**（本包未修改 `frontend/src/i18n/*.ts`；用户已决定 DEV-17 保留中文，DEV-10 待裁定；
若裁定改为「业务对象管理」复用既有 key `businessObject.title`）。

---

## 9. 下游交接

- **C02（UI-V06 样板端到端技术集成）**：可复用本包导航/权限/开关实测与 `tools/a01_verify_nav_visual.mjs`；
  注意 `#381`（DEV-02/15）待 PR #393 合入 main 后再做最终样板视觉结论。
- **D02（UI-G1 签认）**：仍为 `WAIT_USER`（DEV-10 待用户裁定；#393/#381 合并后按
  `docs/nav/evidence/UI-V15.md` + 本包回归证据签认；本包不代表业务签认）。
- **控制器**：合并顺序建议先 #393（W0/#381/#382）再本包；无需新增 i18n key；
  UI-V10 后续可处理 `/object-workbench` 建模入口可见性（服务端已 fail-closed 403）。
