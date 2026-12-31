# Q4-C03 · 应用目录、首页与帮助分区 · baseline（基线、既有事实与差异清单）

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C03_应用目录、首页与帮助分区.md`
> 历史号：**UI-V11 / UI-V13 / UI-V12**（开发补差）｜来源：UI-V11/13/12
> 分支 `feat/q4-c03-app-catalog-home-help` ｜基点 `430080a7`（= main，W1 三包已合入）
> 日期 2026-12-31 ｜ **本包不代签、不发布、不合并、不推 main、不开 PR**

---

## 0. 一句话基线

**按差异开发**：以 V31 样板（`/business-objects`）与 C02 的共用样式批次机制为准，
本包只补**应用目录（`/applications`）**、**首页（`/home`）**、**帮助与风险提示（UI-V12）**
三块与样板的差异；已有实现（NAV-06/NAV-R05/UI-02/批6 首页）一律复用，不重做。

---

## 1. 上游输入（直接引用，不重复核销）

| 来源 | 结论 | 本包处置 |
|---|---|---|
| Q4-D02（`Harness/changes/2026-12-31-q4-d02-signoff-baseline/`） | G1 签认属实；`item.procurementBindings` 等**存量口径**差异（03 表基线 7/61 vs 5433 存量 20/51）；`verify_nav_baseline.py` 在 HEAD exit 1（DEF-Q4D02-01） | 只引用，不改该工具；本包不按基线隐藏数推导差异 |
| Q4-C02（`Harness/changes/2026-12-31-q4-c02-style-form-workbench/`、代码 `frontend/src/theme/navSampleScope.ts`） | 样板作用域已批次化：`NAV_SAMPLE_SCOPE_BATCHES`（批次→前缀）+ `NAV_SAMPLE_SCOPE_ENABLED_BATCHES`（启用清单）；当前启用 `v31-business-objects` + `v32-object-workbench`；回退 = 从启用清单移除批次 id | **复用并登记 `v33-applications-home`**（前缀 `/applications`、`/home`）；回退 = 移除该批次 id |
| Q4-C07（`Harness/changes/2026-12-31-q4-c07-dual-view-po/`） | UI-V11 场景③取证：仅设计身份目录有设计入口、无采购卡（设计/运行互不推导）；采购五场景与撤权实测 | 引用，不重做 |
| UI-02 证据（`docs/nav/evidence/UI-02.md`） | `HelpDrawer` 公共组件 + 业务页说明迁移（含应用目录） | 复用组件；本包只补 UI-V11 要求的「操作步骤」与工程文案清理 |
| UI-02 档案 | 应用目录的 HelpDrawer（触发/抽屉 testid 沿用 `ui02-app-directory-help-*`） | 保留 testid 不变 |
| 03 表 V69/V70 | `/applications`、`/procurement` 已在矩阵占位（V69/V70），未另加行 | 本包不改矩阵 |

> ⚠️ **D-08「企业知识文档弹窗缺阻塞项前置 / 字段级提示」不是本包**（主责 C05/U2），只登记引用。

---

## 2. 现有实现复用（不重做）

| 文件 | 既有能力 | 本包动作 |
|---|---|---|
| `frontend/src/components/applications/ApplicationDirectoryPage.tsx` | 目录是授权入口聚合（`/me/ai-applications` + 有效菜单叶）；采购卡由有效采购叶推导（无授权无卡、隐藏三项不注入）；设计/使用互不推导；导航/legacy 双来源；失败不冒充空结果 | 对齐样板（网格/页头/卡片）、移除工程文案、区分未授权/空目录、帮助改操作步骤 |
| `frontend/src/components/applications/applicationDirectoryModel.ts` | 模型纯函数（flag fail-closed、叶过滤、采购入口顺序） | **不改**（保持模型与测试口径） |
| `frontend/src/components/applications/ProcurementWorkspace.tsx` | 采购工作区局部导航、返回目录、越权 out-of-scope 提示、收藏 | **不改**（归 C04 应用中心轮次） |
| `frontend/src/pages/HomeDashboardPage.tsx` + `components/home/*` | 7 块内容（问候/指标/待办/近期提问/我的 AI 应用/常用智能体/本体资产）、收藏共享 store、独立降级 | 常用功能默认 8 项可展开、首页问答入口、标题消费样板变量 |
| `frontend/src/components/common/HelpDrawer.tsx` | 默认关闭 / Esc 关闭 / 焦点返回 / 不重置状态 | 复用组件，不改接口 |
| `frontend/src/theme/navSampleScope.ts` | 批次登记表 + 启用清单（C02） | 登记并启用 `v33-applications-home` |

---

## 3. 差异清单（改什么 / 判据 / 谁受益 / 风险）

> M = 已在本包最小修改；V = 只核验不改代码（已有实现达标）；R = 登记不属本包。

### 3.1 应用目录（`/applications`，UI-V11）

| # | 差异（改什么） | 判据（断言 / 截图） | 谁受益 | 风险 |
|---|---|---|---|---|
| **C03-D-01** M | 卡片是 `Space` 垂直堆叠 ⇒ 单卡拉满整行；改为**自适应网格** `repeat(auto-fill, minmax(280px, 1fr))`，采购/已发布/设计/Agent/研究各分区卡片都入网格 | CSS 断言 + `application-directory-*-grid` testid 断言；实拍 1440 宽 3 列、单卡 346.7px / 网格 1068px（不拉满）；390 宽单列 342px 无横向溢出 | 五档视口下浏览目录的用户（V69） | 低：纯布局，不改模型/权限 |
| **C03-D-02** M | 自定义 antd `Title level=3` 页头 ⇒ 换共享 `PageHeader`（title + actions 右侧帮助 + toolbar 副标题） | `page-header` 呈现；实拍页标题 20px（作用域内） | 对齐 UI-01/V31 样板 | 低：原有 testid 与文案保持 |
| **C03-D-03** M | 已发布卡/入口卡用 antd `Card`，与采购卡 `CardSurface` 外观不一致 ⇒ **统一共享 CardSurface**（白底/轻边框/10px 圆角），名称/正文/辅助走 `--card-*-font-size`、`--card-name-color` 样板变量 | `data-card-surface="true"`（采购卡已有断言）；新测试断言已发布/入口卡也在 grid 内且统一卡片结构 | 对齐 UI-03 卡片规范 | 低：antd Card → CardSurface 仅外观 |
| **C03-D-04** M | **工程文案**：入口描述含「沿用原 … 页面」与开关名 `ENABLE_AGENT_ORCHESTRATION`；已发布卡展示内部「应用标识：{appKey}」⇒ 入口卡只保留入口名 + 进入按钮；已发布卡不再渲染 appKey（`应用标识` 文案） | 新测试：页面无 `/沿用原/`、`/ENABLE_AGENT_ORCHESTRATION/`、`/开关控制/`；已发布卡不含 `应用标识` 与 `procurement-readonly` 文本 | 业务用户（不暴露内部配置名） | 低：i18n 键未改（仍保留给其他调用或未来控制器清理） |
| **C03-D-05** M | 帮助正文原为工程说明（「来自服务端运行目录」「有效菜单授权叶推导」）⇒ 改为 **3 条用户操作步骤**（已发布应用 → 进入应用；采购协同 → 进入采购协同；设计/Agent/研究 → 进入），**复用既有 i18n 键**（未改 i18n） | 更新后的 UI-02 测试断言 3 个 `listitem` 与不含旧工程短语；实拍帮助抽屉 | 需要上手说明的用户 | 低：帮助为纯展示；`HelpDrawer` 行为（Esc/焦点返回）未变 |
| **C03-D-06** M | 空态混用：无授权叶与目录空都显示「暂无可用应用」⇒ 区分**未授权**（`leaves` 无任何有效叶 ⇒ `appLayout.menuEmpty`「暂无授权菜单」，testid `application-directory-unauthorized`）与**空目录**（有授权叶但都不属于目录条目 ⇒ `applicationDirectory.empty`「暂无可用应用」，testid `application-directory-empty`）；加载失败保持独立错误 Alert + 重试 | 新增/更新测试：leaves=[] ⇒ unauthorized；leaves=[item.chat] ⇒ empty；错误态断言不出现空态；实拍无 console error | 用户/排障（分清无权 vs 空 vs 失败） | 低：两处既有测试按新口径更新（见 verification §3） |
| **C03-D-07** M | 样板作用域未登记 `/applications`、`/home` ⇒ 在 `NAV_SAMPLE_SCOPE_BATCHES` 登记 `v33-applications-home: ["/applications", "/home"]` 并加入启用清单 | `navSampleScope.test.tsx` 新用例：批次登记 + 启用 + 命中/不误命中（`/applications-other`、`/home-other`、`/procurement` 不命中） | 该两路由套用共用模板 | 低：可单点回退（移除启用清单批次 id） |
| **C03-D-08** V | 目录与管理分开：`/applications`（授权入口聚合）与 `/admin/ai-applications`（设计管理）是两条独立路由；设计/运行授权互不推导（C07 场景③已取证） | 既有测试 `applicationDirectory.test.tsx`「设计权与使用权互不推导」全过；C07 证据引用 | UI-V11 验收 | — |
| **C03-D-09** V | 采购协同仅一张授权卡；只有催货权限时进入落点 `/procurement/chase`（`resolveProcurementEntryPath` 取首个有效叶） | 既有测试「开启未授权：只有催货叶的用户可直达催货…」全过；C07 场景①已实测 | UI-V11 验收 | — |

### 3.2 首页（`/home`，UI-V13）

| # | 差异（改什么） | 判据（断言 / 截图） | 谁受益 | 风险 |
|---|---|---|---|---|
| **C03-D-10** M | 「常用功能」无条数上限（全量铺开），未满足「常用默认 6～8 项并可展开」⇒ 默认展示 **8 项**（上限），超出时显示展开/收起（复用既有键 `chartExport.showAll`「显示全部 {total} 项」/ `chartExport.showTopN`「只看前 {limit} 项」），带 `aria-expanded` | 新单测（12 项收藏 ⇒ 默认 8、展开 12、收起回 8）；实拍：真库 PUT 12 收藏后 8→12→8，按钮文案切换 | 收藏多的用户（首屏更紧凑） | 低：仅展示折叠；收藏保存/取消逻辑未改 |
| **C03-D-11** M | 首页缺显式**可用问答入口** ⇒ 问候条右侧加主按钮「智能问答」（`nav.centerShort.qa`）→ `/chat`（`data-testid="home-qa-entry"`） | 新单测：点击后进入 `/chat`；实拍按钮可见；问答深链与 `我的 AI 应用` 深链保持 | 登录后第一眼的问答入口（UI-V13） | 低：不新增权限；路由 `/chat` 已有 |
| **C03-D-12** M | 首页标题未消费样板作用域 ⇒ `.greetingName` 使用 `--page-title-font-size`（默认 24px）与 `--page-title-color`；新增 `font-weight: 600` | 代码断言/样式审查；实拍浅色标题；作用域批次覆盖 `/home` | 与 V31 样板标题层级一致 | 低：全局回退值保持 24px/原色 |
| **C03-D-13** V | 收藏与最近使用分开：「常用功能」（收藏）与「近期提问」（最近使用）是两张独立卡，数据来源独立（收藏 store vs overview.recentQuestions） | 实拍首页两卡并存；既有测试「渲染 7 块内容」全过 | UI-V13 验收 | — |
| **C03-D-14** V | 「无待办压缩空白」：待办不可用/为空时卡片仅一行空态文案（无固定最小高度）；配合 D-10 的 8 项上限，首屏行高不再被超长收藏列表撑开 | 实拍：流程待办「暂无待办」紧凑显示；`.approvalList` 仅在有明细时渲染 | 首页首屏利用率 | — |
| **C03-D-15** V | **首页应用与目录同源**：两者都走共享 `useAiAppDirectory` store + `GET /api/v1/me/ai-applications`（按身份隔离、404=能力关闭、错误显式重试）。台账截图「首页空而目录可用」= **口径不同**而非矛盾：首页「我的 AI 应用」只展示**已发布 AI 应用**；应用目录还聚合采购协同/设计/Agent/研究等**菜单授权入口**（实名管理端，本测试库无已发布应用 ⇒ 首页空，目录仍有采购卡） | 实拍同一 admin 身份：首页「我的 AI 应用」空态与目录「无已发布应用分区、有采购等入口」并存；代码同一 store（`useAiAppDirectory.ts` / `aiAppDirectoryStore.ts`） | 排障/验收口径 | — |
| **C03-D-16** V | 管理员统计按权限显示：后端 `home_dashboard_service` 按可见数据源（`isDatasourceVisible`）与密级（`clearanceLevels`）过滤文档数、质量问题、本体资产与数据源数；前端仅展示服务端下发值（待办不可用时显示「—」而非 0） | 代码审查 `backend/app/services/home_dashboard_service.py`；实拍 admin 指标行；**受限账号实拍待验**（本包专用库仅 admin 账号） | UI-V13 验收 | — |

### 3.3 帮助与提示（UI-V12）

| # | 差异（改什么） | 判据（断言 / 截图） | 谁受益 | 风险 |
|---|---|---|---|---|
| **C03-D-17** M | 应用目录帮助正文由工程说明改为操作步骤（同 D-05）；入口工程文案清理（同 D-04） | 同 D-04/D-05 | UI-V12 验收 | 低 |
| **C03-D-18** V | `HelpDrawer` 行为复核：默认关闭、点击打开、Esc 关闭、关闭后焦点回触发按钮、不重复挂载、不重置页面状态 | 既有 5 用例 + 实拍：`focusAfterEsc = ui02-app-directory-help-trigger`（`evidence/probe-c03.json`） | UI-V12 验收 | — |
| **C03-D-19** V | 就地提示保留：目录失败显式 Alert + 重试（菜单/已发布应用/编排/叶加载）；首页收藏保存失败 `message.error`、overview 失败整页重试、待办降级「需使用正式账号查看」；采购工作区越权 out-of-scope 警告与无权 Result。本包未弱化任何授权/失败提示；这些页面无删除/共享写入入口，故无对应风险提示需要新增 | 既有测试 + 实拍；代码审查 | UI-V12 验收 | — |
| **C03-D-20** V | 分类登记（不改产品）：工程文案剩余项（`错误详情：…` 原始错误串、目录副标题、采购叶描述）属「业务说明/排障信息」，不暴露开关名/内部配置键；用户可见的开关名与「沿用原页面」已在本包清除 | 见 `verification.md` §4 分类表 | 审计可追溯 | — |

### 3.4 不属本包（只登记引用）

| 项 | 主责 | 说明 |
|---|---|---|
| **D-08** 企业知识文档弹窗缺阻塞项前置/字段级提示 | **C05 / U2** | 任务书明确不属本包 |
| `/procurement/*` 各子页（V04–V10）模板与截图 | **C04 / U1** | 应用中心轮次；本包不改 `ProcurementWorkspace.tsx` |
| `/admin/ai-applications`（V03/V76） | **C04 / U1** | 设计中心页面；本包只核目录中的入口与权限互不推导 |
| NAV-06 / NAV-R05 / UI-02 仅补证据 | **C07 / D04** | 引用其已交付证据，不重做 |
| 存量隐藏数口径差 3 码 | **D09** | 本包不统一 |

---

## 4. 环境与纪律

- **worktree**：`.worktrees/q4-c03`（分支 `feat/q4-c03-app-catalog-home-help`，基点 `430080a7`）
- **专用测试库**：`localhost:5434/qa_metadata_test_q4c03`（alembic `0235`，本包独占）
  - 为真实页取证，在**专用库**内执行了幂等 seed：`seed_rbac`（admin 1 用户）、`seed_menu_config`（106 行）、`seed_ai_applications_menu`（1 行），并把 admin 的 `must_change_password` 置 false（仅供本地实拍登录）。
  - 通过真实 API `PUT /api/v1/home/favorites` 写入 12 个收藏码（专用库测试夹具）。
- **本包起过的隔离服务**：后端 `127.0.0.1:8025`（→ 5434 专用库，`ENABLE_NAV_CENTERS=true ENABLE_AI_APPLICATIONS=true`）、前端 Vite `localhost:5185`（代理到 8025）；**取证后均已停止**，临时配置文件已删除。
- **共享栈**：`5433 / 8000 / 5173` **零访问、零写入**（仅确认存活，未登录、未调用）。
- **硬规则**：不改 `frontend/src/i18n/*.ts`；不改共用 SSOT（`UI-V15.md` 等）与 CI 文件；不写 5433；证据可复核；不代签/不合并/不推 main/不开 PR。
