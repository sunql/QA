# P1-06 · monkey patch 核查表（C10）

**范围**：P1-06 相关代码与测试（`agent_*`、`mcp_*`、`orchestrat*`、`tool*`、`execution_context`、`v13_a02`）。
**明细**：`monkey-patch-audit.csv` — **108 行**（105 条测试侧行级调用点 + 3 条生产侧点），每条含 file/line/api/expression/category/conclusion。

## 1. 汇总

| category | 数量 | 归属 / 结论 |
|---|---:|---|
| `env-toggle` | 25 | 测试用 `ENABLE_AGENT_ORCHESTRATION` / `V13_A02_*` / `JWT_SECRET` 等环境开关与密钥注入（`monkeypatch.setenv/delenv`）；**保留**，测试隔离必需 |
| `test-seam` | 23 | handler 注入（`agent_tools.BUILTIN_HANDLERS`）、`agent_runtime_service.dispatch_tool_call`、`assertMetadataTableAllowed`、`loadToolOntology`、`warmUpWorkerCaches`、D08 计数装配器、`_adapterFor` 等边界替身；**保留**，不改生产行为，各有对应测试 |
| `provider-double` | 9 | `agent_orchestration_metering.createClient`、LLM/Embedding 替身；**保留**（外部依赖边界，非被测真值） |
| `call-through-spy` | 3 | `_orchestration_support.py` 对 `runClaimed` / `createRun` / `AgentRuntimeService.run` 的间谍——**委托真实实现**；**保留**（物理隔离断言） |
| `chat-double` | 11 | Chat 编排/模型/适配器替身（`test_chat_agent_run*` / `test_l4_agent_loop_metering`）；**保留**（P1-06 边界外，属 A 线） |
| `fault-injection` | 6 | `readVersion` 故障、`_MAX_HISTORY_CHARS` 边界、seed 菜单引擎捕获等；**保留** |
| `research-double` | 1 | 研究线 `buildResearchAgentService` 替身；**保留**（C03 契约已交付） |
| `test-other` | 27 | 其余多行 `monkeypatch.setattr(` 边界替身（目标在多行参数里，CSV 已尽量抓取）；**保留**（仅测试进程内） |
| `source-test-seam-kept` | 2 | 见 §2 |
| `source-monkeypatch-kept` | 1 | 见 §2 |

## 2. 生产代码中的 monkey patch 点（逐条结论）

| 位置 | 形态 | 结论与理由 | 覆盖测试 |
|---|---|---|---|
| `backend/app/services/agent_runtime_service.py:1262` | `AgentRuntimeService.run_agent_loop = run_agent_loop`（模块末尾挂类方法） | **保留**。既有设计：`run_agent_loop` 是模块级函数，挂到类上供 `chat_l4.py:91` 经实例调用；去重/收口需重构类结构（大改），不属本包最小修改；行为未变 | `unit/test_agent_loop_final_sql.py`、`unit/test_l4_agent_trace.py`、`integration/test_l4_agent_loop.py`、`unit/test_v13_a02_execution_context.py` |
| `backend/app/services/agent_tools_procurement.py:255` | `findSuppliersOfMaterial` → `neo4j_client.findSuppliersOfMaterialAsync` 薄转发（注释明确「测试 monkeypatch 点 + 调用侧统一入口」） | **保留**。外部 Neo4j 依赖的测试缝；生产行为不变（直接转发）；收口会破坏 `test_agent_tools_procurement.py` 的依赖替身 | `unit/test_agent_tools_procurement.py::test_*`（`findSuppliersOfMaterial` monkeypatch 在 :133） |
| `backend/app/services/agent_tools.py:249` | `BUILTIN_HANDLERS` 模块级 dict（测试用 `monkeypatch.setitem` 注入替身 handler） | **保留**。既有注册表/测试替身注入点；生产 handler 集合只读（`READ_ONLY_HANDLER_REFS` 17 个），本包未新增写 handler、未放宽白名单；改 frozen mapping 会影响多个测试模块 | `integration/test_agent_orchestration_acceptance.py:232`、`unit/test_agent_tool_registry.py`、`unit/test_agent_tool_layer_contract.py` |

## 3. 能去除/去重项

- **无必须去除项**。同一测试文件内多处替身针对不同场景（fault/权限/计数），不是重复实现；跨文件共享替身已抽到 `_orchestration_support.py` / `_orchestration_recovery_support.py` / `test_v14_p106_contract.py` 内的紧凑 fake。
- 本包未新增生产侧 monkey patch；新增 `agent_tool_guard.py` 为普通函数调用。

## 4. 复核方式

```bash
# 重算 CSV 口径（P1-06 范围）
cd .worktrees/v14-p106
git grep -nE 'monkeypatch\.(setattr|setitem|setenv|delenv)|patch\.object|mock\.patch' -- backend/app/tests \
  | grep -Ei 'agent|mcp|orchestrat|execution_context|tool|v13_a02'
```
