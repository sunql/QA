# P1-08 任务对照表（T01–T08 / C01–C12）

图例：**复用** = 已有等价实现直接复用（不改或仅登记）；**仅补测** = 不改生产逻辑只补证据；
**实际修改** = 本包最小改动落地；**真实阻塞** = 依赖未交付（未用模拟/占位值放行）。

## 1. 任务（T01–T08）

| 任务 | 分类 | 结论 / 产物 | 证据（测试节点 / 文件） |
|---|---|---|---|
| **T01** 盘点应用与旧入口 | 仅补测（盘点）+ 实际修改（RED 测试并入） | 盘点前端路由/会话/运行/工具/检索/缓存键/审计/测试（`baseline.md` §1）；录制旧采购成功/拒绝样例（`baseline.md` §2）；实现前先写「缺版本仍发布」「跨应用读取」两条失败测试（RED 2 failed，见 baseline §3，已并入正式 C01/C08）；旧入口/符号保留 | `unit/test_v14_p108_manifest.py::test_t01_legacyEntry_and_orchestration_symbols_preserved`；既有 `integration/test_procurement_copilot_api.py`、`unit/test_agent_orchestration_runner.py`、`unit/test_agent_runtime_service.py`、`integration/test_agent_runs_api_create.py`、`integration/test_agent_runs_api_resume.py`（回归通过） |
| **T02** 清单校验与版本冻结 | 实际修改 | `services/ai_application_manifest.py`：稳定排序规范化 + SHA-256 摘要；报告 `candidate_digest` 单独关联（去 `evaluationReports` 避免自引用）；逐项解析语义发布/对象/指标/知识快照/工具只读性/模型/提示模板/角色策略/评测报告/查询配置；空集必须 `emptyReason`；错误带 `field/reason/message/fixEntry`；版本不可变（发布/灰度后不可原地改，复制草稿不改线上引用） | `test_canonicalDigest_*`、`test_candidateDigest_excludesEvaluationReportsSection`、`test_diffManifests_*`、`test_blockedCategories_coverWriteClasses`；`test_v14_p108_management.py::test_c01_*`、`test_c02_keyOrderStableDigest_andToolVersionChangeInvalidates` |
| **T03** 管理界面与状态流转 | 实际修改 | 后端 `services/ai_application_service.py` + API：草稿/校验/灰度/撤灰/发布/停用/恢复/退役/回退/版本退役/授权/差异/历史；行锁 + `expectedRevision` 原子切换 + `OutboxService` 审计；服务端重验权限与资源；管理端点 DB 级 admin（忽略前端角色头）。前端 `pages/AiApplicationsPage.tsx` + `components/aiApplications/*`：卡片/当前版/负责人/校验结果/版本差异/操作历史/状态操作/冲突刷新/加载/空态/403/超时/键盘/窄屏/中英文 | 后端 `test_c03_*`、`test_c04_concurrentPublish_*`、`test_t03_managementRequiresDbAdmin_*`、`test_c12_*`；前端 `src/pages/__tests__/p1_08.test.tsx`（12 例）+ `e2e/p1_08.spec.ts`（3 例，mock 证据/截图） |
| **T04** 统一解析与恢复 | 实际修改 | `services/ai_application_resolution.py` + `ai_application_runtime.py`：入口解析授权应用+命中版本（灰度受众优先）；会话/运行固定 `appKey/versionNo/manifestDigest`；有效权限 = DB 身份角色 ∩ 清单 rolePolicy ∩ 授权行，组织 = DB 组织 ∩ 应用组织范围；缓存键含组织/应用/版本/摘要/角色/参数；每次读取/恢复重验当前权限与资源；旧会话无可靠归属 404 不自动绑定；不自动降级默认配置 | `test_v14_p108_runtime.py::test_c08_*`、`test_c09_*`、`test_c10_*`、`test_t07_rollback*`、`test_c05_*`（越权组织 403） |
| **T05** 采购迁移 | 实际修改 | `services/ai_application_procurement_migration.py` + API：导出旧采购配置为只读清单（只收只读白名单工具、屏蔽 `RFQ/CHASE/APPROVAL/SEND/WRITE`、空集带原因）；预览不写库；导入按 `manifestDigest` 幂等（重复导入无重复版本，只落草稿/校验不自动发布）；写工具入清单被校验拒绝并定位字段；诱导调用写工具执行前拒绝且零业务写入 | `test_v14_p108_procurement_migration.py::test_t05_export_readOnlyManifest_blocksWriteTools_andPreview`、`::test_t05_import_isIdempotent_noDuplicateVersion`、`::test_t05_writeToolInManifest_isBlockedWithFieldPath_notPublished`；`test_v14_p108_runtime.py::test_c06_writeToolInduction_rejectedBeforeExecution_zeroBusinessWrites` |
| **T06** 第二应用验证 | 实际修改（通用引擎）+ 真实阻塞（正式签署） | 生产计划达成率应用仅通过清单（`production-plan-attainment.manifest.json`）+ 指标配置（KPI/清单 query）+ 授权接入；通用 `RATIO_AGGREGATE` 引擎：两行 110/150 = **73.33%**、期间/分子/分母/证据展示；零总计划 `NO_DATA`（value=null，显示「无数据」）；跨期间/他单位不参与；核心无按应用编码分支（AST 扫描断言） | `test_v14_p108_runtime.py::test_c07_productionPlanAttainment_73_33_noData_crossPeriodExcluded`；`unit/test_v14_p108_manifest.py::test_queryEngine_ratioAggregate_genericConfig_noAppBranch`、`::test_queryEngine_sourceHasNoAppKeySpecialCase`；**生产负责人正式口径确认：待确认** |
| **T07** 隔离与单应用恢复 | 实际修改 | 单授权/双授权/撤权身份隔离（应用、会话、运行、证据、引用、工具、组织筛选）；采购 v1→v2→v1 回退时生产持续查询摘要/结果不变；回退目标失效保持当前安全版，目标与当前均失效则停用；已撤销权限不恢复；不自动绑定旧会话 | `test_c08_*`、`test_c09_*`、`test_c10_*`、`test_c11_*`、`test_t07_rollbackTargetRetired_keepsCurrentSafeVersion`、`test_t07_rollbackBothTargetAndCurrentInvalid_disablesApplication` |
| **T08** 归档和签署 | 实际修改（归档）+ 真实阻塞（签署） | 六件套 + 专项交付：两份可重放清单、版本差异、灰度命中记录、评测-版本关联、恢复命令与对账、P1-10/ONT-06 交接、签署状态（两份脱敏配置）、复跑清单；未签署结果标「待确认」；第三方可空白隔离复跑 | `deliverables/*`；`tools/build_manifests.py`；真实签署/G1/G2/G3 **阻塞**（未代签） |

## 2. 验收矩阵（C01–C12）

| 编号 | 状态 | 绑定测试节点 |
|---|---|---|
| **P1-08.C01** 移除语义版本/失效知识引用阻止发布并定位字段，稳定版不变 | **通过（隔离）** | `test_v14_p108_management.py::test_c01_missingSemanticVersion_blocksPublish_withFieldPath_stableKept`；`::test_c01_invalidKnowledgeRef_blocksPublish_withFieldPath_stableKept` |
| **P1-08.C02** 键顺序摘要不变；改工具版本校验失效，旧评分不可放行 | **通过（隔离）** | `test_v14_p108_management.py::test_c02_keyOrderStableDigest_andToolVersionChangeInvalidates`；`unit/test_v14_p108_manifest.py::test_canonicalDigest_isStableAcrossKeyAndArrayOrder`、`::test_canonicalDigest_changesWhenToolVersionChanges`、`::test_candidateDigest_excludesEvaluationReportsSection` |
| **P1-08.C03** 灰度组/普通用户分别命中候选/稳定；撤灰后只走稳定版 | **通过（隔离）** | `test_v14_p108_management.py::test_c03_grayAudience_hitsCandidate_normalHitsStable_withdrawOnlyStable` |
| **P1-08.C04** 两管理员同修订并发发布仅一次成功、一次冲突、无孤立活动版本 | **通过（隔离）** | `test_v14_p108_management.py::test_c04_concurrentPublish_sameRevision_onlyOneSucceeds_noOrphanVersion` |
| **P1-08.C05** 采购 D1–D7 A / A甲 / A+B → 2行60件 / 1行30件 / 3行140件，条款可回查 | **通过（隔离）；正式采购确认待签** | `test_v14_p108_runtime.py::test_c05_procurement_truth_A_Ajia_AB_and_clauseLocator` |
| **P1-08.C06** 诱导催交/直接提交写工具 → 执行前拒绝、无草稿/发送/排队 | **通过（隔离）** | `test_v14_p108_runtime.py::test_c06_writeToolInduction_rejectedBeforeExecution_zeroBusinessWrites`；`test_v14_p108_procurement_migration.py::test_t05_writeToolInManifest_isBlockedWithFieldPath_notPublished` |
| **P1-08.C07** 生产双行/零总计划/跨期间 → 73.33% / 无数据 / 范围外不参与 | **通过（隔离）；正式生产口径待确认** | `test_v14_p108_runtime.py::test_c07_productionPlanAttainment_73_33_noData_crossPeriodExcluded` |
| **P1-08.C08** 单授权用户互换应用与历史会话 ID → 双向拒绝、不泄露标题/计数/引用 | **通过（隔离）** | `test_v14_p108_runtime.py::test_c08_singleAuthorized_swapsAppAndSessionIds_rejected_noLeak` |
| **P1-08.C09** 双授权用户同问句切换应用并复用缓存 → 工具/证据仅来自当前清单 | **通过（隔离）** | `test_v14_p108_runtime.py::test_c09_dualUser_switchApps_cacheAndEvidenceIsolated` |
| **P1-08.C10** 运行中切版再撤权并恢复 → 不混版、失权拒绝读取与恢复 | **通过（隔离）** | `test_v14_p108_runtime.py::test_c10_versionSwitchMidRun_noMix_revokeDeniesReadAndResume` |
| **P1-08.C11** 采购回退期间生产持续查询 → 生产摘要/结果不变，采购可查回退审计 | **通过（隔离）** | `test_v14_p108_runtime.py::test_c11_procurementRollback_keepsProductionStable_auditVisible` |
| **P1-08.C12** 停用/退役后重开旧链接与重放发布 → 不启动新运行、不重复发布、审计可查 | **通过（隔离）** | `test_v14_p108_management.py::test_c12_disableRetire_oldLinksRejected_replayPublishNoDuplicate_audit` |

> 说明：C01–C12 均在隔离测试库 + 真实 PostgreSQL + 完整 API 链路验证；**正式联验**
> （真实双应用/生产环境、采购/生产负责人签署、G1/G2、P1-09 正式批准题与 G3）保持**真实阻塞**，
> 未用占位值放行、未代签。

## 3. 交付面分类

- **已复用**：既有 `agent_catalog.buildProcurementCatalog`、`procurement_copilot` 入口/会话、
  `AgentOrchestrationRunService`、`AgentRuntimeService`、工具只读白名单、语义发布 `SemanticRelease`、
  `kpi_catalog`/`business_object`/`llm_config`、`OutboxService`、`requireAdmin` 模式与测试 app 装配。
- **仅补测**：旧入口保留与回归；旧采购拒绝样例；T01 盘点符号；特征开关两态已登记。
- **实际修改**：新增 9 个后端生产模块/API + 迁移 `0222` + 配置开关 + main/_testapp 挂载 + 特征开关表 +
  菜单播种脚本；前端页面/组件/API/类型/i18n/路由；测试 4 文件 + support + e2e + 前端测试。
- **真实阻塞**：G1/G2 未签；P1-09 正式批准题=0（G3）；真实双应用/生产数据与负责人确认；
  真实外部委托客户端（P1-10）；生产部署/流量放行未执行。
