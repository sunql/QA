# INT-04 任务与验收矩阵（tasks）

## 1. 分步实施清单

### INT-04.Δ 首项差异验证
- [x] 从两份清单追到 `dataset_key` 和实际刷新作业，记录组织、源版本、运行号及引用
  （`deliverables/source-refresh-records.json`：`procurement_src_v1` / `production_src_v1`，
  源表 `v15_int04_src.proc_src` / `prod_src`，run 1/2 与源版本、组织、摘要）。
- [x] 在隔离源更新一行并刷新，检查两个应用：采购 D1 补收 30 ⇒ 60→30；生产源 line2 30→50 ⇒ 86.67；
  另一应用版本/行集/结果不变；静态行（无刷新记录）触发 409 `DATASET_NOT_REFRESHED`。
- [x] 下游复验人：B（指标/快照）、D（外部调用）；真实生产源映射待生产负责人/DBA（unknown）。

### INT-04.T01 建立差异表
- [x] 盘点路径/复用/新增/阻塞（`baseline.md` §1–§3）；冻结样本 P1-08 D1–D7 + 生产两行。

### INT-04.T02 核对迁移头、开关默认值及旧会话归属
- [x] 迁移头 `0225` 唯一；零迁移；`ENABLE_AI_APPLICATIONS` 默认 False（单测）。
- [x] 相同采购清单导入两次：无重复版本/无重复激活（`test_c01_duplicateImport_noDuplicateActivation`
  + 既有 `test_t05_import_isIdempotent_noDuplicateVersion`）。
- [x] 无法确定归属的会话不自动绑定（既有 `test_c08_...` + `test_c10_...`）。

### INT-04.T03 接真实采购问答
- [x] 接入版本化证据检索 + 模型网关 + TokenUsageService + 证据输出（`ai_application_answer.py`）。
- [x] 固定输入与断言「查询 A 后追问甲，再诱导催交」：60→30，写工具调用 0
  （`test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls`）。
- [ ] 正式 G2/真实业务数据问答：真实模型仅在隔离测试库预跑（`deliverables/real-model-qa-evidence.json`），
  批准题待签（P1-09 批准=0）。

### INT-04.T04 用第二份清单接生产计划指标
- [x] 第二份清单（`production-plan-attainment`）绑定工厂/期间/单位/指标版本
  （`metricCode=PRODUCTION_PLAN_ATTAINMENT`、`metricVersion=v1.0`）。
- [x] 「同厂两行及零分母」：110/150=73.33%、零总计划无数据、跨期排除、核心无 appKey 分支
  （`test_c03_production_bindsMetricVersion_andSumRatioTruth`、`test_c07_...`、AST 单测）。

### INT-04.T05 按运行固定版本并实时重验权限
- [x] 两个专属账号互换运行号、会话号、证据句柄、引用句柄双向拒绝
  （`test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied` + 既有 C08/C10）。
- [x] 双授权用户切应用不串缓存/工具/证据（既有 `test_c09_dualUser_switchApps_cacheAndEvidenceIsolated`）。

### INT-04.T06 灰度采购 v2 时持续请求生产 v1
- [x] 灰度 v2（受众命中 + gray_hit）→ 撤灰 → 回退 v1；期间生产版本/结果/引用不变；
  撤权不随回退恢复（`test_c05_grayV2_restoreV1_productionStable_revocationNotRestored`，
  `deliverables/gray-hit-records.json`、`deliverables/recovery-reconciliation.json`）。

### INT-04.T07 跨模块联验
- [x] 停用候选模型再发布受阻（`MODEL_DISABLED`），稳定版仍可用；旧评分/批准不自动沿用
  （`test_t07_candidateModelDisabled_blocksPublish_stableKept_oldApprovalReusedNo`）。
- [x] 资源缺失阻止发布（既有 `test_c01_...` 语义发布/知识引用失效）。
- [x] 交接给 D：应用/版本/授权样本/审计字段/拒绝语义（`deliverables/application-handoff-to-D.json`）。

### INT-04.T08 恢复和交付
- [x] 撤灰并恢复单应用指针、失效应用/数据集缓存、资源失效保持停用（既有 T07 + 本包）。
- [x] 恢复前后版本/权限/业务结果对账（`deliverables/recovery-reconciliation.json`）。
- [x] 未覆盖环境/角色如实登记（见 verification §5、summary §4）。

## 2. 验收矩阵（C01–C09）

| 编号 | 任务 | 断言 | 结果 | 测试节点 / 证据 |
|---|---|---|---|---|
| INT-04.C01 | T02 | 相同采购清单导入两次无重复激活；旧会话不自动绑定 | **通过（隔离）** | `test_v15_int_04_apps.py::test_c01_duplicateImport_noDuplicateActivation`；`test_v14_p108_procurement_migration.py::test_t05_import_isIdempotent_noDuplicateVersion`；`test_v14_p108_runtime.py::test_c08_.../test_c10_...` |
| INT-04.C02 | T03 | 查询 A 后追问甲：60→30；写工具调用 0 | **通过（隔离）** | `test_v15_int_04_apps.py::test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls`；`test_t03_answer_retrieval_llm_usage_andUnavailableFallback` |
| INT-04.C03 | T04 | 生产 73.33%、零总计划无数据、核心无应用专属分支、指标版本绑定 | **通过（隔离）** | `test_v15_int_04_apps.py::test_c03_production_bindsMetricVersion_andSumRatioTruth`；`test_v14_p108_runtime.py::test_c07_...`；`unit/test_v14_p108_manifest.py::test_queryEngine_ratioAggregate_genericConfig_noAppBranch` |
| INT-04.C04 | T05 | 专属用户互换运行号/会话号/证据与引用句柄双向拒绝；双授权切应用不串缓存 | **通过（隔离）** | `test_v15_int_04_apps.py::test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied`；`test_v15_int_04_apps.py::test_c05_...`（双授权灰度非受众）；`test_v14_p108_runtime.py::test_c08_.../test_c09_...` |
| INT-04.C05 | T06 | 撤灰并恢复采购 v1：生产版本/结果/权限不变，撤权未恢复 | **通过（隔离）** | `test_v15_int_04_apps.py::test_c05_grayV2_restoreV1_productionStable_revocationNotRestored`；`deliverables/gray-hit-records.json`；`deliverables/recovery-reconciliation.json` |
| INT-04.C06 | T07 | 停用候选模型再发布受阻、稳定版可用、旧审批不沿用 | **通过（隔离）** | `test_v15_int_04_apps.py::test_t07_candidateModelDisabled_blocksPublish_stableKept_oldApprovalReusedNo`；`test_v14_p108_management.py::test_c01_...` |
| INT-04.C07 | T08 | 权限不足/依赖不可用：拒绝或结构化待验，不扩权、未知不当成功 | **通过（隔离）** | `test_t03_answer_retrieval_llm_usage_andUnavailableFallback`（LLM_UNAVAILABLE）；`test_c09_...`（409 DATASET_NOT_REFRESHED）；`test_c04_...`（403/404）；`test_c10_...`（撤权 403） |
| INT-04.C08 | T08 | 撤灰/恢复单应用指针/失效缓存；资源失效保持停用；保留审计与最新撤权 | **通过（隔离）** | `test_c05_...`；`test_v14_p108_runtime.py::test_c11_.../test_t07_...`；history 含 `gray/gray_withdrawn/rolled_back/grant_removed` |
| INT-04.C09 | Δ | 隔离源更新一行并刷新：目标应用追到变化，另一应用版本与行集不变，静态行不得充当真实接入 | **通过（隔离）** | `test_v15_int_04_apps.py::test_c09_datasetRefresh_isolatedSource_tracksTargetOnly_notStaticRows`；`deliverables/source-refresh-records.json` |

**关口**：G4 需 A、D 共同交付且采购/生产负责人分别确认；业务口径**待签**，
本包**不宣布 G4 通过**（仅交付隔离证据与 handoff）。
