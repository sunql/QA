# B03 · P0-06 —— gate-diff：实际 CI 与测试节点比对（B03.01）

包号 **B03** ｜ 分支 `feat/v13-b03-p0-06` ｜ 基点 `origin/main` = `993e7718`
产物：`baseline.csv`（本包重生成）· `runs.csv` · `evidence/`

## 1. 作业层：期望 vs 实际

**期望**（从 `.github/workflows/ci.yml` 解析，脚本 `tools/` 同款逻辑见 `baseline.csv` 的 `job` 行）
**实际**（GitHub run `49828383342`，event=push，head=`8234970b`，created 2026-12-16T15:07:26Z）

| # | 作业 | 期望依赖 | 期望超时(min) | 实际结论 | 实际起止(UTC) |
|---:|---|---|---:|---|---|
| 1 | Frontend / typecheck + coverage | node22, npm | 20 | success | 15:56:28 → 16:04:55 |
| 2 | Backend / unit shard 0 | postgres, neo4j | 90 | success | 15:20:40 → 15:51:28 |
| 3 | Backend / unit shard 1 | postgres, neo4j | 90 | success | 16:06:10 → 16:48:47 |
| 4 | Backend / unit shard 2 | postgres, neo4j | 90 | success | 15:57:04 → 16:29:39 |
| 5 | Backend / unit shard 3 | postgres, neo4j | 90 | success | 16:02:20 → 16:47:00 |
| 6 | Backend / integration shard 0 | postgres, neo4j, milvus, minio | 120 | success | 15:15:09 → 16:13:14 |
| 7 | Backend / integration shard 1 | postgres, neo4j, milvus, minio | 120 | success | 15:41:12 → 16:24:54 |
| 8 | Backend / integration shard 2 | postgres, neo4j, milvus, minio | 120 | success | 16:06:50 → 16:43:31 |
| 9 | Backend / integration shard 3 | postgres, neo4j, milvus, minio | 120 | success | 15:55:08 → 16:46:11 |

- **作业名 / 依赖 / 超时 / 顺序：与 2026-12-14 基线逐项一致**（`git diff` 与 CSV 比对均无差异）⇒ **无作业层增删**。
- **独立作业**：`merge-gate / failure-set-diff`（**不属 CI 作业**，是闸门自身，结论见 §3）。

证据：`evidence/ci-run-49828383342-jobs.json`、`evidence/ci-run-49828383342-meta.json`

## 2. 节点层：测试节点与分片（当前 HEAD）

| 口径 | 数量 | 说明 |
|---|---:|---|
| unit 测试文件 | **631** | 分片（路径稳定哈希，`app/utils/ci_shard.py`）：0=**142** / 1=**168** / 2=**158** / 3=**163** |
| integration 测试文件 | **469** | 分片（排序后下标 mod 4）：0=**118** / 1=**117** / 2=**117** / 3=**117** |
| 核心集成套件（`coreIntegrationTests`） | **51** | **0 缺失**（每个文件都存在） |
| 核心集成**节点**（pytest `--collect-only` 实收） | **586** | 每个核心套件都至少收到 1 个节点 |

### 2.1 相对 2026-12-14 基线（`Harness/changes/2026-12-14-p0-06-batch1/baseline.csv`）

| 类别 | 旧 | 新 | 增 | 删 | 重命名 |
|---|---:|---:|---:|---:|---:|
| core-suite | 41 | 51 | **+10** | 0 | 0 |
| core-node | 482 | 586 | **+104** | 0 | 0 |
| unit-file | 604 | 631 | **+27** | 0 | 0 |

**新增核心套件（+10，他线 2026-12-15 补入，本包未改门禁）**：
`test_p0_02_acceptance.py`、`test_p0_02_batch1_recheck.py`、`test_p0_09_batch1_recheck.py`、`test_p0_09_t01_asset_key_gate.py`、`test_p0_09_t02_visible_history.py`、`test_p103_dependency_contract.py`、`test_p103_t02_legacy_baseline.py`、`test_p103_t04_claim_evidence_binding.py`、`test_p103_t04_execution_link.py`、`test_p103_t04_ontology_tool_version.py`

**新增 unit 文件（+27）**：其中 **+2 属本包**（`test_pytest_timeout_behaviour.py`、`test_three_round_regression_script.py`），其余 +25 属他线：
`test_document_region_service.py`、`test_excel_cell_semantics.py`、`test_execution_context_reuse.py`、`test_knowledge_budget.py`、`test_knowledge_fusion.py`、`test_knowledge_goldset.py`、`test_knowledge_unified_service.py`、`test_menu_config_delete_guard.py`、`test_model_gateway_capability.py`、`test_object_workbench_service.py`、`test_ontology_reconcile_missing_collection.py`、`test_p0_01_object_scope_fixtures.py`、`test_p0_04_v13_excel.py`、`test_p0_04_v13_excel_conversion.py`、`test_p1_09_cases.py`、`test_pdf_page_status.py`、`test_pdf_region_corpus.py`、`test_pdf_region_crop.py`、`test_pdf_region_retry.py`、`test_pdf_region_router.py`、`test_pdf_table_recovery.py`、`test_v13_a01_entry_adapter.py`、`test_v13_a01_entry_cases.py`、`test_v13_a01_review_fixes.py`、`test_v13_a01_route_diff.py`

### 2.2 相对 #602 被裁决 run 的 head `d4dfb459`（git 口径）

| 范围 | 旧 | 新 | 增 | 删 | 重命名 |
|---|---:|---:|---:|---:|---:|
| unit `test_*.py` | 600 | 631 | **+31** | **0** | **0** |
| integration `test_*.py` | 447 | 469 | **+22** | **0** | **0** |

新增 integration（+22）：`test_menu_baseline_snapshot.py`、`test_ont_01_acceptance.py`、`test_ont_02_acceptance.py`、`test_ontology_class_grouping.py`、`test_ontology_class_grouping_acceptance.py`、`test_p0_01_v13_dialect_execution.py`、`test_p0_01_v13_failure_isolation.py`、`test_p0_01_v13_scope_proof.py`、`test_p0_02_batch1_recheck.py`、`test_p0_02_v13_real_milvus.py`、`test_p0_02_v13_recovery.py`、`test_p0_03_acceptance.py`、`test_p0_04_v13_profile.py`、`test_p0_09_batch1_recheck.py`、`test_p101_chat_event_baseline.py`、`test_p101_execution_id_entries.py`、`test_p103_t02_legacy_baseline.py`、`test_p103_t04_claim_evidence_binding.py`、`test_p103_t04_execution_link.py`、`test_p103_t04_ontology_tool_version.py`、`test_p107_model_gateway.py`、`test_v13_d03_ont02_read_policy.py`

新增 unit（+31）：`test_dependency_status.py`、`test_document_region_service.py`、`test_excel_cell_semantics.py`、`test_execution_context_reuse.py`、`test_knowledge_budget.py`、`test_knowledge_fusion.py`、`test_knowledge_goldset.py`、`test_knowledge_unified_service.py`、`test_menu_config_delete_guard.py`、`test_model_gateway_capability.py`、`test_object_workbench_service.py`、`test_ontology_reconcile_missing_collection.py`、`test_p0_01_object_scope_fixtures.py`、`test_p0_04_v13_excel.py`、`test_p0_04_v13_excel_conversion.py`、`test_p103_t02_reference_loss_baseline.py`、`test_p103_t03_migration_guard.py`、`test_p1_09_cases.py`、`test_pdf_page_status.py`、`test_pdf_region_corpus.py`、`test_pdf_region_crop.py`、`test_pdf_region_retry.py`、`test_pdf_region_router.py`、`test_pdf_table_recovery.py`、`test_policy_fingerprint_write_guard.py`、**`test_pytest_timeout_behaviour.py`（本包）**、**`test_three_round_regression_script.py`（本包）**、`test_v13_a01_entry_adapter.py`、`test_v13_a01_entry_cases.py`、`test_v13_a01_review_fixes.py`、`test_v13_a01_route_diff.py`

⚠️ **两个口径的差异原因**：2026-12-14 的 `baseline.csv` 是在 `898105f4`（`feat/p006-test-baseline`，含 #193/#194）上取的，而 #602 被裁决 run 的 head 是 `d4dfb459`（#191 的 squash merge）—— **两者不是同一条线**（`git merge-base --is-ancestor 898105f4 d4dfb459` ⇒ false）⇒ 因此上表给出**两个口径**，不混用。

### 2.3 门禁变更

- `.github/ci-core-test-set.json`：**本包零改动**。相对 `d4dfb459` 的 38+/28- 变化来自 2026-12-15 他线更新（核心集合 41 → 51）⇒ **不属本包**。
- `.github/workflows/ci.yml`：**本包零改动**。
- `.github/ci-known-flaky-tests.json`：**本包零改动**（白名单未新增任何条目 ⇒ 没有用白名单掩盖真实红）。
⇒ **本包无「门禁变更需独立提审」事项**；若后续 B03.04 需要调整核心集合，须**独立提审**（CODEOWNER 复核）。

## 3. 独立门禁（merge-gate）结论 —— 与 CI 总结**并存**（X01）

| 项 | 值 |
|---|---|
| 被裁决 run | `49828383342`（main push @ `8234970b`） |
| CI 侧结论 | **9/9 success** |
| 独立门禁 | `merge-gate / failure-set-diff`，**conclusion=failure**，**作业 ID `153614372484`** |
| 闸门摘要 | 基线 run `49807469221`（head `12699c55`）失败 **1** 条；本 run 失败 **0** 条 ⇒ **净新增 0 / 净丢失 1** ⇒ 「须人工确认不是把失败藏起来了」 |
| 同 run 内核心集合检查 | **OK（退出码 0）**；51 核心套件齐全、9 作业全 success |
| 处置 | **保留两个结论 + 作业 ID**；本包**不代签、不自动裁决** |

证据：`evidence/merge-gate-checkrun-153614372484.json`、`evidence/core-check-run-49828383342.txt`

## 4. #221 三轮守望脚本核验（B03.01）

| 性质 | 复核结论 | 守卫 |
|---|---|---|
| **空状态不作失败** | ✅ 原脚本已正确（`gh` 空输出 ⇒ 重试，不退出、不判失败） | `testEmptyGhStatusIsRetriedNotTreatedAsFailure` |
| **轮次须有实际 attempt 递增** | ⚠️ **原脚本有缺陷**：循环 `for round in 2 3` ⇒ 一次调用只触发**一次**复跑 ⇒ 最多拿到 attempt 1/2 ⇒ **凑不出三轮**（#221 归档能列三轮靠人工补触发 attempt 3）⇒ **已修**（`ROUNDS=3` 三轮循环；记录按 `attempt{N}.json` 命名并保留 `round{N}.*` 兼容名） | `testRerunCountsOnlyWhenAttemptActuallyIncrements`、`testSingleInvocationCoversThreeAttempts` |
| RED 证据 | 用 HEAD 原脚本跑守卫 ⇒ **2 failed**（`assert '已触发 attempt 3' in …` 不成立、`assert 2 == 3`） | — |

⇒ **B03.04 的三轮驱动现在可用**（见 `verification.md` §5.1）。
