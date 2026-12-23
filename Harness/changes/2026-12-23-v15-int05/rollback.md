# INT-05 回退（rollback）与恢复演练

## 1. 回退代价分级

本包**零迁移**、**无数据写入**（除应用自身的运行/会话记录）⇒ 回退**不需要**
`downgrade`、不需要数据修复。

| 级别 | 动作 | 影响面 | 生效 | 适用 |
|---|---|---|---|---|
| **L0（首选）** | 关 `ENABLE_OPEN_API_DOMAIN_PORT` | 开放面执行端口**立即未装配** ⇒ 授权通过后回到 503 `DOMAIN_PORT_UNBOUND`（默认拒绝） | 下一个请求 | 开放面出现越权/泄露/口径不一致 |
| **L1** | 再关 `ENABLE_AI_APPLICATIONS` | AI 应用管理面与开放面委托**整体关闭**（403 `CLIENT_NOT_AUTHORIZED`） | 下一个请求 | 委托链本身出问题 |
| **L2** | 回退代码 | 撤掉本包改动（新增文件删除 + 修改文件 revert） | 重新部署 | 需要移除开关型能力本身 |

> **L0 不需要重启**：开关通过 `getSettings()` 读取，重启/重载配置即生效。

## 2. 回退后仍然成立的能力（内网独立）

- **内部入口**（`/api/v1/ai-applications/...`，INT-04 #291）**不依赖**本包开关 ⇒
  关掉 `ENABLE_OPEN_API_DOMAIN_PORT` **不影响**内部应用问答与取证。
- **Wiki MCP 只读工具**（`wiki_status` / `wiki_search` / `wiki_read` /
  `wiki_graph_insights` / `wiki_graph_communities`）不受影响 ⇒
  **外部 MCP 发现面仍有 5 个只读工具**（写工具始终不可见）。
- 既有 REST 内部面（非 `/api/v1/open/*`）完全不受影响。

## 3. 恢复演练（撤单 / 撤权 / 版本回退）——**待真实环境执行**

> ⚠️ 以下步骤需要**真实授权客户端**与**运维操作权**，本包**未执行**（见
> `verification.md` §6 阻塞表）。本节是可执行剧本，**不是**已完成记录。

### 3.1 撤单客户端（停一个受托应用）

1. 停用受托应用：`ai_application.status = 'DISABLED'`（或走管理面停用入口）。
2. **预期**：该应用的 REST 与 MCP 请求 ⇒ 403 `APP_DISABLED`；**另一个应用与内部入口正常**。
3. 撤销授权行：`ai_application_grant` 移除 ⇒ 403 `APPLICATION_NOT_AUTHORIZED`。
4. **预期**：已撤销客户端的**下一次**请求（含**存量 MCP 会话**）均拒绝；
   `audit_outbox` 保留 `decision=DENY` 与 `reasonCode`，**最新撤权不被覆盖**。
5. 恢复：把应用改回 `ACTIVE` 并重新授予 ⇒ 重跑关键正反例（正例 200 + 与内部真值一致；
   反例仍拒）。

### 3.2 目标工具版本回退

1. 出站连接器：`ConnectorRegistry.disable(connectorId)` ⇒ **缓存立即失效**
   （旧缓存不能绕过禁用）。
2. **预期**：后续调用 ⇒ 拒绝（`CONNECTOR_DISABLED`），**外部调用为零**；
   审计落 `external_tool_connector_updated`（`decision=revoked`、`enabled=false`、
   `credentialRefHash`，**无明文**）。
3. 回退版本：连接器登记按 `(appId, toolName, target, version)` 精确锁定 ⇒ 旧版本
   **不会**被恢复放行。

### 3.3 终止会话

- MCP 侧：客户端可 `DELETE /mcp/` 结束会话；**服务端不缓存授权** ⇒
  撤销授权后同一会话的下一次调用即拒（已由
  `test_c04_existingMcpSession_afterClientRevoked_nextCallRejected` 在隔离环境覆盖）。
- REST 侧：吊销 `user_sessions` ⇒ 401（既有协议）。

## 4. 停止受影响路径的触发条件（任务书 §6）

出现以下任一 ⇒ **立即 L0**（关 `ENABLE_OPEN_API_DOMAIN_PORT`）并记录
执行号 / 版本 / 影响范围：

- 越权（客户端访问未授权应用 / 组织 / 运行）；
- 泄露（错误信封或审计含凭据、明文业务敏感正文、堆栈）；
- 业务写入（采购/生产零写入被破坏）；
- 失控外发（出站调用超出已批准目标）。

## 5. 回退后必须重跑的用例（恢复验证清单）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152d"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v152d"; export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int_05_open_api_mcp.py \
  app/tests/unit/test_v15_int_05_open_api_domain_port.py \
  app/tests/integration/test_v14_p110_open_api_mcp.py \
  app/tests/integration/test_v14_p110_delegation.py
```

- 正例：L0 关闭 ⇒ `test_c01_domainPortNotConfigured_...` 期望 503（**默认拒绝**）；
- 反例：撤权 ⇒ `test_c09_afterGrantRevoked_cannotFetchEvidence` 期望 403；
- 内部能力独立：`test_v14_p108_runtime.py` 应保持绿。
