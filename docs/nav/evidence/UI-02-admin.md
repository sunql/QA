# UI-02 · B 线管理页长篇说明收起与帮助入口（证据与结论）

> 状态：**DONE**（代码、定向测试、全量单测+覆盖率、tsc、build 全部通过；真实截图由 D 线按 §6 采集）
> 日期：2026-12-29 ｜ 分支：`nav/ui-02-admin` ｜ worktree：`.worktrees/ui-02-admin`
> 基线：`4867b6eb`（= 当前 `origin/main`，含 UI-01 PageHeader/tokens、UI-02 `HelpDrawer`（#361）、UI-05 盘点（#359））
> 未 rebase / 未 merge / 未 checkout main / **未 push、未开 PR、未合并、未动生产**
> 台账：`docs/nav/evidence/UI-02-admin-survey.md`（B 线 21 页 46 条分类；4 条 S 拆分、1 条 M 迁移）
> 任务书：`docs/1227/QA_Harness_NAV_UI-01-UI-06_V1.2/UI-02_长篇说明收起与帮助入口.md`

---

## 1. 提交清单

| 提交 | 说明 |
|---|---|
| `b730d333` | `test(ui-02)`：B 线管理页长篇说明收起与帮助入口用例（新增 `src/tests/ui02AdminPages.test.tsx` 11 用例；更新 `AdminMenusPage.test.tsx` 原「顶部展示页面用途说明」为「按需帮助入口默认收起」） |
| `4368f89a` | `feat(ui-02)`：管理页说明收进使用帮助并拆分混合说明（AdminMenusPage / AdminOrganizationsPage / WorkflowDefinitionsPage / OpsFeedbackPanel + zh-CN/en-US `// --- UI-02-B ---` 文案块） |
| 本文件 | `docs(ui-02)`：B 线管理页 evidence（随本分支提交） |

> 本包无 PR（按指令不 push、不开 PR）；证据含在分支内。

---

## 2. 改动总览与前端纪律

- 改动文件（相对 `frontend/`）：
  - `src/pages/AdminMenusPage.tsx`
  - `src/pages/AdminOrganizationsPage.tsx`
  - `src/pages/WorkflowDefinitionsPage.tsx`
  - `src/components/ops/OpsFeedbackPanel.tsx`
  - `src/i18n/zh-CN.ts`、`src/i18n/en-US.ts`（仅在文件末尾追加 `// --- UI-02-B ---` 块，不改既有 UI-02 块与其他既有键）
  - `src/tests/ui02AdminPages.test.tsx`（新）、`src/tests/AdminMenusPage.test.tsx`（改 1 用例）
- **未改**：`PageHeader.tsx`、`App.tsx`、共享外壳/theme、`MenuGrantModal.tsx`（见 §5）、`AdminAuditPage` / `DatasourcePage` / `AdminRolesPage`（#364 在途，不碰）、后端与 alembic。
- **不变量核对**：
  - 未删除任何错误/权限/危险/后果类 Alert（唯一移除的 `<Alert>` 是 `AdminOrganizationsPage` 的纯操作提示 `dragHint`，已按 M 类迁入帮助；风险/后果内容在 `AdminMenusPage` 以默认可见 Alert 保留）。
  - 无长篇说明的页面不新增帮助按钮（`OpsDashboardPage` 及其他仅 K/N/无 的页面未加按钮）。
  - `HelpDrawer` 行为沿用既有实现（默认关闭、Esc 关闭、焦点返回、纯展示不重置状态/不重复请求）。
  - 未新增 `api/*.ts` 导出函数；未新增硬编码分页列表；不改权限/校验/数据范围。

### 2.1 新增 i18n 键（zh-CN / en-US 同步，15 键）

追加于两语言文件末尾、既有 `ui02` 块之后的 `// --- UI-02-B ---` 块（顶层对象 `ui02B`）：

| 键 | zh-CN 摘要 | en-US 摘要 |
|---|---|---|
| `ui02B.adminMenus.keepNotice` | 菜单改动只影响导航与授权入口…禁止删除，避免级联误删。 | Menu changes only affect navigation and grant entry points… |
| `ui02B.adminMenus.intro` | 维护导航菜单结构（中心 → 分组 → 页面）： | Maintain the navigation menu structure… |
| `ui02B.adminMenus.step1` | ① 选择中心预览； | ① Select a center to preview; |
| `ui02B.adminMenus.step2` | ② 新建或编辑节点； | ② Create or edit a node; |
| `ui02B.adminMenus.step3` | ③ 拖动调整归属（拖动前会确认目标层级与影响）。 | ③ Drag to change its parent… |
| `ui02B.adminMenus.legacyNote` | 旧根为迁移存档，可查看和编辑字段，不计入产品中心轨。 | Legacy roots are archived migrations… |
| `ui02B.workflowDefinitions.intro` | 定义（模板）决定实例的步骤与审批层级。 | A definition (template) determines the steps and approval levels… |
| `ui02B.workflowDefinitions.keepNotice` | 只有「已发布」的定义会出现在提交候选集里。 | Only PUBLISHED definitions appear in the submission candidates. |
| `ui02B.opsFeedback.purpose` | 本面板展示反馈闭环案件与正式评分分母（唯一题数）。 | This panel shows feedback-loop cases and the official scoring denominator… |
| `ui02B.opsFeedback.step1` | 点击「追溯」可查看反馈 → 质量问题 → 原题标识与受权回链。 | Click Trace to view feedback → quality issue → original question identifiers… |
| `ui02B.opsFeedback.step2` | 可在站内跳转到质量台账（只带契约参数）。 | You can jump in-site to the quality ledger (contract parameters only). |
| `ui02B.opsFeedback.keepNotice` | 导入 / 审批等写动作仅管理员可见。 | Write actions such as ingest/approval are admin-only. |
| `ui02B.menuGrant.helpTitle` | 菜单授权使用帮助 | Menu grant help |
| `ui02B.menuGrant.helpIntro` | 勾选分组=全选其下页面；仅保存页面级授权码。 | Checking a group selects all pages beneath it; only page-level grant codes are saved. |
| `ui02B.menuGrant.keepNotice` | 隐藏项不会被静默授权或撤权。 | Hidden items are never silently granted or revoked. |

> 既有键 `nav04.menus.guideTitle/guideDesc`、`rbac.organization.dragHint`、`workflowDefinition.hint`、`opsFeedback.pageIntro`、`nav04.grant.treeHint` 均未修改、未删除（保留兼容既有引用/测试）。

---

## 3. 逐页改动（保留 / 迁移 / 拆分）

| 台账 # | 页面 / 组件 | 类别 | 处置 | 实现 |
|---:|---|---|---|---|
| 1 | `AdminMenusPage` `/admin/menus` | S 拆分 | **拆分** | `PageHeader.help` 槽由常驻教程 Alert 换成 `HelpDrawer`（testid `ui02-admin-menus-help-trigger` / `ui02-admin-menus-help-content`）；帮助正文依次为 `nav04.menus.guideTitle`（本页用途与操作步骤）、`ui02B.adminMenus.intro`、`step1/2/3`（①②③顺序保留）、`legacyNote`。风险/后果句拆为 `ui02B.adminMenus.keepNotice`，以默认可见 Alert（testid `admin-menus-keep-notice`）保留在 `PageHeader` 下方、Tabs 上方。删除守卫（`deleteHint`/`deleteBlocked*`）、列头提示（#2 N）、表单必填/格式（#4 K）、中心上限提示 `maxCentersReached`（#5 K）全部原位保留。 |
| 7 | `AdminOrganizationsPage` `/admin/organizations` | M 迁移 | **迁移** | 移除树形视图 Tab 内 `dragHint` 常驻 Alert（Alert import 一并清理），在顶部操作按钮组加入 `HelpDrawer`（testid `ui02-admin-organizations-help-trigger` / `...-content`），帮助正文复用原 key `rbac.organization.dragHint`（原文不变）。`selectParent`/`cycleError`/`code` 必填等 K 类提示原位保留。 |
| 30 | `WorkflowDefinitionsPage` `/workflow/definitions` | S 拆分 | **拆分** | 移除标题下 `workflowDefinition.hint` 常驻 `<p>`；标题行右侧加入 `HelpDrawer`（testid `ui02-workflow-definitions-help-trigger` / `...-content`），帮助正文为 `ui02B.workflowDefinitions.intro`（用途/概念句）。业务规则句 `ui02B.workflowDefinitions.keepNotice` 以默认可见 `<p data-testid="workflow-definitions-keep-notice">` 保留在操作区上方；加载失败 Alert（#32 K）、编辑器 `matrixScopeHint`/`matrixCodeRequired`/`disabledHint`（#31 K）原位保留。 |
| 39 | `OpsFeedbackPanel`（反馈闭环面板） | S 拆分 | **拆分** | 移除卡片内 `opsFeedback.pageIntro` 常驻 Text；在 Card `extra` 操作组加入 `HelpDrawer`（testid `ui02-ops-feedback-help-trigger` / `...-content`），帮助正文依次为 `purpose`、`step1`、`step2`（原文顺序）。权限句 `ui02B.opsFeedback.keepNotice`（导入/审批等写动作仅管理员可见）以默认可见 Text（testid `ops-feedback-keep-notice`）保留在面板顶部、操作附近；`denominatorHint`、脱敏说明、加载失败/追溯错误 Alert 全部原位保留。 |
| — | `OpsDashboardPage` `/ops-dashboard` | 无 M（仅 #38 K） | **无须变更** | 台账 #38 的 `opsDashboard.notes.*` 数据口径注记与加载/403 Alert 属 K 类，原位保留；无长篇教程，不新增空帮助按钮。 |
| 43/44 | `MenuGrantModal` | S 拆分 | **仅 i18n（组件待 #364）** | 本轮不改 `MenuGrantModal.tsx`（#364 `nav/ui-05-impl` 在途改动该文件，避免冲突）。已在 `ui02B.menuGrant` 新增 `helpTitle` / `helpIntro`（操作方式句）/ `keepNotice`（「隐藏项不会被静默授权或撤权。」）；既有 `nav04.grant.treeHint`、`hiddenNotice`、`hiddenPreservedHint`、`selectionSummary` 未改。组件内挂 `HelpDrawer` 与拆分展示见 §5。 |
| 其余 | AdminUsers/Tools/Models/Embeddings/SystemConfig/Dictionaries/Neo4j/Milvus/Status/Usage/WorkflowInstances/Approvals/ChangePassword/Profile 等 | K/N/无 | **无须变更** | 按台账 §6 不新增空帮助按钮，全部 K/N 文案原位保留；未触碰。 |
| — | AdminAuditPage / DatasourcePage / AdminRolesPage | #364 处理 | **未触碰** | 按派单边界不改（#364 在途）。 |

### 3.1 行为说明

- 帮助入口默认关闭，无长篇常驻占位；帮助正文使用原 key/拆分键原文，顺序（①②③ / purpose→step1→step2）不变。
- 帮助 Drawer 只读展示，不持有页面状态、不发请求：打开/关闭不重置中心筛选（AdminMenus）、Tab（AdminOrganizations）、筛选/列表（WorkflowDefinitions）、反馈列表（OpsFeedbackPanel），不触发重复 API 请求。
- Esc 关闭且焦点返回触发按钮（沿用 `HelpDrawer` 内建 + 文档级兜底 + `afterOpenChange` 焦点恢复）。
- 风险/权限/错误提示默认可见：菜单改动后果与删除限制、组织表单规则、工作流「仅已发布进候选集」与 403 加载错误、反馈面板管理员写动作权限与分母口径/加载失败错误。

---

## 4. 验证命令、退出码、用例数与覆盖率

执行目录：`.worktrees/ui-02-admin/frontend`（本地；未连 5433/生产；未 push）。

| # | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `npx eslint ...`（仓库无 `eslint.config.*`，脚本不可用） | 2 | 环境缺 ESLint v9 配置，未执行；未改配置（既有情况） |
| 2 | `npm test -- AdminMenusPage menuTree organizationTree WorkflowDefinitionsPage OpsDashboard ui02AdminPages` | **0** | **7 files / 82 tests passed**（含新增 `ui02AdminPages.test.tsx` 11 用例：AdminMenusPage 3、AdminOrganizationsPage 2、WorkflowDefinitionsPage 2、OpsFeedbackPanel 2、i18n 键集/拆分键 2） |
| 3 | `npx vitest run src/tests/ui02AdminPages.test.tsx src/tests/AdminMenusPage.test.tsx src/tests/menuTree.test.ts src/tests/WorkflowDefinitionsPage.test.tsx src/tests/OpsDashboard.test.tsx src/pages/__tests__/v15_ops_01.test.tsx` | **0** | **6 files / 82 tests passed**（含既有 `v15_ops_01` 16 用例、`HelpDrawer` 相关链路无回归） |
| 4 | `npx vitest run --coverage`（全量，日志 `/tmp/ui02-admin-coverage.log`） | **0** | **391 files / 4088 tests passed**；`All files`：Stmts **90.44%** · Branch **83.4%** · **Funcs 83.78%**（≥ 80）· Lines **90.44%**；阈值 80/80/80/80 通过；摘要**无 `Errors` 行**；`HelpDrawer.tsx` 100/100/100/100；既有 flaky `ProcurementPendingDeliveryPage.test.tsx` 本包未改且全量通过 |
| 5 | `npm run build` | **0** | `tsc -b && vite build` 成功：**4640 modules** transformed，built in 3.97s（仅既有 chunk 体积提示） |

> 说明：全量日志中的 `stderr` 为既有 jsdom `getComputedStyle` 警告与 antd Drawer `act(...)` 警告，不影响退出码；无 FAIL/unhandled rejection。`npm test` 未出现「Errors」汇总。定向用例先写失败（RED，新增文件 10 failed），实现后全绿。

### 4.1 新增用例清单（`src/tests/ui02AdminPages.test.tsx`，11 条）

| 页面 | 用例 |
|---|---|
| AdminMenusPage | 默认无常驻教程+风险提示默认可见；帮助原文与①②③顺序；不重置中心筛选/不重复请求；Esc 焦点返回；删除限制禁用+原因默认保留 |
| AdminOrganizationsPage | `dragHint` 默认不常驻+帮助展示原文；Esc 焦点返回+页签不重置+不重复请求；表单规则提示默认保留 |
| WorkflowDefinitionsPage | 默认无常驻用途说明+「仅已发布进候选集」可见；帮助展示 intro；Esc 焦点返回+不重复请求；加载失败错误开关帮助后仍可见 |
| OpsFeedbackPanel | 默认无常驻面板说明+管理员权限与分母口径可见；帮助 purpose→step1→step2 保序；Esc 焦点返回+不重复请求；请求失败提示开关帮助后仍可见 |
| i18n | `ui02B` zh/en 键集完全同步；MenuGrantModal 拆分键内容断言 |

---

## 5. 未做项与遗留

1. **MenuGrantModal 组件待 #364 合并后接（明确未做项）**：
   - 本轮仅新增 `ui02B.menuGrant.{helpTitle,helpIntro,keepNotice}` 文案键；**未改 `MenuGrantModal.tsx`**，避免与 `nav/ui-05-impl`（#364 dirty 关闭确认/响应式宽度/token）冲突。
   - #364 合并后在该弹窗头部/授权树附近挂 `HelpDrawer`（`title` 用 `ui02B.menuGrant.helpTitle`，正文 `helpIntro`），并保留 `keepNotice` 与 `hiddenNotice`/`hiddenPreservedHint` 相邻默认可见；同时可移除/保留旧 `nav04.grant.treeHint` 组合句。需补弹窗级用例（默认无常驻树提示、打开帮助可读、隐藏项保证仍可见）。
2. **OpsFeedbackPanel 实际挂载位置更正（台账口径说明）**：代码中 `OpsFeedbackPanel` 挂载于 `pages/RetrievalEvalPage.tsx`（`/retrieval-evals`，矩阵 V24），而非 `OpsDashboardPage`（`/ops-dashboard`，矩阵 V61）。本包按组件职责在 `OpsFeedbackPanel` 落地；`OpsDashboardPage` 无 M 类说明未改。D 截图时请同时覆盖 V24 的反馈面板与 V61 的看板（V61 预期无变化）。
3. **PageHeader 迁移遗留（非本包范围）**：`AdminOrganizationsPage`、`WorkflowDefinitionsPage` 尚未迁移到 UI-01 `PageHeader`（仍为既有标题/Tab/按钮布局）；本包将 `HelpDrawer` 放在现有标题/操作区（与 C 线业务页手工放置一致），后续 UI-01/05 页面迁移时可直接移入 `PageHeader.help` 槽，`HelpDrawer` 接口不变。`AdminOrganizationsPage` 外层仍有既有 `padding: 24`（UI-01 §6 说明的 48 页遗留），本轮未扩大改动。
4. **截图与真实环境验证**：本工作树无真实后端/测试账号/浏览器会话，未自造 mock 截图；真实截图待 D（UI-06）采集（见 §6）；真实接口/账号截图验证标 **BLOCKED（待 D 环境）**，模拟/单测验证已完成。
5. **ESLint**：仓库当前无 `eslint.config.*`，`npm run lint` 无法运行（既有环境状态，本包未改配置）。
6. **既有限制**：全量覆盖率日志中的 `getComputedStyle`/Drawer `act` stderr 为既有测试环境噪声，非本包引入；`ProcurementPendingDeliveryPage.test.tsx` 本包未修改。
7. 未 push / 未开 PR / 未合并 / 未动生产 / 未连 5433 / 未改后端。

---

## 6. 矩阵编号与截图待 D 采集清单

参考 `docs/1227/QA_Harness_NAV_UI-01-UI-06_V1.2/参考/逐页对照索引.md`（工作树未携带参考目录，按 main 参考核对）：

| 矩阵编号 | 页面 / 路由 | 档位 | 本包改动 | 待 D 采集（改前基线 `4867b6eb` / 改后本分支） |
|---|---|---|---|---|
| **V66** | 菜单管理 `/admin/menus` | **F（五档：1440×900 / 1920×1080 / 1280×800 / 1024×768 / 390×844）** | PageHeader help 槽改 `HelpDrawer`；默认无教程 Alert；保留改动后果/删除限制 Alert | 改前/改后首屏五档、帮助展开（原文+①②③+旧根注记）、删除禁用原因可见、暗色/英语长文案（如 D 按约定扩展） |
| **V63** | 组织管理 `/admin/organizations` | D（1440×900 / 1920×1080） | `dragHint` Alert 移除 → 帮助入口；树/列表不变 | 改前/改后（树形默认无常驻提示、帮助展开可见 dragHint）、列表视图/页签切换不重置 |
| **V48** | 流程定义 `/workflow/definitions` | D | 标题 `hint` 拆分 → 帮助 + 保留「仅已发布进候选集」 | 改前/改后（默认保留规则提示、帮助展开 intro）、403 加载失败错误仍可见 |
| **V24** | 检索评估 `/retrieval-evals` 内 `OpsFeedbackPanel` | D | `pageIntro` 拆分 → 帮助 + 保留「写动作仅管理员可见」 | 改前/改后（面板默认保留权限/分母口径、帮助展开 purpose/steps、请求失败错误仍可见） |
| **V61** | 运行看板 `/ops-dashboard` | D | 无改动（仅 K 注记保留） | 改后确认与改前一致、数据质量注记仍可见（无需新增帮助按钮） |
| 授权弹窗 | `MenuGrantModal`（角色/用户/组织页共用） | 随所在页 | **待 #364 后接** | #364 合并后补：弹窗默认树提示、帮助入口与本轮新增键表现 |

- 证据包目录与文件名遵循总控约定（`report/index.html`、`review.md`、`coverage.json`、`shots/`，相对链接；建议 `V66_menus_<state>_<before|after>_<shortSHA>_<w>x<h>.png` 等）。
- 真实截图采集：**BLOCKED（待 D 线环境/授权角色）**；本包未伪造实机证据。

---

## 7. 结论

- B 线台账 4 条 S 拆分（AdminMenus / WorkflowDefinitions / OpsFeedbackPanel / MenuGrantModal 文案键）与 1 条 M 迁移（AdminOrganizations）已按范围落地；MenuGrantModal 组件改动按派单要求顺延至 #364 合并后。
- 混合说明已先拆分：教程/用途进入默认关闭的 `HelpDrawer`，风险/权限/错误/后果/必填类提示全部保留默认可见。
- 定向 82 用例、全量 391 文件 / 4088 用例、覆盖率 functions 83.78%（≥80）、`npm run build` 均通过且退出码 0。
