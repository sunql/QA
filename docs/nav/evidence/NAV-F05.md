# NAV-F05 · 标题边距与模板整改 ｜ Harness V1.3

> 状态：**A 线完成（公共层 API/共享翻译锁定 + 2 个样板页验证；证据就绪，待 D 复测/交 C 接续）** ｜ 责任：**A 线（公共层/样板）+ C 线（余下页面）** ｜ 日期：**2027-01-02**
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F05_标题边距与模板整改.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 上游审计：D 线 `F04_batch_audit.md`（`.worktrees/nav-f03/docs/nav/evidence/NAV-F03/F04_batch_audit.md`，Draft PR #409，只读引用，未改 D 分支）——A 证据内部一致性 0 矛盾、D 独立复测 88/88 一致、无 P1 退回；批次 1 43 路由 = 26 P1 确认转 F05 + 3 仅缺证据不排 + 6 阻塞不排 + 8 已达标复用；批次 2 17 = 5 P1 确认（附约束）+ 12 已达标；批次 3 21 = 0 P1。
> F03 改前基线：commit **`7484ac38e4fea98f4dcf1cc277e319e166cca2cd`**（`nav/nav-f03` / Draft PR #409；批次 1 覆盖 18 场景 / **36 行必须 F07 重跑**，另 V16 2 行不因 F05 触发）
> 基线：`origin/main` = **`96dbb8e6`**；worktree `.worktrees/nav-f05`，分支 `nav/nav-f05`，PR **#412 Draft**
> 纪律：条件开发；REUSE 与仅补证行不改；V07 `ProcurementChasePage.tsx` 由 F02 独占（F05 不改）；禁止全局覆盖 Ant 或更改菜单权限；不碰 `menu_config.visible`/授权；不合并 PR、不推 main、不强推；D5（分组首排 274px）与 DEV-17（英文保留中文）已批准例外不重开

---

## 1. 本轮范围与结果（A 线）

| 项 | 结果 |
|---|---|
| 公共层 API | **向后兼容锁定**：`PageHeader` props/接口、`pageHeader.module.css`、`layoutTokens.ts`、`navSampleScope.ts` **零改动**（现有 V31/V34 等用法不回归）；复用既有 `title/actions/help/toolbar` 插槽（详见 §2） |
| 共享翻译（i18n） | 新增 **3 个缺失标题 key**（zh-CN + en-US 同步）：`feature.title`、`entityMapping.title`、`dataQuality.reports.compare.title`；其余 28 个页面所需标题 key 均复用既有键（§2.4） |
| 样板页 1（无标题页） | `/agent-orchestrations`（V13，`AgentOrchestrationPage.tsx` + `OrchestrationProfileHeader.tsx`）：Card 内 h4 → `PageHeader` 唯一 h1 `20px/600`；actions=新建配置/刷新；help=副标题；边距 24 单层 |
| 样板页 2（双留白页） | `/data-domains`（V30，`DataDomainPage.tsx`）：去页根 `padding:24`（48→24 单层）；`PageHeader` 唯一 h1 `20px/600`（业务视角「业务域管理」/ 技术视角「数据域」）；actions=视角切换器；toolbar=业务视角提示 Alert；筛选/表格/弹窗/危险操作提示保留 |
| 改前→改后读数 | 见 §3（1440/1920/1024/390、暗色、英文、返回状态、回归抽查） |
| 测试/构建 | `vitest` 定向 35 passed（3 文件）+ **全量 411 文件 / 4292 tests passed（exit 0）**；`tsc -b` 0；`npm run build` 0；`git diff --check` 0（§4） |
| 与 F03 基线关系 | 样板 V13/V30 在 F03 批次 1 的 18 场景 / 36 行内；F03 改前基线已归档于 commit `7484ac38`（PR #409）；F05 改后由 F07 重跑（映射见 D 审计 `F03_batch1_F07_retest_map.csv`） |
| 未改边界 | 未改 `PageHeader`/CSS/token/scope；未改菜单/权限；未改 F02 独占页；未碰 D/F04 worktree；未写 5433；未改历史证据 |

---

## 2. 公共层 API 锁定说明（C 线接续必读）

### 2.1 `PageHeader`（`frontend/src/components/layout/PageHeader.tsx`）— 锁定，无 API 变更

- 导出接口保持：`{ title: ReactNode; actions?: ReactNode; help?: ReactNode; toolbar?: ReactNode; className?: string }`。
- 语义（**C 改页时按此使用，不要新增/改名 props，也不要自绘 h1/h2 页标题**）：
  - `title`（必填）→ 唯一可见 `<h1>`（`data-slot="title"`）；作用域内 `20px/600` `#161B22`（`--page-title-font-size` / `--page-title-color`）；暗色模式不启用样板作用域（实测 22px，既有规则）。
  - `actions` → 标题行右侧主操作（新建/刷新/视角切换等），`flex-wrap: wrap`，窄屏换行。
  - `help` → 标题下说明/副标题（用 `<Typography.Paragraph type="secondary" style={{ margin: 0 }}>` 或 `HelpDrawer`；长说明可收展）。
  - `toolbar` → 筛选/视图切换/**业务提示 Alert** 等（如 V30 业务视角提示）。
  - 不输出面包屑（全站仅外壳 `CenterBreadcrumb` 一处）；不覆盖 `.ant-*` 全局选择器。
- 页头自带 `margin-bottom: var(--page-section-gap, 16px)`；**页面根节点不得再写 `padding: 24` / `16`**（外壳 `.workspaceScroll` 已提供 `--page-content-padding: 24px`）。
- 向后兼容验证：`PageHeader.test.tsx`（9 用例）与全量 411 文件通过；已达标页 `/business-objects`（V31）、`/applications`、`/procurement/copilot`、`/admin/ai-applications` 回归抽查仍为唯一 h1 20px/600 + 单层 24 + 无横滚（§3.4）。

### 2.2 样式与 token（锁定，无改动）

- `pageHeader.module.css`：未改；仅本地类选择器、全量 CSS 变量、`flex-wrap` + `overflow-wrap: anywhere`、无 `nowrap`/固定宽/硬编码色值。
- `theme/layoutTokens.ts`：未改；关键 token 值保持：`pageContentPadding=24`、`pageTitleFontSize=22`（样板作用域覆写 20）、`pageBodyFontSize=14`、`pageSectionGap=16`、`pageHeaderGap=12`。
- `theme/navSampleScope.ts`：未改；`NAV_SAMPLE_SCOPE_ENABLED_BATCHES` v31–v36 已启用并覆盖全部 81 路由（含批次 1/2/3 所有 P1 路由）；**F05 不新增/移除批次 id**；回退仍为移除对应批次 id。
- 禁止：全局覆盖 Ant 选择器、写死色值/字号、把页面标题藏进 Card 复刻 h1。

### 2.3 排版/边距约定（样板验证通过）

- 标准页：**唯一可见 h1 = PageHeader `20px/600`**；工作区只有一层 **24px** 主边距（`外壳 24 + 页面根 0`）；不得出现 `48/72` 多层 padding（V45/V46 的 `effectiveInset=72` 须由容器 `DataQualityPage.tsx` 一次性收敛）。
- 表格宽度问题**局部**处理：`scroll.x` 取列宽合计 / 操作列换行；不全局覆盖 Ant；不改变筛选、错误、只读、危险操作（删除/停用等 Popconfirm/按钮）与侧栏/局部导航。
- 暗色/英文/窄屏：颜色走主题变量；标题 key 必须 zh/en 同时存在；标题与操作不 `nowrap`（`actions` 可换行）；窄屏由 PageHeader `flex-wrap` 处理。

### 2.4 共享翻译（i18n）锁定与新增 key

- 命名约定：页面级标题用 **`<namespace>.title`**（如 `feature.title`）；已有专用标题键的页面直接复用；`PageHeader title` 一律用 `t(...)`，不写硬编码中文（`DataQualityReportComparePage` 的硬编码「报告对比」由 F05 改为 `t(...)`）。
- 新增 3 个 key（**已由 A 写入 zh-CN + en-US 两字典并测试守卫**；C 直接使用，不需再改 i18n）：

| key | zh-CN | en-US | 消费页面（批次 1） |
|---|---|---|---|
| `feature.title` | 特征目录 | Feature Catalog | `/features`（V40，`FeatureCatalogPage.tsx`） |
| `entityMapping.title` | 编码映射 | Code Mapping | `/entity-mapping`（V41，`EntityMappingPage.tsx`） |
| `dataQuality.reports.compare.title` | 报告对比 | Report Comparison | `/data-quality/reports/compare`（`DataQualityReportComparePage.tsx`，替换硬编码） |

- 其余 28 个页面所需标题 key **已存在**（zh/en 均核验存在，§6 表）；C **不改 i18n 文件**（共享翻译锁定，如需新 key 找 A）。
- DEV-17（英文态叶标签/数据域名保留中文）已批准例外，不重开。

### 2.5 本轮改动的产品文件（A 线）

| 文件 | 改动 | 说明 |
|---|---|---|
| `frontend/src/components/agent/OrchestrationProfileHeader.tsx` | Card+h4 → 共享 `PageHeader`（title/actions/help） | 样板 1 页头 |
| `frontend/src/pages/AgentOrchestrationPage.tsx` | 根 `Space` → `div`；错误 Alert 保留并加 `marginBottom:12` | 去嵌套间距，不双留白 |
| `frontend/src/pages/DataDomainPage.tsx` | 去根 `padding:24`；h2+手写 flex 行 → `PageHeader`（title/actions/toolbar） | 样板 2 去双留白；保留业务提示/视角切换/表格/弹窗/危险删除 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | +3 个标题 key | 共享翻译锁定 |
| `frontend/src/tests/AgentOrchestrationPage.test.tsx` | +1 页头用例（唯一 h1 / actions / help / 无 h4） | 样板 1 守卫 |
| `frontend/src/tests/dataPerspective.test.tsx` | 数据域页用例加 PageHeader/唯一 h1/插槽/根无 padding 断言 | 样板 2 守卫 |
| `frontend/src/i18n/i18n.test.ts` | +1 新 key 中英文断言 | i18n 守卫 |

> 未改动：`PageHeader.tsx`、`pageHeader.module.css`、`theme/layoutTokens.ts`、`theme/navSampleScope.ts`、`App.tsx`、菜单/权限、`ProcurementChasePage.tsx`。

---

## 3. 样板页改前 / 改后实测（真实隔离栈）

- 环境：专用库 `5434/qa_metadata_test_navf05`（TEMPLATE `qa_metadata_test_q4d04`，alembic 0235，menu 125）；后端 `127.0.0.1:8075`、前端 `127.0.0.1:5225`；合成 admin（`navf05_admin`，口令仅 `/tmp` 临时文件，已删除，不入库/不进产物）；真实浏览器 Playwright（禁 mock / 静态 HTML / 改 DOM）；代码 = `nav/nav-f05` 分支。
- 改前读数来源：`docs/nav/evidence/NAV-F05/01_before_measured_baseline.json`（本机隔离栈基线产品代码重测 1440/1920/390；与 F04 `02_browser_measure.json` 1440 一致）+ `01_before_ref.json`（F04 引用，D 复测一致）。
- 改后读数来源：`docs/nav/evidence/NAV-F05/02_after_measure.json`（18 条：样板 4 视口 + 暗色/英文/返回 + 回归抽查）。
- 截图：改前 `docs/nav/ui/shots/nav-f05/*_before_1440x900.png`（复制自 F04 新目录 `docs/nav/ui/shots/nav-f04/`）；改后 `*_after_{1440x900,1920x1080,dark_1440x900,en_1440x900}.png`（8 张，新目录 `docs/nav/ui/shots/nav-f05/`）。

### 3.1 样板页 1：`/agent-orchestrations`（V13，无标题页）

| 视口 / 模式 | 改前 | 改后 | 判定 |
|---|---|---|---|
| 1440×900 | h1=**0** / PageHeader=0；标题为 Card 内 h4「Agent 编排配置」20px/600；外壳24 + 页根0（标题在卡内 +12 → 锚点 37）；无横滚 1116/1116 | h1=**1**（PageHeader）「Agent 编排配置」**20px/600** `rgb(22,27,34)`；外壳24 + 页根0 → **effectiveInset=24**；无横滚 1116/1116；actions 槽=新建配置/刷新；help 槽=副标题 | **达标**（h1 唯一 20px/600；单层 24；无新增横滚） |
| 1920×1080 | h1=0；h4 20/600；inset 37；无横滚 1596/1596 | h1=1 20px/600；inset 24；无横滚 1596/1596 | **达标** |
| 暗色 1440 | — | h1=1（PageHeader）22px/600 `rgb(241,245,249)`；无横滚 1116/1116 | 达标（暗色不启用样板作用域，既有规则；字体色随主题） |
| 英文 1440 | — | h1=**Agent Orchestration Profiles** 20px/600；inset 24；无横滚 1116/1116 | 达标（长英文标题完整、actions 换行） |
| 1024×768 | — | h1=1 20px/600；inset 24；无横滚 936/936 | 达标 |
| 390×844（观察） | h1=0；横滚 692/390（`table` w=655 overBy 302） | h1=1 20px/600；横滚 **692/390**（同一 `table` w=655 overBy 302） | 既有表格窄屏行为，**与改前一致（非新增）**；表格列未改（F04/F05 五档口径由 F07 另测） |

### 3.2 样板页 2：`/data-domains`（V30，双留白页）

| 视口 / 模式 | 改前 | 改后 | 判定 |
|---|---|---|---|
| 1440×900 | h1=**0** / PageHeader=0；h2「业务域管理」21px/700；外壳24 + 页根24 → **effectiveInset=48（双留白）**；无横滚 1116/1116 | h1=**1**（PageHeader）「业务域管理」**20px/600** `rgb(22,27,34)`；外壳24 + 页根0 → **effectiveInset=24（单层）**；无横滚 1116/1116；actions=视角切换器；toolbar=业务提示 Alert（保留）；新建/编辑/删除（Popconfirm）+ 5 行表格/分页保留 | **达标**（48→24；唯一 h1 20px/600；无新增横滚） |
| 1920×1080 | h1=0；h2 21/700；inset 48；无横滚 1596/1596 | h1=1 20px/600；inset 24；无横滚 1596/1596 | **达标** |
| 暗色 1440 | — | h1=1（PageHeader）22px/600 `rgb(241,245,249)`；无横滚 1116/1116 | 达标（暗色既有规则） |
| 英文 1440 | — | h1=**Business domains** 20px/600（en `nav05.dataDomain.businessTitle`）；inset 24；无横滚 1116/1116；业务提示 Alert 保留（1 条） | 达标 |
| 1024×768 | — | h1=1 20px/600；inset 24；无横滚 936/936 | 达标 |
| 390×844（观察） | h1=0；横滚 614/390（`table` w=566 overBy 224） | h1=1 20px/600；横滚 **590/390**（同一 `table` w=566 overBy 200） | 既有表格窄屏行为；去 24 根边距后总溢出 **减少 24px**，非新增 |

### 3.3 交互/返回状态（真实浏览器）

- 流程：`/data-domains` → `/agent-orchestrations` → 浏览器后退 → 落地 `/data-domains`，实测 h1「业务域管理」`20px/600`、`effectiveInset=24`、无横滚（`02_after_measure.json#flow:data-domains->agent-orchestrations->back`）。
- 既有交互守卫：`AgentOrchestrationPage.test.tsx` 17 用例通过（新建/编辑/toggle/冲突 409/403/422/404/工具选项/校验/预算上限）；`dataPerspective.test.tsx` 通过（视角切换保留筛选、脏表单确认、数据域业务化标题/提示/切换器）。

### 3.4 共享层回归抽查（1440，改后）

| 路由 | 结果 |
|---|---|
| `/business-objects`（V31 列表样板） | 唯一 h1「业务对象管理」20px/600 PageHeader；inset 24；1116/1116 无横滚（无回归） |
| `/object-workbench`（V34，本步未改，F05 后续批次 P1） | 与改前一致：h1=0、h2 21/700、48（预期；不属于本步样板） |
| `/applications`（V69） | 唯一 h1「应用目录」20px/600；inset 24；无横滚 |
| `/procurement/copilot`（V04） | 唯一 h1「采购 Copilot」20px/600；inset 24；无横滚（父级工作区 h4 仍保留） |
| `/admin/ai-applications`（V03） | 唯一 h1「AI 应用管理」20px/600；inset 24；无横滚 |

---

## 4. 验证命令、退出码与日志

| 命令（在 `frontend/` 或仓库根） | 退出码 | 实际 |
|---|---:|---|
| `cd frontend && npx vitest run PageHeader navSampleScope` | **0** | 3 文件 / **35 passed**（`logs/checks.log`；含 `PageHeader.test.tsx` 9、`navSampleScope` 系列 26） |
| `cd frontend && npx vitest run`（全量，含新增用例） | **0** | **411 文件 / 4292 tests passed**（78.45s） |
| `cd frontend && npx tsc -b` | **0** | 无类型错误 |
| `cd frontend && npm run build` | **0** | built in 4.14s；4663 modules；仅既有 chunk 体积提示 |
| `git diff --check` | **0** | 无空白/冲突标记 |
| `node docs/nav/evidence/NAV-F05/nav_f05_measure.mjs` | **0** | 18 条实测、8 张 PNG、0 error |
| 基线改前探针（临时 stash 后运行，已恢复） | **0** | 6 条改前读数（1440/1920/390 × 2 页） |
| 隔离栈/清理 | 0 | health 200 / frontend 200；用毕停 8075/5225（端口 free）；`DROP DATABASE qa_metadata_test_navf05`；删除 `/tmp/navf05*`（口令/日志/探针） |

> 证据脱敏：`logs/env_snapshot.json`（无口令）、`logs/backend_excerpt.log`（仅启动行 + 环境告警计数，不含连接串/哈希）、`logs/frontend_excerpt.log`（vite 启动行）、`logs/checks.log`（测试/构建摘要）。截图为合成身份 `navf05_admin`（专用库，非真实账号）。共享 5433 只读未触碰；未写生产。

---

## 5. 风险 / 未决 / 边界

1. **F03 基线可达性**：基线 commit `7484ac38` 目前仅在 `nav/nav-f03`（PR #409 Draft，**未合入 main**）；若后续清理分支将不可达 ⇒ 请主控确认保留/合并 PR #409（D 审计 §8 已提示）。本线未改/未改签 D 分支。
2. **390 窄屏**：两样板页表格在 390 有既有横向滚动（改前 692/390、614/390；改后 692/390、590/390，表宽未变，`DataDomainPage` 去 24 根边距后溢出减少 24px）；未声称 390 通过；F05 批次 1 验收按 1440/1920（F04 口径）+ F07 五档复测。
3. **暗色标题 22px**：暗色模式不启用样板作用域（既有规则，D04/UI-V01 约定）；实测暗色 h1=1 `22px/600`，颜色随主题，不重开。
4. **F05 未做项**：仅 A 样板的 2 页；批次 1 余 24 页 + 批次 2 5 页交 C；3 仅缺证据（`/ontology`、`/lineage`、`/research/compare`）与 6 阻塞（V08/V10 待 F06；DQ 报告/分享、research 会话待数据/权限）不排；批次 3 0 P1。
5. **已批准例外**：D5（分组首排 274px）、DEV-17（英文保留中文）未触碰、不重开。
6. **未做交互全量**：本步仅样板页布局 + 既有单测 + 返回状态；完整交互/暗色/英文/窄屏由 F07 统一候选执行。

---

## 6. 给 C 线的交接清单（批次 1 余 24 页 + 批次 2 5 页）

> 规则：只改页面文件；**不改** 公共层（`PageHeader.tsx`/`pageHeader.module.css`/`layoutTokens.ts`/`navSampleScope.ts`/`i18n/*.ts`，新增 key 找 A）；不改菜单/授权；不改 REUSE/阻塞行；V07 `ProcurementChasePage.tsx` 不改。每页：标题改 `PageHeader`（唯一 h1 20px/600），去页面根/容器重复 padding（外壳已 24），保留筛选/错误/只读/危险提示；表格宽度局部处理；改后跑该批定向测试 + tsc + build，并按文件小批提交。

### 6.1 批次 1（应用与数据）余 24 P1 页 — 已审转 F05

| # | 路由 | 场景 | 组件文件（独占） | 实测问题 | 标题 key（已锁定） | 注意事项 |
|---:|---|---|---|---|---|---|
| 1 | `/admin/feature-rules` | V42 | `frontend/src/pages/AdminFeatureRulesPage.tsx` | 无 h1/无页标题；48 | `featureRules.title`（现有） | 去根 24 + PageHeader；保留表格/操作 |
| 2 | `/agent-tasks` | V14 | `frontend/src/pages/AgentTaskPage.tsx` | 无 h1（Card 内 h4 20/600）；单层 24 | `agentTask.title`（现有） | Card 内标题提为 PageHeader；保留表单/运行/轨迹 |
| 3 | `/agents` | V11 | `frontend/src/pages/AgentRegistryPage.tsx` | 无 h1；1440 横滚 1185/1116 (+69) | `agentRegistry.pageTitle`（现有） | PageHeader + 表格局部 `scroll.x`/列宽；保留 ACL 说明/新建/策略 |
| 4 | `/agents/run` | V12 | `frontend/src/pages/AgentRuntimePage.tsx` | 无 h1（Card 内 h4 20/600）；单层 24 | `agentRuntimePage.title`（现有） | PageHeader；保留选择 Agent/运行 |
| 5 | `/business-objects/:code` | V73 | `frontend/src/pages/BusinessObjectPage.tsx` | 详情分支无 h1（h2 21/700）；48 | 对象名称（现有数据，无新 key；列表分支保持 `businessObject.title`） | **只改详情分支；禁止回归 V31 列表（已达标）**；保留只读/权限提示 |
| 6 | `/data-quality` | V43 | `frontend/src/pages/DataQualityPage.tsx` | 无 h1；48；1440 横滚 1331/1116 (+215) | `pages.dataQuality`（现有「数据质量管理」/ Data Quality Management） | **与 V45/V46 同文件一次统一设计**：去掉 壳24+Tabs根24+tab内容24=72 → 单层 24；PageHeader；表格 `scroll.x`（列宽合计） |
| 7 | `/data-quality/generate` | V45 | `frontend/src/pages/DataQualityPage.tsx`（重定向 → `?tab=generate`） | 嵌入页；无 h1；**effectiveInset=72** | 同 V43（容器 PageHeader） | 随容器同文件收敛；tab 页签标题保留；隐藏场景只改模板 |
| 8 | `/data-quality/reports` | V46 | `frontend/src/pages/DataQualityPage.tsx`（重定向 → `?tab=reports`） | 嵌入页；无 h1；72；横滚 1432/1116 (+316) | 同 V43（容器 PageHeader） | 同上 + 报告表 `scroll.x`；隐藏场景只改模板 |
| 9 | `/data-quality/reports/compare` | — | `frontend/src/pages/DataQualityReportComparePage.tsx` | 无 h1（h3）；单层 24 | **`dataQuality.reports.compare.title`（A 本轮新增）** | 替换硬编码「报告对比」为 `t(...)`；PageHeader；保留空态/选择/对比 KPI/表 |
| 10 | `/data-quality/reports/new` | — | `frontend/src/pages/DataQualityReportCreatePage.tsx` | 无 h1（h2 21/700）；48 | `dataQuality.reports.create.title`（现有） | 去根 24 + PageHeader；保留表单/取消/提交 |
| 11 | `/data-quality/rule-params` | V44 | `frontend/src/pages/DataQualityRuleParamsPage.tsx` | 无 h1（h2 21/700）；48；横滚 1502/1116 (+386) | `dqRuleParams.title`（现有） | 去根 24 + PageHeader + 表格 `scroll.x`；隐藏场景只改模板 |
| 12 | `/data-quality/rules/batch-create` | — | `frontend/src/pages/DataQualityRuleBatchCreatePage.tsx` | 无 h1（h3）；48 | `dataQuality.batchCreate.pageTitle`（现有） | PageHeader + 去根 24；保留三段分支/重试/提示 |
| 13 | `/discovery-review` | V38 | `frontend/src/pages/OntologyDiscoveryPage.tsx` | 无 h1（h2 21/700）；48 | `discoveryAdmin.title`（现有） | 去根 24 + PageHeader；保留 Tabs/发现源/快照/评审/建模 |
| 14 | `/entity-mapping` | V41 | `frontend/src/pages/EntityMappingPage.tsx` | 无 h1/无页标题；单层 24 | **`entityMapping.title`（A 本轮新增）** | 加 PageHeader（唯一 h1）；保留筛选/新建映射/批量导入/编辑/删除确认 |
| 15 | `/features` | V40 | `frontend/src/pages/FeatureCatalogPage.tsx` | 无 h1；横滚 1326/1116 (+210，操作列右溢) | **`feature.title`（A 本轮新增）** | PageHeader + 操作列局部换行/表格滚动；保留 ACL 提示/新建/计算/删除确认 |
| 16 | `/kpi-catalog` | V32 | `frontend/src/pages/KpiCatalogPage.tsx` | 无 h1；单层 24；**1440/1920 横滚** 1804/1116、1804/1596 | `kpiCatalog.title`（现有；如需改为菜单名「指标目录」请 D 确认，勿自造 key） | PageHeader + 表格 `scroll.x` 取列宽合计 1780；保留业务视角提示/只读/新建/同步 |
| 17 | `/kpi-governance` | V33 | `frontend/src/pages/KpiGovernancePage.tsx` | 无 h1（h2 21/700）；单层 24 | `kpiGovernance.title`（现有） | PageHeader；保留看板卡片/刷新；隐藏项只改模板 |
| 18 | `/local-import` | V35 | `frontend/src/pages/LocalImportInitPage.tsx` | 无 h1（Card 标题 16/600）；单层 24 | `localImport.initPage.title`（现有） | PageHeader；Card 标题移除；保留数据源选择/开始导入/提示 |
| 19 | `/object-workbench` | V34 | `frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx` | 无 h1（h2 21/700）；48 | `objectWorkbench.list.title`（现有） | 去根 24 + PageHeader；保留说明 Alert/卡片/新建建模 |
| 20 | `/ontology-properties` | V37 | `frontend/src/pages/OntologyPropertyAdminPage.tsx` | 无 h1（h3）；48 | `ontologyPropertyAdmin.title`（现有） | 去根 24 + PageHeader；保留属性表/编辑弹窗 |
| 21 | `/procurement/bindings` | V09 | `frontend/src/pages/ProcurementBindingsPage.tsx` | 无 h1（父级 h4 + 页面 h2 真实重复）；24+工作区块24=48 | `procurement.bindings.title`（现有） | **按存量可见口径，不改可见性/授权**；去页面块 24 + PageHeader 唯一 h1（父级工作区 h4 保留为工作区上下文）；保留向导/确认/过期危险操作 |
| 22 | `/research` | V15 | `frontend/src/pages/research/ResearchListPage.tsx` | 无 h1（h4 20/600）；24+16=40 | `research.list.title`（现有） | PageHeader + 去页根 16；保留历史会话入口/表单/开始研究；隐藏项只改模板 |
| 23 | `/research/history` | — | `frontend/src/pages/research/ResearchHistoryPage.tsx` | 无 h1（h4 20/600）；40 | `research.history.title`（现有） | PageHeader + 去页根 16；保留返回/对比行与列表 |
| 24 | `/semantic-release` | V39 | `frontend/src/pages/SemanticReleasePage.tsx` | 无 h1（h2 21/700）；48 | `semanticRelease.title`（现有） | 去根 24 + PageHeader；保留只读提示/列表/回滚危险操作 |

- **已由 A 在本分支完成的 2 个样板页（C 不需再改）**：`/agent-orchestrations`（V13，`OrchestrationProfileHeader.tsx` + `AgentOrchestrationPage.tsx`）、`/data-domains`（V30，`DataDomainPage.tsx`）。
- **批次 1 已达标 8（复用不改）**：`/admin/ai-applications`、`/applications`、`/business-objects`、`/procurement`、`/procurement/agents`、`/procurement/chase`（V07 属 F02，不改）、`/procurement/copilot`、`/procurement/pending-delivery`。
- **批次 1 不排（9）**：仅缺证据 3（`/ontology`、`/lineage`、`/research/compare`，待 D 裁定/数据）；阻塞 6（V08/V10 待 F06；`/data-quality/reports/:id`、`/share/:token`、`/research/:id`、`/research/:id/report` 待数据/权限）。
- **F03 改前基线**：commit `7484ac38`（PR #409）；本批 18 场景 / 36 行必须 F07 重跑（13 可见 + 5 隐藏 V15/V33/V44/V45/V46 持续标注待 F06）。

### 6.2 批次 2（知识问答）5 P1 页 — 已审转 F05（附 D 约束）

| # | 路由 | 场景 | 组件文件 | 实测问题 | 标题 key（已锁定） | D 约束 / 注意事项 |
|---:|---|---|---|---|---|---|
| 1 | `/home` | V02 | `frontend/src/pages/HomeDashboardPage.tsx` | h1=1 20/600 但非 PageHeader（自定义问候）；壳24+页根24=48 | 无新 key（保留现有问候 h1） | **只去页根外层 24**；必须保持 V02 指标卡与 h1=1 20px/600；若改 PageHeader 与问候并存口径需 D/主控确认 |
| 2 | `/admin/wiki-conflicts` | V25 隐藏 | `frontend/src/pages/AdminWikiConflictsPage.tsx` | 无 h1（h2 21/700）；48 | `wikiConflicts.title`（现有） | 只改模板（PageHeader + 去根 24）；**不得恢复隐藏菜单/改授权** |
| 3 | `/admin/wiki-suggestions` | V26 隐藏 | `frontend/src/pages/AdminWikiSuggestionsPage.tsx` | 无 h1（h2 21/700）；48 | `wikiSuggestions.title`（现有） | 同上 |
| 4 | `/admin/wiki-coverage` | V27 隐藏 | `frontend/src/pages/AdminWikiCoveragePage.tsx` | 无 h1（h2 21/700）；48 | `wikiCoverage.title`（现有） | 同上；保留缺口 Alert/矩阵 |
| 5 | `/documents/workbook-review/:catalogId` | 动态 | `frontend/src/pages/WorkInstructionReviewPage.tsx` | 无 h1；48 | `workbookReview.title`（现有） | PageHeader + 去根 24；保留版式告警/复核操作；改后用真实 catalogId=303 复测（1440/1920 + 告警态） |

- 批次 2 已达标 12（复用不改）：`/admin/document-relations-review`、`/admin/wiki-categories`、`/admin/wiki-graph`、`/admin/wiki-import`、`/admin/wiki-links`、`/admin/wiki-pages`、`/chat`、`/contract-clauses`、`/documents`、`/preview`、`/retrieval-evals`、`/wiki-chat`。
- 批次 2 无 F03 38 项交集（V02/V25–V27/workbook 不在 38 行）；改后由 F07 统一候选回归。

### 6.3 批次 3（运维安全系统）0 P1

- 21 路由全部已达标（复用不改，仅登记回归边界）：`/admin/audit`、`/admin/menus`、`/admin/organizations`、`/admin/roles`、`/admin/system-config`、`/admin/tools`、`/admin/users`、`/change-password`、`/datasource`、`/dictionaries`、`/embeddings`、`/graph`、`/models`、`/ops-dashboard`、`/profile`、`/status`、`/usage`、`/vectors`、`/workflow`、`/workflow/approvals`、`/workflow/definitions`。
- 隐藏 `ops-dashboard`（V61）/`change-password`（V68）保持隐藏；**F05 无整改任务**。

---

## 7. 证据索引

| 类 | 路径 |
|---|---|
| 本文件 | `docs/nav/evidence/NAV-F05.md` |
| 改前读数（本机基线重测） | `docs/nav/evidence/NAV-F05/01_before_measured_baseline.json`（1440/1920/390 × 2 页） |
| 改前引用（F04，D 复测一致） | `docs/nav/evidence/NAV-F05/01_before_ref.json` |
| 改后实测（18 条） | `docs/nav/evidence/NAV-F05/02_after_measure.json` |
| 采集脚本 | `docs/nav/evidence/NAV-F05/nav_f05_measure.mjs` |
| 隔离栈/准备工具 | `docs/nav/tools/nav_f05_run_stack.sh`、`docs/nav/tools/nav_f05_setup.py` |
| 日志（脱敏） | `docs/nav/evidence/NAV-F05/logs/{env_snapshot.json,backend_excerpt.log,frontend_excerpt.log,checks.log}` |
| 截图（10 张） | `docs/nav/ui/shots/nav-f05/`：改前 `*_before_1440x900.png`（2，复制自 F04 新目录）；改后 `*_after_{1440x900,1920x1080,dark_1440x900,en_1440x900}.png`（8） |
| 上游 F04 证据 | `docs/nav/evidence/NAV-F04.md`、`docs/nav/evidence/NAV-F04/`（PR #408，head `f64dd253`；批次 1 43 路由修正已合入该分支） |
| D 审计（只读引用） | `.worktrees/nav-f03/docs/nav/evidence/NAV-F03/F04_batch_audit.md`（PR #409；F03 基线 commit `7484ac38`） |

---

## 8. 复测与回退

- **公共层回退**：`PageHeader`/CSS/token/scope 本轮零改动 ⇒ 无需回退；新增 i18n 3 key 无害，若回退整包：`git revert` 本分支对应提交（样板页 + i18n + 测试），不影响其他页面。
- **批次回退**：按文件小批回退 C 的页面提交；共享层有回归先回退共享层变更（本轮未触共享层）。
- **F07 复测口径**：批次 1 的 18 场景 / 36 行 F03 必须重跑（映射见 D 审计 `F03_batch1_F07_retest_map.csv`）；非 F03 的 8 条 P1（V32/V34/V09/V73 + 3 个 DQ 子路由 + `/research/history`）按 F04 复测口径 1440/1920；另暗色/英文/窄屏/返回状态随 F07 统一候选。
- **复测通过标准**：唯一可见 h1 `20px/600`（PageHeader）、工作区单层 24px 主边距（无 48/72 多层）、无新增页面横滚（1440/1920 与改前一致或更好）。
