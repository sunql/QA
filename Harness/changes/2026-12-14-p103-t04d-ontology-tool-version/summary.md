# P1-03.T04 第四批：本体发布号 + 工具调用版本 — 汇总

任务书（P1-03 T04）：

> 在实际执行时写依赖快照；数字关联执行记录和指标版本，制度判断关联条款与生效期。
> **本体和工具记录发布号或调用版本**，不记录明文密钥或原始敏感结果。

上游：T04 第一批（执行号写入链）、第二批（结论↔证据多对多绑定）、第三批（数字↔指标版本）。

---

## 结论先行

- **本体发布号 → `session_message.semantic_release_id`**（迁移 **0212**，BIGINT NULL）
  - 取值 = `_SqlOutcome.semanticReleaseId`（单步）/ `last_release_id`（多步，最后成功数据步）；
  - 契约夹具 `dependency-v1.json` 已预留的 `semanticReleaseId` 字段对上了；
  - **不能复用 `session_query_state.semantic_release_id`**：那是「下一轮要钉住的版本」（每轮覆写），不是逐条回答的快照。
- **工具调用版本 → `agent_orchestration_step.tool_version`**（迁移 **0212**，INTEGER NULL）
  - 取值 = `AgentToolConfig.version` 快照（乐观锁计数，每次 UPDATE +1），在 `prepare()` 读到 config 后经 `PreparedTool.toolVersion` 带到 `getOrCreateToolStep`；
  - 不塞 `input_json`（重放一致性检查会比对 `input_json == args`，多一个键会 `TOOL replay mismatch`）。
- **NULL = 未知**（没走快照 / 降级直读 / 存量行），**不回填**——与 T02/T03 口径一致。
- 「不记录明文密钥或原始敏感结果」：本批无新增敏感字段（只加 id / 版本号）；未新增守卫（留 T08 审计项）。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/alembic/versions/0212_semantic_release_tool_version.py`（新） | `session_message.semantic_release_id` BIGINT NULL；`agent_orchestration_step.tool_version` INTEGER NULL；纯加列可逆、**零数据写入** |
| `backend/app/domain/models.py` | `SessionMessage.semantic_release_id` |
| `backend/app/domain/agent_orchestration_models.py` | `AgentOrchestrationStep.tool_version` |
| `backend/app/services/chat_context.py` | `_storeSessionMessages` 新增 `semantic_release_id` 参数 → assistant 行落库 |
| `backend/app/services/chat_service.py` | 同步单步：`semantic_release_id=getattr(outcome, "semanticReleaseId", None)` |
| `backend/app/services/chat_stream_query.py` | 流式单步：同上 |
| `backend/app/services/chat_multistep.py` / `chat_stream_multistep.py` | 多步汇总 + 降级收尾：`semantic_release_id=last_release_id` |
| `backend/app/services/agent_orchestration_types.py` | `PreparedTool.toolVersion`（默认 None） |
| `backend/app/services/agent_orchestration_tool_executor.py` | `prepare()` 带上 `toolVersion=getattr(config, "version", None)` |
| `backend/app/services/agent_orchestration_store.py` | `getOrCreateToolStep(..., toolVersion=None)` → `tool_version` 列 |
| `backend/app/services/agent_orchestration_runner.py` | `_executeTool` 传 `toolVersion=getattr(prepared, "toolVersion", None)` |
| `backend/app/tests/integration/test_p103_t04_ontology_tool_version.py`（新） | 4 条：消息语义发布号（有值/默认 NULL）+ TOOL 步骤 tool_version（有值/默认 NULL） |
| `backend/app/tests/unit/test_agent_orchestration_tool_executor.py` | +1 条：`prepare` 捕获 `toolVersion` |
| `backend/app/tests/unit/_agent_orchestration_runner_support.py` | 假 store 的 `getOrCreateToolStep` 签名补 `toolVersion=None`（否则测试 harness 报 unexpected kwarg） |

## 口径

| 事项 | 口径 |
|---|---|
| 本体发布号（单步） | `outcome.semanticReleaseId`（= 本轮实际用的语义发布 id，与 P2 D16 同源） |
| 本体发布号（多步） | `last_release_id`（最后成功数据步的 `stepRun.semanticReleaseId`） |
| 工具版本 | `AgentToolConfig.version`（prepare 时刻的快照） |
| NULL 语义 | 没走快照 / 降级直读 / 存量行 ⇒ 未知（不回填） |
| 迁移 | 0212：两列可空、零数据写入、纯加列可逆 |

## 未做

- **「不记录明文密钥或原始敏感结果」的守卫测试**：未加（现有 payload 不含明文密钥；留 T08 审计项）。
- **`agent_orchestration_run` 已有语义发布三列（P3c D26）**：不动。
- **`mcp_call_log` 无版本概念**：不动。
