# D08 · 执行约束与状态判据（execution-policy.md）

**接收方**：P1-06（通用执行约束）、D05（跨副本复核）、D07（汇总）。
本文是工具调用在「通用执行约束」层面的单点事实；P1-06 落地通用约束时按本文引用，不另行发明判据。

## 1. 工具执行前必须核验的当前态（V9，自 ff8ec459 起）

任何「将要执行工具 handler」的路径，执行前必须按**当前 DB 行**核验：

| 核验项 | 数据源 | 不通过语义 | 已接线位置 |
|---|---|---|---|
| Agent 状态 = ACTIVE | `agent_definition.status` | 409 | `AgentRuntimeService._runInContext`、`AgentOrchestrationToolExecutor._loadActiveAgent` |
| 绑定存在 | `agent_definition.tool_name` + binding cache / 编排 snapshot | 409 | runtime binding cache；编排 `_assertSnapshotBinding` |
| 工具配置 enabled + 存在 | `agent_tool_config.enabled/name`（**执行前 reload_one，populate_existing**） | 409 | runtime `_resolveTool`、编排 `_loadEnabledToolConfig`+`_resolveTool` |
| ACL（对象/层策略） | `agent_access_policy` deny-by-default | 403 | `_enforcePolicies`（两处共用） |
| 许可（数据权限/资产面） | 既有执行层守卫（不属本包） | 各自语义 | 未改动 |

**新实现不得**：从进程内缓存直接判定「工具可用」后执行 handler —— 缓存只能当快路径，不能当证据。

## 2. 写路径纪律（V5）

1. 工具配置写端点（create/update/delete/toggle）：`commit()` **成功后**精确 `invalidate(name)`；提交失败/回滚不得发布任何失效或广播。
2. invalidate 是移除语义（fail-closed）；重建只由下一次执行的 reload_one 完成，**不**做写后读回填。
3. `reload_one` 的 SELECT 必须带 `populate_existing=True`（同会话 identity map 旧属性会吞掉跨连接的停用 —— 实证见 design.md §2.2）。
4. 乐观锁：`updateTool` 校验 `version`；`toggleEnabled` 语义为翻转、无乐观锁（既有设计）⇒ 高并发管理面如需幂等，用 update 端点带 version。

## 3. 在途处置边界（D08.03 交付）

- 执行前核验只约束**新请求**；已进入 handler 的调用**不被中途打断**（无预抢占/取消注入）。
- 需要在途可中断的场景（长查询/多步编排）：使用既有执行上下文取消信号（`raiseIfCancelled`）—— L4 loop 已接线；单步工具 handler 内部未逐一接线（不属本包）。
- 跨副本最终一致：停用后各副本**下一个新请求**即被拒；正在执行的请求自然结束后不再重启。

## 4. 已知判据差异（下游候选，未在本包边界内处理）

- `agent_registry_service.agentToRead` 的 `runnable = status==ACTIVE && 绑定存在`，**未核工具 config enabled** —— 与 `buildProcurementCatalog`（已统一）和执行面存在判据差。该文件不在 D08 任务书 §2 的 5 个定位文件内，按「只做本包代码」未动。**建议**：下游（D02/D10 或 V1.5）把 `agent_tool_config_registry.has(tool_name)` 纳入该派生字段。
- 编排子系统已自带执行前核验（executor `_loadEnabledToolConfig` + run service `_resolveCurrentTool`），本包未重复接线。

## 5. 执行证据契约（FIX-04，交 P1-06 / A02 对齐）

- 工具调用证据：执行上下文 `EvidenceCollector`，kind=`tool_invocation`，payload=`{toolName, toolVersion, executionId}` —— **A02 同一执行号**（从 chat 轮内调起复用外层号；直调自建一把）。
- `AgentRunRead.toolVersion`：执行时核验过的 `agent_tool_config.version` 快照，与证据同源。
- 版本快照来源：`AgentToolAssembly.assemble` 写入 `AgentTool.version`；硬编码注册（非 DB 装配）为 None —— 消费方必须容忍 None。
- payload 不含参数/结果原文（与 l4_trace 同口径）；明细走各自证据（SQL_QUERY 等）。

## 6. 复跑命令（隔离库 v14-d08）

```bash
cd .worktrees/v14-d08/backend
# .env: DATABASE_URL=TEST_DATABASE_URL=...@localhost:5433/qa_metadata_test_v14d08; TEST_NEO4J_URI=bolt://localhost:7688; MILVUS_DB_NAME=qa_v14d08
uv sync --frozen --extra dev && uv run alembic upgrade head
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/unit/test_v14_d08_catalog_runnable.py \
  app/tests/integration/test_agent_tool_runtime_db_driven.py
```

D05 跨副本复核夹具：`backend/app/tests/integration/v14_d08_tool_state_support.py`
（`CountingToolAssembly` 计数桩 / `installCountingAssembly` / `newIsolatedRegistry` /
`disableViaSubprocess` 真·跨进程禁用）。**使用约束**：
1. 只对测试库 `agent_tool_config` 行操作；禁止对任何共享/生产库执行 `disableViaSubprocess`（它按 `backend/.env` 的 `DATABASE_URL` 写库）；
2. 计数桩只替换 handler，不改元数据 —— 跨副本比对只看计数增量；
3. 复核完毕必须把样本工具行删除或复位 enabled（夹具用例自带 teardown 的 invalidate，不做 DB 级清理）。
