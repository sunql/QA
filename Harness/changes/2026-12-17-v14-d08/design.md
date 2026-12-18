# D08 · 设计（design）

## 1. 缺陷模型

```
admin 停用工具（正式写路径 toggleEnabled / update / delete）
        │  flush + outbox（事务提交）
        ▼
┌─ 本进程 ─────────────────────────┐   ┌─ 另一副本 ─────────────┐
│ registry._tools 仍持有旧装配      │   │ registry 缓存完全无感   │
│ AgentToolConfigService 从不       │   │ （invalidate 是进程内   │
│ 调 registry.invalidate()          │   │   动作，无广播机制）    │
│ _resolveTool: cache hit ⇒ 直用    │   │ cache hit ⇒ 直用       │
└──────────────────────────────────┘   └────────────────────────┘
        ⇒ 停用后新请求照常执行 handler（层2、层3 双缺陷）
```

关键洞察：**invalidate 是进程内动作**，就算把写路径全部接上，跨副本仍无效。
所以唯一能同时覆盖层2/层3 的正确位置是「执行前核验当前态」（V9 原话）；
invalidate 接线（V5）只负责让进程内 `get/has/all` 快路径与 DB 同步。

## 2. 修复设计（最小增量）

### 2.1 执行前核验（V9）— `agent_runtime_service._resolveTool`

- 旧：cache hit 直接 `get`；miss 才 `reload_one`。
- 新：**无条件先 `reload_one(session, name)` 再 `get`**；`None` ⇒ 409
  `tool_unbound_or_disabled`（文案不变）。
- 与编排 executor（`agent_orchestration_tool_executor._resolveTool`）同口径
  —— 同一语义两处实现本就应一致。
- 代价：每次工具执行一次按名索引 SELECT（`uq_agent_tool_config_name`）；
  编排路径早已如此，无新增量级。
- 失效钩子方案被否决：钩子只能覆盖同进程，层3 依旧穿透。

### 2.2 reload_one 防 identity map 旧值 — `agent_tool_config_registry.reload_one`

- SELECT 加 `.execution_options(populate_existing=True)`。
- 依据（实证）：session 工厂 `expire_on_commit=False` + 弱引用 identity map
  —— 若 ORM 行对象仍被强引用（未被 GC），普通 select 会**保留旧对象属性**
  返回（同会话内 `enabled` 仍是旧值）⇒ 核验静默失效。当前态核验必须强制刷。
- 对既有调用方（编排 run service / executor）语义只强不弱：多刷一次同值。

### 2.3 提交成功后精确失效（V5）— `api/v1/agent_tools.py`

- `commit()` 成功之后 `_invalidateAfterCommit(name)`（create/update/delete/toggle 四端点）。
- 位置在 API 层而非 service 层：commit 在 API 层；「回滚不发布」= 抛错/
  回滚路径不会走到失效语句。
- invalidate 是移除语义（fail-closed）：重启用后缓存缺位，下一调用的
  reload_one 重建 —— 安全侧倾斜，不做「重建缓存」的写后读。

### 2.4 目录 runnable 判据统一（D08.03）— `agent_catalog.buildProcurementCatalog`

- `runnable = (str(row.status) == AgentStatus.ACTIVE.value) and config.enabled`
- 与 docstring 原意一致（原文已写「且 status=active」，代码漏了）；
  config 存在时能力说明（tool 描述/数据层）仍展示（保留既有行为）。
- 执行面判据不变：`_runInContext` 的 status 门禁（409）+ 绑定门禁（409）+
  工具核验（409）+ ACL（403）。

### 2.5 工具执行证据挂 A02 执行号（FIX-04）

- `AgentTool` 增量字段 `version: int | None`（硬编码注册为 None，向后兼容）；
  `AgentToolAssembly.assemble` 装配时写 `config_row.version` 快照。
- `_runInContext` 在 `currentOrNewExecution()` 之后、handler 之前调
  `_recordToolInvocationEvidence(tool, execution)`：
  - 写入当前执行上下文的 `EvidenceCollector`，kind=`tool_invocation`，
    payload=`{toolName, toolVersion, executionId}`（同一把执行号）；
  - 纯观测（异常只 warning，不打断执行）；不含参数/结果原文（l4_trace 同口径）。
- `AgentRunRead` 增量字段 `toolVersion`（camelCase `toolVersion`；默认 None，
  不破坏既有构造点）。

## 3. 影响面

| 面 | 评估 |
|---|---|
| 性能 | 工具执行 +1 次主键 SELECT/次；编排路径同型（已存在）；目录/管理面不变 |
| 契约 | `AgentRunRead` +1 可空字段（camel）；`/agent-tools` 响应形状不变 |
| 行为 | 停用/删除即刻对**新请求**生效（含跨副本）；已 in-flight 的 handler 不中断（无预抢占） |
| 单测 | `test_agent_runtime_service._runtime` 等手搓 registry 处 stub `reload_one`（无 DB）；`TestResolveToolAsync` 按 V9 新 spec 更新；`test_agent_runtime_api` 旧形状守卫加 `toolVersion` |
| 兼容 | `AgentTool.version=None` 不影响硬编码注册表消费方；`reload_one` 签名不变 |

## 4. 明确不做

- 不给编排子系统重复加核验（executor/run service 已有同口径）。
- 不动 `agent_registry_service.agentToRead` 的 runnable（不在本包文件边界；
  已登记 execution-policy.md §4 为下游候选）。
- 不做跨副本广播/订阅机制（执行前核验已使副本间最终一致，无需引入基础设施）。
- 零迁移（无 DDL；`version` 列既有）。
