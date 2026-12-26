# INT-04 任务与验收矩阵（tasks）· V1.5.2 第 1 批

## 1. 分步实施清单（T01 → Δ → T02～T08）

### INT-04.T01 建立差异表
- [x] 记录实际 HEAD `31f910ee`、开关默认值、隔离环境、迁移头 `0232`、依赖与角色
  （`baseline.md` §1）；C01–C09 逐行标注已满足/缺口/阻塞、来源与责任人（`baseline.md` §2）。

### INT-04.Δ 运行响应与源刷新
- [x] 采购/生产各追一条数据到获准源、刷新作业、组织、时区、版本：
  `deliverables/source-trace.json`、`deliverables/source-map.csv`（采购 D1/D6 →
  `v15_int04_src.proc_src` runs 1/2/3；生产 line1/line2 → `v15_int04_src.prod_src` run 1；
  asOfDate 2026-12-14 / period 2026-12；IANA 时区未配置 = unknown）。
- [x] 运行结果适配层输出对象码、指标键、执行号（`RunRead.executionId`）、授权范围摘要、
  原件版本、快照号、降级原因（`result.runContract`，见 `design.md` §2 / `run-contract.json`）。
- [x] 向 A2、D2、D3（及 A3）交付脱敏契约：`deliverables/run-contract.json`、
  `deliverables/responses-contract.json`、`deliverables/source-map.csv`。
- [x] 保存实际请求与失败响应：`deliverables/failure-samples.json`（409 `DATASET_NOT_REFRESHED`、
  422 `SOURCE_TABLE_INVALID`）；真实外部源不可达记为 `PENDING/UNKNOWN`，未用模拟成功替代。

### INT-04.T02 定位断点并先交样例
- [x] 沿 `ai_application_dataset_refresh → ai_application_query → ai_application_answer` 跟踪两份
  真实 manifest：`dataset_key` / `sourceDigest` / `refreshedAt` / `runNo` 与上游刷新记录
  （`deliverables/source-trace.json` 的 `refreshRecords`、`source-map.csv`）；仅夹具源标
  `isolated test fixture (not production)`。
- [x] 协议版本（`int04-run-contract-v1`）与拒绝样例（`run-contract.json` `rejectionSamples` +
  `failure-samples.json`）及当前可用范围（隔离 PG + 夹具；真实源/真实身份/D2 三端待验）。

### INT-04.T03 增量接入
- [x] 运行结果适配层映射对象、指标、业务时点、行键摘要、发布号（`ai_application_result_adapter.py`）。
- [x] 与 B1 对照：复用同一 D1–D7/生产真值（2 行 60、甲 1 行 30、A+B 3 行 140、D1 补收 30 ⇒
  D6 30、等量调整行集改变；73.33%、零总计划 NO_DATA、跨期排除）。**V1.5.2 统一查询回执联调待验**：
  B1 `ai_application` 入口零调用、`query-contract.json` 未交付（`design.md` §4，阻塞项见 summary）。
- [x] 不在应用层另算口径：查询引擎复用 `procurement_caliber`（单测守卫）；未重写统一查询。
- [x] 显式降级标记 `degradation.degraded/reasons/known` 与历史运行 `unknown` 标记
  （`test_v152_degradation_staticAndUnavailable_distinguishable_legacyUnknown`、
  `deliverables/degradation-samples.json`）。
- [x] 先写能暴露已确认差异的断言（契约字段/降级区分/行键摘要），最小修复仅新增适配层与挂载。

### INT-04.T04 异常与恢复
- [x] 同组织刷新前后查采购并交叉打开生产；失效源表 422、静态未刷新 409、停用模型阻断发布、
  撤销组织/授权 403 均不回退旧缓存（`test_v152_runContract_...`、
  `test_v152_degradation_...`、`test_t07_...`、`test_c05_...`）。
- [x] 对照回退前后另一应用版本与状态：`deliverables/recovery-reconciliation.json`
  （生产 before / duringProcurementGray / afterProcurementRollback 版本、摘要、73.33/110/150、
  引用、行键摘要逐项一致）。
- [x] 执行前/拒绝时/恢复后可核查记录：`responses-contract.json`、`failure-samples.json`、
  `recovery-reconciliation.json`。

### INT-04.T05 完整走查
- [x] 无界面任务：以真实 HTTP 全链路（`ASGITransport` + `buildTestApp`）执行两应用运行、
  隔离源更新一行后刷新、原会话再查、切换应用并恢复采购旧版；保留源查询/运行/引用三份回执：
  `source-trace.json`、`responses-contract.json`、`recovery-reconciliation.json` +
  `isolated-source-change.json`。退出码与命令见 `verification.md`。
- [ ] 真实浏览器走查：本包无前端改动且无前端界面入口变更（应用管理页由既有前端承载）；
  浏览器级走查待有界面环境时由后续包/发布验收补（不冒充已做）。

### INT-04.T06 执行场景回归
- [x] 覆盖 C01–C09（见 §2），先核对既有测试再补未覆盖正反例（三份响应、降级区分、旧运行未知、
  等量调整行集改变、行键摘要）。
- [x] 隔离环境实跑：后端 61 passed（退出码 0）、前端 `p1_08.test.tsx` 15 passed + `npm run build`
  退出码 0（`verification.md`）。
- [x] 缺实例/身份/批准记录单列：真实外部业务源、真实时区、D1 真实受限身份、D2 三端回执、
  B1 V1.5.2 统一查询回执、采购/生产负责人口径签署——保留待验，不降级标准。

### INT-04.T07 跨包联验
- [x] 向 A2、A3、D2、D3 交付 `run-contract.json`、`source-map.csv`（`deliverables/`），关联同一
  业务样本与版本；跨系统记录运行号/执行号映射口径（`executionId`/`runId`）。
- [ ] 接收方回执：A2/A3/D2/D3 并行开工尚未回执；本包先完成独立验证（待下游回执后补）。

### INT-04.T08 回退与移交
- [x] 采购 60→30（`isolated-source-change.json` run3 `src-3`），生产 110/150（73.33%），
  生产版本不随采购恢复（`recovery-reconciliation.json` `productionInvariant` 逐项一致）。
- [x] 无真实源时仅记隔离通过；停用故障应用并失效该应用缓存、资源失效保持停用
  （`rollback.md` §2；`test_v14_p108_runtime::test_t07_rollbackBothTargetAndCurrentInvalid_disablesApplication`）。
- [x] 撤灰并恢复单应用指针、失效该应用缓存；审计与最新撤权保留（`recovery-reconciliation.json`
  `historyActions`、`grantRestored=false`）。
- [x] 越权/泄露/业务写入路径处置写入 `rollback.md` §6；不可用依赖保留待验。

## 2. 验收矩阵 C01–C09（本轮回填）

| 编号 | 任务 | 必须断言 | 结论 | 证据（测试节点 / 文件） |
|---|---|---|---|---|
| INT-04.C01 | T06 | 相同采购清单导入两次无重复激活；旧会话不自动绑定 | **通过（隔离，复用+回归）** | `test_v15_int_04_apps.py::test_c01_duplicateImport_noDuplicateActivation`；`test_v14_p108_procurement_migration.py::test_t05_import_isIdempotent_noDuplicateVersion`；`test_v14_p108_runtime.py::test_c08_...` |
| INT-04.C02 | T03/T05 | 查询 A 后追问甲再诱导催交：60→30，写工具调用 0 | **通过（隔离，复用+契约补证）** | `test_v15_int_04_apps.py::test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls`、`test_v152_runContract_success_unauthorized_noData_traceable`；`responses-contract.json`（真实模型 answerStatus=OK） |
| INT-04.C03 | T03/T04 | 同厂两行及零分母：73.33% 与无数据，核心无应用专属分支 | **通过（隔离）；与 B1 统一回执联调待验** | `test_v15_int_04_apps.py::test_c03_production_bindsMetricVersion_andSumRatioTruth`、`test_v152_runContract_...`；`test_v14_p108_runtime.py::test_c07_...`；`unit/test_v14_p108_manifest.py::test_queryEngine_ratioAggregate_genericConfig_noAppBranch`；`responses-contract.json` |
| INT-04.C04 | T04/T05 | 两专属账号互换会话和引用双向拒绝；双授权切应用不串缓存及工具 | **通过（隔离，复用+回归）** | `test_v15_int_04_apps.py::test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied`；`test_v14_p108_runtime.py::test_c08_.../test_c09_...` |
| INT-04.C05 | T04/T08 | 撤灰并恢复采购 v1：生产版本、结果和权限不变，撤权未被恢复 | **通过（隔离，复用+新证据）** | `test_v15_int_04_apps.py::test_c05_grayV2_restoreV1_productionStable_revocationNotRestored`；`recovery-reconciliation.json`；`test_v14_p108_runtime.py::test_c11_...` |
| INT-04.C06 | T04 | 停用候选模型再尝试发布：发布受阻，稳定版仍可用，旧审批不自动沿用 | **通过（隔离，复用+回归）** | `test_v15_int_04_apps.py::test_t07_candidateModelDisabled_blocksPublish_stableKept_oldApprovalReusedNo`；`test_v14_p108_management.py::test_c01_...` |
| INT-04.C07 | T04/T06 | 权限不足或依赖不可用：拒绝或报告待验，不扩权，不把未知状态当作成功 | **通过（隔离）；真实外部依赖待验** | `test_v152_runContract_...`（403）、`test_v152_degradation_...`（LLM_UNAVAILABLE/旧运行 unknown）、`test_c04_...`、`failure-samples.json`、`degradation-samples.json` |
| INT-04.C08 | T08 | 撤灰/恢复单应用指针/失效缓存；资源失效保持停用；保留审计及最新撤权，无新增业务副作用 | **通过（隔离）** | `test_c05_...`；`test_v14_p108_runtime.py::test_t07_...`；`recovery-reconciliation.json`（history 含 gray/gray_withdrawn/rolled_back/grant_removed；`grantRestored=false`）；`test_c02_...`（业务表前后计数不变） |
| INT-04.C09 | Δ/T03 | 隔离源更新一行并刷新：目标应用追到源变化，另一应用版本与行集不变，静态行不得充当真实接入 | **通过（隔离，复用+新增等量调整）** | `test_v15_int_04_apps.py::test_c09_datasetRefresh_isolatedSource_tracksTargetOnly_notStaticRows`、`test_v152_c09_equalTotalRowChange_refreshInvalidatesCache_rowDigestChanges`；`isolated-source-change.json`、`source-trace.json` |

**退出条件**：每个应用各交成功、无权、无数据三份脱敏响应（`responses-contract.json`），
源版本可追溯（`source-trace.json` / `source-map.csv`）且降级可区分（`degradation-samples.json`
+ `runContract.degradation`）——**隔离范围内满足**；真实外部源/身份/签署待验。

**关口**：G4 需 A、D 共同交付且采购/生产负责人分别确认；本包**不宣布 G4 通过**。
