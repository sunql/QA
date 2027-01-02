# NAV-F05 独立复测（D 线）— 批次 1（26 P1）与批次 2（5 P1）

> 复测方：**D 线**（NAV-F03 执行线）｜ 日期：**2027-01-02**
> 被复测：C 线 `nav/nav-f05`（Draft PR **#412**，head **`b169fb9d`**：`ecc457ee` A 公共层+样板 / `bca0f28e` 批次 1 余 24 页 / `b169fb9d` 批次 2 5 页；基线 `96dbb8e6`）— **只读**，未修改其 worktree/分支。
> 复测代码：`git -C .worktrees/nav-f05 archive b169fb9d | tar -x -C /tmp/navf05_tree`（临时树，产品树 = `b169fb9d`）；自有隔离栈：后端 `127.0.0.1:8075` / 前端 `127.0.0.1:5225`；专用库 `5434 qa_metadata_test_navf03`（0235）；合成 admin（`navf03_admin`，口令临时注入已删）；真实 Playwright 浏览器（**禁 mock / 禁改 DOM**；暗色/英文通过真实用户菜单切换）。
> 边界：不改产品、不改 `nav/nav-f05`、不合并 PR、不写 5433、不代签；本复测仅核 **布局/模板整改**，**不等同 F07 交互复测**。
> 证据目录：`docs/nav/evidence/NAV-F03/F05_recheck/`

---

## 1. 复测结论

**PASS（独立复测通过；0 产品缺陷，0 真实断言失败）**

| 项 | 结果 |
|---|---|
| 改动边界 | **合规**：未改 `PageHeader.tsx` / `pageHeader.module.css` / `layoutTokens` / `navSampleScope` / `App.tsx` / `ProcurementChasePage.tsx` / `BusinessObjectPage.tsx` / 后端 / 菜单权限；`i18n/*.ts` 仅 A 提交 `ecc457ee` 的 3 个 key（C 提交 0 i18n）；33 个产品文件全部对应 F05 批次 1/2 范围 |
| 独立实测覆盖 | 31 条 F05 路由 × 1440×900 & 1920×1080（62 键）+ 回归 `/business-objects`（V31，1440/1920）2 键、`/applications`（V69，1440）1 键 + 暗色 7 + 英文 7 + 1024×768 7 + 返回 1；断言 93 项（原始 1 项为脚本问候语正则误报，修正口径后 **93/93 通过**） |
| 关键指标 | 31 路由 **唯一可见 h1=1**（30 页 PageHeader + `/home` 自有问候 h1）、浅色 **20px/600**、**effectiveInset=24**、**页面无横滚**（1440/1920）；6 原横滚页表内可滚且末列「操作」可达（7/7）；V31 列表、`/home` V02 指标卡、workbook-review/303 告警/操作均保留；隐藏菜单/授权未变 |
| 与 C 读数一致性 | 与 C `03_c_batch_measure.json` 的 **83/83 可比值逐字段 0 差异**（h1 数/样式/文字、PageHeader、effectiveInset、scrollWidth/clientWidth、overflow、浅色壳/根 padding）；`03_c_table_scroll.json` **7/7 完全一致**；返回流程一致 |
| 与改前基线对照 | 31 路由中改前 30 条 h1=0（仅 `/home` 自有 h1=1 非 PageHeader）、22 条 inset≠24（24/40/48/72）、7 条横滚（6 页面@1440 + `/kpi-catalog`@1920）；改后 31/31 全部达标 |
| F03 基线/F07 | 批次 1 碰触 18 场景 / 36 行与 `F04_batch_audit/F03_batch1_F07_retest_map.csv` 一致；**F07 必须重跑这 36 行**（含 10 行隐藏项仍待 F06 R1）；本复测仅布局复测，不替代 F07 |
| 结论 | **F05 批次 1/2 可交 F07**；未发现需退回 A/C 的产品缺陷（仅 C 文档/读数核对说明见 §5） |

---

## 2. 改动边界核对（diff `96dbb8e6..b169fb9d`）

### 2.1 禁止/锁定项（全部未改）

| 检查项 | 结果 |
|---|---|
| `frontend/src/components/layout/PageHeader.tsx`、`pageHeader.module.css`、`theme/layoutTokens.ts`、`theme/navSampleScope.ts` | **未改（0）** |
| `frontend/src/App.tsx` | **未改（0）** |
| `frontend/src/pages/ProcurementChasePage.tsx`（V07/F02 独占） | **未改（0）** |
| `frontend/src/pages/BusinessObjectPage.tsx`（V31 列表 + V73 分支委托） | **未改（0）**；V73 详情由 `object-workbench/ObjectWorkbenchPage.tsx` + `ObjectWorkbenchIntro.tsx` 实现（C §9 说明），实测 `/business-objects/QUOT` 已达标、`/business-objects` 列表未回归 |
| 后端 / 迁移 / docker / `.github` / 菜单与权限数据文件 | **未改（0）**；无 backend diff、无迁移 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` / `i18n.test.ts` | 仅 **A 提交 `ecc457ee`** 变更（各 +5 行：3 个标题 key —— `feature.title`、`entityMapping.title`、`dataQuality.reports.compare.title`）；**C 提交 `bca0f28e` / `b169fb9d` 对 i18n 改动 = 0**（属预期：A 公共层锁定） |
| `git diff --check 96dbb8e6..b169fb9d` | 退出码 **0** |

### 2.2 产品文件（33 个）与范围匹配

- 批次 1（26 路由）：`AdminFeatureRulesPage`、`AgentOrchestrationPage` + `OrchestrationProfileHeader`（V13 标题组件）、`AgentRegistryPage`、`AgentRuntimePage`、`AgentTaskPage`、`DataDomainPage`、`DataQualityPage`（V43 容器）+ `DataQualityRuleGeneratePage`（V45 嵌入）+ `DataQualityReportListPage`（V46 嵌入）、`DataQualityReportComparePage`、`DataQualityReportCreatePage`、`DataQualityRuleParamsPage`、`DataQualityRuleBatchCreatePage`、`OntologyDiscoveryPage`、`EntityMappingPage`、`FeatureCatalogPage`、`KpiCatalogPage`、`KpiGovernancePage`、`LocalImportInitPage`、`object-workbench/ObjectWorkbenchListPage`（V34）、`object-workbench/ObjectWorkbenchPage` + `ObjectWorkbenchIntro`（V73 详情）、`OntologyPropertyAdminPage`、`ProcurementBindingsPage`、`research/ResearchListPage`、`research/ResearchHistoryPage`、`SemanticReleasePage`。
- 批次 2（5 路由）：`HomeDashboardPage.module.css`（仅去 `.page` 的 `padding: 24px`，V02）、`AdminWikiConflictsPage`、`AdminWikiSuggestionsPage`、`AdminWikiCoveragePage`、`WorkInstructionReviewPage`。
- 测试适配（4）：`AgentOrchestrationPage.test.tsx`、`DataQualityRuleParamsPage.test.tsx`、`dataPerspective.test.tsx`、新增守卫 `navF05PageTemplateGuard.test.ts`（32 用例）。
- 证据/截图：`docs/nav/evidence/NAV-F05*`、`docs/nav/ui/shots/nav-f05/*`、`docs/nav/tools/nav_f05_*`。
- **无范围外产品文件**：33 文件全部可映射到 31 条 F05 路由或已说明的必要支撑（V13 标题组件、V45/V46 嵌入页、V73 详情实现、V02 CSS、V34 列表）。

### 2.3 tsc / build / 守卫（D 独立在临时树执行）

| 命令（`/tmp/navf05_tree/frontend`） | 退出码 | 实际 |
|---|---:|---|
| `npx tsc -b` | **0** | 无类型错误 |
| `npm run build` | **0** | `✓ built in 4.02s`（仅既有 chunk 体积提示） |
| `npx vitest run src/tests/navF05PageTemplateGuard.test.ts` | **0** | **1 文件 / 32 passed** |

---

## 3. 独立实测读数（真实浏览器，1440×900 / 1920×1080 全量 31 路由 + 回归）

> 原始读数：`F05_recheck/D_F05_recheck.json`（86 键 + 表内横滚 + 返回）；逐键日志：`D_F05_recheck.log`；汇总：`audit_summary.json`。
> 口径：`effectiveInset` = 内容标题锚点相对工作区左缘内缩；`scroll` = 工作区 `scrollWidth/clientWidth`；`PH` = h1 在 `[data-testid="page-header"]` 内。

### 3.1 31 条 F05 路由（1440/1920 全量；全部达标）

| 路由 | 场景 | h1（文本 / 字号 / 字重 / PageHeader） | 1440 inset | 1440 scroll | 1920 scroll |
|---|---|---|---:|---|---|
| `/admin/feature-rules` | V42 | Feature 规则 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/agent-orchestrations` | V13 | Agent 编排配置 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/agent-tasks` | V14 | Agent 任务 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/agents` | V11 | Agent Registry / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/agents/run` | V12 | Agent 运行时 · 直接调用 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/business-objects/QUOT` | V73 | 报价 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-domains` | V30 | 业务域管理 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality` | V43 | 数据质量管理 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality/generate` | V45 | 数据质量管理 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality/reports` | V46 | 数据质量管理 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality/reports/compare` | — | 报告对比 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality/reports/new` | — | 新建评估报告 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality/rule-params` | V44 | 规则配置(结构化) / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/data-quality/rules/batch-create` | — | 批量新建规则 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/discovery-review` | V38 | 本体发现（发现源 → 快照 → 运行 → 评审） / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/entity-mapping` | V41 | 编码映射 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/features` | V40 | 特征目录 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/kpi-catalog` | V32 | KPI 业务目录 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/kpi-governance` | V33 | KPI 治理看板 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/local-import` | V35 | 本地数据初始化 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/object-workbench` | V34 | 对象工作台 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/ontology-properties` | V37 | 本体属性管理 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/procurement/bindings` | V09 | 采购源绑定（管理台） / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/research` | V15 | 研究分析 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/research/history` | — | 历史会话 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/semantic-release` | V39 | 语义发布管理 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/home` | V02 | 下午好，NAV-F03 合成管理员 / 20px/600 / PH=False | 24 | 1116/1116 | 1596/1596 |
| `/admin/wiki-conflicts` | V25 | 冲突检测 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/admin/wiki-suggestions` | V26 | 结构化建议 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/admin/wiki-coverage` | V27 | 覆盖度看板 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |
| `/documents/workbook-review/303` | — | 作业指导书复核 / 20px/600 / PH=True | 24 | 1116/1116 | 1596/1596 |

### 3.2 关键回归与专项抽查

| 项 | D 独立实测 | 结论 |
|---|---|---|
| **V31 列表 `/business-objects`**（禁回归） | 1440：h1=「业务对象管理」20px/600 inPH；inset=24；scroll 1116/1116；body 含 新建/全部域/全部状态/列表/卡片/共 10 个；1920：1596/1596；与改前 F04 一致 | **无回归** |
| **V69 `/applications`**（A 声明抽查） | h1=「应用目录」20px/600 inPH；inset=24；scroll 1116/1116 | **通过** |
| **`/home` V02 指标卡** | h1=1 20px/600（自定义问候，非 PageHeader）；pageHeaderCount=0；greetingBar=true；inset=24；scroll 1116/1116（1920 1596/1596）；body 含 文档总数/待我审批/质量问题/本体资产/数据源/常用功能 | **保留（仅去双留白）** |
| **`/documents/workbook-review/303`** | h1=「作业指导书复核」20px/600 inPH；inset=24；1116/1116；Alert「版式未识别或置信度不足，请人工指定版式后重跑关联」；操作 选择版式/重跑关联/批量确认/批量拒绝 与 返回文档目录 均在 | **告警/操作保留** |
| **6 原横滚页 + kpi 1920（表内末列可达）** | `/agents` 1068/1320 max252；`/features` 1068/1300 max232；`/kpi-catalog@1440` 1068/1780 max712、`@1920` 1548/1780 max232；`/data-quality` 1068/1400 max332；`/data-quality/rule-params` 1068/1680 max612；`/data-quality/reports` 1068/1360 max292；均 `overflowX=auto`、末列表头「操作」可达=true；页面 `scrollWidth==clientWidth` | **7/7 通过** |
| **暗色 7 抽查** | `/home`、`/features`、`/kpi-catalog`、`/data-quality`、`/agents`、`/business-objects/QUOT`、`/documents/workbook-review/303`：h1=1、**22px/600**（`pageHeader.module.css` 既有 `var(--page-title-font-size, 22px)` 暗色规则，文件未改）、inset=24、无横滚 1116/1116 | **通过（既有暗色规则）** |
| **英文 7 抽查** | 同上 7 路由：h1=1、20px/600、inset=24、无横滚 1116/1116；英文标题如 `Feature Catalog` / `Work Instruction Review` / `Data Quality Management` 正常；`/home` 为 `Good afternoon, …`（自有问候）；`/business-objects/QUOT` 标题为数据对象名「报价」（数据名本地化除外，非布局问题） | **通过** |
| **窄屏 1024×768 抽查** | 同上 7 路由：h1=1 20px/600、inset=24、页面无横滚 936/936（表内局部滚动保留） | **通过** |
| **返回状态抽查** | `/features` → 点击局部导航 `item.dataQuality` → `/data-quality` → 浏览器后退 → 回 `/features`：h1=「特征目录」20/600 inPH、inset=24、scroll 1116/1116 | **通过** |
| **隐藏页/菜单授权未变** | 导航 API 200：7 中心、51 唯一叶入口（50 + home）、6 隐藏目标码 `hiddenPresent=[]`；专用库 `menu_config=125 / visible=false=22 / roles=7 / 6 个目标隐藏码仍 visible=false / permission_grant=116`；F05 无后端/菜单/迁移改动 | **未变** |

### 3.3 与改前（F04/F05 改前参照）对比

- 31 路由改前：**30 条无可见 h1**（仅 `/home` 自有 h1 20/600 非 PageHeader）；**22 条 inset≠24**（单层 24 / 40 / 48 / 三层 72）；**7 条横滚**（`/agents`、`/features`、`/kpi-catalog`（1440 与 1920）、`/data-quality`、`/data-quality/rule-params`、`/data-quality/reports`）。
- 改后 D 独立复测：**31/31** 路由 1440/1920 均为 h1=1（30 PageHeader 20px/600 + `/home` 自有 20/600）、inset=24、页面无横滚；原 6 横滚页表内 `scroll.x` 可滚至末列。

---

## 4. 与 C / A 读数一致性

| 对比对象 | 结果 |
|---|---|
| C `03_c_batch_measure.json` | 可比 **83/83 键 0 差异**（h1 数/文本/字号/字重/PageHeader、effectiveInset、scrollWidth/clientWidth、horizontalOverflow；浅色另比 shell/root/cumulative padding）；D 额外覆盖了 `/agent-orchestrations@1920`、`/data-domains@1920`、`/business-objects@1920`、`/applications@1440` 等，均达标 |
| C `03_c_table_scroll.json` | **7/7 完全一致**（clientWidth/scrollWidth/maxScrollLeft/lastHeaderText/lastHeaderReachable 逐字段相同） |
| C 返回流程 | 一致：`/features → /data-quality → back` 落 `/features`，h1「特征目录」、inset=24、1116/1116 |
| A 样板页（V13/V30） | 与 A `02_after_measure.json` 一致（本线 `f04_audit` 独立复测亦一致） |
| 差异（仅环境/数据/脚本） | ① 合成 admin 用户名与问候语不同（`navf03_admin` vs `navf05_admin`；`/home` 问候语时间/文案差异属正常）；② D 脚本对 `/home` 英文态的问候语正则只匹配中文，产生 **1 条脚本误报**（实际 h1=1 20/600、pageHeaderCount=0、inset=24、无横滚均正确，非产品缺陷）；③ 英文态 `/business-objects/QUOT` 标题仍为数据对象中文名「报价」（数据内容，非模板问题） |

---

## 5. 发现的问题

**产品缺陷：0 项。** 未发现需退回 A 公共层或 C 页面的问题。

- 非缺陷说明 1：暗色 h1 为 `22px/600`，属 `pageHeader.module.css` 既有暗色规则（`--page-title-font-size, 22px`；该文件本轮 0 改动；C 文档亦按既有规则记录）；浅色为 20px/600。
- 非缺陷说明 2：D 独立脚本的 `/home@en` 问候语正则误报（已在本报告与 `audit_summary.json` 注明）。
- 文档提示：C §12 写「未改 `frontend/src/i18n/*.ts`」指 C 提交自身为 0（正确）；分支整体相对 `96dbb8e6` 的 i18n 变更为 A 提交 `ecc457ee` 的 3 个 key（预期，非越界）。
- 复测边界提示：本轮未做 390 五档（F05 任务口径 1440/1920 + 1024 抽查，C §12 已声明不声称 390）；交互/业务回归不在本轮布局复测范围（见 §6）。

---

## 6. F03 基线对照与给 F07 的结论

### 6.1 F05 批次 1 ↔ F03 18 场景/36 行映射（一致）

- 映射清单：`docs/nav/evidence/NAV-F03/F04_batch_audit/F03_batch1_F07_retest_map.csv`（D 审计产出）。
- 本线核对：F05 批次 1 的 26 条 P1 路由中，18 个 F03 场景（V11–V15、V30、V33、V35、V37–V46）确实由本次改动文件覆盖（同一组件/同一文件），对应 **36 行**（每场景 1440×900、1920×1080）：
  - 13 可见场景 26 行（V11/V12/V13/V14/V30/V35/V37/V38/V39/V40/V41/V42/V43）；
  - 5 隐藏场景 10 行（V15/V33/V44/V45/V46，F03 结论「待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核」）。
- 不在 F03 38 行的 8 条批次 1 P1 路由（`/kpi-catalog` V32、`/object-workbench` V34、`/procurement/bindings` V09、`/business-objects/:code` V73、`/research/history`、`/data-quality/reports/compare`、`/data-quality/reports/new`、`/data-quality/rules/batch-create`）与批次 2 5 页（`/home` V02、V25–V27、workbook-review）**不触发 F03 36 行映射**，但 F07 仍须按本报告/F04 口径复测其布局（尤其 V32@1920）。
- F03 改前基线仍为 commit `7484ac38`（`run-results.json` + 38 截图 + 原 filled CSV；复测基线清单 `F04_batch_audit/F03_batch1_baseline_manifest.txt`）。
- **口径声明**：本次 D 独立复测只核布局/模板（唯一 h1/20px/600/单层 24/无页面横滚/表内滚动/V31/V02/workbook/hidden 未变/边界），**不等同 F07 交互复测**；F07 必须对上述 36 行按 `nav-f03-interaction.spec.ts` 重跑交互断言，并对 10 行隐藏项在 F06 R1 业务裁定前保持「待业务裁定」不关闭。

### 6.2 给 F07 的结论与剩余风险

- **结论：F05 批次 1 + 批次 2 独立复测 PASS（可纳入 F07 统一候选复测）；无阻断/高/中缺陷。**
- F07 待做：① F03 36 行交互重跑（同账号同视口；10 行隐藏项保持 F06 R1 待裁定）；② 8 条非 F03 批次 1 P1 + 批次 2 5 页的布局/暗色/英文/窄屏(1024)/返回抽查；③ 五档（含 390）统一候选复测（F05 未做 390，不宣称移动端通过）；④ 暗色 h1 22px 既有规则确认不回归；⑤ V09/隐藏页在 F06 R1 裁定后按裁定口径复核（F05 未改可见性/授权）。
- 剩余风险：① F03 改前基线 commit `7484ac38` 目前仅在 Draft PR #409 分支，主控需确认保留/合并；② F06 R1 未裁定前 12 行隐藏项未关闭；③ 本复测暗色/英文/1024 各抽查 7 路由（非全量 31×3）；④ 英文态数据名仍中文属数据/既有范畴（DEV-17 用户决定保留中文相关口径，非本批引入）。

---

## 7. 证据索引（`docs/nav/evidence/NAV-F03/F05_recheck/`）

| 文件 | 说明 |
|---|---|
| `../F05_recheck.md` | 本复测报告 |
| `D_F05_recheck.json` | D 独立实测原始读数（86 measurement keys：31 路由×2 + V31×2 + `/applications` + 暗色 7 + 英文 7 + 1024 7；tableScroll 7；flowBack；navCheck；consoleErrors） |
| `D_F05_recheck.log` | D 实测逐键输出日志（脱敏，无口令） |
| `audit_summary.json` | 复测汇总：覆盖统计、与 C 83 键对比结果、表内 7 项对比、DB 快照、build/tsc/guard 结果、逐路由摘要 |
| `shots/` | D 独立截图 11 张（6 原横滚页 + V31 列表 + `/home` + workbook/303 + 暗色 `/agents` + 英文 `/features`） |

D 复测栈/清理：临时树 `/tmp/navf05_tree`（从 `b169fb9d` archive 解出，`frontend/node_modules`、`backend/.venv` 软链主仓库）；8075/5225 已停止；临时口令/脚本/日志/临时树已删除；未改 `nav/nav-f05` worktree/分支、未改产品、未合并 PR、未写 5433/生产。
