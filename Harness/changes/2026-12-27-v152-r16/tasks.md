# R16 应用运行时规则实际执行核验 · 任务与实施记录（tasks.md）

> 结论限定：通过 / 失败 / 待验 / 经批准不适用。关键项未验不得关闭。
> 详细命令、退出码与逐条证据见 `verification.md`。

| 编号 | 任务 | 状态 | 落点与证据 |
|---|---|---|---|
| **T01** | 固定基线：保存版本、身份、输入、现状、前置回执与首处不符位置 | ✅ 通过 | `baseline.md`（HEAD `fe2fe77e` / 分支 `feat/v152-r16` / 零迁移 `0233` / 隔离库 `qa_metadata_test_v152_r16@5434` / 基线回归 26 passed exit 0 / 特征测试刻画执行断点） |
| **T02** | 沿运行号追踪：/home → 会话 → 清单解析 → 工具/编译器 → 规则求值 → 答案 → 证据 → 重开；区分仅引用 / 有效性校验 / 执行参与答案；交调用图与一条运行样本 | ✅ 通过（API 链路级）＋真实浏览器待验 | `design.md` §2 调用图 / §3 三态表；`deliverables/runtime-trace.csv`、`deliverables/run-sample.json`；用例 `test_l1_rule_reference_is_stored_and_evaluated_by_execution_end`（含清单引用、求值、答案状态、证据、重开、resume）、`test_c04_*`；既有能力回归 `test_v15_app_01_designer_publish.py` / `test_v152_app02_entry.py` |
| **T03** | 建立可辨识对照：隔离复制采购应用，固定身份/快照/日期；V1（早于当日）与 V2（含当日演练）对比，另保留无规则应用；仅用已批准正式发布实验版；基准日 UTC 当日、左闭右开 | ✅ 通过（隔离实验版；正式业务口径仍 V1；业务签认/正式 R13 版本待验） | 用例 `test_c03_rule_ab_v1_60_v2_100_d1d6_unchanged_and_noRuleOriginal`（V1 A=60；V2 D2 40 → A=100；D1/D6 仍 30 且命中分支不变；无规则 A=60 无规则字段；甲=30）、`test_c03_rule_validity_uses_utc_today_leftClosedRightOpen`；`deliverables/rule-ab.csv`、`deliverables/evidence/c03_rule_ab.json` |
| **T04** | 补最小执行缺口：在既有编排点从锁定清单取规则版本，按授权事实调用 B2 既有求值器一次，让确定性结果参与行筛选与汇总；无新 DSL / 并行引擎；模型不替代裁决；未批准映射交契约决策待办 | ✅ 通过 | 新增 `backend/app/services/ai_application_rule_execution.py`；`ai_application_runtime.py::runQuery` 调用 `applyApplicationRules`；复用 `evaluateAll` / `buildProcurementFacts` / `ruleReferenceProblem`；用例 `test_c04_rule_usesExistingEvaluatorOnce_onDirectAndUnifiedPaths`（每次查询 evaluateAll 仅 1 次；直查与统一路径一致；LLM_UNAVAILABLE 仍给出确定性 60）、`test_c04_ruleSummaryMultiUnit_doesNotSumDifferentUnits`；单测 `test_ruleExecutionModule_reusesExistingEvaluator_noNewDsl`；契约决策待办见 `design.md` §8 与 `deliverables/contract-decision-todo.md` |
| **T05** | 版本与证据：同应用发布 V2，旧会话按原契约保留或明确阻止，另开新会话；核输入摘要、版本、命中分支、行键、结果及运行记录；不使用最新同名版替换锁定版；失败不伪造命中；不同版本缓存隔离 | ✅ 通过 | 用例 `test_c05_sameAppV2_versionTrace_oldSessionBlocked_cachesIsolated`（旧会话 409 `RULE_RETIRED` 且运行数不增；新会话 v2=100；DB 运行保留 v1/v2 各自追踪；缓存键隔离且发布时失效）、`test_l1_rule_reference_is_stored_and_evaluated_by_execution_end`（`ruleCode/ruleVersion/ruleDigest/factsDigest/overdueRowKeys/conclusions/命中分支/行键/结论` + 重开/resume）；`deliverables/evidence/c05_version_evidence.json` |
| **T06** | 异常与撤权：退役、过期、求值失败、缺事实、组织撤权、跨应用延迟响应；复用既有拒绝契约；退役 409；依赖规则无法执行不输出假正常数；无跨组织/历史导出/旧引用泄漏 | ✅ 通过（跨应用延迟响应为前端既有回归） | 用例 `test_c06_ruleFailures_failClosed_noFakeNormalNumbers`（事实映射未批准 409、多规则组合 409、定义摘要篡改/求值失败 409（含缓存命中）、缺事实 D4=MISSING_DATE、退役 409 `VERSION_RESOURCES_UNAVAILABLE+RULE_RETIRED`、409 无 result / 无 traceback）、`test_c06_ruleScope_noCrossOrg_noCrossUserLeak_revokeImmediate`（跨组织 403、A 60 vs A+B 140 事实摘要不同、跨用户 run/evidence 404、撤权立即 403、运行数不增、同参数不同主体缓存隔离）；过期 409 见 `test_c03_rule_validity_uses_utc_today_leftClosedRightOpen`；迟到回包回归 `frontend/src/pages/__tests__/v152_app02_entry.test.tsx`（R9 切换应用/会话时作废迟到回包）＋后端跨应用 runId 既有回归 `test_v152_int_05_three_ends.py`；`deliverables/evidence/c06_*.json` |
| **T07** | 回退联验：恢复 V1，验证采购与生产两应用 UI、REST、MCP 同快照结果，记录开关关闭行为；MCP 与 REST 逐 `reasonCode`/字段级比对 | ✅ 通过（API/三端字段级；真实浏览器与真实 MCP 部署待验） | 用例 `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`（A=60、甲=30、生产 73.33%；内部/REST/MCP 去掉运行唯一标识后字段级深度相等；三端 `ruleVersion/factsDigest/rowKeysDigest` 一致；拒绝语义按 `[category] code: message` 严格解析并与 REST `details.category/details.code/error` 逐字段相等；开关关闭内部 200 / REST 503 `DOMAIN_PORT_UNBOUND` / MCP `MCP_TOOL_NOT_ALLOWED`；探针表计数不变、`toolCalls=[]`、`writeToolCalls=0`、新增审计仅委托事件且含 `DELEGATED`/`APPLICATION_NOT_AUTHORIZED`）；`deliverables/evidence/c07_three_ends.json`、`deliverables/receipts.csv`（两应用三端六份）|
| **T08** | 回退与移交：恢复原应用版本和原开关，清理隔离缓存，保留旧运行与对照证据；交 R18 | ✅ 通过（隔离环境） | 用例内完成规则 rollback + 应用版本 rollback + `activeVersionNo==1` 断言 + 原 V1 结果 60；旧 V1 运行可读（`ruleVersion=1`），演练 V2 运行行仍在 DB；缓存清理见 fixture 与用例；`rollback.md`；交接清单见 `summary.md` §7 |

## 本包改动清单

### 新增（1 个生产文件 + 归档）

| 文件 | 说明 |
|---|---|
| `backend/app/services/ai_application_rule_execution.py` | 运行时规则执行模块：清单去重/严格解析 `ruleRefsOf`、精确锁定版本载入 + 摘要校验 `_loadLockedTable`、事实装配 `_buildOverdueFacts`、既有求值器调用 `evaluateAll`、确定性行筛选与按单位汇总 `summarizeOverdueRows` / `_applyOverdueRule`、输入摘要 `factsDigestOf`；无新 DSL / 无 `eval/exec` |
| `Harness/changes/2026-12-27-v152-r16/**` | 六件套 + `deliverables/`（`runtime-trace.csv`、`rule-ab.csv`、`receipts.csv`、`run-sample.json`、`contract-decision-todo.md`、`call-graph.md`、`evidence/*.json`） |

### 修改（生产代码 2）

| 文件 | 改动 |
|---|---|
| `backend/app/services/ai_application_runtime.py` | `runQuery` 在基础结果（统一/直查、含缓存命中）之后统一调用 `applyApplicationRules(..., filters=filters)`；规则执行不因基础结果缓存命中而跳过 |
| `backend/app/services/ai_application_result_adapter.py` | `runContract` 增补 `ruleCode/ruleVersion/ruleDigest/ruleFactsDigest`；`legacyRunContract` 同名 `null` 字段（`unknown=true` 不变） |

### 修改（测试 2，均落既有测试文件）

| 文件 | 用例变化 |
|---|---|
| `backend/app/tests/integration/test_v152_app_01_l1_joint.py` | 特征测试改写为「已执行」断言（`..._is_stored_and_evaluated_by_execution_end`）；新增 8 例：`test_c03_rule_ab_...`、`test_c03_rule_validity_...`、`test_c04_rule_usesExistingEvaluatorOnce_...`、`test_c04_ruleSummaryMultiUnit_...`、`test_c05_sameAppV2_...`、`test_c06_ruleFailures_...`、`test_c06_ruleScope_...`、`test_c07_restoreV1_threeEnds_...`；新增 `_captureEvidence`（仅 `R16_EVIDENCE_DIR` 设置时落证据 JSON） |
| `backend/app/tests/unit/test_v15_int_04_contract.py` | 新增 3 例：`test_runContract_carriesRuleVersionTrace_andNullWhenNoRule`、`test_ruleExecutionModule_reusesExistingEvaluator_noNewDsl`、`test_ruleRefsOf_strictShape_andEmptySectionIsNoRule` |

> **新增测试文件数 = 0** ⇒ CI 分片文件清单不轮转；**但节点有变更**（1 例改名 + 11 例新增）⇒ 交 B5 按流程登记/重算基线（本包不改 `baseline.csv`）。
> 测试文件行数因复用既有文件超过 800 行（任务硬约束「优先放既有测试文件」优先于拆文件轮转分片），已在 `verification.md` 登记。

## 评审处置摘要

- 代码评审 HIGH：缓存命中跳过规则状态复验/求值 ⇒ **已修**（基础结果缓存只存规则前结果，规则每次请求执行；定义损坏用例在缓存命中下仍 409）。
- 代码评审 MEDIUM：多单位汇总无真实数据覆盖 ⇒ **已补** `test_c04_ruleSummaryMultiUnit_doesNotSumDifferentUnits`。
- 代码评审 LOW：组织回退放宽 ⇒ 改为授权组织求交（无回退）；私有助手复用与测试文件大小 ⇒ 登记说明。
- 安全评审 MEDIUM M1 同上已修；M2 结果缓存无 TTL 为既有机制 ⇒ 风险登记（后续包）。
- 安全评审 LOW：组织求交（已修）、筛选上下文 fail closed（已修，运行时传入已验证 filters）、摘要一致性校验（已修 `RULE_DIGEST_MISMATCH`）、事实 `poNo/poLine` 提升（已修）、payload 复合键（已修）、错误详情仅回原因码（已修）、多规则 409 行为用例（已补）；L4 规则结论覆盖权威口径属已批准规则权限（V2 演练自身即依赖，登记风险与四眼前提）；L8 规则规模上限属 B2 既有治理项（登记后续）。
