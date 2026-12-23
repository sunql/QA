# INT-05 任务清单（tasks）与逐条状态

回填口径：**通过** = 有真实测试节点 + 期望/实际一致；**待验** = 缺真实授权环境
或外部依赖；**阻塞** = 需他人交付。

| 编号 | 任务 | 状态 | 落点 / 证据 |
|---|---|---|---|
| INT-05.Δ | 追踪 `getOpenApiDomainPort` 与依赖覆盖，先验证拒绝再绑定获准只读服务 | **通过** | `baseline.md` §1（静态 grep + 运行期双证：生产零覆盖、恒返回未绑定端口）；`open_api_domain_port.py` |
| INT-05.T01 | 建立差异表（入口/调用链/数据读写/权限/开关/测试） | **通过** | `baseline.md` §2–§3 |
| INT-05.T02 | 对比注册表、实际发现结果和开放路由；固定「未配委托或领域端口」的输入与断言 | **通过** | `test_c01_domainPortNotConfigured_defaultDenied_notTreatedAsSuccess`（503 `DOMAIN_PORT_UNBOUND`）；`test_c01_delegationNotEnabled_defaultDenied`（403）；`test_c04_externalMcpDiscovery_...`（默认关 ⇒ 开放面工具外部不可见）；`v14_p110_open_api_inventory.py` 对账 `violations == []` |
| INT-05.T03 | 复用委托解析并接通应用执行端口，服务端取权限交集 | **通过** | `open_api_domain_port.py`（端口复用 `AiApplicationRuntimeService` ⇒ 执行期二次解析）；`test_c09_threeIdentities_...`、`test_c02_crossAppAndOrgSpoofRejected_...`、`test_int05_delegationResolver_intersectionIsServerSide` |
| INT-05.T04 | 复用统一业务服务接 `app_query` 与 `app_evidence`；采购和生产分别跑内部/REST/MCP | **通过（隔离环境）** | `test_c03_procurement_threeEnds_agree_onRowsMetricsAndCitations`、`test_c03_production_threeEnds_agree_onRatioAndUnit`（六组对照） |
| INT-05.T05 | 过滤外部发现并在调用和取证时重验；点名 Wiki 写工具、存量会话中撤销客户端 | **通过** | `test_c04_externalMcp_whenEnabled_appToolsVisibleWriteToolsStillHidden`、`test_c04_existingMcpSession_afterClientRevoked_nextCallRejected`、`test_c09_afterGrantRevoked_cannotFetchEvidence` |
| INT-05.T06 | 锁定连接器审批目标、版本与凭据引用；未批准目标/跨应用凭据/已禁用连接器 | **通过（复用既有实现 + 补验收断言）** | `test_c05_outboundConnectors_zeroExternalCalls_noSecretInAudit`、`test_c05_inboundAndOutboundTypesAreNotInterchangeable`；既有 `test_v14_p110_external_tools.py`（12 例）复用 |
| INT-05.T07 | 跨模块联验：停客户端甲 ⇒ 乙与内网正常；交 G4 双应用三端回执 | **部分通过 / 待验** | 停用一侧不影响另一侧的**既有**证据：`test_v14_p110_delegation.py::test_c12_disableClientA_clientBUnaffected_andVersionRollback`、`test_v14_p110_external_tools.py::test_c12_disableAppA_keepsAppBUnrelated_andCredentialRevokeNotRestored`；**真实客户端停用 + 真实回执 ⇒ 待验**（缺真实授权环境） |
| INT-05.T08 | 撤单客户端及目标工具版本、终止会话、内网保持独立；恢复后重跑关键正反例 | **部分通过 / 待验** | 本包覆盖「撤授权 ⇒ 下一次请求（含存量 MCP 会话）拒绝」与「连接器禁用 ⇒ 零调用、缓存不复活」；**「撤单客户端 + 终止会话 + 版本回退」的完整演练 ⇒ 待验**（需真实授权环境与运维操作权） |

## 验收矩阵回填（C01–C09）

| 编号 | 场景 | 结果 | 证据（测试节点） |
|---|---|---|---|
| INT-05.C01 | 未配委托或领域端口 | **通过** | `test_c01_domainPortNotConfigured_defaultDenied_notTreatedAsSuccess`（503 `DOMAIN_PORT_UNBOUND`，且 `ai_application_run` 零行 ⇒ 零业务执行）；`test_c01_delegationNotEnabled_defaultDenied`（403 `CLIENT_NOT_AUTHORIZED`） |
| INT-05.C02 | 应用A访问生产运行号、冒用组织 | **通过** | `test_c02_crossAppAndOrgSpoofRejected_withoutLeakingExistence`：跨应用 403 `APPLICATION_NOT_AUTHORIZED`；冒用组织 B 403 `SCOPE_INSUFFICIENT`；不存在的应用与无权**同形状**（不泄露存在性） |
| INT-05.C03 | 采购和生产分别跑内部、REST、MCP | **通过（隔离环境）** | `test_c03_procurement_threeEnds_agree_onRowsMetricsAndCitations`、`test_c03_production_threeEnds_agree_onRatioAndUnit`：行键 / 指标 / 数值 / 单位 / 引用版本 / 应用版本三端一致；生产 110/150 = 73.33% |
| INT-05.C04 | 点名 Wiki 写工具、存量会话中撤销客户端 | **通过** | `test_c04_externalMcp_whenEnabled_appToolsVisibleWriteToolsStillHidden`（写工具不可见 + 点名调用 `isError`）；`test_c04_existingMcpSession_afterClientRevoked_nextCallRejected`（**同一 MCP 会话**内撤销后下一次调用即拒） |
| INT-05.C05 | 未批准目标、跨应用凭据、已禁用连接器 | **通过** | `test_c05_outboundConnectors_zeroExternalCalls_noSecretInAudit`（三次拒绝，`calls == []`，审计无明文秘密）；`test_c05_inboundAndOutboundTypesAreNotInterchangeable` |
| INT-05.C06 | 执行 SDK 示例后停用客户端甲 | **待验** | 本包交付 SDK 样例 `backend/scripts/v15_int_05_open_api_client_example.py`（可执行、脱敏回执）；**真实客户端停用后的真实回执 ⇒ 缺真实授权环境**（阻塞见 `verification.md` §4） |
| INT-05.C07 | 权限不足或依赖不可用时重复首个相关场景 | **部分通过** | 权限不足：C02/C09 已覆盖（重复调用仍拒，**不扩权**）；依赖不可用：端口未装配 ⇒ 503（C01）。**真实依赖故障演练 ⇒ 待验** |
| INT-05.C08 | 撤单客户端及目标工具版本、终止会话、内网保持独立 | **部分通过 / 待验** | 本包覆盖「撤授权 ⇒ 取证被拒」「连接器禁用 ⇒ 零调用」；**「撤单 + 终止会话 + 版本回退」完整恢复演练 ⇒ 待验** |
| INT-05.C09 | 无权 / 已授权未绑定 / 已授权已绑定 | **通过（隔离环境）** | `test_c09_threeIdentities_denied503andBoundMatchesInternalTruth`：无权 403、已授权未绑定 503、已授权已绑定 **与内部真值一致**（`A:PO01:10` / `A:PO04:10`，各 30 件，单位「件」，应用版本一致）；`test_c09_afterGrantRevoked_cannotFetchEvidence`：撤权后查询与取证**均**拒绝 |

## 关口与交接

| 关口 | 本包交付 | 状态 |
|---|---|---|
| G4 双应用与开放接口 | D 侧：两应用三端（内部/REST/MCP）一致性证据、拒绝语义、端口契约核对、SDK 样例 | **证据已交，G4 未签**（A 线须交真实应用与业务确认；缺真实授权环境） |
| OPS-02 取接入状态 | 开关名与装配口径：`ENABLE_OPEN_API_DOMAIN_PORT` + `ENABLE_AI_APPLICATIONS`（默认关） | 已登记 |
