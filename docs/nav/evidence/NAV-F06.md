# NAV-F06 · 隐藏菜单与真实授权裁定（先补证及裁定）｜ Harness V1.3

> 状态：**BLOCKED（补证与第一版权限矩阵已交付；口径差待业务裁定 + 4 项「已授权但 403」不匹配 + API 层未授权读取观察项，本包不代签）** ｜ 日期：2027-01-02
> B 线执行代理 ｜ 分支：`nav/nav-f01-f06` ｜ worktree：`.worktrees/nav-f01-f06`
> 基线：`origin/main = 96dbb8e6` ｜ 本包证据基线提交 `b74c5e08`（仅新增 `docs/nav/evidence/**`）
> 隔离环境：后端 `127.0.0.1:8072`（worktree 代码）｜前端 `127.0.0.1:5222`｜专用库 `5434 / qa_metadata_test_navf06`（`TEMPLATE qa_metadata_test_q4d04`；alembic 0235；125 菜单行；7 角色；24 存量用户 + 9 合成用户 = 33）
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F06_隐藏菜单与真实授权裁定.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 纪律：**未改产品代码/菜单数据/权限口径**；5433 零写入；未放权换截图；口令仅存本机临时文件（600），不入库/不入证据/不入日志，用毕删除；本包未代签任何裁定。

## 0. 范围与分类

| 分类 | 内容 |
|---|---|
| 复用 | `docs/nav/menu-map.json`（68 码 / 7 中心 / 34 分组 / 隐藏 7 / 投影 3 / 退役 3）；D04 `06_投影与停用项复核.filled.csv`（3 投影 + 3 退役）；D02 `baseline.md` & `verification.md`（存量 17 有效隐藏 / 51 有效叶 / `DRIFT-Q4D02-02`）；`docs/nav/evidence/UI-V14-FULLSITE.md`、`UI-V14.md`、`UI-06.md`（既有身份口径与缺陷登记 C04 C5 / C07）；`docs/nav/ui/coverage.json`（V01–V76 ↔ 码/路径） |
| 仅补证 | 固定版本/租户/开关/身份；设计隐藏集合（7）vs 存量授权脱敏快照（17）双向差集/交集/原因；四身份（全权/业务/技术/无权）+ 双视角/po_chase/po_design/hidden_grant/revoke 的导航叶、页面入口、深链、真实 API 响应；3 投影与 3 退役映射核对；撤权刷新；填报 `F06权限差异.filled.csv` 副本 |
| 确需代码修改 | 本轮**不改**。已确认的不匹配/缺口只登记缺陷编号与最小修复建议（§6），另包修复后按 F07 同版本复测 |
| 阻塞 / 待业务裁定 | `DRIFT-Q4D02-02` 12 码口径差（11 存量隐藏 + 1 反向可见 V09）待业务裁定（D09）；4 项「已授叶但接口 403」待业务裁定并另包修复；API 层未按菜单授权校验（观察/候选缺陷）待业务/安全裁定。本包不代签 |

## 1. 固定版本、租户、开关与身份（脱敏）

完整快照：`docs/nav/evidence/NAV-F06/env-snapshot.json`（`codeSha`、`baselineOriginMain`、`flags`、参考文件 SHA-256 前缀、身份授码集合）。

| 项 | 值 |
|---|---|
| 代码版本 | worktree HEAD `b74c5e08…`（仅证据骨架）；`origin/main = 96dbb8e6…`；参照元数据哈希前缀：`menu-map.json 0f701f77`、`nav_config_v1.json 7b4d42fd`、D04 06 表 `cef53ef1`、D02 baseline `85737fdf`、UI-V14-FULLSITE `87cfcf7e`、coverage.json `10b32086` |
| 租户 | `default`（全部身份） |
| 后端开关 | `ENABLE_NAV_CENTERS=true`；`ENABLE_AI_APPLICATIONS/ENABLE_AI_APP_DESIGNER/ENABLE_AGENT_ORCHESTRATION/ENABLE_SEMANTIC_RELEASE/ENABLE_WORKFLOW/ENABLE_KNOWLEDGE_*/ENABLE_OBJECT_KNOWLEDGE/ENABLE_ONTOLOGY_*/ENABLE_ANSWER_SAMPLES/ENABLE_CHAT_ANALYSIS/ENABLE_GOV_QUALITY_SCAN/ENABLE_OPEN_API_DOMAIN_PORT/ENABLE_OPS_METRICS/ENABLE_SEMANTIC_REGISTRY_*=true`；`AUTH_MODE=real`；`RATE_LIMIT_ENABLED=false`；向量同步三开关 `false`（同 D04 隔离栈配方） |
| 数据库指纹 | `qa_metadata_test_navf06`（0235）：`menu_config` 125 行（71 item = 68 规范码 + 3 退役；7 center；34 group；13 旧根）；`visible=false` 22 行；`roles` 7（`admin`、`user`、`procurement_business`、`legal_contract`、`security_permission`、`data_semantics`、`session_product`）；`organizations` 7；`users` 33（24 存量克隆 + 9 合成） |
| 写入边界 | 仅在专用库新增 9 个合成用户与直授行、撤权演练 1 行删+复原；**menu_config / 角色 / 存量用户 / 5433 零写入** |

**合成身份（仅本专用库；口令随机且未落库/未入证据）**

| 身份 | 角色 | 直授 | 定位 | 实测导航（中心/唯一叶/utility/投影行） | 默认落地 |
|---|---|---|---|---|---|
| `navf06_admin` | admin | 0 | 全权（admin 旁路，仍受 visible/开关约束） | 7 / 50 / `item.home` / 3 | `/home` |
| `navf06_biz` | user | 4（业务侧：`dataDomains,businessObjects,kpiCatalog,objectWorkbench`） | 仅业务视角 | 1（center.data: business）/ 4 / 0 / 0 | `/data-domains` |
| `navf06_tech` | user | 7（技术侧：`localImport,discoveryReview,semanticRelease,features,entityMapping,lineage,dataQuality`） | 仅技术视角 | 1（center.data: technical）/ 7 / 0 / 0 | `/local-import` |
| `navf06_none` | user | 0 | 无权（已认证、零授权） | 0 / 0 / 0 / 0（`centers=[] utilities=[]`） | `/home`（页面 `center-empty`「暂无授权菜单」） |
| `navf06_dual` | user | 14（业务 4 + 技术 7 + home + ontology/ontologyProperties） | 双视角（S4 补充） | 1（business+technical）/ 13 / `item.home` / 3 | `/home` |
| `navf06_po_chase` | user | 1（`item.procurementChase`） | 仅催货（V07） | 1 / 1 / 0 / 0 | `/procurement/chase` |
| `navf06_po_design` | user | 1（`item.aiApplications`） | 仅设计（V03） | 1 / 1 / 0 / 0 | `/admin/ai-applications` |
| `navf06_hidden_grant` | user | 21（17 存量隐藏 + 3 退役 + `procurementBindings`） | 隐藏/授权优先关系对照 | 1 / 1（仅 `item.procurementBindings`）/ 0 / 0 | `/procurement/bindings` |
| `navf06_revoke` | user | 3（`chat,businessObjects,kpiCatalog`） | 撤权刷新 | 2 / 3 / 0 / 0；撤权后 2（仅 `chat,kpiCatalog`） | `/chat` |

> 业务/技术/无权直授集合沿用 C04（`q4c04_setup.py`）口径以保持与 `UI-V14.md` 可对照；`dual`、`po_chase`、`po_design`、`hidden_grant`、`revoke` 为本包在专用库新增。存量授权脱敏快照见 `permission-grant-snapshot.json`（14 个存量主体：5 组织 + 9 用户；**7 个主体在隐藏/退役码上留有余留授权**，如 ORG:1 含 `wikiImport/wikiPages/wikiConflicts/wikiCoverage/wikiSuggestions/changePassword` + 退役 2 码，ORG:3 含 `dataQualityGenerate/Report/RuleParams`——证明「隐藏不静默丢弃已有授权」，与 NAV-04 口径一致，但不等于隐藏码可进导航，见 §2）。

## 2. 设计隐藏集合（7）vs 存量授权脱敏快照（17）：双向差集/交集/原因

**先固定口径**（否则数字会混）：
- **设计基线隐藏 7**：`menu-map.json.hiddenSummary.baselineEffectiveHidden`，68 个规范码中自身 `visible=false` 的 7 个（0 祖先隐藏）。**3 退役墓碑**（`supplier360/supplierRisk/reports`）单列，不在 68 码内。
- **存量有效隐藏 17**：专用库（克隆 5433 存量）`menu_config` 中 68 个规范码里「自身或任一祖先 `visible=false`」的码数（本库自身隐藏，无祖先隐藏）。**不要把 22 与 17 混写**：`visible=false` 共 22 行 = 17 规范隐藏码 + 3 退役墓碑 + 2 个无子项的旧分区（`section.analytics`、`section.research`）；有效隐藏 `item.*` 行共 20（17 规范 + 3 退役）。
- 存量 admin 导航：`50` 唯一中心叶 + `item.home` utility = **51 可见入口**；`50` 为 68 规范码减去 17 隐藏（51）再减去 utility home（50）；不存在隐藏码泄漏到导航/警告中（警告 13 条均为旧根 `OUTSIDE_CENTER`）。

**集合运算（18 个规范码并集）**

| 量 | 码数 | 说明 |
|---|---:|---|
| 设计隐藏 `D` | 7 | 见下 |
| 存量隐藏 `S` | 17 | 见下 |
| 交集 `D∩S` | **6** | `changePassword`、`procurementKnowledge`、`procurementRfq`、`wikiConflicts`、`wikiCoverage`、`wikiSuggestions` |
| 仅设计隐藏 `D−S` | **1** | `item.procurementBindings`（V09）：设计 hidden、存量 `visible=true` ⇒ **反向可见** |
| 仅存量隐藏 `S−D` | **11** | `dataQualityGenerate`(V45)、`dataQualityReport`(V46)、`dataQualityRuleParams`(V44)、`kpiGovernance`(V33)、`opsDashboard`(V61)、`researchCompare`(V16)、`researchSession`(V15)、`retrievalEval`(V24)、`wikiGraph`(V22)、`wikiImport`(V28)、`wikiPages`(V18) |
| 并集 `D∪S` | 18 | 68 规范码中 18 个至少一方隐藏 |
| 对称差 `D△S` | 12 | 1 + 11 |
| 退役墓碑（双方隐藏，另列） | 3 | `item.supplier360`、`item.supplierRisk`、`item.reports` |

> **为什么「7 与 17 的差 ≠ 差集」**：`17 − 7 = 10`，但 7 与 17 有 **6 个重叠**（交集），所以真正只在存量隐藏的有 **11** 个、只在设计隐藏的有 **1** 个；集合运算必须 `|S−D|=11`、`|D−S|=1`，不能拿 10 当差集。逐码明细：`docs/nav/evidence/NAV-F06/hidden-diff.csv`（21 行 = 18 规范并集 + 3 退役）与 `hidden-diff.json`。
>
> **逐码表（7 项设计隐藏 ∪ 17 项存量隐藏 ∪ 3 退役；`hidden-diff.csv` 原样）**
>
> |菜单码|V场景|名称|路径|设计基线|存量|分类|
> |---|---|---|---|---|---|---|
> |item.changePassword|V68|修改密码|/change-password|hidden|hidden|交集（设计隐藏 ∧ 存量隐藏，6 个）|
> |item.dataQualityGenerate|V45|质量生成|/data-quality/generate|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.dataQualityReport|V46|质量报告|/data-quality/reports|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.dataQualityRuleParams|V44|规则参数|/data-quality/rule-params|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.kpiGovernance|V33|指标治理|/kpi-governance|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.opsDashboard|V61|运行看板|/ops-dashboard|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.procurementBindings|V09|采购源绑定|/procurement/bindings|hidden|visible|设计隐藏 ∧ 存量可见（反向可见，1 个）|
> |item.procurementKnowledge|V10|采购知识检索|/procurement/knowledge|hidden|hidden|交集（设计隐藏 ∧ 存量隐藏，6 个）|
> |item.procurementRfq|V08|询价草稿|/procurement/rfq|hidden|hidden|交集（设计隐藏 ∧ 存量隐藏，6 个）|
> |item.reports|—|—|—|hidden|hidden|退役墓碑（设计下线+存量 visible=false；不计入 68 码，3 个）|
> |item.researchCompare|V16|研究对比|/research/compare|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.researchSession|V15|研究分析|/research|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.retrievalEval|V24|检索评估|/retrieval-evals|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.supplier360|—|—|—|hidden|hidden|退役墓碑（设计下线+存量 visible=false；不计入 68 码，3 个）|
> |item.supplierRisk|—|—|—|hidden|hidden|退役墓碑（设计下线+存量 visible=false；不计入 68 码，3 个）|
> |item.wikiConflicts|V25|冲突检测|/admin/wiki-conflicts|hidden|hidden|交集（设计隐藏 ∧ 存量隐藏，6 个）|
> |item.wikiCoverage|V27|覆盖度看板|/admin/wiki-coverage|hidden|hidden|交集（设计隐藏 ∧ 存量隐藏，6 个）|
> |item.wikiGraph|V22|知识图谱|/admin/wiki-graph|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.wikiImport|V28|知识导入|/admin/wiki-import|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.wikiPages|V18|知识条目|/admin/wiki-pages|visible|hidden|设计可见 ∧ 存量隐藏（增量隐藏，11 个）|
> |item.wikiSuggestions|V26|结构化建议|/admin/wiki-suggestions|hidden|hidden|交集（设计隐藏 ∧ 存量隐藏，6 个）|
>
> 原因（既有记录，非本包新造）：`DRIFT-Q4D02-02`（D02 baseline §5.3 / UI-V14-FULLSITE §4.3/§10 D04-C5）：设计基线 `hidden` 是 seed 默认口径（7）；存量库为历史 seed/人工调整后的现场值（17）；本包只读克隆核对，未改任何 `menu_config.visible`，未放开/恢复任何隐藏菜单。**11 个增量隐藏 + V09 反向可见如何统一（按存量口径豁免或对齐基线）须业务负责人裁定（本包不代签）。**

**逐项结论（优先项 + 集合分类，证据：`nav-probe.json` / `ui-probe.json` / `page-probe-matrix.csv` / `shots/`）**

| 码（V） | 设计/存量 | 导航（admin / biz / tech / none / hidden_grant） | 深链与页面（实测） | 真实 API（管理员 vs 非管理员） | 分类/裁定 |
|---|---|---|---|---|---|
| `item.researchSession`（V15） | visible / hidden | 全 ✗（hidden_grant 直授亦不入导航） | 直达 `/research`：admin/biz/tech 渲染（无高亮）；none 空态 | `/datasources:200`、`/models:200`（多身份） | 存量口径差，**待业务裁定** |
| `item.researchCompare`（V16） | visible / hidden | 全 ✗ | 直达 `/research/compare` 渲染（无高亮）；none 空态 | 无业务 API | 存量口径差，**待业务裁定** |
| `item.kpiGovernance`（V33） | visible / hidden | 全 ✗ | 直达 `/kpi-governance`：admin 渲染且 `/admin/kpi/governance-summary:200`；biz/tech/po_* 渲染+提示「仅管理员可见治理看板…」；none 空态 | admin 200；非 admin 直接调用该 API **403** | 存量口径差 + 管理面 admin-only，**待业务裁定** |
| `item.dataQualityRuleParams`（V44） | visible / hidden | 全 ✗ | 直达 `/data-quality/rule-params` admin/biz/tech 渲染；none 空态 | `/dq-rule-params/rules:200`（admin 与无授权身份均 200 → 见 OBS-05） | 存量口径差，**待业务裁定** |
| `item.dataQualityGenerate`（V45） | visible / hidden | 全 ✗ | 直达 → `/data-quality?tab=generate` 渲染；none 空态 | `/ontology/classes:200` | 存量口径差，**待业务裁定** |
| `item.dataQualityReport`（V46） | visible / hidden | 全 ✗ | 直达 → `/data-quality?tab=reports` 渲染；none 空态 | `/data-quality/reports:200`（admin/biz/tech/直调 none 200） | 存量口径差，**待业务裁定** |
| `item.procurementBindings`（V09） | hidden / **visible** | admin ✓；hidden_grant ✓（直授后进导航）；biz/tech/none/po_chase/po_design ✗ | admin 直达渲染 `/procurement-bindings:200`；hidden_grant 直达渲染但 **403**（「绑定加载失败 ×2」「暂无数据」）；po_chase 直达 403 提示不在采购授权范围；biz/tech/none 只有壳调用 | admin `GET /procurement-bindings:200 list(10)`；`/procurement-bindings/effective:200 list(8)`（所有登录用户，含 none）；非 admin 管理视图 `/procurement-bindings` **403**（`需要 admin 角色`） | 存量口径差（反向可见）+ **DEF-NAVF06-04**（已授叶仍 403）；**待业务裁定** |
| 交集 6 码（V08/V10/V25/V26/V27/V68） | hidden / hidden | 全 ✗（含 hidden_grant；直授不使其进导航） | 直达页渲染/无高亮或跳转（`/change-password` 等）；none 空态 | 各页业务接口多为 200（见 `page-probe-matrix.csv`）；`/change-password` 仅壳调用 | 设计=存量一致隐藏；引用既有口径（menu-map + D02），无需新裁定 |
| 退役 3（`/supplier-360`、`/supplier-risk`、`/reports`） | 下线 / `visible=false` 墓碑 | 全 ✗ | 直达无路由 → 回落该身份默认落地（admin `/home`；biz `/data-domains`；tech `/local-import`；po_chase `/procurement/chase`；po_design `/admin/ai-applications`；hidden_grant `/procurement/bindings`；none `/home` 空态） | 无业务 API（只触发默认落地页接口）；行/授权保留（ORG:1 等仍有退役码授权引用） | 引用既有决定（menu-map retired + D04 06 表）；保留墓碑/禁止 DELETE |

**隐藏优先于授权（实测）**：`navf06_hidden_grant` 显式直授 17 存量隐藏规范码 + 3 退役 + `procurementBindings` 共 21 码，`GET /menu-config/navigation` 只返回 **1** 个叶 `item.procurementBindings`（因存量 `visible=true`）；其余 20 个（17 个存量隐藏规范码 + 3 个退役墓碑）均被 `visible` 链过滤。即：**隐藏/停用状态 > 授权**（与 `menu_visibility.py` §判定规则一致）；但「页面路由与接口是否鉴权」另见 §5 OBS-05。

**3 投影 + 3 退役映射（保留，未改）**（来源：D04 `06_投影与停用项复核.filled.csv`，sha 前缀 `cef53ef1`）

| 类型 | 标识 / 码 | 目标/路径 | 复核结论（本包） |
|---|---|---|---|
| 投影 | `item.ontologyProperties#business-property` | `/ontology?tab=property` | 非物理节点（`canonical=false, aliasOf=item.ontologyProperties`）；复用 `item.ontologyProperties/item.ontology` 授权；在 admin 与 dual 导航快照各出现 1 行；不计新授权 |
| 投影 | `item.ontology#business-semantics` | `/ontology?tab=class` | 复用 `item.ontology` 授权；`canonical=false`；admin/dual 快照可见 |
| 投影 | `item.ontology#business-relation` | `/ontology?tab=semanticRelation` | 复用 `item.ontology` 授权；`canonical=false`；admin/dual 快照可见 |
| 退役 | `item.supplier360` / `item.supplierRisk` / `item.reports` | `/supplier-360`、`/supplier-risk`、`/reports` | 墓碑行 `visible=false` 保留、未 DELETE；不在任何身份导航；前端无路由（直达回落默认落地）；已有授权引用保留（见 `permission-grant-snapshot.json`） |

> 导航叶行数核对：admin `53 叶行 = 50 唯一规范叶 + 3 投影行`，+ utility `item.home`；dual `16 = 13 唯一 + 3 投影`；biz/tech/po_chase/po_design/hidden_grant/none 无投影行（无 `ontology*` 叶）。`06_投影与停用项复核.filled.csv` 为既有交付，本包只引用未覆盖。

## 3. 四身份权限矩阵（第一版，供 F03 使用）

**产物**：`docs/nav/evidence/NAV-F06/nav-visibility-matrix.csv`（71 码 × 8 身份导航可见性）、`f03-permission-matrix.csv`（F03 的 19 场景 × 四身份：导航/深链/API 速查）、`page-probe-matrix.csv`（46 目标 × 4 核心身份 + 27 目标 × 4 优先/补充身份 = 292 条深链/页面/接口记录）、`api-probe-matrix.csv`（9 身份 × 11 个直接 API 探针）、`targeted-api-probes.json`（8 身份 × 18 个缺陷定向探针）、截图 `shots/`（20 张 + 撤权 2 张）。

**结论摘要（按身份）**
- **全权 admin**：7 中心 / 50 唯一叶 + home utility + 3 投影；各可见页正常渲染、主导航高亮；隐藏/退役码不显示，直达隐藏页可渲染但不高亮，退役路径回落 `/home`；管理/设计/催货等 admin-only 接口 200。
- **业务 biz**：仅 `center.data`（perspective=`business`）4 叶：V30 `/data-domains`、V31 `/business-objects`、V32 `/kpi-catalog`、V34 `/object-workbench`；落地 `/data-domains`；其他页面深链仍渲染（无高亮），无菜单入口；`/business-objects` 列表为只读且返回空（对象授权 scope 生效）；V30 调 `/organizations/tree` 403（见 OBS-06）。
- **技术 tech**：仅 `center.data`（perspective=`technical`）7 叶：V35/V38/V39/V40/V41/V43/V47；落地 `/local-import`；其中 **V39 `/semantic-release` 已授叶但 `/semantic/releases` 403**（DEF-NAVF06-03）；其余技术叶页面/接口 200；未授权页面深链仍渲染但无高亮。
- **无权 none**：`centers=[] utilities=[]`，落地 `/home` 显示 `center-empty`「暂无授权菜单」；所有深链均停在空态（不误高亮、不回落静态菜单）；但**网络层仍会发出/直调部分业务读接口并返回 200**（见 §5 OBS-05）。
- **po_chase / po_design**：导航各仅 1 叶且落地其页；**V07 `/procurement/chase/drafts` 403**、**V03 `/ai-applications` 403 + 页面红色提示「无权访问应用管理（需要管理员权限）」**（DEF-01/02）。
- **hidden_grant**：仅 V09 进导航；落地 `/procurement/bindings`，但管理台接口 403（DEF-04），隐藏其余 20 码不入导航。
- **dual**：`business+technical` 双视角、13 唯一叶 + home + 3 投影，落地 `/home`（D5：管理员/双视角默认 business）。

**F03 19 场景权限矩阵（真实接口实测；✓/✗=导航叶可见；空态=无权 `center-empty`；渲染=页面可渲染；接口为实测 HTTP 状态）**

|场景|路径|菜单码|存量隐藏|全权 admin|业务 biz|技术 tech|无权 none|
|---|---|---|---|---|---|---|---|
|V11|/agents|item.agents|否|导航✓ 渲染；/agents/options:200; /agents:200|导航✗ 渲染；/agents/options:200; /agents:200|导航✗ 渲染；/agents/options:200; /agents:200|导航✗ 空态；/agents/options:200; /agents:200|
|V12|/agents/run|item.agentRuntime|否|导航✓ 渲染；/agents:200|导航✗ 渲染；/agents:200|导航✗ 渲染；/agents:200|导航✗ 空态；/agents:200|
|V13|/agent-orchestrations|item.agentOrchestration|否|导航✓ 渲染；/agents:200; /agent-orchestrations/tool-options:200; /agent-orchestrations:200|导航✗ 渲染；/agents:200; /agent-orchestrations/tool-options:200; /agent-orchestrations:200|导航✗ 渲染；/agents:200; /agent-orchestrations/tool-options:200; /agent-orchestrations:200|导航✗ 空态；/agents:200; /agent-orchestrations/tool-options:200; /agent-orchestrations:200|
|V14|/agent-tasks|item.agentTasks|否|导航✓ 渲染；/agent-orchestrations:200|导航✗ 渲染；/agent-orchestrations:200|导航✗ 渲染；/agent-orchestrations:200|导航✗ 空态；/agent-orchestrations:200|
|V15|/research|item.researchSession|是|导航✗ 渲染；/datasources:200; /models:200|导航✗ 渲染；/datasources:200; /models:200|导航✗ 渲染；/datasources:200; /models:200|导航✗ 空态；/datasources:200; /models:200|
|V16|/research/compare|item.researchCompare|是|导航✗ 渲染；无业务API|导航✗ 渲染；无业务API|导航✗ 渲染；无业务API|导航✗ 空态；无业务API|
|V30|/data-domains|item.dataDomains|否|导航✓ 渲染；/data-domains:200|导航✓ 渲染；/data-domains:200；/organizations/tree:403|导航✗ 渲染；/data-domains:200|导航✗ 空态；/data-domains:200|
|V33|/kpi-governance|item.kpiGovernance|是|导航✗ 渲染；/admin/kpi/governance-summary:200|导航✗ 渲染；无业务API（提示仅管理员）|导航✗ 渲染；无业务API（提示仅管理员）|导航✗ 空态；无业务API|
|V35|/local-import|item.localImport|否|导航✓ 渲染；/datasources:200|导航✗ 渲染；/datasources:200|导航✓ 渲染；/datasources:200|导航✗ 空态；/datasources:200|
|V37|/ontology-properties|item.ontologyProperties|否|导航✓ 渲染；/ontology/properties:200|导航✗ 渲染；/ontology/properties:200|导航✗ 渲染；/ontology/properties:200|导航✗ 空态；/ontology/properties:200|
|V38|/discovery-review|item.discoveryReview|否|导航✓ 渲染；/ontology-discovery/sources:200|导航✗ 渲染；/ontology-discovery/sources:200|导航✓ 渲染；/ontology-discovery/sources:200|导航✗ 空态；/ontology-discovery/sources:200|
|V39|/semantic-release|item.semanticRelease|否|导航✓ 渲染；/semantic/releases:200|导航✗ 渲染+requestFailed/forbidden403；/semantic/releases:403|导航✓ 渲染+requestFailed/forbidden403；/semantic/releases:403|导航✗ 空态；/semantic/releases:403|
|V40|/features|item.features|否|导航✓ 渲染；/features:200|导航✗ 渲染；/features:200|导航✓ 渲染；/features:200|导航✗ 空态；/features:200|
|V41|/entity-mapping|item.entityMapping|否|导航✓ 渲染；/entity-mappings:200|导航✗ 渲染；/entity-mappings:200|导航✓ 渲染；/entity-mappings:200|导航✗ 空态；/entity-mappings:200|
|V42|/admin/feature-rules|item.adminFeatureRules|否|导航✓ 渲染；/feature-rules:200|导航✗ 渲染；/feature-rules:200|导航✗ 渲染；/feature-rules:200|导航✗ 空态；/feature-rules:200|
|V43|/data-quality|item.dataQuality|否|导航✓ 渲染；/data-quality/rules/options:200; /data-quality/rules:200|导航✗ 渲染；/data-quality/rules/options:200; /data-quality/rules:200|导航✓ 渲染；/data-quality/rules/options:200; /data-quality/rules:200|导航✗ 空态；/data-quality/rules/options:200; /data-quality/rules:200|
|V44|/data-quality/rule-params|item.dataQualityRuleParams|是|导航✗ 渲染；/dq-rule-params/rules:200|导航✗ 渲染；/dq-rule-params/rules:200|导航✗ 渲染；/dq-rule-params/rules:200|导航✗ 空态；/dq-rule-params/rules:200|
|V45|/data-quality/generate|item.dataQualityGenerate|是|导航✗ →/data-quality?tab=generate 渲染；/ontology/classes:200|导航✗ →/data-quality?tab=generate 渲染；/ontology/classes:200|导航✗ →/data-quality?tab=generate 渲染；/ontology/classes:200|导航✗ →/data-quality?tab=generate 空态；/ontology/classes:200|
|V46|/data-quality/reports|item.dataQualityReport|是|导航✗ →/data-quality?tab=reports 渲染；/data-quality/reports:200|导航✗ →/data-quality?tab=reports 渲染；/data-quality/reports:200|导航✗ →/data-quality?tab=reports 渲染；/data-quality/reports:200|导航✗ →/data-quality?tab=reports 空态；无业务API|

> 说明：
> 1. F03 的 19 场景中仅 **V15/V16/V33/V44/V45/V46 六个存量隐藏**在全部身份都无导航入口；其余为可见菜单（但 biz/tech 只在各自授权叶出现入口）。
> 2. **深链渲染 ≠ 导航授权**：前端未按导航叶做路由守卫，未授权/隐藏路由仍可直开渲染（`activeLeafCode=null`，不误高亮），与契约 D8 一致；但页面业务接口是否拒绝另见 §5。
> 3. 页面 `notFound`/`requestFailed` 标志按页面文本启发式判定（如 V41 文本含「404」字样但有 `/entity-mappings:200` 与页面渲染；V24 因 `/ops-feedback/*:403` 显示失败）、完整原始记录见 `ui-probe.json`。
> 4. 全部 292 条探测含 10 次浏览器 `pageerror`（未采集详情；非矩阵判定依据，记剩余风险 R5）。

## 4. po_chase / po_design / 撤权刷新专项

- **po_design（V03）**：直授 `item.aiApplications` → 导航 1 叶、落地 `/admin/ai-applications`、叶高亮；页面渲染 h1「AI 应用管理」但同时红色提示「无权访问应用管理（需要管理员权限）」、toast「需要管理员权限 ×4」；`GET /ai-applications` 与 `/ai-applications/designer/catalog` 均 **403**（`requireAdmin`/`requireAdminUser`）。证据：`nav-probe.json#identities.navf06_po_design`、`ui-probe.json` V03、`shots/navf06_po_design_V03.png`、`targeted-api-probes.json`。→ **DEF-NAVF06-01（已授权但 403；既有 C04 C5/C07 缺口，非本轮引入）**。
- **po_chase（V07）**：直授 `item.procurementChase` → 导航 1 叶、落地 `/procurement/chase`、页面 h1「催货管理」；`GET /procurement/chase/drafts` **403**（`PERMISSION_DENIED 需要 admin 角色`），页面 `requestFailed/forbidden403`。证据：`shots/navf06_po_chase_V07.png`、`targeted-api-probes.json`。→ **DEF-NAVF06-02（既有 C07 闸门）**。
- **撤权刷新（同一 JWT、无重登）**：`navf06_revoke` 初始 `[chat, businessObjects, kpiCatalog]`；专用库删除 `item.businessObjects` 直授后，同一 token 再取 `/menu-config/navigation` → `[chat, kpiCatalog]`（旧接口 `/menu-config` 同步）；`GET /business-objects` → `200 list(0)`；浏览器 reload（同会话）：导航接口响应由 `[businessObjects, chat, kpiCatalog]` 变为 `[chat, kpiCatalog]`，DOM 二级导航由含 `item.businessObjects` 变为无该项（`navItems=[]`，当前 `/business-objects` 直链高亮空；页面 h1 仍渲染但对象列表按授权为空），随后复原授权。证据：`revocation.json`、`revocation-ui.json`、`shots/revoke_before.png`、`shots/revoke_after.png`。结论：**撤权即时生效（服务端判定+前端刷新后一致）**；直链高亮清空符合 D8。

## 5. 分类判定：隐藏 / 禁用 / 投影 / 退役 / 合法 403 / 误拒 / API 边界

| 类别 | 实例（证据） | 判定 |
|---|---|---|
| **隐藏（设计=存量）** | 6 码交集（V08/V10/V25/V26/V27/V68） | 不进导航；直授亦不进导航（hidden_grant）；引用既有口径 |
| **存量隐藏（设计可见）** | 11 码（V15/V16/V18/V22/V24/V28/V33/V44/V45/V46/V61） | 按存量口径隐藏；**待业务裁定**（DRIFT-Q4D02-02） |
| **反向可见** | `item.procurementBindings`（V09） | 设计隐藏/存量可见，admin 与直授者进导航；**待业务裁定** + DEF-04 |
| **投影** | 3 条（见 §2） | 复用原叶授权、不新增授权、不复制物理节点；admin/dual 快照各 3 行；无隐藏差异 |
| **退役** | 3 墓碑 | 无路由、无导航、直达回落默认落地；行/授权保留；引用既有决定 |
| **禁用 / 开关** | flag：`item.aiApplications`（`ENABLE_AI_APPLICATIONS=true`）、Agent 编排 2 码（`ENABLE_AGENT_ORCHESTRATION=true`）均开启；无记录因 flag 被排除 | 开关已开，不影响本次结论 |
| **合法 403** | `/ai-applications` 对 biz/tech/none、`/procurement/chase/drafts` 对无权者、`/ops-dashboard/summary`（V61 admin-only 页面提示「需要管理员权限」）、`/admin/kpi/governance-summary`（V33 提示「仅管理员可见」）、`/menu-config/admin`（仅 admin 可访问审计 API）、`/organizations/tree`（非 admin）、`/ops-feedback/*`（V24 提示失败） | 未授权身份的拒绝按 fail-closed 属**合法**；但其中「已授叶者仍 403」见 DEF 项 |
| **误拒（已授权但 403）** | DEF-NAVF06-01（V03 po_design）、DEF-NAVF06-02（V07 po_chase）、DEF-NAVF06-03（V39 tech 已授 `item.semanticRelease`）、DEF-NAVF06-04（V09 hidden_grant 已授 `item.procurementBindings`） | **阻断项**（合法授权不可达）；待业务裁定 + 另包最小修复后复测 |
| **页面越权直达** | 未授权/隐藏路由直链渲染（无高亮），且部分页面接口 200（见 OBS-05） | 与 D8「直达高亮空」一致；但 API 边界见 OBS-05 |
| **解除授权/刷新** | `navf06_revoke` 撤权即时生效（§4） | 通过 |

**观察/候选缺陷（不代签，只登记 + 最小修复建议）**

| 编号 | 事项 | 证据 | 最小修复建议（不改代码，仅建议） | 责任/裁定 |
|---|---|---|---|---|
| DEF-NAVF06-01 | V03 设计面：已授 `item.aiApplications` 的非 admin 仍 403（设计面 API `requireAdmin`） | `targeted-api-probes.json#navf06_po_design`；`shots/navf06_po_design_V03.png`；UI-V14.md:174（既有 C04 C5） | 二选一并由业务定：① 读接口（`GET /ai-applications` 等）改为「admin 或有效叶 `item.aiApplications`」判定；或 ② 明确设计面仅 admin，禁止向非 admin 授予该叶（前端授权树/后端校验限制）。写面维持 admin | 业务裁定（D09）+ 另包最小修复 |
| DEF-NAVF06-02 | V07 催货：已授 `item.procurementChase` 的非 admin 访问 `/procurement/chase/drafts` 仍 403（`requireAdmin`） | `targeted-api-probes.json#navf06_po_chase`；UI-V14.md:101/175（既有 C07） | 同 DEF-01：读接口按有效叶放行或撤回非 admin 授叶；写面保持受限 | 业务裁定 + 另包 |
| DEF-NAVF06-03 | V39 语义发布：技术身份已授 `item.semanticRelease` 仍 403（`semantic_releases` 整组 `requireAdmin`，main.py:976 注释称治理元数据不对普通用户开放） | `targeted-api-probes.json#navf06_tech`；`ui-probe.json` V39；`shots` 未拍但页面提示 requestFailed | 二选一：① 若该叶允许非 admin，则在 router 依赖处改为按有效叶/角色判定；② 若设计为 admin-only，则该叶不应授予非 admin（授权树按角色限制/明确文档） | 业务裁定 + 另包 |
| DEF-NAVF06-04 | V09 采购源绑定：反向可见且 non-admin 直授仍 403（管理台 `GET /procurement-bindings` `requireAdmin`；`/procurement-bindings/effective` 才是登录可见） | `targeted-api-probes.json#navf06_hidden_grant`；`shots/navf06_hidden_grant_V09.png`（绑定加载失败×2） | 与 V09 口径差一并裁定：若按设计隐藏则把存量行 `visible=false`（保授权/收藏）；若保留可见则页面改用 `GET /procurement-bindings/effective` 读路径或对叶持有人放行只读 | 业务裁定（D09）+ 另包 |
| OBS-NAVF06-05（候选缺陷，需安全/业务裁定） | **API 层未按菜单授权校验**：零授权身份 `navf06_none` 直接调用 `GET /data-domains`(200 list 5)、`/kpi-catalog`(200 list 12)、`/lineage/edges`(200 list 109)、`/ontology/canvas/tree`(200)、`/data-quality/rules`(200 list 6)、`/dq-rule-params/rules`(200 list 6)、`/data-quality/reports`(200 rows)、`/wiki/pages`(200 rows)、`/procurement-bindings/effective`(200 list 8) 等均返回数据；`/business-objects` 已正确返回 list(0)（对象 scope fail-closed）；`/ai-applications`、`/procurement/chase/drafts`、`/ops-dashboard/summary`、`/admin/kpi/governance-summary`、`/menu-config/admin` 正确 403 | `targeted-api-probes.json#navf06_none`；`api-probe-matrix.csv`；`ui-probe.json`（none 顶栏空态但网络仍发出部分 200） | 若「菜单授权 = 接口授权边界」：新增共享依赖（如 `requireMenuLeaf(code)`，内部走 `resolveVisibleMenuCodes`/有效叶集，admin 旁路、隐藏/未授 403），挂到上述只读路由；若这些元数据经业务/安全确认对登录用户开放，则在 contract 明确「菜单授权仅管导航，接口另有边界」并登记豁免。**属于既有架构面，非 NAV 本批引入** | 业务/安全裁定（D09）；若判缺陷则另包最小修复 |
| OBS-NAVF06-06 | V30 biz：已授 `item.dataDomains` 但页面调用 `/organizations/tree` 403（组织树未对被授叶业务身份开放） | `ui-probe.json` V30 biz；`targeted-api-probes.json`（未列 org tree 于定向探针，页面网络已捕获） | 评估 `/organizations/tree` 是否需要「有效叶 `item.dataDomains` 只读」或页面按 403 降级 | 业务裁定（低优） |
| OBS-NAVF06-07 | 浏览器探测 292 次出现 10 次 `pageerror`（未采集消息详情；不影响导航/接口矩阵结论） | `ui-probe.json` `consoleErrorCount=10` | 如需闭合：另跑一次带错误栈的浏览器采集并归因（预计与未授权页面渲染/StrictMode 有关） | 后续 UI 包 / F07 复测 |
| 合法/口径确认 | 主页导航响应 `warnings` 仅 13 条旧根 `OUTSIDE_CENTER`（`section.analytics`、`section.research` 等），未泄漏隐藏 item 码；admin 旁路仍受 visible/flag 约束（51 可见入口；20 隐藏 item 行不在导航） | `nav-probe.json` 各身份 warnings | 通过（fail-closed 不泄漏） | — |

## 6. 填报的差异签认单（`F06权限差异.filled.csv` 副本）

- 副本路径：`docs/nav/evidence/NAV-F06/F06权限差异.filled.csv`（**不覆盖** `docs/1230/…/台账/F06权限差异.csv` 原件）；95 行 = 21 隐藏/退役码 × 4 核心身份（84）+ V03/V07 ×（4 核心身份 + 授权身份）（10）+ V09 × hidden_grant（1）。
- 列映射：`菜单码(含V)`｜`设计值`｜`存量值`｜`角色`｜`接口叶(页面业务API实测)`｜`页面入口(导航可见/不在导航)`｜`深链响应(直达/重定向/空态/提示/高亮)`｜`授权依据`｜`预期`｜`原因`｜`裁定人及时间`｜`复测`｜`证据`。
- 裁定人栏规则：**本包不代签**；既有明确依据的（交集 6 码、退役 3 码、未授权合法拒绝）写引用来源与日期；口径差与缺陷项一律写「待业务裁定（D09；…本包不代签）」。

## 7. 验证命令与退出码

| 命令 | 退出码 | 结果 |
|---|---|---|
| `git fetch origin main`；`git rev-parse origin/main` | 0 | `96dbb8e6…` |
| `git grep -nE 'DRIFT-Q4D02-02\|po_chase\|po_design' -- docs/nav/evidence` | 0 | 命中既有 UI-V14-FULLSITE / UI-V14 及本包文件（原文见 `NAV-F06/raw/verification.txt`） |
| `git ls-files '*投影与停用*'` | 0 | 仅 `Harness/changes/2027-01-01-q4-d04-full-site-regression/evidence/06_投影与停用项复核.filled.csv`（1 行） |
| `git diff --check` | 0 | 无输出 |
| `backend/.venv/bin/python -I docs/nav/evidence/NAV-F06/tools/navf06_setup.py` | 0 | 9 合成身份就绪（navf06 库 0235 / menu 125 / hidden 22） |
| `backend/.venv/bin/python -I docs/nav/evidence/NAV-F06/tools/navf06_probe.py` | 0 | 9 身份导航快照 + 11×9 API 探针 + 隐藏差集（7/17/6/1/11） |
| `node docs/nav/evidence/NAV-F06/tools/navf06_ui_probe.mjs` | 0 | 292 条页面/深链/API 记录 + 20 截图 + `consoleErrorCount=10` |
| `backend/.venv/bin/python -I docs/nav/evidence/NAV-F06/tools/navf06_revoke_probe.py` | 0 | 撤权判定 `verdict=true`（3→2 码；`/business-objects list(0)`；复原 1 行） |
| `node docs/nav/evidence/NAV-F06/tools/navf06_revoke_ui_probe.mjs` | 0 | 浏览器刷新判定 `verdict=true`（DOM 与导航接口同步移除 `item.businessObjects`） |
| `backend/.venv/bin/python -I docs/nav/evidence/NAV-F06/tools/navf06_report_build.py` | 0 | 生成三矩阵 + `F06权限差异.filled.csv`（95 行） |
| 定向 API 探针（`targeted-api-probes.json` 生成） | 0 | 8 身份 × 18 端点状态（DEF 证据） |
| `docker exec qa-pg-a1 psql … qa_metadata_test_navf06` 快照 | 0 | `menu_rows=125, visible_false=22, item_rows=71, centers=7, groups=34, roles=7, users=33, alembic=0235` |

> 入口起停：后端 `uvicorn 127.0.0.1:8072`（worktree 代码，`DATABASE_URL=…qa_metadata_test_navf06`、`ENABLE_NAV_CENTERS=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、向量同步关闭）；前端 `vite 127.0.0.1:5222`（`VITE_API_BASE_URL=http://127.0.0.1:8072/api/v1`）；用毕停止进程并删除 `/tmp/navf06_pw`。

## 8. 待业务裁定清单（交 D09 差异签认）

| # | 待裁定项 | 范围 | 建议/选项 | 责任 |
|---|---|---|---|---|
| R1 | 存量隐藏口径差（DRIFT-Q4D02-02） | 11 码：V15/V16/V18/V22/V24/V28/V33/V44/V45/V46/V61 | 选项 A：按存量口径豁免（维持隐藏，更新基线表口径）；选项 B：把存量行 `visible` 对齐设计 seed（涉及恢复/放开菜单，须业务批准 + 影响授权/收藏核对）。本包未改菜单 | 业务负责人（D09） |
| R2 | 反向可见 V09 | `item.procurementBindings` | 选项 A：按设计隐藏（存量置 `visible=false`，保授权/收藏）；选项 B：接受存量可见并修 DEF-04 使被授者可达（用 effective 读路径/叶判定） | 业务负责人（D09） |
| R3 | DEF-01/02/03/04（已授叶仍 403） | V03 po_design、V07 po_chase、V39 tech、V09 hidden_grant | 每项二选一：按有效叶放行只读 API，或明确 admin-only 且禁止对非 admin 授予该叶；另包最小修复后 F07 同版本复测 | 业务负责人（D09）+ B 线修复包 |
| R4 | API 层「菜单授权 vs 接口授权」边界（OBS-05） | 多个读接口对零授权登录用户返回 200 数据 | 若口径要求菜单授权同时约束接口：另包加统一 `requireMenuLeaf` 依赖并按接口清单修复；若接受仅导航约束：在 contract 明确并签豁免 | 业务/安全负责人（D09）+ B 线修复包 |
| R5 | OBS-06 / OBS-07 | V30 组织树 403；10 次 pageerror | 评估是否纳入后续 UI/接口包与 F07 复测 | D09 / F07 |

## 9. 复测与剩余风险

- **复测条件**：① R1/R2 由业务裁定并写入签认单；② R3/R4 若判缺陷，另包最小修复后按 F07 统一候选同 SHA 重跑本包 4 个脚本（`navf06_probe.py`、`navf06_ui_probe.py`、`navf06_revoke_probe.py`、`navf06_revoke_ui_probe.py`）与 `report_build`；③ 复测必须固定同一版本/租户/开关/身份并覆盖四身份 + 优先项。
- **剩余风险**：R1 合成业务/技术/无权身份使用直授，未必覆盖存量组织/角色混合授权（存量组织授权包含隐藏码，本包只做快照未逐一登录验证）；R2 页面业务接口未在浏览器里对每个码展开完整 CRUD/写面（本包聚焦读路径与导航；写面仍受各自 `requireAdmin`/权限守卫）；R3 前端无导航级路由守卫是既有行为，深链可渲染页面（无高亮），与 API 层缺口叠加时需按 OBS-05 一并裁定；R4 存量真实用户口令不在授权范围，未登录其账号，仅凭专用库快照与合成身份取证（无批准不写/不测 → 不伪造）；R5 10 次 pageerror 未归因（OBS-07）。
- **边界确认**：未写 5433；未改产品代码/CI/菜单数据；未改历史证据；未代签；未合并 PR、未推 main；证据已脱敏（无口令/无 token/无个人姓名）。
