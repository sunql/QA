# D2 · INT-05 回退（rollback）与恢复

## 1. 回退代价分级

本包**零迁移**、**零表结构变更**、**零业务写入**（只读查询 + 运行/会话记录）。

| 级别 | 动作 | 影响面 | 生效 |
|---|---|---|---|
| **L0（首选）** | 关 `ENABLE_OPEN_API_DOMAIN_PORT` | 开放面执行端口未装配 ⇒ REST 503 `DOMAIN_PORT_UNBOUND`；外部 MCP 隐藏 `app_query`/`app_evidence`；**内部入口与 Wiki MCP 只读工具不受影响** | 下一个请求（每次读 settings） |
| **L1** | 再关 `ENABLE_AI_APPLICATIONS` | AI 应用面与开放面委托整体关闭（403 `CLIENT_NOT_AUTHORIZED`；应用面路由 404） | 重启/重载 |
| **L2** | 回退代码 | 仅 1 处最小修复（`open_api_errors.py::toMcpToolError` 的 reason code 加性输出）+ 本包测试/归档 | 重新部署 |

> L0 无需重启：`getOpenApiDomainPort()` 与 `mcp_external_guard.isAllowedForExternal`
> 每次请求读 `getSettings()`；测试用 `portSwitch(False)` 即验证该口径。

## 2. 回退后仍然成立的能力（内网独立）

- 内部入口 `/api/v1/ai-applications/...`（A1/INT-04）不依赖
  `ENABLE_OPEN_API_DOMAIN_PORT` ⇒ 关端口后内部查询/取证仍 200
  （`test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore` 与探针
  `portClosed.internalProc/internalProd = 200` 实测）；
- 外部 MCP 的 5 个 Wiki 只读工具不受影响（`wiki_status` 在被撤权客户端甲下仍
  正常返回）；
- 既有内部 REST 面完全不受影响。

## 3. 撤单 / 撤权 / 会话终止 / 版本回退演练

完整演练记录与回执见 `revocation.md` 与 `deliverables/revocation-receipts.json`。

1. **撤授权行**：`DELETE /api/v1/ai-applications/{appKey}/grants/{grantId}` ⇒
   下一次 REST/MCP 查询与**历史运行取证**均 403 `APPLICATION_NOT_AUTHORIZED`；
   另一应用（乙）与内部入口不受影响；
2. **停用客户端甲**：`POST /api/v1/ai-applications/{appKey}/disable`
   （`expectedRevision` 原子切换）⇒ 403 `APP_DISABLED`；重新启用但不补授权 ⇒
   仍 `APPLICATION_NOT_AUTHORIZED`（**已撤授权不复活**）；
3. **恢复授权**：`POST /api/v1/ai-applications/{appKey}/grants`（ROLE READ）⇒
   正例恢复且与内部真值一致；
4. **终止旧会话**：`user_sessions.revoked_at` 置位 ⇒ 旧 Bearer 401
   `AUTH_EXPIRED`（存量 MCP 会话下一次调用同样 401，见既有
   `test_c09_clientCredentialRevoked_bothEndsRejected_auditQueryable`）；
   重新签发会话恢复；
5. **目标工具版本**：应用版本回退（当前发布版本为准，旧版不再解析；见
   `test_v152_c08_appVersionRollback_realPort_oldVersionNotResolved`）；清单引用
   只读工具停用 ⇒ 503 `VERSION_RESOURCES_UNAVAILABLE`（不是未绑定 503）；
   出站连接器版本精确锁定/禁用即失效缓存（既有 `test_v14_p110_external_tools.py`）；
6. **关端口与恢复**：关 `ENABLE_OPEN_API_DOMAIN_PORT`（需重启进程读取配置）⇒
   开放面 503 / MCP 开放面工具隐藏，内部入口 200；恢复开关并重启 ⇒ 正反例重跑通过。

## 4. 停止受影响路径的触发条件

出现以下任一 ⇒ 立即 **L0**（关 `ENABLE_OPEN_API_DOMAIN_PORT`）并记录 runId / 版本：

- 越权（跨应用 / 跨组织 / 跨用户运行号可读）；
- 泄露（响应或审计含明文令牌/密钥/敏感正文）；
- 业务写入（`procurement_chase_*` / `workflow_instance` / `approval_task` 等计数变化，
  或 `writeToolCalls > 0`）；
- 失控外发（`external_tool_*` 审计事件出现未批准目标调用）。

## 5. 回退后必须重跑（恢复验证清单）

```bash
cd backend
export APP_ENV=test
export TEST_DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_v152_d2'
export TEST_NEO4J_URI='bolt://localhost:7688'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v152_int_05_three_ends.py \
  app/tests/integration/test_v152_int_05_revocation.py \
  app/tests/integration/test_v15_int_05_open_api_mcp.py \
  app/tests/integration/test_v15_int_07_int05_rejection.py \
  app/tests/integration/test_v14_p110_delegation.py \
  app/tests/integration/test_v14_p110_external_tools.py \
  app/tests/unit/test_v15_int_05_open_api_domain_port.py \
  app/tests/unit/test_v14_p110_open_api_contract.py
```

- 正例：关端口后 `..._revocationDrill...` 断言 503 + 内部 200；恢复后 200 +
  真值一致；
- 反例：撤授权/停用/会话终止/越权/冒用组织仍拒；
- 既有契约：`test_v15_int_05_open_api_mcp.py` 全绿（含 MCP 写工具不可见/存量会话撤权）。
