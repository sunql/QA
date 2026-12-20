# P1-10 · 可执行 SDK 示例与退出码（§6 专项交付 / T08 部分）

> 真实双应用启动与恢复演练（T08 完整）阻塞：需 P1-08 双应用 + 部署环境；
> 以下示例已按仓库锁定依赖 `httpx` 提供并在单元测试验证脱敏/配置/退出码逻辑，
> **未**在真实双应用上执行、未打印任何真实令牌。

## 1. REST 客户端示例

文件：`backend/scripts/v14_p110_open_api_examples/rest_client_example.py`

```bash
cd backend
OPEN_API_BASE_URL="http://127.0.0.1:8000" \
OPEN_API_BEARER_TOKEN="<测试凭据，不入库/不回显>" \
OPEN_API_APP_ID="app-procurement" \
OPEN_API_QUESTION="哪些订单逾期？" \
.venv/bin/python -m scripts.v14_p110_open_api_examples.rest_client_example
```

流程：健康检查 → `POST /api/v1/open/apps/{appId}/query` → 有 `runId` 时
`GET /api/v1/open/apps/{appId}/runs/{runId}/evidence?limit=5` → 统一错误处理。

可选环境变量：`OPEN_API_RUN_ID`（直接取证）、`OPEN_API_TIMEOUT_SECONDS`（默认 10）。

| 退出码 | 含义 |
|---|---|
| 0 | 成功（查询/取证完成；无 runId 时仅查询） |
| 2 | 缺少必填配置（BASE_URL / BEARER_TOKEN / APP_ID） |
| 3 | 身份/握手被拒（HTTP 401/403/404） |
| 4 | 查询业务拒绝（422/5xx 等，非认证类） |
| 5 | 证据业务拒绝 |
| 6 | 传输错误（连接失败/超时） |

## 2. MCP 客户端示例

文件：`backend/scripts/v14_p110_open_api_examples/mcp_client_example.py`

```bash
cd backend
MCP_BASE_URL="http://127.0.0.1:8000/mcp/" \
MCP_BEARER_TOKEN="<测试凭据，不入库/不回显>" \
MCP_TOOL="wiki_status" \
MCP_TOOL_ARGS="{}" \
.venv/bin/python -m scripts.v14_p110_open_api_examples.mcp_client_example
```

流程：`initialize` → 读取 `mcp-session-id` → `notifications/initialized` →
`tools/list`（校验外部无 `wiki_update_dimension` / `wiki_update_community_topic`）→
`tools/call` → 错误处理。若 `MCP_TOOL` 指定两个写工具，示例在发请求前以退出码 2 拒绝。

可选环境变量：`MCP_TIMEOUT_SECONDS`（默认 10）。注意端点为 `/mcp/` 带尾斜杠
（`/mcp` 无尾斜杠会被 Starlette 307 到 `/mcp/`，鉴权中间件在重定向前不触发）。

| 退出码 | 含义 |
|---|---|
| 0 | 成功（握手、列表、工具调用均成功且 `isError=false`） |
| 2 | 缺少配置 / `MCP_TOOL_ARGS` 非法 JSON / 指定了写工具 |
| 3 | 握手/鉴权被拒（HTTP 401/403/404） |
| 4 | 工具业务拒绝（HTTP 200 + `result.isError=true`） |
| 5 | 协议/传输错误（连接失败、JSON-RPC error、缺 session id） |

## 3. 启动参数（供真实联调时填写；本次未启动服务）

| 参数 | 建议（隔离测试环境） |
|---|---|
| 后端 | `TEST_DATABASE_URL` / `DATABASE_URL` 指向 `qa_metadata_test_v14p110` |
| MCP 端点 | `/mcp/`（streamable-http；Bearer 必填；`/mcp` 无尾斜杠为 307） |
| 隔离标识 | PG `qa_metadata_test_v14p110` @5434；Neo4j `bolt://localhost:7688`；Milvus 逻辑库 `qa_v14p110` |
| 测试凭据 | 由环境注入（示例只读取 `*_TOKEN`，输出脱敏、不打印令牌） |
