# P1-10 · 设计（开放 API 与 MCP）

## 1. 决策总览

| # | 决策 | 采纳 | 否决项与理由 |
|---|---|---|---|
| D1 | 外部 MCP 过滤在哪层做 | fastmcp 组件中间件 `ExternalMcpReadOnlyGuard`（`on_list_tools` + `on_call_tool`） | ❌ 改工具函数内判断（列表发现层不生效）；❌ 全局 `disable`（会破坏 stdio/进程内 10 工具内部能力） |
| D2 | 外部 MCP 身份来源 | 每次 HTTP 请求由 `McpAuthMiddleware` 写入 ASGI `scope`，经 fastmcp `ServerMessageMetadata.request_context` 逐请求读取 | ❌ 只读 `mcpCurrentUser` ContextVar（有状态会话后台 task 快照陈旧，同会话换人/撤销后身份不可靠） |
| D3 | 外部 MCP 白名单范围 | 仅 5 个 `readonly` 工具；预览工具（LLM 调用、未批准）与两个写工具均不开放 | ❌ 只隐藏两个写工具（预览类有外部 LLM 成本面，按 T01「未批准默认不开放」统一拒绝） |
| D4 | 错误分类实现 | 新纯模块 `open_api_errors`（七类枚举 + HTTP 状态保留 + 脱敏 + MCP ToolError 转换） | ❌ 改全局 DomainError handler（会波及既有前端契约）；❌ 每端点各写一套（漂移） |
| D5 | 对照规范化实现 | 新纯模块 `open_api_normalizer`（比较组织/行键/指标/值/单位/版本/定位；忽略文案/顺序/随机 ID） | ❌ 直接比较原始 JSON（随机 requestId/executionId 必不等） |
| D6 | 开放 REST 适配器放哪 | `services/open_api_adapter.py` 单个共享适配器 + 可替换 `OpenApiDomainPort` / `OpenApiDelegationResolver` | ❌ 两个应用各一份适配器（违反「两应用共用适配器」）；❌ 直接调 chat/agent 服务（P1-06/P1-08 未交付，会伪造委托联调） |
| D7 | 委托未就绪时的行为 | 默认 resolver 一律 403 `CLIENT_NOT_AUTHORIZED`（fail-closed），不接受 stub 头/管理员令牌替代 | ❌ 用管理员令牌/默认服务账号放行（任务书明文禁止）；❌ 开放匿名端点（违反 C01） |
| D8 | 开放 REST 错误信封 | 自定义 `APIRoute`（`OpenApiRoute`）统一捕获 `OpenApiException`/`RequestValidationError`/`DomainError`/未知异常并脱敏；`HTTPException` 认证错误保留既有 401 detail 形状 | ❌ 改全局异常处理器（影响全站）；❌ 裸 500 带堆栈 |
| D9 | T06 连接器治理数据面 | 进程内 `ConnectorRegistry` + `IsolatedCredentialVault` + `OutboxService` 审计；无迁移 | ❌ 新增连接器/凭据表（迁移头部 0220 且与 P1-08/其他线并行有冲突风险；T06 只要求独立治理语义） |
| D10 | 连接器缓存失效 | `disable` 同步清空 resolve 缓存并把登记标记为 disabled；版本精确匹配 | ❌ 只改 DB/登记但留旧缓存（旧缓存可绕过禁用）。同 key 不允许不同 connectorId 占用 |
| D11 | T01 映射导出方式 | 静态声明 `open_api_registry` + 独立脚本 `v14_p110_open_api_inventory.py` 对账真实路由/OpenAPI/tools 注册 | ❌ 手写文档表（会漂移）；❌ 只看 OpenAPI（会把重复路由合并、看不到工具） |

## 2. 契约

### 2.1 开放 REST（`/api/v1/open`，当前未对外启用：委托阻塞）

| 操作 | 方法与路径 | 输入上限 | 输出字段（仅授权） | 副作用 | 作用域 |
|---|---|---|---|---|---|
| `app_query` | `POST /api/v1/open/apps/{appId}/query` | question ≤ 2000；filters 仅 organizationCodes/supplierKeys/materialKeys/siteKeys/dateFrom/dateTo（每类 ≤20 个且每个 ≤64 字符；日期 `YYYY-MM-DD` 且 to≥from）；sessionHandle ≤128；timeoutMs 100–30000（默认 10000）；`extra=forbid` | `outcome, answer, facts[{organization,rowKey,metric,value,unit,citations[{documentId,versionId,locator}]}], citations[], appVersion, executionId, runId, requestId` | 只读 | `open:query` + `app.read`（服务端绑定 `OpenApiPrincipal`） |
| `app_evidence` | `GET /api/v1/open/apps/{appId}/runs/{runId}/evidence` | runId ≤128；executionId ≤128 可选；limit 1–100（默认 20）；offset ≥0 | `runId, executionId, appVersion, items[{evidenceId,documentId,versionId,locator,sourceType}], total, limit, offset, requestId` | 只读；每次重验主体与运行归属 | `open:evidence` + `app.read` |

**请求体禁止字段（422）**：`userId`、`roles`、`sql`、`toolUrl`、`appVersion` 及任意未登记字段。
**跨应用/运行号交换**：主体 `app_id != appId` 或端口返回 `runId` 不同/`executionId` 不匹配 ⇒ 统一 404
`RESOURCE_NOT_VISIBLE`（不泄露存在性）。

### 2.2 统一错误分类（T02）

| 类别 `category` | 典型来源 | 保留 HTTP | MCP 表现 |
|---|---|---|---|
| `AUTH_INVALID` | 401 / `AuthFailedError` / 过期/撤销/缺最终用户 | 401 | 握手层 401（`/mcp/` 既有协议）；工具内则 `isError` |
| `SCOPE_INSUFFICIENT` | 403 / `PermissionDeniedError` / `KnowledgeScopeError` / 缺 scope / 外部未批准工具 | 403 | 工具业务拒绝 `result.isError=true`（`[SCOPE_INSUFFICIENT] ...`） |
| `RESOURCE_NOT_VISIBLE` | 404 / `NotFoundError` / 跨应用/未知应用 | 404（不回显资源存在性） | 同上 |
| `INVALID_ARGUMENT` | 422 / `ValidationError` / `ConflictError`(409) | 422/409 | 同上 |
| `RATE_LIMITED` | 429 / `RateLimitExceeded` | 429 | — |
| `TIMEOUT` | `TimeoutError` / `asyncio.TimeoutError` | 504 | 同上（端口超时） |
| `DEPENDENCY_UNAVAILABLE` | 503/`DataSourceError`/`Llm*`/`MilvusError`/未知内部异常 | 503/500（未知为 500 通用文案） | 同上 |

- 所有对外文案经 `redactSecrets` + 去控制字符；未知异常固定文案「依赖服务暂时不可用」，不含堆栈/类名/路径。
- 握手失败（HTTP 401/403/404 或 JSON-RPC 顶层 `error` 无 `result`）与工具业务拒绝（`result.isError=true`）
  由 `isHandshakeFailure` / `normalizeMcpResponse` 明确区分，测试钉住。

### 2.3 三端对照规范化（T02）

- `normalizeOutcome(payload, surface)`：兼容 camelCase/snake_case 与 MCP `result.content[0].text` JSON；
  `facts` 规范化成 `FactRow(organization, rowKey, metric, value: Decimal|None, unit, citations[(documentId,versionId,locator)])`；
  排序按 `(organization,rowKey,metric,value,unit)` 与 citation 三元组；丢弃 answer/requestId/executionId/runId。
- `compareOutcomes(expected, actual, allowedOrganizations, evidenceRequired=True)` 差异码：
  `MALFORMED_FACT`、`REFUSAL_AS_SUCCESS_EMPTY`、`REFUSAL_AS_FACT`、`UNEXPECTED_REFUSAL`、
  `OUTCOME_MISMATCH`、`ERROR_CATEGORY_MISMATCH`、`SCOPE_EXPANSION`、`MISSING_ROW`、
  `VALUE_MISMATCH`、`UNIT_MISMATCH`、`MISSING_CITATION`、`EVIDENCE_VERSION_MISMATCH`、
  `LOCATOR_MISMATCH`、`EXTRA_CITATION`。
- `assertParity` 任一差异抛 `ContractViolation`。

### 2.4 外部 MCP 只读（T05）

- `EXTERNAL_MCP_ALLOWED_TOOLS = {wiki_status, wiki_search, wiki_read, wiki_graph_insights, wiki_graph_communities}`。
- 外部 HTTP/SSE（`/mcp/` 与 `--transport http`，经 `McpAuthMiddleware`）：`tools/list` 仅返回白名单；
  `tools/call` 非白名单（含 `wiki_update_dimension` / `wiki_update_community_topic`）在中间件层
  直接抛 `ToolError("[SCOPE_INSUFFICIENT] 该工具未对外部客户端开放")`，不抵达 handler（零 DB 写）。
- stdio / 进程内直接调用（无 HTTP 请求上下文）：保持原 10 工具与写能力（既有内部路径）。
- 逐请求身份：`McpAuthMiddleware` 写 `scope["qaSystemMcpAuthenticatedUser"]`；`resolveCurrentMcpUser()`
  外部请求只认该 scope 键，缺失 fail-closed（不回退 `MCP_USER_ID`/anonymous）。

### 2.5 外部工具治理与追踪（T06）

- 入站 `InboundClientRef(direction=inbound_client)` 与出站 `ApprovedReadOnlyConnector(direction=outbound_connector, readOnly=True)` 类型/方向分离；互相误传在登记/调用前显式 `TypeError`。
- 版本锁定：注册表 key = `(appId, toolName, target, version)`；请求版本不同 ⇒ `TOOL_VERSION_NOT_APPROVED`。
- 凭据隔离：`IsolatedCredentialVault` 按 `(appId, ref)` 存明文；`resolve(appId, ref)` 只给同应用；审计只记 `credentialRefHash=sha256(ref)[:12]`。
- 禁用：`disable` 标记 `enabled=False` 并清空缓存；后续 `invoke` 以 `CONNECTOR_DISABLED` 拒绝且零调用。
- 审计（`OutboxService`，真实 `audit_outbox` 行，调用方 commit）：
  - 成功：`external_tool_invocation_created` / `external_tool_invocation`
  - 拒绝：`external_tool_denial_created` / `external_tool_decision`
  - 超时：`external_tool_timeout_created` / `external_tool_decision`
  - 上游错误：`external_tool_error_created` / `external_tool_decision`
  - 撤销：`external_tool_connector_updated` / `external_tool_connector`
  - payload 含 `decision/outcome/reason/category/actorKind/inboundClientId/userId/appId/toolName/target/version/connectorId/connectorDirection/credentialRefHash/latencyMs/correlationId/cacheHit`；无明文令牌。

## 3. 配置与数据模型

- **无迁移**：未新增表/列/索引/Alembic 版本（head 仍 `0220`）。
- **无新增环境变量开关**（每个已落地面默认 fail-closed；外部 MCP 只读是服务端不变量，不做可关闭开关）。
- 新增模块：`open_api_registry.py`、`open_api_errors.py`、`open_api_normalizer.py`、
  `open_api_adapter.py`、`external_tool_governance.py`、`mcp_external_guard.py`、
  `api/v1/open_api.py`、`domain/open_api_schemas.py`、`scripts/v14_p110_open_api_*.py`。
- 已知偏离：`external_tool_governance.py` 536 行、`open_api_normalizer.py` 511 行、
  `open_api_adapter.py` 456 行（单职责、<800 行硬顶；登记为已知偏离）。

## 4. 真实阻塞（未代签、未模拟）

| 阻塞 | 依赖 | 影响项 |
|---|---|---|
| 无真实委托客户端/应用版本 | **P1-08 应用版本（未开工）** + **P1-06 执行上下文（并行未合入）** + P0-01 身份授权接入 | T03 全部、C04 完整、C09 客户端撤销、T04 真实领域端口与两应用真值联调 |
| 无已确认样本与真实双应用运行环境 | **P1-09 已确认样本** + G1/G2 签署 + ONT-06 采购只读样本 | T07 三端联验（C06/C07/C08）、T08 真实启动/恢复演练 |
| 无真实外部连接器审批目标 | 业务批准清单（本包不登记任何真实目标） | T06 仅隔离测试连接器；C10 真实连接器部分 |
| 生产部署/签署 | 发布负责人 + G4 | 生产启用结论保持「否」 |
