# P1-06 · 设计（design）

**日期**：2026-12-20　｜　**基线**：`e8a82983`　｜　**分支**：`feat/v14-p1-06`
**冻结契约**：[`contract.md`](contract.md)（v14-p106-runtime-contract-v1）

## 1. 问题与判定（只补已复现缺口）

| # | 现有事实 | 判定 | 最小修改 |
|---|---|---|---|
| G1 | `AgentTool` 有 name/version/schema，但无**只读标记/超时/预算**；`ToolResult` 无**错误码**；无统一协议视图（C01） | **真实缺口**（协议字段缺失） | `agent_tool_types.py`：`AgentTool` 增 `read_only=True` / `timeout_seconds=None` / `max_cost_usd=None`；`ToolResult` 增 `error_code=None`；新增 `ToolErrorCode` 与派生视图 `ToolDefinition` + `toolDefinitionOf(tool)`（深拷贝 schema，非第二份权威）；`AgentToolAssembly` 按 `READ_ONLY_HANDLER_REFS` 派生 `read_only`（NL2SQL/未审 fail-closed） |
| G2 | `validateToolArguments` 仅按 JSON Schema；无全局「超长」边界（C02） | **真实缺口**（schema 未声明 maxLength 时可无界） | 新增 `MAX_TOOL_ARGUMENT_STRING_CHARS=8000` / `MAX_TOOL_ARGUMENTS_CHARS=32000`；`validateToolArguments` 在未知键/JSON Schema 前先做尺寸边界，错误只含路径/上限不回声值 |
| G3 | 编排 `prepare()` 在 `_validateArgs` **之后**才做 ACL；未授权 + 非法参数会先得到 Planner 可纠正参数反馈（C03「权限在 `prepare()` 最早执行点核验」） | **真实缺口**（顺序） | 调整 `prepare`：`resolveTool` → `assertToolReadOnly` → `_enforceAcl` → `_validateArgs`；原 guard→状态加载→快照→绑定→配置→只读白名单顺序不变 |
| G4 | 无单工具超时执行边界；工具协议无 timeout/budget 字段（C04） | **缺口**（字段 + 执行） | 新增 `agent_tool_guard.executeToolHandler`：`timeout_seconds=None` 原样调用；否则 `asyncio.wait_for`，超时取消并抛 `TimeoutError`（编排落 FAILED 步骤，直调记审计）；编排 run 级四类预算既有，补真实 PG 证据 |
| G5 | 编排 `_recoverOneExpired` 只回收 `lease_until IS NOT NULL AND <= now`，与 C03「`IS NULL` 视为过期」不一致（C05/C06 对齐） | **真实缺口**（租约口径漂移） | `_recoverOneExpired` 条件改为 `lease_until IS NULL OR lease_until <= now`（select + update 双条件），并发只回收一次；新增测试 |
| G6 | 工具上下文 `AgentToolContext` 无执行号/run/step/attempt/组织字段；状态机虽有但下游无法从工具上下文取（T02/C6/P1-08） | **真实缺口**（执行上下文契约） | `AgentToolContext` 增 5 可选字段；`AgentRuntimeService._runInContext` 在取号后构造上下文并填 `execution_id`/`step_id`/`attempt`/`organization`（服务端派生）；`AgentOrchestrationRunner._executeTool` 填 `execution_id`(=run_id)/`run_id`/`step_id`/`attempt`；`read_only=False` 直调拒绝 |
| G7 | MCP 写工具仅靠 Bearer 鉴权，无角色分级；任何有效 Bearer（如 analyst）可调 `wiki_update_*`（C08 越权拒绝） | **真实缺口**（越权面） | `mcp_server.py` 增 `READ_ONLY_MCP_TOOL_NAMES`/`WRITE_MCP_TOOL_NAMES` 常量；`_requireAdminForWriteTool` **fail-closed**：HTTP 身份必须 admin、身份未设置拒绝；stdio CLI `main()` 显式写入本机身份；不删/不改既有 10 工具注册 |
| G8 | D08/C03/A02/D04 已有能力（停用三层、租约/恢复/取消/预算状态机、执行号、模型网关计量） | **已有，直接复用** | 不改；补契约测试与证据映射 |

## 2. 决策记录

### D1 —— 统一协议是否新建 `ToolDefinition` 权威表？
- 否。**唯一权威仍是 `AgentTool`**；`ToolDefinition` 仅由 `toolDefinitionOf` 派生（深拷贝 schema）。避免第二份权威漂移；旧构造点零改动（新字段默认值）。否决「另建注册表/新表」。

### D2 —— 权限判定与参数校验顺序
- 权限/只读判定在参数校验**之前**；guard 仍最前（预算/取消/租约先于一切状态读，保持既有 `test_guard_runs_before_any_state_load`）。否决「保持原顺序」：未授权调用不应获得可纠正的 schema 反馈。

### D3 —— 超时实现与默认值
- 工具 `timeout_seconds` 默认 `None`（不单独设限）⇒ 旧工具与现有测试零行为变化；仅显式声明的工具走 `asyncio.wait_for`。编排 run 级 `timeout_seconds` 预算既有强制不变。否决「给全部工具硬设默认超时」（可能误杀合法慢只读查询，属行为变更）。

### D4 —— 租约口径对齐 C03
- 回收条件补 `lease_until IS NULL` 视作过期；续租仍要求非空且 `> now`；不改应用时钟口径（与 C03 §6.1 一致，多副本共享 NTP 为运维前置）。否决「下沉 DB 时钟」：跨包行为变更，非本包最小范围。

### D5 —— MCP 只读边界
- 不删除既有 wiki 写工具（既有功能与 10 工具回归测试/用户数据路径），改为**只读清单显式化 + 写工具 HTTP admin 门禁**；preview 仍不写库。否决「一刀切移除写工具」（破坏既有 API/测试且超出 P1 最小修改；P1 只读不证明写安全，已按任务书边界登记）。

### D6 —— 迁移
- **零迁移**：唯一 head `0220` 核实；所有新增字段在内存 dataclass，不改 DB schema；旧行（`lease_until NULL`、`tool_version NULL`）有确定语义。否决「加超时/预算列到 `agent_tool_config`」：当前无明确业务需求，避免抢占迁移号。

### D7 —— C6 消费面
- 只冻结字段与样例（`contract.md` §4 + `handoff/`），不实现业务写动作/审批/幂等引擎（由 ONT-05 + 工作流 + 采购服务负责）；P1-06 保持只读白名单与 `_assertReadOnlyBuiltin` 不放宽。

## 3. 改动文件

- 生产：`agent_tool_types.py`、`agent_orchestration_validation.py`、`agent_orchestration_tool_executor.py`、`agent_orchestration_store.py`、`agent_runtime_service.py`、`agent_orchestration_runner.py`、`mcp_server.py`、新增 `agent_tool_guard.py`
- 测试：新增 `unit/test_v14_p106_contract.py`；扩展 `unit/test_agent_orchestration_validation.py`、`unit/test_agent_orchestration_tool_executor.py`、`integration/test_agent_orchestration_worker_claim.py`、`integration/test_agent_orchestration_runner_recovery_pause.py`、`integration/test_agent_runtime_api.py`、`integration/test_mcp_server.py`
- 归档：本目录六件套 + 契约 + monkey patch 核查 + handoff 样例

## 4. 回退设计

- 无新开关/新迁移/新表；回退 = `git revert` 本包提交。回退后：旧 `AgentTool`/`ToolResult` 构造兼容（多余关键字仅存在于新测试）、既有编排/运行/停用行为恢复基线；历史 run/审计/证据保留（未改其结构）；已发布语义与数据不动。验证见 `rollback.md`。
