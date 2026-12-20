# P1-10 · 开放 API 与 MCP · baseline

- **包**：P1-10（第七批 Harness V1.4 · 开放平台牵头）
- **日期**：2026-12-20
- **基线 HEAD**：`e8a82983`（`test(p0-06): 第四次重算 CI 基线`）
  - 任务书写的是 `e7e1eeb0`（更早）⇒ 按任务书「核对实际 HEAD」以当前 HEAD 为准；
    实际基线已包含 D03(#262)、A03(#261)、A02(#260)、D10 等。
- **分支 / 工作区**：`feat/v14-p1-10` / `.worktrees/v14-p110`
- **迁移 head**：`0220 (head)`（A03 占用）。本包**无新增迁移**（未动迁移号）。
- **任务书**：`docs/1211/1214/QA_Batch7_Harness_V1.4/P1-10_开放API与MCP_Harness_V1.4.md`

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| PG 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p110`（独立空库；conftest `alembic upgrade head`；**禁止 5433**） |
| Neo4j | `bolt://localhost:7688`（**绝不可**连 7687） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14p110`；本次用例不需要真实 Milvus，`MILVUS_URI=http://127.0.0.1:19531`（死端口；未动 `default` 库） |
| pytest 互斥 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`（同机多条线串行） |
| 向量同步 | `WIKI_VECTOR_SYNC_ENABLED=0`（测试不触发 embedding/Milvus 写） |
| 业务源 | **未连接**（采购仅脱敏只读演示，不触达生产/业务库） |
| 部署 | **未部署、未放行流量、未 push / 未开 PR / 未合并** |

## 复用判断（逐项）

| 上游 / 既有资产 | 复用内容 | 判定 |
|---|---|---|
| `main.py` `/mcp/` Mount + 合并 lifespan | 挂载、streamable-http 会话与生命周期 | **复用不改结构**（仅在 `open_api` 附近新增 REST 路由，挂载仍在健康检查之后） |
| `api/mcp_auth.py` `McpAuthMiddleware` + `authenticateBearer` | HTTP Bearer 鉴权、403/401 既有协议、`mcpCurrentUser` | **复用并修补**：新增 `scope` 携带本次请求用户（修「有状态会话后台 task 的 ContextVar 快照」导致跨请求身份陈旧） |
| `services/mcp_server.py` 10 个工具与注册 | 现有工具实现、两步预览、合法内部/stdio 能力 | **复用**；新增 fastmcp 组件中间件做外部只读过滤/调用拒绝 |
| `test_mcp_auth.py` / `test_mcp_server.py` | 原匿名/非 Bearer/无效 Bearer/有效 Bearer 握手与 10 工具注册测试 | **保留并增强**：匿名/401/身份链路不动；有效 Bearer 的外部清单断言按 T05 改为「写工具不可见」 |
| `dependencies.authenticateBearer` / `getCurrentUser` | 真实 Bearer 身份链路（401 AUTH_EXPIRED/AUTH_INVALID） | **复用**（开放 API 不接受 stub 头/匿名；`isRealIdentity` 门） |
| `domain.exceptions.statusForError` / `error_payload.redactDomainError` / `redactSecrets` | HTTP 状态映射与密钥脱敏 | **复用**，未另造第二套状态映射 |
| `OutboxService` | 审计 `audit_outbox` 入队（与业务同事务） | **复用**于 T06 连接器决策审计（未新增表） |
| `scripts/route_inventory.py` 展平路由方法 | `iter_route_contexts` + 依赖名校验下限 | **复用思路**（T01 导出脚本自带同类展平与下限检查） |
| `infrastructure.rate_limit.limiter` | slowapi 限流实例与 429 处理器 | **复用**；开放 API 用「客户端 + 最终用户」自定义 key 分桶 |
| D08 工具停用/注册表（`agent_tool_config`） | 版本/禁用/缓存失效语义 | **仅参考未直接改**：T06 独立只读连接器治理模块（默认空注册表 fail-closed；无迁移） |
| P0-01 身份授权（D01） | 角色快照/授权解析 | **未接入真实委托**：T03 依赖 + P1-08 应用版本 + P1-06 上下文 ⇒ 真实阻塞 |
| A02 执行上下文 | executionId/runId/requestId 契约 | **仅契约占位**：T04 领域端口未绑定真实执行入口 ⇒ 真实阻塞 |
| A03 结论↔证据绑定 | evidence 定位符/原因码 | 本包**只消费契约字段**（versionId/locator），未复制其服务 |
| P1-09 已确认样本 / G1/G2 签署 | T07 三端联验样本与真值 | **缺失** ⇒ T07 真实阻塞（未用模拟结果计入 G3） |
| P1-08 应用版本 | 双应用（采购只读 / 生产计划达成率）真实发布版本与运行真值 | **未开工** ⇒ T03/T07/T08 真实阻塞 |

## 既有缺口 / 本包新发现（不改上游边界）

1. **MCP 有状态会话的 ContextVar 身份陈旧（已修，最小改动）**：fastmcp 4.0.3 的
   streamable-http 有状态会话在 initialize 请求创建的后台 task 中跑 `serve_loop`，
   `mcpCurrentUser` ContextVar 是 initialize 时的快照 ⇒ 同一会话换 Bearer / 后续请求
   身份不可靠。修复：`McpAuthMiddleware` 把本次请求用户写入 ASGI `scope`
   （`qaSystemMcpAuthenticatedUser`），`resolveCurrentMcpUser()` 从每条消息附带的
   `get_http_request()` scope 逐请求读取；外部缺身份 fail-closed（不回退 stdio 环境身份）。
   已加集成测试：同会话 alice→bob 身份切换、撤销会话后 401。
2. **Wiki 写工具审计缺口（登记，不越界改）**：`wiki_update_dimension` 只可能写
   `learning_feedback`（无 `audit_log`）；`wiki_update_community_topic` 无任何审计事件。
   T01 映射表如实登记为 `learning_feedback_conditional (无 audit_log)` / `none`。
3. **开放 REST 真实委托/领域端口缺失**：无 P1-08 应用版本表/发布版本与 P1-06 执行上下文
   ⇒ 默认 `UnconfiguredDelegationResolver` 403、`UnboundOpenApiDomainPort` 503，
   未伪造客户端联调；只完成契约、参数/错误、共享适配器与拒绝测试。
4. **T06 只做隔离连接器治理**：未接入任何真实外部系统；默认注册表为空；
   测试只用计数桩连接器（无网络、无实时催交/发送/ERP 写回）。
