# A02 · P1-01 基线（baseline）

- **日期**：2026-12-16
- **包号**：A02 · P1-01（V1.3 第三批 · 统一问答与融合评测）
- **代码基线**：`8234970b`（origin/main；含 #215–#222 与 P1-01 切片一/二/三）
- **新代码提交**：`f663b6dfe1cd3a5808bd6f97962fdf0128353e55`（本包代码 + 测试）
- **工作区**：`.worktrees/v13-a02`，分支 `feat/v13-a02-p1-01`（未 push）
- **环境别名**：`v13-a02`（隔离测试栈）
  - PG：`qa_metadata_test_v13a02` @ `localhost:5433`（`TEST_DATABASE_URL` = `DATABASE_URL`）
  - Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`
  - Milvus：`MILVUS_DB_NAME=qa_v13a02`（共享实例，不 drop `default`）
  - 业务源：只读；测试全部使用 fake 适配器 / 替身，**未连接 Oracle**，未碰共享库
  - **未部署生产、未外发业务内容、未 push、未代签验收**
- **数据版本 / 夹具**：
  - 基线产物：`docs/1211/1214/P1-01/chat-event-baseline.json`（schema `p101.chat-event-baseline/1`）
  - 回放夹具：`seedChatFixture`（`LlmConfig(test-model)` + `DataSource(ZJTH, oracle)` + `OntologyClass(PRECEIPT)`）+ 确定性 fake LLM/adapter/embedding
  - 迁移：**无**（本包零 DDL / 零新表 / 零新列；不抢占迁移编号）

## 1. 起始状态（main `8234970b`）

| 项 | 事实 | 依据 |
|---|---|---|
| 旧链路事件基线 | 同步 32 键 / 流式 13 帧 / 多轮 / 取消 / 重试 | `docs/1211/1214/P1-01/chat-event-baseline.json` |
| Chat 执行号 | `ChatResponse.executionId`、流式 `done.executionId` | 切片一（`9f2ae687` 起） |
| Agent 编排执行号 | `AgentRunCreated/Read.executionId = runId` | 切片二；#221 代码已在 main（未移植分支代码） |
| Agent 直调 / API 直调执行号 | `AgentRunRead.executionId`、`qa_meta.executionId` | 切片三（`8234970b`） |
| 执行号载体 | `execution_recorder` ContextVar（仅 executionId/datasourceId/policyFingerprint） | `backend/app/services/execution_recorder.py` |
| 未合并依赖（在审，未移植） | A01(P1-02) #224；其余 #223/#225/#226/#227 | 总控提示 + 共享边界 |

## 2. 起始套件实跑（真实 PG + 完整 API 链路）

```bash
cd backend
uv sync --frozen --extra dev                       # exit 0
uv run pytest -q --collect-only \
  app/tests/integration/test_p101_chat_event_baseline.py \
  app/tests/integration/test_p103_dependency_contract.py   # 12 tests collected，exit 0
uv run pytest -vv -p no:randomly \
  app/tests/integration/test_p101_chat_event_baseline.py \
  app/tests/integration/test_p103_dependency_contract.py   # 12 passed，exit 0
```

## 3. 基线缺口（本包要补的）

1. 执行号之外没有统一上下文：主体 / 权限版本 / 会话 / 取消信号 / 证据收集器分散在各 ContextVar。
2. L4 路径在进入 Agent Loop / 工具之前没有执行号（工具产生的证据执行号为 NULL）。
3. API 直调（doc_qa / wiki_qa）对外 `qa_meta.executionId` 与持久化 `session_message.execution_id` 未打通；用户消息行不得复用该列（唯一键）。
4. `METRIC_RESULT` 证据未带执行号；Agent 直调审计写入未提交（请求会话结束即丢）。
5. 无客户端逻辑请求幂等：同 `Idempotency-Key` 重复投递会重复调模型/写消息；SQL 回灌重试未区分逻辑请求与尝试。
6. 断流取消没有取消信号与检查点，无法停止后续模型/工具调用，且可能继续追加成功事件。
7. 无按入口分流（legacy/candidate/shadow）与影子回放差异产物；无回退演练。
