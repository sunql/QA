# P1-10 · 作用域与错误表（§6 专项交付）

## 1. 开放 API 主体与作用域

- 主体 `OpenApiPrincipal`（服务端解析，**禁止**调用方在请求体/头中自报）：
  `client_id`、`user_id`（最终用户）、`app_id`（受托应用）、`app_version`（已发布版本）、
  `expires_at`、`scopes`、`allowed_organizations`、`revoked`。
- 作用域：
  | 操作 | 必需 scope | 额外作用域约束 |
  |---|---|---|
  | `POST /api/v1/open/apps/{appId}/query` (`app_query`) | `open:query` | `principal.app_id == appId`；显式 `filters.organizationCodes` ⊆ `allowed_organizations` |
  | `GET /api/v1/open/apps/{appId}/runs/{runId}/evidence` (`app_evidence`) | `open:evidence` | 同上；每次请求重新解析主体并校验 run/execution 归属 |
- MCP 外部 HTTP/SSE（`/mcp/`）仅允许只读工具集合：
  `wiki_status`、`wiki_search`、`wiki_read`、`wiki_graph_insights`、`wiki_graph_communities`。
  `wiki_preview_*`（LLM 调用、未批准）与 `wiki_update_dimension` / `wiki_update_community_topic`（写）不开放。
- 工具/操作登记（版本、输入输出、副作用、审计事件、内部服务）见 `open-api-map.csv` / `open-api-map.json`（481 行：既有内部 REST 面 + 2 条开放 REST 操作 + 10 个 MCP 工具 + `/mcp` 挂载）。

## 2. 统一错误分类（T02）

| category | 触发来源 | HTTP 状态（保留） | MCP 协议表现 | 对外文案样例 |
|---|---|---|---|---|
| `AUTH_INVALID` | 401；`AuthFailedError`；Bearer 过期/无效/撤销；缺最终用户/委托过期/撤销 | 401 | 握手层 HTTP 401（`detail.code=AUTH_EXPIRED/AUTH_INVALID`）；工具内则 `isError=true` | 身份无效或已过期 / 委托已过期 / 缺少最终用户 |
| `SCOPE_INSUFFICIENT` | 403；`PermissionDeniedError`；`KnowledgeScopeError`；缺 scope；外部未批准工具；未登记/禁用连接器 | 403 | 工具业务拒绝 `result.isError=true`（文本 `[SCOPE_INSUFFICIENT] ...`） | 授权范围不足 / 客户端未获授权或委托未生效 / 该工具未对外部客户端开放 |
| `RESOURCE_NOT_VISIBLE` | 404；`NotFoundError`；跨应用 appId/runId；未授权组织过滤 | 404 | 同上 | 资源不存在或无权访问（不泄露存在性） |
| `INVALID_ARGUMENT` | 422 pydantic/FastAPI 校验；`ValidationError`；`ConflictError`(409)；分页越界 | 422 / 409 | 同上 | 请求参数不合法 / 分页参数不合法 |
| `RATE_LIMITED` | 429；`RateLimitExceeded` | 429 | — | 请求过于频繁，请稍后重试 |
| `TIMEOUT` | `TimeoutError`/`asyncio.TimeoutError`；端口超时 | 504 | 同上 | 请求处理超时 |
| `DEPENDENCY_UNAVAILABLE` | 503；`DataSourceError`/`Llm*`/`MilvusError`/`TableAclUnavailable`/`SqlSafetyError`/未绑定端口；未知异常（500 通用） | 503 / 500 | 同上 | 依赖服务暂时不可用 / 领域执行端口未就绪 |

- 错误信封（REST）：`ErrorResponse {success:false, error, detail:null, details:{category, code, requestId, fields?}}`；
  `HTTPException`（认证 401）保持既有 `detail:{code,message}` 形状（不改既有协议）。
- 脱敏：所有对外文案经 `redactSecrets` 且不含堆栈/异常类名/路径/请求体回显。
- MCP 握手失败 vs 工具业务拒绝：
  - 握手/鉴权失败：HTTP 401/403/404，无 session；JSON-RPC 顶层 `error` 无 `result`；
  - 工具业务拒绝：HTTP 200 + `{"result":{"isError":true,"content":[{"text":"[CATEGORY] ..."}]}}`。

## 3. 开放 API 输入上限

| 项 | 值 |
|---|---|
| `question` | 1–2000 字符（去首尾空白后非空） |
| filters 允许键 | `organizationCodes` / `supplierKeys` / `materialKeys` / `siteKeys` / `dateFrom` / `dateTo`（`extra=forbid`） |
| 每类筛选值 | ≤ 20 个，每个 1–64 字符 |
| 日期 | `YYYY-MM-DD`；`dateTo >= dateFrom` |
| `sessionHandle` | ≤ 128 字符 |
| `timeoutMs` | 100–30000（默认 10000） |
| evidence `limit` / `offset` | 1–100（默认 20）/ ≥ 0 |
| 禁止字段 | `userId` / `roles` / `sql` / `toolUrl` / `appVersion` 及任意未登记字段 → 422 |
