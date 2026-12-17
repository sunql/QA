# A02 · P1-01 回退方案与演练（rollback）

## 1. 回退原则

- **按入口独立回退**（不需要改代码/发版）：把对应入口的环境变量置为 `legacy` 或删除即可。
- 顺序：**Chat 同步 → Chat 流式 → Agent（直调+编排）→ API（doc_qa/wiki_qa）**。
- 回退**不清除**已写入的 `executionId`、证据、消息、会话状态、审计记录；旧适配器继续使用相同对外字段。
- 回退后 `Idempotency-Key` 逻辑请求幂等仍生效：同 key 重复投递回放首次记录（同一 `executionId`，不重复写）。
- 生产回退仅在获得发布批准后由负责人执行；本包只做**测试环境**演练，未切换任何生产流量。

## 2. 环境开关（回退点）

| 入口 | 开关 | 回退值 | 默认 |
|---|---|---|---|
| Chat 同步 | `V13_A02_CHAT_SYNC_MODE` | `legacy`（或删除） | legacy |
| Chat 流式（含多步续跑） | `V13_A02_CHAT_STREAM_MODE` | `legacy`（或删除） | legacy |
| Agent 直调 + 编排 | `V13_A02_AGENT_MODE` | `legacy`（或删除） | legacy |
| API 直调（doc_qa/wiki_qa） | `V13_A02_API_MODE` | `legacy`（或删除） | legacy |

## 3. 测试环境演练（已执行，真实 PG + 完整 API 链路）

用例：`backend/app/tests/integration/test_v13_a02_p101_contracts.py::TestV1306RollbackDrillByEntry::test_rollback_drill_chat_sync_stream_agent_api`

```bash
cd backend
# env 见 verification.md §0
uv run pytest -q -p no:randomly \
  app/tests/integration/test_v13_a02_p101_contracts.py \
  -k test_rollback_drill_chat_sync_stream_agent_api
# 套件总结果：16 passed，exit 0（含该条）；最终定向 118 passed
```

| 入口 | 演练步骤 | 实测结果 | 差异 |
|---|---|---|---|
| Chat 同步 | `candidate` 发起带 `Idempotency-Key` 请求 → 切 `legacy` 重发同 key → 再发不带 key 新请求 | candidate 200 且有 `executionId`，assistant 行落库同号；切 legacy 后同 key 回放同一 `executionId`、消息仍 2 条不重复；新请求新 `executionId`，旧执行号行保留在库 | 无 |
| Chat 流式 | `candidate` 与 `legacy` 各跑一轮完整流式 | 两者事件序均 == `chat-event-baseline.json` 13 帧；`done.executionId` 与各自持久化 assistant 行一致 | 无 |
| API 直调 | `V13_A02_API_MODE` candidate → legacy 分别跑 doc_qa 与 wiki_qa | 两模式下 `qa_meta.executionId` 均为 UUID 且与各自 assistant 行 `execution_id` 一致；模板路径 0 LLM 调用 | 无 |
| Agent 直调 | `V13_A02_AGENT_MODE` candidate → legacy 各自调用 `POST /agents/SUPPLIER_360_AGENT/run` | 两模式均 200、`executionId` 为 UUID，且 `audit_log(agent_run_log).after_json.executionId` 与响应一致 | 无 |

补充：影子回放（`shadow-diff.jsonl`）显示 candidate 与 legacy 7 场景事件/持久化计数逐项相同 ⇒ 切换到 candidate 不改变旧事件契约，切回 legacy 无状态迁移成本。

## 4. 幂等与重试核对

| 场景 | 期望 | 实测 |
|---|---|---|
| 回退后同 `Idempotency-Key` 重试 | 回放首次结果，同一执行号，不重复调模型/写消息 | 通过（`rb-chat-sync` 消息 2 条、LLM 调用数不增） |
| 无 `Idempotency-Key` 重试 | 旧语义：新一轮、新执行号、消息 +2 | 通过（`test_retry_without_idempotency_key_keeps_legacy_semantics` 消息 4 条） |
| SQL 执行失败回灌重试 | 同执行号、attemptKey 递增、每次 LLM 调用计量 | 通过（`test_attempt_key_distinguishes_attempt_from_request`；计量现有路径不变） |

## 5. 生产回退步骤（未执行，待批准）

1. 确认当前无进行中的发布窗口；把生产 `.env` 对应入口开关改为 `legacy`（或移除）。
2. 重建/滚动重启消费该环境变量的服务（backend 与编排 worker 均跑后端代码，见部署记忆）。
3. 冒烟：`POST /api/v1/chat` 与 `/chat/stream` 事件序/`executionId` 存在；查看旧消息 `execution_id` 仍可读。
4. 保留数据库、证据、审计与已写 `executionId`；不执行任何数据清理或回填。
5. 若问题来自代码缺陷，再按正常发布流程回滚镜像；回滚前先核 alembic 版本（本包零迁移，无 downgrade 需求）。
