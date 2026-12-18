# D08 · 基线（baseline）

- **日期**：2026-12-17
- **包号**：D08 · 工具停用与目录状态（V1.4 · FIX-04 · V5/V9）
- **代码基线**：`712dc73a`（origin/main，任务书标称 `29e189eb` 同线；本包开工时 HEAD 为 `712dc73a`，经核对与本包相关文件自 `29e189eb` 起无变更）
- **新代码提交**：`ff8ec459`（本包代码 + 测试，分支 `feat/v14-d08`，未 push）
- **工作区**：`.worktrees/v14-d08`
- **环境别名**：`v14-d08`（隔离测试栈）
  - PG：`qa_metadata_test_v14d08` @ `localhost:5433`（`TEST_DATABASE_URL` = `DATABASE_URL`，迁移 `alembic upgrade head` 至 `0218`）
  - Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`
  - Milvus：`MILVUS_DB_NAME=qa_v14d08`（共享实例，未 drop `default`）
  - **未连接业务源**（计数工具 handler 为测试桩，无业务库访问）；未部署生产、未 push、未代签验收
  - ⚠️ 环境搭建坑：`backend/.env` 的 `DATABASE_URL` 密码含 `$`，shell 变量展开会损坏 ⇒ 写 worktree `.env` 必须用 Python/单引号，不能用 sed 双引号插值

## 1. 起始状态（main `712dc73a`）

- 任务书起始套件（`agent_tool_config|agent_runtime|agent_catalog` 12 个文件）：**135 passed**
- 已知基础（任务书原话）：「已有工具注册表 invalidate 与 reload_one，执行缓存命中时缺少当前状态证据；目录 runnable 仅由工具状态推导。」
- 经符号追踪确认的起始事实：
  1. `AgentToolConfigService` 的 `createTool/updateTool/deleteTool/toggleEnabled` **从不调用** `agent_tool_config_registry.invalidate()`（registry 的 invalidate 只有文档、没有生产调用方；feature_rule_registry 有接线、agent_tool_config 没有）；
  2. `AgentRuntimeService._resolveTool` 仅 cache **miss** 才 `reload_one`，cache hit 直接返回旧装配；
  3. `buildProcurementCatalog` 的 `runnable = enabled`，**不核 Agent status**（与本文件 docstring「且 status=active」自相矛盾）；
  4. 编排 executor（`agent_orchestration_tool_executor._resolveTool`）已有「每次执行前 reload_one」的正确口径 —— 本修复把同一口径带回 runtime。
- 基线 RED 证据：在 `712dc73a` 上新写的复现矩阵中，层2（缓存命中）`DID NOT RAISE ConflictError`（停用后仍执行）；层3（跨进程）同型失败；目录 2 用例失败（deprecated/draft Agent 报 runnable=True）。

## 2. 涉及面（任务书 §2 的 5 个定位文件全部命中）

| 文件 | 本包动作 |
|---|---|
| `backend/app/services/agent_tool_config_registry.py` | 改：`reload_one` 加 `populate_existing=True` |
| `backend/app/services/agent_tool_config_service.py` | **未改**（写路径 flush + outbox 原样；invalidate 接线在 API 层提交后） |
| `backend/app/services/agent_runtime_service.py` | 改：`_resolveTool` 执行前核验；`_recordToolInvocationEvidence` |
| `backend/app/services/agent_catalog.py` | 改：`runnable` 判据统一 |
| `backend/app/api/v1/agent_tools.py` | 改：提交成功后精确 invalidate |
| `backend/app/services/agent_tool_types.py` / `agent_tools.py` / `domain/schemas.py` | 改：`AgentTool.version` 字段 + 装配快照 + `AgentRunRead.toolVersion`（增量字段） |

## 3. 复现矩阵（RED 实测，基线 `712dc73a`）

| 层 | 场景 | 基线行为 | 结论 |
|---|---|---|---|
| L1 直接路径 | 停用 + 显式 invalidate → run | 409 ConflictError，计数增量 0 | **既有守卫有效**（任务书预期「已有」成立） |
| L2 缓存命中路径 | toggleEnabled 提交（不 invalidate）→ run | **仍执行**（计数 +1），`DID NOT RAISE` | **真缺陷**：停用无效 |
| L3 跨进程 | 子进程独立连接禁用 → 本副本 run | **仍执行**（计数 +1） | **真缺陷**：跨副本停用无效 |
| 目录 | deprecated/draft Agent + enabled 工具 | runnable=**True**（运行时却 409） | **真缺陷**：目录误导 |
