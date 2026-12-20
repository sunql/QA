# P1-10 · 任务对照表（T01–T08 / C01–C12）

图例：**复用** = 已有等价实现直接复用；**仅补测** = 不改生产逻辑只补证据；
**实际修改** = 本包最小改动落地；**阻塞** = 真实依赖未交付（未用模拟替代联调）。

## 1. 任务（T01–T08）

| 任务 | 分类 | 结论 / 产物 | 证据（测试节点 / 文件） |
|---|---|---|---|
| **T01** 建立真实映射表 | 实际修改 + 仅补测 | 新增 `services/open_api_registry.py`（10 个 MCP 工具 + 2 个开放 REST 操作 + 表面/暴露/副作用/审计/内部服务登记）；新增 `scripts/v14_p110_open_api_inventory.py` 导出真实路由/OpenAPI/工具注册并逐项对账（写工具/未批准项不进外部白名单）；产物见 `deliverables/open-api-map.csv|json`、`deliverables/openapi.json` | `test_v14_p110_open_api_contract.py::test_mcpSpecs_coverAllTenTools`、`::test_externalAllowlist_isReadOnlyOnly_andExcludesWikiWriteTools`、`::test_openRestOperations_areTwoReadOnlyOps_andRouteMatching`；`test_v14_p110_open_api_mcp.py::test_t01_inventory_matchesRealAppRoutesAndToolRegistry` |
| **T02** 统一错误与对照样本 | 实际修改 | 新增 `open_api_errors.py`（七类统一归类/保留 HTTP 状态/脱敏/握手失败 vs 工具业务拒绝）与 `open_api_normalizer.py`（按组织·行键·指标·值·单位·版本·定位规范化对照，忽略文案/顺序/随机 ID；缺引用/范围扩大/拒绝包装成功空集必失败） | `test_v14_p110_open_api_contract.py::test_errorClassification_*`、`::test_mcpToolErrorDistinguishesBusinessRejection_fromHandshakeFailure`、`::test_normalizer_ignoresWordingOrderAndRandomIds`、`::test_comparator_failsWhenOneCitationMissing`、`::test_comparator_failsWhenScopeExpanded`、`::test_comparator_failsWhenRefusalWrappedAsSuccessEmptySet` |
| **T03** 实施委托授权 | **阻塞（真实）** | 依赖 **P1-08 应用版本（未开工）+ P1-06 执行上下文（并行未合入）+ P0-01 接入**：无真实客户端/受托应用到版本解析。已落地 fail-closed 占位（`UnconfiguredDelegationResolver` → 403 `CLIENT_NOT_AUTHORIZED`）与适配器主体二次校验（缺最终用户/过期/撤销/跨应用 appId/缺 scope），**未用管理员令牌替代委托联调** | 部分：`test_v14_p110_open_api_adapter.py::test_principalValidation_rejectsBeforePortCall`、`::test_c02_missingFinalUserOrExpiredDelegation_rejected_noServiceAccountFallback`、`::test_evidence_revalidatesPrincipalEachCall`；真实委托联调未做 ⇒ 交 P1-08/P1-06 接收方联调 |
| **T04** 接入只读 REST | 实际修改（可独立部分）+ **阻塞（真实联调）** | 新增 `api/v1/open_api.py` + `domain/open_api_schemas.py` + `services/open_api_adapter.py`：两应用共用适配器、委托主体绑定、问题/筛选/分页/超时上限、按客户端+用户分桶限流、错误无堆栈/密钥、拒绝零领域执行、证据每次重鉴权与跨应用 runId 404。真实领域端口未绑定（`UnboundOpenApiDomainPort` 503），委托未就绪默认拒绝 ⇒ **未对外启用** | `test_v14_p110_open_api_adapter.py`（11 例）、`test_v14_p110_open_api_mcp.py::test_t04_*`（5 例）、`::test_c01_restAndMcp_rejectMissingAndExpiredCredentials_noDomainExecution`；真实双应用联调阻塞 |
| **T05** 接入只读 MCP | 实际修改（只读拒绝部分）+ 复用 | 复用 `/mcp/` streamable-http 与生命周期；新增 `services/mcp_external_guard.py` 中间件：外部 `tools/list` 仅 5 个只读工具（无两个 Wiki 写工具、预览工具不开放），直接点名写工具工具业务拒绝且零写入；stdio/进程内保留 10 工具与写能力；修复有状态会话逐请求身份（ASGI scope 传递），外部不回退 stdio 环境身份 | `test_v14_p110_open_api_mcp.py::test_c05_externalToolsList_excludesWikiWriteTools_andDirectCallDenied`、`::test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity`；既有 `test_mcp_auth.py`（匿名 403/非 Bearer 403/无效 401/有效握手身份）与 `test_mcp_server.py`（10 工具/写工具内部路径）保持通过 |
| **T06** 外部工具治理与追踪 | 实际修改（可独立部分） | 新增 `services/external_tool_governance.py`：入站客户端 vs 出站连接器类型分离；只读连接器注册/版本精确锁定/凭据按应用隔离（仅服务端引用解析）/禁用清缓存；请求·拒绝·超时·错误·撤销经 `OutboxService` 写真实 `audit_outbox`（含授权决定、耗时、版本、correlationId，无明文令牌）。默认空注册表 fail-closed；只用隔离计数桩连接器 | `test_v14_p110_external_tools.py`（6 例）与 `test_v14_p110_external_tools.py` 单元 6 例（`test_registry_*`/`test_vault_*`/`test_renderAuditReport_*`/`test_inboundAndOutboundDirectionsAreDistinct`）；真实外部连接器未批准 ⇒ 不接真实系统 |
| **T07** 三端联验 | **阻塞（真实）** | 需 P1-09 已确认样本 + 真实双应用环境（P1-08）+ ONT-06 采购真值；本包未产生任何三端真实差异/真值回执，**未将模拟结果计入 G3**；提供 `deliverables/three-end-result.json` 阻塞模板（字段 unknown，不写 0/假值）与对照器 | `test_v14_p110_open_api_contract.py` 对照器单测；三端真实联验：未执行（阻塞） |
| **T08** 发布示例与回退演练 | 部分（示例可交接）+ **阻塞（真实演练）** | 提供可执行 REST/MCP 客户端示例（读环境测试凭据、脱敏回执、退出码、错误处理、写工具前置拒绝）：`backend/scripts/v14_p110_open_api_examples/{rest_client_example,mcp_client_example}.py`；回退方案见 `rollback.md`。真实服务启动/双应用恢复演练需 P1-08 双应用与部署环境 ⇒ 未执行 | `test_v14_p110_examples.py`（3 例）；真实启动演练阻塞 |

## 2. 验收矩阵（C01–C12）

| 编号 | 状态 | 绑定测试 / 说明 |
|---|---|---|
| **C01** 无凭据/过期凭据访问 REST 与 `/mcp/` | **通过（独立部分）** | `test_v14_p110_open_api_mcp.py::test_c01_restAndMcp_rejectMissingAndExpiredCredentials_noDomainExecution`：REST 403（stub 头亦拒）/401 AUTH_EXPIRED；`/mcp/` 403/401 且无 session；端口调用 0 |
| **C02** 有效客户端缺最终用户或委托过期 | **部分（契约单测；真实客户端阻塞）** | `test_v14_p110_open_api_adapter.py::test_c02_missingFinalUserOrExpiredDelegation_rejected_noServiceAccountFallback`（401 AUTH_INVALID、零端口调用、无服务账号回退）；真实委托客户端需 P1-08/P1-06 |
| **C03** A 用户请求 B 或伪造角色 | **部分** | `test_t04_invalidParamsAndScopeExpansion_rejectedBeforeDomainExecution`（请求体 `userId`/`roles` 等 422，不回显输入）、`test_c01_*`（X-User 角色头不能替代真实 Bearer）；生产主体完全由服务端解析。完整跨用户数据隔离需真实委托客户端 |
| **C04** 采购身份访问生产应用或交换 runId | **部分** | `test_t04_crossAppRunIdAndRevokedEvidence_rejected`：主体 app 与路径 app 不一致 404、端口返回他应用 runId 404，且不泄露存在性；`test_t04_defaultFailClosed_*` 默认统一 403。完整采购/生产双应用需 P1-08 |
| **C05** 外部 tools/list 与直接调用两 Wiki 写工具 | **通过** | `test_c05_externalToolsList_excludesWikiWriteTools_andDirectCallDenied`：外部清单 == 5 只读工具（无两写工具）；直接点名返回 `isError=true`（`SCOPE_INSUFFICIENT`）且真实 PG 中 `wiki_page.dimension`/`knowledge_community.topic` 写入数为 0；`test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity` 验证逐请求身份/不回退 stdio 身份/撤销后 401 |
| **C06** 同题三端询问 A 逾期与供应商甲 | **阻塞（真实）** | 需 P1-09 确认样本 + 真实双应用/ONT-06 真值 + 三端真实回执；未执行（未伪造 2 行 60 件/1 行 30 件结果） |
| **C07** 生产双行及零总计划 73.33% / 无数据 | **阻塞（真实）** | 需 P1-08 生产计划应用真实发布版本与演练数据签署；未执行 |
| **C08** 证据失权后按旧句柄查询 | **阻塞（真实）** | 需真实委托/客户端撤销链路；本包已实现证据每次重鉴权（`test_evidence_revalidatesPrincipalEachCall`、`test_t04_crossAppRunIdAndRevokedEvidence_rejected` 撤销后 401）但未做真实双应用旧句柄联验 |
| **C09** 保持 MCP 会话并撤销客户端再发 REST | **部分（用户会话撤销已测；客户端撤销阻塞）** | `test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity`：保持 MCP session 撤销用户会话后同会话下一请求 401；客户端/委托撤销需 P1-08/P1-06 |
| **C10** 未批准连接器、错用凭据、禁用工具 | **部分（隔离连接器通过；真实连接器阻塞）** | `test_v14_p110_external_tools.py`（集成）：未登记目标零调用、跨应用调用/凭据拒绝、错版本拒绝、禁用清缓存后仍拒绝（缓存不可绕过）、撤销审计；`test_v14_p110_external_tools.py`（单元）缓存失效断言。无批准真实外部目标 ⇒ 未接真实连接器 |
| **C11** 非法参数、超限和依赖超时 | **部分（契约与超时通过；依赖真实模型/检索超时阻塞）** | `test_t04_invalidParamsAndScopeExpansion_rejectedBeforeDomainExecution`（≥7 类非法体 422，零端口调用）、`test_t04_timeoutAndDependencyErrorClassification_noLeak`（504 TIMEOUT 单次调用不重试；500 脱敏无堆栈/密钥）、`test_queryTimeout_mapsToTimeoutCategory_noRetry`、`test_errorClassification_rateLimitedAndConflictPreserveStatus`。真实依赖超时需联调环境 |
| **C12** 停客户端甲并回退工具版本 | **部分（连接器侧通过；客户端侧阻塞）** | `test_c12_disableAppA_keepsAppBUnrelated_andCredentialRevokeNotRestored`：停甲后乙无关能力正常；撤销凭据不复活；`test_registry_disable_invalidatesCache_andOldVersionNotRestored`。真实双客户端/内部问答对照需 P1-08 与部署环境 |

## 3. 交付面分类汇总

- **已复用（未改或最小修补）**：`/mcp/` 挂载与 lifespan、`McpAuthMiddleware`（修补逐请求 scope 身份）、`mcp_server` 10 工具、`authenticateBearer`、`statusForError`/`redactSecrets`、`OutboxService`、`rate_limit.limiter`、既有 `test_mcp_auth.py`/`test_mcp_server.py` 链路。
- **仅补测**：既有匿名/无效/有效 Bearer 链路（保留原测试，仅更新有效 Bearer 中外部清单断言）；`test_mcp_server.py` 保留 10 工具注册与内部写路径回归。
- **实际修改**：新增 8 个生产模块 + 2 个脚本（inventory）+ 2 个客户端示例；修改 `mcp_auth.py`/`mcp_server.py`/`main.py`/`_testapp.py`；新增 4 个 unit 文件 + 2 个 integration 文件 + 1 个 support 文件。
- **真实阻塞**：T03（P1-08 未开工 + P1-06 并行未合入）、T07（P1-09 确认样本 + 真实双应用 + ONT-06 真值）、T08 真实启动/恢复演练；C06/C07 全阻塞，其余 C 编号的「真实客户端/真实连接器/真实双应用」部分阻塞（详见上表）。未代签 G1/G2/G4，未将模拟结果计入 G3。
