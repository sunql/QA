# P1-03.T04 第四批（本体发布号 + 工具调用版本）验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test`
（`alembic_version` = `0212`），`TEST_NEO4J_URI=bolt://localhost:7688`。

## 1. 新增用例

| 套件 | 结果 | 覆盖 |
|---|---|---|
| `app/tests/integration/test_p103_t04_ontology_tool_version.py` | 4 passed | `session_message.semantic_release_id`（assistant 有值 / user NULL / 默认 NULL）；`agent_orchestration_step.tool_version`（TOOL 步骤有值 / 默认 NULL） |
| `app/tests/unit/test_agent_orchestration_tool_executor.py` | +1 passed | `prepare()` 把 `AgentToolConfig.version` 快照进 `PreparedTool.toolVersion` |

## 2. 迁移（0212）

| 场景 | 结果 |
|---|---|
| `alembic upgrade head`（0211 → 0212） | exit 0，`alembic current` = `0212 (head)` |
| `downgrade 0212 → 0211` | **exit 0** |
| `upgrade 0211 → 0212`（往返） | **exit 0** |
| 数据写入 | **无**（只加两列：`session_message.semantic_release_id` BIGINT NULL、`agent_orchestration_step.tool_version` INTEGER NULL） |

## 3. 回归

| 套件 | 结果 |
|---|---|
| `test_p103_t04_execution_link` / `test_p103_t04_claim_evidence_binding` / `test_agent_orchestration_runner_failures` / `test_agent_orchestration_runner_recovery` | 43 passed |
| `test_semantic_release_pin` / `test_agent_run_semantic_pin` / `test_chat_service_state` | 118 passed |
| `test_agent_orchestration_tool_executor` | passed（含新用例） |

## 4. 静态检查

```
ruff check（models / agent_orchestration_models / chat_context / chat_service /
            chat_stream_query / chat_multistep / chat_stream_multistep /
            agent_orchestration_types / tool_executor / store / runner /
            0212 迁移 / 新测试）→ 新增 0 条告警
```

## 5. 边界

- **NULL = 未知**（没走快照 / 降级直读 / 存量行）；**不回填**。
- **不塞 `input_json`**（重放一致性检查会比对 `input_json == args`）。
- 「不记录明文密钥或原始敏感结果」的守卫测试未加（留 T08 审计项）。
