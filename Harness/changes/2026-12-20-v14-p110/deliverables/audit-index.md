# P1-10 · 审计索引（§6 专项交付）

## 1. 开放 API / MCP 操作审计现状（T01 登记口径）

| 操作 | 审计事件 | 说明 |
|---|---|---|
| `wiki_status` / `wiki_search` / `wiki_read` / `wiki_graph_insights` / `wiki_graph_communities` | `none` | 只读；无状态变更 |
| `wiki_preview_classify` / `wiki_preview_relations` / `wiki_preview_community_topic` | `none` | 内部 only（未开放外部）；不写库，LLM 调用计量由既有 invoker 路径负责 |
| `wiki_update_dimension` | `learning_feedback_conditional (无 audit_log)` | **缺口登记**：仅 `updatePage` 在 `dimension` 提供时写 `learning_feedback`（非 `audit_log`/outbox） |
| `wiki_update_community_topic` | `none` | **缺口登记**：无任何审计事件（外部已不可达；仅内部路径） |
| `app_query` / `app_evidence`（开放 REST） | `none`（当前未对外启用：委托阻塞） | T03/T06 接通后需按批准方案补请求/拒绝审计；本次未伪造事件 |
| `/mcp/` 外部工具调用 | `none` 业务审计；**拒绝路径**由 `ExternalMcpReadOnlyGuard` 拒绝为 `isError`（HTTP 200） | 可选择在后续接入 `audit_outbox` 记录拒绝；本包未写业务审计表 |

> 说明：T01 完成判据要求「按操作登记…审计事件」——上表如实登记为 `none`/缺口，不把未实现写成已实现。

## 2. 出站连接器审计（T06 已实现，真实 `audit_outbox`）

| event_type | entity_type | 触发 | 关键 payload 字段 |
|---|---|---|---|
| `external_tool_invocation_created` | `external_tool_invocation` | 已登记只读连接器调用成功 | `decision=allowed,outcome=ok,reason=ALLOWED,actorKind=inbound_client,inboundClientId,userId,appId,toolName,target,version,connectorId,connectorDirection=outbound_connector,credentialRefHash,latencyMs,correlationId,cacheHit` |
| `external_tool_denial_created` | `external_tool_decision` | 未登记目标 / 版本不符 / 跨应用调用方 / 凭据不可用 / 已禁用 | `decision=denied,reason∈{UNREGISTERED_TARGET,TOOL_VERSION_NOT_APPROVED,CROSS_APP_CALLER,CREDENTIAL_UNAVAILABLE,CONNECTOR_DISABLED},category,latencyMs,correlationId,...` |
| `external_tool_timeout_created` | `external_tool_decision` | 端口调用超时（单次尝试，无重试） | `outcome=timeout,reason=REQUEST_TIMEOUT,category=TIMEOUT,latencyMs,correlationId,version,...` |
| `external_tool_error_created` | `external_tool_decision` | 端口异常（上游文案脱敏，不进审计） | `outcome=error,reason=UPSTREAM_ERROR,category=DEPENDENCY_UNAVAILABLE,latencyMs,correlationId,...` |
| `external_tool_connector_updated` | `external_tool_connector` | 禁用/撤销连接器（同时清缓存） | `decision=revoked,actorKind=operator,enabled=false,connectorId,appId,toolName,target,version,credentialRefHash,latencyMs,correlationId` |

- 明文凭据**从不**入库审计/报告：仅存 `credentialRefHash = sha256(credentialRef)[:12]`。
- 报告生成：`external_tool_governance.renderAuditReport(payloads)` 只输出白名单字段。

## 3. 检索步骤（脱敏；只读 SQL，仅对隔离/授权环境执行）

```sql
-- 按关联标识查一次出站工具决策链（含拒绝/超时/撤销）
SELECT id, event_type, entity_type, actor, payload->>'decision' AS decision,
       payload->>'outcome' AS outcome, payload->>'reason' AS reason,
       payload->>'category' AS category, payload->>'version' AS version,
       payload->>'latencyMs' AS latency_ms, payload->>'correlationId' AS correlation_id
FROM audit_outbox
WHERE event_type LIKE 'external_tool_%'
  AND payload->>'correlationId' = :correlationId
ORDER BY id;

-- 查某应用某连接器被拒绝/撤销记录（无明文令牌）
SELECT id, event_type, payload->>'connectorId' AS connector_id,
       payload->>'decision' AS decision, payload->>'reason' AS reason,
       payload->>'credentialRefHash' AS cred_ref_hash, created_at
FROM audit_outbox
WHERE entity_type IN ('external_tool_decision', 'external_tool_connector')
  AND payload->>'appId' = :appId
ORDER BY id DESC
LIMIT 100;
```

## 4. 关联标识口径

- 开放 REST 响应/错误：`requestId`（服务端生成 UUID hex）写入响应与错误 `details.requestId`。
- T06：调用方提供 `correlationId`（必填），贯穿调用/拒绝/超时/撤销审计；`latencyMs` 为本次调用耗时（ms）。
- 执行号/运行 id：T04 适配器沿用端口返回的 `executionId`/`runId`（与 A02/A03 契约同名字段；真实绑定待 P1-06/P1-08）。
