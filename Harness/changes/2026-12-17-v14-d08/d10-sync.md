# D08 → D10 · V29 / V33 实际行为与源码定位（同步件）

**接收方**：D10（FIX-07 · V29 缓存顺序、V33 工具清单）。本包按任务书 §6「同步给 D10 提供 V29、V33 的实际行为、源码定位及回归结果」。

## 1. V29 · 缓存顺序（实际行为 + 源码定位）

工具注册表缓存的**完整生命周期**（自 ff8ec459 起）：

| 阶段 | 行为 | 源码 |
|---|---|---|
| 启动 | lifespan `warmUp`：bulk-load `enabled=True` 全部行装配 | `backend/app/services/agent_tool_config_registry.py::warmUp`（`main.py` lifespan 调用） |
| 读 | `get/has/all` 同步快路径（未 warmUp 抛 RuntimeError） | 同文件 |
| 写后（本进程） | API 四端点 `commit()` 成功后 `invalidate(name)` 精确移除 | `backend/app/api/v1/agent_tools.py::_invalidateAfterCommit` |
| 执行前（每工具每次） | `reload_one(session, name)`：按名 SELECT + `populate_existing=True` 强刷 identity map；enabled=false/缺失 ⇒ 缓存移除 ⇒ 409 | `agent_tool_config_registry.py::reload_one`、`agent_runtime_service.py::_resolveTool` |
| 新建工具 | cache miss → reload_one 装配（`warmUp` 只装 enabled 行，新建行靠执行时 reload） | 既有 |

顺序语义：**写（提交）→ invalidate（同步，本进程）→ 下次执行 reload_one（跨进程兜底）**。invalidate 先于 reload；两者幂等。

## 2. V33 · 工具清单（数量来源可重算）

工具清单 SSOT = `agent_tool_config` 表（DB 驱动），不是硬编码：

- **DB 行**：`SELECT count(*) FROM agent_tool_config WHERE enabled=true`（本包隔离库数字不具代表性，生产数字 = 在生产元数据库执行该 SQL；**unknown**，不读生产）。
- **handler 白名单**：`backend/app/services/agent_tools.py::_VALID_HANDLER_REFS`（BUILTIN + NL2SQL 引擎侧）；装配校验拒绝白名单外的 handler_ref。
- **arg_extractor 白名单**：同文件 `ARG_EXTRACTORS`。
- **可重算断言**（既有测试，保持绿）：`test_agent_tool_config_schemas.py`、`test_seed_agent_tool_configs.py`（seed 与白名单一致性）。
- 注意：`AgentDefinitionCreate.tool_name` 校验器用的是**硬编码注册工具名集合**（含非 DB 注册工具），与 DB 行清单是两个口径 —— 数量对不上时先分清「DB enabled 行数」vs「白名单种数」。本包未改两清单内容，回归见 verification.md §1。

## 3. 回归结果

见 `verification.md` §1：任务书起始套件 147 passed；相邻 registry/executor 套件 102 passed；ACL/binding/scheduler 46 passed（commit `ff8ec459`）。
