# UI-02 · B 线管理页说明排查台账（系统管理 / 安全 / 配置运维）

- 任务：NAV UI 专项 V1.2 · UI-02（P0；C 负责业务页面，B 负责管理页面）
- 工作树：`.worktrees/ui-05`（分支 `nav/ui-05`）
- 基线 SHA：`f15ac59cf9c82810e3272626efc7effc1f82ce5c`（= `origin/main`）
- 日期：2026-12-29
- 本轮状态：**只读排查，未改代码、未改 i18n 文件**；本文件供 C 线（UI-02 公共帮助组件）与后续 B 线实现使用。

---

## 1. 范围与口径

### 1.1 B 线管理页范围（按 `docs/nav/menu-map.json` 的 `targetCenter`）

系统管理（`center.system`）、安全（`center.security`）、配置运维（`center.ops`）三中心共 21 个授权叶：

| 中心 | 页面 | 路由 | 页面文件 |
|---|---|---|---|
| 配置运维 | 流程定义 | `/workflow/definitions` | `pages/WorkflowDefinitionsPage.tsx` |
| 配置运维 | 流程实例 | `/workflow` | `pages/WorkflowInstancesPage.tsx` |
| 配置运维 | 流程审批 | `/workflow/approvals` | `pages/WorkflowApprovalsPage.tsx` |
| 配置运维 | 数据源管理 | `/datasource` | `pages/DatasourcePage.tsx` |
| 配置运维 | 字典管理 | `/dictionaries` | `pages/DictionaryConfigPage.tsx` |
| 配置运维 | 系统参数 | `/admin/system-config` | `pages/AdminSystemConfigPage.tsx` |
| 配置运维 | 模型管理 | `/models` | `pages/ModelConfigPage.tsx` |
| 配置运维 | Embedding 服务管理 | `/embeddings` | `pages/EmbeddingProvidersPage.tsx` |
| 配置运维 | 工具管理 | `/admin/tools` | `pages/AdminToolsPage.tsx` |
| 配置运维 | Neo4j 图库 | `/graph` | `pages/Neo4jGraphPage.tsx` |
| 配置运维 | Milvus 向量库 | `/vectors` | `pages/MilvusVectorsPage.tsx` |
| 配置运维 | 服务状态 | `/status` | `pages/ServiceStatusPage.tsx` |
| 配置运维 | 用量看板 | `/usage` | `pages/UsagePage.tsx` |
| 配置运维 | 运行看板 | `/ops-dashboard` | `pages/OpsDashboardPage.tsx` |
| 安全 | 审计安全 | `/admin/audit` | `pages/AdminAuditPage.tsx` |
| 系统管理 | 组织管理 | `/admin/organizations` | `pages/AdminOrganizationsPage.tsx` |
| 系统管理 | 用户管理 | `/admin/users` | `pages/AdminUsersPage.tsx` |
| 系统管理 | 角色管理 | `/admin/roles` | `pages/AdminRolesPage.tsx` |
| 系统管理 | 菜单管理 | `/admin/menus` | `pages/AdminMenusPage.tsx` |
| 系统管理 | 个人信息 | `/profile` | `pages/ProfilePage.tsx` |
| 系统管理 | 修改密码（隐藏） | `/change-password` | `pages/ChangePasswordPage.tsx` |

B 线页面实际引用的共享组件（一并纳入台账）：`components/ops/OpsFeedbackPanel.tsx`、`OpsMetricsPanel.tsx`、`ServiceHealthBoard.tsx`（及 `OpsToolbar`/`OpsOverviewCards`/`OpsQueueCard`/`OpsTimingCard`）、`components/rbac/MenuGrantModal.tsx`、`MenuTree.tsx`、`OrganizationTree.tsx`、`components/datasource/TableAclPanel.tsx`、`VisibleRolesSelect.tsx`、`components/localImport/ImportWizard.tsx`（与本地导入页共享，见 §9）。

> 非 B 线：`AdminFeatureRulesPage`（数据中心/C）、`AdminWiki*`（企业知识/C）、`DocumentsPage`（企业知识/C）、`LocalImportInitPage`（数据/C）、`RoutingMetricsPage`（未挂路由的遗留页/C 或退役）。本台账只在 §9 全量 grep 清单中列出归属。

### 1.2 分类口径（UI-02 §3）

| 代码 | 类别 | 处置 |
|---|---|---|
| **M** | 常驻教程 / 用途 / 类比 / 四步操作（面向解释「这页/这弹窗做什么、怎么做」） | 移入帮助（帮助入口默认关闭，按需打开 Drawer） |
| **K** | 危险操作 / 权限不足 / 数据错误 / 未发布 / 执行后果 / 必填规则 / 恢复方式 | 必须留在操作附近（不得依赖打开帮助才看到） |
| **S** | 混合说明（同时含 M 与 K） | 先拆分：M 部分移入帮助，K 部分留在操作附近；禁止整块隐藏 |
| **N** | 短操作提示 / 字段格式 / 列头释义（非长篇教程，且属操作上下文） | 保留在原位（不新增帮助按钮） |
| **无** | 页面/组件未发现长篇说明 | 无须变更；**不新增空帮助按钮** |

### 1.3 核对命令

```bash
git grep -nE "Intro|<Alert|guideTitle" -- frontend/src/pages frontend/src/components   # 297 行，按文件汇总见 §9
```

说明：正则 `Intro` 会误命中 `Introspect*`（如 `DatasourcePage` 的 `startIntrospectJob`/`getIntrospectJob`/`handleIntrospect` 等 15 处均为内省相关标识符，非 UI 说明组件）。真正的 Intro 组件：`BusinessObjectIntro.tsx`、`discovery/modelingIntro.tsx`、`ObjectWorkbenchIntro.tsx`（均属 C 线）。分类以逐页读取源码 + `zh-CN.ts` 实际文案为准。

---

## 2. B 线说明分类台账（46 条）

> 「文件:行」为基线 SHA 行号；「类别」见 §1.2；「处置」= 迁移 / 保留 / 拆分 / 无须变更。

| # | 页面 / 组件 | 文件:行 | i18n key（原文摘要） | 类别 | 处置 | 原因 |
|---:|---|---|---|---|---|---|
| 1 | AdminMenusPage | `pages/AdminMenusPage.tsx:565-571` | `nav04.menus.guideTitle` + `guideDesc`（"本页用途与操作步骤"；中心→分组→页面 + ①②③操作 + 改动后果/删除禁止/旧根说明） | S | 拆分 | 前半为用途与操作步骤→移至帮助；后半「改动只影响导航与授权入口，不删除已有授权或收藏；含子项/被引用禁止删除，避免级联误删；旧根为迁移存档」属执行后果/限制→保留在操作附近 |
| 2 | AdminMenusPage | `pages/AdminMenusPage.tsx:439-443,445-561` | `nav04.menus.colHint.{code,label,kind,icon,parent,path,sortOrder,visible,hasChildren,actions}`（列头 Tooltip 释义） | N | 保留 | 列头释义属操作上下文，非长篇教程 |
| 3 | AdminMenusPage | `pages/AdminMenusPage.tsx:520-558,572-586` | `nav04.menus.{deleteHint,deleteBlockedChildren,deleteBlockedGrants,deleteBlockedFavorites,editHint,createHint,refreshHint}`（危险/限制/操作提示） | K | 保留 | 删除不可恢复、禁用原因、`code` 创建后不可修改等风险/权限规则 |
| 4 | AdminMenusPage | `pages/AdminMenusPage.tsx:666-693,694-748` | `nav04.menus.{nodeTypeHint,parentHint,codeHint,pathHint}`、`rbac.menuPage.labelKeyHint`（层级/必填/格式/不可变规则） | K | 保留 | 表单必填与格式规则，须在字段旁 |
| 5 | AdminMenusPage | `pages/AdminMenusPage.tsx:659-665`（另 324） | `nav04.menus.maxCentersReached`（"顶层中心已达上限 7 个，不能再新增中心。"） | K | 保留 | 限制/错误规则，按钮旁可见 |
| 6 | MenuTree（菜单树） | `components/rbac/MenuTree.tsx:...`（`confirmMoveImpactValue`/`confirmMoveMaxDepth`/`moveReasons.*`） | 拖拽移动影响确认与拒绝原因（循环引用/层级超限/旧根固定/同级暂未启用等） | K | 保留 | 危险操作确认与执行后果，不得隐藏 |
| 7 | AdminOrganizationsPage | `pages/AdminOrganizationsPage.tsx:278-282` | `rbac.organization.dragHint`（"提示：拖拽节点可调整归属"） | M | 迁移 | 纯操作方式提示，无风险/权限/错误语义；移入帮助（树形视图页） |
| 8 | AdminOrganizationsPage | `pages/AdminOrganizationsPage.tsx:348` 等 | `rbac.organization.selectParent`（"选择上级组织（留空=根组织）"）、`cycleError` 等错误 | K | 保留 | 表单规则/数据错误，紧贴输入与操作 |
| 9 | AdminUsersPage | `pages/AdminUsersPage.tsx:409-413` | `rbac.user.superuserHint`（"该用户持有 admin 超管角色，可访问全部菜单（不受菜单授权限制）。"） | K | 保留 | 权限语义说明，位于有效权限抽屉，避免误判授权 |
| 10 | AdminUsersPage | `pages/AdminUsersPage.tsx:353-357` | `rbac.user.passwordPlaceholder` / `passwordStrengthHint`（`rbac.user.passwordTooLong` 等） | K | 保留 | 必填/密码强度规则 |
| 11 | AdminUsersPage | `pages/AdminUsersPage.tsx:434-495` | 有效权限抽屉分区标题：有效菜单（三来源合集）/直接授权/角色授权/组织授权 | N | 保留 | 数据分区标题，非教程，无需迁移 |
| 12 | AdminRolesPage | `pages/AdminRolesPage.tsx`（221-273 等） | 无长篇说明（仅表单标签、权限弹窗标题与 `MenuGrantModal` 内文案） | 无 | 无须变更 | 不新增空帮助按钮；`MenuGrantModal` 见 #43/#44 |
| 13 | AdminSystemConfigPage | `pages/AdminSystemConfigPage.tsx:179` | `systemConfig.modal.keyReadonlyHelp`（"key 为不可变主键，需新增请走 alembic 迁移 + 种子脚本"） | K | 保留 | 不可变规则 + 恢复/新增方式 |
| 14 | AdminSystemConfigPage | `pages/AdminSystemConfigPage.tsx:204` | `systemConfig.modal.valuePlaceholder`（"支持空串（清空）、布尔字符串、JSON-like 文本"） | N | 保留 | 输入格式提示 |
| 15 | AdminToolsPage | `pages/AdminToolsPage.tsx:274-325`（另 122/152） | `agentTools.form.{name,description,dataObject,inputSchema}` 标签规则；`agentTools.errors.inUseByAgent`（"该工具被 Agent {agentCodes} 引用，无法删除"） | K | 保留 | 不可变/必填/格式规则与数据错误 |
| 16 | AdminAuditPage | `pages/AdminAuditPage.tsx` | 无说明文本（仅筛选 placeholder/列头） | 无 | 无须变更 | 不新增空帮助按钮 |
| 17 | ModelConfigPage | `pages/ModelConfigPage.tsx:356` | `forms.modelConfig.hints.capabilityType`（"决定路由池：同一能力内可互相降级，跨能力不得降级…"） | K | 保留 | 执行后果/路由规则 |
| 18 | ModelConfigPage | `pages/ModelConfigPage.tsx:370-373` 等 | `forms.modelConfig.labels.apiKeyKeep`（"API Key（留空表示不修改）"）及 placeholders | K | 保留 | 留空不改规则/格式提示 |
| 19 | EmbeddingProvidersPage | `pages/EmbeddingProvidersPage.tsx:268` | `forms.embeddingProviders.labels.dimensionHint`（"须与 Milvus 集合维度一致（当前 1024）"） | K | 保留 | 必填/数据一致性规则 |
| 20 | EmbeddingProvidersPage | `pages/EmbeddingProvidersPage.tsx:274-279` 等 | `forms.embeddingProviders.labels.apiKeyKeep`；`placeholders.apiKey`（"本地免鉴权服务可留空"）及 placeholders | K | 保留 | 留空规则/格式提示 |
| 21 | DatasourcePage | `pages/DatasourcePage.tsx:659-665` | `datasource.layers.notCached`（"该数据源尚未缓存 Schema…请先执行「缓存 Schema」"） | K | 保留 | 数据错误 + 恢复方式 |
| 22 | DatasourcePage | `pages/DatasourcePage.tsx:712-719` | `datasource.introspectExpired` / `introspectFailed` | K | 保留 | 错误态 + 重新发起 |
| 23 | DatasourcePage | `pages/DatasourcePage.tsx:752-754` | `datasource.introspectConnectionLost` | K | 保留 | 数据/网络错误 |
| 24 | DatasourcePage | `pages/DatasourcePage.tsx:592,617,547-596` | `forms.datasource.tooltips.oracleVersion`、placeholders（databaseName 等）、`labels.passwordKeep` | N | 保留 | 字段格式/业务规则提示（非长篇教程） |
| 25 | VisibleRolesSelect（数据源表单） | `components/datasource/VisibleRolesSelect.tsx:55` | `forms.datasource.visibleRolesHint`（"留空表示全员可见；配置后仅所选角色可见（管理员始终可见全部数据源）。"） | K | 保留 | 权限后果，紧贴可见角色字段 |
| 26 | TableAclPanel（数据源表权限） | `components/datasource/TableAclPanel.tsx:313`（另 `switchLabel`） | `datasource.tableAcl.unionHint`（"三类主体…授权取并集…用户授权不会覆盖角色授权"）；`switchLabel`（"开启后未授权用户查不了该数据源的表"） | K | 保留 | 权限语义/执行后果，避免误配 |
| 27 | ImportWizard（数据源入口） | `components/localImport/ImportWizard.tsx:210,251` 等 | `localImport.config.schemaLoadWarn` 等加载失败/警告 | K | 保留 | 数据错误/警告；共享组件不动语义 |
| 28 | DictionaryConfigPage | `pages/DictionaryConfigPage.tsx:247-250` | `dictionaryConfig.adminOnly`（"仅管理员可修改（当前账号只读）"） | K | 保留 | 权限不足提示 |
| 29 | DictionaryConfigPage | `pages/DictionaryConfigPage.tsx:144,147,162,175` | `dictionaryConfig.duplicateCode`（"编码已存在…"）及保存/删除失败 | K | 保留 | 数据错误 |
| 30 | WorkflowDefinitionsPage | `pages/WorkflowDefinitionsPage.tsx:331` | `workflowDefinition.hint`（"定义（模板）决定实例的步骤与审批层级；只有「已发布」的定义会出现在提交候选集里。"） | S | 拆分 | 前半用途/概念→帮助；「只有已发布定义会出现在提交候选集」为业务规则/数据范围→保留（可作为栏/表单说明） |
| 31 | WorkflowDefinitionsPage | `pages/WorkflowDefinitionsPage.tsx:512` 等 | `workflowDefinition.editor.matrixScopeHint`、`validation.matrixCodeRequired`、`actions.disabledHint`（"需新建版本"） | K | 保留 | 规则/必填/限制，紧贴字段与按钮 |
| 32 | WorkflowDefinitionsPage | `pages/WorkflowDefinitionsPage.tsx:353` | `workflowDefinition.messages.loadFailed`（内联 Alert） | K | 保留 | 数据错误 |
| 33 | WorkflowInstancesPage | `pages/WorkflowInstancesPage.tsx:245` | `workflow.actions.cancelConfirm`（"确定取消实例 #{id}？已发出到外部系统的副作用不会自动回收。"） | K | 保留 | 危险操作确认/执行后果 |
| 34 | WorkflowApprovalsPage | `pages/WorkflowApprovalsPage.tsx:183` | `workflow.messages.realAuthRequired`（"待办审批要求真实登录身份…桩身份可伪造，不能用于审批…"） | K | 保留 | 权限/安全错误 |
| 35 | WorkflowApprovalsPage | `pages/WorkflowApprovalsPage.tsx:225` | `workflow.decision.notePlaceholder`（"可选，驳回时必填"） | K | 保留 | 必填规则 |
| 36 | Neo4jGraphPage / MilvusVectorsPage / UsagePage / ProfilePage | 各页 | 无长篇说明（仅 placeholder/列头/统计标题） | 无 | 无须变更 | 不新增空帮助按钮 |
| 37 | ServiceStatusPage / ServiceHealthBoard | `components/ops/ServiceHealthBoard.tsx:215-220,243-250` | `forms.serviceHealth.staleHint`（"本次刷新失败，下方数据可能已过期…"）、`degraded`（"可选组件异常…"） | K | 保留 | 数据错误/告警 |
| 38 | OpsDashboardPage | `pages/OpsDashboardPage.tsx:...` 及 `opsDashboard.notes.*` | 数据质量注记（队列等待样本不完整/无解析运行/合同无候选/无评测快照/快照过期） | K | 保留 | 数据口径/数据错误说明，须与数据同屏 |
| 39 | OpsFeedbackPanel（运行看板内） | `components/ops/OpsFeedbackPanel.tsx:396` | `opsFeedback.pageIntro`（"本面板展示反馈闭环案件与正式评分分母…点击「追溯」…导入 / 审批等写动作仅管理员可见。"） | S | 拆分 | 用途/操作步骤→帮助；「导入 / 审批等写动作仅管理员可见」属权限说明→保留在操作附近（按钮/面板标题旁） |
| 40 | OpsFeedbackPanel | `components/ops/OpsFeedbackPanel.tsx:432` | `opsFeedback.denominatorHint`（"正式评分分母按唯一题数计：未批准样本不进，重放不重复入题。"） | K | 保留 | 数据口径，紧贴分母数字，不可仅放帮助 |
| 41 | OpsFeedbackPanel | `components/ops/OpsFeedbackPanel.tsx:237-301,311-387,508-531` | `opsFeedback.columnHint.*`、`opsFeedback.hints.*`（列头/操作 Tooltip） | N | 保留 | 列头/操作提示，非长篇教程 |
| 42 | OpsMetricsPanel（用量/运行看板） | `components/ops/OpsMetricsPanel.tsx:269`（另 252、forbidden） | `opsMetrics.maskedHint`（"运营视图默认脱敏：不含任何正文或原文。"）、`exportHint`、`forbidden`/`exportForbidden` | K | 保留 | 隐私/数据说明 + 权限错误，紧贴数据与导出按钮 |
| 43 | MenuGrantModal（角色/用户/组织授权） | `components/rbac/MenuGrantModal.tsx:417` | `nav04.grant.treeHint`（"勾选分组=全选其下页面；仅保存页面级授权码。隐藏项不会被静默授权或撤权。"） | S | 拆分 | 操作方式句→帮助；「隐藏项不会被静默授权或撤权」为权限保证→保留（与隐藏提示相邻） |
| 44 | MenuGrantModal | `components/rbac/MenuGrantModal.tsx:421-431` | `nav04.grant.hiddenNotice` / `hiddenPreservedHint`（动态计数） | K | 保留 | 动态权限影响提示，与当前数据相关 |
| 45 | MenuGrantModal | `components/rbac/MenuGrantModal.tsx:453` 等 | 标题（查看权限/菜单授权 + 对象名）、`selectionSummary`（已选/全选/半选计数） | N | 保留 | 数据/状态反馈，非说明 |
| 46 | ChangePasswordPage | `pages/ChangePasswordPage.tsx:66` | `auth.changePassword.policyHint`（"≥8 位，含字母和数字"） | K | 保留 | 必填规则 |

---

## 3. 保留清单（必须留在操作附近，禁止藏入帮助）

K 类 32 条，按原因归类：

- **危险操作 / 执行后果**：#3（删除不可恢复、禁用原因）、#6（拖拽移动影响确认）、#26（表权限开关后果）、#33（取消实例副作用不回收）、#31（`code` 不可变/需新建版本）、#43 后半（隐藏项不静默授权/撤权）。
- **权限不足 / 权限语义**：#9（超管不受授权限制）、#25（可见角色范围）、#26（表 ACL 并集）、#28（仅管理员可修改）、#34（真实登录身份才能审批）、#39 后半（写动作仅管理员可见）、#42（导出/查看权限与已脱敏）。
- **数据错误 / 警告 / 恢复方式**：#5（中心上限）、#13（key 不可变/走迁移）、#15（被引用无法删除）、#21（未缓存 Schema + 先缓存）、#22/#23（内省失败/失联/过期）、#27（Schema 加载失败）、#29（编码已存在）、#32（加载失败）、#37（刷新失败数据可能过期/可选组件异常）、#38（数据质量注记）、#40（评分分母口径）、#42（脱敏说明）、#44（隐藏授权计数）。
- **必填规则 / 格式**：#4（层级/必填/路径格式）、#8（留空=根组织）、#10（密码强度）、#14（value 格式）、#17（能力路由池）、#18/#20（留空不改 API Key）、#19（向量维度）、#24（oracle 版本/占位符）、#31（矩阵编码必填）、#35（驳回必填）、#46（密码策略）。

> 以上文案交 B 核对：措辞与权限/业务语义一致，实施 UI-02 时逐条保留原 key 与原文，不得因视觉统一删除安全提示（总控 §截图交付约定 V62 示例亦要求保留审计专业表格与安全提示）。

---

## 4. 迁移清单（移入帮助）

M 类 1 条（可整体迁移）：

- **#7 `rbac.organization.dragHint`**（AdminOrganizationsPage 树形视图）：移入帮助正文「组织管理」小节；可在帮助内保留原 key 原文，页面默认不再常驻。

> 注意：本清单不含任何 K 类内容；不把权限、错误、风险提示一律移入帮助。

---

## 5. 混合说明拆分方案（S 类 4 条）

| # | 位置 | 原文（关键句） | 拆分后：→ 帮助（M） | 拆分后：→ 保留在操作附近（K） |
|---:|---|---|---|---|
| 1 | `AdminMenusPage.tsx:565-571` `guideTitle`/`guideDesc` | "本页用途与操作步骤"；"维护导航菜单结构（中心 → 分组 → 页面）：① 选择中心预览；② 新建或编辑节点；③ 拖动调整归属（拖动前会确认目标层级与影响）。菜单改动只影响导航与授权入口，不删除已有授权或收藏；含子项或被授权/收藏引用的节点禁止删除，避免级联误删。旧根为迁移存档，可查看和编辑字段，不计入产品中心轨。" | 标题「本页用途与操作步骤」+ 结构定义（中心→分组→页面）+ ①②③ 操作步骤 + 「旧根为迁移存档…不计入产品中心轨」 | 「菜单改动只影响导航与授权入口，不删除已有授权或收藏；含子项或被授权/收藏引用的节点禁止删除，避免级联误删。」（可在删除按钮 Tooltip 已有 `deleteHint`/`deleteBlocked*` 基础上，以简短提示保留在页面顶部或列表上方） |
| 30 | `WorkflowDefinitionsPage.tsx:331` `workflowDefinition.hint` | "定义（模板）决定实例的步骤与审批层级；只有「已发布」的定义会出现在提交候选集里。" | 「定义（模板）决定实例的步骤与审批层级」及可用状态说明 | 「只有『已发布』的定义会出现在提交候选集里」（业务规则/数据范围；可保留在页面简短提示或提交候选说明） |
| 39 | `OpsFeedbackPanel.tsx:396` `opsFeedback.pageIntro` | "本面板展示反馈闭环案件与正式评分分母（唯一题数）；点击「追溯」可查看反馈 → 质量问题 → 原题标识与受权回链，并在站内跳转到质量台账（只带契约参数）。导入 / 审批等写动作仅管理员可见。" | 「本面板展示反馈闭环案件与正式评分分母（唯一题数）；点击『追溯』可查看反馈 → 质量问题 → 原题标识与受权回链，并在站内跳转到质量台账（只带契约参数）。」 | 「导入 / 审批等写动作仅管理员可见。」（保留在面板/按钮附近） |
| 43 | `MenuGrantModal.tsx:417` `nav04.grant.treeHint` | "勾选分组=全选其下页面；仅保存页面级授权码。隐藏项不会被静默授权或撤权。" | 「勾选分组=全选其下页面；仅保存页面级授权码。」 | 「隐藏项不会被静默授权或撤权。」（与 `hiddenNotice`/`hiddenPreservedHint` 相邻保留） |

拆分实现注意：
- 禁止直接隐藏整块 `<Alert>`；先拆文案（可复用原 key 拆成两个新 key，或保留原 key 不动仅供帮助使用，新增 K 短句 key）。
- 迁移后若页面无帮助内容，不渲染帮助按钮；上述 4 页均有 S 类内容，适合挂帮助入口（菜单管理、工作流定义、运行看板、授权弹窗所在页/组件）。

---

## 6. 无须变更清单（未发现长篇说明，不新增空帮助按钮）

- `AdminRolesPage`（#12）：页面无教程/用途长文；授权弹窗内有 #43/#44 处理，不新增页面级帮助按钮（除非公共帮助组件支持弹窗级入口由 C 定）。
- `AdminAuditPage`（#16）：仅筛选 placeholder 与表格列头。
- `Neo4jGraphPage`、`MilvusVectorsPage`、`UsagePage`、`ProfilePage`（#36）：仅 placeholder/列头/统计标签。
- 其余无说明页面：`AdminUsersPage`（仅有 K/N）、`AdminOrganizationsPage`（仅 #7 迁移 + K）、`AdminSystemConfigPage`、`AdminToolsPage`、`ModelConfigPage`、`EmbeddingProvidersPage`、`DatasourcePage`、`DictionaryConfigPage`、`WorkflowInstancesPage`、`WorkflowApprovalsPage`、`ServiceStatusPage`、`OpsDashboardPage`（含 `OpsFeedbackPanel` 的 S 拆分与 K 保留）、`ChangePasswordPage`、`AdminMenusPage`（有 #1 拆分）、`WorkflowDefinitionsPage`（有 #30 拆分）。

> 结论：B 线 21 页中，**需要帮助入口的页面/上下文**为 `AdminMenusPage`、`WorkflowDefinitionsPage`、`AdminOrganizationsPage`（#7），以及 `OpsDashboardPage` 内 `OpsFeedbackPanel`（#39）、角色/用户/组织授权 `MenuGrantModal`（#43）。其余页面不新增空按钮；全部 K/N 文案留在原位。

---

## 7. 建议帮助入口文案键（只给键名与文案，不改 i18n 文件）

> 约定：键名交给 A 线合入 `zh-CN.ts` / `en-US.ts`（B 不直接改全局翻译文件）；若与现有 key 文案完全一致可直接复用现有 key，不重复造键。英文文案由 C/A 按同义翻译补齐（下方仅给中文初稿）。

### 7.1 公共键（C 线帮助组件使用）

| 键名 | 建议文案（zh-CN） | 用途 |
|---|---|---|
| `ui02.help.entry` | 使用帮助 | 标题右侧文字入口（可带可访问名称图标） |
| `ui02.help.ariaLabel` | 打开「使用帮助」 | 图标/按钮 aria-label |
| `ui02.help.drawerTitle` | 使用帮助 | 帮助 Drawer 标题 |
| `ui02.help.close` | 关闭 | Drawer 关闭按钮 aria-label |
| `ui02.help.open` | 打开使用帮助 | 如使用图标按钮时的 tooltip |

### 7.2 页面/上下文级键（供 B 线页面 + C 线帮助抽屉装载）

| 键名 | 建议文案（zh-CN） | 来源（可复用现有 key） |
|---|---|---|
| `ui02.help.adminMenus.title` | 菜单管理使用帮助 | 可复用 `nav04.menus.guideTitle`（"本页用途与操作步骤"） |
| `ui02.help.adminMenus.intro` | 维护导航菜单结构（中心 → 分组 → 页面）。 | 拆自 `nav04.menus.guideDesc` |
| `ui02.help.adminMenus.step1` | ① 选择中心预览当前菜单结构； | 同上 |
| `ui02.help.adminMenus.step2` | ② 新建或编辑节点（中心 / 分组 / 页面）； | 同上 |
| `ui02.help.adminMenus.step3` | ③ 拖动调整归属（拖动前会确认目标层级与影响）。 | 同上 |
| `ui02.help.adminMenus.note` | 旧根为迁移存档，可查看和编辑字段，不计入产品中心轨。 | 同上 |
| `ui02.help.adminMenus.keepNotice` | 菜单改动只影响导航与授权入口，不删除已有授权或收藏；含子项或被授权/收藏引用的节点禁止删除，避免级联误删。 | 拆自 `guideDesc`，**保留在页面操作附近**（帮助内可同文重复展示） |
| `ui02.help.adminOrganizations.intro` | 在树形视图中拖拽节点可调整组织归属。 | 可复用 `rbac.organization.dragHint` |
| `ui02.help.workflowDefinitions.title` | 工作流定义使用帮助 | 新增 |
| `ui02.help.workflowDefinitions.intro` | 定义（模板）决定实例的步骤与审批层级。 | 拆自 `workflowDefinition.hint` |
| `ui02.help.workflowDefinitions.keepNotice` | 只有「已发布」的定义会出现在提交候选集里。 | 拆自 `workflowDefinition.hint`，**保留在页面操作附近** |
| `ui02.help.opsFeedback.title` | 反馈闭环与正式评分分母 | 新增 |
| `ui02.help.opsFeedback.purpose` | 本面板展示反馈闭环案件与正式评分分母（唯一题数）。 | 拆自 `opsFeedback.pageIntro` |
| `ui02.help.opsFeedback.step1` | 点击「追溯」可查看反馈 → 质量问题 → 原题标识与受权回链。 | 拆自 `opsFeedback.pageIntro` |
| `ui02.help.opsFeedback.step2` | 可在站内跳转到质量台账（只带契约参数）。 | 拆自 `opsFeedback.pageIntro` |
| `ui02.help.opsFeedback.keepNotice` | 导入 / 审批等写动作仅管理员可见。 | 拆自 `opsFeedback.pageIntro`，**保留在操作附近** |
| `ui02.help.menuGrant.title` | 菜单授权使用帮助 | 新增 |
| `ui02.help.menuGrant.intro` | 勾选分组等于全选其下页面；仅保存页面级授权码。 | 拆自 `nav04.grant.treeHint` |
| `ui02.help.menuGrant.keepNotice` | 隐藏项不会被静默授权或撤权。 | 拆自 `nav04.grant.treeHint`，**保留在授权树附近** |

### 7.3 与公共帮助组件（C 线）的接口建议

- 入口：`PageHeader.help` 插槽传入（UI-01 提供）；或组件 `HelpTrigger({ titleKey, sections })`。
- 行为：默认关闭；点击/键盘打开 Drawer；Esc 关闭并焦点返回触发按钮；移动端自适应宽度；**不重置页面筛选、不触发重复请求**。
- 内容：沿用现有 key 原文与步骤顺序，避免重复标题；打开帮助时不改变当前列表/表单状态。

---

## 8. 分类统计（B 线 46 条）

| 类别 | 条数 | 占比 | 处置 |
|---|---:|---:|---|
| K 保留（危险/权限/错误/规则/后果/恢复） | 32 | 69.6% | 原位保留 |
| N 保留（短操作/字段/列头提示） | 6 | 13.0% | 原位保留 |
| S 混合 → 拆分 | 4 | 8.7% | 拆分：M→帮助 / K→原位 |
| M 迁移 | 1 | 2.2% | 移入帮助 |
| 无（无须变更，不新增帮助按钮） | 3 | 6.5% | 不变 |
| **合计** | **46** | **100%** | |

页面分布（有/无说明）：

- 含 S（需帮助入口）：`AdminMenusPage`、`WorkflowDefinitionsPage`、`OpsDashboardPage`（含 `OpsFeedbackPanel`）、`MenuGrantModal`（角色/用户/组织页共用）。
- 仅含 M：`AdminOrganizationsPage`。
- 仅含 K/N 或“无”：其余 17 页（不新增空帮助按钮）。

---

## 9. 全量 `git grep -nE "Intro|<Alert|guideTitle"` 核对清单（含归属标注）

命令产物 297 行，按文件去重汇总（`N` = 命中行数）。归属：**B** = 系统管理/安全/配置运维（本台账范围）；**C** = 业务/数据/知识/应用/问答；**A** = 共享外壳/布局；**共享** = B/C 共用组件；**未挂路由** = 遗留页。

### 9.1 B 线（11 文件，35 行）

| N | 文件 | 备注 |
|---:|---|---|
| 1 | `components/datasource/TableAclPanel.tsx` | #26 权限提示（保留） |
| 3 | `components/ops/OpsFeedbackPanel.tsx` | #39/#41：pageIntro（S 拆分）+ Alert |
| 1 | `components/ops/OpsMetricsPanel.tsx` | #42 maskedHint（保留） |
| 2 | `components/ops/ServiceHealthBoard.tsx` | #37 告警（保留） |
| 1 | `components/rbac/MenuGrantModal.tsx` | #43/#44 混合提示（拆分/保留） |
| 3 | `pages/AdminMenusPage.tsx` | #1 guide Alert（S 拆分）+ #5 maxCenters Alert |
| 1 | `pages/AdminOrganizationsPage.tsx` | #7 dragHint（M 迁移） |
| 1 | `pages/AdminUsersPage.tsx` | #9 superuserHint（K 保留） |
| 15 | `pages/DatasourcePage.tsx` | **均为 `Introspect*` 标识符误命中**；实际 Alert（659/713/715/753）见 #21-#23（全部 K 保留） |
| 1 | `pages/OpsDashboardPage.tsx` | 加载错误 Alert（K 保留） |
| 1 | `pages/WorkflowDefinitionsPage.tsx` | 加载失败 Alert（K 保留） |

> 另：B 线页面中未命中 grep（无 `<Alert>`/`<Intro>` 组件）但有说明/提示文本的：`WorkflowInstancesPage`（`cancelConfirm` Popconfirm 标题，见 #33）、`WorkflowApprovalsPage`（`realAuthRequired` 为 `<Descriptions.Item>` 文本而非 Alert，见 #34）、`VisibleRolesSelect`（Form.Item `extra`，#25）、`DictionaryConfigPage`（`adminOnly` 文本，#28）、`AdminSystemConfigPage`（`help`，#13）、`ModelConfigPage`（`extra`，#17）、`EmbeddingProvidersPage`（`extra`，#19）、`ChangePasswordPage`（`extra`，#46）；`WorkflowDefinitionsPage` 的 `hint` 是 `<p>` 不是 Alert（#30）。

### 9.2 A 线共享外壳（2 文件，2 行）— 非 UI-02 页面责任，交 A 核对

| N | 文件 | 备注 |
|---:|---|---|
| 1 | `components/layout/CentersShell.tsx` | 导航错误态 Alert（共享外壳） |
| 1 | `components/layout/SecondaryNav.tsx` | 导航加载/错误 Alert（共享外壳） |

### 9.3 共享（B/C 共用，2 文件，7 行）

| N | 文件 | 归属与备注 |
|---:|---|---|
| 5 | `components/localImport/ImportWizard.tsx` | 被 `DatasourcePage`（B）与 `LocalImportInitPage`（C）使用；本台账按 B 线 Datasource 入口登记（#27 保留）；如需改文案，B/C 协调，不改语义 |
| 2 | `components/localImport/PreviewStep.tsx` | 同上（本地导入向导；C 线主用，B 仅入口） |

### 9.4 C 线（其余全部文件，按目录）

| N | 文件 |
|---:|---|
| 3 | `components/admin/AiAssistModal.tsx`（仅 `AdminFeatureRulesPage` 使用 → 数据/C） |
| 1 / 2 / 1 / 1 | `components/agent/{AgentResumePanel,AgentRunStatusCard,AgentRunStepRow,OrchestrationProfileModal}.tsx` |
| 4 / 2 / 5 | `components/aiApplications/{AiAppDesignerWizard,AiAppDetailBlocks,AiApplicationDetailPanel}.tsx` |
| 7 / 3 | `components/applications/{ApplicationDirectoryPage,ProcurementWorkspace}.tsx` |
| 1 / 2 / 3 / 1 / 6 | `components/chat/{AiAppHistoryPanel,AiAppMessageList,AiAppModeView,ChatHistoryPanel,MessageItem}.tsx` |
| 1 / 1 / 4 / 1 / 1 | `components/chat/answer/{AnswerCard,AnswerDataView,AnswerDrilldownPanel,AnswerEvidencePanel,AnswerStatusBanner}.tsx` |
| 3 / 1 / 1 / 1 / 1 | `components/copilot/{CopilotTurnThread,DeliveryTrackingResultCard,DeliveryTrackingWelcome,PendingDeliveryWelcome,SupplierRiskResultCard}.tsx` |
| 1 | `components/documents/DocumentUploadModal.tsx` |
| 1 / 1 | `components/dq/{RuleBatchStepColumns,RuleBatchStepPreview}.tsx` |
| 1 | `components/entity-mapping/BulkImportModal.tsx` |
| 1 | `components/kpi/KpiCatalogFormModal.tsx` |
| 3 / 3 / 2 / 7 / 1 | `components/ontology/{BatchRelationModal,CanvasEditPanel,ClassDetailDrawer,OntologyImportModal,OntologyImportPanels}.tsx` |
| 7 / 7 / 3 / 3 / 3 | `components/ontology/drafts/{DraftChangesPanel,DraftDetailDrawer,DraftManagementTab,DraftProjectionsPanel,DraftPublishModal}.tsx` |
| 4 | `components/wiki/GraphInsightsPanel.tsx` |
| 1 / 1 / 2 / 1 / 5 / 4 / 1 | `pages/AdminWiki{Categories,Conflicts,Coverage,Graph,Import,Pages,Suggestions}Page.tsx`（企业知识/C） |
| 1 / 1 / 2 | `pages/Agent{Orchestration,Runtime,Task}Page.tsx` |
| 5 | `pages/AiApplicationsPage.tsx` |
| 6 | `pages/BusinessObjectPage.tsx` |
| 1 | `pages/ContractClauseReviewPage.tsx` |
| 1 | `pages/DataDomainPage.tsx` |
| 1 / 1 / 2 / 2 | `pages/DataQuality{ReportComparePage,ReportDetailPage,ReportPublicSharePage,RuleBatchCreatePage}.tsx` |
| 4 | `pages/DiscoveryReviewPage.tsx` |
| 1 | `pages/DocumentRelationReviewPage.tsx` |
| 1 | `pages/DocumentsPage.tsx`（RagSearch 无结果 Warning，属状态提示） |
| 1 | `pages/FeatureCatalogPage.tsx` |
| 1 | `pages/KpiCatalogPage.tsx`（业务视角说明 Alert，C 线 UI-02 分类） |
| 5 | `pages/KpiGovernancePage.tsx` |
| 2 | `pages/LineagePage.tsx` |
| 1 | `pages/LocalImportInitPage.tsx` |
| 1 | `pages/OntologyPage.tsx` |
| 2 / 3 / 2 / 4 / 1 | `pages/Procurement{AgentCatalog,Bindings,Copilot,Knowledge,Rfq}Page.tsx` |
| 1 | `pages/RetrievalEvalPage.tsx` |
| 1 | `pages/RoutingMetricsPage.tsx`（**未挂路由/遗留**，无 App.tsx 路由引用；交 C/退役确认） |
| 7 | `pages/SemanticReleasePage.tsx` |
| 5 | `pages/WorkInstructionReviewPage.tsx` |
| 2 / 2 | `pages/business-object/{BusinessObjectFormModal,BusinessObjectIntro}.tsx`（Intro 真实命中） |
| 5 / 2 | `pages/discovery/{ModelingPanel,modelingIntro}.tsx`（Intro 真实命中） |
| 4 / 2 / 3 / 17 / 1 / 6 / 6 / 9 / 5 | `pages/object-workbench/{ObjectActionsPanel,ObjectFieldDrawer,ObjectGovernancePanel,ObjectKnowledgePanel,ObjectKpiDrawer,ObjectModelingWizard,ObjectWorkbenchIntro,ObjectWorkbenchListPage,ObjectWorkbenchPage}.tsx`（含 Intro 真实命中） |
| 1 / 5 | `pages/quality/{GovernanceQualityIssueDetail,GovernanceQualityPanel}.tsx` |
| 2 | `pages/research/ResearchSessionPage.tsx` |

> 说明：上述 C 线文件在本轮只做归属标注；其 UI-02 分类与迁移由 C 线在 `docs/nav/evidence/UI-02.md` 统一登记，避免 B/C 两套台账冲突。B 线批量 `Alert` 中未发现需要删除的「安全警示」（V62 审计页无说明长文，保留表格与筛选专业布局）。

---

## 10. 待办与下游依赖

| 序号 | 待办 | 依赖 | 归属 |
|---:|---|---|---|
| 1 | UI-01 冻结 `PageHeader.help` 插槽后，按 §5 对 4 处 S 类做拆分实现 | UI-01 接口 | B（管理页） |
| 2 | C 线实现公共帮助组件（默认关闭 Drawer、Esc/焦点返回、不重置筛选/不触发请求） | UI-01 插槽 | C |
| 3 | 新文案键（§7.2）交 A 合入全局 `zh-CN.ts`/`en-US.ts`（B 不改 i18n 文件） | 文案定稿 | B 提供 → A 合入 |
| 4 | B 线页面 #7 `dragHint` 迁移到帮助；#43 树提示拆分的公共组件改动需同步 C（如 C 也接授权弹窗） | 同上 | B（MenuGrantModal 在 B 线组件） |
| 5 | §9.2 外壳 Alert 由 A 线核对是否归 UI-02 / 外壳自身状态处理 | UI-01/UI-04 | A |
| 6 | 补充测试：默认无长篇占位、帮助按需展开、键盘开关（Esc/焦点返回）、筛选/表单状态保留、请求失败仍可见（S 类 K 文案不依赖帮助） | 实现阶段 | B |
| 7 | B 线权限/业务警告文案复核（§3 清单），尤其 #9/#25/#26/#28/#34/#39/#42 | 实现前 | B |
| 8 | 截图与对照（V62/V66/V72/V51 等）由 D 汇总；不暴露真实账号/密钥/客户数据 | 实现 + D 环境 | D |
