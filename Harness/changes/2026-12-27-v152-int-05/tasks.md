# D2 · INT-05 任务清单（tasks）与验收回填

回填口径：**通过** = 有真实测试节点/实跑命令 + 期望/实际一致；**通过（隔离环境）** =
真实代码路径 + 真实 PG + 真实 Bearer/uvicorn 但业务源为合成样本、正式环境未就绪；
**待验** = 缺正式生产/外部授权环境或签署；**复用** = 直接引用同版既有有效证据。

## 1. 分步实施清单（§3）

| 步骤 | 状态 | 落点 / 证据 |
|---|---|---|
| INT-05.T01 建立差异表 | **通过** | `baseline.md`（HEAD `a625768c`、迁移 0233 唯一、开关/隔离/身份/依赖；C01–C09 逐行判定；复用表；新增测试清单交 B5） |
| INT-05.Δ 受限委托三端验证 | **通过（隔离环境）** | 复用 `AiApplicationRuntimeService`（不建第二套）；真实受限 Bearer 身份 + 撤授权/停用/会话终止演练：`test_v152_int_05_revocation.py::test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`、`deliverables/revocation-receipts.json`、`revocation.md`；发现（MCP `tools/list`）/执行（`app_query`）/交付（`app_evidence`）三阶段权限交集：`_assert_delegationAuditMatches` 对照 `runContract.authorizationScope` 与 `open_api_delegation_created` 审计；差异（MCP 拒绝缺 reason code）先 RED 后最小修复 |
| INT-05.T02 定位断点并先交样例 | **通过** | 未配置（端口/委托）、越权、无委托、已停用身份、应用停用的发现与执行拒绝：`test_v152_int_05_three_ends.py::test_v152_t02_rejectionSamples_discoveryAndExecution`、`test_v152_c02_...`；协议版本 `v152-int05-three-ends-v1` + 拒绝样例见 `design.md` §2/§4、`two-apps-three-ends.csv`、`revocation.md`；保留现有只读端口与委托解析（未建第二套运行逻辑） |
| INT-05.T03 增量接入 | **通过（隔离环境）** | 同快照（A1 源表 `src-1`/`plan-1`）两应用 × 三端：`test_v152_int_05_three_ends.py::test_v152_c03_procurement_threeEnds_sameSnapshot_contractAndEvidence`、`test_v152_int_05_three_ends.py::test_v152_c03_production_threeEnds_sameSnapshot_contractAndEvidence`（授权交集 / 运行号 / 行键 / 单位 / 证据版本 / 源摘要 / 降级原因一致）；未绑定 503 vs 业务依赖不可用 503：`test_v152_int_05_three_ends.py::test_v152_c01_c07_unbound503_vs_dependencyUnavailable_andValidityAt`；上游缺陷（B1 `ai_application` 入口未接线）只交消费端契约断言（`UNIFIED_QUERY_NOT_BOUND` 显式一致） |
| INT-05.T04 异常与恢复 | **通过（隔离环境）** | 撤授权/停用甲 + 终止旧会话 + 重试历史取证被拒；乙与内网独立；关端口/恢复；凭据与未授权目标零外发：`test_v152_int_05_revocation.py::test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`、`deliverables/revocation-receipts.json`、`revocation.md` §2–§3（执行前/拒绝时/恢复后三段记录齐） |
| INT-05.T05 完整走查 | **通过（无界面任务：命令 + 原始摘要 + 退出码）** | 同身份依次走内部入口 / REST / MCP 核对两个应用：`test_v152_c03_*` + 探针 `two-apps-three-ends.csv`；停用客户端甲/终止旧会话后复验乙及内网：`test_v152_c04_c06_c08_...` + 探针 `revocation-receipts.json`；SDK 样例真实子进程执行：`deliverables/sdk-example-receipts.json`（退出码 `[0, 0]`） |
| INT-05.T06 执行场景回归 | **通过（隔离环境）/ 正式待验** | 九行覆盖见 §2；新增正反例见 `verification.md`；六份回执见 `two-apps-three-ends.csv`；撤权后不取旧证据见 `test_v152_c04_c06_c08_...`；**夹具结果不替代正式身份**（正式生产/外部授权客户端单列待验） |
| INT-05.T07 跨包联验 | **通过（交接物已交；接收回执待收）** | 向 A1 交 `two-apps-three-ends.csv`（与 `run-contract.json`/`source-map.csv` 同快照同版本，含各端 runId/executionId/rowKeysDigest/sourceDigest）；向 D1 交拒绝样例与 `revocation.md`；向发布负责人交 `two-apps-three-ends.csv`、`revocation.md`、`deliverables/*.json`；**协作方接收回执待收**（单列） |
| INT-05.T08 回退与移交 | **通过（隔离环境）/ 正式待验** | 六组结果按快照/行键/证据一致；区分未认证 401 / 无权 403 / 未绑定 503（`APP_DISABLED` / `APPLICATION_NOT_AUTHORIZED` / `DOMAIN_PORT_UNBOUND` / `VERSION_RESOURCES_UNAVAILABLE` 逐码区分）；撤销后不可取证；关端口不影响内网；回退步骤与重跑清单见 `rollback.md`；不可用依赖保留待验，未改门槛 |

## 2. 验收矩阵回填（C01–C09）

| 编号 | 处置 | 结果 | 证据（测试节点 / 文件） |
|---|---|---|---|
| INT-05.C01 | 复 | **通过**（隔离） | 复用 `test_v15_int_05_open_api_mcp.py::test_c01_domainPortNotConfigured_defaultDenied_notTreatedAsSuccess` / `test_c01_delegationNotEnabled_defaultDenied`（503 `DOMAIN_PORT_UNBOUND` + 运行零行；403 `CLIENT_NOT_AUTHORIZED`）；新增 `test_v152_int_05_three_ends.py::test_v152_t02_rejectionSamples_discoveryAndExecution`（默认端口关：503 + 发现面隐藏 + `MCP_TOOL_NOT_ALLOWED`，不记为联调成功） |
| INT-05.C02 | 复 | **通过** | 复用 `test_v15_int_05_open_api_mcp.py::test_c02_crossAppAndOrgSpoofRejected_withoutLeakingExistence`；新增 `test_v152_int_05_three_ends.py::test_v152_c02_crossAppRunIdAndOrgSpoof_realPort_noLeak`（真实端口：应用 A 读生产 runId 403、跨应用 runId 与不存在同形 404/MCP 同文本、冒用组织 403、真实 admin Bearer 不兜底、自报 admin 头无效、stub 头拒绝） |
| INT-05.C03 | 验 | **通过（隔离环境；统一成功链待 A3 R1 / 证据回查待 A3 R2；正式环境待验）** | 新增 `test_v152_int_05_three_ends.py::test_v152_c03_procurement_threeEnds_sameSnapshot_contractAndEvidence`、`test_v152_int_05_three_ends.py::test_v152_c03_production_threeEnds_sameSnapshot_contractAndEvidence`：六组独立核对业务真值（2 行 60 件 / 110÷150=73.33%）、授权交集（A/P108_PROC_VIEWER、PLANT/P108_PROD_VIEWER）、运行号独立、行键摘要、单位、证据版本、源版本（src-1/plan-1）、应用版本、降级原因；`two-apps-three-ends.csv`；MCP/REST 拒绝语义逐码一致（最小修复 `toMcpToolError` + `test_mcpToolErrorCarriesReasonCode_whenDifferentFromCategory`） |
| INT-05.C04 | 联 | **通过** | 复用 `test_v15_int_05_open_api_mcp.py::test_c04_externalMcpDiscovery_excludesWriteTools_andHidesAppToolsByDefault` / `test_c04_externalMcp_whenEnabled_appToolsVisibleWriteToolsStillHidden` / `test_c04_existingMcpSession_afterClientRevoked_nextCallRejected`（存量 MCP 会话内撤权下一次即拒）；`test_v15_int_07_int05_rejection.py::test_int05_wiki_write_surface_not_reachable_externally`；新增停用/会话终止路径覆盖 |
| INT-05.C05 | 联 | **通过** | 复用 `test_v15_int_05_open_api_mcp.py::test_c05_outboundConnectors_zeroExternalCalls_noSecretInAudit` / `test_c05_inboundAndOutboundTypesAreNotInterchangeable`；`test_v14_p110_external_tools.py`（未登记/错版本/跨应用/禁用缓存失效/审计无明文）；撤销演练断言 `externalToolEvents=0` |
| INT-05.C06 | 验 | **通过（隔离环境）**（正式环境待验） | 新用例 `test_v152_int_05_revocation.py::test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`（停用甲后乙/内部/Wiki 正常、已撤授权不复活）；探针真实子进程执行 SDK 样例（`deliverables/sdk-example-receipts.json`，两应用退出码 0）+ `revocation-receipts.json`；正式生产授权客户端/运维动作待验 |
| INT-05.C07 | 复 | **通过** | 复用 `test_v15_int_07_int05_rejection.py`（拒绝码表 + 端口零调用）与 `test_v15_int_05_open_api_mcp.py::test_c01_*`；新增 `test_v152_int_05_three_ends.py::test_v152_c01_c07_unbound503_vs_dependencyUnavailable_andValidityAt`（未绑定 503 `DOMAIN_PORT_UNBOUND` vs 依赖不可用 503 `VERSION_RESOURCES_UNAVAILABLE` 逐码区分；LLM 不可用答案留空不编造且降级原因显式；重复拒绝不扩权；客户端自报 `validityAt` 422） |
| INT-05.C08 | 验 | **通过（隔离环境）**（正式环境待验） | `test_v152_int_05_revocation.py::test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`（撤权→停用→不复活→恢复→终止会话→关端口/恢复→审计保留/零外发/零业务写入）；`test_v152_int_05_revocation.py::test_v152_c08_appVersionRollback_realPort_oldVersionNotResolved`（应用版本回退 + 目标工具停用 503 依赖不可用）；`deliverables/revocation-receipts.json`、`revocation.md`；连接器版本锁定/禁用复用 `test_v14_p110_external_tools.py` |
| INT-05.C09 | 验 | **通过（隔离环境）**（正式环境待验） | 复用 `test_v15_int_05_open_api_mcp.py::test_c09_threeIdentities_denied503andBoundMatchesInternalTruth` / `test_c09_afterGrantRevoked_cannotFetchEvidence`；新增三端同快照（授权交集/真值）与撤销演练复核（撤权后历史取证 403，不取旧证据） |

## 3. 本轮增量退出条件核对

| 条件 | 结果 | 证据 |
|---|---|---|
| 两个应用六份真实回执齐全 | **通过（隔离环境）** | `two-apps-three-ends.csv`（2 应用 × 内部/REST/MCP = 6 行，含 runId/executionId/授权交集/行键/单位/证据版本/源摘要/降级） |
| 撤权后不取旧证据 | **通过** | `test_v152_c04_c06_c08_...`（撤权/停用后对历史 runId 取证 403，响应无 items）；`revocation-receipts.json::grantRevoked.evidence`；复用 `test_v15_int_05_open_api_mcp.py::test_c09_afterGrantRevoked_cannotFetchEvidence` |
| 夹具结果不替代正式身份 | **遵守** | 回执逐行 `verdict=PASS(isolated)`；正式生产/外部授权客户端、真实运维撤权动作、业务口径签署单列为**待验**；未代签 G4 |

## 4. 遗留阻塞与复跑条件

| 阻塞 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|
| 正式生产/外部授权客户端 + 真实凭据 + 真实运维撤权动作 | 发布负责人 / 平台管理员 | 具备后按 `rollback.md` §5 与 `revocation.md` 重跑并留存生产回执；**禁止在生产试删/试写** |
| B1 `ai_application` 统一查询入口未接线（`UNIFIED_QUERY_NOT_BOUND`） | A1/B1 | 上游接线后复跑三端契约用例，断言该降级原因消失且回执无降级 |
| A3 R1 统一成功（无降级）/ A3 R2 证据回查 | A3 | A3 交付后以同快照重放三端六份回执；本包当前回执显式标降级原因 |
| 真实 Oracle THBI / MES 业务源与时区规则 | 采购/生产负责人 + DBA | 提供获准只读源与映射后复跑；当前隔离源仅验证链路 |
| CI 基线重算（新增 2 integration 文件（9 节点）+ 1 unit 节点） | B5（INT-08） | 合并后统一重算 `baseline.csv` / 分片；本包未改基线 |
| A1/D1/发布负责人接收回执 | A1 / D1 / 发布负责人 | 按 `summary.md` §下游交接回执表回填 |


## 5. 第二批 APP-02 增补专项（R5 / R10）

> 依据：`docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md` §2.1/§2.2；
> D2 独占 **R5 撤权、无主与未知依赖** 与 **R10 发布及撤权**；不另造用户应用目录、
> 不修改问答入口；J04 等未决策略保持待签。

### 5.1 身份样例（先交 APP-02 / A3 / D3）

产物：`identity-samples.csv`、`deliverables/identity-samples.json`（协议
`v152-int05-three-ends-v1`，探针隔离环境真实回执）：

| 身份类型 | 用户 | 角色/组织 | 预期 / 实测 |
|---|---|---|---|
| 普通 | `p108-proc` | `P108_PROC_VIEWER` / A | 200；appVersion=1 STABLE；A 2 行 60 件 |
| 普通双组织 | `p108-proc-ab` | `P108_PROC_VIEWER` / A+B | 200；appVersion=1；A+B 3 行 140 件 |
| 灰度受众 | `p108-proc` | 灰度 audience `userIds=["p108-proc"]` | resolve v2 `hitType=GRAY`；query appVersion=2；真值不变 |
| 稳定非受众 | `p108-proc-ab` | 不在 audience | 灰度期间仍 v1 `STABLE` |
| 撤灰后 | `p108-proc` | 撤灰完成 | 新请求回 v1；真值不变 |
| 无权 | `p108-none` | `viewer` / 无授权 | 403 `APPLICATION_NOT_AUTHORIZED` |
| 撤授权 | `p108-proc` | 撤 `ai_application_grant` | 403 `APPLICATION_NOT_AUTHORIZED`；历史取证亦拒 |
| 停用应用 | `p108-proc` | `ai_application.status=DISABLED` | 403 `APP_DISABLED`；乙正常 |
| 终止会话 | `p108-proc` | `user_sessions.revoked_at` | 401 `AUTH_EXPIRED`；乙正常；新会话可恢复 |

### 5.2 R5 · 撤权、无主与未知依赖

产物：`permission-replay.csv`（策略 × 角色 × 入口 × 回执）。状态：

| R5 子项 | 状态 | 证据 |
|---|---|---|
| 只关闭 AI 上下文（只撤原件）：存量历史整条隔离 vs 数据面保留+授权重算分别留证 | **通过（隔离）** | `test_p0_09_v13_d07_doc.py::test_j04_v152_only_revoke_original_whole_isolates_cited_history` / `::test_j04_v152_only_revoke_original_keeps_data_only_and_continue_question`；**复核通过；J04 策略仍待签**（`J04-decision.md`） |
| 撤原件读取 / 密级 | **通过（隔离）** | `test_p0_09_v13_d07_doc.py::test_j04_revoked_citation_direct_download_is_blocked`；`test_v15_int_07_permission_matrix.py` 文档转发/密级行 |
| 撤组织 / 数据收窄 | **通过（隔离）** | `test_v14_ont06_cache_revocation.py::test_t05_revoke_b_computes_new_query_and_isolates_history` / `test_t05_full_data_revocation_denies_history_read`；`test_p0_09_v13_d07_doc.py::test_j04_v152_data_narrowing_isolates_cited_history`；`test_p0_09_v13_d07_scope.py::test_j03_*` |
| J07 无主 | **通过（隔离）/ 治理角色待验** | `test_session_guard_api.py::TestMessagesEndpointOwnership::test_untagged_legacy_session_blocked` / `TestD06RoleMatrix::test_governance_role_is_not_introduced` / `test_regular_user_ownerless_session_denied_and_not_claimed`；`test_p0_09_t03_public_example.py::TestAdminUnownedAudit`；治理角色 D-02 维持待决 |
| J08 未知依赖 / 恢复 | **通过（隔离）/ 存量口径待验** | `test_v14_d06_history_ownership.py::test_d06_03_missing_dependency_revoked_then_regranted` / `test_d06_04_regrant_restores_all_delivery_surfaces`；`test_v15_int_07_run_visibility.py`（6 节点）；`test_p103_dependency_contract.py`；`test_p103_t02_legacy_baseline.py`；D-03/D-04 维持待决 |
| 复制失败无残留 / 并发副本 | **通过（隔离）** | `test_p0_09_v13_d07_scope.py::test_x01_fork_registration_failure_leaves_no_orphan_after_separate_commit` / `test_j03_*` / `test_x03_copy_then_revoke_then_read_copy_reevaluates_dependencies`；`test_p0_09_batch1_recheck.py::test_x01_fork_registration_failure_leaves_no_orphan` / `test_t03_concurrent_forks_are_isolated_from_source` |
| 生成后取件前撤权 | **通过（隔离）** | `test_p0_07_v13_d05.py::test_d05_03c_evidence_download_barrier_revocation_blocks_claim` / `test_d05_03d_export_in_window_revocation_blocks_byte_delivery` / `03a/03b/03e`；`test_p0_09_batch1_recheck.py::test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes` |
| 跨实例恢复 | **通过（引用 D1 同版证据；生产模块零差异）** | `test_agent_orchestration_worker_claim.py`；`research/test_v14_c03_research_task_lease.py`；`test_p0_07_v13_d05.py::test_d05_01/02` |
| 未决场景不签 G1 | **遵守** | `J04-decision.md` 留签署区；J07/J08 维持待验；本包不代签 |

### 5.3 R10 · 发布及撤权

| R10 子项 | 状态 | 证据 |
|---|---|---|
| 发布/灰度/撤灰：同发布号下界面（应用内入口）、开放 API、MCP 一致 | **通过（隔离）** | `test_v152_int_05_revocation.py::test_v152_r10_grayPublishWithdraw_openApiAudienceAndStable`；`identity-samples.csv`；探针 `identity-samples.json`；复用 `test_v15_int_04_apps.py::test_c05_grayV2_restoreV1_productionStable_revocationNotRestored` |
| 停用 / 撤授权 / 不复活 / 恢复授权 | **通过（隔离）** | `test_v152_int_05_revocation.py::test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`；`revocation.md`；`deliverables/revocation-receipts.json` |
| 跨用户会话 / 运行 / 证据 | **通过（隔离）** | `test_v152_int_05_revocation.py::test_v152_r5_crossUserSameApp_runSessionEvidenceRejected`；复用 `test_v15_int_04_apps.py::test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied` |
| 取件前撤权 | **通过（隔离）** | 同上 R5 行（d05_03c/03d + x02）；开放面撤权后历史取证 403（`revocation.md`） |
| 两应用六份回执同发布号 | **通过（隔离；统一成功待 A3 R1）** | `two-apps-three-ends.csv`（v1 + 同快照 src-1/plan-1；界面=internal/rest/mcp）；A3 R1/R2 未交付部分单列待验 |
