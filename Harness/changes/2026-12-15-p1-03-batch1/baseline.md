# P1-03 统一证据链（首批快照）— V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/05_P1-03_统一证据链_首批快照_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459` |
| 开发起点 HEAD | `6edf8468`（origin/main） |
| 工作分支 | `feat/p1-03-evidence-batch1`（自 origin/main 拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/`、`docs/参考1214.docx`；本包未触碰 |

环境别名：PG `localhost:5433/qa_metadata_test`（head `0212`）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`。

## 已有实现（复用，不重建）

P1-03 T01–T04 已合 main（#191/#193/#194/#195）：

| 能力 | 位置 |
|---|---|
| 单步三列快照（0209：fingerprint/version/assets） | `session_message`、`chat_context._policySnapshotColumns` |
| 执行号（0210）+ 证据绑定 / claim_evidence（0211）/ 语义版本与工具版本（0212） | `execution_recorder.py`、`evidence_record_service.py`、`claim_evidence_service.py` |
| 判定指纹（`computePolicyVersion`）与依赖状态三态 | `data_permission_contract.py` / `dependency_status.py` |
| J03 消费（单步指纹收窄隔离、三态标记） | `history_visibility.py`、`session_history_service.py` |
| 契约与基线测试 | `test_p103_dependency_contract.py`、`test_p103_t02_legacy_baseline.py`、`test_p103_t04_execution_link.py` |

## 本批实测基线（改动前）

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=... MILVUS_TEST_DB_NAME=qa_test

uv run pytest -q -p no:randomly app/tests/integration/test_p103_dependency_contract.py app/tests/integration/test_p0_09_t01_asset_key_gate.py
→ 19 passed in 22.17s (exit 0)
```

## 本批识别的缺口（V1.2）

1. **逐步依赖缺失（T02/T04）**：`policy_decision_recorder` 只有单个 last ContextVar；
   多步执行中每一步守卫都会覆盖它，最终只能给汇总消息落**最后一个数据步**的指纹
   （`chat_context._policySnapshotColumns` 读 last）。同轮先 A 后 B（不同资产/策略）
   时 A 步依赖丢失 ⇒ J03 无法按步判定；历史 `_stepsSnapshotNoLongerAllowed` 只做
   资产级核对，没有逐步指纹比对 → 单步行/列收窄时第一步旧值仍可展示（X01）。
2. **步骤稳定标识与回传缺失（T01/T03）**：`steps_snapshot[]` 无 `stepId` / `dependency`
   字段；`stepId` 应取持久化 `multi_step_step.id`（唯一 `(run_id, step_index)`，重试
   覆盖同一行）以关联步骤；缺失依赖不能用末步指纹冒充。
3. **跨轮/取消残留（X02）**：新执行建立时未清旧步骤快照；需在 `recordExecution`
   （单步 `beginExecution` / 多步 `_openRun` / 续跑 adopt）建立执行号时复位。
4. **旧记录/缺失语义（X03）**：旧多步无 dependency ⇒ 状态不得标 complete（unknown），
   可见性沿用资产级（避免误隔离全部存量）。

> RED 证据：新增 `test_x02_concurrent_tasks_and_new_execution_isolated`（新执行清旧快照）
> 与 `test_x01_two_step_narrowed_first_step_isolated_whole_answer`（第一步旧指纹 ⇒
> 整条回答隔离）在改动前分别失败（未清快照 / 历史仅资产级核对而放行旧聚合值）。
