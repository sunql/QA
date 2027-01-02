# NAV-F04 交接审计（D 线）+ F03 批次 1 改前基线登记

> 审计方：**D 线**（NAV-F03 执行线）｜ 日期：**2027-01-02** ｜ 任务：总控「F04 每批清单经 D 核对」
> 被审计对象：A 线 `nav/nav-f04`（head `52b730d8`，Draft PR **#408**，只读，**未修改/未提交**）
> 审计基线：`origin/main` = `96dbb8e6`（本 worktree `nav/nav-f03`；产品树与 A 一致）
> 本文件与配套文件所在目录：`docs/nav/evidence/NAV-F03/F04_batch_audit/`
> 纪律：只审计与补证；不改产品、不改 A 的分支/worktree、不合并 PR、不代签、不写 5433。

---

## 1. 审计结论摘要

| 项 | 结论 |
|---|---|
| **批次 1（应用与数据）** | **43 路由**（不是 A 文档写的 41）：**26 P1 视觉 — 全部确认转 F05**；**3 仅缺证据 — 不排 F05（待裁定/数据）**；**6 阻塞 — 不排 F05**；**8 已达标 — 复用不改** |
| **批次 2（知识问答）** | **17 路由**：**5 P1 视觉 — 确认转 F05（附约束）**；12 已达标（复用）；0 仅缺证据/阻塞 |
| **批次 3（运维安全系统）** | **21 路由**：**0 P1**；21 已达标（登记复用，F05 无整改任务） |
| **A 证据一致性** | **0 处分类/读数矛盾**：81 路由、88 条浏览器实测（81×1440 + 7×1920）、填报 CSV、分类 JSON、横滚单列、截图 46 张全部互相对上；组件文件 81/81 存在 |
| **D 独立复测** | 本线自起隔离栈（8074/5224，专用库 `qa_metadata_test_navf03`）对 A 的 **88/88 个路由@视口键**独立重测：h1 数/PageHeader 数/字号字重/壳+根 padding/chain/横滚宽/URL **88/88 完全一致（0 差异）** |
| **F03 交叉印证** | 交集 **19/19 场景、38/38 行**与 A `03_f03_intersection.csv` 一致；F03 实测标题/字段/状态与 A 分类无矛盾（18 P1 + 1 仅缺证据） |
| **需修正/退回 A** | **文档修正 1 项**：`NAV-F04.md` §10 批次 1「41 路由」→ 应为 **43 路由**（不影响清单内容，不阻断 F05）；**无 P1 项退回** |
| **无法核实需裁定** | 6 类（见 §5）：V09 存量口径、历史 48 无原始名单、canvas/分栏（`/ontology`、`/lineage`）、V16 空态、动态/数据阻塞 6 项、批次 2 隐藏页约束 |
| **F03 改前基线** | 已归档于 commit **`7484ac38e4fea98f4dcf1cc277e319e166cca2cd`**（分支 `nav/nav-f03`，Draft PR #409）；批次 1 覆盖 18 场景 / **36 行**，清单与哈希见 `F03_batch1_baseline_manifest.txt`；F07 复测映射见 `F03_batch1_F07_retest_map.csv` |
| **F05 开工** | **批次 1、批次 2 经 D 审计通过，可交 F05**（条件见 §8：A 修正 41→43 文档笔误；V09 不改可见性/授权；V45/V46 按 `effectiveInset=72` 一次统一设计；F03 基线引用 commit `7484ac38`） |

---

## 2. 审计范围与方法（只读 + 独立复测）

1. **读取 A 侧证据（只读）**：`.worktrees/nav-f04/docs/nav/evidence/NAV-F04.md`、`NAV-F04/` 下 `F04页面扫描.filled.csv`、`03_classification.json`、`02_browser_measure.json`、`03_scroll_readings.csv`、`03_f03_intersection.csv`、`03_exclusive_files.csv`、`01_*`、`logs/`、`docs/nav/ui/shots/nav-f04/`（46 张）。
2. **文件间一致性核对**（脚本）：分类 summary ↔ details ↔ groupRoutes；CSV ↔ classification ↔ measurement；scroll 单列 ↔ measurement；108 个字段逐路由比对；组件文件存在性；截图文件存在性。
3. **独立最小复测（D 线自起真实栈）**：worktree `nav/nav-f03` 代码（产品树 = `96dbb8e6`）；专用库 `qa_metadata_test_navf03`（同源模板 `q4d04`，alembic 0235）；后端 `127.0.0.1:8074`、前端 `127.0.0.1:5224`；合成 admin（`navf03_admin`，口令仅临时文件，已删）；用与 A 相同的实测口径重跑 A 的 88 个 `路由@视口` 键，输出 `D_F04_recheck.json` / `D_F04_recheck.log`。
4. **F03 交叉印证**：把 A 的 19 场景分类/交集行与本线 F03 基线 `run-results.json`（commit `7484ac38`）逐场景、逐路由、逐分类核对；并使用 F03 实测标题/字段读数核对 A 的页面判读。
5. **静态与历史核对**：按 `style={{ padding: 24|16 }}` 同口径重放 `f15ac59c` 与 `96dbb8e6` 计数；核 `UI-01.md` 是否有逐页名单；核 A 使用的动态对象在专用库是否存在（只读 SELECT，不写库）。

---

## 3. 证据一致性核对结果（A 内部 + D 复测）

### 3.1 A 证据内部一致性（0 矛盾）

| 核对项 | 结果 |
|---|---|
| 分类 summary ↔ details ↔ groupRoutes | 81/81 路由分类一致、无重叠无遗漏；`已达标 41 / 仅缺证据 3 / P1视觉 31 / 待权限（阻塞） 6 / P0 0` = 81 |
| CSV（81 行） ↔ classification ↔ measurement | 路由集合完全一致；问题级别、组件路径、场景、h1 数 0 不一致；分类 measurements 与 02_browser_measure 的 8 个关键字段（h1 数、PageHeader 数、壳/根/累计 padding、scrollWidth/clientWidth/horizontalOverflow）逐路由 0 不一致 |
| 横滚单列（7 行） ↔ measurement | 7/7 数值与标记一致；1440 横滚恰为 6 路由：`/agents`、`/kpi-catalog`、`/features`、`/data-quality`、`/data-quality/rule-params`、`/data-quality/reports`；`/kpi-catalog` 1920 仍横滚 1804/1596 |
| 截图 | 46 张列出的路径全部存在（0 缺失） |
| 组件文件 | 81/81 组件文件在工作树存在（A 与 D worktree 均存在；`Navigate`/RouteElement 除外按路由元素处理） |
| 动态对象/数据前提（专用库只读核对） | `/business-objects/QUOT` 存在（1）；`/documents/workbook-review/303` 存在（1）；`/data-quality/reports/:id` 用 id=2 → `evaluation_report=0` 行（阻塞成立）；`/share/:token` → `evaluation_report_share=0` 行（阻塞成立）；`/research/:id` 用的真实会话 UUID 存在但属于他人（claim 校验失败，阻塞成立） |
| 历史 48 口径复核（D 独立命令） | `UI-01.md:62` 确为「54 处 / 48 文件」且无逐页名单；同正则重放：`f15ac59c` = **50 文件 / 58 处**、`96dbb8e6` = **30 文件 / 34 处** —— 与 A §3 的 50/58、30/34 完全一致；历史 48 与重放差 2/4 属历史约数，无法逐页对应 |

### 3.2 D 独立复测（88/88 一致）

- 范围：A `02_browser_measure.json` 的全部 88 键（81 路由 ×1440×900 + 7 路由 ×1920×1080）。
- 比对字段：`visibleH1Count`、`pageHeaderCount`、可见 h1 的 fontSize/fontWeight/inPageHeader、`shellPaddingLeft/rootPaddingLeft/cumulativePaddingLeft`、`chain[].paddingLeft`、`scrollWidth/clientWidth/horizontalOverflow`、落地 `url`、访问 `requestedUrl`。
- 结果：**88/88 完全一致，0 差异**（`D_F04_recheck.json`）。
- 另比对 `contentLeftDelta/contentAnchor`：87/88 一致；仅 `/home` 因问候语随时间（「早上好/下午好」）与身份名不同，锚点文本不同、数值 48 一致。`headings` 文本差异仅 `/status`、`/ops-dashboard` 两页的动态指标值（时间/实时数据），不涉标题判定。
- 结论：A 的布局读数**可独立复现**，分类依据成立。

### 3.3 F03 交叉印证（19 场景 / 38 行）

- A `03_f03_intersection.csv` 19 行场景集合 = 本线 F03 38 项 19 场景，**19/19 一致**；路由与场景路径一致（含 V45 `/data-quality/generate`、V46 `/data-quality/reports` 重定向型）；每条 F03 行数=2（1440/1920）与 F03 台账 38 行一致；分类：**18 P1视觉 + 1 仅缺证据（V16）**，与 A 分类一致。
- F03 实测标题/字段与 A 判读互相印证：V30 `h2 业务域管理`；V33 `h2 KPI 治理看板`；V37 `h3 本体属性管理`；V38 `h2 本体发现（…）`；V39 `h2 语义发布管理`；V44 `h2 规则配置(结构化)`；V45 `h2 规则生成向导`；V46 `h2 评估报告`；V35 页面含 Card 标题「本地数据初始化」；V11–V14 顶部均为 Card/Title 型标题、无 PageHeader h1（与 A 的 h1=0 一致）。

---

## 4. 批次 1 审计明细（应用与数据，43 路由）

> 逐路由核对表见 `F04_batch_audit/D_F04_audit_rows.csv`（81 行含批次 2/3；`D独立复测一致=是` 全部 81/81）。

### 4.1 确认转 F05 的清单（26 P1 视觉，全部匹配文件/责任线）

责任线统一为：**F05（A 公共层接口/样板 → C 页面）**；公共层 `PageHeader`/`layoutTokens`/i18n 由 A 锁接口后 C 改页。

| # | 路由 | 场景 | 匹配文件（96dbb8e6 存在） | 实测问题（A 读数 = D 复测一致） | 关键读数 |
|---:|---|---|---|---|---|
| 1 | `/admin/feature-rules` | V42 | `frontend/src/pages/AdminFeatureRulesPage.tsx` | 无 h1/无页标题；壳24+页根24=48 双留白 | h1=0；effectiveInset=48；无横滚 |
| 2 | `/agent-orchestrations` | V13 | `frontend/src/pages/AgentOrchestrationPage.tsx` | 无 h1（Card 内 h4 20/600「Agent 编排配置」）；单层 24 | h1=0；24；无横滚 |
| 3 | `/agent-tasks` | V14 | `frontend/src/pages/AgentTaskPage.tsx` | 无 h1（Card 内 h4 20/600「Agent 任务」）；单层 24 | h1=0；24；无横滚 |
| 4 | `/agents` | V11 | `frontend/src/pages/AgentRegistryPage.tsx` | 无 h1；1440 横滚 1185/1116 (+69) | h1=0；24；scroll 1185/1116；1920 1596/1596 |
| 5 | `/agents/run` | V12 | `frontend/src/pages/AgentRuntimePage.tsx` | 无 h1（Card 内 h4 20/600）；单层 24 | h1=0；24；无横滚 |
| 6 | `/business-objects/:code` | V73 | `frontend/src/pages/BusinessObjectPage.tsx` | 详情分支无 h1（h2 21/700）；48；**仅改详情分支，禁回归 V31 列表** | h1=0（/business-objects/QUOT）；48；无横滚；列表 `/business-objects` 已达标 |
| 7 | `/data-domains` | V30 | `frontend/src/pages/DataDomainPage.tsx` | 无 h1（h2 21/700）；48 | h1=0；48；无横滚 |
| 8 | `/data-quality` | V43 | `frontend/src/pages/DataQualityPage.tsx` | 无 h1；48；1440 横滚 1331/1116 (+215) | h1=0；48；scroll 1331/1116；1920 1596/1596 |
| 9 | `/data-quality/generate` | V45 | `frontend/src/pages/DataQualityPage.tsx`（重定向） | 嵌入页；无 h1（h2 21/700）；三层 72；随容器统一设计 | h1=0；cumulative 48 + inner 24 → **effectiveInset=72**；无横滚 |
| 10 | `/data-quality/reports` | V46 | `frontend/src/pages/DataQualityPage.tsx`（重定向） | 嵌入页；无 h1（h2 21/700）；三层 72；1440 横滚 1432/1116 (+316) | h1=0；effectiveInset=72；scroll 1432/1116；1920 1596/1596 |
| 11 | `/data-quality/reports/compare` | —（子路由） | `frontend/src/pages/DataQualityReportComparePage.tsx` | 无 h1（h3「报告对比」）；单层 24 | h1=0；24；无横滚 |
| 12 | `/data-quality/reports/new` | —（子路由） | `frontend/src/pages/DataQualityReportCreatePage.tsx` | 无 h1（h2 21/700）；48 | h1=0；48；无横滚 |
| 13 | `/data-quality/rule-params` | V44 | `frontend/src/pages/DataQualityRuleParamsPage.tsx` | 无 h1（h2 21/700）；48；1440 横滚 1502/1116 (+386) | h1=0；48；scroll 1502/1116；1920 1596/1596 |
| 14 | `/data-quality/rules/batch-create` | —（子路由） | `frontend/src/pages/DataQualityRuleBatchCreatePage.tsx` | 无 h1（h3）；48；保留三段分支 padding 语义 | h1=0；48；无横滚 |
| 15 | `/discovery-review` | V38 | `frontend/src/pages/OntologyDiscoveryPage.tsx` | 无 h1（h2 21/700）；48 | h1=0；48；无横滚 |
| 16 | `/entity-mapping` | V41 | `frontend/src/pages/EntityMappingPage.tsx` | 无 h1/无页标题；单层 24；标题补 i18n 键需公共层协调 | h1=0；24；无横滚 |
| 17 | `/features` | V40 | `frontend/src/pages/FeatureCatalogPage.tsx` | 无 h1；1440 横滚 1326/1116 (+210，操作列右溢) | h1=0；24；scroll 1326/1116；1920 1596/1596 |
| 18 | `/kpi-catalog` | V32 | `frontend/src/pages/KpiCatalogPage.tsx` | 无 h1；单层 24；1440 横滚 1804/1116、1920 1804/1596 | h1=0；24；scroll 1804/1116 与 1804/1596（唯一 1920 仍横滚） |
| 19 | `/kpi-governance` | V33 | `frontend/src/pages/KpiGovernancePage.tsx` | 无 h1（h2 21/700）；单层 24（隐藏项，模板仍可改；不改菜单/授权） | h1=0；24；无横滚 |
| 20 | `/local-import` | V35 | `frontend/src/pages/LocalImportInitPage.tsx` | 无 h1（Card 标题 16/600）；单层 24 | h1=0；24；无横滚 |
| 21 | `/object-workbench` | V34 | `frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx` | 无 h1（h2 21/700）；48 | h1=0；48；无横滚 |
| 22 | `/ontology-properties` | V37 | `frontend/src/pages/OntologyPropertyAdminPage.tsx` | 无 h1（h3）；48 | h1=0；48；无横滚 |
| 23 | `/procurement/bindings` | V09 | `frontend/src/pages/ProcurementBindingsPage.tsx` | 无 h1（父级 h4 20/600 + 页面 h2 21/700 真实重复）；壳24+工作区块24=48 | h1=0；effectiveInset=48；无横滚（1920 亦无）；**按存量可见口径，待 V09 裁定但可整改模板** |
| 24 | `/research` | V15 | `frontend/src/pages/research/ResearchListPage.tsx` | 无 h1（h4 20/600）；24+16=40（隐藏项，模板仍可改） | h1=0；40；无横滚 |
| 25 | `/research/history` | —（子路由） | `frontend/src/pages/research/ResearchHistoryPage.tsx` | 无 h1（h4 20/600 位于返回行）；24+16=40 | h1=0；effectiveInset=40；无横滚 |
| 26 | `/semantic-release` | V39 | `frontend/src/pages/SemanticReleasePage.tsx` | 无 h1（h2 21/700）；48 | h1=0；48；无横滚 |

**F05 批次 1 注意**：
- `DataQualityPage.tsx` 一文件承载 V43 容器 + V45/V46 嵌入页 ⇒ 须一次统一设计（去壳+根+Tabs 内层 72、PageHeader、表格 `scroll.x`），不另开文件。
- `BusinessObjectPage.tsx` 同文件含已达标列表 `/business-objects`（V31）与 P1 详情 `/business-objects/:code`（V73）⇒ 只改详情分支，禁回归 V31。
- `/kpi-governance`（V33）与 `/research`（V15）为存量隐藏页/隐藏场景：**F05 只改页面模板，不改 `menu_config.visible`/授权**（隐藏口径属 F06/D09）。
- 公共层（`PageHeader.tsx`、`pageHeader.module.css`、`theme/layoutTokens.ts`、`theme/navSampleScope.ts`、i18n）由 A 锁接口后 C 改页；共享层任何变更应走 F05 自定回归面（含 F03 碰触行）。
- `ProcurementChasePage.tsx`（V07）归 **F02 独占**，不在本清单、F05 不改。

### 4.2 仅缺证据 / 待裁定（3，不排 F05）

| 路由 | 场景 | A 实测（D 复测一致） | D 审计结论 |
|---|---|---|---|
| `/ontology` | V36/V74 | h1=0；Title level=4 → h4「业务语义管理」20/600；壳0+页根24=24；无横滚 | **不排 F05**；canvas/分栏是否要求 PageHeader/唯一 h1 待 D 口径裁定（建议沿用 UI-01 canvas 例外登记，D04 V36 已通过） |
| `/lineage` | V47 | h1=0；canvas 模式；Card 标题「数据血缘」16/600；壳0+页根16=16；无横滚 | **不排 F05**；同上待 canvas 口径裁定（D04 V47 已通过） |
| `/research/compare` | V16 | h1=0；空态「暂无可对比的报告」；单层 24；无横滚 | **不排 F05**；空态无真实对比数据；与 F03 V16 待 F06/数据一致，补真实对比数据后补证 |

### 4.3 待权限（阻塞）（6，不排 F05）

| 路由 | 场景 | 阻塞原因（D 复核） | 解除条件 / 责任 |
|---|---|---|---|
| `/procurement/rfq` | V08 存量隐藏 | 采购工作区 `outOfScope`（隐藏叶不在 admin 有效叶）；遮罩下仍见父级 h4 + h2 + 48 | F06 权限裁定后补测；B/F06 |
| `/procurement/knowledge` | V10 存量隐藏 | 同上 | 同上 |
| `/data-quality/reports/:id` | 动态子路由 | `evaluation_report=0` 行；id=2 报「评估报告不存在」 | 提供真实评估报告对象后复测；D/C 数据 |
| `/data-quality/reports/share/:token` | 动态子路由 | `evaluation_report_share=0` 行；无真实 token → 「共享链接无效或已过期」 | 提供真实已分享 token；D/C 数据 |
| `/research/:id` | 动态子路由 | 真实会话 UUID 存在但归属他人，claim 校验报「研究会话不存在」 | 权限/数据拥有人确认后复测；B/C |
| `/research/:id/report` | 动态子路由 | 同 `/research/:id` | 同上 |

### 4.4 已达标（8，复用不改）

`/admin/ai-applications`、`/applications`、`/business-objects`、`/procurement`（重定向 → `/procurement/copilot`）、`/procurement/agents`、`/procurement/chase`（**V07 属 F02 独占，1440/1920 布局达标但不入 F05**）、`/procurement/copilot`、`/procurement/pending-delivery`。
- D 复核：8 项 h1=1、20px/600、PageHeader、单层 24（`/procurement` 与 copilot 为 chat 模式 0/0 + 自有 24），无横滚；88 键复测一致。

---

## 5. 批次 2（知识问答，17 路由）与批次 3（运维安全，21 路由）审计

### 5.1 批次 2（17 = 5 P1 + 12 已达标）— 顺带核对通过

**5 P1 视觉（确认转 F05，附约束）**：

| # | 路由 | 场景 | 匹配文件 | 实测问题（A = D 复测一致） | 约束/责任 |
|---:|---|---|---|---|---|
| 1 | `/home` | V02 | `frontend/src/pages/HomeDashboardPage.tsx` | h1=1 20/600 但**非 PageHeader**（自定义问候）；壳24+页根24=48 双留白 | F05 只去页根外层 24；**必须保持 V02 指标卡与 h1=1 20/600**；若改 PageHeader 标题/问候并存口径需 D/主控确认 |
| 2 | `/admin/wiki-conflicts` | V25 隐藏 | `frontend/src/pages/AdminWikiConflictsPage.tsx` | 无 h1（h2 21/700）；48 | 只改模板，**不得恢复隐藏菜单/改授权**（隐藏口径 F06/D09） |
| 3 | `/admin/wiki-suggestions` | V26 隐藏 | `frontend/src/pages/AdminWikiSuggestionsPage.tsx` | 无 h1（h2 21/700）；48 | 同上 |
| 4 | `/admin/wiki-coverage` | V27 隐藏 | `frontend/src/pages/AdminWikiCoveragePage.tsx` | 无 h1（h2 21/700）；48 | 同上 |
| 5 | `/documents/workbook-review/:catalogId` | 动态（真实 catalogId=303） | `frontend/src/pages/WorkInstructionReviewPage.tsx` | 无 h1；48；保留版式告警与复核操作 | 改后以真实 catalogId=303 复测（1440/1920 + 告警态） |

- 12 已达标路由集合与 A 文档一致（`/admin/document-relations-review`、`/admin/wiki-categories`、`/admin/wiki-graph`、`/admin/wiki-import`、`/admin/wiki-links`、`/admin/wiki-pages`、`/chat`、`/contract-clauses`、`/documents`、`/preview`、`/retrieval-evals`、`/wiki-chat`）；h1=1 20/600 PageHeader、无横滚（`/admin/wiki-graph`、`/chat`、`/wiki-chat` 为 canvas/chat 模式 0+24）。D 复测一致。
- 本批无 F03 38 项交集（V02/V25–V27/workbook 不在 38 行），无需 F03 改前基线；改后由 F07 统一候选回归。
- 备注：`/admin/wiki-import` A 观察到的 SECRET_KEY Fernet toast 属环境配置项，不是布局缺陷；正式/F07 环境应注入合法 `SECRET_KEY`（A 已记 §12）。

### 5.2 批次 3（21 = 0 P1 + 21 已达标）— 登记即可

- 21 路由集合与分类 `批次 3（运维安全系统）` **21/21 一致**，全部已达标（唯一 h1 20/600 PageHeader；单层 24 或 canvas 0/0；无横滚）；D 复测 88 键中涉及本批全部一致。
- **F05 无整改任务**；仅登记为 F05 回归边界（`REUSE` 行不改，隐藏 `ops-dashboard`/`change-password` 保持隐藏）。

---

## 6. 需修正 / 退回 A 的项

### 6.1 必须修正（A 文档层，1 项，不阻断 F05 清单内容）

| # | 位置 | 问题 | 修正 | 影响 |
|---:|---|---|---|---|
| 1 | `.worktrees/nav-f04/docs/nav/evidence/NAV-F04.md` §10「供 F05 批次 1（应用与数据）」范围行 | 写「**41 路由**：P1 26 / 仅缺证据 3 / 阻塞 6 / 已达标 8」，但 26+3+6+8 = **43**；A 自己的 `03_classification.json` 中 `f05Batch=批次 1（应用与数据）` 实际也是 **43** 条；且 43+17+21=81 与总分母一致 | 将「41 路由」改为「**43 路由**」（仅文字修正，不动清单） | 无 P1/分类变更；F05 按 43 路由范围与 26 P1 清单执行 |

> 其余 A 证据内部一致性 0 矛盾，无 P1 项退回；`NAV-F04` 可保留 Draft PR #408。

### 6.2 建议澄清（非退回，不阻断）

1. `03_classification.json` / CSV 对 V45/V46 记「累计 72 三层」，其中 `measurements.cumulativePaddingLeft=48`（壳24+Tabs根24），而 `effectiveInset=contentLeftDelta=72`（含 tab 内容页根 24）。二者均真实、A 文档 §5.2/CSV 已写三层；建议 F05 交接统一以 `effectiveInset`（V45/V46=72、V09=48）作为「实际内容左内缩」，避免误用 `cumulativePaddingLeft`。
2. `/research/history` 的 `contentLeftDelta=130`（锚点为返回行 h4「历史会话」，受左侧返回按钮影响），实际边距判定用 `effectiveInset=40`（壳24+页根16）与 chain 一致；A 文档按 40 记录正确，仅属读数锚点噪声，无需改分类。
3. A 在 `03_classification.json` 对 `/procurement/bindings` 记 `menuHidden=true`（来源于 `menu-map`），与文档「按存量可见实测」的说明并存；建议在 F05 交接单显式保留「V09 按存量可见、不改可见性」备注（见 §7）。

---

## 7. 无法核实需裁定项（D 审计意见）

| # | 事项 | 现状（已核实） | D 审计意见 | 归口 |
|---:|---|---|---|---|
| 1 | **V09 `/procurement/bindings` 存量口径** | 实测可见可渲染（admin），P1 成立；`menu-map` 标 hidden 但克隆库 `visible=true` | **附条件确认可转 F05**（模板整改）；F05 不得改 `menu_config.visible`/授权，亦不得因隐藏口径变化影响验收；可见性差单列 `DRIFT-Q4D02-02` 同族，待 **F06/D09** 裁定。若后续裁定 V09 应隐藏，页面模板整改仍有效但验收需按隐藏口径复测 | F06/D09 |
| 2 | **历史 48 无法逐页对应** | `UI-01.md:62` 仅存约数 48 文件/54 处，无逐页名单；D 同口径重放 `f15ac59c`=50/58、`96dbb8e6`=30/34（与 A 一致） | **无法逐页对合，登记「无法对应数量」**，不凑数；以当前 81 路由实测为唯一分母；历史 48 仅作背景引用。需主控/D09 确认该登记口径（不阻断 F05） | D/主控（D09） |
| 3 | **canvas/分栏 `h1`/PageHeader 口径：`/ontology`（V36/V74）、`/lineage`（V47）** | canvas/分栏自有滚动；h1=0，分别 h4 20/600 / Card 16/600；单层 24/16；D04 原判通过 | **不排 F05 本批**，维持「仅缺证据/待口径」；D 建议沿用 UI-01「canvas 可分栏/自有滚动」例外、不强制 PageHeader h1（登记模板例外即可）；如 D09 要求统一，再单列 F05 后续批次并补改前基线 | D/D09 |
| 4 | **V16 `/research/compare` 空态** | 无真实对比报告（合成 admin 无自有研究会话）；空态无标题、单层24、无横滚；F03 亦记待 F06 | **不排 F05**；需真实对比数据/或 F06 裁定对比页授权口径后补证；F03 两行保持待 F06 不关闭 | D/F06 |
| 5 | **动态/数据阻塞 6 项** | `/procurement/rfq`(V08) `/knowledge`(V10) 隐藏 outOfScope；report `:id`/`share/:token` 库内 0 行；research `:id`/`:id/report` claim 失败 | **不排 F05**；分别为 F06 权限与 D/C 真实数据前置；解除后补测再决定是否排入后续批次 | F06/B、D/C |
| 6 | **批次 2 隐藏页 V25/V26/V27 与 `/home` V02** | V25–27 存量隐藏（admin 直达可测，P1 成立）；`/home` V02 为已通过页，h1 自定义非 PageHeader + 48 | **可转 F05（附约束）**：隐藏页只改模板不改可见性；`/home` 只去双留白且必须保持 V02 既有 h1=1 20/600 与指标卡回归；若主控决定隐藏页不投入整改，可批准范围裁剪并写明范围/依据/责任人/风险/到期/复测 | 主控/D09 |

---

## 8. F03 改前基线登记（F05 批次 1 开工前）

### 8.1 登记声明

- **基线 commit**：`7484ac38e4fea98f4dcf1cc277e319e166cca2cd`（分支 `nav/nav-f03`，Draft PR **#409**；F03 收尾提交，**先于 F05 开工**）。
- **归档内容**：`docs/nav/evidence/NAV-F03/run-results.json`（38 行逐项 steps/assertions/urls/readings/notes）+ `shots/`（38 张 PNG）+ `F03交互38项.filled.csv` + `run.log`/`exit-code.txt` + `NAV-F03.md`。
- **哈希清单**：`F04_batch_audit/F03_batch1_baseline_manifest.txt`（含上述文件与 38 张截图的 SHA-256 与大小，基线 commit 全 SHA）。
- 本审计提交仅**新增** `docs/nav/evidence/NAV-F03/F04_*` 与 `F04_batch_audit/` 文件，**不修改**上述 F03 基线文件（manifest 中的哈希在审计提交后仍成立）。

### 8.2 批次 1 覆盖的 F03 场景（18 场景 / 36 行）

批次 1 的 F05 整改范围碰触 **18 个 F03 场景**（每场景 2 视口，共 **36 行**）：

- **13 个可见场景（26 行，F03 结论=通过）**：V11、V12、V13、V14、V30、V35、V37、V38、V39、V40、V41、V42、V43。
- **5 个隐藏场景（10 行，F03 结论=待 F06）**：V15（`/research`）、V33（`/kpi-governance`）、V44（`/data-quality/rule-params`）、V45（`/data-quality/generate`）、V46（`/data-quality/reports`）— F05 仍可改页面模板，但正向授权/可见性待 F06 裁定，F07 复测时保持「待 F06」标记直到 F06 矩阵落地。

### 8.3 F05 批次 1 → F03 待 F07 复测行映射

逐行映射文件：**`docs/nav/evidence/NAV-F03/F04_batch_audit/F03_batch1_F07_retest_map.csv`**（38 行 = F03 全 38 行）。

| 场景 | F03 行 | 对应 F05 批次 1 路由/文件 | F05 碰触 | F07 必须重跑 |
|---|---|---|---|---|
| V11 / V12 / V13 / V14 | 各 2 行（共 8） | `/agents`、`/agents/run`、`/agent-orchestrations`、`/agent-tasks`（对应 4 个 Agent 页面） | 是（P1） | **是（8 行）** |
| V15 | 2 行（待 F06） | `/research`（ResearchListPage.tsx） | 是（P1） | **是（2 行）**，结论持续标注待 F06 |
| V30 | 2 行 | `/data-domains`（DataDomainPage.tsx） | 是 | **是（2 行）** |
| V33 | 2 行（待 F06） | `/kpi-governance`（KpiGovernancePage.tsx） | 是 | **是（2 行）**，待 F06 |
| V35 | 2 行 | `/local-import`（LocalImportInitPage.tsx） | 是 | **是（2 行）** |
| V37 / V38 / V39 | 各 2 行（共 6） | `/ontology-properties`、`/discovery-review`、`/semantic-release` | 是 | **是（6 行）** |
| V40 / V41 / V42 | 各 2 行（共 6） | `/features`、`/entity-mapping`、`/admin/feature-rules` | 是 | **是（6 行）** |
| V43 / V44 / V45 / V46 | 各 2 行（共 8） | `/data-quality`（含 V45/V46 嵌入页同文件 `DataQualityPage.tsx`）、`/data-quality/rule-params` | 是（V44=V45=V46 中 V44 隐藏待 F06） | **是（8 行）** |
| **小计** | **36 行** | 18 场景 | — | **36 行必须 F07 重跑** |
| V16 | 2 行（待 F06，仅缺证据） | `/research/compare`（不在 F05 批次 1 整改/仅缺证据） | 否 | **否**（F03 待 F06/数据；不因 F05 批次 1 触发） |

补充说明：
1. **非 F03 38 项的批次 1 P1 路由（8 条）**：`/kpi-catalog`（V32）、`/object-workbench`（V34）、`/procurement/bindings`（V09）、`/business-objects/:code`（V73）、`/research/history`、`/data-quality/reports/compare`、`/data-quality/reports/new`、`/data-quality/rules/batch-create`。这些不在 F03 38 行台账中，**不走 F03/F07 的 38 行复测映射**，但 F05 改后仍须由 **F07 按 F04 复测口径**（1440/1920，尤其 V32 1920、V11/V40/V43/V44/V46 横滚）复核；若 F07 把 F04 范围并入统一候选复测，则一并覆盖。
2. **公共层变更**：若 F05 触碰共享层（`PageHeader`/i18n/layoutTokens），F07 除上述 36 行外还须按 F05 计划执行共享层回归；映射 CSV 中「F07必须重跑」以路由碰触为直接依据。
3. **基线可用性风险**：commit `7484ac38` 目前仅在 `nav/nav-f03`（PR #409 Draft），尚未合入 `main`；F05/F07 引用证据时须以该 commit（或 PR #409 合并后的等价提交）为准；**请主控在开 F05 前确认 PR #409 保留或合并，避免分支清理导致基线不可达**。

---

## 9. 审计证据索引

目录：`docs/nav/evidence/NAV-F03/F04_batch_audit/`

| 文件 | 说明 |
|---|---|
| `../F04_batch_audit.md` | 本审计报告 |
| `D_F04_audit_rows.csv` | 81 路由逐行审计表（批次/分类/组件/关键实测/D 独立复测一致/结论/责任线） |
| `D_F04_recheck.json` | D 线独立复测原始读数（88 键，与 A `02_browser_measure.json` 同口径） |
| `D_F04_recheck.log` | D 复测逐键输出日志（脱敏，无口令） |
| `F03_batch1_baseline_manifest.txt` | F03 改前基线（commit `7484ac38`）文件/截图 SHA-256 清单 |
| `F03_batch1_F07_retest_map.csv` | F05 批次 1 → F03 待 F07 复测行逐行映射（38 行，其中 36 行碰触必须重跑） |

被审计（只读引用，未改动）：`.worktrees/nav-f04/docs/nav/evidence/NAV-F04.md`、`NAV-F04/*`、`docs/nav/ui/shots/nav-f04/`。

D 复测环境：隔离库 `qa_metadata_test_navf03`（5434）、后端 8074 / 前端 5224（worktree `nav/nav-f03`，产品树 `96dbb8e6`）；合成 admin 口令经临时文件注入、已删除；复测后已停止进程并清理临时文件；**未写 5433/生产、未改 A worktree/branch、未改产品代码**。

---

## 10. 剩余风险与 F05 开工条件

**F05 开工条件（已满足/待确认）**：
1. ✅ 批次 1 26 P1 + 批次 2 5 P1 经 D 逐条核对与独立复测确认；批次 3 0 P1 登记。
2. ⚠️ A 修正 `NAV-F04.md` §10 批次 1「41 路由」→「43 路由」（文档笔误；不阻断清单，建议 F05 开工前/同步修正）。
3. ⚠️ F03 改前基线引用 commit `7484ac38`（PR #409 Draft）— 请主控确认 PR 保留/合并后再开 F05/F07 引用。
4. ⚠️ V09 不改可见性/授权；V25–V27 只改模板；V33/V15/V44/V45/V46 隐藏项 F05 只改模板、不改菜单权限（正向授权待 F06）。

**剩余风险**：
- `/ontology`、`/lineage` 的 canvas 口径与历史 48 对账需 D09/主控确认；未裁定前不进入 F05 整改（不影响批次 1 已确认清单）。
- V16 空态与动态阻塞 6 项仍需真实数据/权限解除后补证据；F06 矩阵未出前，12 行 F03 隐藏项保持「待 F06」不关闭。
- F04 仅布局测量，不能外推交互/暗色/英文/窄屏通过；F05 改后必须由 F07 重跑 F03 36 行（+ F04 8 条非 F03 P1 路由的布局复测 + 暗色/英文/窄屏/返回状态）。
- 批次 2 `/home`（V02）已为通过页，F05 改动若触及问候/指标卡需回归 V02 既有证据与 h1=1 20px/600。
