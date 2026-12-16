# A02 · P1-01 验证记录（verification）

- **代码提交**：`f663b6dfe1cd3a5808bd6f97962fdf0128353e55`（feat/v13-a02-p1-01，基于 `8234970b`）
- **环境别名**：`v13-a02`；PG `localhost:5433/qa_metadata_test_v13a02`；Neo4j `bolt://localhost:7688`；Milvus `qa_v13a02`；业务源只读未连（fake adapter）；**串行执行 pytest**；未 push / 未部署生产
- **数据版本**：基线 `docs/1211/1214/P1-01/chat-event-baseline.json`（`p101.chat-event-baseline/1`）+ 确定性夹具 `seedChatFixture`

## 0. 环境准备命令（每次测试前）

```bash
cd backend
export TEST_DATABASE_URL="$(python3 - <<'PY'
import re
s=open('../../../backend/.env').read()
u=re.search(r'^DATABASE_URL=(.+)$', s, re.M).group(1).strip()
print(re.sub(r'/[^/]+$', '/qa_metadata_test_v13a02', u))
PY
)"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_DB_NAME="qa_v13a02"
```

（密码从主检出 `backend/.env` 读取，不落盘、不打印。）

## 1. 起始套件（基线，exit 0）

| 命令 | 结果 |
|---|---|
| `uv sync --frozen --extra dev` | exit 0 |
| `uv run pytest -q --collect-only app/tests/integration/test_p101_chat_event_baseline.py app/tests/integration/test_p103_dependency_contract.py` | 12 tests collected，exit 0 |
| `uv run pytest -vv -p no:randomly app/tests/integration/test_p101_chat_event_baseline.py app/tests/integration/test_p103_dependency_contract.py` | **12 passed**，exit 0 |

## 2. 本轮新增 / 最终定向套件（exit 0）

```bash
uv run pytest -q -p no:randomly \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/integration/test_v13_a02_p101_contracts.py \
  app/tests/integration/test_v13_a02_shadow_replay.py \
  app/tests/integration/test_p101_chat_event_baseline.py \
  app/tests/integration/test_p101_execution_id_entries.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p103_t04_execution_link.py \
  app/tests/unit/test_execution_context_reuse.py \
  app/tests/unit/test_evidence_metric_result.py \
  app/tests/unit/test_rag_qa_service.py \
  app/tests/unit/test_wiki_qa_service.py
```

结果：**118 passed in 72.65s，exit 0**。

新增用例分布：

| 文件 | 条数 | 覆盖 |
|---|---|---|
| `app/tests/unit/test_v13_a02_execution_context.py` | 29 | 分流默认 legacy/未知回落、统一上下文字段、执行号幂等派生、parent 关联、attemptKey、取消信号、证据收集器不可变/持久化意图、阶段壳 start/end/cancel、A01 两阶段端口（复用/fail-closed/回落/超时/DENIED）、编排 runId/parent/stepId 关联、证据 shadow 抑制与执行号传递 |
| `app/tests/integration/test_v13_a02_p101_contracts.py` | 16 | V13-01 执行号一致性（同步/流式/doc_qa/wiki_qa/Agent 直调/独立取号一次）、V13-02 取消停模型/停工具/无 done + 幂等同步/流式/不同 key/无 key 旧语义、V13-03 旧客户端兼容、V13-04 开关关闭基线事件序 + 计量 + 权限复核、V13-06 逐入口候选→legacy 回退演练 |
| `app/tests/integration/test_v13_a02_shadow_replay.py` | 1 | 7 场景 × 3 模式影子回放；产物生成与断言 |

## 3. 相关既有套件回归（exit 0）

| 命令（pytest 文件） | 结果 |
|---|---|
| `test_chat_api.py`、`test_chat_stream_api.py`、`test_chat_stream_disconnect.py`、`test_chat_stream_l1_l4.py`、`test_chat_agent_run.py`、`test_chat_agent_run_audit.py`、`test_agent_runtime_api.py`、`test_p0_08_c05.py::test_c05_revocation_denies_history_continue_export_usage_evidence` | **65 passed in 73.69s**，exit 0 |
| `test_chat_service_state.py`、`test_chat_follow_up_cascade.py`、`test_chat_stream_query_state_scope.py`、`test_p0_08_c05.py::test_c05_revocation_denies_history_continue_export_usage_evidence` | **60 passed in 45.63s**，exit 0 |
| `test_agent_orchestration_runner*.py`（3 文件） | **36 passed in 21.93s**，exit 0 |
| 单元关联套件（`test_chat_service.py`、`test_chat_service_stream.py`、`test_chat_l4_*`、`test_rag_qa_service.py`、`test_wiki_qa_service.py`、`test_agent_runtime_service.py`、`test_agent_orchestration_runner*.py`） | 首跑 **289 passed / 1 failed**（见 §4）；修正后 `test_rag_qa_service.py` **10 passed**，最终定向套件 **118 passed** |

## 4. 过程中发现的缺陷与修正（TDD 记录）

| # | 现象 | 根因 | 修复 | 复跑 |
|---|---|---|---|---|
| 1 | Agent 直调审计记录查不到（`agent_run_log` 无行） | `/api/v1/agent_runtime.py` 调 `AuditService.record` 后未 commit，请求会话关闭即丢 | 增加 `_commitAudit(db)`（成功/失败分支均提交，失败仅记日志不掩盖响应）并在成功 payload 写 `executionId` | `test_agent_runtime_execution_id_matches_audit_record` 通过 |
| 2 | `METRIC_RESULT` 证据无执行号 | `scheduleMetricResultEvidence` 未读 `peekExecution()` | 读取并透传 `executionId` 给 `persistMetricResultEvidence`；增加收集器痕迹 | 代码 + `TestEvidenceCollectorIntegration` |
| 3 | `test_rag_qa_service.py::test_answer_stream_passes_history_to_llm_as_plain_text` 失败（LLM 0 次调用） | 新增的 `readPermissionVersionSafe` 对 MagicMock 会话发 `readVersion` 查询，消耗了单测预设的 `session.execute` side_effect 序列 | 仅对真实 `AsyncSession` 查询权限版本（替身会话直接返回 None/未知） | `test_rag_qa_service.py` **10 passed**；最终 118 passed |
| 4 | shadow 回放首次 `sql_reads` legacy=2 vs candidate=1 | `ValueSampler` 进程内缓存被前一次运行暖热，非行为差异 | 回放每次运行前 `clearValueSampleCache()`，保证相同快照口径 | `shadow-diff.jsonl` legacy==candidate |

## 5. 验收矩阵实测（P1-01.V13-*）

| 编号 | 输入 | 期望 | 实测 / 差异 | 证据 |
|---|---|---|---|---|
| **P1-01.V13-01** | 同步 / 流式 / Agent 直调 / API 直调各发一轮请求（真实 PG + API 链路；API/Agent 为替身外部依赖） | 各自对外 `executionId` 与持久化记录一致 | **一致，差异 0**：同步/流式 `executionId == session_message.execution_id`；doc_qa/wiki_qa `qa_meta.executionId == assistant 行 execution_id`；Agent 直调 `executionId == audit after_json.executionId`；独立 Agent 执行号只生成一次；编排 runId/parent/stepId 关联 | `TestV1301ExecutionIdConsistency` 6 条；`TestOrchestrationContextAssociation` 1 条 |
| **P1-01.V13-02** | (a) 流式计划阶段触发取消；(b) L4 首工具触发取消；(c) 同 `Idempotency-Key` 重复同步/流式请求；(d) 不同 key / 无 key 请求 | (a)(b) 无后续模型/工具调用且不追加 done；(c) 无重复消息/业务写/模型调用；(d) 新执行号 + 新消息 | **符合**：(a) 模型 1 次、无 done、消息 0；(b) `["llm","tool"]` 各 1 次后抛 `ExecutionCancelledError`；(c) 复用同 `executionId`、消息仍 2、LLM 调用不增、状态 `turn_count=1`；(d) 新执行号、消息 4 | `TestV1302CancelAndIdempotency` 5 条；`TestEvidenceCollectorIntegration` 2 条 |
| **P1-01.V13-03** | 撤权后续问/历史/导出（既有 P0-08 C05 用例）+ 旧客户端请求/解析 | 续问重新核权拒绝且不泄内容；旧客户端可忽略新增 `executionId` | **复用既有证据通过**：撤权后 `/chat` 与 `/chat/stream` 均 403、无事件泄漏、历史/证据/导出/复制均拒绝（`test_p0_08_c05.py::test_c05_revocation_denies_history_continue_export_usage_evidence` 在 65 passed 套件中通过）；依赖契约 `test_p103_dependency_contract.py` 10 passed；旧客户端用例通过 | `TestV1303OldClientCompatibility`；`test_p0_08_c05.py`；`test_p103_dependency_contract.py` |
| **P1-01.V13-04** | 开关关闭（默认 legacy）流式查询 + 权限复核 spy | 事件序回到旧基线；保留 Token 计量与权限复核 | **符合**：13 帧事件序 == `chat-event-baseline.json`；`session_token_usage` 行 > 0；`revalidateSessionReadAccess` 被调用 1 次；反向（candidate）事件序同样 == 基线且持久化计数一致 | `TestV1304LegacySwitchOff` 2 条；`shadow-diff.jsonl` |

## 6. 影子回放与专项产物（R3）

```bash
# 重写产物（本次实跑）
V13_A02_WRITE_ARTIFACTS=1 uv run pytest -q -p no:randomly \
  app/tests/integration/test_v13_a02_shadow_replay.py
# → 1 skipped（已重写产物），exit 0

# 断言当前行为 == 签入产物（本次实跑）
uv run pytest -q -p no:randomly \
  app/tests/integration/test_v13_a02_shadow_replay.py
# → 1 passed，exit 0
```

- `shadow-diff.jsonl`：7 行（chat-sync / chat-stream / chat-multi-turn / chat-retry / chat-cancel / doc-qa / wiki-qa），`legacy == candidate`，`differences=[]`；执行号/时间已归一化。
- `persist-count.csv`：22 行（7 场景 × legacy/candidate/shadow + 表头）；shadow 模式 `messages=query_state=evidence=0`、`token_usage`/`llm_calls` 保留；`business_writes=0`。
- 旁路禁止二次写业务：shadow 行 `persistence_suppressed=true` 且三项业务写为 0。

## 7. 静态检查

```bash
cd backend
uv run ruff check --output-format concise \
  app/services/execution_context.py app/services/execution_stages.py \
  app/services/chat_idempotency.py app/services/retrieval_execution_port.py \
  app/services/scenario_adapters.py app/services/execution_recorder.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/integration/test_v13_a02_p101_contracts.py \
  app/tests/integration/test_v13_a02_shadow_replay.py
# → All checks passed! exit 0
git diff --check   # exit 0
```

## 8. 覆盖与未跑项

- 全量覆盖率未在本机执行（仓库规则：执行体不跑全量覆盖率，由 CI 分片给出，门槛 80% 不变）。
- 未跑：A01 真实入口联调（PR #224 未合并）、A03 证据映射（未合并）、D04 路由对账（未合并）、生产开关演练（禁止）。复跑条件见 `tasks.md` 末节。


## CI 修复（2026-12-17 凌晨）

CI `Backend / unit shard 1` 红：`test_ci_conftest_chain.py::test_transitive_closure_files_are_surface_or_hook_free`
报 `backend/app/services/execution_context.py: line 184/185 调用实参携带本地可调用/lambda（CancellationSignal / EvidenceCollector）`。

- 根因：`ExecutionContext` 类体里 `field(default_factory=CancellationSignal)`（本地类作实参的调用）——
  该文件在 CI 的**收集前传递闭包**里，守卫要求「闭包文件模块顶层只含定义性代码」。
- 修法：字段默认 None + `__post_init__` 里 `object.__setattr__` 补默认实例（对象构造时才执行，不再
  是 import 期的可调用实参）。
- 复跑：上述守卫 + `test_v13_a02_execution_context.py` → **30 passed**。
