# P1-10 · 回退与恢复对账

## 0. 迁移与数据兼容

- **无新增迁移**（alembic head 仍 `0220`）；无新表/列/索引 ⇒ 回退**不需要** downgrade，无需旧数据兼容脚本。
- **无持久化凭据**写入本包代码（T06 `IsolatedCredentialVault` 仅进程内，测试用隔离值；审计只写
  `credentialRefHash`，不落明文）；重启后注册表/凭据库为空 = fail-closed。
- 本包改动均为代码层；未部署生产、未放行流量、未 push/合并。

## 1. 回退触发条件

- 出现任何越权读取/写入、外部 MCP 暴露非白名单工具、跨应用凭据可用、
  禁用后缓存仍放行、错误响应泄露堆栈/令牌、或 G4 验收要求回退。

## 2. 回退步骤（不关闭全站鉴权）

1. **关闭外部面（保留内部鉴权与健康检查）**
   - 开放 REST：默认 `UnconfiguredDelegationResolver` 已 fail-closed 403（未对外启用）；
     若曾注入 resolver/port，撤销挂载或恢复默认依赖即可，不触碰全站 auth。
   - 外部 MCP：**不要**把 `/mcp/` 的 `McpAuthMiddleware` 或 `ExternalMcpReadOnlyGuard`
     一并回退成旧行为（旧行为外部 `tools/list` 含 2 个写工具）。紧急处置优先：
     ① 将 `EXTERNAL_MCP_ALLOWED_TOOLS` 收窄/置空后重部署；或 ② 在反代层拒绝外部
     `/mcp/` 流量，同时保留内部 REST/stdio 鉴权链路。
   - T06 连接器：默认注册表为空即全部拒绝；运行时应 `disableConnector`（记 `revoked` 审计并清缓存）
     或进程重启（内存注册表清空，fail-closed）。
2. **终止相关会话与失效缓存**
   - 用户会话：`UPDATE user_sessions SET revoked_at = now() WHERE ...`（或既有登出链路）；
     后续 `authenticateBearer` 即刻 401（已验证：撤销后同 MCP 会话下一请求 401）。
   - MCP 有状态会话：重启后端（或客户端 `DELETE /mcp/`）终止 streamable-http session task；
     下一次请求必须重新携带有效 Bearer。
   - T06 缓存：`ConnectorRegistry.disable` 即时 `_cache.clear()`；重启亦清空。
3. **保留脱敏审计**
   - `audit_outbox` 中 `external_tool_*` 行保留（无明文令牌，按 `correlationId` 检索）；
     不清理、不脱敏改写历史行。
4. **复核其他入口与健康**
   - `GET /api/v1/health` → 200 `{"status":"ok"}`；
   - 内部 MCP 10 工具（stdio/进程内）与写路径回归：`test_mcp_server.py`；
   - 既有 Bearer 鉴权：`test_mcp_auth.py`（匿名 403 / 非 Bearer 403 / 无效 401 / 有效握手）；
   - 既有 REST 路由/鉴权：`test_route_auth_guard.py`、`test_app_wiring.py`、
     `test_v14_d09_route_dedup.py`（本包未动既有路由行为，仅新增 2 条 `/api/v1/open/*` 与 1 个中间件）。

## 3. 恢复前后对账（回退演练检查表；真实双应用演练阻塞）

| 检查项 | 回退前（启用/本包） | 回退后（预期） | 本次证据 |
|---|---|---|---|
| 外部 MCP `tools/list` | 5 个只读工具（无写工具） | 仍只读或外部关闭（**不得**回到 10 工具含写） | 集成测试固定 5 只读；真实演练阻塞 |
| 外部 MCP 写工具直接调用 | `isError=true`，DB 写入 0 | 仍拒绝或外部关闭 | `test_c05_*`（真实 PG 写入 0） |
| 内部 MCP 工具 | 10 工具、写路径可用 | 不变 | `test_mcp_server.py` 通过 |
| 开放 REST 默认 | 403 `CLIENT_NOT_AUTHORIZED` | 403 / 路由移除 | `test_t04_defaultFailClosed_*` |
| 其他应用/内部 REST | 不变 | 不变 | `test_route_auth_guard.py`/`test_app_wiring.py` 通过 |
| T06 启用连接器 | 注册表=0（无批准目标） | 0（fail-closed） | 默认构造 `ConnectorRegistry()` 为空 |
| 撤销凭据恢复 | 不可用 | **不复活**（需显式重新登记/存凭据） | `test_c12_disableAppA_keepsAppBUnrelated_andCredentialRevokeNotRestored` |
| 撤销后旧令牌 | 401 | 401 | `test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity` |
| 健康检查 | 200 ok | 200 ok | 未改 health；路由守卫测试通过 |
| 审计保留 | `audit_outbox` 行（脱敏） | 保留可查 | T06 集成测试查询真实 PG 行 |

> 真实服务启动/双应用恢复演练（T08 完整）需 P1-08 双应用与部署环境 ⇒ **阻塞未执行**；
> 上表基于隔离环境与真实 PG 的自动化验证，不冒充生产演练回执。
