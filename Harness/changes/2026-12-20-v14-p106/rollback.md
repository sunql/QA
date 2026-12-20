# P1-06 · 回退（rollback）

**分支**：`feat/v14-p1-06`　｜　**基线**：`e8a82983`　｜　**日期**：2026-12-20

## 1. 回退对象与方式

| 项 | 状态 |
|---|---|
| 代码提交 | 本包 3 个本地提交（`b2104301` 实现/契约、`ae93e558` 归档、评审修复提交，见 `summary.md` / `git log`） |
| 数据库迁移 | **无**（`git diff e8a82983..HEAD -- backend/alembic` 为空；head 仍唯一 `0220`） |
| 新开关 / 新配置 | **无**（无新增 env / system_config / 菜单 / seed） |
| 新增表/列/索引/数据写入 | **无** |
| 前端改动 | **无** |
| 生产变更 / 流量 / 外发 | **无** |

**回退命令（仅代码，不涉及数据）**：

```bash
cd .worktrees/v14-p106
git revert --no-edit <评审修复提交> ae93e558 b2104301
# 或整体回到基线：git reset --hard e8a82983  （仅本地 worktree）
```

回退后无需数据库降级、无需清理表、无需恢复配置；既有 run/step/证据/审计行结构与内容均未被本包修改。

## 2. 恢复前后对账

| 对账项 | 本包启用后 | 回退后预期 | 核对方式 |
|---|---|---|---|
| Alembic head | `0220` | `0220`（不变） | `backend$ DATABASE_URL=… .venv/bin/python -m alembic heads` → `0220 (head)` |
| `agent_tool_config` schema/行 | 未改 | 未改 | 无 alembic revision diff |
| `agent_orchestration_run/step` schema/行 | 未改（仅回收条件补 `lease_until IS NULL`，无数据改写） | 未改 | 无 migration diff |
| `AgentRunRead` 响应字段集 | 既有字段 + 既有 `executionId`/`toolVersion`（未增删） | 相同 | `integration/test_agent_runtime_api.py::TestLegacyPhysicalSeparation` |
| 只读白名单 `READ_ONLY_HANDLER_REFS` | 17 个，未放宽 | 17 个 | `unit/test_agent_orchestration_validation.py::test_read_only_whitelist_is_exactly_the_reviewed_set` |
| MCP 工具注册 | 10 个（5 只读 + 3 预览 + 2 写） | 10 个 | `integration/test_mcp_server.py::test_all_ten_tools_registered` |
| 旧 Run 适配 / 工作台 / 采购只读问答 | 未改响应/权限口径 | 逐字不变 | 基线套件（`verification.md` §1 起始回归 256 passed；相邻回归见 §3） |
| 已发布语义 / 数据 | 未触碰 | 保留 | 无写入、无迁移 |

## 3. 回退后复验命令

```bash
cd .worktrees/v14-p106/backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14p106" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p106" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_agent_runtime_service.py \
  app/tests/unit/test_agent_orchestration_runner.py \
  app/tests/unit/test_agent_orchestration_runner_failures.py \
  app/tests/unit/test_agent_orchestration_runner_recovery.py \
  app/tests/unit/test_agent_tool_config_registry.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/integration/test_agent_runtime_api.py \
  app/tests/integration/test_agent_orchestration_runner_recovery.py \
  app/tests/integration/test_agent_orchestration_runner_recovery_pause.py \
  app/tests/integration/test_mcp_server.py \
  app/tests/integration/test_mcp_auth.py \
  app/tests/integration/test_ont_02_acceptance.py
```

（回退后新协议字段/新用例不存在，仅基线套件应全绿；若在启用态已验证，回退态保留相同基线通过结果。）

## 4. 不可回退/保留项

- 历史运行记录、步骤、执行证据、审计、outbox：本包不改结构，回退后保留可查；无清理动作。
- 回退不涉及生产环境；本包未部署、未放行流量、未 push / 开 PR。
