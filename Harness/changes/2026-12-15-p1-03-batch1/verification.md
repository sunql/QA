# P1-03 V1.2 验证记录

环境别名：PG `localhost:5433/qa_metadata_test`（head 0212）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；pytest 串行执行。

```bash
cd backend
BASE=$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2-)
export TEST_DATABASE_URL="${BASE%/qa_metadata}/qa_metadata_test"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j \
  NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' .env | head -1 | cut -d= -f2-) \
  MILVUS_TEST_DB_NAME=qa_test
```

## 1. 基线与 RED

| 阶段 | 命令 / 节点 | 结果 | 退出码 |
|---|---|---|---|
| 改动前基线（任务书 §5） | `test_p103_dependency_contract.py test_p0_09_t01_asset_key_gate.py` | **19 passed in 22.17s** | 0 |
| RED（还原服务文件，仅留新测试） | `test_p103_dependency_contract.py -k "x01 or x02"` | **2 failed, 8 deselected**：X02 `stepDependencyScope` 缺失（ImportError）；X01 旧聚合值 `第一步旧聚合值 999；第二步新值 1` 未隔离 | 1 |
| 修复后 | 同上 | 通过（见 §2） | 0 |

## 2. 最终套件结果

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/integration/test_p103_t04_execution_link.py \
  app/tests/unit/test_policy_decision_recorder.py \
  app/tests/unit/test_chat_steps_snapshot.py
→ 62 passed in 51.33s (exit 0)

# 多步快照落库回归（流式/非流式/单步）
uv run pytest -q -p no:randomly app/tests/integration/test_chat_multi_step.py \
  -k "multistep_summary_persists_steps_snapshot or non_stream_multistep_summary_persists_steps_snapshot or single_step_persists_query_plan_and_snapshot"
→ 3 passed, 38 deselected in 15.63s (exit 0)
```

### 2.1 验收矩阵（本批范围）

| 编号 | 用例节点 | 实测 | 说明 |
|---|---|---|---|
| C05 行权限变窄/字段脱敏 | `TestJ03FingerprintNarrowing::test_matching_fingerprint_keeps_history_visible`、`test_changed_fingerprint_isolates_old_aggregate` + 新增 `test_x01_two_step_narrowed_first_step_isolated_whole_answer` | PASS | 单步指纹不一致隔离；两步第一步窄 ⇒ 整条回答隔离且 policyStatus=narrowed；存储行第二步 dependency 仍可识别 |
| X01 第一步收窄 | `test_x01_two_step_narrowed_first_step_isolated_whole_answer` | PASS（RED→修） | 不再只做资产级核对；第一步旧值不展示 |
| X02 取消后复用 worker | `test_x02_concurrent_tasks_and_new_execution_isolated` | PASS（RED→修） | 并发两 task 各自只看到自己的 step 快照；`recordExecution` 建新执行清旧快照 |
| X03 双步骤重试与旧记录混读 | `test_same_step_retry_replaces_only_that_step`、`test_x03_mixed_old_and_new_dependency_status_unknown` | PASS | 同一步重试覆盖不重复；混合旧记录缺 dependency ⇒ policyStatus=unknown（不默认 complete/有权） |
| 两步各自正确依赖 | `test_two_steps_record_distinct_dependencies_into_snapshot` | PASS | snapA/snapB 指纹不同、资产不交；`steps_snapshot` 落库两步 dependency（stepId=multi_step_step.id、executionId=run.id、policyVersion=42），汇总步 dependency=null |
| 旧三列兼容 | `TestWriterPersistsSnapshot`、`TestMessageRowCarriesExecutionId` | PASS | 单步三列与 execution_id 读取不变 |
| 原有 C01–C04 / C06–C07 全链路 | 后置 | 未在本批执行 | 依赖 P1-02 稳定检索与七类证据，见 `j03-handoff.md` |

### 2.2 新增节点

- 单测：`test_two_steps_keep_distinct_snapshots`、`test_same_step_retry_replaces_only_that_step`、`test_clear_resets_scope_and_step_snapshots`
- 集成：`TestStepDependencySnapshots::test_two_steps_record_distinct_dependencies_into_snapshot`、`test_x02_concurrent_tasks_and_new_execution_isolated`、`test_x01_two_step_narrowed_first_step_isolated_whole_answer`、`test_x03_mixed_old_and_new_dependency_status_unknown`

## 3. 覆盖率与检查

| 检查 | 结果 |
|---|---|
| 定向覆盖率（dependency_contract + t04_execution_link + unit recorder，`--cov-fail-under=0`） | 29 passed；`policy_decision_recorder.py` **93%**（55 语句，miss 4）、`execution_recorder.py` **87%**（23 语句，miss 3） |
| `git diff --check` | exit 0 |

## 4. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| T05 定位原文（文档版本/页框/图片锚点） | P1-02/PDF/Excel 未就绪；契约已留 documentVersions 空位 | T05 后置 |
| 完整 T04～08（claim↔evidence 逐结论、七类样例、C01–04/C06–07） | 需 P1-02 稳定检索与联调 | 后续 |
| 真实多步 LLM 流程下端到端逐步依赖（本批以 recorder+guard+store 集成验证 + 多步快照落库回归） | 多步真实流程依赖 LLM 假体；步骤接入已覆盖同步/流式两路代码 | T04/T07 |
| CI 全量分片 / 覆盖率门禁 | 本包未 push | — |
